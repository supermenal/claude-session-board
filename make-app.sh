#!/usr/bin/env bash
# Build "Claude Code Session Board.app" in ~/Applications: a Dock icon that runs board.sh.
# Glossary: osacompile = "Open Scripting Architecture compile" (turns an
# AppleScript into a clickable .app).
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/Claude Code Session Board.app"
mkdir -p "$HOME/Applications"
rm -rf "$APP"
osacompile -o "$APP" -e "do shell script quoted form of \"$DIR/board.sh\""
echo "Built: $APP"
