"""Stable, collision-free exposed tool names: ``<namespace>_<tool>``."""

import re
from collections.abc import Iterable, Mapping

from pydantic import BaseModel

MAX_NAME_LENGTH = 64  # strictest common client limit
_VALID = re.compile(r"[a-z0-9_-]+")


class NamespaceError(ValueError):
    """Startup error for invalid or colliding exposed names."""


class ToolEntry(BaseModel, frozen=True):
    exposed: str
    server: str
    upstream: str
    read_only: bool | None = None
    destructive: bool | None = None


def namespace_for(server: str, override: str | None) -> str:
    return server if override is None else override


def exposed_name(namespace: str, tool: str) -> str:
    """Prefix ``tool`` with ``namespace`` unless it already starts with ``<namespace>_``."""
    if namespace == "" or tool.startswith(f"{namespace}_"):
        return tool
    return f"{namespace}_{tool}"


def build_mapping(servers: Mapping[str, tuple[str, Iterable[str]]]) -> list[ToolEntry]:
    """Map every upstream tool to its exposed name.

    ``servers`` maps a server key to ``(namespace, upstream tool names)``. Raises
    ``NamespaceError`` for invalid names, names over 64 characters and collisions.
    """
    seen: dict[str, ToolEntry] = {}
    for server, (namespace, tools) in servers.items():
        for tool in tools:
            name = exposed_name(namespace, tool)
            if not _VALID.fullmatch(name):
                raise NamespaceError(
                    f"{server}: tool {tool!r} exposes as {name!r}, which is not [a-z0-9_-]"
                )
            if len(name) > MAX_NAME_LENGTH:
                raise NamespaceError(
                    f"{server}: exposed name {name!r} is {len(name)} characters "
                    f"(max {MAX_NAME_LENGTH}); set a shorter x-curb.namespace for this server"
                )
            entry = ToolEntry(exposed=name, server=server, upstream=tool)
            if name in seen:
                other = seen[name]
                raise NamespaceError(
                    f"collision on {name!r}: {other.server} ({other.upstream}) and "
                    f"{server} ({tool}); set x-curb.namespace on one of them"
                )
            seen[name] = entry
    return list(seen.values())
