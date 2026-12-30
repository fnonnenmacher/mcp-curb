# mcp-curb

Local guardrails for coding-agent MCP tools: one entry point, read/write policy, approval, rate
limits and an audit log. Single user, local machine. Not a multi-tenant gateway.

![Architecture: agent, curb process and backends](assets/architecture.svg)

## One policy, defined once

- **Allow/deny rules are painful today.** Every coding agent has its own permission system, with
  different files, syntax and tool naming, and some have none for MCP at all.
- **Central and versioned.** Check the `mcp.json` (with `x-curb` policy) into git. The team gets
  the same read/write rules, rate limits and audit trail, reviewed like any other change. Agents
  need only one HTTP MCP entry pointing at the curb.
- **A tool to overcome the limitations of upstream services.** Upstream MCP servers often have
  long-lived over-privileged tokens, no tool annotations, no approval step, no rate limits and no
  audit log. The curb adds those controls in front of any server.
- **Secrets stay out of the repo and the agent.** Config references `${VAR}`; values resolve in
  the curb's process only.

!!! warning "Guardrails, not a security boundary"
    Without the isolation recipe in [Hardened setup](guides/hardened-setup.md) the curb protects
    against honest mistakes, runaway loops and accidental writes. Read the
    [security model](concepts/security.md) before relying on it for more.

## 60-second quick start

```bash
# 1. a config next to your code (see Configuration)
cat > mcp.json <<'EOF'
{
  "servers": {
    "jira": {
      "type": "http",
      "url": "https://jira.example.com/mcp",
      "headers": { "Authorization": "Bearer ${JIRA_PAT}" },
      "x-curb": {
        "allow": ["get_*", "search*", "list_*"],
        "deny": ["delete_*"],
        "risky": ["*"],
        "limit": { "max": 10, "per": "1h" }
      }
    }
  }
}
EOF

# 2. check it, then start it
uvx mcp-curb check --config mcp.json
uvx mcp-curb start --config mcp.json

# 3. point the agent at http://127.0.0.1:8765/mcp with the bearer token in ~/.local/state/mcp-curb/token
```
