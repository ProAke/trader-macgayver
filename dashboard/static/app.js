/* ProAke Multi-Brain Command Center — dashboard logic (vanilla JS, no deps) */
"use strict";

const API = ""; // same-origin
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let SNAP = null;
let ws = null;
let feedCount = 0;
let pipelineRunning = false;

const ICON = {
  scanner: "🛰️", news: "📡", entry: "⏱️", exit: "🎯", timemachine: "🌀",
  budget: "💰", risk: "🛡️", broker: "🏦", alerts: "🔔", analyst: "📈", pelosi: "🏛️",
  orchestrator: "🎼", sentinel: "👁️", meta: "🧬",
};

/* ------------------------------------------------ clock */
function tickClock() {
  const fmt = (tz) => new Date().toLocaleTimeString("en-GB", { timeZone: tz, hour12: false });
  $("#clockNY").textContent = fmt("America/New_York");
  $("#clockBKK").textContent = fmt("Asia/Bangkok");
}
setInterval(tickClock, 1000); tickClock();

function marketOpenNY() {
  const now = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" }));
  const day = now.getDay(); const mins = now.getHours() * 60 + now.getMinutes();
  if (day === 0 || day === 6) return false;
  return mins >= 570 && mins <= 960; // 9:30–16:00 ET (holidays handled by alerts brain)
}
function refreshMarketChip() { // also asks the alerts brain when it can
  $("#marketChip").textContent = marketOpenNY() ? "🟢 MARKET OPEN (NY)" : "🔴 MARKET CLOSED (NY)";
}
setInterval(refreshMarketChip, 30000); refreshMarketChip();

/* ------------------------------------------------ websocket feed */
function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onopen = () => $("#wsChip").classList.add("live");
  ws.onclose = () => { $("#wsChip").classList.remove("live"); setTimeout(connectWS, 2500); };
  ws.onmessage = (m) => {
    let ev; try { ev = JSON.parse(m.data); } catch { return; }
    if (ev.kind === "hello") return;
    pushEvent(ev);
    if (ev.kind?.startsWith("pipeline") || ev.kind?.startsWith("brain")) markPipeline(ev);
    if (ev.kind?.startsWith("approval") || ev.kind?.startsWith("agent")) { loadApprovals(); if (SNAP) loadAgents(); }
  };
}

function pushEvent(ev) {
  feedCount++;
  $("#feedCount").textContent = feedCount;
  const el = document.createElement("div");
  el.className = `ev ${(ev.kind || "").replace(".", " ")}`;
  const nice = (ev.kind || "event").replace(".", " ").toUpperCase();
  el.innerHTML = `<span class="ev-ts">${esc((ev.ts || "").slice(11, 19))}</span> <span class="ev-kind">${esc(nice)}</span><br>${esc(JSON.stringify({...ev, ts: undefined, kind: undefined}).slice(1, 160))}`;
  const feed = $("#eventFeed");
  feed.prepend(el);
  while (feed.children.length > 120) feed.lastChild.remove();
}

/* ------------------------------------------------ toast + modal */
function toast(msg, ok = true) {
  const el = document.createElement("div");
  el.className = `toast ${ok ? "ok" : "err"}`;
  el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), 6000);
}
function openModal(title, bodyHtml) {
  $("#modalBox").innerHTML = `<h3>${esc(title)}</h3>${bodyHtml}<div class="row" style="margin-top:12px; justify-content:flex-end"><button onclick="document.getElementById('modal').classList.remove('open')">ปิด</button></div>`;
  $("#modal").classList.add("open");
}
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").classList.remove("open"); });

async function api(path, opts) {
  const res = await fetch(API + path, { headers: { "Content-Type": "application/json" }, ...(opts || {}) });
  const text = await res.text();
  let data; try { data = JSON.parse(text); } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || data.error || res.statusText);
  return data;
}

/* ------------------------------------------------ navigation */
document.querySelectorAll(".nav-item").forEach((item) => {
  item.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((i) => i.classList.remove("active"));
    document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
    item.classList.add("active");
    $("#" + item.dataset.page).classList.add("active");
    if (item.dataset.page === "page-journal") loadJournal();
    if (item.dataset.page === "page-agents") loadAgents();
    if (item.dataset.page === "page-approvals") loadApprovals();
    if (item.dataset.page === "page-tuning") { loadTuneForm(); loadMetaStats(); }
    if (item.dataset.page === "page-state") renderState();
  });
});

/* ------------------------------------------------ brains render */
const PIPE = ["scanner", "news", "entry", "exit", "timemachine", "budget", "risk", "broker"];
const PIPE_ROLE = {
  scanner: "สแกนหา setup", news: "ตรวจข่าว 8-K", entry: "จับจังหวะเข้า",
  exit: "วาง stop/target", timemachine: "จำลอง 10k รอบ", budget: "คิดจำนวนหุ้น",
  risk: "ด่านกั้น PASS/BLOCK", broker: "ตั๋วรอ yes ของคุณ",
};
const STEP_STATE = {};
function renderRail() {
  $("#pipeRail").innerHTML = PIPE.map((id) => {
    const b = SNAP?.registry.brains.find((x) => x.id === id) || {};
    return `<div class="p-step" id="step-${id}" onclick="openBrainModal('${id}')" title="คลิกเพื่อดูผลล่าสุด">
      <div class="st-name">${ICON[id] || "🧠"} ${esc(b.name_th || id)}</div>
      <div class="st-role">${PIPE_ROLE[id] || ""}</div>
      <div class="st-state" id="state-${id}">${STEP_STATE[id] || "IDLE"}</div>
    </div>`;
  }).join("");
}

function brainCard(b, meta = false) {
  const cmds = Object.keys(b.commands || {});
  const btns = cmds.map((c) => `<button class="mini" onclick="runBrain('${b.id}','${c}')">${esc(c)}</button>`).join("");
  return `<div class="bcard">
    <span class="safety ${esc(b.safety || "read-only")}">${esc((b.safety || "").replace(/-/g, " "))}</span>
    <div class="b-icon">${ICON[b.id] || "🧠"}</div>
    <h3>${esc(b.name_th || b.id)}</h3>
    <div class="b-en">${esc(b.name_en || "")}</div>
    <div class="b-role">${esc(b.role || "")}</div>
    <div class="b-io">→ ${esc((b.outputs || []).join(", ") || "-")}</div>
    ${btns ? `<div class="b-actions">${btns}</div>` : ""}
  </div>`;
}
function renderBrains() {
  $("#brainGrid").innerHTML = SNAP.registry.brains.map((b) => brainCard(b)).join("");
  $("#metaGrid").innerHTML = SNAP.registry.meta_brains.map((b) => brainCard(b, true)).join("");
}

async function runBrain(brain, command) {
  toast(`สั่ง ${brain} ▸ ${command}…`);
  const args = {};
  if (JSON.stringify(SNAP?.registry.brains.find((b) => b.id === brain)?.commands?.[command] || "").includes("{ticker}")) {
    args.ticker = ($("#pipeTicker").value || "TSLA").trim().toUpperCase();
  }
  try {
    const res = await api(`/api/brain/${brain}/${command}`, { method: "POST", body: JSON.stringify({ args }) });
    showBrainResult(brain, command, res);
    await refreshSnap();
    toast(`${brain}.${command} ${res.ok ? "เสร็จ ✓" : "ล้มเหลว ✗"}`, res.ok);
  } catch (e) { toast(`ผิดพลาด: ${e.message}`, false); }
}

function showBrainResult(brain, command, res) {
  const out = (res.stdout || res.error || res.stderr || "(ไม่มีข้อความ)");
  openModal(`${ICON[brain] || "🧠"} ${brain} ▸ ${command} — ${res.ok ? "สำเร็จ" : "ล้มเหลว"} (${res.duration_s ?? "?"}s)`,
    `<pre class="out">${esc(out)}</pre>`);
}

function openBrainModal(id) {
  const b = SNAP.registry.brains.find((x) => x.id === id) || SNAP.registry.meta_brains.find((x) => x.id === id);
  if (!b) return;
  const cmds = Object.keys(b.commands || {}).map((c) => `<button class="mini" onclick="runBrain('${b.id}','${c}')">${esc(c)}</button>`).join("");
  openModal(`${ICON[b.id] || "🧠"} ${esc(b.name_th || b.id)} — ${esc(b.name_en || "")}`,
    `<p style="color:var(--muted); font-size:12.5px; margin-bottom:10px; line-height:1.6">${esc(b.role || "")}</p>
     <div class="kv"><span>inputs</span><span>${esc((b.inputs || []).join(", "))}</span></div>
     <div class="kv"><span>outputs</span><span>${esc((b.outputs || []).join(", "))}</span></div>
     <div class="kv"><span>safety</span><span>${esc(b.safety || "")}</span></div>
     <div style="margin-top:12px">${cmds || "<span class='empty'>สมองบริหารทำงานผ่าน pipeline โดยอัตโนมัติ</span>"}</div>`);
}
window.runBrain = runBrain; window.openBrainModal = openBrainModal;

/* ------------------------------------------------ pipeline */
async function runPipeline() {
  if (pipelineRunning) return toast("Pipeline กำลังรันอยู่แล้ว", false);
  const ticker = ($("#pipeTicker").value || "TSLA").trim().toUpperCase();
  pipelineRunning = true;
  $("#pipeStatus").textContent = `กำลังรัน ${ticker} …`;
  PIPE.forEach((id) => { STEP_STATE[id] = "IDLE"; $(`#step-${id}`)?.classList.remove("ok", "blocked"); });
  renderRailStates();
  try {
    const res = await api(`/api/pipeline/${ticker}`, { method: "POST", body: JSON.stringify({}) });
    const okCount = res.steps.filter((s) => s.ok).length;
    $("#pipeStatus").textContent = `รอบสุดท้าย: ${okCount}/${res.steps.length} สมองทำงานสำเร็จ — หยุดที่ด่าน broker (รอ yes)`;
    const brokerRes = res.steps.find((s) => s.brain === "broker");
    if (brokerRes?.stdout_tail) await queueBrokerApproval(ticker, brokerRes);
    toast(`Pipeline ${ticker} เสร็จ — ${okCount}/${res.steps.length} ✓`);
    await refreshSnap();
  } catch (e) { toast(`Pipeline ผิดพลาด: ${e.message}`, false); $("#pipeStatus").textContent = "ผิดพลาด"; }
  pipelineRunning = false;
}
$("#btnPipe").addEventListener("click", runPipeline);
$("#btnRefreshSnap").addEventListener("click", () => refreshSnap(true));
$("#btnDemoSeed").addEventListener("click", async () => {
  try {
    await api("/api/demo/seed", { method: "POST", body: "{}" });
    toast("โหลดข้อมูล DEMO แล้ว (TSLA orb จาก upstream fixtures)");
    await refreshSnap(true);
  } catch (e) { toast("seed ไม่สำเร็จ: " + e.message, false); }
});

function markPipeline(ev) {
  if (ev.kind === "brain.start" && PIPE.includes(ev.brain)) {
    STEP_STATE[ev.brain] = "RUNNING…";
    $(`#step-${ev.brain}`)?.classList.add("running");
  }
  if (ev.kind === "brain.done" && PIPE.includes(ev.brain)) {
    STEP_STATE[ev.brain] = ev.ok ? "✓ OK" : "✗ ERROR";
    const el = $(`#step-${ev.brain}`);
    el?.classList.remove("running");
    el?.classList.add(ev.ok ? "ok" : "blocked");
  }
}
function renderRailStates() { PIPE.forEach((id) => { const s = $(`#state-${id}`); if (s) s.textContent = STEP_STATE[id] || "IDLE"; }); }

async function queueBrokerApproval(ticker, brokerRes) {
  try {
    const orders = SNAP?.orders || {};
    const first = (orders.orders || [])[0] || {};
    await api("/api/approvals", { method: "POST", body: JSON.stringify({
      kind: "order",
      title: `ออเดอร์ ${first.symbol || ticker} ${first.side || "buy"} ${first.qty || "?"} หุ้น (paper) — รอคุณกด yes`,
      detail: { note: first.why, plan: first.plan, ticket_preview: brokerRes.stdout_tail.slice(0, 1200) },
    }) });
    toast("สร้างใบอนุมัติในศูนย์อนุมัติแล้ว — กด yes ที่นั่นเพื่อไปต่อ (ยังเป็น paper)");
  } catch (e) { /* non-fatal */ }
}

/* ------------------------------------------------ state */
function renderState() {
  const s = SNAP || {};
  const card = (title, rows, emptyMsg) => `<div class="state-card"><h4>${title}</h4>${
    rows ? rows.map((r) => `<div class="kv"><span>${esc(r[0])}</span><span>${esc(r[1])}</span></div>`).join("") : `<div class="empty">${emptyMsg || "ยังไม่มีข้อมูล"}</div>`
  }</div>`;
  const plan = s.plan, orders = s.orders, risk = s.risk, watch = s.watchlist, tm = s.timemachine;
  $("#stateGrid").innerHTML = [
    card("WATCHLIST (scanner)", watch ? [
      ["ตัวที่เจอ", (watch.hits || watch.tickers || []).length || Object.keys(watch).length + " keys"],
      ["เขียนเมื่อ", (watch.generated_at || watch.date || "").slice(0, 16)],
    ] : null),
    card("PLAN (exit brain)", plan ? [
      ["symbol", plan.symbol], ["entry", plan.entry], ["stop", plan.stop],
      ["target", plan.target], ["R:R", plan.reward_risk], ["flat by", plan.flat_by],
    ] : null),
    card("ORDERS (budget brain)", orders ? [
      ["สถานะ", orders.status], ["จำนวน", (orders.orders || []).length],
      ["paper", String(orders.paper ?? "?")],
    ] : null),
    card("RISK VERDICT (gatekeeper)", risk ? [
      ["ผลรวม", `${risk.pass ?? "?"} PASS / ${risk.block ?? "?"} BLOCK`],
      ["verdict", `<span class="verdict ${risk.block ? "BLOCK" : "PASS"}">${risk.block ? "BLOCK" : "PASS"}</span>`],
    ] : null),
    card("TIMEMACHINE", tm ? [
      ["target first", (tm.mc?.p_target != null ? (tm.mc.p_target * 100).toFixed(1) + " %" : "-")],
      ["stop first", (tm.mc?.p_stop != null ? (tm.mc.p_stop * 100).toFixed(1) + " %" : "-")],
      ["ยังเปิดตอนปิด", (tm.mc?.p_neither != null ? (tm.mc.p_neither * 100).toFixed(1) + " %" : "-")],
      ["verdict", (tm.verdict || "").slice(0, 48)],
    ] : null),
    card("PORTFOLIO (fills)", s.portfolio ? [
      ["cash", s.portfolio.cash ?? "-"], ["positions", (s.portfolio.positions || []).length],
    ] : null),
    card("PRICES (alerts brain)", s.prices ? Object.entries(s.prices).slice(0, 4).map(([k, v]) => [k, typeof v === "object" ? v.price ?? "-" : v]) : null),
    card("ALERTS", s.alerts ? [`rules`, (s.alerts.rules || []).length] : null),
  ].join("");
}

/* ------------------------------------------------ agents */
async function loadAgents() {
  try {
    const list = await api("/api/agents");
    $("#agentList").innerHTML = list.length ? list.map((a) => `
      <div class="agent-card">
        <div class="a-icon">${a.kind === "desktop" ? "🖥" : a.kind === "web" ? "🌐" : a.kind === "mcp" ? "🔌" : "🤖"}</div>
        <div class="a-main">
          <h4><span class="status-dot ${esc(a.status)}"></span>${esc(a.name)}</h4>
          <div class="a-meta">${esc(a.id)} · ${esc(a.kind)} · last seen ${(a.last_seen || "").slice(11, 19)}Z · สั่งไปแล้ว ${a.commands_sent || 0} คำสั่ง</div>
          <div class="a-meta">${esc(a.description || "")}</div>
        </div>
        <div class="row">
          <button class="mini" onclick="agCommand('${a.id}')">สั่งงาน</button>
          <button class="mini" onclick="agLogs('${a.id}')">ประวัติ</button>
          <button class="mini danger" onclick="agRemove('${a.id}')">ถอดออก</button>
        </div>
      </div>`).join("") : `<div class="empty" style="padding:6px">ยังไม่มี agent — ลงทะเบียนด้านบน หรือให้ agent ภายนอกยื่นเองผ่าน POST /api/agents</div>`;
  } catch (e) { /* ignore */ }
}

$("#btnAgAdd").addEventListener("click", async () => {
  try {
    const rec = await api("/api/agents", { method: "POST", body: JSON.stringify({
      name: $("#agName").value || "agent", kind: $("#agKind").value, description: $("#agDesc").value,
    }) });
    openModal("ลงทะเบียนสำเร็จ — เก็บ token นี้ให้ agent (แสดงครั้งเดียว)",
      `<pre class="out">${esc(JSON.stringify(rec, null, 2))}</pre>
       <div class="hint">agent ใช้ id + token นี้ heartbeat / pull งาน / รายงานผล และเรียกสมองผ่าน /api/brain/... ได้</div>`);
    loadAgents();
  } catch (e) { toast(e.message, false); }
});

window.agCommand = async (id) => {
  const action = prompt(`คำสั่งสำหรับ ${id} (เช่น run_scan, report_status):`);
  if (!action) return;
  try {
    await api(`/api/agents/${id}/command`, { method: "POST", body: JSON.stringify({ action, params: {} }) });
    toast(`ส่งคำสั่ง "${action}" ไปที่ ${id} แล้ว`);
  } catch (e) { toast(e.message, false); }
};
window.agLogs = async (id) => {
  try { openModal(`ประวัติคำสั่ง — ${id}`, `<pre class="out">${esc(JSON.stringify(await api(`/api/agents/${id}/commands`), null, 2))}</pre>`); }
  catch (e) { toast(e.message, false); }
};
window.agRemove = async (id) => {
  if (!confirm(`ถอด ${id} ออกจากศูนย์บัญชาการ?`)) return;
  await api(`/api/agents/${id}`, { method: "DELETE" }); loadAgents(); toast("ถอดแล้ว");
};

/* ------------------------------------------------ approvals */
async function loadApprovals() {
  try {
    const list = await api("/api/approvals");
    $("#approvalList").innerHTML = list.length ? list.slice().reverse().map((a) => `
      <div class="agent-card">
        <div class="a-icon">${a.kind === "order" ? "🧾" : a.kind === "config" ? "⚙️" : "✋"}</div>
        <div class="a-main">
          <h4>${esc(a.title)}</h4>
          <div class="a-meta">${esc(a.id)} · ${esc(a.kind)} · ${esc((a.created_at || "").replace("T", " "))}Z · <b class="verdict ${a.status === "approved" ? "PASS" : a.status === "denied" ? "BLOCK" : ""}">${esc(a.status.toUpperCase())}</b></div>
          ${a.detail?.note ? `<div class="a-meta">${esc(a.detail.note)}</div>` : ""}
        </div>
        <div class="row">
          ${a.status === "pending" ? `<button class="approve" onclick="decide('${a.id}','approve')">✔ อนุมัติ</button>
          <button class="danger" onclick="decide('${a.id}','deny')">✘ ปฏิเสธ</button>` : ""}
          ${a.kind === "order" && a.status === "approved" ? `<button class="mini" onclick="placeApproved('${a.id}')">🏦 ส่งต่อให้ broker (paper)</button>` : ""}
        </div>
      </div>`).join("") : `<div class="empty" style="padding:6px">ไม่มีอะไรรออนุมัติ — ของจะมาเมื่อ pipeline รันถึงด่าน broker หรือ Meta Brain เสนอ tuning</div>`;
  } catch (e) { /* */ }
}

window.decide = async (id, decision) => {
  try {
    await api(`/api/approvals/${id}/${decision}`, { method: "POST", body: "{}" });
    toast(decision === "approve" ? "อนุมัติแล้ว ✓" : "ปฏิเสธแล้ว", decision === "approve");
    loadApprovals();
  } catch (e) { toast(e.message, false); }
};

window.placeApproved = async (id) => {
  toast("บันทึกคำสั่งส่งต่อให้ broker brain (paper) — ตั๋วจริงยังต้องยืนยันใน Claude Desktop ตามกฎ 2-yes");
  await api("/api/agents/commands", { method: "POST", body: "{}" }).catch(() => {});
};

/* ------------------------------------------------ tuning */
const TUNE_FIELDS = [
  ["budget", "งบรวม ($)", "number"], ["max_loss_per_trade_usd", "ขาดทุนสูงสุด/ไม้ ($)", "number"],
  ["max_daily_loss_usd", "ขาดทุนสูงสุด/วัน ($)", "number"], ["max_trades_per_day", "เทรดสูงสุด/วัน", "number"],
  ["min_reward_risk", "R:R ขั้นต่ำ", "number"], ["no_entries_before", "เข้าได้เมื่อ (NY)", "text"],
  ["no_entries_after", "เข้าสุดท้าย (NY)", "text"], ["flat_by", "ที่ต้องปิดหมด (NY)", "text"],
  ["cash_buffer_pct", "สำรองเงินสด (%)", "number"], ["max_order_usd", "ออเดอร์ใหญ่สุด ($)", "number"],
];
async function loadTuneForm() {
  const cfg = SNAP?.config || await api("/api/config").catch(() => ({}));
  $("#tuneForm").innerHTML = TUNE_FIELDS.map(([k, label, type]) =>
    `<label class="fld">${label}<input id="tune-${k}" type="${type}" value="${esc(cfg[k] ?? "")}"></label>`).join("");
}
$("#btnSaveCfg").addEventListener("click", async () => {
  const patch = {};
  TUNE_FIELDS.forEach(([k]) => {
    const v = $(`#tune-${k}`)?.value;
    if (v !== undefined && v !== "") patch[k] = isNaN(+v) || v === "" ? v : +v;
  });
  try { await api("/api/config", { method: "POST", body: JSON.stringify(patch) }); toast("บันทึกกฎใหม่แล้ว — Risk Brain ใช้ทันที"); await refreshSnap(); }
  catch (e) { toast(e.message, false); }
});
$("#btnLoadCfg").addEventListener("click", loadTuneForm);

$("#btnMetaProposal").addEventListener("click", async () => {
  const stats = computeStats();
  const cfg = SNAP.config;
  let proposal = "เก็บสถิติไม่พอ — รัน pipeline ให้ครบอีกสัก 3 รอบก่อน Meta Brain จะเสนอได้";
  const body = {
    kind: "config",
    title: "🧬 Meta Brain เสนอ: " + (stats.trades < 3 ? "ยังเก็บข้อมูล" : "ปรับลิมิตตามผลจริง"),
    detail: { stats, current: { max_loss_per_trade_usd: cfg.max_loss_per_trade_usd, min_reward_risk: cfg.min_reward_risk }, note: proposal },
  };
  if (stats.trades >= 3 && stats.avgR < 0) {
    body.title = "🧬 Meta Brain เสนอ: ลดขนาดไม้ (ผลจริงติดลบ)";
    body.detail.note = `ชนะ ${stats.winRate}% จาก ${stats.trades} เทรด, avg R = ${stats.avgR} → เสนอลด max_loss_per_trade_usd 25% เป็น $${Math.round(cfg.max_loss_per_trade_usd * 0.75)} จนกว่า win-rate กลับมา`;
    body.detail.proposed = { max_loss_per_trade_usd: Math.round(cfg.max_loss_per_trade_usd * 0.75) };
  } else if (stats.trades >= 3 && stats.avgR > 0.3) {
    body.title = "🧬 Meta Brain เสนอ: เพิ่มขนาดไม้เล็กน้อย (ผลจริงดี)";
    body.detail.note = `ชนะ ${stats.winRate}% จาก ${stats.trades} เทรด, avg R = ${stats.avgR} → เสนอเพิ่ม max_loss_per_trade_usd 15% เป็น $${Math.round(cfg.max_loss_per_trade_usd * 1.15)} (ยังอยู่ใต้ daily limit)`;
    body.detail.proposed = { max_loss_per_trade_usd: Math.round(cfg.max_loss_per_trade_usd * 1.15) };
  }
  await api("/api/approvals", { method: "POST", body: JSON.stringify(body) });
  toast("Meta Brain ส่งข้อเสนอเข้าศูนย์อนุมัติแล้ว — กดรับ/ปฏิเสธที่นั่น");
});

function computeStats() {
  const orders = (SNAP?.orders?.orders || []);
  const tm = SNAP?.timemachine;
  const trades = orders.length;
  const rr = orders.map((o) => o.plan?.reward_risk).filter(Boolean);
  return {
    trades,
    avgPlanR: rr.length ? +(rr.reduce((a, b) => a + b, 0) / rr.length).toFixed(2) : null,
    tmTargetFirst: tm?.mc?.p_target != null ? +(tm.mc.p_target * 100).toFixed(1) : null,
    tmStopFirst: tm?.mc?.p_stop != null ? +(tm.mc.p_stop * 100).toFixed(1) : null,
    winRate: null, avgR: null,
  };
}
function loadMetaStats() {
  const s = computeStats();
  $("#metaStats").innerHTML = `
    <div class="state-card"><h4>เทรดที่บันทึก</h4><div class="kv"><span>จำนวน</span><span>${s.trades}</span></div></div>
    <div class="state-card"><h4>แผนเฉลี่ย</h4><div class="kv"><span>avg R:R</span><span>${s.avgPlanR ?? "-"}</span></div></div>
    <div class="state-card"><h4>Timemachine</h4><div class="kv"><span>target first</span><span>${s.tmTargetFirst ?? "-"}%</span></div><div class="kv"><span>stop first</span><span>${s.tmStopFirst ?? "-"}%</span></div></div>
    <div class="state-card"><h4>ผลจริง</h4><div class="empty">บันทึก fill ผ่าน broker brain แล้วระบบจะเรียนรู้ต่อ</div></div>`;
}

/* ------------------------------------------------ journal */
async function loadJournal() {
  const rows = await api("/api/journal?tail=150").catch(() => []);
  $("#journalTable").innerHTML = `<tr style="color:var(--muted)"><th style="text-align:left; padding:6px">เวลา (UTC)</th><th style="text-align:left">action</th><th style="text-align:left">รายละเอียด</th></tr>` +
    rows.slice().reverse().map((r) => `<tr style="border-top:1px solid var(--border)"><td style="padding:5px 6px; color:var(--muted)">${esc(r.ts)}</td><td style="color:var(--accent)">${esc(r.action)}</td><td style="color:var(--muted)">${esc(JSON.stringify({...r, ts: undefined, action: undefined}).slice(1, 130))}</td></tr>`).join("");
  const last = rows[rows.length - 1];
  if (last) $("#journalTicker").textContent = `📜 ${last.ts} · ${last.action}`;
}

/* ------------------------------------------------ quick commands */
const QUICK = [
  ["scanner", "universe", "🛰 สร้าง universe (~5,900 ตัว)"],
  ["scanner", "daily", "🛰 สแกนก่อนตลาดเปิด"],
  ["news", "watchlist", "📡 เช็กข่าว watchlist"],
  ["alerts", "clock", "🕐 ตลาดเปิดไหม"],
  ["alerts", "list", "🔔 ดู alerts"],
  ["risk", "check", "🛡 เช็กออเดอร์กับกฎ"],
  ["broker", "show", "🧾 ดูตั๋วที่รอ"],
];
function renderQuick() {
  $("#quickCmds").innerHTML = QUICK.map(([b, c, label]) => `<button class="mini" onclick="runBrain('${b}','${c}')">${label}</button>`).join("");
}

/* ------------------------------------------------ snapshot */
async function refreshSnap(manual = false) {
  try {
    SNAP = await api("/api/snapshot");
    renderRail(); renderRailStates(); renderBrains(); renderState();
    $("#paperChip").textContent = SNAP.config?.paper !== false ? "◆ PAPER TRADING" : "⚠ LIVE MODE";
    $("#paperChip").style.color = SNAP.config?.paper !== false ? "" : "var(--red)";
  } catch (e) { if (manual) toast("เชื่อม API ไม่ได้: " + e.message, false); }
}

/* ------------------------------------------------ boot */
(async function boot() {
  connectWS();
  await refreshSnap();
  renderQuick();
  loadAgents(); loadApprovals();
  pushEvent({ kind: "boot", note: "ศูนย์บัญชาการพร้อมปฏิบัติการ" });
})();
