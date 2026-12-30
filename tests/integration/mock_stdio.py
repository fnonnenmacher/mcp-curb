"""Runnable mock backend (``python mock_stdio.py``) for the spawned-subprocess scenarios."""

import os

from fastmcp import FastMCP

mcp = FastMCP("stdio-mock")


@mcp.tool
def env_keys() -> list[str]:
    return sorted(os.environ)


@mcp.tool
def read_env(name: str) -> str:
    return os.environ.get(name, "")


if __name__ == "__main__":
    mcp.run()
