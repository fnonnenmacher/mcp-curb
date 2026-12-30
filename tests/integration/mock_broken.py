"""A stdio backend that answers every request after initialize with an error response."""

import json
import sys

for line in sys.stdin:
    request = json.loads(line)
    msg_id = request.get("id")
    if msg_id is None:
        continue
    if request["method"] == "initialize":
        result = {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "broken", "version": "1"},
        }
        print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}), flush=True)
    else:
        error = {"code": -32603, "message": "backend exploded"}
        print(json.dumps({"jsonrpc": "2.0", "id": msg_id, "error": error}), flush=True)
