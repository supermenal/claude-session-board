// The two views. Both read the same priority-ordered list from the server.
const STATE_NAME = { needs_you: "Needs you", running: "Running", done: "Done", parked: "Parked" };
const COLUMNS = ["needs_you", "running", "done", "parked"];

function subLine(s) {
  if (s.state === "parked") return esc(s.note);
  if (s.state === "needs_you" && s.action) return `<b>You:</b> ${esc(s.action)}`;
  return esc(s.state === "running" ? (s.last_prompt || "Working...") : s.tldr);
}

function staleTag(s) {
  return s.stale ? `<span class="tag">${Math.round((Date.now() / 1000 - s.last_active) / 86400)}d idle</span>` : "";
}

// Done cards: "New" until you have looked at the tab since Claude's last reply, faded once checked.
function readClass(s) {
  if (s.state !== "done") return "";
  return s.checked ? "read" : "unread";
}
function readFlag(s) {
  if (s.state !== "done") return "";
  if (s.checked) return `<button class="seen" data-keep-new="${esc(s.session_id)}" title="Click to mark it New again, to come back to it">✓ checked</button>`;
  const why = s.kept_new ? "You marked this New to come back to it. Click ✓ Checked to clear it"
    : "You have not opened this tab since Claude finished";
  return `<span class="newpill" title="${why}">${s.kept_new ? "📌 New" : "New"}</span>`;
}

// Parked cards say what they were when the tab closed, so a restart shows what was mid-flight.
const WAS = { needs_you: "was Needs you", running: "was Running, interrupted" };
function wasTag(s) {
  const was = s.state === "parked" && WAS[s.state_when_parked];
  return was ? `<span class="tag was ${esc(s.state_when_parked)}">${was}</span>` : "";
}
function when(s) {
  const how = s.state === "parked" ? (s.closed ? "tab closed · " : "parked · ") : "";
  return `${s.manual ? '<span class="manual">moved by you · </span>' : ""}${how}${ago(s.last_active || s.parked_at)}`;
}

function moveSelect(s) {
  const options = (S.data.project_names || [])
    .map(n => `<option ${n === s.project ? "selected" : ""}>${esc(n)}</option>`).join("");
  return `<select class="move" data-move="${esc(s.session_id)}" title="Move to another project">${options}</select>`;
}

function buttons(s, withSelect) {
  const id = esc(s.session_id);
  if (s.state === "parked") {
    return `<button class="act primary" data-resume="${id}">Resume</button>
      <button class="act" data-forget="${id}" title="Take the card off the board">Delete</button>`;
  }
  let html = `<button class="act primary" data-go="${id}">Go to tab</button>`;
  if (s.state === "done" && !s.checked) html += `<button class="act" data-check="${id}" title="Mark as checked without opening the tab">✓ Checked</button>`;
  if (s.state === "needs_you") html += `<button class="act to-done" data-set-state="done" data-sid="${id}">✓ Mark done</button>`;
  if (s.state === "done") html += `<button class="act to-need" data-set-state="needs_you" data-sid="${id}">Needs me</button>`;
  if (s.auto_state !== "running") {
    html += `<button class="act" data-park="${id}" title="Close the tab, keep a card to resume">Park</button>`;
    html += `<button class="act" data-delete="${id}" title="Close the tab, no card left">Delete</button>`;
  }
  return html + (withSelect ? moveSelect(s) : "");
}

function visible(list) { return list.filter(s => S.filters.has(s.state)); }

function areaSummary(area) {
  const live = liveIn(area);
  const need = live.filter(s => s.state === "needs_you").length;
  const run = live.filter(s => s.state === "running").length;
  return [need && `${need} need you`, run && `${run} running`].filter(Boolean).join(" · ") || "nothing waiting";
}

/* Projects view */

function sessionRow(s) {
  const goAttr = s.state === "parked" ? "" : `data-go="${esc(s.session_id)}"`;
  return `<div class="srow ${esc(s.state)} ${readClass(s)}" draggable="true" data-dnd="session" data-id="${esc(s.session_id)}" data-title="${esc(s.title)}" ${goAttr}>
    <span class="srowtop"><span class="spill ${esc(s.state)}">${STATE_NAME[s.state]}</span>${readFlag(s)}</span>
    <span class="meta">${when(s)}</span>
    <div class="stitle">${esc(s.title)}${staleTag(s)}${wasTag(s)}</div>
    <div class="sub">${subLine(s)}</div>
    <div class="btns">${buttons(s, true)}</div>
  </div>`;
}

function projectCard(p, rows, total) {
  const chips = COLUMNS.map(st => {
    const n = total.filter(s => s.state === st).length;
    return n ? `<span class="chip ${st}" title="${STATE_NAME[st]}">${n}</span>` : "";
  }).join("");
  return `<div class="pcard" draggable="true" data-dnd="project" data-id="${esc(p.name)}" style="${projectStyle(p)}">
    <div class="phead">${badge(p)}<span>${esc(p.name)}</span><span class="chips">${chips}</span></div>
    <div class="rows" data-list="r:${esc(p.name)}" data-accept="session">${rows.map(sessionRow).join("")}</div>
  </div>`;
}

function renderProjects() {
  let html = "";
  for (const [area, label] of AREAS) {
    if (!inArea(area)) continue;
    const all = [...liveIn(area), ...parkedIn(area)];
    const cards = S.data.projects.filter(p => (p.area || "work") === area).map(p => {
      const total = all.filter(s => s.project === p.name);
      const rows = visible(total);
      return rows.length ? projectCard(p, rows, total) : "";
    }).join("");
    if (!cards) continue;
    html += `<section class="area"><h1>${areaLabel(label)}<span class="sum">${esc(areaSummary(area))}</span></h1>
      <div class="pgrid" data-list="p:${area}" data-accept="project" data-axis="grid">${cards}</div></section>`;
  }
  return html;
}

/* Kanban view */

function kanbanCard(s) {
  const p = meta(s.project);
  const goAttr = s.state === "parked" ? "" : `data-go="${esc(s.session_id)}"`;
  return `<div class="kcard ${esc(s.state)} ${readClass(s)}" draggable="true" data-dnd="session" data-id="${esc(s.session_id)}" data-title="${esc(s.title)}"
      ${goAttr} style="${projectStyle(p)}">
    <div class="ktop"><span class="ktag">${badge(p, "sm")}${esc(p.name)}</span>${readFlag(s)}</div>
    <div class="stitle">${esc(s.title)}${staleTag(s)}${wasTag(s)}</div>
    <div class="sub">${subLine(s)}</div>
    <div class="kfoot"><span class="meta">${when(s)}</span>
      ${buttons(s, false)}</div>
  </div>`;
}

function renderKanban() {
  const cols = COLUMNS.filter(c => S.filters.has(c));
  let html = `<p class="hint">Drag cards up and down to rank them. A card that changes column or gets a new reply lands on top of its column. Drag between Needs you and Done to move them yourself; drop on Parked to close the tab.</p>`;
  for (const [area, label] of AREAS) {
    if (!inArea(area)) continue;
    const all = [...liveIn(area), ...parkedIn(area)];
    if (!all.length) continue;
    const columns = cols.map(col => {
      const items = all.filter(s => s.state === col);
      const fresh = items.filter(s => col === "done" && !s.checked).length;
      return `<div class="kcol"><div class="khead ${col}">${STATE_NAME[col]}<small>${fresh ? `${fresh} new · ` : ""}${items.length}</small></div>
        <div class="klist" data-list="k:${area}:${col}" data-accept="session" data-col="${col}" data-lane="${area}">
        ${items.map(kanbanCard).join("")}</div></div>`;
    }).join("");
    html += `<section class="area"><h1>${areaLabel(label)}<span class="sum">${esc(areaSummary(area))}</span></h1>
      <div class="lane" style="--cols:${cols.length}">${columns}</div></section>`;
  }
  return html;
}
