"""Keep every Claude tab on the board when it closes.

The board remembers each live tab in known.json. When one disappears without being parked
(Mac restart, iTerm2 quit, tab closed), it becomes a Parked card with Resume, so a restart
never wipes the board. Tabs you delete on the board are the exception. Conversations themselves always survive in Claude's transcripts.
"""
import os
import time

from board import sessions, store

KNOWN = "known.json"
PARKED = "parked.json"
DELETED = "deleted.json"
DELETED_GRACE_S = 600   # a snapshot that started before the tab closed can still list it
STATE_ORDER = {"needs_you": 0, "running": 1, "done": 2}


def _card(row):
    return {"session_id": row["session_id"], "pid": row["pid"], "cwd": row["cwd"], "title": row["title"],
            "project": row["project"], "note": row["action"] or row["tldr"],
            "state_when_parked": row["state"]}


def _resumable(row):
    """A tab with a conversation on disk (an empty new tab has nothing to resume)."""
    return bool(row["tty"]) and os.path.exists(sessions.transcript_path(row["cwd"], row["session_id"]))


def _fresh(deleted, now):
    return {sid: at for sid, at in deleted.items() if now - at < DELETED_GRACE_S}


def mark_deleted(session_id):
    """You deleted this tab on the board, so its closing is not a reason to keep a card."""
    now = time.time()
    store.update(DELETED, lambda d: {**_fresh(d, now), session_id: now})


def sync(rows):
    """Park tabs that vanished since the last snapshot, then remember the current ones.

    A tab whose process is still alive under a new session id (after /clear or /resume)
    was replaced, not closed, so it is not parked.
    """
    known = store.load(KNOWN)
    live_ids = {r["session_id"] for r in rows}
    live_pids = {r["pid"] for r in rows}
    parked = store.load(PARKED)
    deleted = _fresh(store.load(DELETED), time.time())
    gone = [card for sid, card in known.items()
            if sid not in live_ids and sid not in parked and sid not in deleted
            and card.get("pid") not in live_pids]
    if gone:
        now = time.time()
        gone.sort(key=lambda c: STATE_ORDER.get(c["state_when_parked"], 3))   # stable: keeps board order
        cards = {c["session_id"]: {**c, "parked_at": now, "closed": True} for c in gone}
        store.update(PARKED, lambda p: {**p, **{k: v for k, v in cards.items() if k not in p}})
        store.log(f"tabs closed, kept as parked cards: {', '.join(c['title'] for c in gone)}")
    current = {r["session_id"]: _card(r) for r in rows if _resumable(r)}
    if current != known:
        store.save(KNOWN, current)
    return [c["session_id"] for c in gone]
