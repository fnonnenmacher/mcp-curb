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

Rules that avoid surprises:

- The limit is enforced inside the curb whatever way the approval was obtained. Approval alone
  is not enough, because a scripted client can auto-accept.
- Name rules always win over annotations.
