"""Write the rotated WHOOP refresh token back to this repo's Actions secret."""
from __future__ import annotations

import base64

from nacl import encoding, public

from .http import request

API = "https://api.github.com"


def _headers(pat: str) -> dict:
    return {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def encrypt(public_key_b64: str, value: str) -> str:
    key = public.PublicKey(public_key_b64.encode(), encoding.Base64Encoder())
    sealed = public.SealedBox(key).encrypt(value.encode())
    return base64.b64encode(sealed).decode()


def set_secret(pat: str, repo: str, name: str, value: str) -> None:
    key = request("GET", f"{API}/repos/{repo}/actions/secrets/public-key", headers=_headers(pat)).json()
    request("PUT", f"{API}/repos/{repo}/actions/secrets/{name}", headers=_headers(pat), json={
        "encrypted_value": encrypt(key["key"], value),
        "key_id": key["key_id"],
    })
