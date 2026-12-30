"""Policy engine: classify an upstream tool as allow, risky or deny."""

from fnmatch import fnmatchcase

from pydantic import BaseModel

from mcp_curb.namespacing import namespace_for
from mcp_curb.settings import Action, Config, ServerCurb

_READ_VERBS = ("get", "search", "list", "download", "read", "query", "describe", "resolve")

# preset name -> default lists, replaced list by list by explicit x-curb lists
PRESETS: dict[str, dict[str, list[str]]] = {
    "atlassian": {
        "allow": [f"{verb}*" for verb in _READ_VERBS],
        "risky": ["*"],
    },
}


class Classification(BaseModel, frozen=True):
    action: Action
    rule: str  # e.g. "deny:delete_*", "annotation:readOnlyHint", "unclassified"


class PolicyEngine:
    """Deny, then allow, then risky; first list with a matching glob wins.

    Patterns match the un-prefixed upstream tool name. Because servers such as Atlassian ship
    names that already carry the namespace (``jira_get_issue``), the name without its
    ``<namespace>_`` prefix is matched too, so ``get_*`` works for both spellings.
    """

    def __init__(self, config: Config) -> None:
        self._default: Action = config.curb.unclassified
        self._namespaces = {
            name: namespace_for(name, server.curb.namespace)
            for name, server in config.servers.items()
        }
        self._lists = {name: self._effective_lists(s.curb) for name, s in config.servers.items()}

    @staticmethod
    def _effective_lists(curb: ServerCurb) -> dict[Action, list[str]]:
        preset = PRESETS.get(curb.preset or "", {})
        return {
            "deny": curb.deny or preset.get("deny", []),
            "allow": curb.allow or preset.get("allow", []),
            "risky": curb.risky or preset.get("risky", []),
        }

    def classify(
        self,
        server: str,
        upstream_tool: str,
        *,
        read_only: bool | None = None,
        destructive: bool | None = None,
    ) -> Classification:
        namespace = self._namespaces[server]
        names = {upstream_tool}
        if namespace and upstream_tool.startswith(f"{namespace}_"):
            names.add(upstream_tool.removeprefix(f"{namespace}_"))
        lists = self._lists[server]
        for action in ("deny", "allow", "risky"):
            for pattern in lists[action]:
                if any(fnmatchcase(name, pattern) for name in names):
                    return Classification(action=action, rule=f"{action}:{pattern}")
        # Name rules always win; annotations are only a fallback for unmatched tools.
        if destructive:
            return Classification(action="risky", rule="annotation:destructiveHint")
        if read_only:
            return Classification(action="allow", rule="annotation:readOnlyHint")
        return Classification(action=self._default, rule="unclassified")
