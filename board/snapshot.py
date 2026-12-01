"""Build the board snapshot in a background thread, every few seconds.

The snapshot is one flat, priority-ordered list of sessions plus the project
metadata (colour, icon, area). Both views (projects and kanban) are drawn from
it in the browser. Your drag-and-drop order and manual state moves live in
store files and are applied here.
"""
import threading
import time
import zlib

from board import closed, iterm, projects, seen, sessions, store, tabnames, usage

REFRESH_EVERY_S = 3
STALE_AFTER_DAYS = 3
STATE_RANK = {"needs_you": 0, "running": 1, "done": 2}
PRIVATE_TEXT = "Private session"
SAME_ACTIVITY_S = 1.0
FALLBACK_META = {
    projects.PENDING: {"icon": "⏳", "color": "#6b7280", "area": "work"},
    projects.UNSORTED: {"icon": "❔", "color": "#6b7280", "area": "work"},
}

# Folder projects (no projects.json) get a steady colour from this list. No red, blue, green
# or grey: those mean Needs you, Running, Done and Parked.
FOLDER_COLORS = ["#7c3aed", "#0e7490", "#be185d", "#4338ca", "#c2410c", "#0f766e", "#a21caf", "#0369a1"]

_latest = {"projects": [], "sessions": [], "parked": [], "error": "Loading..."}
_rows_by_id = {}
_ticket = 0
_stored_ticket = 0
_lock = threading.Lock()
_usage_error = None


def _meta(config, name):
    for p in config["projects"]:
        if p["name"] == name:
            return {k: p.get(k) for k in ("icon", "logo", "color", "ink", "area")}
    if name in FALLBACK_META:
        return {"logo": None, "ink": None, **FALLBACK_META[name]}
    color = FOLDER_COLORS[zlib.crc32(name.encode()) % len(FOLDER_COLORS)]
    icon = "🏠" if name == projects.HOME_LABEL else "📁"
    return {"logo": None, "ink": None, "icon": icon, "color": color, "area": "work"}


def _apply_manual_state(row, overrides):
    row["auto_state"], row["manual"] = row["state"], False
    ov = overrides.get(row["session_id"])
    if not ov or row["state"] == "running":
        return
    if abs(ov.get("last_active", 0) - row["last_active"]) < SAME_ACTIVITY_S:
        row["state"], row["manual"] = ov["state"], True


def held_rank(rank, pins, session_id, state, last_active):
    """Your drag position, or None once the card has moved on.

    A position holds while the card stays in the column you dropped it in and nothing new
    happened in that session since. A card that changes column or gets a new message
    loses it and lands on top of its column, freshest first.
    """
    pin = pins.get(session_id)
    if session_id not in rank or not pin or pin.get("state") != state:
        return None
    if last_active > pin.get("last_active", 0) + SAME_ACTIVITY_S:
        return None
    return rank[session_id]


def _session_key(rank, pins):
    """New (unchecked) cards first, then your dragged order, freshest first where you have none."""
    def key(row):
        faded = int(row["state"] == "done" and row["checked"])
        r = held_rank(rank, pins, row["session_id"], row["state"], row["last_active"])
        if r is None:
            return (faded, 0, STATE_RANK.get(row.get("state"), 3), -row.get("last_active", 0))
        return (faded, 1, r, 0)
    return key


def _parked_key(rank, pins):
    def key(entry):
        r = held_rank(rank, pins, entry["session_id"], "parked", entry.get("parked_at", 0))
        return (0, 0, -entry.get("parked_at", 0)) if r is None else (1, r, 0)
    return key


def _project_list(config, rows, parked, rank):
    names = {r["project"] for r in rows} | {e.get("project") for e in parked}
    private = set(config.get("private_projects", []))
    metas = []
    for name in names:
        members = [r for r in rows if r["project"] == name]
        urgency = min((STATE_RANK[r["state"]] for r in members), default=3)
        recent = max((r["last_active"] for r in members), default=0)
        metas.append({"name": name, "private": name in private, "_u": urgency, "_t": recent,
                      **_meta(config, name)})

    def key(m):
        r = rank.get(m["name"])
        return (0, m["_u"], -m["_t"]) if r is None else (1, r, 0)

    metas.sort(key=key)
    return [{k: v for k, v in m.items() if not k.startswith("_")} for m in metas]



def _mark_focused_tab(rows, marks, tty):
    """The finished tab you are looking at in iTerm2 counts as checked."""
    for row in rows:
        if tty and row["tty"] == tty and row["state"] != "running" and seen.needs_mark(marks, row):
            seen.mark(row["session_id"])
            return seen.load()
    return marks


def _masked(row, private):
    if row.get("project") not in private:
        return row
    return {**row, "title": PRIVATE_TEXT, "claude_title": None, "tldr": "", "last_prompt": "", "action": None, "note": ""}


def _project_by_folder(config, cwd):
    if not config["projects"]:
        return projects.folder_project(cwd)
    return projects._match_cwd(config, cwd) or projects.UNSORTED


def _usage(config, rows, private):
    """The week's split by project and tab. A failure here never blanks the board."""
    global _usage_error
    try:
        return usage.summary(config, {r["session_id"]: r for r in rows}, private, _meta, _project_by_folder)
    except Exception as exc:  # noqa: BLE001 - shown on the page, logged once per distinct error
        if repr(exc) != _usage_error:
            _usage_error = repr(exc)
            store.log(f"usage failed: {exc!r}")
        return {"error": "Usage could not be read"}


def build():
    config = projects.load_config()
    private = set(config.get("private_projects", []))
    overrides = store.load("state-overrides.json")
    order = store.load("order.json")
    session_rank = {sid: i for i, sid in enumerate(order.get("sessions", []))}
    pins = order.get("pins", {})
    project_rank = {name: i for i, name in enumerate(order.get("projects", []))}

    rows = []
    for raw in sessions.list_live_sessions(exclude_cwd=projects.CLASSIFIER_CWD):
        row = sessions.describe(raw)
        row["project"] = projects.project_for(config, row)
        _apply_manual_state(row, overrides)
        row["stale"] = row["state"] == "done" and (
            time.time() - row["last_active"] > STALE_AFTER_DAYS * 86400
        )
        rows.append(row)
    tabnames.apply(rows)   # your iTerm2 tab names, after the project sort used Claude's titles
    front_tty = iterm.focused_tty()
    marks = _mark_focused_tab(rows, seen.load(), front_tty)
    for row in rows:
        row["in_front"] = bool(front_tty) and row["tty"] == front_tty   # you are already looking at it
        row["checked"] = seen.is_checked(marks, row)
        row["kept_new"] = seen.is_kept(marks, row)
    rows.sort(key=_session_key(session_rank, pins))

    parked = list(store.load("parked.json").values())
    parked.sort(key=_parked_key(session_rank, pins))

    snapshot = {
        "generated_at": time.time(),
        "projects": _project_list(config, rows, parked, project_rank),
        "sessions": [_masked(r, private) for r in rows],
        "parked": [_masked(e, private) for e in parked],
        "project_names": projects.project_names(config, [r["project"] for r in rows]),
        "new_tab_label": projects.new_tab_settings(config)["label"],
        "stale_days": STALE_AFTER_DAYS,
        "usage": _usage(config, rows, private),
        "error": None,
    }
    return snapshot, {r["session_id"]: r for r in rows}


def refresh_now():
    """Rebuild immediately, so the page never redraws from data older than your last action.

    Each build takes a ticket when it starts. A slower build that started earlier (the 3-second
    loop) can finish later, so it is dropped instead of overwriting a newer snapshot.
    """
    global _latest, _rows_by_id, _ticket, _stored_ticket
    with _lock:
        _ticket += 1
        mine = _ticket
    snap, rows = build()
    with _lock:
        if mine <= _stored_ticket:
            return
        _latest, _rows_by_id, _stored_ticket = snap, rows, mine
        closed.sync(list(rows.values()))   # only the newest snapshot may decide a tab has closed


def _loop():
    global _latest
    while True:
        try:
            refresh_now()
        except Exception as exc:  # keep the board alive, show the error on screen
            store.log(f"snapshot failed: {exc!r}")
            with _lock:
                _latest = {**_latest, "error": f"Refresh failed: {exc}"}
        time.sleep(REFRESH_EVERY_S)


def start():
    threading.Thread(target=_loop, daemon=True).start()


def latest():
    with _lock:
        return _latest


def live_row(session_id):
    with _lock:
        return _rows_by_id.get(session_id)
