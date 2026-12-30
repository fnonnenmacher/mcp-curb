import stat
from pathlib import Path

import pytest

from mcp_curb.home import resolve_home


def test_flag_beats_env_beats_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    env = {"MCP_CURB_HOME": str(tmp_path / "env")}
    assert resolve_home(tmp_path / "flag", env) == tmp_path / "flag"
    assert resolve_home(None, env) == tmp_path / "env"
    assert resolve_home(None, {}) == tmp_path / "h" / ".local" / "state" / "mcp-curb"


def test_created_with_mode_0700(tmp_path: Path) -> None:
    home = resolve_home(tmp_path / "new", {})
    assert stat.S_IMODE(home.stat().st_mode) == 0o700
