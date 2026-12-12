"""One-time WHOOP authorisation, run on your own computer.

  WHOOP_CLIENT_ID=... WHOOP_CLIENT_SECRET=... python -m health_sync.auth

Opens the WHOOP consent page, catches the redirect on localhost, and prints the
refresh token to paste into the WHOOP_REFRESH_TOKEN repo secret (or, with the
gh CLI logged in, sets it for you with --set-secret owner/repo).
Register http://localhost:8765/callback as a Redirect URL in the WHOOP dashboard first.
"""
from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from .whoop import AUTH_URL, SCOPES, exchange_code

REDIRECT = "http://localhost:8765/callback"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set-secret", metavar="OWNER/REPO", help="write the token with `gh secret set`")
    args = ap.parse_args()

    cid, csec = os.environ.get("WHOOP_CLIENT_ID"), os.environ.get("WHOOP_CLIENT_SECRET")
    if not cid or not csec:
        sys.exit("Set WHOOP_CLIENT_ID and WHOOP_CLIENT_SECRET first.")

    state = secrets.token_hex(4)  # WHOOP wants an 8-character state
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
        "scope": SCOPES, "state": state,
    })
    result: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"WHOOP authorised. You can close this tab.")

        def log_message(self, *a):
            pass

    print("Opening:", url)
    webbrowser.open(url)
    HTTPServer(("localhost", 8765), Handler).handle_request()

    if result.get("state") != state:
        sys.exit("State mismatch, aborting.")
    if "code" not in result:
        sys.exit(f"No code returned: {result}")

    tok = exchange_code(cid, csec, result["code"], REDIRECT)
    refresh = tok.get("refresh_token")
    if not refresh:
        sys.exit("No refresh token returned. Check the 'offline' scope is allowed for your app.")

    if args.set_secret:
        subprocess.run(["gh", "secret", "set", "WHOOP_REFRESH_TOKEN", "-R", args.set_secret, "--body", refresh],
                       check=True)
        print("Saved WHOOP_REFRESH_TOKEN to", args.set_secret)
    else:
        print("\nWHOOP_REFRESH_TOKEN =", refresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
