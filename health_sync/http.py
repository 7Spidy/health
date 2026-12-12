"""Small requests wrapper with retry on 429/5xx."""
from __future__ import annotations

import time

import requests

TIMEOUT = 30


def request(method: str, url: str, *, retries: int = 4, **kw) -> requests.Response:
    kw.setdefault("timeout", TIMEOUT)
    for attempt in range(retries + 1):
        resp = requests.request(method, url, **kw)
        if resp.status_code == 429 or resp.status_code >= 500:
            if attempt == retries:
                break
            wait = float(resp.headers.get("Retry-After") or 2 ** attempt)
            time.sleep(min(wait, 30))
            continue
        break
    if resp.status_code >= 400:
        # Never echo request bodies or headers: they carry tokens.
        raise RuntimeError(f"{method} {url.split('?')[0]} -> HTTP {resp.status_code}: {resp.text[:300]}")
    return resp
