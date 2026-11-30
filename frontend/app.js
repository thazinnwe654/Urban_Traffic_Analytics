"use strict";

const COLORS = { rf: "#4da3ff", base: "#f7b955", accent2: "#43d9a3", grid: "#26344f", text: "#8fa1bf" };

const $ = (id) => document.getElementById(id);

/* ---------------- Session & roles ---------------- */

const ROLE_RANK = { viewer: 1, analyst: 2, admin: 3 };
const SESSION_KEY = "uta_session";
let SESSION = null;

function loadSession() {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY)); } catch { return null; }
}
function saveSession(s) { localStorage.setItem(SESSION_KEY, JSON.stringify(s)); }
function clearSession() { localStorage.removeItem(SESSION_KEY); }

function hasRole(min) {
  return !!SESSION && (ROLE_RANK[SESSION.role] || 0) >= (ROLE_RANK[min] || 99);
}

function showLogin(msg) {
  document.body.classList.remove("authed");
  if (msg) $("login-error").textContent = msg;
}

function applyGates() {
  document.querySelectorAll("[data-min-role]").forEach((el) => {
    const min = el.dataset.minRole;
    if (hasRole(min)) {
      el.classList.remove("locked");
      el.removeAttribute("data-lock-note");
    } else {
      el.classList.add("locked");
      el.dataset.lockNote = `LOCKED — ${min} role required (you are ${SESSION?.role || "guest"})`;
    }
  });
}

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (SESSION?.token) headers["Authorization"] = `Bearer ${SESSION.token}`;
  if (opts.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(path, { ...opts, headers });
  if (res.status === 401) {
    showLogin("Session expired — please sign in again.");
    throw new Error("Not authenticated");
  }
  if (res.status === 403) {
    const d = await res.json().catch(() => ({}));
    throw new Error(d.detail || "Forbidden for your role");
  }
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    throw new Error(d.detail || `${path} → HTTP ${res.status}`);
  }
  return res.json();
}

function fmt(n, digits = 2) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "–";
  return Number(n).toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

function fmtInt(n) {
  if (n === null || n === undefined) return "–";
  return Number(n).toLocaleString();
}

/* ---------------- SVG chart helpers ---------------- */

function svgEl(w, h) {
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet" role="img">`;
}

function niceMax(v) {
  if (v <= 0) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(v)));
  const unit = v / pow;
  const nice = unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10;
  return nice * pow;
}

// Grouped bar chart. data = { categories: [], series: [{name, color, values: []}] }
function groupedBar(el, data, opts = {}) {
  if (!data.categories.length) { el.innerHTML = `<div class="empty">No data</div>`; return; }
  const W = 560, H = 260, padL = 54, padR = 12, padT = 14, padB = 52;
  const iw = W - padL - padR, ih = H - padT - padB;
  const allVals = data.series.flatMap((s) => s.values);
  const max = niceMax(Math.max(...allVals) * 1.1);
  const nC = data.categories.length, nS = data.series.length;
  const groupW = iw / nC;
  const barW = Math.min(34, (groupW * 0.66) / nS);

  let s = svgEl(W, H);
  // gridlines + y labels
  for (let i = 0; i <= 4; i++) {
    const y = padT + ih - (ih * i) / 4;
    const val = (max * i) / 4;
    s += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${COLORS.grid}" stroke-width="1"/>`;
    s += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="${COLORS.text}" font-size="10">${opts.yFmt ? opts.yFmt(val) : fmt(val, val < 10 ? 1 : 0)}</text>`;
  }
  data.categories.forEach((cat, ci) => {
    const gx = padL + ci * groupW + groupW / 2;
    data.series.forEach((ser, si) => {
      const v = ser.values[ci];
      if (v === null || v === undefined) return;
      const bh = (v / max) * ih;
      const x = gx - (nS * barW) / 2 + si * barW;
      const y = padT + ih - bh;
      s += `<rect x="${x}" y="${y}" width="${barW - 3}" height="${Math.max(bh, 1)}" rx="3" fill="${ser.color}"><title>${ser.name}: ${opts.yFmt ? opts.yFmt(v) : fmt(v)}</title></rect>`;
      s += `<text x="${x + (barW - 3) / 2}" y="${y - 4}" text-anchor="middle" fill="${COLORS.text}" font-size="9">${opts.yFmt ? opts.yFmt(v) : fmt(v, 1)}</text>`;
    });
    s += `<text x="${gx}" y="${padT + ih + 16}" text-anchor="middle" fill="${COLORS.text}" font-size="11">${cat}</text>`;
    if (data.categories2 && data.categories2[ci]) {
      s += `<text x="${gx}" y="${padT + ih + 30}" text-anchor="middle" fill="${COLORS.text}" font-size="9" opacity="0.7">${data.categories2[ci]}</text>`;
    }
  });
  s += `</svg>`;

  const legend = `<div class="legend">${data.series
    .map((ser) => `<span><i style="background:${ser.color}"></i>${ser.name}</span>`)
    .join("")}</div>`;
  el.innerHTML = s + legend;
}

// Multi-line chart. data = { labels: [], series: [{name, color, values: []}] }
function lineChart(el, data, opts = {}) {
  if (!data.labels.length) { el.innerHTML = `<div class="empty">No data</div>`; return; }
  const W = 560, H = 260, padL = 54, padR = 12, padT = 14, padB = 46;
  const iw = W - padL - padR, ih = H - padT - padB;
  const allVals = data.series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined);
  if (!allVals.length) { el.innerHTML = `<div class="empty">No data</div>`; return; }
  const min = opts.zeroBase ? 0 : Math.min(...allVals) * 0.95;
  const max = Math.max(...allVals) * 1.05;
  const span = max - min || 1;
  const n = data.labels.length;
  const xAt = (i) => padL + (n === 1 ? iw / 2 : (iw * i) / (n - 1));
  const yAt = (v) => padT + ih - ((v - min) / span) * ih;

  let s = svgEl(W, H);
  for (let i = 0; i <= 4; i++) {
    const y = padT + (ih * i) / 4;
    const val = max - (span * i) / 4;
    s += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="${COLORS.grid}" stroke-width="1"/>`;
    s += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="${COLORS.text}" font-size="10">${fmt(val, 1)}</text>`;
  }
  const tickIdx = [];
  const nTicks = Math.min(6, n);
  for (let t = 0; t < nTicks; t++) tickIdx.push(Math.round((t * (n - 1)) / Math.max(nTicks - 1, 1)));
  tickIdx.forEach((i) => {
    s += `<text x="${xAt(i)}" y="${padT + ih + 16}" text-anchor="middle" fill="${COLORS.text}" font-size="10">${data.labels[i]}</text>`;
  });
  data.series.forEach((ser) => {
    const pts = ser.values
      .map((v, i) => (v === null || v === undefined ? null : `${xAt(i)},${yAt(v)}`))
      .filter(Boolean)
      .join(" ");
    s += `<polyline points="${pts}" fill="none" stroke="${ser.color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
    if (ser.values.length <= 60) {
      ser.values.forEach((v, i) => {
        if (v === null || v === undefined) return;
        s += `<circle cx="${xAt(i)}" cy="${yAt(v)}" r="2.5" fill="${ser.color}"><title>${data.labels[i]}: ${fmt(v)}</title></circle>`;
      });
    }
  });
  s += `</svg>`;
  const legend = `<div class="legend">${data.series
    .map((ser) => `<span><i style="background:${ser.color}"></i>${ser.name}</span>`)
    .join("")}</div>`;
  el.innerHTML = s + legend;
}

function table(el, headers, rows, numericFrom = 1) {
  const head = headers.map((h, i) => `<th class="${i >= numericFrom ? "num" : ""}">${h}</th>`).join("");
  const body = rows
    .map((r) => `<tr>${r.map((c, i) => `<td class="${i >= numericFrom ? "num" : ""}">${c}</td>`).join("")}</tr>`)
    .join("");
  el.innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

/* ---------------- Renderers ---------------- */

async function loadHealth() {
  try {
    const h = await api("/api/health");
    $("health-dot").className = `dot ${h.report_available ? "ok" : "err"}`;
    $("health-dot").title = h.report_available ? "API OK · report ready" : "API OK · run pipeline to generate report";
    return h;
  } catch {
    $("health-dot").className = "dot err";
    $("health-dot").title = "API unreachable";
    throw new Error("Backend unreachable — is uvicorn running?");
  }
}

function renderKpis(report, scalabilityItems = []) {
  const rf = report.model_performance?.random_forest || {};
  const base = report.model_performance?.persistence_baseline || {};
  const gold = report.gold_summary || {};
  const ing = report.ingestion_results || {};
  const scal = scalabilityItems || [];

  $("dataset-badge").textContent = report.dataset || "–";
  $("report-time").textContent = report.timestamp ? `report: ${report.timestamp}` : "";
  $("kpi-rf-mae").textContent = fmt(rf.test_mae);
  $("kpi-base-mae").textContent = fmt(base.mae);
  $("kpi-r2").textContent = fmt(rf.test_r2);

  const diff = base.mae && rf.test_mae ? rf.test_mae - base.mae : null;
  const hint = $("kpi-rf-mae-hint");
  if (diff !== null && diff < 0) {
    hint.textContent = `${fmt(Math.abs(diff))} better than baseline`;
    hint.className = "kpi-hint good";
  } else if (diff !== null) {
    hint.textContent = `${fmt(diff)} worse than baseline`;
    hint.className = "kpi-hint bad";
  }
  const r2hint = $("kpi-r2-hint");
  r2hint.textContent = rf.val_r2 !== undefined ? `val R² ${fmt(rf.val_r2)}` : "";
  r2hint.className = "kpi-hint";

  $("kpi-records").textContent = fmtInt(gold.train_records ? gold.train_records + gold.val_records + gold.test_records : null);
  $("kpi-records-hint").textContent = gold.train_records ? `train ${fmtInt(gold.train_records)} · val ${fmtInt(gold.val_records)} · test ${fmtInt(gold.test_records)}` : "";

  if (scal.length) {
    $("kpi-throughput").textContent = fmtInt(Math.max(...scal.map((s) => s.throughput_records_per_second || 0)));
  } else if (!hasRole("analyst")) {
    $("kpi-throughput").parentElement.querySelector(".kpi-hint").textContent = "requires analyst";
  }
  if (ing.p95_ingestion_latency_seconds !== undefined) {
    $("kpi-p95").textContent = fmt(ing.p95_ingestion_latency_seconds);
  }
}

function renderAccuracy(report) {
  const rf = report.model_performance?.random_forest || {};
  const base = report.model_performance?.persistence_baseline || {};
  groupedBar($("chart-accuracy"), {
    categories: ["Train MAE", "Validation MAE", "Test MAE", "Test R² ×10"],
    series: [
      { name: "Random Forest", color: COLORS.rf, values: [rf.train_mae, rf.val_mae, rf.test_mae, rf.test_r2 ? rf.test_r2 * 10 : null] },
      { name: "Persistence baseline", color: COLORS.base, values: [null, null, base.mae, base.r2 ? base.r2 * 10 : null] },
    ],
  });
}

function renderScalability(items) {
  groupedBar($("chart-scalability"), {
    categories: items.map((r) => `${r.data_size} (${fmtInt(r.total_records)})`),
    series: [
      { name: "Processing time (s)", color: COLORS.rf, values: items.map((r) => r.processing_time_seconds) },
      { name: "Throughput (÷100 rec/s)", color: COLORS.accent2, values: items.map((r) => (r.throughput_records_per_second || 0) / 100) },
    ],
  });
}

function renderCompute(items) {
  groupedBar($("chart-compute"), {
    categories: items.map((r) => r.compute_config),
    categories2: items.map((r) => `${r.num_trees} trees · ${r.executor_memory}`),
    series: [
      { name: "Training time (s)", color: COLORS.rf, values: items.map((r) => r.processing_time_seconds) },
      { name: "Val MAE", color: COLORS.base, values: items.map((r) => r.val_mae) },
    ],
  });
}

async function renderTimeseries(sensorId) {
  const data = await api(`/api/viewer/timeseries?limit=400${sensorId ? `&sensor_id=${encodeURIComponent(sensorId)}` : ""}`);
  const sel = $("sensor-select");
  if (sel.options.length === 0) {
    data.available_sensors.forEach((sid) => {
      const opt = document.createElement("option");
      opt.value = sid;
      opt.textContent = sid;
      sel.appendChild(opt);
    });
    sel.value = data.sensor_id;
    sel.addEventListener("change", () => renderTimeseries(sel.value));
  }
  const labels = data.points.map((p) => p.timestamp.slice(5)); // drop year
  lineChart($("chart-timeseries"), {
    labels,
    series: [{ name: `Sensor ${data.sensor_id} speed (mph)`, color: COLORS.accent2, values: data.points.map((p) => p.speed) }],
  });
}

async function renderPredictions() {
  try {
    const data = await api("/api/analyst/predictions?limit=200");
    if (!data.points.length) {
      $("chart-predictions").innerHTML = `<div class="empty">No predictions exported yet.<br/>Re-run <code>python -m src.main</code> to generate <code>predictions_sample.json</code>.</div>`;
      return;
    }
    $("pred-sub").textContent = `${data.count} test rows exported${data.generated_at ? ` · ${data.generated_at}` : ""}`;
    const labels = data.points.map((p) => (p.timestamp || "").slice(5, 16));
    lineChart($("chart-predictions"), {
      labels,
      series: [
        { name: "Actual speed", color: COLORS.accent2, values: data.points.map((p) => p.actual) },
        { name: "RF predicted", color: COLORS.rf, values: data.points.map((p) => p.predicted) },
      ],
    });
  } catch {
    $("chart-predictions").innerHTML = `<div class="empty">predictions_sample.json not available yet.</div>`;
  }
}

function renderQuality(dq) {
  const b = dq.bronze || {};
  const s = dq.silver || {};
  const missing = b.missing_values?.speed;
  const rows = [
    ["Bronze records", fmtInt(b.total_records)],
    ["Bronze missing speed", missing ? `${fmtInt(missing.count)} (${fmt(missing.percentage, 2)}%)` : "0"],
    ["Bronze sensors", fmtInt(b.sensor_count)],
    ["Silver records", fmtInt(s.total_records)],
    ["Silver retained", b.total_records ? `${fmt((s.total_records / b.total_records) * 100, 2)}%` : "–"],
    ["Silver duplicates", s.duplicate_records ? fmtInt(s.duplicate_records.count) : "0"],
    ["Silver valid flags", s.quality_flags?.valid ? fmtInt(s.quality_flags.valid) : "–"],
    ["Speed mean ± std (silver)", s.data_distribution?.valid ? `${fmt(s.data_distribution.valid.mean, 1)} ± ${fmt(s.data_distribution.valid.std, 1)}` : "–"],
    ["Time range", b.timestamp_range ? `${b.timestamp_range.min} → ${b.timestamp_range.max}` : "–"],
  ];
  table($("quality-table"), ["Metric", "Value"], rows, 1);
}

function renderExperiments(report) {
  const scal = report.scalability_results || [];
  const comp = report.compute_results || [];
  const rows = [
    ...scal.map((r) => [
      `scalability · ${r.data_size}`,
      fmtInt(r.total_records),
      fmt(r.processing_time_seconds),
      fmtInt(r.throughput_records_per_second),
      "–",
      "–",
    ]),
    ...comp.map((r) => [
      `compute · ${r.compute_config} (${r.num_trees} trees)`,
      fmtInt(r.total_records),
      fmt(r.processing_time_seconds),
      fmtInt(r.throughput_records_per_second),
      fmt(r.val_mae),
      fmt(r.val_r2),
    ]),
  ];
  table($("experiment-table"), ["Experiment", "Records", "Time (s)", "Throughput (rec/s)", "Val MAE", "Val R²"], rows, 1);
}

/* ---------------- Admin: user management ---------------- */

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function loadUsers() {
  const data = await api("/api/admin/users");
  const rows = data.users.map((u) => [
    esc(u.username) + (u.username === SESSION.username ? " <span class='you'>(you)</span>" : ""),
    `<select class="role-select" data-username="${esc(u.username)}" ${u.username === SESSION.username ? "disabled" : ""}>
       ${data.roles.map((r) => `<option value="${r}" ${r === u.role ? "selected" : ""}>${r}</option>`).join("")}
     </select>`,
    u.created_at ? esc(u.created_at.replace("T", " ").replace("+00:00", " UTC")) : "–",
    u.username === SESSION.username
      ? ""
      : `<button class="btn-danger" data-delete-user="${esc(u.username)}" type="button">Delete</button>`,
  ]);
  table($("users-table"), ["Username", "Role", "Created", ""], rows, 99);
}

function wireAdminHandlers() {
  const msg = $("admin-msg");

  $("create-user-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    msg.className = "admin-msg";
    try {
      const created = await api("/api/admin/users", {
        method: "POST",
        body: JSON.stringify({
          username: $("new-username").value.trim(),
          password: $("new-password").value,
          role: $("new-role").value,
        }),
      });
      msg.textContent = `Created '${created.username}' as ${created.role}`;
      msg.classList.add("ok");
      e.target.reset();
      await loadUsers();
    } catch (err) {
      msg.textContent = err.message;
      msg.classList.add("err");
    }
  });

  $("users-table").addEventListener("change", async (e) => {
    if (!e.target.matches(".role-select")) return;
    try {
      await api(`/api/admin/users/${encodeURIComponent(e.target.dataset.username)}/role`, {
        method: "PUT",
        body: JSON.stringify({ role: e.target.value }),
      });
      msg.textContent = `Role updated for '${e.target.dataset.username}'`;
      msg.className = "admin-msg ok";
      await loadUsers();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "admin-msg err";
      await loadUsers();
    }
  });

  $("users-table").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-delete-user]");
    if (!btn) return;
    const username = btn.dataset.deleteUser;
    if (!confirm(`Delete user '${username}'?`)) return;
    try {
      await api(`/api/admin/users/${encodeURIComponent(username)}`, { method: "DELETE" });
      msg.textContent = `Deleted '${username}'`;
      msg.className = "admin-msg ok";
      await loadUsers();
    } catch (err) {
      msg.textContent = err.message;
      msg.className = "admin-msg err";
    }
  });
}

/* ---------------- Boot ---------------- */

/* Role-separated dashboard functions:
     runViewerFunctions  -> /api/viewer/*   (metrics, accuracy, time series)
     runAnalystFunctions -> /api/analyst/*  (report, scalability, compute, predictions)
     runAdminFunctions   -> /api/admin/*    (user management) */

async function runViewerFunctions() {
  const metrics = await api("/api/viewer/metrics");
  renderKpis(metrics, []);
  renderAccuracy(metrics);
  await renderTimeseries();
  return metrics;
}

async function runAnalystFunctions(metrics) {
  const [scalability, report] = await Promise.all([
    api("/api/analyst/scalability"),
    api("/api/analyst/report"),
  ]);
  renderKpis(metrics, scalability);
  renderScalability(report.scalability_results || []);
  renderCompute(report.compute_results || []);
  renderQuality({ bronze: report.data_summary, silver: report.silver_quality });
  renderExperiments(report);
  await renderPredictions();
}

async function runAdminFunctions() {
  await loadUsers();
}

async function loadDashboard() {
  try {
    await loadHealth();
    const metrics = await runViewerFunctions();
    if (hasRole("analyst")) await runAnalystFunctions(metrics);
    if (hasRole("admin")) await runAdminFunctions();
    $("error-banner").classList.add("hidden");
  } catch (err) {
    const banner = $("error-banner");
    banner.textContent = `Dashboard error: ${err.message}`;
    banner.classList.remove("hidden");
  }
}

async function boot() {
  const stored = loadSession();
  if (!stored?.token) {
    showLogin();
    return;
  }
  SESSION = stored;
  try {
    const me = await api("/api/auth/me");
    SESSION = { ...stored, username: me.username, role: me.role };
    saveSession(SESSION);
  } catch {
    SESSION = null;
    return; // api() already showed the login view
  }
  document.body.classList.add("authed");
  const badge = $("user-badge");
  badge.textContent = `${SESSION.username} · ${SESSION.role}`;
  badge.dataset.role = SESSION.role;
  applyGates();
  await loadDashboard();
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").textContent = "";
  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: $("login-username").value.trim(),
        password: $("login-password").value,
      }),
    });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      $("login-error").textContent = d.detail || `Login failed (HTTP ${res.status})`;
      return;
    }
    const data = await res.json();
    saveSession({ token: data.access_token, username: data.username, role: data.role });
    location.reload();
  } catch {
    $("login-error").textContent = "Backend unreachable — is uvicorn running?";
  }
});

$("logout-btn").addEventListener("click", () => {
  clearSession();
  location.reload();
});

wireAdminHandlers();
boot();
