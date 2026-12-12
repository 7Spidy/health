"""Upsert one Notion page per date into the Health Daily data source."""
from __future__ import annotations

import time
from datetime import date

from .http import request

API = "https://api.notion.com/v1"
VERSION = "2025-09-03"
TEXT_PROPS = {"Bedtime", "Wake", "Workouts", "First meal", "Last meal", "Meals", "Synced", "Daily note"}
# Written by Claude's scheduled task, never by this job.
PROTECTED = {"Daily note"}


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Notion-Version": VERSION, "Content-Type": "application/json"}


def to_properties(row: dict) -> dict:
    props: dict = {}
    for name, value in row.items():
        if name in PROTECTED:
            continue
        if name == "Day":
            props[name] = {"title": [{"text": {"content": value}}]}
        elif name == "Date":
            props[name] = {"date": {"start": value.isoformat()}}
        elif name in TEXT_PROPS:
            text = (value or "")[:2000]
            props[name] = {"rich_text": [{"text": {"content": text}}] if text else []}
        else:
            props[name] = {"number": value}
    return props


def find_page(token: str, data_source_id: str, d: date) -> str | None:
    resp = request("POST", f"{API}/data_sources/{data_source_id}/query", headers=_headers(token), json={
        "filter": {"property": "Date", "date": {"equals": d.isoformat()}},
        "page_size": 2,
    })
    results = resp.json().get("results", [])
    return results[0]["id"] if results else None


def upsert(token: str, data_source_id: str, row: dict) -> str:
    """Returns 'created' or 'updated'. Throttled to stay under Notion's ~3 req/s."""
    props = to_properties(row)
    page_id = find_page(token, data_source_id, row["Date"])
    time.sleep(0.35)
    if page_id:
        request("PATCH", f"{API}/pages/{page_id}", headers=_headers(token), json={"properties": props})
        result = "updated"
    else:
        request("POST", f"{API}/pages", headers=_headers(token), json={
            "parent": {"type": "data_source_id", "data_source_id": data_source_id},
            "icon": {"type": "emoji", "emoji": "🩺"},
            "properties": props,
        })
        result = "created"
    time.sleep(0.35)
    return result
