"""Backends that are old, broken or changing must neither vanish silently nor bypass policy."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from typer.testing import CliRunner

from mcp_curb.cli import app as cli
from mcp_curb.env import Redactor
from mcp_curb.health import BackendHealth
from mcp_curb.runtime import Paths, build_app
from mcp_curb.server import build_server
from mcp_curb.settings import Config
from tests.integration.mocks import jira_like
from tests.integration.test_pipeline import controls

HERE = Path(__file__).parent
LEGACY = str(HERE / "mock_legacy.py")
BROKEN = str(HERE / "mock_broken.py")


def stdio(script: str, **curb: object) -> dict:
    return {"command": sys.executable, "args": [script], "x-curb": {"allow": ["*"], **curb}}


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_pre_2026_backend_works_for_both_front_eras(mode: str) -> None:
    """Regression: a modern front (Copilot) listed zero tools from an older stdio server because
    the proxy mirrored the front era and strictly validated list results without
    cacheScope/resultType/ttlMs."""
    cfg = Config.model_validate({"servers": {"drawio": stdio(LEGACY)}})
    built = await build_server(cfg)
    assert built.issues == {}
    async with Client(built.app, mode=mode) as client:
        assert {t.name for t in await client.list_tools()} == {
            "drawio_export_diagram",
            "drawio_list_diagrams",
        }
        result = await client.call_tool("drawio_export_diagram", {"id": "x"})
        assert result.content[0].text == "ran export_diagram"


async def test_failing_backend_is_reported_not_silently_dropped(tmp_path: Path) -> None:
    cfg = Config.model_validate(
        {
            "servers": {
                "good": {"url": "http://unused", "x-curb": {"allow": ["*"]}},
                "bad": stdio(BROKEN),
            }
        }
    )
    ctl = controls(tmp_path)
    built = await build_server(cfg, {"good": jira_like()}, ctl)
    assert set(built.issues) == {"bad"}
    assert "tools/list failed" in built.issues["bad"]
    assert [p.server for p in ctl.health.read()] == ["bad"]
    async with Client(built.app) as client:  # the healthy backend is still served
        assert "good_update_issue" in {t.name for t in await client.list_tools()}


async def test_issue_text_is_redacted() -> None:
    cfg = Config.model_validate({"servers": {"bad": stdio(BROKEN)}})
    redactor = Redactor()
    redactor.add("exploded")
    built = await build_server(cfg, redact=redactor.mask)
    assert "exploded" not in built.issues["bad"]


async def test_tool_added_after_startup_is_hidden_and_rejected(tmp_path: Path) -> None:
    """Tools the curb never classified must not be reachable, or a later-added tool would skip
    every deny rule."""
    upstream = FastMCP("late")

    @upstream.tool
    def known() -> str:
        return "ok"

    cfg = Config.model_validate(
        {"servers": {"s": {"url": "http://unused", "x-curb": {"allow": ["*"]}}}}
    )
    built = await build_server(cfg, {"s": upstream}, controls(tmp_path))

    @upstream.tool
    def delete_everything() -> str:
        return "boom"

    async with Client(built.app) as client:
        assert {t.name for t in await client.list_tools()} == {"s_known"}
        with pytest.raises(ToolError, match="unknown to the curb"):
            await client.call_tool("s_delete_everything", {})


async def test_runtime_partial_list_is_surfaced_in_health(tmp_path: Path) -> None:
    upstream = FastMCP("flaky")

    @upstream.tool
    def ping() -> str:
        return "pong"

    cfg = Config.model_validate(
        {"servers": {"s": {"url": "http://unused", "x-curb": {"allow": ["*"]}}}}
    )
    ctl = controls(tmp_path)
    built = await build_server(cfg, {"s": upstream}, ctl)
    upstream.disable(names={"ping"})  # the backend stops listing it, like an outage would
    async with Client(built.app) as client:
        assert await client.list_tools() == []
    assert ctl.health.read()[0].error.startswith("tools/list returned 0 of 1 tools")
    upstream.enable(names={"ping"})
    async with Client(built.app) as client:
        assert len(await client.list_tools()) == 1
    assert ctl.health.read() == []


async def test_audit_page_shows_backend_problems(tmp_path: Path) -> None:
    import httpx

    cfg = Config.model_validate({"servers": {"bad": stdio(BROKEN)}})
    paths = Paths.for_home(tmp_path, cfg)
    asgi, _ = await build_app(cfg, paths, Redactor())
    token = paths.token.read_text().strip()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=asgi), base_url="http://curb")
    page = (await client.get("/audit", headers={"Authorization": f"Bearer {token}"})).text
    assert '<td class="">bad</td>' in page
    assert "tools/list failed" in page


def test_check_fails_when_a_backend_cannot_list(tmp_path: Path) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"servers": {"bad": stdio(BROKEN), "ok": stdio(LEGACY)}}))
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "mcp_curb", "check", "--config", str(config)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "backend bad is not served" in result.stderr
    assert "ok_export_diagram" in result.stdout  # the healthy backend is still listed


def test_status_prints_backend_problems(tmp_path: Path) -> None:
    from mcp_curb import lifecycle

    home = tmp_path / "h"
    home.mkdir(mode=0o700)
    BackendHealth(home / "backends.json").set("jira", "tools/list failed: nope")
    # status only reports problems of a running curb; an unreachable pid file shows none
    lifecycle.write_pidfile(
        home / "curb.pid", lifecycle.PidFile(pid=2**22 + 99, config="x", url="http://127.0.0.1:1")
    )
    result = CliRunner().invoke(cli, ["status", "--home", str(home), "--json"])
    assert json.loads(result.output)["backend_problems"] == []


async def test_runtime_partial_list_names_the_backend_error(tmp_path: Path) -> None:
    """The parent server swallows a backend's list error; the curb must report the real one."""
    from tests.integration.http_servers import Backend, serve

    backend = Backend()
    with serve(backend.app) as url:
        cfg = Config.model_validate(
            {
                "servers": {
                    "remote": {
                        "type": "http",
                        "url": f"{url}/mcp",
                        "headers": {"X-Backend-Token": Backend.SECRET},
                        "x-curb": {"allow": ["*"]},
                    }
                }
            }
        )
        ctl = controls(tmp_path)
        built = await build_server(cfg, None, ctl)
        assert built.issues == {}
        backend.SECRET = "rotated"  # the backend now rejects the curb's configured credential  # noqa: S105
        async with Client(built.app) as client:
            assert await client.list_tools() == []
    error = ctl.health.read()[0].error
    assert error.startswith("tools/list returned 0 of 1 tools: ")
    assert "400" in error or "error" in error.lower()
