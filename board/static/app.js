// Session Board: state, polling, header and button actions. Views live in views.js,
// drag and drop in dnd.js.
const POLL_MS = 3000;
const REDRAW_AGES_MS = 60000;
const HOLD_MAX_MS = 15000;
const LATE_AFTER_S = 30;
const STATES = ["needs_you", "running", "done", "parked"];
const AREAS = [["work", "Work"], ["personal", "Personal"]];

const S = {
  data: null, lastJson: "", missed: false, paused: 0, holding: 0, selectAt: 0, renderedAt: 0, openMenu: null,
  view: new URLSearchParams(location.search).get("view") || pref("sb-view", "projects"),
  area: pref("sb-area", "all"),
  projectFilter: new Set(readList("sb-projects")),
  filters: new Set(STATES),
};

function pref(key, fallback) {
  try { return localStorage.getItem(key) || fallback; } catch (e) { return fallback; }
}
function readList(key) {
  try { const v = JSON.parse(pref(key, "[]")); return Array.isArray(v) ? v : []; } catch (e) { return []; }
}
function savePref(key, value) {
  try { localStorage.setItem(key, value); } catch (e) { /* private window: keep in memory only */ }
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function ago(ts) {
  const m = Math.max(0, (Date.now() / 1000 - ts) / 60);
  if (m < 1) return "now";
  if (m < 60) return Math.round(m) + "m ago";
  if (m < 1440) return Math.round(m / 60) + "h ago";
  return Math.round(m / 1440) + "d ago";
}
function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.classList.add("show");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), 2600);
}

async function api(name, body) {
  try {
    const r = await fetch("/api/" + name, {
      method: "POST", headers: { "Content-Type": "application/json", "X-Board": "1" }, body: JSON.stringify(body),
    });
    return await r.json();
  } catch (e) { return { ok: false, message: "Board server not reachable" }; }
}
async function act(name, body) {
  const j = await api(name, body);
  toast(j.message || (j.ok ? "Done" : "Failed"));
  S.lastJson = "";
  setTimeout(poll, 300);
  return j;
}

function meta(name) {
  return (S.data.projects || []).find(p => p.name === name) || { name, area: "work", icon: "❔" };
}
// Work/Personal only matters once projects.json puts a project in each area.
function oneArea() { return new Set((S.data.projects || []).map(p => p.area || "work")).size <= 1; }
function inArea(area) { return oneArea() || S.area === "all" || S.area === area; }
function areaLabel(label) { return oneArea() ? "Sessions" : label; }

// Project filter (both views). A picked project outside the current area is ignored,
// so switching Work/Personal never leaves an empty board.
function activeProjects() {
  if (!S.projectFilter.size) return null;
  const shown = new Set(S.data.projects.filter(p => inArea(p.area || "work")).map(p => p.name));
  const active = [...S.projectFilter].filter(n => shown.has(n));
  return active.length ? new Set(active) : null;
}
function projectShown(name) { const a = activeProjects(); return !a || a.has(name); }
function liveIn(area) {
  return (S.data.sessions || []).filter(s => meta(s.project).area === area && projectShown(s.project));
}
function parkedIn(area) {
  return (S.data.parked || []).map(e => ({ ...e, state: "parked" }))
    .filter(e => meta(e.project).area === area && projectShown(e.project));
}
function counts() {
  const c = { needs_you: 0, running: 0, done: 0, parked: 0 };
  for (const [a] of AREAS) if (inArea(a)) {
    for (const s of liveIn(a)) c[s.state]++;
    c.parked += parkedIn(a).length;
  }
  return c;
}

// A drag, a pressed card or a project dropdown holds redraws so nothing jumps under your mouse.
// Every hold expires: a lost mouseup, a drag that never ends or a dropdown left focused
// must never freeze the board.
function onHold() {
  const recent = t => t && Date.now() - t < HOLD_MAX_MS;
  const selectFocused = document.activeElement && document.activeElement.tagName === "SELECT";
  return recent(S.paused) || recent(S.holding) || (selectFocused && recent(S.selectAt));
}

// "updated" always tells the age of what is on screen, and turns red once it is old.
function showUpdated() {
  if (!S.data) return;
  const el = document.getElementById("updated");
  el.textContent = "updated " + ago(S.data.generated_at);
  el.classList.toggle("late", Date.now() / 1000 - S.data.generated_at > LATE_AFTER_S);
}

// A redraw skipped during a hold is owed: it happens as soon as the hold ends.
function render() {
  if (!S.data) return;
  if (onHold()) { S.missed = true; return; }
  S.missed = false;
  S.renderedAt = Date.now();
  renderHeader();
  let html = S.data.error ? `<div class="err">${esc(S.data.error)}</div>` : "";
  html += S.view === "kanban" ? renderKanban() : renderProjects();
  document.getElementById("board").innerHTML = html || `<div class="empty">Nothing here. Every session is filtered out or closed.</div>`;
}

async function poll() {
  if (onHold()) return showUpdated();
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    const txt = await r.text();
    S.data = JSON.parse(txt);
    checkFinished(S.data);
    // Redraw only when something real changed (the timestamp changes every poll), or once a minute for the ages.
    const key = txt.replace(/"generated_at": [0-9.]+/, "");
    if (key !== S.lastJson || S.missed || Date.now() - S.renderedAt > REDRAW_AGES_MS) { S.lastJson = key; render(); }
    else showUpdated();
  } catch (e) {
    S.lastJson = "";
    document.getElementById("board").innerHTML =
      `<div class="err">Board server is not running. Open Claude Code Session Board from the Dock or Spotlight.</div>`;
  }
}

function onClick(e) {
  const t = e.target;
  if (t.closest("select")) return;
  if (onHeaderClick(t)) return;
  if (t.closest("[data-notify]")) return toggleAlerts();
  if (t.closest("[data-new-tab]")) return act("new_tab", {});
  if (t.dataset.park) return act("park", { session_id: t.dataset.park });
  if (t.dataset.delete) return act("delete", { session_id: t.dataset.delete });
  if (t.dataset.keepNew) return act("keep_new", { session_id: t.dataset.keepNew });
  if (t.dataset.check) return act("mark_checked", { session_id: t.dataset.check });
  if (t.dataset.setState) return act("set_state", { session_id: t.dataset.sid, state: t.dataset.setState });
  if (t.dataset.resume) return act("resume", { session_id: t.dataset.resume });
  if (t.dataset.forget) return act("forget", { session_id: t.dataset.forget });
  const go = t.closest("[data-go]");
  if (go) act("go", { session_id: go.dataset.go });
}

function onChange(e) {
  if (!e.target.dataset.move) return;
  e.target.blur();   // a focused dropdown holds redraws; let go of it once you picked
  act("move", { session_id: e.target.dataset.move, project: e.target.value });
}

window.addEventListener("DOMContentLoaded", () => {
  document.addEventListener("click", onClick);
  document.addEventListener("change", onChange);
  document.addEventListener("focusin", e => { if (e.target.tagName === "SELECT") S.selectAt = Date.now(); });
  // Chrome slows timers in a window hidden behind iTerm: refresh the moment you look at it.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
  window.addEventListener("focus", poll);
  poll();
  setInterval(poll, POLL_MS);
});
