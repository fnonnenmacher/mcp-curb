# Releasing

A push to `main` that changes the package (`src/`, `pyproject.toml`, `uv.lock`, `LICENSE`)
publishes the version in `pyproject.toml` to PyPI, then a bot commit raises the version for the
next release. Docs-only commits do not release.

The flow:

- There is no release branch and no tags: every commit to `main` that changes the package is
  released automatically (`uv build`, then PyPI trusted publishing).
- After a successful release a bot commit raises the version in `pyproject.toml` (patch by
  default; `[minor]` or `[major]` in the released commit message for larger steps), refreshes
  `uv.lock` and carries `[skip release]`. The released version is the one in the commit; the bot
  commit holds the next one.
- Serialized with `concurrency: { group: release, cancel-in-progress: false }`.

## One-time setup

1. **PyPI trusted publisher** (done): repository `fnonnenmacher/mcp-curb`, workflow file
   `main.yml` (the publishing job lives in that file; do not rename it without updating PyPI),
   environment left as "any". The job runs in the GitHub environment `pypi`, which GitHub creates on
   first use; add required reviewers there if you want a manual approval before each release.
2. **Pushing the bump commit.** The `bump` job pushes to `main` with the workflow's own
   `GITHUB_TOKEN` (`contents: write`). That works while `main` has no branch protection or
   ruleset requiring pull requests or status checks. If you add one, the default token is
   rejected: switch the job's checkout to a GitHub App token or a deploy key that is allowed to
   bypass the rule. Commits pushed with `GITHUB_TOKEN` do not start new workflow runs, so the bump
   commit triggers no tests or docs run (it also carries `[skip release]` as a guard).
3. **GitHub Pages**: set the source to "GitHub Actions".
