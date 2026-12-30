"""Approval on the 2026-07-28 era: no back-channel, the call ends with InputRequiredResult and
the client retries it with the answer (SEP-2322)."""

from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import ToolError

from mcp_curb.audit import read_entries
from mcp_curb.server import build_server
from mcp_curb.settings import Config
from tests.integration.mocks import annotated, jira_like
from tests.integration.test_pipeline import CONFIG, controls

ARGS = {"key": "A-1", "summary": "x"}


async def make(tmp_path: Path, **kwargs):
    cfg = Config.model_validate(CONFIG)
    return await build_server(
        cfg, {"jira": jira_like(), "ann": annotated()}, controls(tmp_path, **kwargs)
    )


def answering(approve: bool, seen: list[str] | None = None):
    async def handler(message, response_type, params, context):
        if seen is not None:
            seen.append(message)
        if not approve:
            return ElicitResult(action="decline")
        return ElicitResult(action="accept", content={"approve": True})

    return handler


async def test_modern_client_approves_through_multi_round_trip(tmp_path: Path) -> None:
    built = await make(tmp_path)
    seen: list[str] = []
    async with Client(built.app, elicitation_handler=answering(True, seen)) as client:
        result = await client.call_tool("jira_update_issue", ARGS)
        assert result.data == "updated A-1: x"
    assert len(seen) == 1
    assert "jira_update_issue" in seen[0]
    entries = read_entries(tmp_path / "audit.jsonl")
    assert [e.decision for e in entries] == ["risky-approved"]  # one entry, after the retry


async def test_modern_decline_refuses_and_does_not_count(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, elicitation_handler=answering(False)) as client:
        with pytest.raises(ToolError, match="not approved"):
            await client.call_tool("jira_update_issue", ARGS)
    assert [e.decision for e in read_entries(tmp_path / "audit.jsonl")] == ["risky-denied"]
    from mcp_curb.limit import LimitStore

    assert LimitStore(tmp_path / "state.db").usage("server:jira", 3600).used == 0


async def test_modern_rate_limit_still_applies(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, elicitation_handler=answering(True)) as client:
        for _ in range(2):
            await client.call_tool("jira_update_issue", ARGS)
        with pytest.raises(ToolError, match="rate limit"):
            await client.call_tool("jira_update_issue", ARGS)


async def test_modern_client_without_elicitation_falls_back(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app) as client:
        with pytest.raises(ToolError, match="not approved"):
            await client.call_tool("jira_update_issue", ARGS)
    allowed = await make(tmp_path, on_no_elicit="allow")
    async with Client(allowed.app) as client:
        assert (await client.call_tool("jira_update_issue", ARGS)).data.startswith("updated")


async def test_allow_tools_never_ask(tmp_path: Path) -> None:
    built = await make(tmp_path)
    seen: list[str] = []
    async with Client(built.app, elicitation_handler=answering(True, seen)) as client:
        await client.call_tool("jira_get_issue", {"key": "A-1"})
    assert seen == []
