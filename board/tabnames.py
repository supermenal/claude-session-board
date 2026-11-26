"""Your own iTerm2 tab names win over Claude's titles on the board.

Rename a tab in iTerm2 (double-click its title) and its card takes that name. Claude's
title stays the one used to sort the session into a project. The name is remembered per
conversation, so it survives Park, Resume and a restart, where the new tab starts with
Claude's title again. Clearing the name in that same tab brings Claude's title back.
A tab is told apart by its Claude process id: terminal devices (ttys) get reused.
"""
import time

from board import iterm, store

NAMES = "tab-names.json"
FORGET_AFTER_DAYS = 30
TOUCH_EVERY_S = 86400


def _remembered(saved, live, row):
    """The name to show for a row, and the entry to keep for it (None = forget)."""
    entry = saved.get(row["session_id"])
    own = live.get(row["tty"]) if live is not None and row["tty"] else None
    if own:
        keep = entry if entry and entry.get("name") == own and entry.get("pid") == row["pid"] else None
        return own, keep or {"name": own, "pid": row["pid"], "at": time.time()}
    if entry and live is not None and entry.get("pid") == row["pid"]:
        return None, None   # you cleared the name in the tab where you set it
    return (entry.get("name") if entry else None), entry


def apply(rows):
    """Put your tab names on the rows (after the project sort) and remember them."""
    live = iterm.tab_names()
    saved = store.load(NAMES)
    now = time.time()
    kept = {sid: e for sid, e in saved.items() if now - e.get("at", 0) < FORGET_AFTER_DAYS * 86400}
    for row in rows:
        name, entry = _remembered(saved, live, row)
        if entry is None:
            kept.pop(row["session_id"], None)
        else:
            if now - entry.get("at", 0) > TOUCH_EVERY_S:
                entry = {**entry, "at": now}   # still in use: do not forget it
            kept[row["session_id"]] = entry
        if name:
            row["claude_title"], row["title"] = row["title"], name
    if kept != saved:
        store.save(NAMES, kept)
