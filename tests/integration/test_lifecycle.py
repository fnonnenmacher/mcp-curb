import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.auth import BearerAuth
from typer.testing import CliRunner

from mcp_curb import lifecycle
from mcp_curb.cli import app

MOCK = str(Path(__file__).parent / "mock_stdio.py")
runner = CliRunner()
ALL_INTERFACES = "0.0.0.0"  # noqa: S104


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    port = free_port()
    home = tmp_path / "home"
    monkeypatch.setenv("BACKEND_SECRET", "backend-only-secret")
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps(
            {
                "servers": {
                    "mock": {
                        "command": sys.executable,
                        "args": [MOCK],
                        "env": {"BACKEND_KEY": "${BACKEND_SECRET}"},
                        "x-curb": {"allow": ["*"]},
                    }
                },
                "x-curb": {"listen": {"port": port}},
            }
        )
    )
    yield config, home, port
    runner.invoke(app, ["stop", "--home", str(home)])


async def test_start_call_status_stop(setup) -> None:
    config, home, port = setup
    args = ["--config", str(config), "--home", str(home)]

    result = runner.invoke(app, ["start", *args])
    assert result.exit_code == 0, result.output
    assert f"http://127.0.0.1:{port}/mcp" in result.output

    again = runner.invoke(app, ["start", *args])  # idempotent
    assert again.exit_code == 0
    assert "already running" in again.output

    status = runner.invoke(app, ["status", "--home", str(home), "--json"])
    assert status.exit_code == 0
    assert json.loads(status.output)["running"] is True

    token = (home / "token").read_text().strip()
    assert oct((home / "token").stat().st_mode & 0o777) == "0o600"
    async with Client(f"http://127.0.0.1:{port}/mcp", auth=BearerAuth(token)) as client:
        names = {t.name for t in await client.list_tools()}
        assert "mock_read_env" in names
        secret = await client.call_tool("mock_read_env", {"name": "BACKEND_KEY"})
        assert secret.data == "backend-only-secret"  # reached the backend that configured it

    rows = runner.invoke(app, ["audit", "--home", str(home), "--json"])
    assert json.loads(rows.output.splitlines()[-1])["decision"] == "allow"
    assert "backend-only-secret" not in (home / "audit.jsonl").read_text()

    stopped = runner.invoke(app, ["stop", "--home", str(home)])
    assert stopped.exit_code == 0
    assert not (home / "curb.pid").exists()
    after = runner.invoke(app, ["status", "--home", str(home)])
    assert after.exit_code == 3


async def test_agent_side_never_sees_resolved_secret_in_unauthenticated_access(setup) -> None:
    config, home, port = setup
    assert (
        runner.invoke(app, ["start", "--config", str(config), "--home", str(home)]).exit_code == 0
    )
    with pytest.raises(Exception):  # noqa: B017
        async with Client(f"http://127.0.0.1:{port}/mcp") as client:
            await client.list_tools()


def test_port_taken_fails_clearly(setup) -> None:
    config, home, port = setup
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))
        s.listen()
        result = runner.invoke(app, ["start", "--config", str(config), "--home", str(home)])
    assert result.exit_code == 1
    assert "taken" in result.output


def test_stale_pid_file_is_removed(setup) -> None:
    config, home, port = setup
    home.mkdir(mode=0o700, parents=True)
    lifecycle.write_pidfile(
        home / "curb.pid",
        lifecycle.PidFile(pid=2**22 + 12345, config=str(config), url=f"http://127.0.0.1:{port}"),
    )
    result = runner.invoke(app, ["start", "--config", str(config), "--home", str(home)])
    assert result.exit_code == 0, result.output


def test_stop_when_not_running_is_ok(tmp_path: Path) -> None:
    result = runner.invoke(app, ["stop", "--home", str(tmp_path / "h")])
    assert result.exit_code == 0


def test_non_loopback_bind_refused_without_flag(tmp_path: Path) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps(
            {"servers": {"a": {"command": "x"}}, "x-curb": {"listen": {"host": ALL_INTERFACES}}}
        )
    )
    result = runner.invoke(app, ["serve", "--config", str(config), "--home", str(tmp_path / "h")])
    assert result.exit_code == 2
    assert "not loopback" in result.output


def test_missing_env_var_is_reported_at_startup(tmp_path: Path) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"servers": {"a": {"url": "${NOPE_URL}"}}}))
    result = runner.invoke(app, ["check", "--config", str(config)])
    assert result.exit_code == 2
    assert "NOPE_URL" in result.output


def test_check_lists_classification(tmp_path: Path) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps(
            {
                "servers": {
                    "mock": {
                        "command": sys.executable,
                        "args": [MOCK],
                        "x-curb": {"allow": ["read_*"]},
                    }
                }
            }
        )
    )
    # A real subprocess: CliRunner's fake stderr has no fileno, which stdio backends need.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "mcp_curb", "check", "--config", str(config)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "mock_read_env" in result.stdout
    assert "allow:read_*" in result.stdout
    assert "unclassified" in result.stdout
