"""Official WHOOP API v2 client (OAuth2 with rotating refresh tokens)."""
from __future__ import annotations

from datetime import datetime

from .http import request

AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
API = "https://api.prod.whoop.com/developer/v2"
SCOPES = "offline read:recovery read:sleep read:cycles read:workout read:profile read:body_measurement"

COLLECTIONS = {
    "sleeps": "/activity/sleep",
    "recoveries": "/recovery",
    "cycles": "/cycle",
    "workouts": "/activity/workout",
}


def refresh(client_id: str, client_secret: str, refresh_token: str) -> dict:
    """Exchange the refresh token. WHOOP rotates it: the returned refresh_token
    replaces the old one, which stops working. Persist it before doing anything else."""
    resp = request("POST", TOKEN_URL, data={
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "offline",
    })
    tok = resp.json()
    if not tok.get("access_token") or not tok.get("refresh_token"):
        raise RuntimeError("WHOOP token response missing access_token or refresh_token")
    return tok


def exchange_code(client_id: str, client_secret: str, code: str, redirect_uri: str) -> dict:
    resp = request("POST", TOKEN_URL, data={
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
    })
    return resp.json()


def fetch_collection(access_token: str, path: str, start: datetime, end: datetime) -> list[dict]:
    headers = {"Authorization": f"Bearer {access_token}"}
    params = {"start": start.isoformat().replace("+00:00", "Z"),
              "end": end.isoformat().replace("+00:00", "Z"), "limit": 25}
    out: list[dict] = []
    for _ in range(200):  # hard stop on runaway pagination
        data = request("GET", API + path, headers=headers, params=params).json()
        out.extend(data.get("records", []))
        nxt = data.get("next_token")
        if not nxt:
            break
        params["nextToken"] = nxt
    return out


def fetch_all(access_token: str, start: datetime, end: datetime) -> dict[str, list[dict]]:
    return {k: fetch_collection(access_token, p, start, end) for k, p in COLLECTIONS.items()}
