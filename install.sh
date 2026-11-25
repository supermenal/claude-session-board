#!/usr/bin/env bash
# Install Claude Code Session Board on this Mac: check what it needs, build the
# app in ~/Applications, (re)start the board and open it. Run it again after an update.
# Usage: ./install.sh           (add --no-open to skip opening the window)
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/Claude Code Session Board.app"
PORT="${SESSION_BOARD_PORT:-47123}"
OPEN=1
[ "${1:-}" = "--no-open" ] && OPEN=0
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

ok()   { printf '  ✓ %s\n' "$1"; }
warn() { printf '  ! %s\n' "$1"; }
fail() { printf '  ✗ %s\n' "$1" >&2; exit 1; }
has_app() {   # has_app <name> <bundle id>
  [ -d "/Applications/$1.app" ] || [ -d "$HOME/Applications/$1.app" ] ||
    [ -n "$(mdfind "kMDItemCFBundleIdentifier == '$2'" 2>/dev/null | head -1)" ]
}

echo "Checking this Mac..."
[ "$(uname)" = "Darwin" ] || fail "The board only runs on macOS."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null ||
  fail "Python 3.9 or newer is missing. Run: xcode-select --install, then run this again."
ok "Python $(python3 -c 'import platform; print(platform.python_version())')"
command -v claude >/dev/null || fail "Claude Code (the claude command) is not installed: https://claude.com/claude-code"
LIST="$(claude agents --json 2>/dev/null || true)"
case "$LIST" in
  \[*) ok "Claude Code $(claude --version 2>/dev/null | cut -d' ' -f1)" ;;
  *) fail "This Claude Code cannot list its sessions yet. Update it (claude update), then run this again." ;;
esac
if has_app "iTerm" "com.googlecode.iterm2"; then ok "iTerm2"
else warn "iTerm2 not found. The board still lists your sessions, but Go to tab, Park, Resume and New tab need iTerm2: https://iterm2.com"
fi
if has_app "Google Chrome" "com.google.Chrome"; then ok "Google Chrome"
else warn "Google Chrome not found. The board opens as a tab in your default browser instead of its own window."
fi

# Stop a board that is already running, so an update takes effect.
for pid in $(lsof -ti "tcp:$PORT" -sTCP:LISTEN 2>/dev/null || true); do
  if ps -o command= -p "$pid" | grep -q "board/server.py"; then kill "$pid"; fi
done

echo "Building the app..."
chmod +x "$DIR/board.sh" "$DIR/make-app.sh" "$DIR/uninstall.sh"
BUILD_LOG="$("$DIR/make-app.sh" 2>&1)" || { echo "$BUILD_LOG" >&2; fail "Could not build the app."; }
ok "$APP"
mkdir -p "$HOME/.claude/session-board"

echo
echo "Installed. Open it any time: press Cmd+Space, type \"Session Board\", press Enter."
echo "Keep this folder where it is ($DIR): the app runs from it."
if [ "$OPEN" = 1 ]; then
  echo "Opening the board now. If macOS asks to let it control iTerm or Chrome, click OK."
  open "$APP"
fi
