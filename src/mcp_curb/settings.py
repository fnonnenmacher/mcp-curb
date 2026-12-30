"""Strict Pydantic models for ``mcp.json``.

The shape is a superset of the GitHub Copilot / VS Code MCP config: removing every ``x-curb`` key
leaves a valid plain MCP config. Unknown keys are rejected, except ``x-*`` extension keys.
"""

import json
import re
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mcp_curb.env import EnvSubstitutionError, Redactor, load_environment, resolve_tree

Action = Literal["allow", "risky", "deny"]

_DURATION = re.compile(r"(\d+)([smhd])")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> int:
    """``"30s"``, ``"10m"``, ``"1h"``, ``"2d"`` to seconds."""
    match = _DURATION.fullmatch(text)
    if match is None or int(match.group(1)) == 0:
        raise ValueError(f"invalid duration {text!r}, expected e.g. '30s', '10m', '1h', '1d'")
    return int(match.group(1)) * _UNIT_SECONDS[match.group(2)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_extension_keys(cls, data: Any) -> Any:
        """``x-*`` keys other than ``x-curb`` belong to other tools and are ignored."""
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if not (k.startswith("x-") and k != "x-curb")}
        return data


class Limit(_Strict):
    """Sliding-window rate limit for risky calls."""

    max: int = Field(gt=0, description="Maximum executed risky calls inside the window.")
    per: str = Field(default="1h", description="Window length: Ns, Nm, Nh or Nd.")
    scope: Literal["server", "global"] = Field(
        default="server", description="`global` shares one bucket across all servers."
    )

    @model_validator(mode="after")
    def _check_per(self) -> Self:
        parse_duration(self.per)
        return self

    @property
    def window_seconds(self) -> int:
        return parse_duration(self.per)


class ServerCurb(_Strict):
    """Per-server policy. Patterns are globs on the un-prefixed upstream tool name."""

    namespace: str | None = Field(
        default=None,
        pattern=r"^[a-z0-9_-]*$",
        max_length=40,
        description="Tool prefix; defaults to the server key, empty exposes names unchanged.",
    )
    preset: Literal["atlassian"] | None = Field(
        default=None, description="Default read/write lists, overridden list by list."
    )
    allow: list[str] = Field(default=[], description="Globs for tools that run without approval.")
    deny: list[str] = Field(default=[], description="Globs for tools that are hidden and rejected.")
    risky: list[str] = Field(
        default=[], description="Globs for tools needing approval and counting against `limit`."
    )
    limit: Limit | None = Field(default=None, description="Rate limit for risky calls.")

    @model_validator(mode="after")
    def _check_patterns(self) -> Self:
        for pattern in (*self.allow, *self.deny, *self.risky):
            if not pattern:
                raise ValueError("empty glob pattern")
        return self


class Listen(_Strict):
    host: str = Field(default="127.0.0.1", description="Bind address; non-loopback needs a flag.")
    port: int = Field(default=8765, ge=1, le=65535, description="TCP port.")


class GlobalCurb(_Strict):
    listen: Listen = Listen()
    unclassified: Action = Field(
        default="risky", description="Class of tools that match no rule or annotation."
    )
    on_no_elicit: Literal["deny", "allow"] = Field(
        default="deny", description="Behaviour when the client cannot be asked for approval."
    )
    audit_log: str | None = Field(default=None, description="Override the audit log path.")
    state_db: str | None = Field(default=None, description="Override the limit store path.")


class ServerConfig(_Strict):
    """One backend: stdio (``command``) or remote (``url``)."""

    type: Literal["stdio", "http", "sse"] | None = None
    command: str | None = None
    args: list[str] = []
    env: dict[str, str] = {}
    cwd: str | None = None
    url: str | None = None
    headers: dict[str, str] = {}
    curb: ServerCurb = Field(default=ServerCurb(), alias="x-curb")

    @model_validator(mode="after")
    def _check_transport(self) -> Self:
        if (self.command is None) == (self.url is None):
            raise ValueError("exactly one of 'command' (stdio) or 'url' (http/sse) is required")
        if self.command is not None and self.type not in (None, "stdio"):
            raise ValueError(f"'command' requires type 'stdio', got {self.type!r}")
        if self.url is not None and self.type == "stdio":
            raise ValueError("'url' cannot be used with type 'stdio'")
        return self

    @property
    def is_stdio(self) -> bool:
        return self.command is not None


class Config(_Strict):
    schema_: str | None = Field(default=None, alias="$schema")
    servers: dict[str, ServerConfig]
    inputs: list[Any] = []  # VS Code prompts; tolerated, never used
    curb: GlobalCurb = Field(default=GlobalCurb(), alias="x-curb")

    @model_validator(mode="before")
    @classmethod
    def _accept_mcp_servers_alias(cls, data: Any) -> Any:
        if isinstance(data, dict) and "mcpServers" in data:
            if "servers" in data:
                raise ValueError("use either 'servers' or 'mcpServers', not both")
            data = {("servers" if k == "mcpServers" else k): v for k, v in data.items()}
        return data


def config_schema() -> dict[str, Any]:
    return Config.model_json_schema(by_alias=True)


def load_config(
    path: Path, env_file: Path | None = None, environ: dict[str, str] | None = None
) -> tuple[Config, Redactor]:
    """Read, substitute environment variables, validate.

    Raises ``EnvSubstitutionError`` naming every unresolved variable and
    ``pydantic.ValidationError`` for invalid structure.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "mcpServers" in raw:
        raw = {("servers" if k == "mcpServers" else k): v for k, v in raw.items()}
    env = load_environment(env_file, environ)
    redactor = Redactor()
    missing: list[tuple[str, str]] = []
    if isinstance(raw, dict):
        for key, value in list(raw.items()):
            if key == "servers" and isinstance(value, dict):
                raw[key] = {
                    name: resolve_tree(server, env, f"servers.{name}", missing, redactor)
                    for name, server in value.items()
                }
            elif key == "x-curb":
                raw[key] = resolve_tree(value, env, "x-curb", missing, redactor)
    if missing:
        raise EnvSubstitutionError(missing)
    return Config.model_validate(raw), redactor
