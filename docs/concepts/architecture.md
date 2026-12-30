# Architecture

![Architecture](../assets/architecture.svg)

The agent speaks MCP over streamable HTTP (loopback, bearer token) to one endpoint. The curb is
built on FastMCP and adds only policy logic as middleware: no transport, routing or auth code of
its own beyond a small bearer-token check.

| Component | Module | Purpose |
|---|---|---|
| Settings | `settings.py`, `env.py` | Strict models, `${VAR}` substitution |
| Server adapter | `server.py` | Connects backends, mounts namespaced proxies (the only FastMCP-specific module) |
| Policy engine | `policy.py` | allow / risky / deny classification |
| Approval | `approval.py` | `Approver` interface, elicitation implementation |
| Limit store | `limit.py` | SQLite sliding window |
| Audit | `audit.py`, `web.py` | JSONL log, `/audit` page |
| Lifecycle | `lifecycle.py`, `cli.py` | `start` / `stop` / `status` |

Everything the curb writes lives in the **curb home**, default `~/.local/state/mcp-curb/`
(override with `MCP_CURB_HOME` or `--home`; created with mode 0700):

| File | Purpose |
|---|---|
| `audit.jsonl` | Audit log (rotated by size) |
| `state.db` | SQLite limit store |
| `curb.pid` | PID file for `start`/`stop`/`status` |
| `curb.log` | Server stdout/stderr |
| `token` | Bearer token (0600) |
