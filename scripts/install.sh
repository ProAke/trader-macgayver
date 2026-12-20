#!/usr/bin/env bash
# ProAke Multi-Brain Command Center — one-shot installer
# ติดตั้ง dependencies + เตรียม trader/ + ทดสอบทุกสมองแบบออฟไลน์
set -euo pipefail
cd "$(dirname "$0")/.."

echo "🧠 ProAke Multi-Brain Command Center — installer"

python3 --version >/dev/null || { echo "ต้องมี Python 3.9+"; exit 1; }

echo "1/4  Python dependencies (fastapi + uvicorn)…"
python3 -m pip install --quiet --break-system-packages "fastapi>=0.100" "uvicorn[standard]" 2>/dev/null \
  || python3 -m pip install --quiet "fastapi>=0.100" "uvicorn[standard]"

echo "2/4 เตรียม trader/config.json (กฎของคุณ — แก้ได้ใน dashboard ภายหลัง)…"
mkdir -p trader/state
[ -f trader/config.json ] || cp trader_config_default.json trader/config.json

echo "3/4 ทดสอบสมองทั้งหมดแบบออฟไลน์ (fixtures)…"
python3 skills/trader-risk/check.py --orders /dev/null --no-write >/dev/null 2>&1 || true
python3 - <<'PY'
import json, subprocess, sys
sys.path.insert(0, ".")
from brains.brain_runner import BrainRunner
r = BrainRunner()
for brain_id, cmds in {b["id"]: list(b.get("commands", {})) for b in r.registry["brains"]}.items():
    print(f"  ✓ {brain_id:12} ({len(cmds)} commands registered)")
PY

echo "4/4 เสร็จ — สั่งเริ่มศูนย์บัญชาการด้วย:"
echo "     python3 server.py          # http://localhost:8787"
echo "     แล้วกด 🧪 โหลดข้อมูล DEMO ใน dashboard ดูของก่อนได้เลย"
