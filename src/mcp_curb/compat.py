"""The FastMCP internals the curb has to touch, kept in one place so API churn stays local."""

from fastmcp import Context

_CONTINUATION_FIELDS = ("inputResponses", "requestState")


def is_modern_era(context: Context) -> bool:
    """True on 2026-07-28+ connections, which have no server-to-client request back-channel."""
    return context._is_modern_protocol()


def drop_continuation(context: Context) -> None:
    """Remove the curb's own approval round (``inputResponses`` / ``requestState``) from the
    in-flight request. The proxy layer relays these fields to the backend, which must see a plain
    call and never the curb's sealed state."""
    request_context = context.request_context
    if request_context is None:
        return
    srctx = request_context._srctx
    if srctx.params is not None:
        srctx.params = {k: v for k, v in srctx.params.items() if k not in _CONTINUATION_FIELDS}
