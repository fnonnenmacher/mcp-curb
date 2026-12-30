"""Builds the aggregating FastMCP server. All FastMCP specifics live in this module."""

from collections.abc import Mapping
from typing import Any

from fastmcp import Client, FastMCP
from fastmcp.client.transports import SSETransport, StdioTransport, StreamableHttpTransport
from fastmcp.server import create_proxy
from pydantic import BaseModel, ConfigDict

from mcp_curb.namespacing import ToolEntry, build_mapping, namespace_for
from mcp_curb.settings import Config, ServerConfig

# A backend target: a transport/URL for real servers, or a FastMCP instance (in-memory, tests).
Target = Any


class CurbServer(BaseModel):
    """The built server plus the exposed-name mapping needed by policy and ``curb check``."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    app: FastMCP
    tools: list[ToolEntry]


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


async def build_server(config: Config, targets: Mapping[str, Target] | None = None) -> CurbServer:
    """Connect to every backend, compute exposed names, mount the namespaced proxies.

    ``targets`` overrides the transport per server key (used by tests for in-memory backends).
    """
    resolved = {
        name: (targets or {}).get(name) or backend_target(server)
        for name, server in config.servers.items()
    }

    upstream_tools: dict[str, list[str]] = {}
    for name, target in resolved.items():
        async with Client(target) as client:
            upstream_tools[name] = [tool.name for tool in await client.list_tools()]

    namespaces = {
        name: namespace_for(name, server.curb.namespace) for name, server in config.servers.items()
    }
    entries = build_mapping({name: (namespaces[name], upstream_tools[name]) for name in resolved})

    app: FastMCP = FastMCP("mcp-curb")
    for name, target in resolved.items():
        namespace = namespaces[name]
        # FastMCP prefixes every tool; strip the prefix first where upstream already has it.
        renames = {
            e.upstream: e.upstream.removeprefix(f"{namespace}_")
            for e in entries
            if e.server == name and namespace and e.upstream.startswith(f"{namespace}_")
        }
        app.mount(create_proxy(target), namespace=namespace or None, tool_names=renames or None)
    return CurbServer(app=app, tools=entries)
