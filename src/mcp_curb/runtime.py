"""Wires config, state files, controls, routes and auth into one ASGI app."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from mcp_curb.approval import ElicitationApprover
from mcp_curb.audit import AuditLog
from mcp_curb.auth import BearerAuth, ensure_token
from mcp_curb.env import Redactor
from mcp_curb.health import BackendHealth
from mcp_curb.limit import LimitStore
from mcp_curb.server import Controls, CurbServer, build_server
from mcp_curb.settings import Config
from mcp_curb.web import AuditPage


class Paths(BaseModel):
    """Every file the curb writes (section 4.1); two can be overridden in ``x-curb``."""

    home: Path
    audit: Path
    state_db: Path
    pid: Path
    log: Path
    token: Path
    backends: Path

    @classmethod
    def for_home(cls, home: Path, config: Config | None = None) -> "Paths":
        audit = config.curb.audit_log if config else None
        state = config.curb.state_db if config else None
        return cls(
            home=home,
            audit=Path(audit).expanduser() if audit else home / "audit.jsonl",
            state_db=Path(state).expanduser() if state else home / "state.db",
            pid=home / "curb.pid",
            log=home / "curb.log",
            token=home / "token",
            backends=home / "backends.json",
        )


def is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "::1", "localhost"}


async def build_app(
    config: Config,
    paths: Paths,
    redactor: Redactor,
    targets: Mapping[str, Any] | None = None,
) -> tuple[Starlette, CurbServer]:
    token = ensure_token(paths.token)
    limits = LimitStore(paths.state_db)
    audit = AuditLog(paths.audit, redactor)
    controls = Controls(
        limits=limits,
        approver=ElicitationApprover(config.curb.on_no_elicit),
        audit=audit,
        health=BackendHealth(paths.backends),
    )
    built = await build_server(config, targets, controls, redactor.mask)

    page = AuditPage(config, paths.audit, limits, controls.health)

    @built.app.custom_route("/health", methods=["GET"])
    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    for route, handler in [
        ("/audit", page.page),
        ("/audit/rows", page.rows),
        ("/audit/htmx.min.js", page.htmx),
        ("/audit.json", page.as_json),
    ]:
        built.app.custom_route(route, methods=["GET"])(handler)

    asgi = built.app.http_app(middleware=[Middleware(BearerAuth, token=token)])
    return asgi, built
