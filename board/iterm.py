"""Drive iTerm2 through AppleScript: jump to a tab, close it, open a resume tab.

Tabs are found by their terminal device (tty), which `ps` gives us for every
Claude process. Inputs are validated by the caller; values are passed to
AppleScript as arguments, never pasted into the script text.
"""
import subprocess

from board import store

OSA_TIMEOUT_S = 15
FOCUS_TIMEOUT_S = 3

FIND_AND_SELECT = '''
on run argv
  set wanted to item 1 of argv
  tell application "iTerm2"
    repeat with w in windows
      repeat with t in tabs of w
        repeat with s in sessions of t
          if tty of s is wanted then
            tell w to select
            tell t to select
            tell s to select
            activate
            return "ok"
          end if
        end repeat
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
    repeat with w in windows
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
_last_focus_error = None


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


def focus(tty):
    return _run(FIND_AND_SELECT, tty) == "ok"


def close(tty):
    return _run(FIND_AND_CLOSE, tty) == "ok"


def open_tab(command):
    return _run(OPEN_TAB_WITH_COMMAND, command) == "ok"
