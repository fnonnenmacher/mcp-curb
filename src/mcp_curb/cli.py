"""Command line interface (``mcp-curb`` and ``curb``)."""

import asyncio
import json
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from mcp_curb import lifecycle
from mcp_curb.audit import AuditEntry, follow, parse_since, read_entries
from mcp_curb.auth import ensure_token
from mcp_curb.env import EnvSubstitutionError, Redactor
from mcp_curb.health import BackendHealth
from mcp_curb.home import resolve_home
from mcp_curb.limit import LimitStore
from mcp_curb.namespacing import NamespaceError
from mcp_curb.policy import PolicyEngine
from mcp_curb.runtime import Paths, build_app, is_loopback
from mcp_curb.server import build_server
from mcp_curb.settings import Config, config_schema, load_config
from mcp_curb.version import describe, installed_version

app = typer.Typer(help="Local guardrails for coding-agent MCP tools.", no_args_is_help=True)

ConfigOption = Annotated[Path, typer.Option("--config", "-c", help="Path to mcp.json.")]
EnvFileOption = Annotated[
    Path | None, typer.Option("--env-file", help="KEY=VALUE file loaded before substitution.")
]
HomeOption = Annotated[
    Path | None,
    typer.Option("--home", help="Curb home (default: $MCP_CURB_HOME or ~/.local/state/mcp-curb)."),
]
EXIT_NOT_RUNNING = 3


def _load(config: Path, env_file: Path | None) -> tuple[Config, Redactor]:
    try:
        return load_config(config, env_file)
    except EnvSubstitutionError as err:
        typer.echo(str(err), err=True)
    except (OSError, ValueError) as err:  # unreadable file, bad JSON, pydantic ValidationError
        typer.echo(f"invalid config {config}: {err}", err=True)
    raise typer.Exit(2)


def _url(config: Config) -> str:
    return f"http://{config.curb.listen.host}:{config.curb.listen.port}"


@app.command()
def serve(
    config: ConfigOption,
    env_file: EnvFileOption = None,
    home: HomeOption = None,
    allow_non_loopback: Annotated[
        bool, typer.Option("--allow-non-loopback", help="Permit binding a non-loopback address.")
    ] = False,
) -> None:
    """Run the curb in the foreground (systemd, containers, debugging)."""
    cfg, redactor = _load(config, env_file)
    listen = cfg.curb.listen
    if not is_loopback(listen.host) and not allow_non_loopback:
        typer.echo(
            f"refusing to bind {listen.host}: not loopback. Pass --allow-non-loopback to override.",
            err=True,
        )
        raise typer.Exit(2)
    paths = Paths.for_home(resolve_home(home), cfg)

    async def run() -> None:
        asgi, built = await build_app(cfg, paths, redactor)
        for server, error in built.issues.items():
            typer.echo(f"ERROR backend {server} is not served: {error}", err=True)
        server = uvicorn.Server(
            uvicorn.Config(asgi, host=listen.host, port=listen.port, log_level="info")
        )
        await server.serve()

    asyncio.run(run())


@app.command()
def start(
    config: ConfigOption,
    env_file: EnvFileOption = None,
    home: HomeOption = None,
    timeout: Annotated[float, typer.Option(help="Seconds to wait for /health.")] = 15.0,
    allow_non_loopback: Annotated[bool, typer.Option("--allow-non-loopback")] = False,
) -> None:
    """Start the curb detached and return once it is healthy."""
    cfg, _ = _load(config, env_file)
    paths = Paths.for_home(resolve_home(home), cfg)
    url = _url(cfg)
    existing = lifecycle.read_pidfile(paths.pid)
    if existing is not None:
        if lifecycle.pid_alive(existing.pid) and lifecycle.health_ok(existing.url):
            typer.echo(f"already running (pid {existing.pid}): {existing.url}/mcp")
            return
        if lifecycle.pid_alive(existing.pid):
            typer.echo(f"pid {existing.pid} is alive but unhealthy; run `stop` first", err=True)
            raise typer.Exit(1)
        paths.pid.unlink(missing_ok=True)  # stale
    listen = cfg.curb.listen
    if lifecycle.port_in_use(listen.host, listen.port):
        typer.echo(f"port {listen.port} on {listen.host} is taken by another process", err=True)
        raise typer.Exit(1)
    ensure_token(paths.token)
    argv = [
        sys.executable,
        "-m",
        "mcp_curb",
        "serve",
        "--config",
        str(config.resolve()),
        "--home",
        str(paths.home),
    ]
    if env_file is not None:
        argv += ["--env-file", str(env_file.resolve())]
    if allow_non_loopback:
        argv.append("--allow-non-loopback")
    pid = lifecycle.spawn_detached(argv, paths.log)
    lifecycle.write_pidfile(
        paths.pid, lifecycle.PidFile(pid=pid, config=str(config.resolve()), url=url)
    )
    if not lifecycle.wait_healthy(url, pid, timeout):
        typer.echo(f"curb did not become healthy; see {paths.log}", err=True)
        raise typer.Exit(1)
    typer.echo(f"running (pid {pid}): {url}/mcp")
    typer.echo(f"bearer token: {paths.token}")


@app.command()
def stop(home: HomeOption = None) -> None:
    """Stop the curb: SIGTERM, then SIGKILL after 5 s. Exit 0 if it is not running."""
    paths = Paths.for_home(resolve_home(home))
    info = lifecycle.read_pidfile(paths.pid)
    if info is None:
        typer.echo("not running")
        return
    outcome = lifecycle.terminate(info.pid)
    paths.pid.unlink(missing_ok=True)
    typer.echo(
        {"stopped": "stopped", "killed": "killed after 5 s", "not-running": "not running"}[outcome]
    )


@app.command()
def status(
    home: HomeOption = None, as_json: Annotated[bool, typer.Option("--json")] = False
) -> None:
    """Show state. Exit 0 if running, 3 if not."""
    resolved = resolve_home(home)
    paths = Paths.for_home(resolved)
    info = lifecycle.read_pidfile(paths.pid)
    running = info is not None and lifecycle.pid_alive(info.pid) and lifecycle.health_ok(info.url)
    usage: dict[str, int] = {}
    if info is not None and running:
        try:
            cfg, _ = load_config(Path(info.config))
            paths = Paths.for_home(resolved, cfg)
            store = LimitStore(paths.state_db)
            for name, server in cfg.servers.items():
                limit = server.curb.limit
                if limit:
                    bucket = "global" if limit.scope == "global" else f"server:{name}"
                    usage[f"{bucket} (max {limit.max}/{limit.per})"] = store.usage(
                        bucket, limit.window_seconds
                    ).used
        except (EnvSubstitutionError, OSError, ValueError):
            pass  # status must work even when the config can no longer be loaded
    report = {
        "running": running,
        "home": str(resolved),
        "pid": info.pid if info and running else None,
        "url": f"{info.url}/mcp" if info and running else None,
        "uptime_seconds": int(time.time() - paths.pid.stat().st_mtime) if running else None,
        "limit_usage": usage,
        "backend_problems": [p.model_dump() for p in BackendHealth(paths.backends).read()]
        if running
        else [],
    }
    if as_json:
        typer.echo(json.dumps(report))
    else:
        typer.echo(f"home:    {report['home']}")
        if running:
            typer.echo(
                f"running: pid {report['pid']}, {report['url']}, up {report['uptime_seconds']}s"
            )
            for bucket, used in usage.items():
                typer.echo(f"limit:   {bucket}: {used} used")
            for problem in report["backend_problems"]:
                typer.echo(f"backend: {problem['server']}: {problem['error']}")
        else:
            typer.echo("not running")
    raise typer.Exit(0 if running else EXIT_NOT_RUNNING)


@app.command()
def check(config: ConfigOption, env_file: EnvFileOption = None) -> None:
    """Validate the config, connect to every backend and list each tool's classification."""
    cfg, redactor = _load(config, env_file)
    try:
        built = asyncio.run(build_server(cfg, redact=redactor.mask))
    except NamespaceError as err:
        typer.echo(f"error: {err}", err=True)
        raise typer.Exit(1) from err
    except Exception as err:  # backend unreachable, crashed on startup, ...
        typer.echo(f"error: {redactor.mask(str(err))}", err=True)
        raise typer.Exit(1) from err
    policy = PolicyEngine(cfg)
    rows = []
    for entry in built.tools:
        verdict = policy.classify(
            entry.server, entry.upstream, read_only=entry.read_only, destructive=entry.destructive
        )
        rows.append((entry.exposed, entry.server, entry.upstream, verdict.action, verdict.rule))
    header = ("EXPOSED", "SERVER", "UPSTREAM", "CLASS", "RULE")
    widths = [max(len(r[i]) for r in [header, *rows]) for i in range(5)]
    for row in [header, *rows]:
        typer.echo("  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip())
    if built.issues:
        typer.echo("")
        for server, error in built.issues.items():
            typer.echo(f"error: backend {server} is not served: {error}", err=True)
        typer.echo(
            f"\n{len(rows)} tools; {len(built.issues)} of {len(cfg.servers)} backends failed",
            err=True,
        )
        raise typer.Exit(1)
    typer.echo(f"\n{len(rows)} tools from {len(cfg.servers)} servers; config OK")


def _format(entry: AuditEntry) -> str:
    ok = "-" if entry.ok is None else ("ok" if entry.ok else "err")
    ms = "-" if entry.duration_ms is None else str(entry.duration_ms)
    when = datetime.fromisoformat(entry.ts).astimezone().strftime("%H:%M:%S")
    return f"{when}  {entry.decision:<15} {entry.server}.{entry.upstream}  {ok}  {ms}ms"


@app.command()
def audit(
    home: HomeOption = None,
    config: Annotated[
        Path | None, typer.Option("--config", "-c", help="Honour x-curb.audit_log.")
    ] = None,
    n: Annotated[int, typer.Option("--n", "-n", min=1, help="Number of entries.")] = 10,
    as_json: Annotated[bool, typer.Option("--json", help="Raw JSONL.")] = False,
    decision: Annotated[str | None, typer.Option(help="Only this decision, e.g. deny.")] = None,
    server: Annotated[str | None, typer.Option(help="Only this server.")] = None,
    since: Annotated[str | None, typer.Option(help="Only newer than e.g. 30m, 1h, 2d.")] = None,
    follow_: Annotated[
        bool, typer.Option("--follow", "-f", help="Keep printing new entries.")
    ] = False,
) -> None:
    """Print the last N audit entries (newest last). Reads the file; no server needed."""
    cfg = _load(config, None)[0] if config else None
    paths = Paths.for_home(resolve_home(home), cfg)
    try:
        window = parse_since(since) if since else None
    except ValueError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(2) from err
    for entry in read_entries(paths.audit, n=n, decision=decision, server=server, since=window):
        typer.echo(entry.model_dump_json() if as_json else _format(entry))
    if follow_:
        paths.audit.touch(mode=0o600)
        try:
            for line in follow(paths.audit):
                entry = AuditEntry.model_validate_json(line)
                if (decision and entry.decision != decision) or (server and entry.server != server):
                    continue
                typer.echo(line if as_json else _format(entry))
        except KeyboardInterrupt:
            pass


@app.command()
def reset(bucket: str, home: HomeOption = None) -> None:
    """Clear a rate-limit bucket (human-run), e.g. `server:jira` or `global`."""
    paths = Paths.for_home(resolve_home(home))
    removed = LimitStore(paths.state_db).reset(bucket)
    typer.echo(f"cleared {removed} recorded calls from {bucket}")


@app.command(name="open")
def open_audit(home: HomeOption = None) -> None:
    """Open the /audit page in the browser (the one-time token URL sets a cookie)."""
    paths = Paths.for_home(resolve_home(home))
    info = lifecycle.read_pidfile(paths.pid)
    if info is None or not lifecycle.pid_alive(info.pid):
        typer.echo("not running", err=True)
        raise typer.Exit(EXIT_NOT_RUNNING)
    token = paths.token.read_text(encoding="utf-8").strip()
    webbrowser.open(f"{info.url}/audit?token={token}")
    typer.echo(f"opened {info.url}/audit")


@app.command()
def version(
    latest: Annotated[
        bool, typer.Option("--latest", help="Also look up the latest release on PyPI.")
    ] = False,
) -> None:
    """Print the installed version; with --latest compare it to the newest release on PyPI."""
    current = installed_version()
    if not latest:
        typer.echo(current)
        return
    line, ok = describe(current)
    typer.echo(line)
    if not ok:
        raise typer.Exit(1)


@app.command()
def schema() -> None:
    """Print the JSON Schema of the config file."""
    typer.echo(json.dumps(config_schema(), indent=2))
