# Architecture

![Architecture](../assets/architecture.svg)

The agent speaks MCP over streamable HTTP (loopback, bearer token) to one endpoint. The curb is
built on FastMCP and adds only the policy logic in between.

| Component | Purpose |
|---|---|
| Settings | Strict config models, `${VAR}` substitution |
| Policy engine | allow / risky / deny classification by tool name |
| Approval | Asks the user through MCP elicitation |
| Limit store | Persistent sliding-window rate limits (SQLite) |
| Audit | JSONL log and the `/audit` page |
| Lifecycle | `start` / `stop` / `status` around the foreground `serve` |

Everything the curb writes lives in the **curb home**, default `~/.local/state/mcp-curb/`
(override with `MCP_CURB_HOME` or `--home`; created with mode 0700):

| File | Purpose |
|---|---|
| `audit.jsonl` | Audit log (rotated by size) |
| `state.db` | SQLite limit store |
| `curb.pid` | PID file for `start`/`stop`/`status` |
| `curb.log` | Server stdout/stderr |
| `token` | Bearer token (0600) |
