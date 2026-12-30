"""Installed version and the latest release on PyPI."""

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version

PACKAGE = "mcp-curb"
PYPI_URL = f"https://pypi.org/pypi/{PACKAGE}/json"


def installed_version() -> str:
    try:
        return version(PACKAGE)
    except PackageNotFoundError:  # running from a source tree without an install
        return "unknown"


def fetch_latest(timeout: float = 5.0) -> str:
    """Latest release on PyPI. Raises ``LookupError`` when it cannot be determined."""
    try:
        with urllib.request.urlopen(PYPI_URL, timeout=timeout) as response:
            return str(json.load(response)["info"]["version"])
    except urllib.error.HTTPError as err:
        if err.code == 404:
            raise LookupError(f"{PACKAGE} is not published on PyPI yet") from err
        raise LookupError(f"PyPI answered HTTP {err.code}") from err
    except (OSError, ValueError, KeyError) as err:
        raise LookupError(f"could not reach PyPI: {err}") from err


def _key(text: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"(\d+(?:\.\d+)*)", text)
    return tuple(int(p) for p in match.group(1).split(".")) if match else None


def is_older(current: str, latest: str) -> bool:
    """True when ``current`` is a plain release older than ``latest`` (pre-releases: unknown)."""
    a, b = _key(current), _key(latest)
    return a is not None and b is not None and a < b


def describe(current: str, fetch: Callable[[], str] = fetch_latest) -> tuple[str, bool]:
    """A one-line report and whether the lookup succeeded."""
    try:
        latest = fetch()
    except LookupError as err:
        return f"{PACKAGE} {current} (latest unknown: {err})", False
    if is_older(current, latest):
        return (
            f"{PACKAGE} {current}, latest is {latest}: upgrade with `uv tool upgrade {PACKAGE}`",
            True,
        )
    return f"{PACKAGE} {current} (up to date, latest is {latest})", True
