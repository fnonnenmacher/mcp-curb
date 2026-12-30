import sys
from pathlib import Path

from fastmcp import Client

from mcp_curb.server import build_server
from mcp_curb.settings import Config

MOCK = str(Path(__file__).parent / "mock_stdio.py")


async def test_stdio_backend_gets_only_explicit_env(monkeypatch) -> None:
    monkeypatch.setenv("CURB_PRIVATE_SECRET", "must-not-leak")
    cfg = Config.model_validate(
        {
            "servers": {
                "mock": {"command": sys.executable, "args": [MOCK], "env": {"BACKEND_KEY": "k-123"}}
            }
        }
    )
    built = await build_server(cfg)
    async with Client(built.app) as client:
        assert (await client.call_tool("mock_read_env", {"name": "BACKEND_KEY"})).data == "k-123"
        leaked = await client.call_tool("mock_read_env", {"name": "CURB_PRIVATE_SECRET"})
        assert leaked.data == ""
