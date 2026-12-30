"""Append-only JSONL audit log with redaction and size rotation."""

import hashlib
import json
import os
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from mcp_curb.env import Redactor

Decision = Literal["allow", "risky-approved", "risky-denied", "deny", "limit-exceeded"]

_SENSITIVE_KEY = re.compile(r"token|password|secret|authorization", re.IGNORECASE)
PREVIEW_LIMIT = 500


class AuditEntry(BaseModel):
    ts: str
    session: str | None = None
    server: str
    tool: str  # exposed name
    upstream: str
    decision: Decision
    rule: str
    duration_ms: int | None = None
    ok: bool | None = None
    args_sha256: str
    args_preview: str


def _redact(value: Any, redactor: Redactor) -> Any:
    if isinstance(value, dict):
        return {
            k: "***" if _SENSITIVE_KEY.search(str(k)) else _redact(v, redactor)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v, redactor) for v in value]
    if isinstance(value, str):
        return redactor.mask(value)
    return value


def digest_args(arguments: dict[str, Any] | None) -> str:
    canonical = json.dumps(arguments or {}, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def preview_args(arguments: dict[str, Any] | None, redactor: Redactor) -> str:
    text = json.dumps(_redact(arguments or {}, redactor), sort_keys=True, default=str)
    return text if len(text) <= PREVIEW_LIMIT else text[: PREVIEW_LIMIT - 1] + "…"


class AuditLog:
    def __init__(
        self,
        path: Path,
        redactor: Redactor | None = None,
        max_bytes: int = 5_000_000,
        backups: int = 3,
    ) -> None:
        self.path = path
        self.redactor = redactor or Redactor()
        self.max_bytes = max_bytes
        self.backups = backups

    def record(
        self,
        *,
        server: str,
        tool: str,
        upstream: str,
        decision: Decision,
        rule: str,
        arguments: dict[str, Any] | None,
        session: str | None = None,
        duration_ms: int | None = None,
        ok: bool | None = None,
    ) -> AuditEntry:
        entry = AuditEntry(
            ts=datetime.now(UTC).isoformat(timespec="milliseconds"),
            session=session,
            server=server,
            tool=tool,
            upstream=upstream,
            decision=decision,
            rule=rule,
            duration_ms=duration_ms,
            ok=ok,
            args_sha256=digest_args(arguments),
            args_preview=preview_args(arguments, self.redactor),
        )
        self._rotate_if_needed()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(entry.model_dump_json() + "\n")
        return entry

    def _rotate_if_needed(self) -> None:
        if not self.path.exists() or self.path.stat().st_size < self.max_bytes:
            return
        for i in range(self.backups, 0, -1):
            source = self.path if i == 1 else self.path.with_name(f"{self.path.name}.{i - 1}")
            if source.exists():
                source.replace(self.path.with_name(f"{self.path.name}.{i}"))


def parse_since(text: str) -> timedelta:
    match = re.fullmatch(r"(\d+)([smhd])", text)
    if match is None:
        raise ValueError(f"invalid --since {text!r}, expected e.g. '30m', '1h', '2d'")
    unit = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}[match.group(2)]
    return timedelta(**{unit: int(match.group(1))})


def read_entries(
    path: Path,
    *,
    n: int | None = 10,
    decision: str | None = None,
    server: str | None = None,
    since: timedelta | None = None,
) -> list[AuditEntry]:
    """Newest last. Reads the live file and rotated backups; unparseable lines are skipped."""
    files = [path, *sorted(path.parent.glob(f"{path.name}.*"), key=lambda p: p.suffix)]
    cutoff = datetime.now(UTC) - since if since else None
    entries: list[AuditEntry] = []
    for file in reversed(files):  # oldest backup first
        if not file.exists():
            continue
        for line in file.read_text(encoding="utf-8").splitlines():
            try:
                entry = AuditEntry.model_validate_json(line)
            except ValueError:
                continue
            if decision and entry.decision != decision:
                continue
            if server and entry.server != server:
                continue
            if cutoff and datetime.fromisoformat(entry.ts) < cutoff:
                continue
            entries.append(entry)
    return entries if n is None else entries[-n:]


def follow(path: Path, poll_seconds: float = 0.5) -> Iterator[str]:
    """Yield raw lines as they are appended (``curb audit --follow``)."""
    with path.open(encoding="utf-8") as handle:
        handle.seek(0, os.SEEK_END)
        while True:
            line = handle.readline()
            if line:
                yield line.rstrip("\n")
            else:
                time.sleep(poll_seconds)
