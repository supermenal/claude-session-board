// Search: find any tab on the board by its name, project, or what was said last.
// Type a few letters, then Enter or a click goes to the tab (a parked one resumes).
// Cmd+F or / jumps to the box from anywhere. Searches every card, whatever the filters hide.
const SEARCH_MAX = 8;
const SNIPPET_BEFORE = 30;
const SNIPPET_LEN = 110;

const Q = { text: "", pick: 0, open: false, results: [], html: "" };

function fold(s) {
  return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}
function words(text) { return fold(text).split(/\s+/).filter(Boolean); }

function searchable() {
  if (!S.data) return [];
  return [...(S.data.sessions || []), ...(S.data.parked || []).map(e => ({ ...e, state: "parked" }))];
}

function bodyText(s) { return [s.action, s.last_prompt, s.tldr, s.note].filter(Boolean); }

// Every word must appear somewhere. A hit in the name ranks above the project, above the text.
function score(s, ws) {
  const fields = [[fold(`${s.title} ${s.claude_title || ""}`), 3], [fold(s.project), 2], [fold(bodyText(s).join(" ")), 1]];
  let total = 0;
  for (const w of ws) {
    const best = Math.max(0, ...fields.filter(([t]) => t.includes(w)).map(([, n]) => n));
    if (!best) return 0;
    total += best;
  }
  return total;
}

function findTabs(text) {
  const ws = words(text);
  if (!ws.length) return [];
  const recent = s => s.last_active || s.parked_at || 0;
  return searchable().map(s => ({ s, n: score(s, ws) })).filter(m => m.n)
    .sort((a, b) => b.n - a.n || recent(b.s) - recent(a.s)).map(m => m.s);
}

// Marks the typed words in the text. Single letters are not marked: they would light up everything.
function markWords(text, words) {
  const ws = words.filter(w => w.length > 1);
  if (!ws.length) return esc(text);
  const re = new RegExp(`(${ws.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return String(text || "").split(re).map((part, i) => i % 2 ? `<mark>${esc(part)}</mark>` : esc(part)).join("");
}

// When the name does not explain the hit, show the words around it.
function snippet(s, ws) {
  if (ws.every(w => fold(s.title).includes(w))) return "";
  if (s.claude_title && ws.some(w => fold(s.claude_title).includes(w))) return `Claude's title: ${markWords(s.claude_title, ws)}`;
  const text = bodyText(s).find(t => ws.some(w => fold(t).includes(w)));
  if (!text) return "";
  const at = Math.min(...ws.map(w => fold(text).indexOf(w)).filter(i => i >= 0));
  const start = Math.max(0, at - SNIPPET_BEFORE);
  const cut = text.slice(start, start + SNIPPET_LEN);
  return (start ? "\u2026" : "") + markWords(cut, ws) + (start + SNIPPET_LEN < text.length ? "\u2026" : "");
}

function resultRow(s, i, ws) {
  const p = meta(s.project);
  const what = s.state === "parked" ? "Resume" : "Go to tab";
  const extra = snippet(s, ws);
  return `<button class="ddopt sres ${i === Q.pick ? "on" : ""}" data-search-go="${i}" title="${what}">
    <span class="spill ${esc(s.state)}">${STATE_NAME[s.state]}</span>
    <span class="stext"><span class="stitle">${markWords(s.title, ws)}</span>
      <span class="ssub"><span class="ktag" style="${projectStyle(p)}">${badge(p, "sm")}${esc(p.name)}</span>${extra ? `<span class="ssnip">${extra}</span>` : ""}</span></span>
    <span class="sact">${what}${i === Q.pick ? " \u21b5" : ""}</span></button>`;
}

function searchMenu() {
  const ws = words(Q.text);
  if (!Q.results.length) return `<div class="unote">Nothing on the board matches "${esc(Q.text.trim())}".</div>`;
  const more = Q.results.length - SEARCH_MAX;
  return Q.results.slice(0, SEARCH_MAX).map((s, i) => resultRow(s, i, ws)).join("") +
    (more > 0 ? `<div class="unote">${more} more. Type another word to narrow it down.</div>` : "");
}

function renderSearch() {
  const box = document.getElementById("search-results");
  if (!box) return;
  Q.results = Q.open ? findTabs(Q.text) : [];
  Q.pick = Math.min(Q.pick, Math.max(0, Math.min(Q.results.length, SEARCH_MAX) - 1));
  const html = Q.open && words(Q.text).length ? `<div class="ddmenu smenu">${searchMenu()}</div>` : "";
  if (html !== Q.html) { box.innerHTML = html; Q.html = html; }   // a poll that changed nothing leaves the rows alone
}

function closeSearch(clear) {
  const input = document.getElementById("search-input");
  if (clear && input) { input.value = ""; Q.text = ""; }
  Q.open = false; Q.pick = 0;
  renderSearch();
}

function searchGo(i) {
  const s = Q.results[i];
  if (!s) return;
  closeSearch(true);
  document.getElementById("search-input").blur();
  act(s.state === "parked" ? "resume" : "go", { session_id: s.session_id });
}

function onSearchKey(e) {
  const shown = Math.min(Q.results.length, SEARCH_MAX);
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (!shown) return;
    Q.pick = (Q.pick + (e.key === "ArrowDown" ? 1 : shown - 1)) % shown;
    renderSearch();
  } else if (e.key === "Enter") {
    e.preventDefault();
    searchGo(Q.pick);
  } else if (e.key === "Escape") {
    e.stopPropagation();
    if (Q.text) closeSearch(true);
    else e.target.blur();
  }
}

function focusSearch(e) {
  const typing = e.target.closest && e.target.closest("input, textarea, select");
  const find = (e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "f";
  if (!find && !(e.key === "/" && !typing)) return;
  const input = document.getElementById("search-input");
  if (!input) return;
  e.preventDefault();
  input.focus();
  input.select();
}

window.addEventListener("DOMContentLoaded", () => {
  const input = document.getElementById("search-input");
  if (!input) return;
  input.addEventListener("input", () => { Q.text = input.value; Q.pick = 0; Q.open = true; renderSearch(); });
  input.addEventListener("focus", () => { Q.open = true; renderSearch(); });
  input.addEventListener("keydown", onSearchKey);
  document.addEventListener("keydown", focusSearch);
  document.addEventListener("click", e => {
    const row = e.target.closest("[data-search-go]");
    if (row) return searchGo(Number(row.dataset.searchGo));
    if (Q.open && !e.target.closest("#search")) { Q.open = false; renderSearch(); }
  });
});
