"use strict";
// Next Heatpump Web — live overzicht (alleen uitlezen)

const $ = (s) => document.querySelector(s);
const S = { data: {}, meta: {}, status: {}, ws: null, retry: 1000, vnl: {} };

const MODE_NL = {
  "Cooling": "Koelen", "Heating": "Verwarmen", "Hot Water": "Tapwater",
  "Floor Heating": "Vloerverwarming", "Hot Water + Cooling": "Tapwater + koelen",
  "Hot Water + Heating": "Tapwater + verwarmen", "Hot Water + Floor Heating": "Tapwater + vloer",
};
const RUN_NL = { "Standard Mode": "Standaard", "Silent Mode": "Stil", "Eco Mode": "Eco", "Turbo Mode": "Turbo" };

function api(path, opts = {}) {
  return fetch(path, { credentials: "same-origin", headers: { "Content-Type": "application/json" }, ...opts })
    .then(async (r) => {
      if (r.status === 401) { showLogin(); throw new Error("login"); }
      const body = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
      if (!r.ok) throw new Error(typeof body === "string" ? body : JSON.stringify(body));
      return body;
    });
}

// ── opmaak ───────────────────────────────────────────────────────────────
function fmt(v, unit) {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v === "boolean") return v ? "aan" : "uit";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "geen";
  if (typeof v === "object") return "–";
  if (typeof v === "string" && S.vnl[v]) v = S.vnl[v];
  if (typeof v === "number") {
    const d = Math.abs(v) >= 100 || Number.isInteger(v) ? 0 : Math.abs(v) >= 10 ? 1 : 2;
    v = v.toLocaleString("nl-NL", { maximumFractionDigits: d });
  }
  return unit ? `${v} ${unit}` : String(v);
}
const val = (k) => S.data[k];
const unit = (k) => S.meta[k]?.unit || "";
const label = (k) => S.meta[k]?.label || k;
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };

function row(k, v, u) {
  const r = el("div", "row");
  r.append(el("span", "k", k), el("span", "v", fmt(v, u)));
  return r;
}

// ── overzicht ────────────────────────────────────────────────────────────
const TILES = [
  ["Ambient Temp. T1", "Buiten"],
  ["Water Outlet Temp. T7", "Aanvoer"],
  ["Temp. Set Heating", "Setpoint"],
  ["Compressor Running Frequency", "Compressor"],
  ["Electrical Power Used", "Vermogen"],
  ["COP", "COP nu"],
  ["COP Today", "COP vandaag"],
  ["COP 24h", "COP 24 uur"],
];
const CIRCUIT = [
  "Exhaust Temp. T5", "Suction Temp. T4", "High Pressure Saturation Temp.",
  "Low Pressure Saturation Temp.", "Outer Coil Temp. T2", "Inner Coil Temp. T3",
  "EEV Open Step", "Fan Running Speed", "Compressor IPM Temp.", "Water Pump Speed PWM",
];
const COUNTERS = [
  "Defrosts Today", "Compressor Starts", "Compressor Run Hours", "Electrical Energy",
  "Unit Power Consumption", "SCOP", "Connection Quality", "Program Version",
];

function renderOverview() {
  const d = S.data;
  // banner
  const banner = $("#banner");
  const faults = d["Active Faults"] || [];
  const issues = d["Health Issues"] || [];
  if (!S.status.connected) {
    banner.className = "banner bad";
    banner.textContent = S.status.error || "Geen verbinding met de pomp.";
  } else if (faults.length) {
    banner.className = "banner bad";
    banner.textContent = "Storing: " + faults.join(", ");
  } else if (issues.length) {
    banner.className = "banner warn";
    banner.textContent = issues.map((i) => (typeof i === "string" ? i : i.text || i.message || JSON.stringify(i))).join(" · ");
  } else banner.className = "banner hidden";

  // chips
  const chips = $("#chips");
  chips.replaceChildren();
  const chip = (t, c = "") => chips.append(el("span", "chip " + c, t));
  if (d["ON/OFF"] !== undefined) chip(d["ON/OFF"] ? "Aan" : "Uit", d["ON/OFF"] ? "on" : "");
  if (d["Mode"]) chip(MODE_NL[d["Mode"]] || d["Mode"]);
  if (d["Running Mode"]) chip(RUN_NL[d["Running Mode"]] || d["Running Mode"]);
  if (d["Running Status: Unit Operation"]) chip("Compressor draait", "on");
  else if (d["Running Status: Shutdown after Reaching Temp."]) chip("Op temperatuur");
  else if (d["Running Status: Unit Waiting for Operation"]) chip("Wacht");
  if (d["Running Status: System Frosting"]) chip("Ontdooien", "warn");
  if (d["Boiler Possibly Active"]) chip("CV-ketel bij", "warn");
  if (d["Running Status: Fault Alarm"]) chip("Storing", "bad");

  // schema
  $("#s-out").textContent = fmt(d["Water Outlet Temp. T7"], "°C");
  $("#s-in").textContent = fmt(d["Water Inlet Temp. T6"], "°C");
  $("#s-amb").textContent = "buiten " + fmt(d["Ambient Temp. T1"], "°C");
  $("#s-flow").textContent = fmt(d["Water Flow"], "L/min");
  $("#s-hz").textContent = "compressor " + fmt(d["Compressor Running Frequency"], "Hz");
  $("#fanblades").classList.toggle("spin", (d["Fan Running Speed"] || 0) > 0 && S.status.connected);

  // tegels
  const tiles = $("#tiles");
  tiles.replaceChildren();
  for (const [k, name] of TILES) {
    if (!(k in d)) continue;
    const t = el("div", "tile");
    const v = el("div", "v", fmt(d[k]));
    if (unit(k) && d[k] !== null && d[k] !== undefined) v.append(el("span", "u", unit(k)));
    t.append(el("div", "k", name), v);
    tiles.append(t);
  }

  const fill = (sel, keys) => {
    const box = $(sel);
    box.replaceChildren(...keys.filter((k) => k in d).map((k) => row(label(k), d[k], unit(k))));
  };
  fill("#circuit", CIRCUIT);
  fill("#counters", COUNTERS);
}

// ── alle waarden ─────────────────────────────────────────────────────────
const GROUP_ORDER = ["Temperaturen", "Energie & COP", "Status", "Storingen", "Overig", "Relais", "Ingangen", "Parameters"];
function renderAll() {
  const q = $("#filter").value.trim().toLowerCase();
  const showEmpty = $("#show-empty").checked;
  const open = new Set([...document.querySelectorAll("details.group[open]")].map((e) => e.dataset.g));
  const groups = {};
  for (const [k, v] of Object.entries(S.data)) {
    if (v !== null && typeof v === "object" && !Array.isArray(v)) continue;  // tabellen (bijv. SCOP-bakken) horen niet in deze lijst
    if (!showEmpty && (v === null || (Array.isArray(v) && !v.length))) continue;
    const m = S.meta[k] || {};
    let shown = v;
    if (m.options && v !== null && m.options[String(v)] !== undefined) shown = `${v} (${m.options[String(v)]})`;
    const name = m.label || k;
    if (q && !name.toLowerCase().includes(q) && !k.toLowerCase().includes(q)) continue;
    (groups[m.group || "Overig"] ||= []).push([name, shown, m.unit]);
  }
  const box = $("#groups");
  box.replaceChildren();
  for (const g of GROUP_ORDER.filter((g) => groups[g])) {
    const det = el("details", "group");
    det.dataset.g = g;
    if (open.has(g) || q) det.open = true;
    const sum = el("summary", null, g + " ");
    sum.append(el("span", "n", `(${groups[g].length})`));
    const list = el("div", "list card");
    for (const [n, v, u] of groups[g]) list.append(row(n, v, u));
    det.append(sum, list);
    box.append(det);
  }
}

// ── status ───────────────────────────────────────────────────────────────
function renderStatus() {
  const c = $("#conn");
  const st = S.status;
  c.className = "conn " + (st.connected ? "ok" : "bad");
  let t = st.connected ? "Verbonden" : "Geen verbinding";
  if (st.last_poll) {
    const ago = Math.round(Date.now() / 1000 - st.last_poll);
    t += ago < 90 ? ` · ${ago}s geleden` : ` · ${Math.round(ago / 60)} min geleden`;
  }
  $("#conn-text").textContent = t;
}

function render() {
  renderStatus();
  if (!$("#tab-overzicht").classList.contains("hidden")) renderOverview();
  if (!$("#tab-waarden").classList.contains("hidden")) renderAll();
}

// ── websocket ────────────────────────────────────────────────────────────
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const base = location.pathname.replace(/[^/]*$/, "");
  const ws = new WebSocket(`${proto}://${location.host}${base}api/ws`);
  S.ws = ws;
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type !== "state") return;
    S.data = msg.data || {};
    S.status = msg.status || {};
    if (msg.meta) S.meta = { ...S.meta, ...msg.meta };
    if (msg.values_nl) S.vnl = msg.values_nl;
    S.retry = 1000;
    render();
  };
  ws.onclose = () => {
    S.status = { ...S.status, connected: false, error: "Verbinding met de webapp verbroken, opnieuw proberen…" };
    renderStatus();
    setTimeout(start, S.retry);
    S.retry = Math.min(S.retry * 2, 30000);
  };
}

// ── tabbladen ────────────────────────────────────────────────────────────
function showTab(name) {
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", b.dataset.tab === name);
  for (const p of document.querySelectorAll("main > .panel")) p.classList.toggle("hidden", p.id !== "tab-" + name);
  try { localStorage.setItem("tab", name); } catch (e) { /* geen opslag */ }
  if (name === "instellingen") loadConfig();
  render();
}

// ── inloggen ─────────────────────────────────────────────────────────────
function showLogin() {
  for (const p of document.querySelectorAll("main > .panel")) p.classList.add("hidden");
  $(".tabs").classList.add("hidden");
  $("#login").classList.remove("hidden");
  $("#login-pw").focus();
}
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("api/login", { method: "POST", body: JSON.stringify({ password: $("#login-pw").value }) });
    location.reload();
  } catch (err) {
    if (err.message !== "login") $("#login-msg").textContent = "Wachtwoord klopt niet.";
    $("#login-msg").className = "msg bad";
  }
});

// ── instellingen ─────────────────────────────────────────────────────────
const form = $("#cfg-form");
function toggleConn() {
  const tuya = $("#cfg-connection").value === "tuya";
  for (const e of form.querySelectorAll(".tuya-only")) e.classList.toggle("hidden", !tuya);
  for (const e of form.querySelectorAll(".modbus-only")) e.classList.toggle("hidden", tuya);
}
$("#cfg-connection").addEventListener("change", toggleConn);
async function loadConfig() {
  const cfg = await api("api/config");
  for (const [k, v] of Object.entries(cfg)) {
    const f = form.elements[k];
    if (f && k !== "password" && k !== "local_key") f.value = v;
  }
  toggleConn();
}
function formData() {
  const o = Object.fromEntries(new FormData(form).entries());
  for (const k of ["port", "slave", "scan_interval"]) if (o[k] !== undefined) o[k] = Number(o[k]);
  return o;
}
function msg(text, ok) { const m = $("#cfg-msg"); m.textContent = text; m.className = "msg " + (ok ? "ok" : "bad"); }
$("#cfg-test").addEventListener("click", async () => {
  msg("Bezig met testen…", true);
  try { const r = await api("api/test", { method: "POST", body: JSON.stringify(formData()) }); msg(r.message, r.ok); }
  catch (err) { msg("Test mislukt: " + err.message, false); }
});
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("api/config", { method: "POST", body: JSON.stringify(formData()) });
    form.elements.password.value = "";
    msg("Opgeslagen. De webapp maakt opnieuw verbinding.", true);
  } catch (err) { msg("Opslaan mislukt: " + err.message, false); }
});

// ── start ────────────────────────────────────────────────────────────────
for (const b of document.querySelectorAll(".tabs button")) b.addEventListener("click", () => showTab(b.dataset.tab));
$("#filter").addEventListener("input", renderAll);
$("#show-empty").addEventListener("change", renderAll);
setInterval(renderStatus, 5000);

async function start() {
  let sess;
  try { sess = await api("api/session"); } catch (e) { setTimeout(start, S.retry); return; }
  $("#version").textContent = "Versie " + sess.version;
  if (!sess.logged_in) { showLogin(); return; }
  let tab = "overzicht";
  try { tab = localStorage.getItem("tab") || tab; } catch (e) { /* geen opslag */ }
  if (!sess.configured) tab = "instellingen";
  showTab(tab);
  connect();
}
start();
