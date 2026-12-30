"""Environment variable substitution for the config file.

Hand-written and stdlib-only on purpose: one regex pass over strings, no template engine and no
shell evaluation. Supported syntax: ``${VAR}`` (required), ``${VAR:-default}`` (used when unset or
empty) and ``$$`` (a literal ``$``). Defaults cannot contain ``}``.
"""

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_TOKEN = re.compile(r"\$\$|\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?::-(?P<default>[^}]*))?\}")

# Fields whose value is a filesystem path, so a leading ``~`` means the home directory.
PATH_KEYS = frozenset({"command", "cwd", "audit_log", "state_db"})

# Substituted values shorter than this are not treated as secrets (masking "1" would shred logs).
MIN_SECRET_LENGTH = 4


class EnvSubstitutionError(ValueError):
    """Raised with every unresolved variable at once, never silently empty."""

    def __init__(self, missing: list[tuple[str, str]]) -> None:
        self.missing = missing
        lines = [f"  ${{{name}}} is not set (used in {where})" for name, where in missing]
        super().__init__("Unresolved environment variables:\n" + "\n".join(lines))


class Redactor:
    """Masks every secret value that was resolved from the environment."""

    def __init__(self) -> None:
        self._secrets: set[str] = set()

    def add(self, value: str) -> None:
        if len(value) >= MIN_SECRET_LENGTH:
            self._secrets.add(value)

    def mask(self, text: str) -> str:
        # Longest first so a secret that contains another one is masked as a whole.
        for secret in sorted(self._secrets, key=len, reverse=True):
            text = text.replace(secret, "***")
        return text


def substitute(
    value: str,
    env: Mapping[str, str],
    where: str,
    missing: list[tuple[str, str]],
    redactor: Redactor | None = None,
) -> str:
    """Resolve one string; unresolved variables are appended to ``missing``."""

    def replace(match: re.Match[str]) -> str:
        name = match.group("name")
        if name is None:
            return "$"
        resolved = env.get(name)
        if resolved:
            if redactor is not None:
                redactor.add(resolved)
            return resolved
        default = match.group("default")
        if default is None:
            missing.append((name, where))
            return ""
        return _TOKEN.sub(replace, default)

    return _TOKEN.sub(replace, value)


def resolve_tree(
    data: Any,
    env: Mapping[str, str],
    where: str,
    missing: list[tuple[str, str]],
    redactor: Redactor | None = None,
    *,
    key: str = "",
) -> Any:
    """Return a copy of ``data`` with every string resolved (dict keys are left alone)."""
    if isinstance(data, str):
        out = substitute(data, env, where, missing, redactor)
        if key in PATH_KEYS and (out == "~" or out.startswith("~/")):
            out = str(Path(out).expanduser())
        return out
    if isinstance(data, dict):
        return {
            k: resolve_tree(v, env, f"{where}.{k}", missing, redactor, key=str(k))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [
            resolve_tree(v, env, f"{where}[{i}]", missing, redactor, key=key)
            for i, v in enumerate(data)
        ]
    return data


def parse_env_file(text: str) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines. No shell evaluation; one pair of matching quotes is stripped."""
    result: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"invalid env file line {number}: expected KEY=VALUE")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key] = value
    return result


def load_environment(
    env_file: Path | None = None, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Env file values first, then the real environment on top (the real environment wins)."""
    merged: dict[str, str] = {}
    if env_file is not None:
        merged.update(parse_env_file(env_file.read_text(encoding="utf-8")))
    merged.update(os.environ if environ is None else environ)
    return merged
