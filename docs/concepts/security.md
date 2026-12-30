# Security model

![Security philosophy: what the operator provides, what the curb isolates, what stays out of reach](../assets/security-philosophy.svg)

## The curb runs in a separate process from the agent

![Process separation: agent host process and executed code versus the curb](../assets/process-separation.svg)

The core problem: the agent host process and the code the agent executes are one trust domain.
Whatever the model makes them run can read that process's memory, environment and files. The
curb must never be the same process as either of them.

The curb is its own operating-system process. It is not a library or plugin inside the agent, and
the agent never loads its code, policy or credentials. Backend servers are children or remote
peers of the curb, never of the agent. That separation is what makes any isolation possible; how
strong it is depends on the user, container or host boundary the operator puts around it (below).

## Goal: process isolation for MCP credentials and policy

The MCP backends, their secrets, the policy, the limit counters and the audit log live in a
separate process (`mcp-curb`, an HTTP server on loopback). The agent can reach them only through
that process's single MCP endpoint, where policy, approval, rate limits and auditing are applied.
There is no stdio mode.

**Establishing and keeping that isolation is not this project's responsibility.** The curb
assumes the operator runs it so the agent cannot read its memory, environment, files or signals
(a different UID, a separate container or a remote host). It documents a recipe, see
[Hardened setup](../guides/hardened-setup.md), but does not enforce it.

| Setup | Isolation | What you get |
|---|---|---|
| **Same user as the agent** | None. The agent can read the curb's config and env and bypass it. | Guardrails against honest mistakes, runaway loops and accidental writes. |
| **Different UID / container / host** | Secrets and state readable only by the curb's user. | Credentials are not reachable by the agent; policy and limits cannot be bypassed through the MCP path. |

## What the curb does NOT protect

- **Takeover of the curb process.** If the agent can ptrace, signal, read `/proc/<pid>/environ`
  or `/proc/<pid>/mem`, or otherwise control the curb's process, all guarantees are void.
- **Same-user or root access.** Anything running as the curb's user, or as root, wins.
- **Secrets the agent can reach another way.** Files, environment variables, keychains, cloud
  credentials, git tokens or the shell's own credentials outside the curb.
- **Non-MCP paths.** Shell commands, `git`/`gh`, direct HTTP, DNS or any other network egress and
  data exfiltration. Use OS-level sandboxing for these.
- **Direct access to the backends.** If an agent can reach a backend's URL or spawn its command
  with valid credentials, the curb is bypassed.
- **Approval is not authenticated.** Elicitation goes through the agent's client. A malicious or
  prompt-injected agent can use a scripted client that auto-accepts. That is why risky calls also
  have a rate limit enforced inside the curb: a faked approval can only cause bounded damage.
- **Semantic risk of allowed calls.** The curb classifies by tool name; a tool classified `allow`
  can still be misused, and misclassified tools are the operator's configuration problem.
- **Prompt injection itself.** The curb limits what an injected agent can do through MCP, not
  whether it is injected.
- **Host compromise and supply-chain attacks** on backends or the curb's own dependencies.

## Known limitations of this release

- **Approval needs elicitation support in the client.** The curb supports both protocol eras (see
  [Request pipeline](pipeline.md)), but a client that does not declare elicitation, or does not
  show the prompt, falls back to `on_no_elicit` (`deny` by default).
- **Tool lists are read at startup.** A tool a backend adds later is hidden and rejected
  ("unknown to the curb") until the curb restarts, so it can never skip a deny rule. A backend
  whose listing fails at startup is not served at all until the curb restarts.
- **Rate limits apply to risky calls only.** `allow` calls are never limited.

## Wording

Call it "guardrails" or "isolation layer", never "security boundary", unless the operator has
applied the isolation recipe, and even then state the list above.
