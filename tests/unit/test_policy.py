from mcp_curb.policy import PolicyEngine
from mcp_curb.settings import Config


def engine(server: dict, unclassified: str = "risky", name: str = "jira") -> PolicyEngine:
    cfg = {"servers": {name: {"url": "http://x", "x-curb": server}}}
    cfg["x-curb"] = {"unclassified": unclassified}  # type: ignore[assignment]
    return PolicyEngine(Config.model_validate(cfg))


def test_deny_beats_allow_beats_risky() -> None:
    e = engine({"deny": ["x_*"], "allow": ["x_*", "y_*"], "risky": ["*"]})
    assert e.classify("jira", "x_a").action == "deny"
    assert e.classify("jira", "y_a").action == "allow"
    assert e.classify("jira", "z").action == "risky"


def test_rule_names_the_pattern() -> None:
    assert engine({"allow": ["get_*"]}).classify("jira", "get_x").rule == "allow:get_*"


def test_glob_is_anchored_and_case_sensitive() -> None:
    e = engine({"allow": ["get_*"]}, unclassified="deny")
    assert e.classify("jira", "forget_it").action == "deny"
    assert e.classify("jira", "GET_x").action == "deny"


def test_glob_question_mark_and_class() -> None:
    e = engine({"allow": ["v?", "item[12]"]}, unclassified="deny")
    assert e.classify("jira", "v1").action == "allow"
    assert e.classify("jira", "item3").action == "deny"


def test_unclassified_default_and_override() -> None:
    assert engine({}).classify("jira", "t").action == "risky"
    assert engine({}, unclassified="allow").classify("jira", "t").rule == "unclassified"


def test_annotation_fallback_only_when_no_rule_matches() -> None:
    e = engine({"deny": ["purge"]})
    assert e.classify("jira", "lookup", read_only=True).action == "allow"
    assert e.classify("jira", "wipe", destructive=True).action == "risky"
    assert e.classify("jira", "purge", read_only=True).action == "deny"


def test_atlassian_preset_matches_stutter_prefixed_names() -> None:
    e = engine({"preset": "atlassian"})
    assert e.classify("jira", "jira_get_issue").action == "allow"
    assert e.classify("jira", "search_issues").action == "allow"
    assert e.classify("jira", "jira_update_issue").action == "risky"


def test_explicit_lists_override_preset_lists() -> None:
    e = engine({"preset": "atlassian", "allow": ["only_this"]}, unclassified="deny")
    assert e.classify("jira", "get_issue").action == "risky"  # preset risky ["*"] still applies
    assert e.classify("jira", "only_this").action == "allow"
