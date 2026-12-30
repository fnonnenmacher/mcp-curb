"""Small FastMCP upstream servers with realistic tools, used by the integration tests."""

from fastmcp import FastMCP


def jira_like() -> FastMCP:
    """Atlassian-style: no annotations and a stutter-prefixed tool name."""
    mcp = FastMCP("jira-mock")

    @mcp.tool
    def jira_get_issue(key: str) -> str:
        return f"issue {key}"

    @mcp.tool
    def update_issue(key: str, summary: str) -> str:
        return f"updated {key}: {summary}"

    @mcp.tool
    def delete_issue(key: str) -> str:
        return f"deleted {key}"

    return mcp


def annotated() -> FastMCP:
    mcp = FastMCP("annotated-mock")

    @mcp.tool(annotations={"readOnlyHint": True})
    def lookup(name: str) -> str:
        return f"found {name}"

    @mcp.tool(annotations={"destructiveHint": True})
    def purge(name: str) -> str:
        return f"purged {name}"

    return mcp
