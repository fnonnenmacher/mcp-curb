# Releasing

!!! warning "Publishing is disabled for now"
    The package version is `0.0.1` and the publish and version-bump jobs in
    `.github/workflows/main.yml` are commented out until publishing has been tested manually and
    approved.

The intended flow, once enabled:

- There is no release branch and no tags: every commit to `main` that changes the package is
  released automatically (`uv build`, then PyPI trusted publishing).
- After a successful release a bot commit raises the version in `pyproject.toml` (patch by
  default; `[minor]` or `[major]` in the released commit message for larger steps), refreshes
  `uv.lock` and carries `[skip release]` so it does not release again.
- Serialized with `concurrency: { group: release, cancel-in-progress: false }`.

## One-time setup

1. **PyPI trusted publisher** for the project, workflow file `main.yml` (the publishing job lives
   in that file; do not rename it without updating PyPI) and environment `pypi`.
2. **Bypass credential for the bump commit.** Pushing to a protected `main` needs a credential
   allowed to bypass the pull-request rule: a GitHub App token or a deploy key. The default
   `GITHUB_TOKEN` is not enough. Store it as a secret and use it in the `bump` job.
3. **GitHub Pages**: set the source to "GitHub Actions".
4. Enable the commented jobs in `main.yml`.
