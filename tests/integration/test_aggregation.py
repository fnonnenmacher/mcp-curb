import pytest
from fastmcp import Client

from mcp_curb.namespacing import NamespaceError
from mcp_curb.server import build_server
from mcp_curb.settings import Config
from tests.integration.mocks import annotated, jira_like


def config(**servers: dict) -> Config:
    return Config.model_validate({"servers": servers})


async def test_aggregates_and_namespaces_without_stutter() -> None:
    cfg = config(jira={"url": "http://unused"}, tools={"url": "http://unused"})
    built = await build_server(cfg, {"jira": jira_like(), "tools": annotated()})
    async with Client(built.app) as client:
        names = {t.name for t in await client.list_tools()}
        assert names == {
            "jira_get_issue",
            "jira_update_issue",
            "jira_delete_issue",
            "tools_lookup",
            "tools_purge",
        }
        result = await client.call_tool("jira_get_issue", {"key": "A-1"})
        assert result.data == "issue A-1"
        result = await client.call_tool("tools_lookup", {"name": "x"})
        assert result.data == "found x"
    assert {(e.exposed, e.upstream) for e in built.tools if e.server == "jira"} == {
        ("jira_get_issue", "jira_get_issue"),
        ("jira_update_issue", "update_issue"),
        ("jira_delete_issue", "delete_issue"),
    }


async def test_namespace_override_and_empty_namespace() -> None:
    cfg = config(
        a={"url": "http://unused", "x-curb": {"namespace": "tix"}},
        b={"url": "http://unused", "x-curb": {"namespace": ""}},
    )
    built = await build_server(cfg, {"a": jira_like(), "b": annotated()})
    async with Client(built.app) as client:
        names = {t.name for t in await client.list_tools()}
    assert "tix_update_issue" in names
    assert "lookup" in names


async def test_collision_is_startup_error() -> None:
    cfg = config(
        a={"url": "http://unused", "x-curb": {"namespace": ""}},
        b={"url": "http://unused", "x-curb": {"namespace": ""}},
    )
    with pytest.raises(NamespaceError, match="collision"):
        await build_server(cfg, {"a": jira_like(), "b": jira_like()})
