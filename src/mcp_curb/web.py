"""The read-only ``/audit`` page (htmx, server-rendered with the stdlib).

Tool arguments are attacker-influenced, so every dynamic value passes through ``esc``.
"""

from collections import Counter
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from string import Template

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from mcp_curb.audit import AuditEntry, read_entries
from mcp_curb.health import BackendHealth
from mcp_curb.limit import LimitStore
from mcp_curb.settings import Config

_PKG = Path(__file__).parent
DECISIONS = ["allow", "risky-approved", "risky-denied", "deny", "limit-exceeded"]


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def _table(headers: list[str], rows: list[list[str]], empty: str) -> str:
    if not rows:
        return f'<p class="muted">{esc(empty)}</p>'
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(cells) + "</tr>" for cells in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _cell(value: object, css: str = "", code: bool = False) -> str:
    text = esc(value)
    if code:
        text = f"<code>{text}</code>"
    return f'<td class="{esc(css)}">{text}</td>'


def render_rows(entries: list[AuditEntry]) -> str:
    rows = [
        [
            _cell(e.ts.replace("T", " ")[:19]),
            _cell(e.decision, css=e.decision),
            _cell(f"{e.server}.{e.upstream}"),
            _cell("" if e.ok is None else ("yes" if e.ok else "no")),
            _cell("" if e.duration_ms is None else e.duration_ms),
            _cell(e.args_preview, code=True),
        ]
        for e in reversed(entries)
    ]
    return _table(
        ["time (UTC)", "decision", "tool", "ok", "ms", "arguments"], rows, "No calls yet."
    )


class AuditPage:
    def __init__(
        self, config: Config, audit_path: Path, limits: LimitStore, health: BackendHealth
    ) -> None:
        self.config = config
        self.health = health
        self.audit_path = audit_path
        self.limits = limits
        self._template = Template((_PKG / "templates" / "audit.html").read_text(encoding="utf-8"))

    def _entries(self, request: Request, n: int = 50) -> list[AuditEntry]:
        decision = request.query_params.get("decision") or None
        server = request.query_params.get("server") or None
        return read_entries(self.audit_path, n=n, decision=decision, server=server)

    def _limit_rows(self) -> list[list[str]]:
        rows = []
        for name, server in self.config.servers.items():
            limit = server.curb.limit
            if limit is None:
                continue
            bucket = "global" if limit.scope == "global" else f"server:{name}"
            usage = self.limits.usage(bucket, limit.window_seconds)
            reset = (
                datetime.fromtimestamp(usage.oldest_ts + limit.window_seconds, UTC).strftime(
                    "%H:%M:%S UTC"
                )
                if usage.oldest_ts
                else "-"
            )
            rows.append(
                [_cell(bucket), _cell(f"{usage.used} / {limit.max} per {limit.per}"), _cell(reset)]
            )
        return rows

    async def page(self, request: Request) -> Response:
        every = read_entries(self.audit_path, n=None)
        counts = Counter((e.server, e.decision) for e in every)
        count_rows = [
            [_cell(server), _cell(decision, css=decision), _cell(count)]
            for (server, decision), count in sorted(counts.items())
        ]
        servers = sorted(self.config.servers)
        html = self._template.substitute(
            problems=_table(
                ["backend", "problem", "since (UTC)"],
                [
                    [_cell(p.server), _cell(p.error, css="deny"), _cell(p.since.replace("T", " "))]
                    for p in self.health.read()
                ],
                "All backends serve their tools.",
            ),
            limits=_table(["bucket", "used", "window resets"], self._limit_rows(), "No limits."),
            counts=_table(["server", "decision", "calls"], count_rows, "No calls yet."),
            decision_options="".join(
                f'<option value="{esc(v)}">{esc(v or "all")}</option>' for v in ["", *DECISIONS]
            ),
            server_options="".join(
                f'<option value="{esc(v)}">{esc(v or "all")}</option>' for v in ["", *servers]
            ),
            rows=render_rows(self._entries(request)),
        )
        return HTMLResponse(html, headers=self._headers())

    async def rows(self, request: Request) -> Response:
        return HTMLResponse(render_rows(self._entries(request)), headers=self._headers())

    async def as_json(self, request: Request) -> Response:
        try:
            n = max(1, min(int(request.query_params.get("n", "50")), 1000))
        except ValueError:
            return JSONResponse({"error": "n must be an integer"}, status_code=400)
        entries = self._entries(request, n)
        return JSONResponse([e.model_dump() for e in entries], headers=self._headers())

    async def htmx(self, request: Request) -> Response:
        script = (_PKG / "static" / "htmx.min.js").read_bytes()
        return Response(script, media_type="text/javascript", headers=self._headers())

    @staticmethod
    def _headers() -> dict[str, str]:
        return {
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src "
            "'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
        }
