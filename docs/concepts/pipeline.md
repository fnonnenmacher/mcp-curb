# Request pipeline

![Request pipeline](../assets/request-pipeline.svg)

1. Resolve the namespaced tool name (`jira_update_issue`) to its server and upstream tool.
2. Match the server's rules, first match wins: `deny`, then `allow`, then `risky`. Globs match the
   un-prefixed upstream name. No match uses the tool's annotations (`readOnlyHint` allows,
   `destructiveHint` makes it risky), then the top-level `unclassified` (default `risky`).
3. `deny`: MCP error, audited, stop. Denied tools are also hidden from `tools/list`.
4. `risky`: ask for approval through MCP elicitation. Declined, cancelled or unsupported
   (per `on_no_elicit`) is an error, audited, stop.
5. `risky` with a configured `limit`: atomically check and record the call in the SQLite window.
   Over the limit is an error. Only executed risky calls count; declined ones do not.
6. Forward to the backend and audit the result (success or error, duration).

## Approval in the two protocol eras

- **Handshake era:** the curb sends `elicitation/create` during the call and waits for the answer.
- **2026-07-28 era (multi-round-trip requests):** there are no server-initiated requests. The first
  `tools/call` ends with an `InputRequiredResult` holding the question and a `requestState`; the
  client asks the user and retries the same call with the answer. The tool runs only on that retry.
  Nothing is audited as approved or counted against the limit until then.
- `requestState` is attacker-controlled input, so the MCP SDK seals it (AES-GCM under a key held
  only by the curb process), expires it after 120 seconds and binds it to the tool, its
  arguments and the server. The curb adds a single-use nonce and checks the approved tool and
  argument digest again, so an accepted retry cannot be replayed or reused for another call.
  Pending approvals do not survive a curb restart.
- The prompt asks for a required `approve` checkbox rather than an empty form, because some clients
  accept empty forms without showing them.
- The curb's `inputResponses` and `requestState` are removed before the call is forwarded, so
  backends never see them.

Rules that avoid surprises:

- The limit is enforced inside the curb whatever way the approval was obtained. Approval alone
  is not enough, because a scripted client can auto-accept.
- Name rules always win over annotations.
