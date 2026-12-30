# Configuration

One `mcp.json` in the familiar Copilot / VS Code shape (`servers`), extended with `x-curb` keys.
Unknown `x-` keys are ignored by tools that do not know them, so the file stays valid for other
consumers. A file with `x-curb` removed is a plain MCP config. `mcpServers` (Claude style) is
accepted as an alias for `servers`, and `inputs` is tolerated and ignored.

```json
{
  "$schema": "https://fnonnenmacher.github.io/mcp-curb/assets/mcp-curb.schema.json",
  "servers": {
    "jira": {
      "type": "http",
      "url": "https://jira.example.com/mcp",
      "headers": { "Authorization": "Bearer ${JIRA_PAT}" },
      "x-curb": {
        "allow": ["get_*", "search*", "list_*", "download_*"],
        "deny": ["delete_*"],
        "risky": ["*"],
        "limit": { "max": 10, "per": "1h" }
      }
    },
    "clock": {
      "command": "uvx",
      "args": ["mcp-server-time"],
      "env": { "TZ": "${TZ:-Europe/Berlin}" },
      "x-curb": { "allow": ["*"] }
    }
  },
  "x-curb": {
    "listen": { "host": "127.0.0.1", "port": 8765 },
    "unclassified": "risky"
  }
}
```

## Rule semantics

- Per server, lists are evaluated in the order `deny`, `allow`, `risky` (most restrictive first).
  The first list containing a matching glob wins. A tool matching none uses the top-level
  `unclassified` (default `risky`).
- A `risky` call needs approval **and** counts against the server's `limit`, a sliding-window rate
  limit that counts executed risky calls. It is counted per server; `"scope": "global"` shares one
  bucket across servers. `allow` calls are never limited.
- Annotation fallback: if a backend tool declares `readOnlyHint: true` and no list matches, it is
  `allow`; `destructiveHint: true` is `risky`. Name rules always take precedence.
- Presets: `"preset": "atlassian"` expands to a read-pattern list
  (`get`, `search`, `list`, `download`, `read`, `query`, `describe`, `resolve` are `allow`, the rest
  `risky`). Explicit lists replace the preset's list of the same name.
- Remote (HTTP/SSE) backends receive only the `headers` from the config. HTTP headers sent by the
  agent (including its bearer token and `Mcp-Protocol-Version`) are never forwarded, so the agent
  cannot override a backend credential.
- Stdio backends receive only their explicit `env` block plus a minimal safe base (`PATH`, `HOME`,
  `LANG`, ...). The curb's own environment is not inherited.

See the [config reference](../reference/configuration.md) for every key.
