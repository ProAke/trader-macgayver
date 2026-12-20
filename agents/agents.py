#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent Hub — connect external agentic-AI workers (desktop apps, web agents,
MCP clients, other Claude/codex sessions) to the command center.

An agent registers itself, heartbeats, receives commands from the dashboard,
and can call the brain runner on its own behalf — everything it does is
logged to the journal and broadcast on the event stream. Agents NEVER get
the ability to approve orders: human approval stays in the dashboard.
"""
from __future__ import annotations

import json
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / "trader" / "agents"
_AGENTS_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure() -> None:
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)


def _agent_path(agent_id: str) -> Path:
    return AGENTS_DIR / f"{_safe(agent_id)}.json"


def _log_path(agent_id: str) -> Path:
    return AGENTS_DIR / f"{_safe(agent_id)}.jsonl"


def _safe(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c in "-_")[:64] or "agent"


def register(name: str, kind: str, description: str = "",
             capabilities: Optional[List[str]] = None,
             callback_url: str = "") -> Dict[str, Any]:
    """Register a new external agent; returns its record with token."""
    with _AGENTS_LOCK:
        _ensure()
        agent_id = "agent-" + uuid.uuid4().hex[:6]
        token = secrets.token_hex(16)
        record = {
            "id": agent_id,
            "name": name[:80],
            "kind": kind if kind in ("desktop", "web", "mcp", "cli", "other") else "other",
            "description": description[:300],
            "capabilities": [c[:60] for c in (capabilities or [])][:20],
            "callback_url": callback_url[:300],
            "status": "online",
            "token": token,          # shown once; used as X-Agent-Token
            "registered_at": _now(),
            "last_seen": _now(),
            "commands_sent": 0,
        }
        _agent_path(agent_id).write_text(json.dumps(record, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        _append_log(agent_id, {"ts": _now(), "event": "registered", "name": name, "kind": kind})
        return record


def load(agent_id: str) -> Optional[Dict[str, Any]]:
    path = _agent_path(agent_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def authenticate(agent_id: str, token: str) -> bool:
    record = load(agent_id)
    return bool(record) and secrets.compare_digest(str(record.get("token")), str(token or ""))


def heartbeat(agent_id: str, status: str = "online", note: str = "") -> Optional[Dict[str, Any]]:
    with _AGENTS_LOCK:
        record = load(agent_id)
        if record is None:
            return None
        record["last_seen"] = _now()
        record["status"] = status if status in ("online", "busy", "offline", "error") else record["status"]
        if note:
            record["note"] = str(note)[:200]
        _agent_path(agent_id).write_text(json.dumps(record, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        _append_log(agent_id, {"ts": _now(), "event": "heartbeat", "status": record["status"]})
        return record


def send_command(agent_id: str, action: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Dashboard -> agent: queue a command for the agent to pull (or get pushed
    to its callback). Returns the command envelope."""
    with _AGENTS_LOCK:
        record = load(agent_id)
        if record is None:
            return None
        command = {
            "command_id": "cmd-" + uuid.uuid4().hex[:8],
            "agent_id": agent_id,
            "action": str(action)[:60],
            "params": params or {},
            "status": "pending",
            "created_at": _now(),
            "result": None,
        }
        _append_log(agent_id, {"ts": _now(), "event": "command.sent", **command})
        record["commands_sent"] = record.get("commands_sent", 0) + 1
        record["last_command"] = {"id": command["command_id"], "action": command["action"]}
        _agent_path(agent_id).write_text(json.dumps(record, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        return command


def complete_command(agent_id: str, command_id: str, ok: bool,
                     output: str = "") -> bool:
    """Agent -> dashboard: report a command result."""
    with _AGENTS_LOCK:
        log = _read_log(agent_id)
        for entry in reversed(log):
            if entry.get("event") == "command.sent" and entry.get("command_id") == command_id:
                entry["status"] = "done" if ok else "failed"
                entry["result"] = {"ok": ok, "output": str(output)[:4000],
                                   "finished_at": _now()}
                break
        else:
            return False
        _write_log(agent_id, log)
        _append_log(agent_id, {"ts": _now(), "event": "command.result",
                               "command_id": command_id, "ok": ok})
        return True


def list_agents() -> List[Dict[str, Any]]:
    _ensure()
    out = []
    for path in sorted(AGENTS_DIR.glob("agent-*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            record["token"] = None  # never re-show the token in listings
            out.append(record)
        except (json.JSONDecodeError, OSError):
            continue
    return out


def commands(agent_id: str, limit: int = 30) -> List[Dict[str, Any]]:
    return [e for e in _read_log(agent_id, limit=200)
            if e.get("event") in ("command.sent", "command.result")][-limit:]


def pending_commands(agent_id: str) -> List[Dict[str, Any]]:
    return [e for e in commands(agent_id, limit=50)
            if e.get("event") == "command.sent" and e.get("status") == "pending"]


def remove(agent_id: str) -> bool:
    with _AGENTS_LOCK:
        p = _agent_path(agent_id)
        if p.exists():
            p.unlink()
            return True
        return False


def _read_log(agent_id: str, limit: int = 100) -> List[Dict[str, Any]]:
    path = _log_path(agent_id)
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").strip().splitlines()[-limit:]:
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def _write_log(agent_id: str, entries: List[Dict[str, Any]]) -> None:
    _ensure()
    with _log_path(agent_id).open("w", encoding="utf-8") as f:
        for entry in entries:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _append_log(agent_id: str, entry: Dict[str, Any]) -> None:
    _ensure()
    with _log_path(agent_id).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
