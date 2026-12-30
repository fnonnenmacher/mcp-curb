"""Bearer-token auth for the HTTP endpoint (pure ASGI, so MCP streaming is untouched)."""

import hmac
import os
import secrets
from pathlib import Path
from urllib.parse import parse_qs

from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

COOKIE = "curb_token"


def ensure_token(path: Path) -> str:
    """Return the bearer token, generating it (mode 0600) on first use."""
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(token + "\n")
    return token


def _equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


class BearerAuth:
    """``/health`` is open. ``/audit*`` also accepts the cookie set by a one-time ``?token=``
    visit (a browser cannot send headers). Everything else needs ``Authorization: Bearer``."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        if path == "/health":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        bearer = headers.get("authorization", "")
        if bearer.startswith("Bearer ") and _equal(bearer.removeprefix("Bearer "), self.token):
            await self.app(scope, receive, send)
            return
        if path == "/audit" or path.startswith("/audit/") or path == "/audit.json":
            query = parse_qs(scope["query_string"].decode())
            offered = query.get("token", [""])[0]
            if offered and _equal(offered, self.token):
                response = RedirectResponse(path, status_code=303)
                response.set_cookie(COOKIE, self.token, httponly=True, samesite="strict", path="/")
                await response(scope, receive, send)
                return
            cookies = dict(
                part.strip().partition("=")[::2] for part in headers.get("cookie", "").split(";")
            )
            if COOKIE in cookies and _equal(cookies[COOKIE], self.token):
                await self.app(scope, receive, send)
                return
        response = PlainTextResponse("unauthorized", status_code=401)
        await response(scope, receive, send)
