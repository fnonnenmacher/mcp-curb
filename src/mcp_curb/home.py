"""Curb home: the one directory holding all state (audit log, limit store, pid, log, token)."""

import os
from collections.abc import Mapping
from pathlib import Path

ENV_VAR = "MCP_CURB_HOME"


def resolve_home(flag: Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """``--home`` beats ``MCP_CURB_HOME`` beats ``~/.local/state/mcp-curb``. Created with 0700."""
    env = os.environ if environ is None else environ
    if flag is not None:
        home = flag
    elif env.get(ENV_VAR):
        home = Path(env[ENV_VAR])
    else:
        home = Path.home() / ".local" / "state" / "mcp-curb"
    home = home.expanduser()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    return home
