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
  if (!$("#tab-schema").classList.contains("hidden") && window.NextHomeySchema) {
    window.NextHomeySchema.render($("#schema-root"), S.schema);
  }
  if (!$("#tab-waarden").classList.contains("hidden")) renderAll();
  if (!$("#tab-bediening").classList.contains("hidden")) renderControls();
  if (!$("#tab-diagnose").classList.contains("hidden")) renderHealth();
  if (!$("#tab-instellingen").classList.contains("hidden")) renderInputState();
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
    S.schema = msg.schema || null;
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
  if (c.read_only) { banner.textContent = "Alleen uitlezen: bedienen staat uit. Dit is ingesteld bij de add-on-opties (read_only) of met NEXTHP_READ_ONLY, niet op deze pagina."; banner.classList.remove("hidden"); }
  else if (c.write_allowed === false) { banner.textContent = "Stel eerst een wachtwoord in (tabblad Instellingen). Daarna kun je de pomp hier bedienen."; banner.classList.remove("hidden"); }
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
  buildSettingRows();
  for (const inp of document.querySelectorAll("[data-setting]")) {
    if (document.activeElement === inp) continue;
    let v = st[inp.dataset.setting];
    if (v == null) continue;
    if (inp.type === "time") v = String(v).slice(0, 5);
    if (!S.drag) inp.value = v;
    inp.disabled = c.write_allowed === false;
  }
  for (const b of document.querySelectorAll("[data-setting-bool]"))
    setToggle(b, !!st[b.dataset.settingBool], c.write_allowed === false);
  renderSmart();
  drawCurve();
}

// ── stooklijn-grafiek ────────────────────────────────────────────────────
const G = { x0: 34, x1: 330, y0: 196, y1: 12, tmin: -20, tmax: 20, smin: 20, smax: 60 };
const gx = (t) => G.x0 + (t - G.tmin) / (G.tmax - G.tmin) * (G.x1 - G.x0);
const gy = (v) => G.y0 - (v - G.smin) / (G.smax - G.smin) * (G.y0 - G.y1);
const gv = (y) => G.smin + (G.y0 - y) / (G.y0 - G.y1) * (G.smax - G.smin);

// Steunpunten: −10 en 15 °C altijd; de tussenpunten alleen als ze > 0 zijn (zelfde regel als de kern).
const CURVE_PTS = [
  { t: -10, key: "curve_supply_at_minus10", fixed: true, def: 45, min: 25, max: 60 },
  { t: -5, key: "curve_supply_at_minus5", min: 20, max: 60 },
  { t: 0, key: "curve_supply_at_0", min: 20, max: 60 },
  { t: 5, key: "curve_supply_at_5", min: 20, max: 60 },
  { t: 10, key: "curve_supply_at_10", min: 20, max: 60 },
  { t: 15, key: "curve_supply_at_15", fixed: true, def: 30, min: 20, max: 50 },
];
function curveParams() {
  const st = (S.ctl && S.ctl.settings) || {};
  const vals = {};
  for (const q of CURVE_PTS) vals[q.key] = Number(st[q.key] ?? q.def ?? 0);
  if (S.drag) vals[S.drag.which] = S.drag.value;
  const used = CURVE_PTS.filter((q) => q.fixed || vals[q.key] > 0).map((q) => [q.t, vals[q.key]]);
  return { vals, used, lo: Number(st.curve_min ?? 25), hi: Number(st.curve_max ?? 55) };
}
function lineValue(used, t) {
  let i = 1;
  if (t > used[used.length - 2][0]) i = used.length - 1;
  else while (i < used.length - 1 && t > used[i][0]) i++;
  const [t0, s0] = used[i - 1], [t1, s1] = used[i];
  return s0 + (s1 - s0) / (t1 - t0) * (t - t0);
}
const supply = (p, t) => Math.max(p.lo, Math.min(p.hi, lineValue(p.used, t)));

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
    nodes.push(mk("text", { x: gx(out) - 8, y: gy(sp) + 22, "text-anchor": "end", class: "lbl" }, `nu ${Math.round(sp)}°`));
  }
  // versleepbare punten
  for (const q of CURVE_PTS) {
    const inUse = q.fixed || p.vals[q.key] > 0;
    const v = inUse ? p.vals[q.key] : lineValue(p.used, q.t);   // ongebruikt punt ligt op de lijn
    const dragging = S.drag && S.drag.which === q.key;
    nodes.push(mk("circle", { cx: gx(q.t), cy: gy(v), r: inUse ? 9 : 6,
      class: "handle" + (dragging ? " drag" : "") + (inUse ? "" : " unused") }));
    if (inUse) nodes.push(mk("text", { x: gx(q.t), y: gy(v) - 14, "text-anchor": "middle", class: "lbl" }, `${v}°`));
    const hit = mk("circle", { cx: gx(q.t), cy: gy(v), r: q.fixed ? 22 : 14, class: "hit" });
    hit.dataset.which = q.key;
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
  const spec = (key) => CURVE_PTS.find((q) => q.key === key);
  svg.addEventListener("pointerdown", (e) => {
    const which = e.target.dataset && e.target.dataset.which;
    if (!which || (S.ctl && S.ctl.write_allowed === false)) return;
    e.preventDefault();
    svg.setPointerCapture(e.pointerId);
    const p = curveParams(), q = spec(which);
    const cur = q.fixed || p.vals[which] > 0 ? p.vals[which] : Math.round(lineValue(p.used, q.t));
    S.drag = { which, value: cur, start: cur, moved: false };
    drawCurve();
  });
  svg.addEventListener("pointermove", (e) => {
    if (!S.drag) return;
    const { min: mn, max: mx } = spec(S.drag.which);
    const v = Math.round(gv(svgPoint(svg, e).y));
    S.drag.value = Math.max(mn, Math.min(mx, v));
    if (S.drag.value !== S.drag.start) S.drag.moved = true;
    drawCurve();
  });
  const end = () => {
    if (!S.drag) return;
    const { which, value, moved } = S.drag;
    S.drag = null;
    if (!moved) { drawCurve(); return; }       // alleen klikken (of dubbelklikken) slaat niets op
    if ((S.ctl.settings || {})[which] !== value) saveSettings({ [which]: value }, "#curve-msg");
    else drawCurve();
  };
  // Dubbelklik op een tussenpunt: weer weg (0 = rechte lijn tussen de buren)
  svg.addEventListener("dblclick", (e) => {
    const which = e.target.dataset && e.target.dataset.which;
    const q = which && spec(which);
    if (!q || q.fixed || (S.ctl && S.ctl.write_allowed === false)) return;
    if (Number((S.ctl.settings || {})[which] || 0) > 0) saveSettings({ [which]: 0 }, "#curve-msg");
  });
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
function msgFor(elm) {
  const card = elm.closest(".card");
  const m = card && card.querySelector(".msg");
  return m ? "#" + m.id : "#ctl-msg";
}
document.addEventListener("change", (e) => {
  const inp = e.target.closest && e.target.closest("[data-setting]");
  if (!inp || inp.value === "") return;
  const key = inp.dataset.setting;
  const v = inp.tagName === "SELECT" || inp.type === "time" ? inp.value : Number(inp.value);
  saveSettings({ [key]: v }, msgFor(inp));
});
document.addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("[data-setting-bool]");
  if (!b || b.disabled) return;
  const key = b.dataset.settingBool;
  saveSettings({ [key]: !(S.ctl.settings || {})[key] }, b.dataset.msg || msgFor(b));
});


// ── regelinstellingen als rijen (slimme regeling, fasebewaking) ─────────
const ROWS = {
  "#adaptive-rows": ["adaptive_mode", "follow_thermostat", "room_target", "setback_temp", "comfort_start", "comfort_end"],
  "#adaptive-adv": ["cop_optimize", "pi_kp", "pi_ti", "coast_threshold", "price_enabled", "price_boost", "price_reduce", "price_fraction"],
  "#guard-rows": ["pg_enabled", "pg_manual", "pg_allow_off", "pg_limit", "pg_release", "pg_freq"],
};
function buildSettingRows() {
  const spec = (S.ctl && S.ctl.settings_spec) || {};
  for (const [sel, keys] of Object.entries(ROWS)) {
    const box = $(sel);
    if (box.dataset.built || !spec[keys[0]]) continue;
    box.dataset.built = "1";
    for (const key of keys) {
      const sp = spec[key];
      if (!sp) continue;
      const row = el("div", "ctl-row");
      const k = el("span", "k", sp.label);
      if (sp.unit) k.append(el("small", null, sp.unit));
      const v = el("span", "v");
      let ctrl;
      if (sp.kind === "bool") {
        ctrl = el("button", "toggle"); ctrl.type = "button"; ctrl.setAttribute("role", "switch");
        ctrl.setAttribute("aria-label", sp.label); ctrl.dataset.settingBool = key; ctrl.append(el("span"));
      } else if (sp.kind === "select") {
        ctrl = el("select"); ctrl.dataset.setting = key;
        for (const o of sp.options) { const op = el("option", null, o); op.value = o; ctrl.append(op); }
      } else {
        ctrl = el("input"); ctrl.dataset.setting = key;
        ctrl.type = sp.kind === "time" ? "time" : "number";
        if (sp.kind === "number") { ctrl.min = sp.min; ctrl.max = sp.max; ctrl.step = sp.step; ctrl.className = "num"; }
      }
      v.append(ctrl);
      row.append(k, v);
      box.append(row);
    }
  }
}

function kv(box, pairs) {
  box.replaceChildren();
  pairs.filter(Boolean).forEach(([k, v, cls], i) => {
    if (i) box.append(" · ");
    box.append(k ? k + " " : "");
    box.append(el("b", cls || null, v));
  });
}
function renderSmart() {
  const c = S.ctl || {};
  const inp = c.inputs || {};
  const a = c.adaptive || {};
  const m = c.model || {};
  const g = c.guard || {};
  const st = c.settings || {};
  const ab = $("#adaptive-status");
  if (inp.room === undefined) {
    ab.replaceChildren(el("span", "warn", "Geen kamertemperatuur. Stel die in bij Instellingen → MQTT; zonder kamertemperatuur kan de slimme regeling niets."));
  } else {
    kv(ab, [
      ["Binnen", inp.room != null ? `${inp.room} °C` : "–"],
      ["doel", a.target_indoor != null ? `${a.target_indoor} °C` : "–"],
      a.recommendation != null && ["advies aanvoer", `${a.recommendation} °C`],
      ["", a.status || (st.adaptive_mode === "Uit" ? "uit" : "–")],
      ["gebouwmodel", m.ready ? `τ ${m.time_constant_h} h, ${m.heat_loss_w_per_k} W/K` : `leert (${m.samples || 0}/${m.samples_needed || 48} uur)`],
    ]);
  }
  const gb = $("#guard-status");
  const level = { 0: "vrij", 1: "zuinig", 2: "uit" }[g.level || 0];
  const parts = [["Nu", level, g.level ? "warn" : null]];
  if (inp.phase_current === undefined) parts.push(["", "geen fasestroom: alleen 'Handmatig zuinig' werkt (stel de stroom in bij Instellingen → MQTT)", "warn"]);
  else parts.push(["fasestroom", inp.phase_current != null ? `${Number(inp.phase_current).toFixed(1)} A` : "–"]);
  kv(gb, parts);
  const w = inp.weather;
  const hints = [];
  hints.push(w ? `Wind nu ${w.wind_speed ?? "–"} km/h.` : "Windcorrectie werkt pas als het weer aan staat (Instellingen → Weer).");
  hints.push(inp.room !== undefined ? `Kamer nu ${inp.room ?? "–"} °C, doel ${st.room_target} °C.` : "Kamercorrectie werkt pas met een kamertemperatuur (Instellingen → MQTT).");
  $("#corr-hint").textContent = hints.join(" ");
}

// ── grafieken ────────────────────────────────────────────────────────────
const PAL = { light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"], dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"] };
const dark = () => getComputedStyle(document.documentElement).colorScheme === "dark";
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
S.range = "24h"; S.charts = [];
let chartTimer = null;

async function loadCharts() {
  clearInterval(chartTimer);
  chartTimer = setInterval(() => { if (!$("#tab-grafieken").classList.contains("hidden")) loadCharts(); }, 120000);
  let h, daily;
  try { [h, daily] = await Promise.all([api("api/history?range=" + S.range), api("api/daily?days=30")]); }
  catch (e) { $("#chart-hint").textContent = "Nog geen geschiedenis: " + errText(e); return; }
  for (const c of S.charts) c.destroy();
  S.charts = [];
  const pal = PAL[dark() ? "dark" : "light"];
  const fmt1 = (u) => (self, v) => (v == null ? "–" : `${v.toLocaleString("nl-NL", { maximumFractionDigits: 1 })} ${u}`);
  const mk = (sel, series, unit) => {
    const box = $(sel);
    const width = Math.max(280, box.clientWidth || 600);
    const used = series.filter(([key]) => (h[key] || []).some((v) => v != null));
    if (!h.t.length || !used.length) { box.replaceChildren(el("p", "hint", "Nog geen gegevens in deze periode.")); return; }
    const opts = {
      width, height: 220,
      cursor: { points: { size: 8 } },
      scales: { x: { time: true } },
      axes: [
        { stroke: css("--muted"), grid: { stroke: css("--line"), width: 1 }, ticks: { stroke: css("--line") },
          values: (u, splits) => splits.map((ts) => new Date(ts * 1000).toLocaleString("nl-NL",
            S.range === "7d" || S.range === "30d" ? { day: "numeric", month: "short" } : { hour: "2-digit", minute: "2-digit" })) },
        { stroke: css("--muted"), grid: { stroke: css("--line"), width: 1 }, ticks: { show: false }, size: 46,
          values: (u, vals) => vals.map((v) => v.toLocaleString("nl-NL") + (unit ? " " + unit : "")) },
      ],
      series: [{ label: "Tijd", value: (u, v) => v == null ? "–" : new Date(v * 1000).toLocaleString("nl-NL", { weekday: "short", hour: "2-digit", minute: "2-digit" }) },
        ...used.map(([key, label], i) => ({ label, stroke: pal[series.findIndex((s2) => s2[0] === key)], width: 2,
          dash: key === "setpoint" ? [6, 4] : undefined, value: fmt1(unit), spanGaps: false, points: { show: false } }))],
      legend: { live: true },
    };
    S.charts.push(new uPlot(opts, [h.t, ...used.map(([key]) => h[key])], box.replaceChildren() || box));
  };
  mk("#ch-temp", [["ret", "Retour"], ["supply", "Aanvoer"], ["room", "Kamer"], ["outdoor", "Buiten"], ["setpoint", "Setpoint"]], "°C");
  mk("#ch-power", [["power_kw", "Elektrisch"], ["heat_kw", "Warmte"]], "kW");
  mk("#ch-cop", [["cop", "COP"]], "");
  drawDaily(daily, pal);
  $("#chart-hint").textContent = "Gegevens per minuut worden 35 dagen bewaard; het dagoverzicht blijft altijd.";
}
document.querySelector("#range").addEventListener("click", (e) => {
  const r = e.target.dataset && e.target.dataset.r;
  if (!r) return;
  S.range = r;
  for (const b of document.querySelectorAll("#range button")) b.setAttribute("aria-pressed", b.dataset.r === r);
  loadCharts();
});
window.addEventListener("resize", () => { clearTimeout(S._rs); S._rs = setTimeout(() => { if (!$("#tab-grafieken").classList.contains("hidden")) loadCharts(); }, 300); });

function drawDaily(rows, pal) {
  const box = $("#ch-daily");
  const table = $("#daily-table");
  rows = (rows || []).filter((r) => r.heat_kwh || r.elec_kwh);
  if (!rows.length) { box.replaceChildren(el("p", "hint", "Nog geen volledige dagen.")); table.replaceChildren(); return; }
  const NS = "http://www.w3.org/2000/svg";
  const W = Math.max(280, box.clientWidth || 600), H = 200, L = 40, B = 22, T = 8;
  const max = Math.max(...rows.map((r) => Math.max(r.heat_kwh || 0, r.elec_kwh || 0)), 1);
  const nice = Math.ceil(max / 5) * 5;
  const y = (v) => T + (H - T - B) * (1 - v / nice);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("width", "100%"); svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Warmte en stroom per dag");
  const add = (tag, a, text) => { const e = document.createElementNS(NS, tag); for (const k in a) e.setAttribute(k, a[k]); if (text != null) e.textContent = text; svg.append(e); return e; };
  for (let v = 0; v <= nice; v += nice / 5) {
    add("line", { x1: L, x2: W, y1: y(v), y2: y(v), stroke: css("--line") });
    add("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end", "font-size": 10, fill: css("--muted") }, v.toLocaleString("nl-NL"));
  }
  const slot = (W - L) / rows.length;
  const bw = Math.max(2, Math.min(14, slot / 2 - 2));
  rows.forEach((r, i) => {
    const x = L + i * slot + slot / 2;
    const tip = `${new Date(r.day).toLocaleDateString("nl-NL", { weekday: "short", day: "numeric", month: "short" })}: warmte ${r.heat_kwh} kWh, stroom ${r.elec_kwh} kWh, COP ${r.cop ?? "–"}`;
    for (const [val, color, dx] of [[r.heat_kwh || 0, pal[1], -bw - 1], [r.elec_kwh || 0, pal[0], 1]]) {
      const hgt = Math.max(0, y(0) - y(val));
      const bar = add("rect", { x: x + dx, y: y(val), width: bw, height: hgt, rx: Math.min(4, bw / 2), fill: color });
      bar.append(Object.assign(document.createElementNS(NS, "title"), { textContent: tip }));
    }
    if (rows.length <= 14 || i % Math.ceil(rows.length / 10) === 0)
      add("text", { x, y: H - 6, "text-anchor": "middle", "font-size": 10, fill: css("--muted") }, new Date(r.day).getDate());
  });
  const legend = el("div", "u-legend");
  legend.innerHTML = `<span style="color:${pal[1]}">■</span> Warmte (kWh) &nbsp; <span style="color:${pal[0]}">■</span> Stroom (kWh)`;
  box.replaceChildren(svg, legend);
  table.replaceChildren(...rows.slice(-7).reverse().map((r) => {
    const rw = el("div", "row");
    rw.append(el("span", "k", new Date(r.day).toLocaleDateString("nl-NL", { weekday: "long", day: "numeric", month: "short" })),
      el("span", "v", `${fmt(r.heat_kwh, "kWh")} warmte · ${fmt(r.elec_kwh, "kWh")} stroom · COP ${fmt(r.cop)} · buiten ${fmt(r.outdoor, "°C")}`));
    return rw;
  }));
}

// ── diagnose ─────────────────────────────────────────────────────────────
function renderInsights() {
  const L = (S.ctl && S.ctl.learning) || {};
  const adv = L.advice || {};
  const fc = L.forecast || {};
  const wa = $("#weather-advice");
  if (!L.located) wa.replaceChildren(el("span", "warn", "Geen locatie: zet bij Instellingen → Weer je locatie, dan komt er een weersverwachting."));
  else if (fc.error && !fc.updated) wa.textContent = "Weersverwachting ophalen mislukt: " + fc.error;
  else {
    wa.replaceChildren();
    wa.append(el("b", null, "Weer: "), adv.status || "–");
    if (fc.min_24h != null) wa.append(` (komende 24 uur ${fc.min_24h} tot ${fc.max_24h} °C)`);
  }
  const box = $("#insights");
  box.replaceChildren(...(L.insights || []).map((i) => {
    const d = el("div", "issue" + (i.priority >= 2 ? " warning" : ""));
    d.append(el("b", null, i.title + ": "), i.text);
    if (i.advice) { d.append(el("br")); d.append("➜ " + i.advice); }
    return d;
  }));
  const cop = L.cop || {}, df = L.defrost || {}, dl = L.delay || {};
  const rows = [
    ["Radiatorvertraging", `${L.delay_min ?? "–"} min` + (dl.status && dl.status !== "geleerd" ? ` (${dl.status})` : dl.status === "geleerd" ? " (geleerd)" : "")],
    ["Zuinigste comfortabele aanvoer nu", cop.best_supply != null ? `${cop.best_supply} °C` : "nog niet bekend"],
    ["Winst per graad lagere aanvoer", cop.gain_per_degree_pct != null ? `±${fmt(cop.gain_per_degree_pct)} %` : "nog niet bekend"],
    ["Verwachte COP bij dit weer", fmt(cop.cop_expected_now)],
    ["Ontdooiingen komende 24 uur", df.expected_24h != null ? `±${fmt(df.expected_24h)} (${df.source || "–"})` : "–"],
    ["Warmteverlies door ontdooien nu", df.penalty_now_pct != null ? `${fmt(df.penalty_now_pct)} %` : "–"],
  ];
  $("#learned").replaceChildren(...rows.map(([k, v]) => { const r = el("div", "row"); r.append(el("span", "k", k), el("span", "v", v)); return r; }));
}

function renderHealth() {
  renderInsights();
  const box = $("#health");
  const issues = S.data["Health Issues"] || [];
  const parts = [];
  const q = S.data["Connection Quality"];
  const head = el("div", "row");
  head.append(el("span", "k", "Verbindingskwaliteit"), el("span", "v", fmt(q, "%")));
  parts.push(head);
  if (!issues.length) parts.push(el("p", "hint", "Geen bijzonderheden."));
  for (const i of issues) {
    const d = el("div", "issue " + (i.level || ""));
    d.append(el("b", null, i.level === "warning" ? "Waarschuwing: " : "Opmerking: "), i.message || String(i));
    parts.push(d);
  }
  const faults = S.data["Active Faults"] || [];
  for (const f of faults) { const d = el("div", "issue warning"); d.append(el("b", null, "Storing: "), String(f)); parts.push(d); }
  box.replaceChildren(...parts);
}
function md(text) {
  const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/_(.+?)_/g, "<i>$1</i>");
  let html = "", list = false, table = false;
  const close = () => { if (list) html += "</ul>"; if (table) html += "</table>"; list = table = false; };
  for (const line of String(text || "").split("\n")) {
    if (/^\|/.test(line)) {
      if (/^\|[-| :]+\|$/.test(line)) continue;
      const cells = line.split("|").slice(1, -1).map((c) => c.trim());
      if (!table) { close(); html += "<table>"; table = true; }
      if (cells.every((c) => !c)) continue;
      html += "<tr>" + cells.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>";
      continue;
    }
    if (/^- /.test(line)) { if (!list) { close(); html += "<ul>"; list = true; } html += `<li>${inline(line.slice(2))}</li>`; continue; }
    close();
    if (/^### /.test(line)) html += `<h4>${inline(line.slice(4))}</h4>`;
    else if (/^## /.test(line)) html += `<h3>${inline(line.slice(3))}</h3>`;
    else if (line.trim()) html += `<p>${inline(line)}</p>`;
  }
  close();
  return html;
}
async function loadReport() {
  try {
    const r = await api("api/report");
    const rep = r.last_report || {};
    $("#report").innerHTML = rep.markdown ? md(rep.markdown) : "<p class='hint'>Nog geen rapport. Klik op 'Rapport maken' voor een rapport over de afgelopen 7 dagen.</p>";
  } catch (e) { $("#report").textContent = errText(e); }
}
$("#report-make").addEventListener("click", async () => {
  flash("#report-msg", "Bezig…", true);
  try { const r = await post("api/report", {}); $("#report").innerHTML = md(r.markdown); flash("#report-msg", "Rapport gemaakt.", true); }
  catch (e) { flash("#report-msg", errText(e), false); }
});

// ── logboek ──────────────────────────────────────────────────────────────
const LOG_NL = { DEBUG: "debug", INFO: "info", WARNING: "waarschuwing", ERROR: "fout", CRITICAL: "fout" };
const tstr = (t) => new Date(t * 1000).toLocaleString("nl-NL", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
async function loadLog() {
  let level = "WARNING";
  try { level = localStorage.getItem("logLevel") || level; } catch (e) { /* geen opslag */ }
  $("#log-level").value = level;
  try {
    const r = await api("api/log?level=" + level);
    const c = r.counts || {};
    const cnt = $("#log-count");
    cnt.textContent = c.ERROR ? `${c.ERROR} fout${c.ERROR === 1 ? "" : "en"}` : c.WARNING ? `${c.WARNING} waarschuwing${c.WARNING === 1 ? "" : "en"}` : "geen fouten";
    cnt.className = "chip" + (c.ERROR ? " bad" : c.WARNING ? " warn" : "");
    const box = $("#log");
    const items = (r.entries || []).slice().reverse();
    if (!items.length) { box.replaceChildren(el("p", "hint", level === "INFO" ? "Nog geen meldingen." : "Geen waarschuwingen of fouten. 👍")); return; }
    box.replaceChildren(...items.map((i) => {
      const lv = i.level === "CRITICAL" ? "ERROR" : i.level;
      const d = el("div", "log-item " + lv.toLowerCase());
      const head = el("div", "log-head");
      head.append(el("span", "log-lv", LOG_NL[i.level] || i.level), el("span", "log-t", tstr(i.time)), el("span", "log-src", i.name));
      if (i.count > 1) head.append(el("span", "log-rep", `${i.count}× · eerst ${tstr(i.first)}`));
      d.append(head, el("div", "log-msg", i.msg));
      return d;
    }));
  } catch (e) { $("#log").textContent = errText(e); }
}
$("#log-level").addEventListener("change", (e) => { try { localStorage.setItem("logLevel", e.target.value); } catch (x) { /* */ } loadLog(); });
$("#log-refresh").addEventListener("click", loadLog);
$("#log-clear").addEventListener("click", async () => { try { await post("api/log/clear", {}); } catch (e) { /* */ } loadLog(); });
setInterval(() => { if (!document.hidden && !$("#tab-diagnose").classList.contains("hidden")) loadLog(); }, 15000);

// ── instellingen: weer en MQTT ───────────────────────────────────────────
function renderInputState() {
  const inp = (S.ctl && S.ctl.inputs) || {};
  const w = inp.weather;
  $("#weather-state").textContent = !w ? "" : w.error ? `Weer ophalen mislukt: ${w.error}` :
    `Nu ${w.temperature ?? "–"} °C, wind ${w.wind_speed ?? "–"} km/h, bewolking ${w.cloud_coverage ?? "–"} %; komende 24 uur ${w.min_24h ?? "–"} tot ${w.max_24h ?? "–"} °C. Zon ${inp.sun_elevation ?? "–"}° boven de horizon.`;
  const m = inp.mqtt;
  $("#mqtt-state").textContent = !m ? "" : m.connected ? `Verbonden. De pomp staat op ${m.base_topic}/state.` : `Niet verbonden${m.error ? ": " + m.error : ""}.`;
  for (const n of document.querySelectorAll("#mqtt-inputs .now")) {
    const v = inp[n.dataset.k];
    n.textContent = v === undefined ? "" : `nu: ${v ?? "–"}`;
  }
}
let mqttInputsBuilt = false;
async function loadExtraConfig(cfg) {
  const wf = $("#weather-form");
  wf.elements.weather_enabled.checked = !!cfg.weather_enabled;
  wf.elements.latitude.value = cfg.latitude ?? "";
  wf.elements.longitude.value = cfg.longitude ?? "";
  const mf = $("#mqtt-form");
  const m = cfg.mqtt || {};
  for (const k of ["host", "port", "username", "base_topic"]) mf.elements[k].value = m[k] ?? (k === "port" ? 1883 : "");
  mf.elements.discovery.checked = m.discovery !== false;
  if (!mqttInputsBuilt) {
    const box = $("#mqtt-inputs");
    for (const [key, info] of Object.entries(cfg.mqtt_inputs || {})) {
      const row = el("div", "input-row");
      const l1 = el("label", null, `${info.label} (${info.unit})`);
      const t = el("input"); t.name = `in_${key}_topic`; t.placeholder = "topic"; l1.append(t);
      const l2 = el("label", null, "JSON-sleutel");
      const k = el("input"); k.name = `in_${key}_key`; k.placeholder = "(geen)"; l2.append(k);
      const now = el("span", "now"); now.dataset.k = key === "room_setpoint" ? "room_setpoint" : key;
      row.append(l1, l2, now);
      box.append(row);
    }
    mqttInputsBuilt = true;
  }
  for (const [key, conf] of Object.entries(m.inputs || {})) {
    if (mf.elements[`in_${key}_topic`]) mf.elements[`in_${key}_topic`].value = conf.topic || "";
    if (mf.elements[`in_${key}_key`]) mf.elements[`in_${key}_key`].value = conf.key || "";
  }
  renderInputState();
}
$("#weather-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements;
  try {
    await post("api/config", { weather_enabled: f.weather_enabled.checked, latitude: f.latitude.value.replace(",", "."), longitude: f.longitude.value.replace(",", ".") });
    flash("#weather-msg", "Opgeslagen. De webapp start opnieuw met het weer.", true);
  } catch (err) { flash("#weather-msg", errText(err), false); }
});
$("#geo").addEventListener("click", () => {
  if (!navigator.geolocation) { flash("#weather-msg", "Je browser geeft geen locatie.", false); return; }
  navigator.geolocation.getCurrentPosition(
    (p) => { const f = $("#weather-form").elements; f.latitude.value = p.coords.latitude.toFixed(3); f.longitude.value = p.coords.longitude.toFixed(3); f.weather_enabled.checked = true; },
    () => flash("#weather-msg", "Locatie niet beschikbaar (op een http-adres staat de browser dat vaak niet toe). Vul hem zelf in.", false));
});
$("#mqtt-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target.elements;
  const inputs = {};
  for (const inp of e.target.querySelectorAll("#mqtt-inputs input")) {
    const [, key, part] = inp.name.match(/^in_(.+)_(topic|key)$/);
    (inputs[key] ||= {})[part] = inp.value.trim();
  }
  const mqtt = { host: f.host.value.trim(), port: Number(f.port.value) || 1883, username: f.username.value.trim(),
    password: f.password.value, base_topic: f.base_topic.value.trim() || "warmtepomp", discovery: f.discovery.checked, inputs };
  try { await post("api/config", { mqtt }); f.password.value = ""; flash("#mqtt-msg", "Opgeslagen. De webapp start opnieuw met MQTT.", true); }
  catch (err) { flash("#mqtt-msg", errText(err), false); }
});

// ── tabbladen ────────────────────────────────────────────────────────────
function showTab(name) {
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", b.dataset.tab === name);
  for (const p of document.querySelectorAll("main > .panel")) p.classList.toggle("hidden", p.id !== "tab-" + name);
  try { localStorage.setItem("tab", name); } catch (e) { /* geen opslag */ }
  if (name === "instellingen") loadConfig();
  if (name === "grafieken") loadCharts();
  if (name === "diagnose") { renderControls(); loadReport(); loadLog(); }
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
  loadExtraConfig(cfg);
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
  $("#ver-top").textContent = "v" + sess.version;
  if (!sess.logged_in) { showLogin(); return; }
  let tab = "overzicht";
  try { tab = localStorage.getItem("tab") || tab; } catch (e) { /* geen opslag */ }
  if (!sess.configured) tab = "instellingen";
  showTab(tab);
  connect();
}
start();
