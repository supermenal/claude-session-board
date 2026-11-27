// Usage strip: your Claude week so far. The weekly limit as Claude Code reports it, and which
// projects and tabs used the most since the week started. Click it for the biggest tabs.
const USAGE_NAMED = 3;      // projects named in the strip; the rest show as "+N"
const LIMIT_HOT_PCT = 80;   // the limit turns red from here

function pct(share) {
  const v = share * 100;
  return v < 1 ? "<1%" : Math.round(v) + "%";
}

function weekTime(ts) {
  return new Date(ts * 1000).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
}

function usageBar(projects) {
  return `<span class="ubar">${projects.map(p =>
    `<span style="width:${(p.share * 100).toFixed(2)}%;background:${esc(p.color || "#6b7280")}" title="${esc(p.name)} ${pct(p.share)}"></span>`).join("")}</span>`;
}

function usageValue(u) {
  const limit = u.used_pct == null ? "" :
    `<span class="ulimit ${u.used_pct >= LIMIT_HOT_PCT ? "hot" : ""}" title="${u.limits_stale ? "Last reported over 30 min ago, by the last Claude tab that refreshed" : "As Claude Code reports it"}">${Math.round(u.used_pct)}% of limit</span>`;
  const named = u.projects.slice(0, USAGE_NAMED)
    .map(p => `<span class="uname">${badge(p, "sm")}${esc(p.name)} <b>${pct(p.share)}</b></span>`).join("");
  const more = u.projects.length > USAGE_NAMED ? `<span class="umore">+${u.projects.length - USAGE_NAMED}</span>` : "";
  return `${limit}${usageBar(u.projects)}${named}${more}<span class="ureset">resets ${weekTime(u.resets_at)}</span>`;
}

function usageMeta(name) {
  return S.data.usage.projects.find(p => p.name === name) || meta(name);
}

function usageRow(s) {
  const p = usageMeta(s.project);
  const body = `<span class="ktag" style="${projectStyle(p)}">${badge(p, "sm")}${esc(s.project)}</span>
    <span class="utitle">${esc(s.title)}</span><span class="n">${pct(s.share)}</span>`;
  return s.live
    ? `<button class="ddopt urow" data-go="${esc(s.session_id)}" title="Go to tab">${body}</button>`
    : `<div class="ddopt urow closed" title="Tab closed">${body}</div>`;
}

function usageMenu(u) {
  const models = u.models.map(m => `${esc(m.name)} ${pct(m.share)}`).join(" · ");
  return `<div class="uhead">Biggest tabs since ${weekTime(u.since)}</div>${u.sessions.map(usageRow).join("")}
    <div class="ddsep"></div><div class="unote">By model: ${models}</div>
    <div class="unote">Shares are estimated from API prices per model. Anthropic does not publish how the weekly limit counts.</div>`;
}

function renderUsage() {
  const el = document.getElementById("usage");
  const u = S.data.usage;
  if (!el) return;
  if (!u || u.error || !u.projects || !u.projects.length) {
    el.innerHTML = u && u.error ? `<span class="unote">${esc(u.error)}</span>` : "";
    return;
  }
  el.innerHTML = dropdown("usage", "This week", usageValue(u), usageMenu(u));
}
