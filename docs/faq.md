# FAQ

**Is this a security boundary?** Only if you apply the isolation recipe, and even then see the
[list of what it does not protect](concepts/security.md). Otherwise it is guardrails against
mistakes.

**Why do risky calls need both approval and a rate limit?** Approval goes through the agent's
client, so a scripted client can fake it. The limit is enforced inside the curb whatever way the
approval was obtained, so a faked approval can only do bounded damage.

**Why does a risky call say "not approved (unsupported)"?** The client cannot be asked: it has no
elicitation support, or it connected on the newer protocol era without server-initiated requests.
Set `on_no_elicit` to `allow` to let such clients proceed (the rate limit still applies), or use
a client that supports elicitation.

**A backend added a tool, why is it missing?** Tool lists are read at startup. Restart the curb.

**Why is a tool called `jira_get_issue` and not `jira_jira_get_issue`?** The prefix is not added
when the upstream name already starts with the namespace.

**Can I limit `allow` tools?** No. Only risky calls are rate limited.

**Where is the state?** In the curb home, `~/.local/state/mcp-curb/` by default. `mcp-curb status`
prints it.
