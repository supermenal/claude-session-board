"""Decide which project a session belongs to.

Order: your manual override, then the session's folder (a folder listed in
projects.json maps straight to its project), then a cached Haiku classification
of the session title. Sessions waiting for classification show as "Sorting...".

With no projects.json (a fresh install), every session is grouped by the folder
Claude was started in, and nothing is sent to Haiku.
"""
import json
import os
import queue
import subprocess
import threading
import time

from board import store

CONFIG_PATH = os.path.join(store.STATE_DIR, "projects.json")   # your own file, never in the app folder
HOME_DIR = os.path.expanduser("~")
HOME_LABEL = "Home folder"
CLASSIFIER_CWD = os.path.join(store.STATE_DIR, "classifier")
CLASSIFY_TIMEOUT_S = 90
PENDING = "Sorting..."
UNSORTED = "Unsorted"

_jobs = queue.Queue()
_queued = set()
_lock = threading.Lock()


def load_config():
    try:
        with open(CONFIG_PATH) as fh:
            config = json.load(fh)
    except FileNotFoundError:
        config = {}
    except json.JSONDecodeError as exc:
        store.log(f"projects.json is not valid JSON, grouping by folder instead: {exc}")
        config = {}
    config["projects"] = config.get("projects") or []
    for project in config["projects"]:
        project["cwd"] = [os.path.expanduser(p) for p in project.get("cwd", [])]
    return config


def project_names(config, on_board=()):
    """Every project a session can be moved to: configured ones, then folders on the board."""
    configured = [p["name"] for p in config["projects"]]
    extra = sorted({n for n in on_board if n not in configured and n not in (PENDING, UNSORTED)})
    return configured + extra + [UNSORTED]


def new_tab_settings(config):
    """The header's new-tab button: its label and the folder Claude starts in."""
    wanted = config.get("new_tab") or {}
    return {"label": wanted.get("label") or "New Claude tab",
            "folder": os.path.expanduser(wanted.get("folder") or "~")}


def folder_project(cwd):
    """Project name for a fresh install: the folder Claude was started in."""
    path = (cwd or "").rstrip(os.sep)
    if not path or path == HOME_DIR:
        return HOME_LABEL
    return os.path.basename(path)


def _match_cwd(config, cwd):
    for project in config["projects"]:
        if any(cwd == p or cwd.startswith(p + os.sep) for p in project["cwd"]):
            return project["name"]
    return None


BATCH_WAIT_S = 1.5


def _prompt(config, items):
    lines = [f"- {p['name']}: {p['hint']}" for p in config["projects"]]
    sessions = [
        f"{i}. Title: {title} | Latest request: {last_prompt[:200]}"
        for i, (_sid, title, last_prompt) in enumerate(items, 1)
    ]
    return (
        "Classify each work session into exactly one project.\n"
        "Projects:\n" + "\n".join(lines) + "\n\n"
        "Sessions:\n" + "\n".join(sessions) + "\n\n"
        "Reply with one line per session, formatted exactly as `<number>: <project name>`, "
        "project names copied exactly from the list. No other words."
    )


def _match_name(config, text):
    names = sorted((p["name"] for p in config["projects"]), key=len, reverse=True)
    lowered = (text or "").lower()
    for name in names:
        if name.lower() in lowered:
            return name
    return UNSORTED


def _parse_answer(config, text, count):
    found = {}
    for line in (text or "").splitlines():
        head, sep, tail = line.strip().strip("`*- ").partition(":")
        if sep and head.strip().isdigit():
            found[int(head)] = _match_name(config, tail)
    return [found.get(i, UNSORTED) for i in range(1, count + 1)]


def _classify_batch(config, items):
    os.makedirs(CLASSIFIER_CWD, exist_ok=True)
    res = subprocess.run(
        ["claude", "-p", "--model", "haiku", _prompt(config, items)],
        cwd=CLASSIFIER_CWD, capture_output=True, text=True, timeout=CLASSIFY_TIMEOUT_S,
    )
    if res.returncode != 0:
        store.log(f"classify failed rc={res.returncode}: {res.stderr.strip()[:300]}")
        return [UNSORTED] * len(items)
    return _parse_answer(config, res.stdout, len(items))


def _drain():
    items = [_jobs.get()]
    time.sleep(BATCH_WAIT_S)
    while not _jobs.empty():
        items.append(_jobs.get_nowait())
    return items


def _worker():
    while True:
        items = _drain()
        try:
            labels = _classify_batch(load_config(), items)
        except (subprocess.TimeoutExpired, OSError) as exc:
            store.log(f"classify error for {len(items)} sessions: {exc}")
            labels = [UNSORTED] * len(items)
        cache = store.load("classify-cache.json")
        fresh = {sid: {"title": title, "project": label}
                 for (sid, title, _lp), label in zip(items, labels)}
        store.save("classify-cache.json", {**cache, **fresh})
        with _lock:
            _queued.difference_update(fresh)


def start_worker():
    threading.Thread(target=_worker, daemon=True).start()


def project_for(config, row):
    """Return the project for a session row, queueing a classification if needed."""
    override = store.load("overrides.json").get(row["session_id"])
    if override:
        return override
    by_cwd = _match_cwd(config, row["cwd"])
    if by_cwd:
        return by_cwd
    if not config["projects"]:
        return folder_project(row["cwd"])
    if row.get("is_new"):
        return PENDING   # nothing to sort on before your first message
    cached = store.load("classify-cache.json").get(row["session_id"])
    if cached and cached.get("title") == row["title"]:
        return cached["project"]
    with _lock:
        if row["session_id"] not in _queued:
            _queued.add(row["session_id"])
            _jobs.put((row["session_id"], row["title"], row["last_prompt"]))
    return cached["project"] if cached else PENDING
