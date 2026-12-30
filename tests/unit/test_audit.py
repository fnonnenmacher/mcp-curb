import json
import stat
from datetime import timedelta
from pathlib import Path

import pytest

from mcp_curb.audit import AuditLog, parse_since, read_entries
from mcp_curb.env import Redactor


def log(path: Path, **kwargs) -> AuditLog:
    return AuditLog(path, **kwargs)


def write(audit: AuditLog, n: int = 1, **kwargs) -> None:
    for i in range(n):
        audit.record(
            server=kwargs.get("server", "jira"),
            tool="jira_t",
            upstream="t",
            decision=kwargs.get("decision", "allow"),
            rule="r",
            arguments=kwargs.get("arguments", {"i": i}),
        )


def test_entry_fields_and_file_mode(tmp_path: Path) -> None:
    audit = log(tmp_path / "audit.jsonl")
    write(audit)
    line = json.loads((tmp_path / "audit.jsonl").read_text())
    assert {"ts", "server", "tool", "upstream", "decision", "rule", "args_sha256"} <= set(line)
    assert stat.S_IMODE((tmp_path / "audit.jsonl").stat().st_mode) == 0o600


def test_sensitive_keys_and_resolved_secrets_are_redacted(tmp_path: Path) -> None:
    redactor = Redactor()
    redactor.add("resolved-secret-value")
    audit = log(tmp_path / "a.jsonl", redactor=redactor)
    write(
        audit,
        arguments={
            "Authorization": "Bearer abc",
            "nested": {"api_token": "tok-123", "ok": "x resolved-secret-value y"},
            "list": ["resolved-secret-value"],
        },
    )
    raw = (tmp_path / "a.jsonl").read_text()
    for leaked in ("Bearer abc", "resolved-secret-value", "tok-123"):
        assert leaked not in raw


def test_hash_is_of_raw_arguments_and_preview_is_capped(tmp_path: Path) -> None:
    audit = log(tmp_path / "a.jsonl")
    write(audit, arguments={"big": "x" * 5000})
    entry = read_entries(tmp_path / "a.jsonl")[0]
    assert len(entry.args_preview) <= 500
    assert len(entry.args_sha256) == 64


def test_default_ten_and_n(tmp_path: Path) -> None:
    audit = log(tmp_path / "a.jsonl")
    write(audit, 15)
    assert len(read_entries(tmp_path / "a.jsonl")) == 10
    last_five = read_entries(tmp_path / "a.jsonl", n=5)
    assert [json.loads(e.args_preview)["i"] for e in last_five] == [10, 11, 12, 13, 14]


def test_filters(tmp_path: Path) -> None:
    audit = log(tmp_path / "a.jsonl")
    write(audit, decision="deny", server="a")
    write(audit, decision="allow", server="b")
    path = tmp_path / "a.jsonl"
    assert [e.server for e in read_entries(path, decision="deny")] == ["a"]
    assert [e.server for e in read_entries(path, server="b")] == ["b"]
    assert len(read_entries(path, since=timedelta(hours=1))) == 2
    assert read_entries(path, since=timedelta(seconds=-5)) == []


def test_rotation(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    audit = log(path, max_bytes=300, backups=2)
    write(audit, 10)
    assert (tmp_path / "a.jsonl.1").exists()
    assert not (tmp_path / "a.jsonl.3").exists()
    assert read_entries(path, n=None)  # reads across rotated files in order


def test_garbage_lines_are_skipped(tmp_path: Path) -> None:
    path = tmp_path / "a.jsonl"
    write(log(path))
    with path.open("a") as f:
        f.write("not json\n")
    assert len(read_entries(path)) == 1


def test_parse_since() -> None:
    assert parse_since("2h") == timedelta(hours=2)
    with pytest.raises(ValueError, match="invalid"):
        parse_since("soon")
