#!/usr/bin/env bash
# Keeps the weekly limit Claude Code reports to the status line, so the board can show it.
# Call it from your status line script with the JSON Claude Code gives it:
#   echo "$input" | ~/claude-session-board/board/limits-tap.sh
# It writes ~/.claude/session-board/limits.json and prints nothing. Needs jq.
dir="$HOME/.claude/session-board"
[ -d "$dir" ] || exit 0
limits=$(jq -c '.rate_limits.seven_day // empty' 2>/dev/null) || exit 0
[ -n "$limits" ] || exit 0
tmp="$dir/.limits.$$"
printf '{"at": %s, "rate_limits": {"seven_day": %s}}\n' "$(date +%s)" "$limits" > "$tmp" && mv -f "$tmp" "$dir/limits.json"
exit 0
