"""Small JSON state files kept outside git, in ~/.claude/session-board/ (your settings live there too)."""
import json
import os
import tempfile
import threading
import time

STATE_DIR = os.path.expanduser(os.environ.get("SESSION_BOARD_STATE", "~/.claude/session-board"))
LOG_PATH = os.path.join(STATE_DIR, "board.log")
_lock = threading.Lock()
_update_lock = threading.Lock()


def _path(name):
    return os.path.join(STATE_DIR, name)


def load(name):
    try:
        with open(_path(name)) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        log(f"corrupt state file {name}: {exc}")
        return {}


def save(name, data):
    """Write atomically so a crash never leaves half a file."""
    os.makedirs(STATE_DIR, exist_ok=True)
    with _lock:
        fd, tmp = tempfile.mkstemp(dir=STATE_DIR, suffix=".tmp")
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, _path(name))



def update(name, change):
    """Read, change and write one file without losing a concurrent update."""
    with _update_lock:
        save(name, change(load(name)))


def log(message):
    os.makedirs(STATE_DIR, exist_ok=True)
    with _lock, open(LOG_PATH, "a") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
