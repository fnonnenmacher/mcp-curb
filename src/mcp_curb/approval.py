"""Human approval. Elicitation is the only implementation; the seam is ``Approver``."""

from typing import Any, Literal, Protocol, runtime_checkable

from fastmcp import Context
from pydantic import BaseModel, ConfigDict

Decision = Literal["accept", "decline", "unsupported"]


class ApprovalCall(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    server: str
    tool: str  # exposed name
    summary: str  # redacted, size-capped argument preview
    context: Any = None  # the FastMCP request context carrying the client session


@runtime_checkable
class Approver(Protocol):
    async def request(self, call: ApprovalCall) -> Decision: ...


class ElicitationApprover:
    """Asks the user through the agent's client.

    Works on handshake-era connections; modern-era (2026-07-28) connections have no
    server-initiated requests and fall back to ``on_no_elicit``. Not authenticated: a scripted
    client can auto-accept, which is why risky calls are also rate limited inside the curb."""

    def __init__(self, on_no_elicit: Literal["deny", "allow"] = "deny") -> None:
        self.on_no_elicit = on_no_elicit

    async def request(self, call: ApprovalCall) -> Decision:
        context: Context | None = call.context
        if context is None:
            return self._unsupported()
        message = f"Allow {call.tool} on {call.server}?\nArguments: {call.summary}"
        try:
            result = await context.elicit(message, bool)
        except Exception:  # client without elicitation support raises from the SDK
            return self._unsupported()
        if result.action == "accept" and result.data is True:
            return "accept"
        return "decline"

    def _unsupported(self) -> Decision:
        return "accept" if self.on_no_elicit == "allow" else "unsupported"
