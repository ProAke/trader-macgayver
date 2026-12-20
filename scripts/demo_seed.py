#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Demo seed — โหลดชุดข้อมูลตัวอย่าง (fixtures จาก upstream day-trader-skill)
เข้า trader/ เพื่อโชว์ dashboard ได้ครบทุกการ์ดแม้ตลาดปิดหรือไม่มีเน็ต
ข้อมูลจริงเสมอเมื่อรัน pipeline ปกติ; ไฟล์ demo ทับได้ตลอด.
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRADER = ROOT / "trader"
FIX = ROOT / "skills_upstream_fixtures"

sys.path.insert(0, str(ROOT))
from brains.brain_runner import journal, emit  # noqa: E402


def main() -> None:
    TRADER.mkdir(parents=True, exist_ok=True)
    (TRADER / "state").mkdir(exist_ok=True)
    fx = ROOT / "tests_fixtures"
    up = Path("/tmp/skill/day-trader-skill-macgayver/tests/fixtures")

    # plan + orders: real upstream fixtures (TSLA orb 2026-10-19)
    shutil.copy(up / "trader-budget/plan-tsla.json", TRADER / "plan.json")
    shutil.copy(up / "trader-risk/orders-tsla.json", TRADER / "orders.json")
    shutil.copy(ROOT / "trader_config_default.json", TRADER / "config.json")

    watchlist = {
        "created_by": "trader-scanner",
        "generated_at": "2026-10-19T14:15:00Z",
        "date": "2026-10-19",
        "setup": "orb",
        "hits": [
            {"ticker": "TSLA", "or_high": 362.18, "or_low": 354.47, "close": 364.18,
             "pct_over_top": 0.55, "note": "closed above the 15-minute opening range"},
            {"ticker": "NVDA", "or_high": 178.40, "or_low": 175.02, "close": 179.11, "pct_over_top": 0.40},
            {"ticker": "AMD", "or_high": 226.90, "or_low": 222.50, "close": 227.85, "pct_over_top": 0.42},
            {"ticker": "MSFT", "or_high": 512.60, "or_low": 506.10, "close": 513.02, "pct_over_top": 0.08},
            {"ticker": "COIN", "or_high": 341.20, "or_low": 333.05, "close": 344.02, "pct_over_top": 0.83},
        ],
    }
    (TRADER / "watchlist.json").write_text(json.dumps(watchlist, indent=2), encoding="utf-8")

    entry = {
        "created_by": "trader-entry", "symbol": "TSLA", "setup": "orb",
        "date": "2026-10-19", "state": "triggered", "interval": "5m",
        "trigger_time": "10:15 AM", "trigger_price": 364.18,
        "opening_range": {"high": 362.18, "low": 354.47, "minutes": 15},
        "detail": "first 5-minute close above the range high",
    }
    (TRADER / "entry.json").write_text(json.dumps(entry, indent=2), encoding="utf-8")

    prices = {
        "created_by": "trader-alerts",
        "generated_at": "2026-10-19T14:20:00Z",
        "TSLA": {"price": 364.94, "prev_close": 357.62, "pct_change": 2.05},
        "NVDA": {"price": 179.11, "prev_close": 176.40, "pct_change": 1.54},
        "AMD": {"price": 227.85, "prev_close": 225.10, "pct_change": 1.22},
        "COIN": {"price": 344.02, "prev_close": 338.55, "pct_change": 1.62},
    }
    (TRADER / "prices.json").write_text(json.dumps(prices, indent=2), encoding="utf-8")

    alerts = {"rules": [
        {"id": "opening-bell", "type": "opening_bell"},
        {"id": "tsla-plan-stop", "symbol": "TSLA", "type": "stop", "price": 358.32,
         "note": "plan stop: opening-range midpoint", "date": "2026-10-19"},
        {"id": "tsla-plan-target", "symbol": "TSLA", "type": "target", "price": 370.04,
         "note": "plan target: 1R", "date": "2026-10-19"},
        {"id": "tsla-flat-by", "symbol": "TSLA", "type": "time", "at": "15:55",
         "label": "flat by close", "before_close": True, "date": "2026-10-19"},
    ]}
    (TRADER / "alerts.json").write_text(json.dumps(alerts, indent=2), encoding="utf-8")

    timemachine = {
        "created_by": "trader-timemachine",
        "created_at": "2026-10-19T14:18:00Z",
        "source": "demo (upstream reel numbers)",
        "plan": {"symbol": "TSLA", "date": "2026-10-19", "entry": 364.18,
                 "stop": 358.32, "target": 370.04, "entry_time": "10:15 AM", "side": "buy"},
        "mc": {"replays": 10000, "seed": 19, "window": 2, "bars_left": 68,
               "p_target": 0.294, "p_stop": 0.255, "p_neither": 0.451, "p_green": 0.588,
               "median_close": 365.41, "p5_close": 357.95, "p95_close": 372.66, "avg_R": 0.04,
               "r_at_target": 1.0, "band_paths": 24, "bands": [], "hist": {"lo": 356.0, "hi": 374.0, "bins": []}},
        "history": {"sessions": 59, "triggered": 33, "trades": [],
                    "rule": {"stop_rule": "or_mid"},
                    "note": "the same rule on the last 59 real sessions: 13 hit the target, 15 the stop, 5 neither"},
        "verdict": "Close to a coin flip: target first 29.4 % vs stop first 25.5 %.",
        "verdict_notes": ["still open at the close 45.1 % of the replays"],
        "note": "Demo numbers from the upstream reel (seed 19). Not a prediction.",
    }
    (TRADER / "timemachine.json").write_text(json.dumps(timemachine, indent=2), encoding="utf-8")

    portfolio = {
        "created_by": "trader-broker", "cash": 2086.56,
        "positions": [], "filled_trades": [], "note": "paper account — nothing placed",
    }
    (TRADER / "portfolio.json").write_text(json.dumps(portfolio, indent=2), encoding="utf-8")

    risk = {
        "date": "2026-10-19", "paper": True,
        "results": [{"index": 1, "symbol": "TSLA", "side": "buy", "kind": "entry",
                     "amount": "8 shares", "value_usd": 2913.44, "entry_ref": 364.18,
                     "stop": 358.32, "target": 370.04, "risk_per_share": 5.86,
                     "max_loss": 46.88, "reward_risk": 1.0,
                     "fingerprint": "c38dc9bf3e621b26", "verdict": "PASS", "reasons": [],
                     "warnings": [], "info": ["demo verdict from upstream fixture"]}],
        "pass": 1, "block": 0, "warnings": [],
    }
    (TRADER / "state" / "risk.json").write_text(json.dumps(risk, indent=2), encoding="utf-8")

    journal("demo.seed", {"note": "โหลดข้อมูลตัวอย่างจาก upstream fixtures (TSLA orb 2026-10-19)"})
    emit({"kind": "demo.seeded", "note": "demo data loaded — dashboard now shows a full TSLA trade"})
    print("demo data seeded into trader/")


if __name__ == "__main__":
    main()
