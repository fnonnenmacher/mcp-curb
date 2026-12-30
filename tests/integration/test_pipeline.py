from pathlib import Path
from typing import Literal

import pytest
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import ToolError

from mcp_curb.approval import ElicitationApprover
from mcp_curb.audit import AuditLog, read_entries
from mcp_curb.health import BackendHealth
from mcp_curb.limit import LimitStore
from mcp_curb.server import Controls, build_server
from mcp_curb.settings import Config
from tests.integration.mocks import annotated, jira_like

CONFIG = {
    "servers": {
        "jira": {
            "url": "http://unused",
            "x-curb": {
                "allow": ["get_*"],
                "deny": ["delete_*"],
                "risky": ["*"],
                "limit": {"max": 2, "per": "1h"},
            },
        },
        "ann": {"url": "http://unused"},
    },
    "x-curb": {"unclassified": "risky"},
}


def controls(tmp_path: Path, on_no_elicit: Literal["deny", "allow"] = "deny") -> Controls:
    return Controls(
        limits=LimitStore(tmp_path / "state.db"),
        approver=ElicitationApprover(on_no_elicit),
        audit=AuditLog(tmp_path / "audit.jsonl"),
        health=BackendHealth(tmp_path / "backends.json"),
    )


async def accepting(response, message, params, context):
    return ElicitResult(action="accept", content={"value": True})


async def declining(response, message, params, context):
    return ElicitResult(action="decline")


async def make(tmp_path: Path, **kwargs):
    cfg = Config.model_validate(CONFIG)
    return await build_server(
        cfg, {"jira": jira_like(), "ann": annotated()}, controls(tmp_path, **kwargs)
    )


async def test_deny_is_hidden_and_rejected(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy", elicitation_handler=accepting) as client:
        names = {t.name for t in await client.list_tools()}
        assert "jira_delete_issue" not in names
        assert "jira_get_issue" in names
        with pytest.raises(ToolError, match="denied by policy"):
            await client.call_tool("jira_delete_issue", {"key": "A-1"})
    assert read_entries(tmp_path / "audit.jsonl")[-1].decision == "deny"


async def test_allow_needs_no_approval(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy") as client:  # no elicitation support at all
        assert (await client.call_tool("jira_get_issue", {"key": "A-1"})).data == "issue A-1"
    entry = read_entries(tmp_path / "audit.jsonl")[-1]
    assert (entry.decision, entry.upstream, entry.ok) == ("allow", "jira_get_issue", True)


async def test_risky_accepted_then_rate_limited(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy", elicitation_handler=accepting) as client:
        args = {"key": "A-1", "summary": "x"}
        for _ in range(2):
            assert (await client.call_tool("jira_update_issue", args)).data.startswith("updated")
        with pytest.raises(ToolError, match="rate limit"):
            await client.call_tool("jira_update_issue", args)
    decisions = [e.decision for e in read_entries(tmp_path / "audit.jsonl")]
    assert decisions == ["risky-approved", "risky-approved", "limit-exceeded"]


async def test_limit_survives_restart(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy", elicitation_handler=accepting) as client:
        for _ in range(2):
            await client.call_tool("jira_update_issue", {"key": "k", "summary": "s"})
    restarted = await make(tmp_path)
    async with Client(restarted.app, mode="legacy", elicitation_handler=accepting) as client:
        with pytest.raises(ToolError, match="rate limit"):
            await client.call_tool("jira_update_issue", {"key": "k", "summary": "s"})


async def test_declined_does_not_count_against_limit(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy", elicitation_handler=declining) as client:
        for _ in range(3):
            with pytest.raises(ToolError, match="not approved"):
                await client.call_tool("jira_update_issue", {"key": "k", "summary": "s"})
    assert built and LimitStore(tmp_path / "state.db").usage("server:jira", 3600).used == 0


async def test_client_without_elicitation_is_denied_by_default(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy") as client:
        with pytest.raises(ToolError, match="not approved"):
            await client.call_tool("jira_update_issue", {"key": "k", "summary": "s"})


async def test_on_no_elicit_allow(tmp_path: Path) -> None:
    built = await make(tmp_path, on_no_elicit="allow")
    async with Client(built.app, mode="legacy") as client:
        result = await client.call_tool("jira_update_issue", {"key": "k", "summary": "s"})
        assert result.data.startswith("updated")


async def test_annotation_fallback_and_unclassified(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy") as client:  # readOnlyHint tool needs no elicitation
        assert (await client.call_tool("ann_lookup", {"name": "x"})).data == "found x"
        with pytest.raises(ToolError, match="not approved"):
            await client.call_tool("ann_purge", {"name": "x"})


async def test_arguments_are_redacted_in_audit(tmp_path: Path) -> None:
    built = await make(tmp_path)
    async with Client(built.app, mode="legacy", elicitation_handler=accepting) as client:
        await client.call_tool("jira_update_issue", {"key": "k", "summary": "password=hunter2"})
    entry = read_entries(tmp_path / "audit.jsonl")[-1]
    assert len(entry.args_sha256) == 64
