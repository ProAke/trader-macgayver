# 🧠 ProAke Multi-Brain Command Center — Trader MacGyver

ศูนย์บัญชาการ (Command Center Dashboard) ที่รวม **[day-trader-skill-macgayver](https://github.com/ProAke/day-trader-skill-macgayver)**
(11 skills เทรดรายวัน, MIT) เข้ากับระบบสมอง **Multi-Brain** ของ ProAke เพื่อควบคุมและเชื่อมต่อ
**Agentic AI Desktop / เว็บ agent ตัวอื่น ๆ** ให้ทำงานร่วมกันเป็นทีมเดียว — พร้อมพัฒนาปรับปรุงต่อเนื่องผ่าน Meta Brain

## ภาพรวม

```
┌────────────────────────────── ศูนย์บัญชาการ (dashboard :8787) ─────────────────────────────┐
│  11 สมองเทรด (skills จริง)     3 สมองบริหาร            Agentic AI Hub                      │
│  scanner news entry exit      orchestrator สั่งงาน     desktop / web / mcp / cli agents    │
│  timemachine budget risk      sentinel เฝ้าระวัง        ลงทะเบียน → สั่งงาน → รายงานผล      │
│  broker alerts analyst        meta เรียนรู้+เสนอ tuning                                     │
│  pelosi                                                    ศูนย์อนุมัติ: ทุก yes เป็นของมนุษย์ │
└────────────────────────────────────────────────────────────────────────────────────────────┘
pipeline: scanner → news → entry → exit → timemachine → budget → risk → broker (หยุดที่ด่านตรวจเสมอ)
```

- **สมองทุกตัวคือ script Python ของ skill ต้นทาง ทำงานจริง ไม่ใช่ของปลอม** — runner (`brains/brain_runner.py`)
  เรียกทีละสมอง ผลลัพธ์ไหลผ่านไฟล์ `trader/*.json` เหมือนเดิมทุกอย่าง
- **ทุกอย่างถูกจดใน journal** (`trader/journal.jsonl`, append-only) ตรวจย้อนหลังได้ 100%
- **Live feed ผ่าน WebSocket** — ทุกก้าวที่สมองทำ ขึ้นบนจอทันที

## เริ่มใช้งาน

```bash
bash scripts/install.sh        # ติดตั้ง deps + เตรียม config + ทดสอบ
python3 server.py              # เปิดศูนย์บัญชาการที่ http://localhost:8787
```

เปิดเบราว์เซอร์ → กด **🧪 โหลดข้อมูล DEMO** จะเห็นเทรด TSLA ตัวอย่าง (fixtures จริงจาก upstream)
เต็มทุกการ์ด แล้วลองกด **▶ รัน Pipeline เต็มรอบ** ตอนตลาดเปิด

## หน้าจอต่าง ๆ

| หน้า | ทำอะไร |
| --- | --- |
| 🚀 Pipeline | สั่งรันทั้ง 8 ด่านในคลิกเดียว หรือกดสมองเดี่ยว ๆ (ทางลัดเทียบ /trader-*) |
| 🧠 สมองทั้งหมด | การ์ด 11+3 สมอง: บทบาท, input/output, safety level, ปุ่มสั่งงานตรง |
| 📊 สถานะการเทรด | watchlist / entry / plan / orders / risk verdict / timemachine / portfolio |
| 🤖 Agents Hub | ลงทะเบียน + สั่งงาน agent ภายนอก ดูหัวใจเต้น/ประวัติ/ถอดออก |
| ✋ ศูนย์อนุมัติ | ทุกอย่างที่รอคำ yes: ออเดอร์ (paper), ข้อเสนอ tuning จาก Meta Brain |
| ⚙️ ปรับกฎ | ลิมิตเหล็กทั้งหมด (budget, max loss, เวลาเข้า… ) แก้แล้วมีผลทันที + จด journal |
| 📜 Journal | audit log ทุกการกระทำของทุกสมองและทุก agent |

## เชื่อม Agentic AI Desktop / เว็บตัวอื่น ๆ

### ให้ agent ยื่นเข้าร่วม (จากฝั่ง agent)

```bash
python3 agents/example_client.py --server http://<ศูนย์บัญชาการ>:8787 register "Claude Desktop" desktop
python3 agents/example_client.py heartbeat
python3 agents/example_client.py run-brain scanner orb      # สั่งสมอง scanner ทำงาน
python3 agents/example_client.py poll                       # รับคำสั่งจาก dashboard
python3 agents/example_client.py done <cmd_id> ok "สแกนเสร็จ เจอ 42 setup"
```

### HTTP API (ย่อ)

| endpoint | ใช้ทำ |
| --- | --- |
| `POST /api/agents` | ลงทะเบียน agent (ได้ id + token แสดงครั้งเดียว) |
| `GET /api/agents/{id}/pull?token=…` | agent ดึงคำสั่งที่รออยู่ |
| `POST /api/agents/{id}/result` | agent รายงานผล |
| `POST /api/agents/{id}/heartbeat` | บอกว่ายังมีชีวิต |
| `POST /api/brain/{brain}/{command}` | สั่งสมองใดก็ได้ (header `X-Agent-Id`) |
| `POST /api/pipeline/{TICKER}` | รัน pipeline เต็มรอบ |
| `POST /api/approvals` + `POST /api/approvals/{id}/approve\|deny` | ขอ/ให้ การอนุมัติของมนุษย์ |
| `WS /ws` | event stream แบบเรียลไทม์ |

## กฎเหล็กด้านความปลอดภัย (ไม่มีวันลดออก)

1. **Paper trading เป็นค่าเริ่มต้นเสมอ** — สลับ live ต้องแก้ config ที่จด journal
2. **ออเดอร์ใดไปถึง broker ไม่ได้ ถ้า Risk Brain BLOCK** — ด่านเดียวผ่านไม่พอ
3. **ต้องมี yes จากมนุษย์ 2 ชั้น** ตามกฎ broker skill เดิม (พิมพ์ yes + Allow once ใน Claude Desktop) —
   dashboard และ agent ภายนอก **ไม่มีสิทธิ์อนุมัติแทน**
4. **Meta Brain เสนอได้ แต่แก้กฎไม่ได้เอง** — ทุก tuning ต้องผ่านศูนย์อนุมัติ
5. **append-only journal** — ทุกคำสั่ง ทุก agent call ทุกการอนุมัติ ตรวจย้อนหลังได้

## โครงสร้าง

```
dashboard/static/      ศูนย์บัญชาการ (HTML/CSS/JS ล้วน ไม่พึ่ง CDN)
brains/registry.json   ทะเบียนสมอง 11+3 ตัว + safety level ของแต่ละตัว
brains/brain_runner.py ตัวรันสมอง + orchestrator pipeline + journal/event
agents/agents.py       Agent Hub (register/token/command/result/heartbeat)
agents/example_client.py  ตัวอย่าง client สำหรับ agent ภายนอก
server.py              FastAPI + WebSocket — ศูนย์กลางทุกหน่วย
skills/                11 skills ต้นทาง (MIT, ตาม upstream) — ตัวสมองจริง
scripts/               install.sh, demo_seed.py
```

## การพัฒนาต่อเนื่อง (ตามโจทย์)

- **Meta Brain** เก็บผลเทรด + odds จาก Time Machine → เสนอปรับลิมิตเข้าศูนย์อนุมัติเป็นรอบ ๆ
- เพิ่มสมองใหม่ได้ทันทีโดยแก้ `brains/registry.json` (เพิ่ม id/commands) — dashboard อัปเดตเอง
- agent ใหม่เข้าร่วมได้ไม่จำกัดด้วย API เดียวกัน (desktop/web/mcp/cli)

## ที่มา / เครดิต

11 skills มาจาก [ProAke/day-trader-skill-macgayver](https://github.com/ProAke/day-trader-skill-macgayver)
(fork จาก [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill), MIT) —
ดูสัญญาอนุญาตใน `skills/LICENSE.upstream` และรายละเอียด skill เดิมใน `skills/README.upstream.md`

> Day trading ทำให้คนส่วนใหญ่ขาดทุน — ลิมิตเหล่านี้ทำให้ขาดทุนแต่ละครั้งเล็กลง ไม่ได้ทำให้เทรดชนะ
> ไม่มีอะไรในแพ็กนี้ส่งออเดอร์จริงได้เอง กระดาษ (paper) คือค่าเริ่มต้น และ **ไม่ใช่คำแนะนำการลงทุน**
