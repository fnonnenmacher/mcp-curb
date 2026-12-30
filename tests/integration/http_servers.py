"""Run real ASGI apps on loopback ports inside the test process (uvicorn in a thread)."""

import asyncio
import socket
import threading
from collections.abc import Generator
from contextlib import contextmanager

import uvicorn
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def serve(app: ASGIApp) -> Generator[str]:
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    )
    thread = threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True)
    thread.start()
    while not server.started:
        thread.join(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(5)


class Backend:
    """An HTTP MCP backend that demands its own credential and records what it receives."""

    SECRET = "backend-only-pat"  # noqa: S105

    def __init__(self) -> None:
        self.seen: list[dict[str, str]] = []
        mcp = FastMCP("http-backend")

        @mcp.tool
        def whoami() -> str:
            return "backend-ok"

        self._mcp_app = mcp.http_app(path="/mcp")
        self.app: ASGIApp = self._wrap(self._mcp_app)

    def _wrap(self, inner: Starlette) -> ASGIApp:
        backend = self

        async def app(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] == "http":
                request = Request(scope)
                headers = {k.lower(): v for k, v in request.headers.items()}
                backend.seen.append(headers)
                problem = None
                if headers.get("x-backend-token") != backend.SECRET:
                    problem = "missing or wrong x-backend-token"
                elif headers.get("mcp-protocol-version", "2025-06-18") not in (
                    "2025-03-26",
                    "2025-06-18",
                    "2025-11-25",
                ):
                    problem = "unsupported mcp-protocol-version"  # like Atlassian's server
                if problem:
                    await JSONResponse({"error": problem}, status_code=400)(scope, receive, send)
                    return
            await inner(scope, receive, send)

        # lifespan events must reach the wrapped app
        async def with_lifespan(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] == "lifespan":
                await inner(scope, receive, send)
            else:
                await app(scope, receive, send)

        return with_lifespan


__all__ = ["Backend", "Response", "free_port", "get_http_headers", "serve"]
