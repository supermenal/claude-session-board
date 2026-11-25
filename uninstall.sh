#!/usr/bin/env bash
# Remove Claude Code Session Board: stop it and delete the app.
# Your Claude sessions are never touched. Settings and board memory stay in
# ~/.claude/session-board; delete that folder too if you want them gone.
set -euo pipefail

PORT="${SESSION_BOARD_PORT:-47123}"
for pid in $(lsof -ti "tcp:$PORT" -sTCP:LISTEN 2>/dev/null || true); do
  if ps -o command= -p "$pid" | grep -q "board/server.py"; then kill "$pid"; fi
done
rm -rf "$HOME/Applications/Claude Code Session Board.app"
echo "Removed the app and stopped the board."
echo "Settings are still in ~/.claude/session-board. This folder ($(cd "$(dirname "$0")" && pwd)) can be deleted."
