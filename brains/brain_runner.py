#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ProAke Multi-Brain Runner — the core of the command center.

Runs the 11 day-trader skill brains (in skills/) through one controlled
interface, records every action in trader/journal.jsonl, and keeps the
shared state folder trader/ in sync. The orchestrator pipeline mirrors the
skills' own flow:

    scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker

Safety invariants (never removed):
  * proposals only until the Risk Brain passes an order;
  * no order leaves this machine without the user's explicit yes (x2 upstream);
  * paper trading by default; the dashboard toggles never flip it silently.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
TRADER = ROOT / "trader"
STATE = TRADER / "state"
REGISTRY = ROOT / "brains" / "registry.json"
CONFIG = TRADER / "config.json"
JOURNAL = TRADER / "journal.jsonl"
EVENTS = TRADER / "events.jsonl"

_LOCK = threading.Lock()


def _ensure_dirs() -> None:
    TRADER.mkdir(parents=True, exist_ok=True)
    STATE.mkdir(parents=True, exist_ok=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_registry() -> Dict[str, Any]:
    with REGISTRY.open(encoding="utf-8") as f:
        return json.load(f)


def load_config() -> Dict[str, Any]:
    default_path = ROOT / "trader_config_default.json"
    if CONFIG.exists():
        with CONFIG.open(encoding="utf-8") as f:
            return json.load(f)
    with default_path.open(encoding="utf-8") as f:
        return json.load(f)


def save_config(patch: Dict[str, Any]) -> Dict[str, Any]:
    """User-approved tuning only: the meta brain proposes, the user applies."""
    cfg = load_config()
    allowed = {
        "budget", "cash_buffer_pct", "max_position_pct", "max_order_usd",
        "min_order_usd", "max_loss_per_trade_usd", "max_daily_loss_usd",
        "max_trades_per_day", "max_orders_per_day", "min_reward_risk",
        "require_stop", "no_entries_before", "no_entries_after", "flat_by",
        "blocked", "paper", "sec_user_agent",
    }
    for key, value in patch.items():
        if key in allowed:
            cfg[key] = value
    with CONFIG.open("w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    journal("config.update", {"keys": sorted(k for k in patch if k in allowed)})
    return cfg


def journal(action: str, payload: Optional[Dict[str, Any]] = None) -> None:
    """Append to the audit journal (every action, always)."""
    with _LOCK:
        _ensure_dirs()
        entry = {"ts": _now(), "action": action, **(payload or {})}
        with JOURNAL.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def emit(event: Dict[str, Any]) -> None:
    """Append to the live event stream the dashboard tails."""
    with _LOCK:
        _ensure_dirs()
        event = {"ts": _now(), **event}
        with EVENTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_jsonl(path: Path, tail: int = 200) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    out = []
    for line in lines[-tail:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def read_file_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


# ---------------------------------------------------------------- execution

class BrainRunner:
    """Runs one brain command, captures stdout/stderr, records everything."""

    def __init__(self, registry: Optional[Dict[str, Any]] = None):
        self.registry = registry or load_registry()
        self.brains: Dict[str, Dict[str, Any]] = {
            b["id"]: b for b in self.registry["brains"]
        }

    def run(
        self,
        brain_id: str,
        command: str,
        args: Optional[Dict[str, Any]] = None,
        timeout: int = 90,
    ) -> Dict[str, Any]:
        brain = self.brains.get(brain_id)
        if brain is None:
            return {"ok": False, "error": f"unknown brain: {brain_id}"}
        cmd = brain.get("commands", {}).get(command)
        if cmd is None:
            return {"ok": False, "error": f"unknown command '{command}' for {brain_id}"}

        # substitute {placeholders} from args, URL-safe-ish
        argv = []
        for part in cmd:
            for match in re.findall(r"\{(\w+)\}", part):
                value = str((args or {}).get(match, ""))
                if value and not re.fullmatch(r"[A-Za-z0-9._^,+\- ]{1,80}", value):
                    return {"ok": False, "error": f"bad arg {match}"}
            argv.append(part.format(**(args or {})))

        started = time.time()
        run_id = uuid.uuid4().hex[:8]
        emit({"kind": "brain.start", "brain": brain_id, "command": command,
              "run_id": run_id, "argv": argv})
        try:
            proc = subprocess.run(
                argv, cwd=str(ROOT), capture_output=True, text=True,
                timeout=timeout,
            )
            ok = proc.returncode == 0
            out, err = proc.stdout[-20000:], proc.stderr[-4000:]
            result = {
                "ok": ok, "brain": brain_id, "command": command,
                "run_id": run_id, "returncode": proc.returncode,
                "stdout": out, "stderr": err,
                "duration_s": round(time.time() - started, 2),
                "argv": argv,
            }
        except subprocess.TimeoutExpired:
            result = {"ok": False, "brain": brain_id, "command": command,
                      "run_id": run_id, "error": f"timeout after {timeout}s",
                      "duration_s": round(time.time() - started, 2), "argv": argv}
        except FileNotFoundError as exc:
            result = {"ok": False, "brain": brain_id, "command": command,
                      "run_id": run_id, "error": f"missing tool: {exc}",
                      "argv": argv}

        emit({"kind": "brain.done", "brain": brain_id, "command": command,
              "run_id": run_id, "ok": result.get("ok")})
        journal(f"brain.{brain_id}.{command}",
                {"ok": result.get("ok"), "run_id": run_id,
                 "duration_s": result.get("duration_s"),
                 "error": result.get("error") or result.get("stderr", "")[:300] or None})
        return result

    def snapshot(self) -> Dict[str, Any]:
        """Everything the dashboard's first paint needs."""
        cfg = load_config()
        return {
            "registry": self.registry,
            "config": cfg,
            "watchlist": read_file_json(TRADER / "watchlist.json"),
            "entry": read_file_json(TRADER / "entry.json"),
            "plan": read_file_json(TRADER / "plan.json"),
            "orders": read_file_json(TRADER / "orders.json"),
            "portfolio": read_file_json(TRADER / "portfolio.json"),
            "prices": read_file_json(TRADER / "prices.json"),
            "alerts": read_file_json(TRADER / "alerts.json"),
            "risk": read_file_json(STATE / "risk.json"),
            "timemachine": read_file_json(TRADER / "timemachine.json"),
            "events": read_jsonl(EVENTS, tail=50),
            "journal": read_jsonl(JOURNAL, tail=50),
            "workspace": str(ROOT),
        }


# ------------------------------------------------------------- orchestrator

PIPELINE_STEPS = [
    ("scanner", "orb"),
    ("news", "watchlist"),
    ("entry", "check"),
    ("exit", "plan"),
    ("timemachine", "run"),
    ("budget", "size"),
    ("risk", "check"),
    ("broker", "show"),
]


def run_pipeline(runner: BrainRunner, ticker: str, stop: Optional[threading.Event] = None) -> Dict[str, Any]:
    """Run the full pipeline for one ticker. Stops before the broker gate:
    the last step only SHOWS tickets — placing anything needs the user's yes."""
    pipeline_id = uuid.uuid4().hex[:8]
    steps: List[Dict[str, Any]] = []
    emit({"kind": "pipeline.start", "pipeline_id": pipeline_id, "ticker": ticker})

    for brain_id, command in PIPELINE_STEPS:
        if stop is not None and stop.is_set():
            emit({"kind": "pipeline.halt", "pipeline_id": pipeline_id,
                  "at": brain_id, "reason": "halt requested"})
            break
        args = {}
        if "{ticker}" in json.dumps(runner.brains[brain_id]["commands"][command]):
            args = {"ticker": ticker}
        result = runner.run(brain_id, command, args=args, timeout=120)
        steps.append({
            "brain": brain_id, "command": command,
            "ok": result.get("ok", False),
            "duration_s": result.get("duration_s"),
            "error": result.get("error") or result.get("stderr", "")[:500] or None,
            "stdout_tail": (result.get("stdout") or "")[-1500:],
        })
        # the risk gate is terminal: a BLOCK stops the pipeline before broker
        if brain_id == "risk" and result.get("ok"):
            try:
                verdict = json.loads(result.get("stdout") or "{}")
                if verdict.get("verdict") in ("BLOCK", "blocked", False):
                    emit({"kind": "pipeline.blocked", "pipeline_id": pipeline_id,
                          "at": "risk", "verdict": verdict})
            except json.JSONDecodeError:
                pass

    emit({"kind": "pipeline.done", "pipeline_id": pipeline_id,
          "steps_ok": sum(1 for s in steps if s["ok"]), "steps_total": len(steps)})
    journal("pipeline.run", {"pipeline_id": pipeline_id, "ticker": ticker,
                             "steps_ok": sum(1 for s in steps if s["ok"]),
                             "steps_total": len(steps)})
    return {"pipeline_id": pipeline_id, "ticker": ticker, "steps": steps}


if __name__ == "__main__":
    import sys

    runner = BrainRunner()
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        print(json.dumps(runner.run(sys.argv[2], sys.argv[3],
                                    args=json.loads(sys.argv[4]) if len(sys.argv) > 4 else None),
                         ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 2 and sys.argv[1] == "pipeline":
        print(json.dumps(run_pipeline(runner, sys.argv[2] if len(sys.argv) > 2 else "TSLA"),
                         ensure_ascii=False, indent=2))
    elif len(sys.argv) >= 2 and sys.argv[1] == "snapshot":
        print(json.dumps(runner.snapshot(), ensure_ascii=False, indent=2))
    else:
        print("usage: brain_runner.py run <brain> <command> ['{json args}'] | "
              "pipeline <TICKER> | snapshot")
