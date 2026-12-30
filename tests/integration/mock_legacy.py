"""A hand-rolled pre-2026 MCP stdio server (``python mock_legacy.py``).

Speaks raw JSON-RPC like older servers do: no ``cacheScope`` / ``resultType`` on list results,
protocol version 2025-06-18, and an error response for anything it does not implement.
"""

import json
import sys

TOOLS = [
    {
        "name": "export_diagram",
        "description": "Export a diagram",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}},
    },
    {"name": "list_diagrams", "inputSchema": {"type": "object", "properties": {}}},
]


def reply(msg_id: object, result: dict) -> None:
    print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}), flush=True)


def fail(msg_id: object, code: int, message: str) -> None:
    error = {"code": code, "message": message}
    print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "error": error}), flush=True)


for line in sys.stdin:
    request = json.loads(line)
    method, msg_id = request.get("method"), request.get("id")
    if msg_id is None:
        continue  # notification
    if method == "initialize":
        reply(
            msg_id,
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "legacy-mock", "version": "1"},
            },
        )
    elif method == "tools/list":
        reply(msg_id, {"tools": TOOLS})
    elif method == "tools/call":
        name = request["params"]["name"]
        reply(msg_id, {"content": [{"type": "text", "text": f"ran {name}"}]})
    elif method == "ping":
        reply(msg_id, {})
    else:  # prompts/list, resources/list, server/discover, ...
        fail(msg_id, -32601, f"Method not found: {method}")
