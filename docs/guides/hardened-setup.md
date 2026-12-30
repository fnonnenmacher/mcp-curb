# Hardened setup

The curb only isolates credentials if the agent cannot read the curb's memory, environment or
files. This page is a recipe; **it is the operator's responsibility** and is not enforced.

## Dedicated user with a sudoers launcher

1. Create a user `curb`. Put the config and env file in a directory owned by `curb`, mode `0600`.
2. Install the tool for that user: `sudo -u curb uv tool install mcp-curb`.
3. Write `/usr/local/bin/mcp-curb-launch` (root-owned, not writable by the agent). It takes no
   arguments and fixes the config path, env file and home:

   ```bash
   #!/bin/sh
   export MCP_CURB_HOME=/var/lib/mcp-curb
   exec /home/curb/.local/bin/mcp-curb start \
     --config /etc/mcp-curb/mcp.json --env-file /etc/mcp-curb/env
   ```

4. Allow exactly that command without arguments, via `visudo`:

   ```text
   agentuser ALL=(curb) NOPASSWD: /usr/local/bin/mcp-curb-launch ""
   ```

5. The agent's user starts the curb with `sudo -u curb /usr/local/bin/mcp-curb-launch`. The
   bearer token lives in `/var/lib/mcp-curb/token`; give the agent a copy through a channel that
   does not expose backend secrets.

## Other hardening

- Kernel: set `kernel.yama.ptrace_scope=2` (or 3) so the agent cannot ptrace the curb.
- Do not run the agent as root or in the curb's user.
- Backends only get their explicit `env`; never forward the agent's environment.

## Devcontainer

Call it from the existing root-services start script and pre-install the tool with
`uv tool install mcp-curb` instead of using `uvx` at runtime, for a fast start.

## Supervisors

The server itself is always foreground (`mcp-curb serve`), so it fits a systemd unit, a launchd
plist or a container entrypoint directly. Use `--allow-non-loopback` only deliberately, for
example inside a container that publishes the port to loopback only.
