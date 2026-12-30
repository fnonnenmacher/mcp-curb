# Contributing

## Development setup

Everything runs through [uv](https://docs.astral.sh/uv/); no manual virtualenv or pip needed.

```bash
uv sync --all-groups               # create .venv, install runtime + dev + docs groups
uv run prek install                # install the git hook (hooks run through prek)
uv run prek run --all-files        # lint, format, type check, lock + docs-drift checks, docs build
uv run pytest                      # tests (tests/unit, tests/integration)
uv run mcp-curb --help             # run the CLI from the working tree
uv run python scripts/gen_docs.py  # regenerate docs/reference/* and the JSON Schema
uv run zensical serve              # preview the docs
uv build                           # build sdist + wheel
uv lock --upgrade                  # refresh uv.lock
```

The generated pages `docs/reference/*` and `docs/assets/mcp-curb.schema.json` come from the code;
the pre-commit hook fails when they are out of date.

## Releasing

There is no release branch. A push to `main` that changes the package (`src/`,
`pyproject.toml`, `uv.lock` or `LICENSE`) publishes the version in `pyproject.toml` to PyPI through
trusted publishing (`uv build`, then OIDC, no stored token), then a `v<version>` tag and a GitHub
Release with generated notes and the built files are created for the released commit. Docs-only pushes do not release. A
manual run of the `main` workflow (Actions tab, "Run workflow") also releases.

After a successful release a bot commit raises the version (patch by default; put `[minor]` or
`[major]` in the released commit message for larger steps), refreshes `uv.lock` and carries
`[skip release]`. Runs are serialized (`concurrency: release`), so two quick merges cannot race.
PyPI never accepts a version twice; if the bump fails, the next release fails loudly.

One-time setup:

1. **PyPI trusted publisher**: repository `fnonnenmacher/mcp-curb`, workflow file `main.yml` (the
   publishing job lives in that file; do not rename it without updating PyPI), environment "any".
   The job runs in the GitHub environment `pypi`; add required reviewers there for a manual
   approval before each release.
2. **Bump commit**: the `bump` job pushes to `main` with the workflow's `GITHUB_TOKEN`. That works
   while `main` has no branch protection or ruleset requiring pull requests or checks. If you add
   one, use a GitHub App token or deploy key allowed to bypass it. Commits pushed with
   `GITHUB_TOKEN` do not start new workflow runs.
3. **GitHub Pages**: source "GitHub Actions"; custom domain `nonnenmacher.dev`.

## Manual agent verification

Not automated. For each agent (Copilot CLI, OpenCode, Zed) against the HTTP endpoint with the
bearer token:

- [ ] Connects with the `Authorization` header; `tools/list` shows namespaced tools
- [ ] A denied tool is hidden and a direct call is rejected
- [ ] A risky call shows an approval prompt; accept runs it, decline refuses it
- [ ] Behaviour when the client has no elicitation support (`on_no_elicit`)
- [ ] The rate limit blocks after the configured number of approved calls
