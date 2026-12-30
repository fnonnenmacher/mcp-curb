# FAQ

**Is this a security boundary?** Only if you apply the isolation recipe, and even then see the
[list of what it does not protect](concepts/security.md). Otherwise it is guardrails against
mistakes.

**Why do risky calls need both approval and a rate limit?** Approval goes through the agent's
client, so a scripted client can fake it. The limit is enforced inside the curb whatever way the
approval was obtained, so a faked approval can only do bounded damage.

**Why does a risky call say "not approved (unsupported)"?** The client cannot be asked: it did
not declare elicitation support. Set `on_no_elicit` to `allow` to let such clients proceed (the rate limit still applies), or use
a client that supports elicitation.

**A backend added a tool, why is it missing?** Tool lists are read at startup, and an unknown tool
is hidden and rejected so it cannot bypass policy. Restart the curb.

**Tools of a backend are missing, with no error in the agent?** Look at `mcp-curb status` and the
Backends section of `/audit`: a backend that fails to list its tools is reported there with the
error. `mcp-curb check` exits 1 in that case. Backends of any MCP protocol era work; the curb
negotiates the version with each one.

**Why is a tool called `jira_get_issue` and not `jira_jira_get_issue`?** The prefix is not added
when the upstream name already starts with the namespace.

**Can I limit `allow` tools?** No. Only risky calls are rate limited.

**Where is the state?** In the curb home, `~/.local/state/mcp-curb/` by default. `mcp-curb status`
prints it.
