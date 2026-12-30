# Releasing

!!! warning "Publishing is on, the automatic version bump is not"
    A push to `main` that changes the package (`src/`, `pyproject.toml`, `uv.lock`, `LICENSE`)
    publishes the version in `pyproject.toml` to PyPI. PyPI never accepts the same version twice,
    so until the `bump` job in `.github/workflows/main.yml` is enabled, raise the version in
    `pyproject.toml` by hand before merging the next package change. Docs-only commits do not
    release.

The flow:

- There is no release branch and no tags: every commit to `main` that changes the package is
  released automatically (`uv build`, then PyPI trusted publishing).
- After a successful release a bot commit raises the version in `pyproject.toml` (patch by
  default; `[minor]` or `[major]` in the released commit message for larger steps), refreshes
  `uv.lock` and carries `[skip release]` so it does not release again.
- Serialized with `concurrency: { group: release, cancel-in-progress: false }`.

## One-time setup

1. **PyPI trusted publisher** (done): repository `fnonnenmacher/mcp-curb`, workflow file
   `main.yml` (the publishing job lives in that file; do not rename it without updating PyPI),
   environment left as "any". The job runs in the GitHub environment `pypi`, which GitHub creates on
   first use; add required reviewers there if you want a manual approval before each release.
2. **Bypass credential for the bump commit.** Pushing to a protected `main` needs a credential
   allowed to bypass the pull-request rule: a GitHub App token or a deploy key. The default
   `GITHUB_TOKEN` is not enough. Store it as a secret and use it in the `bump` job.
3. **GitHub Pages**: set the source to "GitHub Actions".
4. Optional, to automate versions: store the credential from step 2 as the secret
   `RELEASE_BOT_TOKEN` and uncomment the `bump` job in `main.yml`.
