"""Platewise daily totals (GET /api/sync/daily-totals, bearer token)."""
from __future__ import annotations

from datetime import date

from .http import request


def fetch_days(base_url: str, token: str, start: date, end: date) -> list[dict]:
    resp = request(
        "GET",
        base_url.rstrip("/") + "/api/sync/daily-totals",
        headers={"Authorization": f"Bearer {token}"},
        params={"start": start.isoformat(), "end": end.isoformat()},
    )
    return resp.json()["days"]
