# Agent setup

Every agent needs one remote HTTP MCP entry with the bearer token from the curb home
(`~/.local/state/mcp-curb/token`). Keep the token out of files you commit by referencing an
environment variable.

```bash
uvx mcp-curb start --config .github/mcp.json && export CURB_TOKEN=$(cat ~/.local/state/mcp-curb/token)
```

!!! note "Unverified"
    Whether each agent supports a custom `Authorization` header for remote MCP servers, and
    whether it renders elicitation prompts, has to be checked per agent. Use the checklist at the
    end of this page and record the outcome here.

## GitHub Copilot CLI / VS Code

```json
{
  "servers": {
    "curb": {
      "type": "http",
      "url": "http://127.0.0.1:8765/mcp",
      "headers": { "Authorization": "Bearer ${CURB_TOKEN}" }
    }
  }
}
```

## OpenCode

```json
{
  "mcp": {
    "curb": {
      "type": "remote",
      "url": "http://127.0.0.1:8765/mcp",
      "headers": { "Authorization": "Bearer {env:CURB_TOKEN}" }
    }
  }
}
```

## Zed

```json
{
  "context_servers": {
    "curb": {
      "url": "http://127.0.0.1:8765/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

## Manual verification matrix

For Copilot CLI, OpenCode and Zed (ACP), against the HTTP endpoint with the bearer token:

- [ ] Connects with the `Authorization` header; `tools/list` shows namespaced tools
- [ ] A denied tool is hidden and a direct call is rejected
- [ ] A risky call shows an approval prompt; accept runs it, decline refuses it
- [ ] What happens when the client has no elicitation support (`on_no_elicit`)
- [ ] The rate limit blocks after the configured number of approved calls
