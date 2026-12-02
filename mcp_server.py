"""Zero-dependency Model Context Protocol (MCP) stdio server for J.A.R.V.I.S.

Connects the VoiceOS desktop app (and any MCP client like Claude Desktop / Cursor)
directly to your live J.A.R.V.I.S agent, Dynamic Island Notch, Smart Stack tasks,
long-term memory, timers, and scratchpad notes.

Run via VoiceOS -> Integrations -> Custom MCP Server:
  Command: python
  Args:    ["g:/jarvis/mcp_server.py"]
"""

from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Ensure repo root is on sys.path even when launched from another working directory
REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Never write logs to stdout (stdout is reserved exclusively for MCP JSON-RPC frames)
logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("jarvis.mcp")

NOTCH_API = os.environ.get("JARVIS_NOTCH_API", "http://127.0.0.1:18765").rstrip("/")
PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "jarvis-mcp", "version": "1.0.0"}


def _http_json(method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 15.0) -> tuple[bool, Any]:
    url = f"{NOTCH_API}{path}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return True, (json.loads(raw) if raw.strip() else {})
    except Exception as exc:
        return False, str(exc)


def _get_db_and_owner():
    import config
    from database.repository import db

    db.init()
    return db, (config.OWNER_ID or None)


TOOLS: list[dict[str, Any]] = [
    {
        "name": "jarvis_ask",
        "description": (
            "Ask J.A.R.V.I.S a question or execute any J.A.R.V.I.S agent workflow "
            "(desktop actions, Gmail, Calendar, Drive, GitHub, Telegram, web research). "
            "Set with_screen=true when the request refers to what is currently visible on the user's monitor."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Natural-language question or command for J.A.R.V.I.S."},
                "with_screen": {
                    "type": "boolean",
                    "description": "Attach a live screenshot of the primary monitor for visual context.",
                    "default": False,
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "jarvis_notify_notch",
        "description": "Display a live toast notification on The J.A.R.V.I.S Notch Dynamic Island.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short notification title."},
                "body": {"type": "string", "description": "Notification message body."},
                "source": {"type": "string", "description": "Source badge label (default: VoiceOS).", "default": "VoiceOS"},
            },
            "required": ["title", "body"],
        },
    },
    {
        "name": "jarvis_tasks_list",
        "description": "List open tasks shown in J.A.R.V.I.S's Smart Stack.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Maximum number of tasks to return.", "default": 15}
            },
        },
    },
    {
        "name": "jarvis_task_add",
        "description": "Add a new task to J.A.R.V.I.S's Smart Stack.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Task description."},
                "due_at": {"type": "string", "description": "Optional due date/time string.", "default": ""},
                "priority": {
                    "type": "string",
                    "enum": ["low", "normal", "high"],
                    "default": "normal",
                },
            },
            "required": ["title"],
        },
    },
    {
        "name": "jarvis_task_complete",
        "description": "Mark a J.A.R.V.I.S task as completed by its numeric ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "integer", "description": "Numeric task ID from jarvis_tasks_list."}},
            "required": ["task_id"],
        },
    },
    {
        "name": "jarvis_memory_search",
        "description": "Search J.A.R.V.I.S's persistent long-term memory and saved user facts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword or topic to search (empty returns recent facts).", "default": ""},
                "limit": {"type": "integer", "default": 15},
            },
        },
    },
    {
        "name": "jarvis_memory_save",
        "description": "Save an important fact, preference, or note into J.A.R.V.I.S's long-term memory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fact": {"type": "string", "description": "The fact or preference to remember."},
                "category": {"type": "string", "default": "general"},
            },
            "required": ["fact"],
        },
    },
    {
        "name": "jarvis_timer_start",
        "description": "Start a live countdown timer on The J.A.R.V.I.S Notch.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "seconds": {"type": "integer", "description": "Timer duration in seconds (e.g. 1500 for 25 min)."},
                "label": {"type": "string", "description": "Label shown on the Notch timer.", "default": "Focus Timer"},
            },
            "required": ["seconds"],
        },
    },
    {
        "name": "jarvis_timer_stop",
        "description": "Stop/cancel the currently active countdown timer on The J.A.R.V.I.S Notch.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "jarvis_notes_read",
        "description": "Read the current contents of The J.A.R.V.I.S Notch Scratchpad.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "jarvis_notes_append",
        "description": "Append a line or note to The J.A.R.V.I.S Notch Scratchpad.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "Text to append to the scratchpad."}},
            "required": ["text"],
        },
    },
]


def _execute_tool(name: str, args: dict[str, Any]) -> tuple[str, bool]:
    """Execute an MCP tool and return (text_result, is_error)."""
    try:
        if name == "jarvis_ask":
            query = str(args.get("query") or "").strip()
            with_screen = bool(args.get("with_screen", False))
            if not query:
                return "Error: 'query' is required.", True
            ok, data = _http_json("POST", "/chat", {"query": query, "with_screen": with_screen}, timeout=90.0)
            if ok and isinstance(data, dict):
                return str(data.get("reply") or "Done."), False
            return f"J.A.R.V.I.S live runtime not reachable on {NOTCH_API} ({data}). Start main.py first.", True

        if name == "jarvis_notify_notch":
            title = str(args.get("title") or "J.A.R.V.I.S").strip()
            body = str(args.get("body") or "").strip()
            source = str(args.get("source") or "VoiceOS").strip()
            ok, data = _http_json("POST", "/notify", {"title": title, "body": body, "source": source}, timeout=5.0)
            if ok:
                return f"Displayed Notch notification: {title}", False
            return f"Could not reach J.A.R.V.I.S Notch ({data}).", True

        if name == "jarvis_tasks_list":
            limit = max(1, min(50, int(args.get("limit", 15) or 15)))
            db, owner_id = _get_db_and_owner()
            tasks = db.list_tasks(status="open", limit=limit, user_id=owner_id) or []
            if not tasks:
                return "No open tasks.", False
            lines = [f"#{t.get('id')}: {t.get('title')} (priority={t.get('priority', 'normal')})" for t in tasks]
            return "\n".join(lines), False

        if name == "jarvis_task_add":
            title = str(args.get("title") or "").strip()
            if not title:
                return "Error: 'title' is required.", True
            due_at = str(args.get("due_at") or "").strip()
            priority = str(args.get("priority") or "normal").strip()
            db, owner_id = _get_db_and_owner()
            tid = db.add_task(title=title, due_at=due_at, priority=priority, user_id=owner_id)
            return f"Added task #{tid}: {title}", False

        if name == "jarvis_task_complete":
            tid = int(args.get("task_id", 0) or 0)
            if tid <= 0:
                return "Error: valid positive 'task_id' is required.", True
            db, owner_id = _get_db_and_owner()
            ok = db.complete_task(tid, user_id=owner_id)
            return (f"Completed task #{tid}." if ok else f"Task #{tid} not found."), (not ok)

        if name == "jarvis_memory_search":
            q = str(args.get("query") or "").strip()
            limit = max(1, min(50, int(args.get("limit", 15) or 15)))
            db, owner_id = _get_db_and_owner()
            items = db.memories(query=q, limit=limit, user_id=owner_id) or []
            if not items:
                return "No matching memories found.", False
            return "\n".join(f"- {m}" for m in items), False

        if name == "jarvis_memory_save":
            fact = str(args.get("fact") or "").strip()
            cat = str(args.get("category") or "general").strip()
            if not fact:
                return "Error: 'fact' is required.", True
            db, owner_id = _get_db_and_owner()
            db.remember(fact, user_id=owner_id, category=cat)
            return f"Saved to J.A.R.V.I.S memory: {fact}", False

        if name == "jarvis_timer_start":
            seconds = max(1, int(args.get("seconds", 300) or 300))
            label = str(args.get("label") or "Focus Timer").strip()
            ok, data = _http_json("POST", "/timer-start", {"seconds": seconds, "label": label}, timeout=5.0)
            if ok:
                return f"Started Notch timer '{label}' for {seconds}s.", False
            return f"Could not reach J.A.R.V.I.S Notch ({data}).", True

        if name == "jarvis_timer_stop":
            ok, data = _http_json("POST", "/timer-stop", {}, timeout=5.0)
            if ok:
                return "Stopped active Notch timer.", False
            return f"Could not reach J.A.R.V.I.S Notch ({data}).", True

        if name == "jarvis_notes_read":
            notes_path = REPO_ROOT / ".cache" / "notch_scratchpad.txt"
            ok, data = _http_json("GET", "/notes", timeout=4.0)
            if ok and isinstance(data, dict):
                return str(data.get("text") or "(empty)"), False
            if notes_path.is_file():
                return notes_path.read_text(encoding="utf-8", errors="ignore") or "(empty)", False
            return "(empty)", False

        if name == "jarvis_notes_append":
            addition = str(args.get("text") or "").strip()
            if not addition:
                return "Error: 'text' is required.", True
            notes_path = REPO_ROOT / ".cache" / "notch_scratchpad.txt"
            notes_path.parent.mkdir(parents=True, exist_ok=True)
            cur = notes_path.read_text(encoding="utf-8", errors="ignore") if notes_path.is_file() else ""
            updated = f"{cur.rstrip()}\n{addition}" if cur.strip() else addition
            ok, _ = _http_json("POST", "/notes-save", {"text": updated}, timeout=4.0)
            if not ok:
                notes_path.write_text(updated, encoding="utf-8")
            return f"Appended to Notch scratchpad: {addition}", False

        return f"Unknown tool: {name}", True
    except Exception as exc:
        log.warning("MCP tool %s failed", name, exc_info=True)
        return f"Tool error ({type(exc).__name__}): {exc}", True


def _write_message(msg: dict[str, Any], *, framed: bool = False) -> None:
    raw = json.dumps(msg, ensure_ascii=False)
    if framed:
        data = raw.encode("utf-8")
        sys.stdout.buffer.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii") + data)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(raw + "\n")
        sys.stdout.flush()


def _handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        text, is_err = _execute_tool(tname, targs if isinstance(targs, dict) else {})
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": text}],
                "isError": is_err,
            },
        }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    """Run JSON-RPC 2.0 MCP stdio loop (auto-detects newline JSON or Content-Length framing)."""
    buf = sys.stdin.buffer
    while True:
        line_b = buf.readline()
        if not line_b:
            break
        line_s = line_b.decode("utf-8", errors="ignore").strip()
        if not line_s:
            continue

        framed = False
        if line_s.lower().startswith("content-length:"):
            framed = True
            length = int(line_s.split(":", 1)[1].strip())
            # Consume remaining headers until blank line
            while True:
                hdr = buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = buf.read(length).decode("utf-8", errors="ignore")
        else:
            body = line_s

        try:
            req = json.loads(body)
        except Exception:
            continue
        if isinstance(req, dict):
            resp = _handle_request(req)
            if resp is not None:
                _write_message(resp, framed=framed)


if __name__ == "__main__":
    main()
