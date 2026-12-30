# mcp-curb

Local guardrails for coding-agent MCP tools: one entry point, read/write policy, approval,
rate limits and an audit log. Single user, local machine. Not a multi-tenant gateway.

**One policy, defined once, in the repo, for every coding agent and every teammate.**

> Status: early development. See the design notes for the planned feature set.

## Development setup

Everything runs through [uv](https://docs.astral.sh/uv/); no manual virtualenv or pip needed.

```bash
uv sync --all-groups             # create .venv, install runtime + dev + docs groups
uv run prek install              # install the git hook (hooks run through prek)
uv run prek run --all-files      # lint, format, type check, lockfile check
uv run pytest                    # tests (tests/unit, tests/integration)
uv run mcp-curb --help           # run the CLI from the working tree
uv run zensical serve            # preview the docs (once docs/ exists)
uv build                         # build sdist + wheel
uv lock --upgrade                # refresh uv.lock
```
