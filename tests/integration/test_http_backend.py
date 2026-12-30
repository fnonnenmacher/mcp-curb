"""A real HTTP front in front of a real HTTP backend that insists on its own credentials."""

from pathlib import Path

from fastmcp import Client
from fastmcp.client.auth import BearerAuth
from fastmcp.client.transports import StreamableHttpTransport

from mcp_curb.env import Redactor
from mcp_curb.health import BackendHealth
from mcp_curb.runtime import Paths, build_app
from mcp_curb.settings import Config
from tests.integration.http_servers import Backend, serve


async def test_inbound_headers_are_not_forwarded_to_remote_backends(tmp_path: Path) -> None:
    """Regression: the proxy forwarded the agent's HTTP headers (Mcp-Protocol-Version, custom
    headers) to remote backends, which rejected them, so jira/confluence listed 0 tools."""
    backend = Backend()
    with serve(backend.app) as backend_url:
        config = Config.model_validate(
            {
                "servers": {
                    "remote": {
                        "type": "http",
                        "url": f"{backend_url}/mcp",
                        "headers": {"X-Backend-Token": Backend.SECRET},
                        "x-curb": {"allow": ["*"]},
                    }
                }
            }
        )
        paths = Paths.for_home(tmp_path, config)
        asgi, built = await build_app(config, paths, Redactor())
        assert built.issues == {}
        token = paths.token.read_text().strip()
        with serve(asgi) as curb_url:
            backend.seen.clear()
            hostile = {
                "Mcp-Protocol-Version": "2099-01-01",
                "X-Backend-Token": "attacker-chosen",
                "X-Agent-Custom": "leak-me",
            }
            transport = StreamableHttpTransport(
                f"{curb_url}/mcp", auth=BearerAuth(token), headers=hostile
            )
            async with Client(transport) as client:
                assert {t.name for t in await client.list_tools()} == {"remote_whoami"}
                result = await client.call_tool("remote_whoami", {})
                assert result.data == "backend-ok"
        for headers in backend.seen:
            assert headers.get("x-backend-token") == Backend.SECRET
            assert "x-agent-custom" not in headers
            assert headers.get("mcp-protocol-version") != "2099-01-01"
            assert Redactor().mask(headers.get("authorization", "")) != f"Bearer {token}"
            assert token not in headers.get("authorization", "")
    assert BackendHealth(paths.backends).read() == []
