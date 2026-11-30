"use strict";

const $ = (id) => document.getElementById(id);
const ROLE_RANK = { viewer: 1, analyst: 2, admin: 3 };
const ROUTE_COLORS = { north: "#4da3ff", center: "#43d9a3", south: "#f7b955" };
const ROUTE_NAMES = { north: "North corridor", center: "Center corridor", south: "South corridor" };

let session = null;
try { session = JSON.parse(localStorage.getItem("uta_session")); } catch { session = null; }
if (!session?.token) window.location = "/";

const role = session?.role || "";
const canControl = (ROLE_RANK[role] || 0) >= ROLE_RANK.analyst;

function hasRole(min) { return (ROLE_RANK[role] || 0) >= (ROLE_RANK[min] || 99); }

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  headers["Authorization"] = `Bearer ${session.token}`;
  if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401 || res.status === 4401) { window.location = "/"; throw new Error("unauthenticated"); }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    throw new Error(d.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* ---------------- Geometry helpers (mirror backend/roadmap.py) ---------------- */

let MAP = null;
const SVG_NS = "http://www.w3.org/2000/svg";
const nodePos = (n) => MAP.nodes[n];
const edgeNodes = (id) => MAP.edges.find((e) => e.id === id);

function pointAt(edgeId, t) {
  const e = edgeNodes(edgeId);
  const [x1, y1] = nodePos(e.from);
  const [x2, y2] = nodePos(e.to);
  t = Math.max(0, Math.min(1, t));
  return [x1 + (x2 - x1) * t, y1 + (y2 - y1) * t];
}

/* ---------------- Static map drawing ---------------- */

function drawBaseMap() {
  const svg = $("roadmap");
  svg.innerHTML = "";

  const defs = document.createElementNS(SVG_NS, "defs");
  defs.innerHTML = `<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#4a5b78"/></marker>`;
  svg.appendChild(defs);

  // roads
  for (const e of MAP.edges) {
    const [x1, y1] = nodePos(e.from);
    const [x2, y2] = nodePos(e.to);
    const road = document.createElementNS(SVG_NS, "line");
    road.setAttribute("x1", x1); road.setAttribute("y1", y1);
    road.setAttribute("x2", x2); road.setAttribute("y2", y2);
    road.setAttribute("stroke", "#22304a");
    road.setAttribute("stroke-width", "16");
    road.setAttribute("stroke-linecap", "round");
    svg.appendChild(road);

    const dash = document.createElementNS(SVG_NS, "line");
    dash.setAttribute("x1", x1); dash.setAttribute("y1", y1);
    dash.setAttribute("x2", x2); dash.setAttribute("y2", y2);
    dash.setAttribute("stroke", "#56678a");
    dash.setAttribute("stroke-width", "1.5");
    dash.setAttribute("stroke-dasharray", "8 8");
    svg.appendChild(dash);

    // primary-route highlight layer (updated per snapshot)
    const hi = document.createElementNS(SVG_NS, "line");
    hi.setAttribute("x1", x1); hi.setAttribute("y1", y1);
    hi.setAttribute("x2", x2); hi.setAttribute("y2", y2);
    hi.setAttribute("stroke", "#4da3ff");
    hi.setAttribute("stroke-width", "16");
    hi.setAttribute("stroke-linecap", "round");
    hi.setAttribute("opacity", "0");
    hi.classList.add("route-hi");
    hi.dataset.edge = e.id;
    svg.appendChild(hi);
  }

  // nodes
  for (const [name, [x, y]] of Object.entries(MAP.nodes)) {
    const c = document.createElementNS(SVG_NS, "circle");
    c.setAttribute("cx", x); c.setAttribute("cy", y); c.setAttribute("r", "4");
    c.setAttribute("fill", "#56678a");
    svg.appendChild(c);
    const label = document.createElementNS(SVG_NS, "text");
    label.setAttribute("x", x); label.setAttribute("y", y - 12);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("fill", "#8fa1bf");
    label.setAttribute("font-size", "11");
    label.textContent = name;
    svg.appendChild(label);
  }

  // entry gate (IR break-beam marker)
  const [ax, ay] = nodePos("A");
  const gate = document.createElementNS(SVG_NS, "rect");
  gate.setAttribute("x", ax - 16); gate.setAttribute("y", ay - 24);
  gate.setAttribute("width", "32"); gate.setAttribute("height", "48");
  gate.setAttribute("rx", "4");
  gate.setAttribute("fill", "none");
  gate.setAttribute("stroke", "#f7b955");
  gate.setAttribute("stroke-width", "2");
  gate.setAttribute("stroke-dasharray", "5 4");
  svg.appendChild(gate);
  const gateLabel = document.createElementNS(SVG_NS, "text");
  gateLabel.setAttribute("x", ax); gateLabel.setAttribute("y", ay + 40);
  gateLabel.setAttribute("text-anchor", "middle");
  gateLabel.setAttribute("fill", "#f7b955");
  gateLabel.setAttribute("font-size", "10");
  gateLabel.textContent = "IR gate";
  svg.appendChild(gateLabel);

  // signal lamps + stop lines
  for (const [sid, cfg] of Object.entries(MAP.signals)) {
    const [x, y] = pointAt(cfg.edge, 0.12);
    const [ex, ey] = nodePos(edgeNodes(cfg.edge).from);
    const [fx, fy] = nodePos(edgeNodes(cfg.edge).to);
    const nx = -(fy - ey), ny = fx - ex; // perpendicular
    const norm = Math.hypot(nx, ny) || 1;
    const lx = x + (nx / norm) * 22;
    const ly = y + (ny / norm) * 22;

    const stop = document.createElementNS(SVG_NS, "line");
    const [sx, sy] = pointAt(cfg.edge, 0.1);
    stop.setAttribute("x1", sx - (nx / norm) * 8);
    stop.setAttribute("y1", sy - (ny / norm) * 8);
    stop.setAttribute("x2", sx + (nx / norm) * 8);
    stop.setAttribute("y2", sy + (ny / norm) * 8);
    stop.setAttribute("stroke", "#e7edf7");
    stop.setAttribute("stroke-width", "3");
    svg.appendChild(stop);

    const housing = document.createElementNS(SVG_NS, "rect");
    housing.setAttribute("x", lx - 11); housing.setAttribute("y", ly - 15);
    housing.setAttribute("width", "22"); housing.setAttribute("height", "30");
    housing.setAttribute("rx", "5");
    housing.setAttribute("fill", "#0e1420");
    housing.setAttribute("stroke", "#26344f");
    svg.appendChild(housing);

    const lamp = document.createElementNS(SVG_NS, "circle");
    lamp.setAttribute("cx", lx); lamp.setAttribute("cy", ly - 4);
    lamp.setAttribute("r", "6");
    lamp.setAttribute("fill", "#56678a");
    lamp.id = `lamp-${sid}`;
    svg.appendChild(lamp);

    const timer = document.createElementNS(SVG_NS, "text");
    timer.setAttribute("x", lx); timer.setAttribute("y", ly + 11);
    timer.setAttribute("text-anchor", "middle");
    timer.setAttribute("fill", "#8fa1bf");
    timer.setAttribute("font-size", "9");
    timer.id = `lamp-t-${sid}`;
    svg.appendChild(timer);

    const name = document.createElementNS(SVG_NS, "text");
    name.setAttribute("x", lx); name.setAttribute("y", ly - 22);
    name.setAttribute("text-anchor", "middle");
    name.setAttribute("fill", "#8fa1bf");
    name.setAttribute("font-size", "9");
    name.textContent = cfg.label;
    svg.appendChild(name);
  }

  // vehicle layer on top
  const vlayer = document.createElementNS(SVG_NS, "g");
  vlayer.id = "vehicles";
  svg.appendChild(vlayer);
}

/* ---------------- Live rendering ---------------- */

const vehicleEls = new Map();
const draggingDial = new Set(); // signal ids the user is currently dragging

function renderSnapshot(s) {
  // signal lamps
  for (const [sid, sig] of Object.entries(s.signals)) {
    const lamp = $(`lamp-${sid}`);
    const timer = $(`lamp-t-${sid}`);
    if (lamp) {
      const color = sig.state === "green" ? "#43d9a3" : sig.state === "yellow" ? "#f7b955" : "#f07178";
      lamp.setAttribute("fill", color);
      lamp.setAttribute("opacity", "1");
    }
    if (timer) timer.textContent = `${Math.ceil(sig.secs_left)}s`;

    const left = $(`sig-left-${sid}`);
    if (left) left.textContent = `${sig.state} · ${Math.ceil(sig.secs_left)}s`;
    const chip = $(`sig-chip-${sid}`);
    if (chip) chip.className = `sig-chip ${sig.state}`;
    const slider = $(`dial-${sid}`);
    if (slider && !draggingDial.has(sid)) slider.value = sig.green;
    const dval = $(`dial-val-${sid}`);
    if (dval && !draggingDial.has(sid)) dval.textContent = `${sig.green}s`;
  }

  // primary-route highlight
  const primaryEdges = new Set(s.map.routes[s.routes.primary] || []);
  document.querySelectorAll(".route-hi").forEach((el) => {
    const on = primaryEdges.has(el.dataset.edge);
    el.setAttribute("opacity", on ? "0.35" : "0");
    el.setAttribute("stroke", ROUTE_COLORS[s.routes.primary] || "#4da3ff");
  });

  // vehicles
  const layer = $("vehicles");
  const seen = new Set();
  for (const v of s.vehicles) {
    seen.add(v.id);
    let el = vehicleEls.get(v.id);
    if (!el) {
      el = document.createElementNS(SVG_NS, "circle");
      el.setAttribute("r", "7");
      el.setAttribute("stroke", "#0e1420");
      el.setAttribute("stroke-width", "2");
      el.classList.add("vehicle");
      vehicleEls.set(v.id, el);
      layer.appendChild(el);
    }
    const [x, y] = pointAt(v.edge, v.t);
    el.setAttribute("cx", x);
    el.setAttribute("cy", y);
    el.setAttribute("fill", ROUTE_COLORS[v.route] || "#4da3ff");
    el.setAttribute("stroke", v.waiting ? "#f07178" : "#0e1420");
    el.setAttribute("opacity", v.waiting ? "0.75" : "1");
    const title = el.querySelector("title") || document.createElementNS(SVG_NS, "title");
    title.textContent = `${v.id} · ${v.route}${v.waiting ? " · waiting at red" : ""}`;
    if (!title.parentNode) el.appendChild(title);
  }
  for (const [id, el] of vehicleEls) {
    if (!seen.has(id)) { el.remove(); vehicleEls.delete(id); }
  }

  // route card
  const list = $("route-card");
  if (!list.dataset.built) {
    list.innerHTML = Object.keys(s.map.routes).map((r) => `
      <div class="route-row" id="route-row-${r}">
        <span class="route-swatch" style="background:${ROUTE_COLORS[r]}"></span>
        <span class="route-name">${ROUTE_NAMES[r] || r}</span>
        <span class="route-eta" id="route-eta-${r}">–</span>
        <span class="route-tag" id="route-tag-${r}"></span>
        <button class="btn-ghost" data-route="${r}" ${canControl ? "" : "disabled title='requires analyst role'"}>Use</button>
      </div>`).join("");
    list.dataset.built = "1";
    list.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-route]");
      if (!btn || !canControl) return;
      try {
        await api("/api/live/route", { method: "POST", body: JSON.stringify({ route: btn.dataset.route }) });
      } catch (err) { showErr(err.message); }
    });
  }
  for (const r of Object.keys(s.map.routes)) {
    const eta = $(`route-eta-${r}`);
    if (eta) eta.textContent = `${s.routes.etas[r] ?? "–"} s`;
    const tag = $(`route-tag-${r}`);
    if (tag) {
      const primary = s.routes.primary === r;
      tag.textContent = primary ? "PRIMARY" : "";
      tag.className = `route-tag ${primary ? "primary" : ""}`;
    }
    const row = $(`route-row-${r}`);
    if (row) row.classList.toggle("is-primary", s.routes.primary === r);
  }
  $("route-primary-sub").textContent = `primary: ${ROUTE_NAMES[s.routes.primary] || s.routes.primary}`;

  // sensors
  const sens = s.sensors;
  $("s-ir").textContent = sens.ir_total;
  $("s-queue").textContent = sens.queue;
  $("s-stop").textContent = sens.stopbar ? "occupied" : "clear";
  $("s-temp").textContent = `${sens.temp_c} °C`;
  $("s-active").textContent = s.stats.active;
  $("s-done").textContent = s.stats.completed;
  $("sensor-source").textContent = sens.device_connected ? `kit: ${sens.device_id || "connected"}` : "simulator mode";
  const pill = $("device-pill");
  pill.textContent = sens.device_connected ? "KIT LIVE" : "SIMULATED";
  pill.className = `badge ${sens.device_connected ? "kit-live" : "kit-sim"}`;
}

function showErr(msg) {
  const el = $("map-error");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 5000);
}

/* ---------------- Signal dials (analyst) ---------------- */

function buildDials() {
  const wrap = $("signal-dials");
  wrap.innerHTML = Object.entries(MAP.signals).map(([sid, cfg]) => `
    <div class="dial-row">
      <div class="dial-head">
        <span class="sig-chip green" id="sig-chip-${sid}"></span>
        <span class="dial-label">${esc(cfg.label)}</span>
        <span class="dial-left muted" id="sig-left-${sid}">–</span>
      </div>
      <input type="range" id="dial-${sid}" min="5" max="45" step="1" value="12"
             data-signal="${sid}" ${canControl ? "" : "disabled"} />
      <div class="dial-scale"><span>5s</span><span id="dial-val-${sid}">12s</span><span>45s</span></div>
    </div>`).join("");

  if (!canControl) {
    wrap.classList.add("locked");
    wrap.dataset.lockNote = "LOCKED — analyst role required";
    return;
  }

  wrap.addEventListener("input", (e) => {
    if (!e.target.matches("input[type=range]")) return;
    draggingDial.add(e.target.dataset.signal);
    $(`dial-val-${e.target.dataset.signal}`).textContent = `${e.target.value}s`;
  });
  wrap.addEventListener("change", async (e) => {
    if (!e.target.matches("input[type=range]")) return;
    const sid = e.target.dataset.signal;
    try {
      await api("/api/live/signal", {
        method: "POST",
        body: JSON.stringify({ signal_id: sid, green_secs: Number(e.target.value) }),
      });
    } catch (err) {
      showErr(err.message);
    } finally {
      draggingDial.delete(sid);
    }
  });
}

/* ---------------- WebSocket ---------------- */

let ws = null;
let reconnectTimer = null;

function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/live?token=${encodeURIComponent(session.token)}`);

  ws.onopen = () => {
    $("ws-dot").className = "dot ok";
    $("ws-status").textContent = "live · 10 Hz";
  };
  ws.onmessage = (ev) => {
    try { renderSnapshot(JSON.parse(ev.data)); } catch { /* skip bad frame */ }
  };
  ws.onclose = (ev) => {
    $("ws-dot").className = "dot err";
    $("ws-status").textContent = ev.code === 4401 ? "unauthorized — sign in again" : "reconnecting…";
    if (ev.code === 4401) { setTimeout(() => (window.location = "/"), 1200); return; }
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectWS, 2000);
  };
  ws.onerror = () => ws.close();
}

/* ---------------- Boot ---------------- */

async function boot() {
  try {
    const me = await api("/api/auth/me");
    session = { ...session, role: me.role, username: me.username };
    localStorage.setItem("uta_session", JSON.stringify(session));
  } catch { return; }

  const badge = $("user-badge");
  badge.textContent = `${session.username} · ${session.role}`;
  badge.dataset.role = session.role;

  // apply role gates (locks) like the dashboard
  document.querySelectorAll("[data-min-role]").forEach((el) => {
    if (!hasRole(el.dataset.minRole)) {
      el.classList.add("locked");
      el.dataset.lockNote = `LOCKED — ${el.dataset.minRole} role required (you are ${session.role})`;
    }
  });

  try {
    const init = await api("/api/live/state");
    MAP = init.map;
    drawBaseMap();
    buildDials();
    renderSnapshot(init);
  } catch (err) {
    showErr(err.message);
    return;
  }
  connectWS();
}

$("logout-btn").addEventListener("click", () => {
  localStorage.removeItem("uta_session");
  window.location = "/";
});

boot();
