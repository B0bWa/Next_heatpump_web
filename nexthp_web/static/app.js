"use strict";
// Next Heatpump Web — live overzicht (alleen uitlezen)

const $ = (s) => document.querySelector(s);
const S = { data: {}, meta: {}, status: {}, ws: null, retry: 1000, vnl: {}, ctl: {}, pending: {}, drag: null };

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
  if (!$("#tab-bediening").classList.contains("hidden")) renderControls();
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
    S.ctl = msg.controls || {};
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


// ── bediening ────────────────────────────────────────────────────────────
const nl = (v) => (typeof v === "string" && S.vnl[v]) || v;
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body) });

function flash(sel, text, ok) {
  const m = $(sel);
  m.textContent = text;
  m.className = "msg " + (ok ? "ok" : "bad");
  clearTimeout(m._t);
  if (ok) m._t = setTimeout(() => { m.textContent = ""; }, 4000);
}
async function writePump(key, value) {
  S.pending[key] = { value, until: Date.now() + 2 * 60000 };
  renderControls();
  try {
    const r = await post("api/pump", { key, value });
    if (r.ok) flash("#ctl-msg", "Doorgegeven aan de pomp.", true);
  } catch (err) {
    delete S.pending[key];
    flash("#ctl-msg", errText(err), false);
    renderControls();
  }
}
async function saveSettings(changes, msgSel) {
  Object.assign(S.ctl.settings || {}, changes);
  try {
    await post("api/settings", changes);
    flash(msgSel, "Opgeslagen.", true);
  } catch (err) { flash(msgSel, errText(err), false); }
  renderControls();
}
function errText(err) {
  try { const j = JSON.parse(err.message); return j.message || err.message; } catch (e) { return err.message; }
}
function pendingOr(key, current) {
  const p = S.pending[key];
  if (!p) return current;
  if (current === p.value || Date.now() > p.until) { delete S.pending[key]; return current; }
  return p.value;
}
function setToggle(btn, on, disabled) {
  btn.setAttribute("aria-checked", on ? "true" : "false");
  btn.disabled = !!disabled;
}

function renderControls() {
  const c = S.ctl || {};
  const pump = c.pump || {};
  const st = c.settings || {};
  const d = S.data;
  const canWrite = c.write_allowed !== false && S.status.connected;

  const banner = $("#ctl-banner");
  if (c.write_allowed === false) { banner.textContent = "Stel eerst een wachtwoord in (tabblad Instellingen). Daarna kun je de pomp hier bedienen."; banner.classList.remove("hidden"); }
  else if (!S.status.connected) { banner.textContent = "Geen verbinding met de pomp: bedienen kan nu niet."; banner.classList.remove("hidden"); }
  else banner.classList.add("hidden");

  for (const row of document.querySelectorAll("#tab-bediening .ctl-row[data-key]"))
    row.classList.toggle("hidden", !pump[row.dataset.key]);

  // aan/uit
  const on = pendingOr("onoff", !!d["ON/OFF"]);
  setToggle($("#ctl-onoff"), on, !canWrite || !pump.onoff);

  // modus
  const modeSel = $("#ctl-mode");
  if (pump.mode && document.activeElement !== modeSel) {
    const opts = pump.mode.options || [];
    if (modeSel.options.length !== opts.length)
      modeSel.replaceChildren(...opts.map((o) => { const e = el("option", null, nl(o)); e.value = o; return e; }));
    modeSel.value = pendingOr("mode", d["Mode"]) ?? "";
    modeSel.disabled = !canWrite;
  }

  // werkstand
  const seg = $("#ctl-running");
  if (pump.running_mode) {
    const opts = pump.running_mode.options || [];
    if (seg.children.length !== opts.length)
      seg.replaceChildren(...opts.map((o) => { const b = el("button", null, nl(o)); b.dataset.v = o; b.type = "button"; return b; }));
    const cur = pendingOr("running_mode", d["Running Mode"]);
    for (const b of seg.children) { b.setAttribute("aria-pressed", b.dataset.v === cur); b.disabled = !canWrite; }
  }

  // setpoints
  for (const st_ of document.querySelectorAll(".stepper")) {
    const key = st_.dataset.for;
    const spec = pump[key];
    if (!spec) continue;
    const cur = pendingOr(key, d[spec.data]);
    const out = st_.querySelector("output");
    out.textContent = cur == null ? "–" : `${cur} °C`;
    out.classList.toggle("pending", !!S.pending[key]);
    const locked = key === "set_heating" && st.curve_enabled;
    for (const b of st_.querySelectorAll("button")) b.disabled = !canWrite || locked || cur == null;
    st_.closest(".ctl-row").classList.toggle("disabled", locked);
  }
  $("#ctl-heat-hint").classList.toggle("hidden", !st.curve_enabled);

  // pompstooklijn
  const pc = $("#ctl-pump-curve");
  if (pump.pump_curve && document.activeElement !== pc) {
    const opts = pump.pump_curve.options || [];
    if (pc.options.length !== opts.length)
      pc.replaceChildren(...opts.map((o) => { const e = el("option", null, nl(o)); e.value = o; return e; }));
    pc.value = pendingOr("pump_curve", d["Heating Setting Curve"]) ?? "";
    pc.disabled = !canWrite || !!st.curve_enabled;
    $("#ctl-pcurve-hint").textContent = st.curve_enabled ? "uit zolang de stooklijn van de webapp aan staat" : "";
  }

  // stooklijn + nachtstand
  setToggle($("#ctl-curve-on"), !!st.curve_enabled, c.write_allowed === false);
  setToggle($("#ctl-night-on"), !!st.night_enabled, c.write_allowed === false);
  $("#night-active").classList.toggle("hidden", !c.night_active);
  for (const e of document.querySelectorAll(".night-limit")) e.classList.toggle("hidden", c.night_limits === false);
  $("#night-hint").textContent = c.night_limits === false
    ? "'s Nachts in Eco-stand: stiller en zuiniger. Via Tuya kan de webapp geen compressor- of ventilatorgrens zetten; overdag zet hij de oude werkstand terug."
    : "'s Nachts in Eco-stand met een lagere compressor- en ventilatorgrens: stiller en zuiniger. Overdag zet hij alles terug.";
  for (const inp of document.querySelectorAll("[data-setting]")) {
    if (document.activeElement === inp) continue;
    let v = st[inp.dataset.setting];
    if (v == null) continue;
    if (inp.type === "time") v = String(v).slice(0, 5);
    if (!S.drag) inp.value = v;
    inp.disabled = c.write_allowed === false;
  }
  drawCurve();
}

// ── stooklijn-grafiek ────────────────────────────────────────────────────
const G = { x0: 34, x1: 330, y0: 196, y1: 12, tmin: -20, tmax: 20, smin: 20, smax: 60 };
const gx = (t) => G.x0 + (t - G.tmin) / (G.tmax - G.tmin) * (G.x1 - G.x0);
const gy = (v) => G.y0 - (v - G.smin) / (G.smax - G.smin) * (G.y0 - G.y1);
const gv = (y) => G.smin + (G.y0 - y) / (G.y0 - G.y1) * (G.smax - G.smin);

function curveParams() {
  const st = (S.ctl && S.ctl.settings) || {};
  const p = {
    a: Number(st.curve_supply_at_minus10 ?? 45), b: Number(st.curve_supply_at_15 ?? 30),
    lo: Number(st.curve_min ?? 25), hi: Number(st.curve_max ?? 55),
  };
  if (S.drag) p[S.drag.which] = S.drag.value;
  return p;
}
const supply = (p, t) => Math.max(p.lo, Math.min(p.hi, p.a + (p.b - p.a) / 25 * (t + 10)));

function drawCurve() {
  const svg = $("#curve");
  const NS = "http://www.w3.org/2000/svg";
  const mk = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
  const p = curveParams();
  const st = (S.ctl && S.ctl.settings) || {};
  const nodes = [];
  for (let v = 20; v <= 60; v += 10) {
    nodes.push(mk("line", { x1: G.x0, x2: G.x1, y1: gy(v), y2: gy(v), class: "axis" }));
    nodes.push(mk("text", { x: G.x0 - 6, y: gy(v) + 3, "text-anchor": "end", class: "tick" }, `${v}°`));
  }
  for (let t = -20; t <= 20; t += 5) nodes.push(mk("text", { x: gx(t), y: G.y0 + 16, "text-anchor": "middle", class: "tick" }, `${t}°`));
  nodes.push(mk("line", { x1: G.x0, x2: G.x1, y1: gy(p.lo), y2: gy(p.lo), class: "limit" }));
  nodes.push(mk("line", { x1: G.x0, x2: G.x1, y1: gy(p.hi), y2: gy(p.hi), class: "limit" }));
  let path = "";
  for (let t = G.tmin; t <= G.tmax; t += 0.5) path += (path ? "L" : "M") + gx(t).toFixed(1) + " " + gy(supply(p, t)).toFixed(1);
  nodes.push(mk("path", { d: path, class: "line" + (st.curve_enabled ? "" : " off") }));

  // huidige toestand
  const info = (S.ctl && S.ctl.curve) || {};
  const out = info.outdoor_avg ?? S.data["Ambient Temp. T1"];
  if (out != null && out >= G.tmin && out <= G.tmax) {
    const sp = supply(p, out);
    nodes.push(mk("line", { x1: gx(out), x2: gx(out), y1: G.y0, y2: gy(sp), class: "nowline" }));
    nodes.push(mk("circle", { cx: gx(out), cy: gy(sp), r: 5, class: "now" }));
    nodes.push(mk("text", { x: gx(out) - 8, y: gy(sp) - 8, "text-anchor": "end", class: "lbl" }, `nu ${Math.round(sp)}°`));
  }
  // versleepbare punten
  for (const [which, t] of [["a", -10], ["b", 15]]) {
    const v = p[which];
    const dragging = S.drag && S.drag.which === which;
    nodes.push(mk("circle", { cx: gx(t), cy: gy(v), r: 9, class: "handle" + (dragging ? " drag" : "") }));
    nodes.push(mk("text", { x: gx(t), y: gy(v) - 14, "text-anchor": "middle", class: "lbl" }, `${v}°`));
    const hit = mk("circle", { cx: gx(t), cy: gy(v), r: 22, class: "hit" });
    hit.dataset.which = which;
    nodes.push(hit);
  }
  svg.replaceChildren(...nodes);

  const cs = $("#curve-status");
  if (!st.curve_enabled) cs.textContent = "Uit: de pomp regelt zelf.";
  else {
    cs.replaceChildren();
    const parts = [["Buiten (gemiddeld) ", info.outdoor_avg != null ? `${info.outdoor_avg} °C` : "–"], [" · doel ", info.setpoint != null ? `${info.setpoint} °C` : "–"], [" · ", info.status || ""]];
    for (const [k, v] of parts) { cs.append(k); const b = el("b", null, v); cs.append(b); }
  }
}

function svgPoint(svg, evt) {
  const pt = svg.createSVGPoint();
  pt.x = evt.clientX; pt.y = evt.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}
(function curveDrag() {
  const svg = $("#curve");
  const limits = { a: [25, 60], b: [20, 50] };
  svg.addEventListener("pointerdown", (e) => {
    const which = e.target.dataset && e.target.dataset.which;
    if (!which || (S.ctl && S.ctl.write_allowed === false)) return;
    e.preventDefault();
    svg.setPointerCapture(e.pointerId);
    S.drag = { which, value: curveParams()[which] };
    drawCurve();
  });
  svg.addEventListener("pointermove", (e) => {
    if (!S.drag) return;
    const [mn, mx] = limits[S.drag.which];
    const v = Math.round(gv(svgPoint(svg, e).y));
    S.drag.value = Math.max(mn, Math.min(mx, v));
    drawCurve();
  });
  const end = () => {
    if (!S.drag) return;
    const { which, value } = S.drag;
    S.drag = null;
    const key = which === "a" ? "curve_supply_at_minus10" : "curve_supply_at_15";
    if ((S.ctl.settings || {})[key] !== value) saveSettings({ [key]: value }, "#curve-msg");
    else drawCurve();
  };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
})();

// ── bediening: gebeurtenissen ────────────────────────────────────────────
$("#ctl-onoff").addEventListener("click", () => {
  const on = $("#ctl-onoff").getAttribute("aria-checked") === "true";
  if (on) $("#ctl-off-confirm").classList.remove("hidden");
  else writePump("onoff", true);
});
$("#ctl-off-yes").addEventListener("click", () => { $("#ctl-off-confirm").classList.add("hidden"); writePump("onoff", false); });
$("#ctl-off-no").addEventListener("click", () => $("#ctl-off-confirm").classList.add("hidden"));
$("#ctl-mode").addEventListener("change", (e) => writePump("mode", e.target.value));
$("#ctl-pump-curve").addEventListener("change", (e) => writePump("pump_curve", e.target.value));
$("#ctl-running").addEventListener("click", (e) => { const v = e.target.dataset && e.target.dataset.v; if (v) writePump("running_mode", v); });
for (const st_ of document.querySelectorAll(".stepper")) {
  st_.addEventListener("click", (e) => {
    const dlt = Number(e.target.dataset && e.target.dataset.d);
    if (!dlt) return;
    const key = st_.dataset.for;
    const spec = (S.ctl.pump || {})[key];
    if (!spec) return;
    const cur = pendingOr(key, S.data[spec.data]);
    if (cur == null) return;
    const next = Math.max(spec.min, Math.min(spec.max, Number(cur) + dlt * (spec.step || 1)));
    // even wachten met versturen, zodat meerdere klikken één schrijfactie worden
    S.pending[key] = { value: next, until: Date.now() + 2 * 60000 };
    renderControls();
    clearTimeout(st_._t);
    st_._t = setTimeout(() => writePump(key, next), 1200);
  });
}
$("#ctl-curve-on").addEventListener("click", () => saveSettings({ curve_enabled: !(S.ctl.settings || {}).curve_enabled }, "#curve-msg"));
$("#ctl-night-on").addEventListener("click", () => saveSettings({ night_enabled: !(S.ctl.settings || {}).night_enabled }, "#night-msg"));
for (const inp of document.querySelectorAll("[data-setting]")) {
  inp.addEventListener("change", () => {
    const key = inp.dataset.setting;
    const msgSel = key.startsWith("night") ? "#night-msg" : "#curve-msg";
    const v = inp.type === "time" ? inp.value : Number(inp.value);
    if (inp.value === "") return;
    saveSettings({ [key]: v }, msgSel);
  });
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
