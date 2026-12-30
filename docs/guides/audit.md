# Audit log

Every call is appended to `audit.jsonl` in the curb home as one JSON object: `ts`, `session`,
`server`, `tool` (exposed), `upstream`, `decision`, `rule`, `duration_ms`, `ok`, `args_sha256` and
a size-capped, redacted `args_preview`. Decisions are `allow`, `risky-approved`, `risky-denied`,
`deny` and `limit-exceeded`. The file is rotated by size (`audit.jsonl.1`, ...).

## CLI

```bash
mcp-curb audit                    # last 10 entries, newest last
mcp-curb audit --n 5 --decision deny --server jira --since 1h
mcp-curb audit --json --follow    # raw JSONL, tail
```

It reads the file directly, so no running server is needed; `MCP_CURB_HOME` is honoured.

## `/audit` page

`mcp-curb open` opens `/audit` in the browser. It shows recent calls (refreshed every few seconds
through the vendored htmx, filterable by decision and server), per-server counts and limit usage.
`/audit.json?n=100` returns the same data as JSON.

The **Backends** section lists every backend that is not serving all its tools, with the error
and the time it started. `mcp-curb status` prints the same problems.

The page exposes tool arguments, so it needs the bearer token. `open` visits
`/audit?token=...` once, which sets an `HttpOnly; SameSite=Strict` cookie and redirects to a
token-free URL. The cookie authorizes only `/audit`, never the MCP endpoint. The page is
read-only, loads no outbound resources and HTML-escapes every value.
