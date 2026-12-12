"""Entry point: python -m health_sync.main [--days N] [--dry-run]

Env (GitHub Actions secrets):
  WHOOP_CLIENT_ID, WHOOP_CLIENT_SECRET, WHOOP_REFRESH_TOKEN
  GH_PAT                 fine-grained PAT, this repo, "Secrets: read and write"
  PLATEWISE_URL          e.g. https://<your-platewise>.vercel.app
  PLATEWISE_SYNC_TOKEN   same value as in Platewise's Vercel env
  NOTION_TOKEN           internal integration with access to the Health page
  NOTION_DATA_SOURCE_ID  Health Daily data source id
Locally, without GH_PAT, the rotated refresh token is kept in .whoop_refresh_token.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import notion, platewise, whoop
from .transform import IST, build_rows

LOCAL_TOKEN_FILE = Path(".whoop_refresh_token")


def env(name: str, required: bool = True) -> str | None:
    v = os.environ.get(name)
    if required and not v:
        sys.exit(f"Missing env var {name}")
    return v


def load_refresh_token() -> str:
    if LOCAL_TOKEN_FILE.exists() and not os.environ.get("GITHUB_ACTIONS"):
        return LOCAL_TOKEN_FILE.read_text().strip()
    return env("WHOOP_REFRESH_TOKEN")


def save_refresh_token(token: str) -> None:
    pat, repo = os.environ.get("GH_PAT"), os.environ.get("GITHUB_REPOSITORY")
    if pat and repo:
        from .gh_secret import set_secret
        set_secret(pat, repo, "WHOOP_REFRESH_TOKEN", token)
        print("WHOOP refresh token rotated and saved to repo secret.")
    else:
        LOCAL_TOKEN_FILE.write_text(token)
        LOCAL_TOKEN_FILE.chmod(0o600)
        print(f"WHOOP refresh token rotated and saved to {LOCAL_TOKEN_FILE}.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3, help="days to sync, ending today (IST)")
    ap.add_argument("--dry-run", action="store_true", help="print rows, do not write to Notion")
    args = ap.parse_args()
    if not 1 <= args.days <= 62:
        sys.exit("--days must be between 1 and 62")

    today = datetime.now(IST).date()
    dates = [today - timedelta(days=i) for i in range(args.days - 1, -1, -1)]
    errors: list[str] = []

    # WHOOP
    data = {"sleeps": [], "recoveries": [], "cycles": [], "workouts": []}
    try:
        tok = whoop.refresh(env("WHOOP_CLIENT_ID"), env("WHOOP_CLIENT_SECRET"), load_refresh_token())
        save_refresh_token(tok["refresh_token"])  # persist first: the old token is now dead
        start = datetime.combine(dates[0] - timedelta(days=1), datetime.min.time(), IST).astimezone(timezone.utc)
        data = whoop.fetch_all(tok["access_token"], start, datetime.now(timezone.utc))
        print("WHOOP:", {k: len(v) for k, v in data.items()})
    except Exception as e:  # keep going so food still syncs
        errors.append(f"WHOOP: {e}")

    # Platewise
    food = None
    try:
        food = platewise.fetch_days(env("PLATEWISE_URL"), env("PLATEWISE_SYNC_TOKEN"), dates[0], dates[-1])
        print("Platewise days:", len(food))
    except Exception as e:
        errors.append(f"Platewise: {e}")

    rows = build_rows(dates, data["sleeps"], data["recoveries"], data["cycles"], data["workouts"], food)
    stamp = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    for row in rows.values():
        row["Synced"] = stamp

    if args.dry_run:
        print(json.dumps({d.isoformat(): {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                                           for k, v in r.items()} for d, r in rows.items()}, indent=2))
    else:
        token, ds = env("NOTION_TOKEN"), env("NOTION_DATA_SOURCE_ID")
        for d in dates:
            try:
                print(d, notion.upsert(token, ds, rows[d]))
            except Exception as e:
                errors.append(f"Notion {d}: {e}")

    for e in errors:
        print("ERROR", e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
