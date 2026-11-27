"""What the board buttons do: go to a tab, park it, resume it, move it."""
import os
import re
import shlex
import signal
import subprocess
import time

from board import closed, iterm, projects, seen, snapshot, store

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
EXIT_WAIT_S = 6


class ActionError(Exception):
    """A user-facing reason an action could not run."""


def _require_id(session_id):
    if not isinstance(session_id, str) or not UUID_RE.match(session_id):
        raise ActionError("Bad session id")
    return session_id


def _require_live(session_id):
    row = snapshot.live_row(_require_id(session_id))
    if not row:
        raise ActionError("That session is no longer running")
    return row


def go(body):
    row = _require_live(body.get("session_id"))
    if not row["tty"]:
        raise ActionError("This session has no terminal tab (background session)")
    if not iterm.focus(row["tty"]):
        raise ActionError("Could not find that tab in iTerm2")
    seen.mark(row["session_id"])
    return "Opened"


def _is_claude(pid):
    res = subprocess.run(["ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True)
    return res.stdout.strip().endswith("claude")


def _stop_claude(pid):
    if not _is_claude(pid):
        return
    os.kill(pid, signal.SIGTERM)
    deadline = time.time() + EXIT_WAIT_S
    while time.time() < deadline and _is_claude(pid):
        time.sleep(0.3)
    if _is_claude(pid):
        raise ActionError("Claude did not exit, tab left open")


def _closable(body, verb):
    row = _require_live(body.get("session_id"))
    if row["auto_state"] == "running":
        raise ActionError(f"Still working, {verb} it once it is done")
    return row


def _close_tab(row):
    _stop_claude(row["pid"])
    if row["tty"]:
        iterm.close(row["tty"])


def park(body):
    row = _closable(body, "park")
    entry = {
        "session_id": row["session_id"], "cwd": row["cwd"], "title": row["title"],
        "project": row["project"], "note": row["action"] or row["tldr"],
        "state_when_parked": row["state"], "parked_at": time.time(),
    }
    store.update("parked.json", lambda p: {**p, row["session_id"]: entry})
    _close_tab(row)
    store.log(f"parked {row['session_id']} ({row['title']})")
    return "Parked"


def delete(body):
    """Close the tab and leave no card. The conversation stays in claude --resume."""
    row = _closable(body, "delete")
    closed.mark_deleted(row["session_id"])
    _close_tab(row)
    store.log(f"deleted {row['session_id']} ({row['title']})")
    return "Deleted (still in claude --resume)"


def resume(body):
    session_id = body.get("session_id")
    parked = store.load("parked.json")
    entry = parked.get(_require_id(session_id))
    if not entry:
        raise ActionError("Not in the parked list")
    if not os.path.isdir(entry["cwd"]):
        raise ActionError(f"Folder is gone: {entry['cwd']}")
    command = f"cd {shlex.quote(entry['cwd'])} && claude --resume {session_id}"
    iterm.open_tab(command)
    store.update("parked.json", lambda p: {k: v for k, v in p.items() if k != session_id})
    store.log(f"resumed {session_id}")
    return "Resumed in a new tab"



def new_tab(body):
    """Open a fresh iTerm2 tab that starts Claude in your chosen folder (home by default)."""
    folder = projects.new_tab_settings(projects.load_config())["folder"]
    if not os.path.isdir(folder):
        raise ActionError(f"Folder not found: {folder}")
    iterm.open_tab(f"cd {shlex.quote(folder)} && claude")
    store.log(f"opened a new Claude tab in {folder}")
    return "New Claude tab opened in iTerm"


def _known_projects():
    """Projects a card can be moved or ranked into: configured ones plus folders on the board."""
    on_board = snapshot.latest().get("project_names", [])
    return set(projects.project_names(projects.load_config())) | set(on_board) | {projects.PENDING}


def forget(body):
    session_id = body.get("session_id")
    parked = store.load("parked.json")
    if _require_id(session_id) not in parked:
        raise ActionError("Not in the parked list")
    store.update("parked.json", lambda p: {k: v for k, v in p.items() if k != session_id})
    return "Deleted (still in claude --resume)"


def move(body):
    session_id, project = body.get("session_id"), body.get("project")
    if project not in _known_projects() or project == projects.PENDING:
        raise ActionError("Unknown project")
    overrides = store.load("overrides.json")
    store.save("overrides.json", {**overrides, _require_id(session_id): project})
    return f"Moved to {project}"


MAX_RANKED = 500
MANUAL_STATES = {"needs_you", "done"}


def _pin(session_id, parked):
    """Where a card sits when you drop it: its column and its latest activity."""
    row = snapshot.live_row(session_id)
    if row:
        return {"state": row["state"], "last_active": row["last_active"]}
    if session_id in parked:
        return {"state": "parked", "last_active": parked[session_id].get("parked_at", 0)}
    return None


def _pins(order, ids, merged):
    parked = store.load("parked.json")
    fresh = {sid: pin for sid in ids if (pin := _pin(sid, parked))}
    keep = set(merged)
    return {sid: pin for sid, pin in {**order.get("pins", {}), **fresh}.items() if sid in keep}


def rank(body):
    """Save your drag-and-drop order. The dropped list goes first, the rest keep their order.

    Session positions are pinned to the column and activity at drop time (see snapshot.held_rank).
    """
    kind, ids = body.get("kind"), body.get("ids")
    if kind not in ("sessions", "projects") or not isinstance(ids, list) or len(ids) > MAX_RANKED:
        raise ActionError("Bad order")
    if kind == "sessions":
        ids = [_require_id(i) for i in ids]
    else:
        names = _known_projects()
        if any(i not in names for i in ids):
            raise ActionError("Unknown project in order")
    order = store.load("order.json")
    dropped = set(ids)
    merged = (ids + [x for x in order.get(kind, []) if x not in dropped])[:MAX_RANKED]
    new_order = {**order, kind: merged}
    if kind == "sessions":
        new_order["pins"] = _pins(order, ids, merged)
    store.save("order.json", new_order)
    return "Order saved"


def set_state(body):
    """Move a card between Needs you and Done by hand. It holds until Claude replies again."""
    row = _require_live(body.get("session_id"))
    state = body.get("state")
    if state not in MANUAL_STATES:
        raise ActionError("Only Needs you and Done can be set by hand")
    if row["auto_state"] == "running":
        raise ActionError("Still working, it moves by itself when done")
    overrides = store.load("state-overrides.json")
    entry = {"state": state, "last_active": row["last_active"]}
    store.save("state-overrides.json", {**overrides, row["session_id"]: entry})
    if state == "done":
        seen.mark(row["session_id"])   # you decided it is done, so you have checked it
    return "Moved to " + ("Needs you" if state == "needs_you" else "Done")


def mark_checked(body):
    row = _require_live(body.get("session_id"))
    seen.check(row["session_id"])
    return "Marked as checked"


def keep_new(body):
    row = _require_live(body.get("session_id"))
    seen.keep_new(row["session_id"])
    return "Back to New. It stays New until you click ✓ Checked"


ACTIONS = {"go": go, "park": park, "delete": delete, "resume": resume, "forget": forget, "move": move,
           "rank": rank, "set_state": set_state, "new_tab": new_tab,
           "mark_checked": mark_checked, "keep_new": keep_new}
