import json

from fastmcp.client.elicitation import ElicitResult

from mcp_curb.approval import ApprovalCall, ElicitationApprover


def call(tool: str = "jira_update_issue", args: str = "abc") -> ApprovalCall:
    return ApprovalCall(server="jira", tool=tool, args_sha256=args, summary="{}")


def state(nonce: str = "n1", tool: str = "jira_update_issue", args: str = "abc") -> str:
    return json.dumps({"tool": tool, "args": args, "nonce": nonce})


ACCEPT = ElicitResult(action="accept", content={"approve": True})


def test_accepts_matching_state_and_answer() -> None:
    assert ElicitationApprover()._verify(call(), state(), ACCEPT) == "accept"


def test_unchecked_box_or_decline_is_a_decline() -> None:
    approver = ElicitationApprover()
    no = ElicitResult(action="accept", content={"approve": False})
    assert approver._verify(call(), state("a"), no) == "decline"
    assert approver._verify(call(), state("b"), ElicitResult(action="decline")) == "decline"
    assert approver._verify(call(), state("c"), ElicitResult(action="cancel")) == "decline"


def test_state_is_single_use() -> None:
    approver = ElicitationApprover()
    assert approver._verify(call(), state("once"), ACCEPT) == "accept"
    assert approver._verify(call(), state("once"), ACCEPT) == "decline"  # replay


def test_state_for_another_call_is_refused() -> None:
    approver = ElicitationApprover()
    assert approver._verify(call(tool="jira_delete_issue"), state("x"), ACCEPT) == "decline"
    assert approver._verify(call(args="other"), state("y"), ACCEPT) == "decline"


def test_missing_or_garbage_state_is_refused() -> None:
    approver = ElicitationApprover()
    assert approver._verify(call(), None, ACCEPT) == "decline"
    assert approver._verify(call(), "not json", ACCEPT) == "decline"
    assert approver._verify(call(), json.dumps({"tool": "x"}), ACCEPT) == "decline"


def test_no_context_follows_on_no_elicit() -> None:
    import asyncio

    assert asyncio.run(ElicitationApprover().request(call())) == "unsupported"
    assert asyncio.run(ElicitationApprover("allow").request(call())) == "accept"
