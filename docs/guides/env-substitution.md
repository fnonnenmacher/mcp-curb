# Environment variables

Secrets stay out of the file. Every string value (`url`, `headers`, `args`, `env`, `command`,
paths) is resolved once at startup in the curb's own environment.

| Syntax | Meaning |
|---|---|
| `${VAR}` | Required. A missing or empty variable is a startup error naming the variable and where it is used. |
| `${VAR:-default}` | `default` when unset or empty. The default ends at the first `}`; `${}` cannot be nested inside it. |
| `$$` | A literal `$`. |
| `~` | Leading `~` expands to the home directory in path fields (`command`, `cwd`, `audit_log`, `state_db`). |

- There is no shell evaluation. Substituted values are not resolved again.
- `mcp-curb check` reports all unresolved variables at once.
- `--env-file /etc/mcp-curb/env` (`KEY=VALUE` lines, no shell evaluation) is loaded before
  substitution. Keep it `0600` and owned by the curb user. The real environment wins over the file.
- Resolved values of four or more characters are masked as `***` in audit previews and error
  messages. Keys named like `token`, `password`, `secret` or `authorization` are always masked.
