// Header: one line of dropdowns (view, area, status, project). View and area pick one value;
// status and project tick several and stay open until you click elsewhere.
const VIEWS = [["projects", "Projects"], ["kanban", "Kanban"]];
const AREA_CHOICES = [["all", "All"], ["work", "Work"], ["personal", "Personal"]];

function projectPill(p) {
  return `<span class="ktag" style="${projectStyle(p)}">${badge(p, "sm")}${esc(p.name)}</span>`;
}

function dropdown(key, label, value, options) {
  const open = S.openMenu === key;
  return `<div class="dd">
    <button class="ddbtn ${open ? "open" : ""}" data-dd="${key}" aria-expanded="${open}">
      <span class="ddk">${label}</span>${value}<span class="caret">▾</span></button>
    ${open ? `<div class="ddmenu">${options}</div>` : ""}
  </div>`;
}

function option(key, val, on, body) {
  return `<button class="ddopt ${on ? "on" : ""}" data-pick="${key}" data-val="${esc(val)}">
    <span class="tick">${on ? "✓" : ""}</span>${body}</button>`;
}

function singleDropdown(key, label, choices, current) {
  const name = (choices.find(([v]) => v === current) || choices[0])[1];
  return dropdown(key, label, esc(name), choices.map(([v, n]) => option(key, v, v === current, esc(n))).join(""));
}

function stateDropdown(c) {
  const shown = STATES.filter(f => S.filters.has(f));
  const value = shown.map(f => `<span class="chip ${f}" title="${STATE_NAME[f]}">${c[f]}</span>`).join("");
  const options = STATES.map(f => option("state", f, S.filters.has(f),
    `<span class="dot ${f}"></span>${STATE_NAME[f]}<span class="n">${c[f]}</span>`)).join("");
  return dropdown("state", "Status", value, options);
}

function projectDropdown() {
  const active = activeProjects();
  const inView = S.data.projects.filter(p => inArea(p.area || "work"));
  let value = "All projects";
  if (active && active.size === 1) value = projectPill(meta([...active][0]));
  else if (active) value = `${active.size} projects`;
  const everything = [...(S.data.sessions || []), ...(S.data.parked || [])];
  const options = option("project", "", !active, "All projects") + `<div class="ddsep"></div>` +
    inView.map(p => option("project", p.name, !!active && active.has(p.name),
      `${projectPill(p)}<span class="n">${everything.filter(s => s.project === p.name).length}</span>`)).join("");
  return dropdown("project", "Project", value, options);
}

function renderHeader() {
  const c = counts();
  document.getElementById("filters").innerHTML =
    singleDropdown("view", "View", VIEWS, S.view) +
    (oneArea() ? "" : singleDropdown("area", "Area", AREA_CHOICES, S.area)) +
    stateDropdown(c) + projectDropdown();
  const need = (S.data.sessions || []).filter(s => s.state === "needs_you").length;
  document.title = need ? `(${need}) Claude Code Session Board` : "Claude Code Session Board";
  document.getElementById("updated").textContent = "updated " + ago(S.data.generated_at);
  document.getElementById("newtab-label").textContent = S.data.new_tab_label || "New Claude tab";
  renderBell();
}

function pick(key, val) {
  if (key === "view") { S.view = val; savePref("sb-view", val); S.openMenu = null; }
  if (key === "area") { S.area = val; savePref("sb-area", val); S.openMenu = null; }
  if (key === "state") {
    if (!S.filters.has(val)) S.filters.add(val);
    else if (S.filters.size > 1) S.filters.delete(val);   // never hide every column
  }
  if (key === "project") {
    if (!val) { S.projectFilter.clear(); S.openMenu = null; }
    else if (S.projectFilter.has(val)) S.projectFilter.delete(val);
    else S.projectFilter.add(val);
    savePref("sb-projects", JSON.stringify([...S.projectFilter]));
  }
  render();
}

// Returns true when the click belonged to the header and needs nothing else.
function onHeaderClick(t) {
  const btn = t.closest("[data-dd]");
  if (btn) {
    S.openMenu = S.openMenu === btn.dataset.dd ? null : btn.dataset.dd;
    renderHeader();
    return true;
  }
  const opt = t.closest("[data-pick]");
  if (opt) { pick(opt.dataset.pick, opt.dataset.val); return true; }
  if (S.openMenu && !t.closest(".dd")) {   // a click outside only closes the menu
    S.openMenu = null;
    renderHeader();
    return true;
  }
  return false;
}

document.addEventListener("keydown", e => {
  if (e.key === "Escape" && S.openMenu) { S.openMenu = null; renderHeader(); }
});
