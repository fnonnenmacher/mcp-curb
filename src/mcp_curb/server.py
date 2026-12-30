"""Builds the aggregating FastMCP server. All FastMCP specifics live in this module."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from fastmcp import Client, FastMCP
from fastmcp.client.transports import SSETransport, StdioTransport, StreamableHttpTransport
from fastmcp.server import create_proxy
from fastmcp.server.providers.proxy import ProxyClient
from mcp.server.request_state import RequestStateSecurity
from pydantic import BaseModel, ConfigDict

from mcp_curb.approval import STATE_TTL_SECONDS, Approver
from mcp_curb.audit import AuditLog
from mcp_curb.health import BackendHealth
from mcp_curb.limit import LimitStore
from mcp_curb.middleware import CurbMiddleware
from mcp_curb.namespacing import ToolEntry, build_mapping, namespace_for
from mcp_curb.policy import PolicyEngine
from mcp_curb.settings import Config, ServerConfig

# A backend target: a transport/URL for real servers, or a FastMCP instance (in-memory, tests).
Target = Any


class Controls(BaseModel):
    """The collaborators of the request pipeline (constructor injection, no patching)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    limits: LimitStore
    approver: Approver
    audit: AuditLog
    health: BackendHealth


class CurbServer(BaseModel):
    """The built server plus the exposed-name mapping needed by policy and ``curb check``."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    app: FastMCP
    tools: list[ToolEntry]
    issues: dict[str, str] = {}  # server -> why its tools are not served


def backend_target(server: ServerConfig) -> Target:
    """Transport for one backend. Stdio backends get only their explicit env plus the SDK's
    minimal safe base (PATH, HOME, LANG, ...); the curb's own environment is not inherited."""
    if server.command is not None:
        return StdioTransport(
            command=server.command, args=server.args, env=server.env, cwd=server.cwd
        )
    if server.url is None:  # unreachable: ServerConfig enforces exactly one transport
        raise ValueError("server has neither command nor url")
    if server.type == "sse":
        return SSETransport(url=server.url, headers=server.headers)
    return StreamableHttpTransport(url=server.url, headers=server.headers)


def _lister(proxy: FastMCP) -> Callable[[], Awaitable[None]]:
    async def list_tools() -> None:
        async with Client(proxy, mode="auto") as client:
            await client.list_tools()

    return list_tools


async def build_server(
    config: Config,
    targets: Mapping[str, Target] | None = None,
    controls: Controls | None = None,
    redact: Callable[[str], str] = str,
) -> CurbServer:
    """Connect to every backend, compute exposed names, mount the namespaced proxies.

    ``targets`` overrides the transport per server key (used by tests for in-memory backends).
    Without ``controls`` the server is a plain pass-through aggregator. A backend whose listing
    fails is reported in ``CurbServer.issues`` (error text passed through ``redact``) and not
    mounted, so the other backends keep working and nothing from it can bypass policy later.
    """
    resolved = {
        name: (targets or {}).get(name) or backend_target(server)
        for name, server in config.servers.items()
    }

    # List every backend through the very proxy that will serve it, so that startup, `check` and
    # the live server share one code path. ``mode="auto"`` lets the proxy negotiate the protocol
    # with each backend (falling back to the initialize handshake for older servers) instead of
    # mirroring the front connection's era, which breaks pre-2026 backends.
    proxies: dict[str, FastMCP] = {}
    diagnose: dict[str, Callable[[], Awaitable[None]]] = {}
    upstream_tools: dict[str, list[str]] = {}
    hints: dict[tuple[str, str], tuple[bool | None, bool | None]] = {}
    issues: dict[str, str] = {}
    for name, target in resolved.items():
        # "raise": the proxy otherwise swallows its own provider error and lists nothing, which
        # would be indistinguishable from a backend that simply has no tools.
        # forward_incoming_headers=False: the agent's HTTP headers must never reach a backend, or
        # the agent could override the configured credentials and a front's Mcp-Protocol-Version
        # would break older servers. Backends get only the headers from the config.
        proxy = create_proxy(
            ProxyClient(target, mode="auto", forward_incoming_headers=False),
            provider_error_strategy="raise",
        )
        try:
            async with Client(proxy, mode="auto") as client:
                tools = await client.list_tools()
        except Exception as err:
            issues[name] = redact(f"tools/list failed: {err}")
            continue
        proxies[name] = proxy
        diagnose[name] = _lister(proxy)
        upstream_tools[name] = [tool.name for tool in tools]
        for tool in tools:
            annotations = tool.annotations
            hints[(name, tool.name)] = (
                annotations.read_only_hint if annotations else None,
                annotations.destructive_hint if annotations else None,
            )

    namespaces = {
        name: namespace_for(name, server.curb.namespace) for name, server in config.servers.items()
    }
    entries = [
        e.model_copy(
            update={
                "read_only": hints[(e.server, e.upstream)][0],
                "destructive": hints[(e.server, e.upstream)][1],
            }
        )
        for e in build_mapping({n: (namespaces[n], upstream_tools[n]) for n in proxies})
    ]

    # requestState of multi-round-trip approvals is sealed under a per-process key: a pending
    # approval does not survive a restart, and the SDK binds it to the tool, its arguments and
    # an expiry.
    app: FastMCP = FastMCP(
        "mcp-curb",
        request_state_security=RequestStateSecurity.ephemeral(
            ttl=STATE_TTL_SECONDS, audience="mcp-curb"
        ),
    )
    for name, proxy in proxies.items():  # a backend that failed to list is not mounted
        namespace = namespaces[name]
        # FastMCP prefixes every tool; strip the prefix first where upstream already has it.
        renames = {
            e.upstream: e.upstream.removeprefix(f"{namespace}_")
            for e in entries
            if e.server == name and namespace and e.upstream.startswith(f"{namespace}_")
        }
        app.mount(proxy, namespace=namespace or None, tool_names=renames or None)
    if controls is not None:
        app.add_middleware(
            CurbMiddleware(
                config=config,
                tools=entries,
                policy=PolicyEngine(config),
                limits=controls.limits,
                approver=controls.approver,
                audit=controls.audit,
                health=controls.health,
                diagnose=diagnose,
                redact=redact,
            )
        )
        controls.health.replace(issues)
    return CurbServer(app=app, tools=entries, issues=issues)
