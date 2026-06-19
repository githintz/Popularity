"use strict";

// API base: same origin when served by FastAPI, else localhost dev server.
const API_BASE =
  location.protocol === "file:" || location.port === ""
    ? "http://127.0.0.1:8000"
    : "";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const el = (id) => document.getElementById(id);
const form = el("search-form");
const input = el("url-input");
const searchBtn = el("search-btn");
const demoBtn = el("demo-btn");
const statusBox = el("status");
const results = el("results");

let current = null; // { name, url, days, popular_times }
let selectedDay = 0;

// --------------------------------------------------------------------------- //
// Helpers
// --------------------------------------------------------------------------- //
function todayIndex() {
  // JS: 0=Sunday..6=Saturday  ->  Monday-first 0..6
  return (new Date().getDay() + 6) % 7;
}

function fmtHour(h) {
  const ampm = h < 12 ? "AM" : "PM";
  const hr = h % 12 === 0 ? 12 : h % 12;
  return `${hr} ${ampm}`;
}

function busyColor(pct) {
  if (pct <= 0) return "var(--c0)";
  if (pct < 20) return "var(--c1)";
  if (pct < 40) return "var(--c2)";
  if (pct < 60) return "var(--c3)";
  if (pct < 80) return "var(--c4)";
  return "var(--c5)";
}

function busyLabel(pct) {
  if (pct <= 0) return "Closed / no data";
  if (pct < 25) return "Not busy";
  if (pct < 50) return "A little busy";
  if (pct < 75) return "Fairly busy";
  if (pct < 90) return "Busy";
  return "As busy as it gets";
}

function setStatus(msg, kind) {
  if (!msg) {
    statusBox.hidden = true;
    return;
  }
  statusBox.hidden = false;
  statusBox.textContent = msg;
  statusBox.className = `status ${kind || ""}`;
}

// --------------------------------------------------------------------------- //
// Peak labeling heuristics
// --------------------------------------------------------------------------- //
function labelForHour(h) {
  if (h >= 6 && h <= 10) return "Morning rush";
  if (h >= 11 && h <= 14) return "Lunch rush";
  if (h >= 15 && h <= 16) return "Afternoon lull";
  if (h >= 17 && h <= 20) return "Evening peak";
  if (h >= 21 || h <= 1) return "Late night";
  return "Daytime peak";
}

// Detect local maxima that are at least 65% of the day's max busyness.
function detectPeaks(day) {
  const max = Math.max(...day);
  if (max <= 0) return [];
  const peaks = [];
  for (let h = 0; h < 24; h++) {
    const v = day[h];
    if (v < max * 0.65) continue;
    const prev = day[(h + 23) % 24];
    const next = day[(h + 1) % 24];
    if (v >= prev && v >= next && v > 0) {
      peaks.push({ hour: h, value: v, label: labelForHour(h) });
    }
  }
  // Deduplicate adjacent peaks sharing a label, keep the strongest.
  const byLabel = {};
  for (const p of peaks) {
    if (!byLabel[p.label] || p.value > byLabel[p.label].value) byLabel[p.label] = p;
  }
  return Object.values(byLabel).sort((a, b) => a.hour - b.hour);
}

// Least-busy open hour within the next 12 hours starting now.
function bestTimeToVisit(week) {
  const now = new Date();
  let dayIdx = todayIndex();
  let hour = now.getHours();
  let best = null;
  for (let i = 0; i < 12; i++) {
    const v = week[dayIdx][hour];
    if (v > 0) {
      if (best === null || v < best.value) {
        best = { dayIdx, hour, value: v, offset: i };
      }
    }
    hour += 1;
    if (hour > 23) {
      hour = 0;
      dayIdx = (dayIdx + 1) % 7;
    }
  }
  return best;
}

// --------------------------------------------------------------------------- //
// Rendering
// --------------------------------------------------------------------------- //
function render(data) {
  current = data;
  selectedDay = todayIndex();
  el("place-name").textContent = data.name || "Place";
  const link = el("place-link");
  link.href = data.url || "#";

  renderBestTime();
  renderNow();
  renderDayTabs();
  renderBarChart();
  renderHeatmap();

  results.hidden = false;
}

function renderBestTime() {
  const best = bestTimeToVisit(current.popular_times);
  const card = el("best-time-card");
  if (!best) {
    el("best-window").textContent = "Closed for the next 12h";
    el("best-sub").textContent = "No open, low-traffic window found soon.";
    el("best-meta").textContent = "";
    return;
  }
  const when =
    best.offset === 0 ? "right now" : best.dayIdx === todayIndex() ? "today" : DAYS[best.dayIdx];
  el("best-window").textContent = `${fmtHour(best.hour)} (${when})`;
  el("best-sub").textContent = `${busyLabel(best.value)} — about ${best.value}% of peak.`;
  el("best-meta").textContent = "Least busy open hour in the next 12 hours.";
}

function renderNow() {
  const week = current.popular_times;
  const dayIdx = todayIndex();
  const hour = new Date().getHours();
  const v = week[dayIdx][hour];
  el("now-value").textContent = v > 0 ? `${v}%` : "—";
  el("now-sub").textContent =
    v > 0 ? `${busyLabel(v)} at ${fmtHour(hour)}` : "Closed or no live data for this hour.";
}

function renderDayTabs() {
  const wrap = el("day-tabs");
  wrap.innerHTML = "";
  DAYS.forEach((d, i) => {
    const b = document.createElement("button");
    b.className = "day-tab" + (i === selectedDay ? " active" : "") + (i === todayIndex() ? " today" : "");
    b.textContent = d.slice(0, 3);
    b.title = d + (i === todayIndex() ? " (today)" : "");
    b.onclick = () => {
      selectedDay = i;
      renderDayTabs();
      renderBarChart();
    };
    wrap.appendChild(b);
  });
}

function renderBarChart() {
  const day = current.popular_times[selectedDay];
  const max = Math.max(...day, 1);
  const peaks = detectPeaks(day);
  const peakHours = new Set(peaks.map((p) => p.hour));
  const isToday = selectedDay === todayIndex();
  const nowHour = new Date().getHours();

  const chart = el("bar-chart");
  chart.innerHTML = "";
  for (let h = 0; h < 24; h++) {
    const v = day[h];
    const bar = document.createElement("div");
    bar.className = "bar" + (peakHours.has(h) ? " peak" : "") + (isToday && h === nowHour ? " now" : "");
    bar.style.height = `${Math.max(3, (v / max) * 100)}%`;
    if (!peakHours.has(h)) bar.style.background = busyColor(v);

    const tip = document.createElement("div");
    tip.className = "tip";
    tip.textContent = `${fmtHour(h)} · ${v}% · ${busyLabel(v)}`;
    bar.appendChild(tip);

    const peak = peaks.find((p) => p.hour === h);
    if (peak) {
      const lbl = document.createElement("div");
      lbl.className = "bar-label";
      lbl.textContent = peak.label;
      bar.appendChild(lbl);
    }
    chart.appendChild(bar);
  }

  // hour axis (every 3 hours to avoid clutter)
  const axis = el("hour-axis");
  axis.innerHTML = "";
  for (let h = 0; h < 24; h++) {
    const s = document.createElement("span");
    s.textContent = h % 3 === 0 ? fmtHour(h).replace(" ", "") : "";
    axis.appendChild(s);
  }

  // peaks legend
  const legend = el("peaks-legend");
  legend.innerHTML = "";
  if (peaks.length) {
    peaks.forEach((p) => {
      const chip = document.createElement("div");
      chip.className = "peak-chip";
      chip.innerHTML = `<span class="dot"></span>${p.label} · ${fmtHour(p.hour)} (${p.value}%)`;
      legend.appendChild(chip);
    });
  } else {
    legend.innerHTML = `<span style="color:var(--muted)">No clear peaks for ${DAYS[selectedDay]}.</span>`;
  }
}

function renderHeatmap() {
  const hm = el("heatmap");
  hm.innerHTML = "";
  const week = current.popular_times;
  const today = todayIndex();
  const nowHour = new Date().getHours();

  // corner + hour header
  const corner = document.createElement("div");
  corner.className = "hm-corner";
  hm.appendChild(corner);
  for (let h = 0; h < 24; h++) {
    const lab = document.createElement("div");
    lab.className = "hm-hourlabel";
    lab.textContent = h % 3 === 0 ? h : "";
    hm.appendChild(lab);
  }

  week.forEach((day, d) => {
    const lab = document.createElement("div");
    lab.className = "hm-daylabel";
    lab.textContent = DAYS[d].slice(0, 3);
    hm.appendChild(lab);
    for (let h = 0; h < 24; h++) {
      const v = day[h];
      const cell = document.createElement("div");
      cell.className = "hm-cell" + (d === today && h === nowHour ? " now" : "");
      cell.style.background = busyColor(v);
      const tip = document.createElement("div");
      tip.className = "tip";
      tip.textContent = `${DAYS[d]} ${fmtHour(h)} · ${v}% · ${busyLabel(v)}`;
      cell.appendChild(tip);
      hm.appendChild(cell);
    }
  });
}

// --------------------------------------------------------------------------- //
// Data fetching
// --------------------------------------------------------------------------- //
async function load(params) {
  setStatus("Fetching popular times…", "loading");
  searchBtn.disabled = true;
  demoBtn.disabled = true;
  results.hidden = true;
  try {
    const qs = new URLSearchParams(params).toString();
    const resp = await fetch(`${API_BASE}/api/popular-times?${qs}`);
    const body = await resp.json();
    if (!resp.ok) {
      throw new Error(body.detail || `Request failed (HTTP ${resp.status})`);
    }
    setStatus(body.demo ? "Showing demo data." : "", body.demo ? "loading" : "");
    render(body);
  } catch (err) {
    setStatus(err.message || "Something went wrong.", "error");
  } finally {
    searchBtn.disabled = false;
    demoBtn.disabled = false;
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const v = input.value.trim();
  if (!v) {
    setStatus("Please paste a Google Maps URL or a place name.", "error");
    return;
  }
  load({ url: v });
});

demoBtn.addEventListener("click", () => load({ demo: "true" }));
