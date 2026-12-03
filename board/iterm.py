"""Drive iTerm2 through AppleScript: jump to a tab, close it, open a resume tab.

Tabs are found by their terminal device (tty), which `ps` gives us for every
Claude process. Inputs are validated by the caller; values are passed to
AppleScript as arguments, never pasted into the script text.
"""
import subprocess
import threading
import time

from board import store

OSA_TIMEOUT_S = 15
FOCUS_TIMEOUT_S = 3
NAMES_EVERY_S = 10
NAME_SEP = "\x1f"   # a character no tab name contains

# Windows are found by id, never by position: their order changes as you switch between them,
# and a lookup by position then lands on the wrong window or fails ("Invalid index").
# iTerm2 comes to the front first, then the window, tab and pane are picked, and the script
# checks the right tab really is in front before saying ok (macOS sometimes ignores the first try).
FIND_AND_SELECT = '''
on run argv
  set wanted to item 1 of argv
  tell application "iTerm2"
    set winIds to id of every window
    repeat with k from 1 to count of winIds
      set w to window id (item k of winIds)
      set ttys to tty of every session of every tab of w
      repeat with i from 1 to count of ttys
        if (item i of ttys) contains wanted then
          set t to tab i of w
          repeat with attempt from 1 to 4
            activate
            tell w to select
            tell t to select
            repeat with s in sessions of t
              if tty of s is wanted then tell s to select
            end repeat
            delay 0.1
            if frontmost and (id of current window) is (id of w) and (tty of current session of current window) is wanted then return "ok " & attempt
          end repeat
          return "unsure"
        end if
      end repeat
    end repeat
  end tell
  return "missing"
end run
'''

FIND_AND_CLOSE = '''
on run argv
  set wanted to item 1 of argv
  tell application "iTerm2"
    set winIds to id of every window
    repeat with k from 1 to count of winIds
      set w to window id (item k of winIds)
      repeat with t in tabs of w
        repeat with s in sessions of t
          if tty of s is wanted then
            tell s to close
            return "ok"
          end if
        end repeat
      end repeat
    end repeat
  end tell
  return "missing"
end run
'''

OPEN_TAB_WITH_COMMAND = '''
on run argv
  set cmd to item 1 of argv
  tell application "iTerm2"
    activate
    if (count of windows) is 0 then
      set w to (create window with default profile)
    else
      set w to current window
      tell w to create tab with default profile
    end if
    tell current session of w to write text cmd
  end tell
  return "ok"
end run
'''

FOCUSED_TTY = '''
if application "iTerm2" is running then
  tell application "iTerm2"
    if frontmost and (count of windows) > 0 then return tty of current session of current tab of current window
  end tell
end if
return ""
'''
# Names you typed yourself (double-click a tab title in iTerm2) live in tab.titleOverride.
# Claude's own live title is a different field, so the two never mix.
TAB_NAMES = '''
if application "iTerm2" is not running then return ""
set sep to character id 31
tell application "iTerm2"
  set out to ""
  set winIds to id of every window
  repeat with k from 1 to count of winIds
    set w to window id (item k of winIds)
    repeat with t in tabs of w
      repeat with s in sessions of t
        tell s to set custom to (variable named "tab.titleOverride")
        if custom is not missing value and custom is not "" then set out to out & (tty of s) & sep & custom & linefeed
      end repeat
    end repeat
  end repeat
  return out
end tell
'''
_last_focus_error = None
_focus_lock = threading.Lock()   # two quick clicks on Go to tab run one after the other, never interleaved
_names = {"asked_at": 0, "value": None, "error": None}


def _run(script, arg):
    res = subprocess.run(
        ["osascript", "-e", script, arg],
        capture_output=True, text=True, timeout=OSA_TIMEOUT_S,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "osascript failed")
    return res.stdout.strip()



def focused_tty():
    """The tty of the iTerm2 tab you are looking at, or None when iTerm2 is not in front.

    Checking "is running" first means this never launches iTerm2 by itself.
    """
    global _last_focus_error
    try:
        res = subprocess.run(["osascript", "-e", FOCUSED_TTY], capture_output=True, text=True,
                             timeout=FOCUS_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        res = None
    error = None if res and res.returncode == 0 else (res.stderr.strip() if res else "timed out")
    if error and error != _last_focus_error:   # log each new problem once, not every 3 seconds
        store.log(f"focused tab check failed: {error}")
    _last_focus_error = error
    return (res.stdout.strip() or None) if not error else None


def tab_names():
    """Tab names you set yourself in iTerm2, as {tty: name}. None if iTerm2 never answered.

    Asked at most every 10 seconds (each ask costs iTerm2 about 0.4s), and the last answer
    is kept when iTerm2 is slow, so names never flicker.
    """
    if time.time() - _names["asked_at"] < NAMES_EVERY_S:
        return _names["value"]
    _names["asked_at"] = time.time()
    try:
        res = subprocess.run(["osascript", "-e", TAB_NAMES], capture_output=True, text=True,
                             timeout=FOCUS_TIMEOUT_S)
        error = None if res.returncode == 0 else (res.stderr.strip() or "osascript failed")
    except subprocess.TimeoutExpired:
        error = "timed out"
    if error:
        if error != _names["error"]:   # log each new problem once
            store.log(f"tab names check failed: {error}")
        _names["error"] = error
        return _names["value"]
    _names["error"] = None
    names = {}
    for line in res.stdout.splitlines():
        tty, sep, name = line.partition(NAME_SEP)
        if sep and name.strip():
            names[tty] = name.strip()
    _names["value"] = names
    return names


def focus(tty):
    """Bring the tab on this tty to the front. True once it is checked to be in front."""
    with _focus_lock:
        answer = _run(FIND_AND_SELECT, tty)
    if answer == "missing":
        return False
    tries = answer.split()[-1]
    if answer == "unsure":
        store.log(f"go: picked {tty} but could not confirm it came to the front after 4 tries")
    elif tries != "1":
        store.log(f"go: {tty} came to the front on try {tries}")
    return True


def close(tty):
    return _run(FIND_AND_CLOSE, tty) == "ok"


def open_tab(command):
    return _run(OPEN_TAB_WITH_COMMAND, command) == "ok"
