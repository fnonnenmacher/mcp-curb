from pathlib import Path

import httpx
import pytest

from mcp_curb.audit import AuditLog
from mcp_curb.env import Redactor
from mcp_curb.runtime import Paths, build_app
from mcp_curb.settings import Config
from tests.integration.mocks import jira_like


async def client_for(tmp_path: Path) -> tuple[httpx.AsyncClient, str, AuditLog]:
    config = Config.model_validate(
        {"servers": {"jira": {"url": "http://x", "x-curb": {"limit": {"max": 5}}}}}
    )
    paths = Paths.for_home(tmp_path, config)
    app, _ = await build_app(config, paths, Redactor(), {"jira": jira_like()})
    token = paths.token.read_text().strip()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://curb")
    return client, token, AuditLog(paths.audit)


def hostile(audit: AuditLog) -> None:
    audit.record(
        server="jira",
        tool="jira_x",
        upstream="x",
        decision="deny",
        rule="r",
        arguments={"q": "<script>alert(1)</script><img src=x onerror=1>"},
    )


async def test_health_is_open_and_bare(tmp_path: Path) -> None:
    client, _, _ = await client_for(tmp_path)
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/audit", "/audit.json", "/audit/rows", "/mcp"])
async def test_everything_else_needs_the_token(tmp_path: Path, path: str) -> None:
    client, token, _ = await client_for(tmp_path)
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers={"Authorization": "Bearer wrong"})).status_code == 401
    if path != "/mcp":  # the MCP app needs its lifespan; covered by the lifecycle test
        ok = await client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert ok.status_code == 200


async def test_token_query_sets_httponly_strict_cookie_and_redirects(tmp_path: Path) -> None:
    client, token, _ = await client_for(tmp_path)
    response = await client.get(f"/audit?token={token}")
    assert response.status_code == 303
    assert response.headers["location"] == "/audit"
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    # the cookie now authorizes the page, but not the MCP endpoint
    client.cookies.set("curb_token", token)
    assert (await client.get("/audit")).status_code == 200
    assert (await client.get("/mcp")).status_code == 401


async def test_wrong_query_token_is_rejected(tmp_path: Path) -> None:
    client, _, _ = await client_for(tmp_path)
    assert (await client.get("/audit?token=nope")).status_code == 401


async def test_hostile_arguments_are_html_escaped(tmp_path: Path) -> None:
    client, token, audit = await client_for(tmp_path)
    hostile(audit)
    headers = {"Authorization": f"Bearer {token}"}
    for path in ("/audit", "/audit/rows"):
        body = (await client.get(path, headers=headers)).text
        assert "<script>alert(1)" not in body
        assert "<img src=x" not in body
        assert "&lt;script&gt;" in body


async def test_audit_page_shows_limits_and_json(tmp_path: Path) -> None:
    client, token, audit = await client_for(tmp_path)
    hostile(audit)
    headers = {"Authorization": f"Bearer {token}"}
    page = (await client.get("/audit", headers=headers)).text
    assert "0 / 5 per 1h" in page
    assert "/audit/htmx.min.js" in page
    data = (await client.get("/audit.json?n=5", headers=headers)).json()
    assert data[0]["decision"] == "deny"
    assert (await client.get("/audit.json?n=x", headers=headers)).status_code == 400
    js = await client.get("/audit/htmx.min.js", headers=headers)
    assert js.headers["content-type"].startswith("text/javascript")
