# mcp-curb

Local guardrails for coding-agent MCP tools: one entry point, read/write policy, approval,
rate limits and an audit log. Single user, local machine. Not a multi-tenant gateway.

**One policy, defined once, in the repo, for every coding agent and every teammate.**

![Architecture: agent, curb process and backends](https://raw.githubusercontent.com/fnonnenmacher/mcp-curb/main/docs/assets/architecture.svg)

- Check an `mcp.json` with `x-curb` rules into git; every agent only needs one HTTP MCP entry.
- Tools are classified `allow`, `risky` or `deny` by name. Risky calls need human approval
  **and** pass a persistent rate limit; everything is written to an audit log.
- Secrets are `${VAR}` references resolved in the curb's process only.

> **Guardrails, not a security boundary**, unless you apply the isolation recipe in the docs.
> It does not protect shell, git or network access.

## 60-second quick start

Needs [uv](https://docs.astral.sh/uv/). Install once (`uv tool install mcp-curb`) or prefix every
command with `uvx`.

```bash
mcp-curb check --config mcp.json     # validate, connect, list every tool's classification
mcp-curb start --config mcp.json     # detached; prints the endpoint and token location
mcp-curb audit                       # last 10 calls
mcp-curb stop
mcp-curb version --latest            # installed version, and whether a newer one exists
```

Point the agent at `http://127.0.0.1:8765/mcp` with `Authorization: Bearer <token>`. The
[documentation](https://fnonnenmacher.github.io/mcp-curb/) covers configuration, the threat model,
agent setup and the hardened recipe.

## Development setup

Everything runs through [uv](https://docs.astral.sh/uv/); no manual virtualenv or pip needed.

```bash
uv sync --all-groups             # create .venv, install runtime + dev + docs groups
uv run prek install              # install the git hook (hooks run through prek)
uv run prek run --all-files      # lint, format, type check, lock + docs-drift checks, docs build
uv run pytest                    # tests (tests/unit, tests/integration)
uv run mcp-curb --help           # run the CLI from the working tree
uv run python scripts/gen_docs.py  # regenerate docs/reference/* and the JSON Schema
uv run zensical serve            # preview the docs
uv build                         # build sdist + wheel
uv lock --upgrade                # refresh uv.lock
```

## License

MIT
