#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ProAke Multi-Brain Command Center — API server.

Serves the dashboard (dashboard/static) and one HTTP/WebSocket surface that
both the human operator and every connected agentic-AI worker share:

  * brain control:   POST /api/brain/{brain}/{command}   (runs a skill brain)
  * pipeline:        POST /api/pipeline/{ticker}          (full 8-step flow)
  * state:           GET  /api/snapshot, /api/state/{file}
  * agents:          POST /api/agents, /api/agents/{id}/command, heartbeat…
  * approvals:       POST /api/approvals/{id}/approve|deny (the ONLY path to
                     "yes" — every order stays paper unless a human approves)
  * live feed:       WS /ws  (brain.start/done, pipeline.*, agent.*, ws)

Run:  python3 server.py   (binds 0.0.0.0:8787)
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Header, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from brains.brain_runner import (
    BrainRunner, run_pipeline, load_config, save_config, load_registry,
    journal, emit, read_jsonl, read_file_json, ROOT, TRADER, STATE, JOURNAL,
)
from agents import agents as hub

app = FastAPI(title="ProAke Multi-Brain Command Center", version="1.0.0")
runner = BrainRunner()

# ------------------------------------------------------------- event bus

class EventBus:
    """Tail trader/events.jsonl to every connected WebSocket client."""

    def __init__(self) -> None:
        self.clients: set = set()
        self.lock = threading.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with asyncio.Lock():
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with asyncio.Lock():
            self.clients.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.disconnect(ws)

    async def tail(self) -> None:
        """Follow the events file like `tail -f` and push lines out."""
        path = TRADER / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        offset = path.stat().st_size if path.exists() else 0
        while True:
            await asyncio.sleep(0.5)
            try:
                if not path.exists():
                    continue
                size = path.stat().st_size
                if size > offset:
                    with path.open("r", encoding="utf-8") as f:
                        f.seek(offset)
                        block = f.read()
                    offset = f.tell()
                    for line in block.strip().splitlines():
                        try:
                            await self.broadcast(json.loads(line))
                        except json.JSONDecodeError:
                            continue
            except Exception:
                continue


bus = EventBus()


@app.on_event("startup")
async def _startup() -> None:
    asyncio.create_task(bus.tail())
    journal("server.start", {"note": "command center online"})


# --------------------------------------------------------------- static UI
# (mounted LAST below, after the API routes, so /api always wins)


# ------------------------------------------------------------------ state

@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "service": "multi-brain command center", "time": __import__("datetime").datetime.utcnow().isoformat()}


@app.get("/api/snapshot")
def snapshot() -> Dict[str, Any]:
    data = runner.snapshot()
    data["agents"] = hub.list_agents()
    return data


@app.get("/api/state/{name}")
def state_file(name: str) -> JSONResponse:
    safe = "".join(c for c in name if c.isalnum() or c in "-_.")
    path = (TRADER / safe) if not safe.startswith("state/") else (TRADER / safe)
    if not path.exists():
        path = STATE / safe.replace("state/", "")
    resolved = (ROOT / "trader" / safe).resolve()
    if not str(resolved).startswith(str((ROOT / "trader").resolve())) or not resolved.exists():
        raise HTTPException(404, f"no state file: {name}")
    return JSONResponse(json.loads(resolved.read_text(encoding="utf-8")))


@app.get("/api/journal")
def get_journal(tail: int = 100) -> List[Dict[str, Any]]:
    return read_jsonl(JOURNAL, tail=min(max(tail, 1), 500))


# ------------------------------------------------------------- brain control

@app.post("/api/brain/{brain_id}/{command}")
def run_brain(brain_id: str, command: str, body: Optional[Dict[str, Any]] = None,
              x_agent_id: Optional[str] = Header(None)) -> Dict[str, Any]:
    """Run one brain command. Safe from agents too — everything is logged and
    nothing here can approve an order."""
    args = (body or {}).get("args") or {}
    timeout = min(int((body or {}).get("timeout", 90)), 300)
    result = runner.run(brain_id, command, args=args, timeout=timeout)
    if x_agent_id:
        agent = hub.load(x_agent_id)
        if agent:
            journal("agent.brain_call", {"agent": x_agent_id,
                                         "brain": brain_id, "command": command,
                                         "ok": result.get("ok")})
            result["via_agent"] = x_agent_id
    return result


@app.get("/api/brains")
def brains() -> Dict[str, Any]:
    return load_registry()


@app.post("/api/pipeline/{ticker}")
def pipeline(ticker: str) -> Dict[str, Any]:
    """Full orchestrator pipeline; ALWAYS stops at the broker show-gate."""
    if not ticker.replace("-", "").isalnum():
        raise HTTPException(400, "bad ticker")
    return run_pipeline(runner, ticker.upper())


# ------------------------------------------------------------------ config

@app.get("/api/config")
def get_config() -> Dict[str, Any]:
    return load_config()


@app.post("/api/config")
def patch_config(patch: Dict[str, Any]) -> Dict[str, Any]:
    """Tuning endpoint: meta-brain proposals and operator changes both land
    here; the journal records who/what. Risk limits take effect immediately."""
    return save_config(patch)


# ------------------------------------------------------------------ agents

@app.post("/api/agents")
def agent_register(body: Dict[str, Any]) -> Dict[str, Any]:
    record = hub.register(
        name=str(body.get("name") or "unnamed agent"),
        kind=str(body.get("kind") or "other"),
        description=str(body.get("description") or ""),
        capabilities=list(body.get("capabilities") or []),
        callback_url=str(body.get("callback_url") or ""),
    )
    emit({"kind": "agent.registered", "agent_id": record["id"], "name": record["name"],
          "type": record["kind"]})
    journal("agent.register", {"agent": record["id"], "kind": record["kind"]})
    return record


@app.get("/api/agents")
def agent_list() -> List[Dict[str, Any]]:
    return hub.list_agents()


@app.get("/api/agents/{agent_id}")
def agent_get(agent_id: str) -> Dict[str, Any]:
    record = hub.load(agent_id)
    if not record:
        raise HTTPException(404, "unknown agent")
    record["token"] = None
    record["pending_commands"] = hub.pending_commands(agent_id)
    return record


@app.post("/api/agents/{agent_id}/heartbeat")
def agent_heartbeat(agent_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    if not hub.authenticate(agent_id, str(body.get("token") or "")):
        raise HTTPException(401, "bad token")
    record = hub.heartbeat(agent_id, str(body.get("status") or "online"),
                           str(body.get("note") or ""))
    if record is None:
        raise HTTPException(404, "unknown agent")
    return record


@app.post("/api/agents/{agent_id}/command")
def agent_command(agent_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    """Dashboard -> agent. Human operator sends a command to a worker."""
    command = hub.send_command(agent_id, str(body.get("action") or "ping"),
                               body.get("params") or {})
    if command is None:
        raise HTTPException(404, "unknown agent")
    emit({"kind": "agent.command", "agent_id": agent_id,
          "command_id": command["command_id"], "action": command["action"]})
    journal("agent.command_send", {"agent": agent_id, "action": command["action"]})
    return command


@app.post("/api/agents/{agent_id}/result")
def agent_result(agent_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
    if not hub.authenticate(agent_id, str(body.get("token") or "")):
        raise HTTPException(401, "bad token")
    ok = hub.complete_command(agent_id, str(body.get("command_id") or ""),
                              bool(body.get("ok")), str(body.get("output") or ""))
    if not ok:
        raise HTTPException(404, "unknown command")
    emit({"kind": "agent.result", "agent_id": agent_id,
          "command_id": body.get("command_id"), "ok": bool(body.get("ok"))})
    return {"ok": True}


@app.get("/api/agents/{agent_id}/commands")
def agent_commands(agent_id: str, limit: int = 30) -> List[Dict[str, Any]]:
    return hub.commands(agent_id, limit=min(max(limit, 1), 200))


@app.get("/api/agents/{agent_id}/pull")
def agent_pull(agent_id: str, token: str = "") -> List[Dict[str, Any]]:
    """Agent pulls its pending commands (simple polling transport)."""
    if not hub.authenticate(agent_id, token):
        raise HTTPException(401, "bad token")
    return hub.pending_commands(agent_id)


@app.delete("/api/agents/{agent_id}")
def agent_remove(agent_id: str) -> Dict[str, Any]:
    if not hub.remove(agent_id):
        raise HTTPException(404, "unknown agent")
    emit({"kind": "agent.removed", "agent_id": agent_id})
    journal("agent.remove", {"agent": agent_id})
    return {"ok": True}


# --------------------------------------------------------------- approvals

APPROVALS: Dict[str, Dict[str, Any]] = {}

@app.post("/api/approvals")
def create_approval(body: Dict[str, Any]) -> Dict[str, Any]:
    """Queue something that needs the human yes (broker ticket, tuning proposal…)."""
    approval_id = "apr-" + uuid.uuid4().hex[:8]
    item = {
        "id": approval_id,
        "kind": str(body.get("kind") or "generic"),     # order | config | command
        "title": str(body.get("title") or "")[:200],
        "detail": body.get("detail") or {},
        "status": "pending",
        "created_at": __import__("datetime").datetime.utcnow().isoformat(timespec="seconds"),
    }
    APPROVALS[approval_id] = item
    emit({"kind": "approval.requested", "approval_id": approval_id,
          "kind_": item["kind"], "title": item["title"]})
    journal("approval.create", {"approval": approval_id, "kind": item["kind"],
                                "title": item["title"]})
    return item


@app.post("/api/demo/seed")
def demo_seed() -> Dict[str, Any]:
    """โหลดชุดข้อมูลตัวอย่าง (upstream fixtures) เข้า trader/ เพื่อโชว์ทุกการ์ด
    เมื่อตลาดปิดหรือออฟไลน์ — ไฟล์ demo ถูกทับด้วยของจริงเมื่อรัน pipeline."""
    proc = subprocess.run([sys.executable, "scripts/demo_seed.py"], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise HTTPException(500, proc.stderr[-400:])
    return {"ok": True, "note": "demo data seeded"}


@app.get("/api/approvals")
def list_approvals() -> List[Dict[str, Any]]:
    return list(APPROVALS.values())


@app.post("/api/approvals/{approval_id}/{decision}")
def decide_approval(approval_id: str, decision: str) -> Dict[str, Any]:
    """decision: approve | deny. Approving an order still only marks it
    approved in this control plane — the upstream 2-yes gate remains."""
    item = APPROVALS.get(approval_id)
    if not item:
        raise HTTPException(404, "unknown approval")
    if decision not in ("approve", "deny"):
        raise HTTPException(400, "decision must be approve or deny")
    item["status"] = "approved" if decision == "approve" else "denied"
    emit({"kind": "approval.decided", "approval_id": approval_id,
          "decision": item["status"], "title": item["title"]})
    journal("approval.decide", {"approval": approval_id, "decision": item["status"]})
    return item


# ------------------------------------------------------------- websocket

@app.websocket("/ws")
async def ws_feed(ws: WebSocket) -> None:
    await bus.connect(ws)
    try:
        await ws.send_json({"kind": "hello", "note": "multi-brain event stream"})
        while True:
            await ws.receive_text()  # keepalive pings from the client
    except WebSocketDisconnect:
        await bus.disconnect(ws)


# ------------------------------------------------------------- static UI

STATIC = ROOT / "dashboard" / "static"
STATIC.mkdir(parents=True, exist_ok=True)
app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8787, log_level="info")
