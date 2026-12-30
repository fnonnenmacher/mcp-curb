"""Backend health shared between the serving process, ``status`` and the ``/audit`` page.

FastMCP logs a failing backend ``tools/list`` as a warning and serves a partial list, so the curb
records the failure itself. A small JSON file in the curb home lets other processes read it.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel


class BackendProblem(BaseModel):
    server: str
    error: str
    since: str


class BackendHealth:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> list[BackendProblem]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return [BackendProblem.model_validate(item) for item in raw]
        except (OSError, ValueError):
            return []

    def replace(self, errors: dict[str, str]) -> None:
        """Set the full problem list, keeping the original ``since`` of unchanged problems."""
        previous = {p.server: p for p in self.read()}
        now = datetime.now(UTC).isoformat(timespec="seconds")
        problems = [
            BackendProblem(
                server=server,
                error=error,
                since=previous[server].since
                if server in previous and previous[server].error == error
                else now,
            )
            for server, error in sorted(errors.items())
        ]
        self._write(problems)

    def set(self, server: str, error: str) -> None:
        errors = {p.server: p.error for p in self.read()}
        if errors.get(server) != error:
            errors[server] = error
            self.replace(errors)

    def clear(self, server: str) -> None:
        errors = {p.server: p.error for p in self.read()}
        if errors.pop(server, None) is not None:
            self.replace(errors)

    def _write(self, problems: list[BackendProblem]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump([p.model_dump() for p in problems], handle)
        tmp.replace(self.path)
