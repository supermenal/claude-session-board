// Desktop alerts when a Claude tab finishes: project, title and the key line.
// Clicking one jumps to that tab. Runs in the always-open board window (Chrome notifications).
const NOTIFY_PREF = "sb-notify";
const MAX_BODY_CHARS = 240;
const N = { prev: null };   // session id -> state at the previous poll

function alertsSupported() { return "Notification" in window; }
function alertsOn() {
  return alertsSupported() && Notification.permission === "granted" && pref(NOTIFY_PREF, "on") === "on";
}

function finishedSince(prev, sessions) {
  return sessions.filter(s => prev[s.session_id] === "running"
    && (s.state === "done" || s.state === "needs_you") && !s.in_front);
}

function alertFor(s) {
  const p = meta(s.project);
  const need = s.state === "needs_you";
  const head = `${need ? "🔴 Needs you" : "✅ Done"} · ${p.icon ? p.icon + " " : ""}${s.project}`;
  const line = need ? `You: ${s.action || "answer Claude"}` : (s.tldr || "Finished");
  const n = new Notification(head, { body: `${s.title}\n${line}`.replace(/[`*]/g, "").slice(0, MAX_BODY_CHARS), tag: s.session_id });
  n.onclick = () => { window.focus(); act("go", { session_id: s.session_id }); n.close(); };
}

function checkFinished(data) {
  const sessions = data.sessions || [];
  if (N.prev && alertsOn()) finishedSince(N.prev, sessions).forEach(alertFor);
  N.prev = Object.fromEntries(sessions.map(s => [s.session_id, s.state]));
}

function bellLabel() {
  if (!alertsSupported()) return "";
  if (Notification.permission === "denied") return "🔕 Alerts blocked";
  return alertsOn() ? "🔔 Alerts on" : "🔕 Alerts off";
}

function renderBell() {
  const b = document.getElementById("bell");
  const label = bellLabel();
  b.style.display = label ? "" : "none";
  b.textContent = label;
  b.title = alertsSupported() && Notification.permission === "denied"
    ? "Chrome blocks alerts for this page: click the icon left of the address, then allow Notifications"
    : "A desktop alert each time a Claude tab finishes. Click to turn on or off";
}

async function toggleAlerts() {
  if (!alertsSupported() || Notification.permission === "denied") return renderBell();
  if (Notification.permission !== "granted") {
    if (await Notification.requestPermission() !== "granted") return renderBell();
    savePref(NOTIFY_PREF, "on");
  } else {
    savePref(NOTIFY_PREF, pref(NOTIFY_PREF, "on") === "on" ? "off" : "on");
  }
  renderBell();
  if (alertsOn()) {
    new Notification("🔔 Session Board alerts are on", {
      body: "You'll get one each time a Claude tab finishes, with its project and key line. Click it to jump to the tab.",
    });
  }
}
