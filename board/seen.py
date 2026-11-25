"""Which finished sessions you have looked at since Claude's last reply.

A session counts as checked when it was seen after its last message: you clicked Go to tab,
sat on that tab in iTerm2 with iTerm2 in front, marked it done, or clicked "Checked".
You can also mark a card New again to come back to it. That stays until you click Checked:
passing by the tab does not clear it.
"""
import time

from board import store

SEEN = "seen.json"
KEPT = "kept-new.json"


def load():
    return {"seen": store.load(SEEN), "kept": store.load(KEPT)}


def mark(session_id):
    """Seen in passing (Go to tab, tab in front, Mark done). Does not clear a kept New."""
    store.update(SEEN, lambda seen: {**seen, session_id: time.time()})


def check(session_id):
    """You clicked Checked: seen now, and any New you kept is cleared."""
    store.update(KEPT, lambda kept: {k: v for k, v in kept.items() if k != session_id})
    mark(session_id)


def keep_new(session_id):
    store.update(KEPT, lambda kept: {**kept, session_id: time.time()})


def is_kept(marks, row):
    return row["session_id"] in marks["kept"]


def is_checked(marks, row):
    return not is_kept(marks, row) and marks["seen"].get(row["session_id"], 0) >= row["last_active"]


def needs_mark(marks, row):
    """True when a passing look should record a check (never for a New you kept)."""
    return not is_kept(marks, row) and not is_checked(marks, row)
