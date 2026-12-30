"""The request pipeline: classify, approve, rate limit, forward, audit."""

import time
from collections.abc import Sequence
from typing import Any

import mcp.types as mt
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools import Tool
from fastmcp.tools.base import InputRequiredToolResult, ToolResult

from mcp_curb.approval import ApprovalCall, Approver, NeedsInput
from mcp_curb.audit import AuditLog, Decision, digest_args, preview_args
from mcp_curb.compat import drop_continuation
from mcp_curb.limit import LimitStore
from mcp_curb.namespacing import ToolEntry
from mcp_curb.policy import Classification, PolicyEngine
from mcp_curb.settings import Config, Limit


class CurbMiddleware(Middleware):
    def __init__(
        self,
        *,
        config: Config,
        tools: Sequence[ToolEntry],
        policy: PolicyEngine,
        limits: LimitStore,
        approver: Approver,
        audit: AuditLog,
    ) -> None:
        self._limit_by_server: dict[str, Limit | None] = {
            name: server.curb.limit for name, server in config.servers.items()
        }
        self._tools = {entry.exposed: entry for entry in tools}
        self._policy = policy
        self._limits = limits
        self._approver = approver
        self._audit = audit

    def classify(self, entry: ToolEntry) -> Classification:
        return self._policy.classify(
            entry.server,
            entry.upstream,
            read_only=entry.read_only,
            destructive=entry.destructive,
        )

    def _bucket(self, server: str) -> tuple[str, Limit] | None:
        limit = self._limit_by_server.get(server)
        if limit is None:
            return None
        return ("global" if limit.scope == "global" else f"server:{server}"), limit

    async def on_list_tools(
        self,
        context: MiddlewareContext[mt.ListToolsRequest],
        call_next: Any,
    ) -> Sequence[Tool]:
        tools = await call_next(context)
        visible = []
        for tool in tools:
            entry = self._tools.get(tool.name)
            if entry is not None and self.classify(entry).action == "deny":
                continue
            visible.append(tool)
        return visible

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: Any,
    ) -> ToolResult:
        name = context.message.name
        arguments = context.message.arguments
        entry = self._tools.get(name)
        if entry is None:  # unknown tool: let FastMCP produce its normal error
            return await call_next(context)
        verdict = self.classify(entry)
        fastmcp_context = context.fastmcp_context
        try:
            session = fastmcp_context.session_id if fastmcp_context else None
        except RuntimeError:
            session = None

        def record(decision: Decision, **extra: Any) -> None:
            self._audit.record(
                server=entry.server,
                tool=name,
                upstream=entry.upstream,
                decision=decision,
                rule=verdict.rule,
                arguments=arguments,
                session=session,
                **extra,
            )

        if verdict.action == "deny":
            record("deny")
            raise ToolError(f"{name} is denied by policy ({verdict.rule})")

        decision: Decision = "allow"
        if verdict.action == "risky":
            bucket = self._bucket(entry.server)
            if bucket is not None:
                bucket_name, limit = bucket
                if self._limits.usage(bucket_name, limit.window_seconds).used >= limit.max:
                    record("limit-exceeded")
                    raise ToolError(f"rate limit reached: {limit.max} per {limit.per}")
            answer = await self._approver.request(
                ApprovalCall(
                    server=entry.server,
                    tool=name,
                    args_sha256=digest_args(arguments),
                    summary=preview_args(arguments, self._audit.redactor),
                    context=fastmcp_context,
                )
            )
            if isinstance(answer, NeedsInput):
                # Multi-round-trip: end this leg now. Nothing is audited or counted until the
                # client retries with an answer; the tool has not run.
                return InputRequiredToolResult(answer.result)
            if answer != "accept":
                record("risky-denied")
                raise ToolError(f"{name} was not approved ({answer})")
            if bucket is not None:
                bucket_name, limit = bucket
                if not self._limits.try_acquire(bucket_name, limit.max, limit.window_seconds):
                    record("limit-exceeded")
                    raise ToolError(f"rate limit reached: {limit.max} per {limit.per}")
            decision = "risky-approved"

        if fastmcp_context is not None and (
            context.message.request_state is not None or context.message.input_responses is not None
        ):
            drop_continuation(fastmcp_context)  # the approval round is ours, not the backend's
        started = time.monotonic()
        try:
            result = await call_next(context)
        except Exception:
            record(decision, duration_ms=int((time.monotonic() - started) * 1000), ok=False)
            raise
        record(decision, duration_ms=int((time.monotonic() - started) * 1000), ok=True)
        return result
