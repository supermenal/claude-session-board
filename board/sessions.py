"""Collect live Claude Code sessions and summarise each one.

Source of truth is `claude agents --json` (Claude Code's own list of running
sessions). Each session is enriched from its transcript: the AI title, the last
prompt, the first line of the last answer (a leading "TLDR:" is stripped),
and any "You need to:" line.
"""
import glob
import json
import os
import subprocess
import time
from datetime import datetime

TRANSCRIPTS_ROOT = os.path.expanduser("~/.claude/projects")
TAIL_BYTES = 600_000
AGENTS_TIMEOUT_S = 20
NEEDS_YOU_MARKER = "you need to:"
RUNNING_STATUSES = {"busy", "shell"}
WAITING_STATUSES = {"waiting", "blocked", "permission", "needs_input", "asking"}
NEW_TAB_TITLE = "New session"
NEW_TAB_ACTION = "Write your first message"

_transcript_cache = {}


def list_live_sessions(exclude_cwd):
    """Return Claude's live sessions, minus the board's own classifier runs."""
    out = subprocess.run(
        ["claude", "agents", "--json"],
        capture_output=True, text=True, timeout=AGENTS_TIMEOUT_S, check=True,
    ).stdout
    if not out.strip():
        raise RuntimeError("claude agents returned nothing")   # never read silence as "no tabs open"
    sessions = json.loads(out)
    return [s for s in sessions if s.get("cwd") != exclude_cwd]


def tty_of(pid):
    """Return the terminal device of a process, e.g. /dev/ttys012, or None."""
    res = subprocess.run(["ps", "-o", "tty=", "-p", str(pid)], capture_output=True, text=True)
    tty = res.stdout.strip()
    if not tty or tty == "??":
        return None
    return tty if tty.startswith("/dev/") else f"/dev/{tty}"


def transcript_path(cwd, session_id):
    """Claude's transcript file for a session.

    Claude names the folder after the session's working folder. Folders with spaces or
    symbols get a name we do not guess, so fall back to finding the file by its unique id.
    """
    slug = cwd.replace("/", "-").replace(".", "-")
    path = os.path.join(TRANSCRIPTS_ROOT, slug, f"{session_id}.jsonl")
    if os.path.exists(path):
        return path
    found = glob.glob(os.path.join(TRANSCRIPTS_ROOT, "*", f"{session_id}.jsonl"))
    return found[0] if found else path


def _read_tail_lines(path):
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        fh.seek(max(0, size - TAIL_BYTES))
        lines = fh.read().decode("utf-8", "ignore").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines


def _text_blocks(entry):
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []
    return [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]


def _tool_uses(entry):
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return []
    return [c for c in content if isinstance(c, dict) and c.get("type") == "tool_use"]


def _parse_transcript(path):
    title, last_prompt, last_text, open_question, last_ts = None, None, None, False, None
    for line in _read_tail_lines(path):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = entry.get("type")
        if kind in ("user", "assistant") and entry.get("timestamp"):
            last_ts = entry["timestamp"]
        if kind == "ai-title":
            title = entry.get("aiTitle") or title
        elif kind == "custom-title":
            title = entry.get("customTitle") or title
        elif kind == "last-prompt":
            last_prompt = entry.get("lastPrompt") or last_prompt
        elif kind == "assistant":
            texts = [t.strip() for t in _text_blocks(entry) if t.strip()]
            if texts:
                last_text = texts[-1]
            if any(u.get("name") == "AskUserQuestion" for u in _tool_uses(entry)):
                open_question = True
        elif kind == "user" and open_question:
            content = (entry.get("message") or {}).get("content")
            if isinstance(content, list) and any(
                isinstance(c, dict) and c.get("type") == "tool_result" for c in content
            ):
                open_question = False
    return {
        "title": title,
        "last_prompt": last_prompt,
        "last_text": last_text,
        "open_question": open_question,
        "last_message_at": _epoch(last_ts),
    }


def _epoch(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() if iso else None
    except ValueError:
        return None


def summarise_transcript(cwd, session_id):
    """Parse a transcript tail once per file size; cached between polls."""
    path = transcript_path(cwd, session_id)
    if not os.path.exists(path):
        return {"title": None, "last_prompt": None, "last_text": None,
                "open_question": False, "last_message_at": None, "last_active": None}
    stat = os.stat(path)
    cached = _transcript_cache.get(path)
    if cached and cached[0] == stat.st_size:
        return cached[1]
    parsed = _parse_transcript(path)
    info = {**parsed, "last_active": parsed["last_message_at"] or stat.st_mtime}
    _transcript_cache[path] = (stat.st_size, info)
    return info


def _clean_line(text):
    line = text.strip().splitlines()[0] if text and text.strip() else ""
    line = line.replace("**", "").strip()
    for prefix in ("TLDR:", "TL;DR:", "TLDR -"):
        if line.upper().startswith(prefix):
            line = line[len(prefix):]
    return line.strip()


def _action_line(text):
    for line in (text or "").splitlines():
        if NEEDS_YOU_MARKER in line.lower():
            idx = line.lower().index(NEEDS_YOU_MARKER) + len(NEEDS_YOU_MARKER)
            return line[idx:].replace("**", "").strip(" :`")
    return None


def derive_state(status, info):
    """Map Claude's status + the last answer to running / needs_you / done."""
    if status in RUNNING_STATUSES:
        return "running", None
    if info.get("last_message_at") is None:   # a tab you just opened: Claude waits for you
        return "needs_you", NEW_TAB_ACTION
    if status in WAITING_STATUSES:
        return "needs_you", "Claude is waiting for your answer or permission"
    if info.get("open_question"):
        return "needs_you", "Answer the question Claude asked"
    action = _action_line(info.get("last_text"))
    if action:
        return "needs_you", action
    return "done", None


def describe(session):
    """Build the card row for one live session."""
    info = summarise_transcript(session["cwd"], session["sessionId"])
    state, action = derive_state(session.get("status"), info)
    is_new = info.get("last_message_at") is None
    return {
        "session_id": session["sessionId"],
        "pid": int(session["pid"]),
        "cwd": session["cwd"],
        "kind": session.get("kind"),
        "status": session.get("status"),
        "state": state,
        "action": action,
        "title": info["title"] or (NEW_TAB_TITLE if is_new else session.get("name") or "Untitled session"),
        "is_new": is_new,
        "last_prompt": (info["last_prompt"] or "")[:300],
        "tldr": _clean_line(info["last_text"])[:300],
        "last_active": info["last_active"] or int(session.get("startedAt", 0)) / 1000,
        "tty": tty_of(session["pid"]),
        "now": time.time(),
    }
