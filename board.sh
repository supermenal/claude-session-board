#!/usr/bin/env bash
# Start the Session Board server if it is not running, then open its window.
# Glossary: nohup = "no hangup" (keeps the server alive after this script ends),
# curl = "client URL" (fetches a web address; here it checks the server is up).
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${SESSION_BOARD_PORT:-47123}"
URL="http://127.0.0.1:${PORT}/"
STATE="${SESSION_BOARD_STATE:-$HOME/.claude/session-board}"
mkdir -p "$STATE"

is_up() { curl -s -o /dev/null -m 1 "${URL}api/state"; }
has_app() {   # has_app <name> <bundle id>
  [ -d "/Applications/$1.app" ] || [ -d "$HOME/Applications/$1.app" ] ||
    [ -n "$(mdfind "kMDItemCFBundleIdentifier == '$2'" 2>/dev/null | head -1)" ]
}

if ! is_up; then
  # Started from inside a Claude tab, the server would inherit that session's variables
  # (its messaging token, "child session" marker). The board is its own process: drop them.
  for v in $(compgen -e | grep -E '^CLAUDE'); do unset "$v"; done
  # Launched from the Dock, PATH lacks ~/.local/bin, where `claude` lives.
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
  nohup python3 "$DIR/board/server.py" >>"$STATE/server.out" 2>&1 &
  for _ in $(seq 1 30); do is_up && break; sleep 0.2; done
  is_up || { echo "Session Board failed to start, see $STATE/server.out" >&2; exit 1; }
fi

if ! has_app "Google Chrome" "com.google.Chrome"; then
  open "$URL"   # no Chrome: a normal tab in the default browser
  exit 0
fi

# Bring the existing board window to the front instead of opening a second one.
FOCUS='tell application "Google Chrome"
  repeat with w in windows
    if title of w ends with "Session Board" then
      set index of w to 1
      activate
      return "found"
    end if
  end repeat
end tell
return "none"'
if pgrep -xq "Google Chrome" && [ "$(osascript -e "$FOCUS" 2>/dev/null)" = "found" ]; then
  exit 0
fi
open -na "Google Chrome" --args --app="$URL" --window-size=1300,900
