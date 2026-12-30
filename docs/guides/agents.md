# Agent setup

Every agent needs one remote HTTP MCP entry with the bearer token from the curb home
(`~/.local/state/mcp-curb/token`). Keep the token out of files you commit by referencing an
environment variable.

```bash
uvx mcp-curb start --config .github/mcp.json && export CURB_TOKEN=$(cat ~/.local/state/mcp-curb/token)
```

!!! note "Source of this page"
    The config shapes below were read from each project's changelog, issues and docs (December
    2026), not tested against a live client. Treat the manual verification matrix at the end as
    open until someone has run it, and record the outcome there.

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
- Known open issues that could affect this entry: custom headers reportedly dropped on the
  `initialize` request after an OAuth login, and bearer headers combined with OAuth discovery.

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
- Whether OpenCode completes the multi-round-trip approval retry was not verified.
- This is the V2 shape. The older V1 shape (`mcp.<name>` at the top level) was not checked.

## Zed

Not researched yet. A starting point, unverified:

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
