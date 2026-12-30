import pytest

from mcp_curb.namespacing import NamespaceError, build_mapping, exposed_name


def test_prefix_added() -> None:
    assert exposed_name("jira", "get_issue") == "jira_get_issue"


def test_no_stutter() -> None:
    assert exposed_name("jira", "jira_get_issue") == "jira_get_issue"


def test_empty_namespace_exposes_unchanged() -> None:
    assert exposed_name("", "get_issue") == "get_issue"


def test_mapping_records_both_names() -> None:
    entries = build_mapping({"jira": ("jira", ["jira_get_issue", "update_issue"])})
    assert [(e.exposed, e.upstream) for e in entries] == [
        ("jira_get_issue", "jira_get_issue"),
        ("jira_update_issue", "update_issue"),
    ]


def test_collision_names_both_servers_and_tool() -> None:
    with pytest.raises(NamespaceError, match=r"'get'.*a \(get\).*b \(get\)"):
        build_mapping({"a": ("", ["get"]), "b": ("", ["get"])})


def test_collision_via_stutter() -> None:
    with pytest.raises(NamespaceError, match="collision"):
        build_mapping({"x": ("jira", ["get"]), "jira": ("jira", ["jira_get"])})


def test_too_long_suggests_namespace() -> None:
    with pytest.raises(NamespaceError, match=r"shorter x-curb\.namespace"):
        build_mapping({"s": ("s", ["t" * 70])})


def test_invalid_characters() -> None:
    with pytest.raises(NamespaceError, match="not"):
        build_mapping({"s": ("s", ["Bad.Name"])})
