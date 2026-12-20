#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ตัวอย่าง client สำหรับ Agentic AI ภายนอก (Claude Desktop / เว็บอื่น ๆ)
เรียกศูนย์บัญชาการผ่าน HTTP ล้วน ๆ:

    python3 agents/example_client.py --server http://localhost:8787 register "My Agent" desktop
    python3 agents/example_client.py --server http://localhost:8787 run-scan   # เรียกสมอง scanner
    python3 agents/example_client.py --server http://localhost:8787 heartbeat
    python3 agents/example_client.py --server http://localhost:8787 poll       # ดึงคำสั่งจาก dashboard
    python3 agents/example_client.py --server http://localhost:8787 done <cmd_id> "ผลที่รายงาน"

เก็บ id+token ที่ได้ตอน register ไว้ที่ ~/.macgayver_agent.json (แสดงครั้งเดียว)
ข้อห้ามในตัว: client นี้ไม่มี endpoint เรียกอนุมัติออเดอร์ — อนุมัติทำได้ใน dashboard เท่านั้น
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

CRED = Path.home() / ".macgayver_agent.json"


def call(server: str, method: str, path: str, body=None, token: str = ""):
    req = urllib.request.Request(server.rstrip("/") + path, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Agent-Token", token)
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data=data, timeout=120) as res:
        return json.loads(res.read().decode())


def load_cred() -> dict:
    if not CRED.exists():
        sys.exit("ยังไม่มีบัญชี — register ก่อน: python3 agents/example_client.py register \"ชื่อ\" desktop")
    return json.loads(CRED.read_text())


def cmd_register(a):
    rec = call(a.server, "POST", "/api/agents",
               {"name": a.name, "kind": a.kind, "description": a.desc or "external agentic worker"})
    CRED.write_text(json.dumps({"id": rec["id"], "token": rec["token"], "server": a.server}))
    print(json.dumps(rec, indent=2))
    print("เก็บไว้ที่", CRED)


def cmd_heartbeat(a):
    cred = load_cred()
    rec = call(a.server, "POST", f"/api/agents/{cred['id']}/heartbeat",
               {"token": cred["token"], "status": "online", "note": a.note or ""})
    print("heartbeat OK", rec["id"], rec["status"])


def cmd_run_brain(a):
    cred = load_cred()
    req = urllib.request.Request(a.server.rstrip("/") + f"/api/brain/{a.brain}/{a.command}", method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Agent-Id", cred["id"])
    data = json.dumps({"args": json.loads(a.args or "{}")}).encode()
    with urllib.request.urlopen(req, data=data, timeout=120) as res:
        print(json.dumps(json.loads(res.read().decode()), indent=2)[:4000])


def cmd_poll(a):
    cred = load_cred()
    cmds = call(a.server, "GET", f"/api/agents/{cred['id']}/pull?token={cred['token']}")
    if not cmds:
        print("ไม่มีคำสั่งค้าง — รอ dashboard สั่งผ่าน /api/agents/{id}/command")
        return
    for c in cmds:
        print(json.dumps(c, ensure_ascii=False, indent=2))


def cmd_done(a):
    cred = load_cred()
    call(a.server, "POST", f"/api/agents/{cred['id']}/result",
         {"token": cred["token"], "command_id": a.cmd_id, "ok": a.ok == "ok",
          "output": a.output})
    print("รายงานผลแล้ว:", a.cmd_id)


def main():
    p = argparse.ArgumentParser(description="MacGyver command-center agent client")
    p.add_argument("--server", default="http://localhost:8787")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("register"); r.add_argument("name"); r.add_argument("kind", nargs="?", default="desktop")
    r.add_argument("--desc", default="")
    sub.add_parser("heartbeat").add_argument("--note", default="")
    b = sub.add_parser("run-brain"); b.add_argument("brain"); b.add_argument("command")
    b.add_argument("--args", default="{}")
    sub.add_parser("poll")
    d = sub.add_parser("done"); d.add_argument("cmd_id"); d.add_argument("ok", choices=["ok", "fail"])
    d.add_argument("output", nargs="?", default="")

    a = p.parse_args()
    {"register": cmd_register, "heartbeat": cmd_heartbeat, "run-brain": cmd_run_brain,
     "poll": cmd_poll, "done": cmd_done}[a.cmd](a)


if __name__ == "__main__":
    main()
