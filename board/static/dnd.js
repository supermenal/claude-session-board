// Drag and drop. Cards move live under the pointer; on drop the new order is
// saved, and a kanban column change becomes a state move, a park or a resume.
const D = { el: null, kind: null, from: null, box: null };

function listFor(target, kind) {
  if (!target || !target.closest) return null;
  // A whole kanban column or project card counts as its card list, header and gaps included,
  // so dragging "to the top" and letting go on the column header still lands at #1.
  const box = kind === "session" ? target.closest(".kcol, .pcard") : null;
  const inner = box && box.querySelector('[data-list][data-accept="session"]');
  if (inner) return inner;
  let node = target.closest("[data-list]");
  while (node && node.dataset.accept !== kind) node = node.parentElement && node.parentElement.closest("[data-list]");
  return node;
}

function canDrop(list) {
  if (list === D.from) return true;
  const to = list.dataset.col, from = D.from.dataset.col;
  if (!to || !from) return false;                       // project cards and project rows: same list only
  if (list.dataset.lane !== D.from.dataset.lane) return false;
  if (to === "running" || from === "running") return false;
  if (from === "parked") return to === "needs_you" || to === "done";
  return true;
}

function insertionPoint(list, x, y) {
  const grid = list.dataset.axis === "grid";
  const items = [...list.children].filter(c => c !== D.el && c.dataset.dnd);
  for (const item of items) {
    const r = item.getBoundingClientRect();
    if (grid ? (y < r.top || (y <= r.bottom && x < r.left + r.width / 2)) : y < r.top + r.height / 2) return item;
  }
  return null;
}

function idsIn(list) {
  return [...list.children].filter(c => c.dataset.dnd).map(c => c.dataset.id);
}

// Cards hidden by a filter keep their slots; only the visible cards' slots are reshuffled.
function mergeOrder(visibleNew) {
  const full = [...(S.data.sessions || []), ...(S.data.parked || [])].map(s => s.session_id);
  const vis = new Set(visibleNew);
  let i = 0;
  const merged = full.map(id => (vis.has(id) ? visibleNew[i++] : id));
  return merged.concat(visibleNew.slice(i));
}

async function columnMove(id, from, to) {
  if (to === "parked") return (await act("park", { session_id: id })).ok;
  if (from === "parked") return (await act("resume", { session_id: id })).ok;
  return (await act("set_state", { session_id: id, state: to })).ok;
}

function highlight(list) {
  const box = list ? list.closest(".kcol, .pcard, .pgrid") : null;
  if (D.box === box) return;
  if (D.box) D.box.classList.remove("drop-here");
  if (box) box.classList.add("drop-here");
  D.box = box;
}

async function finish(dropped) {
  const el = D.el, from = D.from, kind = D.kind;
  D.el = null;
  S.holding = 0;
  try {
    highlight(null);
    el.classList.remove("dragging");
    const list = dropped ? listFor(el, kind) : null;
    if (list) {
      const to = list.dataset.col, fromCol = from.dataset.col;
      let ok = true;
      if (to && fromCol && to !== fromCol) {
        ok = await columnMove(el.dataset.id, fromCol, to);
      }
      if (ok && kind === "project") await api("rank", { kind: "projects", ids: idsIn(list) });
      // Save every visible card in screen order, so project rank flows into the kanban and back.
      if (ok) await api("rank", { kind: "sessions", ids: mergeOrder([...document.querySelectorAll('#board [data-dnd="session"]')].map(c => c.dataset.id)) });
    }
  } finally {   // whatever happens, the board starts refreshing again
    S.paused = 0;
    S.lastJson = "";
    poll();
  }
}

document.addEventListener("dragstart", e => {
  const el = e.target.closest && e.target.closest("[data-dnd]");
  if (!el || e.target !== el) return;
  D.el = el; D.kind = el.dataset.dnd; D.from = listFor(el.parentElement, D.kind);
  if (!D.from) { D.el = null; return; }
  S.paused = Date.now();
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", el.dataset.id);
  requestAnimationFrame(() => el.classList.add("dragging"));
});

document.addEventListener("dragover", e => {
  if (!D.el) return;
  const list = listFor(e.target, D.kind);
  if (!list || !canDrop(list)) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
  highlight(list);
  const ref = insertionPoint(list, e.clientX, e.clientY);
  if (ref !== D.el.nextSibling || D.el.parentElement !== list) list.insertBefore(D.el, ref);
});

document.addEventListener("drop", e => {
  if (!D.el) return;
  e.preventDefault();
  finish(true);
});

document.addEventListener("dragend", () => {
  if (D.el) finish(false);
});

// Hold redraws from the moment anything is pressed, so a refresh cannot swap a card out
// mid-grab or a button out mid-click. Clicking the board while iTerm2 is in front refreshes it,
// and that redraw used to land between press and release and swallow the click on Go to tab.
// A dropdown list is left out: its own focus hold covers it.
document.addEventListener("mousedown", e => {
  if (e.button === 0 && e.target.closest && !e.target.closest("select")) S.holding = Date.now();
});
document.addEventListener("mouseup", () => {
  if (D.el) return;
  S.holding = 0;
  if (S.missed) setTimeout(render, 0);   // after the click has landed
});
