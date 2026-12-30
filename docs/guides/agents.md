# Agent setup

Every agent needs one remote HTTP MCP entry with the bearer token from the curb home
(`~/.local/state/mcp-curb/token`). Keep the token out of files you commit by referencing an
environment variable.

```bash
uvx mcp-curb start --config .github/mcp.json && export CURB_TOKEN=$(cat ~/.local/state/mcp-curb/token)
```

!!! note
    These config shapes come from each agent's own documentation and changelog. If one does not
    work for you, please [open an issue](https://github.com/fnonnenmacher/mcp-curb/issues).

Approval prompts need a client that supports MCP elicitation. Both the handshake era and the
2026-07-28 multi-round-trip era are supported by the curb (see
[Request pipeline](../concepts/pipeline.md)).

## GitHub Copilot CLI

Copilot CLI reads, in the workspace, `.github/mcp.json`, `.mcp.json` or `.copilot/mcp-config.json`
(comments and trailing commas are allowed; `.mcp.json` wins over `.github/mcp.json` in the same
directory), and a user-level `mcp-config.json` in its config directory. `--additional-mcp-config`
adds a file for one run. The top-level key is `mcpServers`.

```json
{
  "mcpServers": {
    "curb": {
      "type": "http",
      "url": "http://127.0.0.1:8765/mcp",
      "headers": { "Authorization": "Bearer ${CURB_TOKEN}" },
      "tools": ["*"]
    }
  }
}
```

- `${VAR}` in `headers` is expanded once when the config loads. Remote servers only get static
  headers; there is no `${input:...}` support and no dynamic header helper (open issues).
- Copilot's own `--allow-tool` / `--deny-tool` take patterns like `curb(jira_get_issue)` and
  match the tool name as the curb advertises it. Deny rules win even with `--allow-all-tools`,
  so a team may add a second layer there. With `--allow-all-tools` Copilot does not prompt,
  while the curb still applies its own rules.
- It advertises elicitation (form and URL mode) and has shipped MCP 2026-07-28 support
  (changelog 1.0.82).
- If the entry does not connect, check the agent's open issues about custom headers combined with
  OAuth login or OAuth discovery.

## OpenCode

OpenCode 2.x configures MCP servers under `mcp.servers` in `opencode.json`. Remote servers use
OAuth by default, so set `"oauth": false` to authenticate with the header alone.

```json
{
  "mcp": {
    "servers": {
      "curb": {
        "type": "remote",
        "url": "http://127.0.0.1:8765/mcp",
        "oauth": false,
        "headers": { "Authorization": "Bearer {env:CURB_TOKEN}" }
      }
    }
  }
}
```

- Environment substitution is `{env:NAME}`; shell `$NAME` is not expanded.
- OpenCode has its own permission rules (`allow`, `deny`, `ask`; default `ask`) whose action for an
  MCP tool is `<server>_<tool>`. Expect a second prompt on `curb_*` calls unless you allow them
  there.
- It advertises elicitation but has open bugs: an empty form is accepted without asking the
  user, and elicitations are not forwarded to ACP clients. The curb's approval prompt therefore
  has a required `approve` checkbox instead of an empty form, so it cannot be auto-accepted that
  way.
- This is the OpenCode 2.x config shape.

## Zed

Zed has not been tested with the curb yet. A starting point:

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
