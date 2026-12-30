# Namespacing

![Namespacing example](../assets/namespacing.svg)

- **The server key in `servers` is the namespace** (`jira`, `clock`). The exposed name is
  `<namespace>_<tool>`, restricted to `[a-z0-9_-]`, at most 64 characters.
- **No stutter.** If the upstream tool already starts with `<namespace>_`, the prefix is not added
  again: `jira_get_issue` stays `jira_get_issue`.
- **Override per server** with `"x-curb": { "namespace": "tix" }`. `"namespace": ""` exposes the
  tool names unchanged, which only works when no collision results.
- **Collisions are a startup error** naming both servers and the tool. Names over 64 characters are
  an error with a suggestion to set a shorter `namespace`.
- **Policy matches the un-prefixed upstream name**, scoped to its server, so rules stay portable
  when the namespace changes. For tools such as `jira_get_issue`, the name without its
  `<namespace>_` prefix is matched as well, so `get_*` covers both spellings. The audit log records
  both the exposed and the upstream name.
- Resources and prompts use the same namespace through FastMCP.

`mcp-curb check` prints the exposed name, server, upstream name and classification of every tool,
so renaming effects are visible before an agent sees them.
