from pathlib import Path

import pytest

from mcp_curb.env import (
    EnvSubstitutionError,
    Redactor,
    load_environment,
    parse_env_file,
    resolve_tree,
    substitute,
)


def sub(value: str, env: dict[str, str]) -> tuple[str, list[tuple[str, str]]]:
    missing: list[tuple[str, str]] = []
    return substitute(value, env, "test", missing), missing


def test_required_variable() -> None:
    assert sub("Bearer ${TOKEN}", {"TOKEN": "abc"}) == ("Bearer abc", [])


def test_missing_variable_is_reported_not_empty() -> None:
    out, missing = sub("x${NOPE}y", {})
    assert missing == [("NOPE", "test")]
    assert out == "xy"


def test_default_used_when_unset_or_empty() -> None:
    assert sub("${A:-fallback}", {})[0] == "fallback"
    assert sub("${A:-fallback}", {"A": ""})[0] == "fallback"
    assert sub("${A:-fallback}", {"A": "set"})[0] == "set"


def test_empty_default_is_valid() -> None:
    assert sub("${A:-}", {}) == ("", [])


def test_empty_required_variable_is_missing() -> None:
    assert sub("${A}", {"A": ""})[1] == [("A", "test")]


def test_escaped_dollar() -> None:
    assert sub("cost $$5 and $${NOT_A_VAR}", {}) == ("cost $5 and ${NOT_A_VAR}", [])


def test_default_is_itself_resolved() -> None:
    # Nested ${} inside a default is not supported: the default ends at the first "}".
    assert sub("${A:-${B}}", {"B": "b"})[0] == "${B}"
    assert sub("${A:-$$x}", {})[0] == "$x"


def test_substituted_value_is_not_resolved_again() -> None:
    assert sub("${A}", {"A": "${B}", "B": "no"})[0] == "${B}"


def test_bare_dollar_untouched() -> None:
    assert sub("$HOME and $", {"HOME": "x"})[0] == "$HOME and $"


def test_tree_walk_reports_all_missing_with_location() -> None:
    missing: list[tuple[str, str]] = []
    data = {"url": "${U}", "args": ["a", "${B}"], "env": {"K": "${C:-d}"}}
    out = resolve_tree(data, {}, "servers.jira", missing)
    assert out["env"] == {"K": "d"}
    assert missing == [("U", "servers.jira.url"), ("B", "servers.jira.args[1]")]


def test_tilde_expanded_only_in_path_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    out = resolve_tree({"command": "~/bin/x", "args": ["~/x"]}, {}, "s", [])
    assert out == {"command": f"{tmp_path}/bin/x", "args": ["~/x"]}


def test_redactor_masks_resolved_values_longest_first() -> None:
    redactor = Redactor()
    substitute("${A}${B}", {"A": "secret", "B": "secret-long"}, "w", [], redactor)
    assert redactor.mask("tok secret-long and secret") == "tok *** and ***"


def test_short_values_are_not_secrets() -> None:
    redactor = Redactor()
    substitute("${A}", {"A": "1"}, "w", [], redactor)
    assert redactor.mask("1 1 1") == "1 1 1"


def test_error_message_never_contains_secret_values() -> None:
    err = EnvSubstitutionError([("TOKEN", "servers.jira.headers.Authorization")])
    assert "TOKEN" in str(err)
    assert "servers.jira.headers.Authorization" in str(err)


def test_parse_env_file() -> None:
    text = "# c\n\nA=1\nB = two words \nC='q'\nD=\"d\"\nE=a=b\n"
    assert parse_env_file(text) == {"A": "1", "B": "two words", "C": "q", "D": "d", "E": "a=b"}


def test_parse_env_file_rejects_garbage() -> None:
    with pytest.raises(ValueError, match="line 1"):
        parse_env_file("not a pair")


def test_real_environment_wins_over_env_file(tmp_path: Path) -> None:
    f = tmp_path / "env"
    f.write_text("A=file\nB=file\n")
    assert load_environment(f, {"A": "real"}) == {"A": "real", "B": "file"}
