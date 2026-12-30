"""Human approval. Elicitation is the only implementation; the seam is ``Approver``.

Two protocol eras, one approver:

* handshake era: the server sends ``elicitation/create`` mid-call and awaits the answer;
* 2026-07-28 era (multi-round-trip requests, SEP-2322): there is no back-channel, so the first
  ``tools/call`` ends with an ``InputRequiredResult`` carrying the question and a ``requestState``;
  the client retries the same call with the answer, and only then does the tool run.
"""

import json
import secrets
import time
from typing import Any, Literal, Protocol, runtime_checkable

import mcp.types as mt
from fastmcp import Context
from pydantic import BaseModel, ConfigDict

from mcp_curb.compat import is_modern_era

Decision = Literal["accept", "decline", "unsupported"]

APPROVE_KEY = "approve"
STATE_TTL_SECONDS = 120.0


class ApprovalCall(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    server: str
    tool: str  # exposed name
    args_sha256: str = ""  # digest of the raw arguments the user is approving
    summary: str  # redacted, size-capped argument preview
    context: Any = None  # the FastMCP request context carrying the client session


class NeedsInput(BaseModel):
    """The call must end now with this multi-round-trip result; the client will retry it."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    result: mt.InputRequiredResult


@runtime_checkable
class Approver(Protocol):
    async def request(self, call: ApprovalCall) -> Decision | NeedsInput: ...


class _ConsumedNonces:
    """Each approval round may be redeemed once, so a client cannot replay one accepted retry
    (same requestState, same answer) to run the call again without asking."""

    def __init__(self) -> None:
        self._seen: dict[str, float] = {}

    def consume(self, nonce: str) -> bool:
        now = time.monotonic()
        self._seen = {n: exp for n, exp in self._seen.items() if exp > now}
        if nonce in self._seen:
            return False
        self._seen[nonce] = now + 2 * STATE_TTL_SECONDS
        return True


class ElicitationApprover:
    """Asks the user through the agent's client.

    Not authenticated: a scripted client can auto-accept, which is why risky calls are also rate
    limited inside the curb. ``requestState`` is sealed and bound to the request by the MCP SDK
    (AES-GCM, expiry, tool and argument digest, audience); on top of that the state names the
    approved call and carries a single-use nonce, both checked again on the retry.
    """

    def __init__(self, on_no_elicit: Literal["deny", "allow"] = "deny") -> None:
        self.on_no_elicit = on_no_elicit
        self._nonces = _ConsumedNonces()

    async def request(self, call: ApprovalCall) -> Decision | NeedsInput:
        context: Context | None = call.context
        if context is None:
            return self._unsupported()
        if is_modern_era(context):
            return self._multi_round_trip(call, context)
        return await self._push(call, context)

    @staticmethod
    def _message(call: ApprovalCall) -> str:
        return f"Allow {call.tool} on {call.server}?\nArguments: {call.summary}"

    async def _push(self, call: ApprovalCall, context: Context) -> Decision:
        try:
            result = await context.elicit(self._message(call), bool)
        except Exception:  # client without elicitation support raises from the SDK
            return self._unsupported()
        if result.action == "accept" and result.data is True:
            return "accept"
        return "decline"

    def _multi_round_trip(self, call: ApprovalCall, context: Context) -> Decision | NeedsInput:
        responses = context.input_responses
        if responses is not None and APPROVE_KEY in responses:
            return self._verify(call, context.request_state, responses[APPROVE_KEY])
        if not self._client_can_elicit(context):
            return self._unsupported()
        nonce = secrets.token_urlsafe(16)
        state = json.dumps(
            {"tool": call.tool, "args": call.args_sha256, "nonce": nonce}, separators=(",", ":")
        )
        question = mt.ElicitRequest(
            params=mt.ElicitRequestFormParams(
                message=self._message(call),
                requested_schema={
                    "type": "object",
                    "properties": {
                        "approve": {
                            "type": "boolean",
                            "title": "Approve this call",
                            "default": False,
                        }
                    },
                    "required": ["approve"],
                },
            )
        )
        return NeedsInput(
            result=mt.InputRequiredResult(
                input_requests={APPROVE_KEY: question}, request_state=state
            )
        )

    def _verify(self, call: ApprovalCall, state: str | None, answer: Any) -> Decision:
        try:
            claims = json.loads(state or "")
            nonce = claims["nonce"]
            same_call = claims["tool"] == call.tool and claims["args"] == call.args_sha256
        except (ValueError, KeyError, TypeError):
            return "decline"
        if not same_call or not isinstance(nonce, str) or not self._nonces.consume(nonce):
            return "decline"
        action = getattr(answer, "action", None)
        content = getattr(answer, "content", None) or {}
        if action == "accept" and content.get("approve") is True:
            return "accept"
        return "decline"

    @staticmethod
    def _client_can_elicit(context: Context) -> bool:
        try:
            caps = context.session.client_capabilities
        except RuntimeError:
            return False
        return caps is not None and caps.elicitation is not None

    def _unsupported(self) -> Decision:
        return "accept" if self.on_no_elicit == "allow" else "unsupported"
