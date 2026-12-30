import re

import pytest

from mcp_curb.version import describe, installed_version, is_older


def test_installed_version_is_a_release_version() -> None:
    # Not pinned to a number: the release workflow bumps the version after every release.
    assert re.fullmatch(r"\d+\.\d+\.\d+", installed_version())


@pytest.mark.parametrize(
    ("current", "latest", "older"),
    [("0.0.1", "0.0.2", True), ("0.9.0", "0.10.0", True), ("1.0.0", "1.0.0", False),
     ("2.0.0", "1.9.9", False), ("1.0.0rc1", "1.0.0", False), ("unknown", "1.0.0", False)],
)  # fmt: skip
def test_is_older_compares_numerically(current: str, latest: str, older: bool) -> None:
    assert is_older(current, latest) is older


def test_describe_reports_upgrade_and_up_to_date() -> None:
    assert "upgrade with" in describe("0.0.1", lambda: "0.0.2")[0]
    assert describe("0.0.2", lambda: "0.0.2") == (
        "mcp-curb 0.0.2 (up to date, latest is 0.0.2)",
        True,
    )


def test_describe_handles_lookup_failure() -> None:
    def boom() -> str:
        raise LookupError("mcp-curb is not published on PyPI yet")

    line, ok = describe("0.0.1", boom)
    assert not ok
    assert "latest unknown" in line
    assert "not published" in line
