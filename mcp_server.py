"""stdio MCP for Cursor: rank / search / get catalog items."""
from __future__ import annotations

import json
import sys

from catalog import ensure_db, get_item, graph_payload, rank_for_task, record_outcome, search, tops

TOOLS = [
    {
        "name": "rank_for_task",
        "description": "Rank skills and MCPs for a task. Returns matching domains (design, writing, programming, video, automation, research, data, ops) and top items. Call before non-trivial work.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "What the user wants to do"},
                "k": {"type": "integer", "description": "How many items to return", "default": 7},
            },
            "required": ["task"],
        },
    },
    {
        "name": "tops",
        "description": "Top-3 useful skills/MCPs per domain with comparisons, or top-3 for a specific task. Call after rank_for_task.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {
                    "type": "string",
                    "description": "design | writing | programming | video | automation | research | data | ops",
                },
                "task": {"type": "string", "description": "Optional task; if set, rank top-k for that task"},
                "k": {"type": "integer", "description": "How many items per table", "default": 3},
            },
        },
    },
    {
        "name": "search",
        "description": "Keyword search over catalog items (skills, MCPs, plugins).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "kind": {"type": "string", "enum": ["skill", "mcp", "plugin", "rule", "repo"]},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get",
        "description": "Get one catalog item by id, e.g. skill:figma-use or mcp:figma.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "graph_summary",
        "description": "Domain counts and optional subgraph for one domain.",
        "inputSchema": {
            "type": "object",
            "properties": {"domain": {"type": "string"}},
        },
    },
    {
        "name": "record_outcome",
        "description": "Record whether a catalog item helped for a task (learns ranking later).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string"},
                "item_id": {"type": "string"},
                "helpful": {"type": "boolean"},
            },
            "required": ["task", "item_id", "helpful"],
        },
    },
]


def _read_message() -> dict | None:
    headers: dict[str, str] = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        key, _, value = line.decode("utf-8").partition(":")
        headers[key.strip().lower()] = value.strip()
    length = int(headers.get("content-length") or 0)
    if not length:
        return None
    raw = sys.stdin.buffer.read(length)
    return json.loads(raw.decode("utf-8"))


def _write_message(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii"))
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()


def _result(req_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _error(req_id, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": message}}


def call_tool(name: str, arguments: dict) -> dict:
    con = ensure_db()
    if name == "rank_for_task":
        return rank_for_task(con, arguments["task"], int(arguments.get("k") or 7))
    if name == "tops":
        return tops(
            con,
            domain=arguments.get("domain"),
            task=arguments.get("task"),
            k=int(arguments.get("k") or 3),
        )
    if name == "search":
        return {"items": search(con, arguments["query"], arguments.get("kind"))}
    if name == "get":
        item = get_item(con, arguments["id"])
        if not item:
            raise KeyError(arguments["id"])
        return item
    if name == "graph_summary":
        payload = graph_payload(con, arguments.get("domain"))
        return {
            "domains": payload["domains"],
            "node_count": len(payload["nodes"]),
            "edge_count": len(payload["edges"]),
            "nodes": [
                {"id": n["id"], "label": n["label"], "kind": n["kind"], "domain": n.get("domain")}
                for n in payload["nodes"]
            ],
        }
    if name == "record_outcome":
        record_outcome(con, arguments["task"], arguments["item_id"], bool(arguments["helpful"]))
        return {"ok": True}
    raise KeyError(name)


def handle(msg: dict) -> dict | None:
    method = msg.get("method")
    req_id = msg.get("id")
    if method == "initialize":
        return _result(
            req_id,
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mcp-catalog", "version": "0.1.0"},
            },
        )
    if method == "tools/list":
        return _result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        try:
            result = call_tool(params.get("name"), params.get("arguments") or {})
            text = json.dumps(result, ensure_ascii=False, indent=2)
            return _result(req_id, {"content": [{"type": "text", "text": text}]})
        except Exception as exc:  # noqa: BLE001
            return _result(
                req_id,
                {"content": [{"type": "text", "text": str(exc)}], "isError": True},
            )
    if method == "ping":
        return _result(req_id, {})
    if req_id is not None:
        return _error(req_id, f"unknown method {method}")
    return None


def main() -> None:
    ensure_db()
    while True:
        msg = _read_message()
        if msg is None:
            break
        reply = handle(msg)
        if reply is not None:
            _write_message(reply)


if __name__ == "__main__":
    main()
