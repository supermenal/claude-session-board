"""How much of your Claude week each project and tab used.

The week is your subscription week: it starts when the weekly limit last reset. Claude Code
hands the reset time and the % used to your status line; tap.sh keeps a copy in limits.json.
Without that file, the week starts on Wednesday at 12:00, your Mac's time.

The split is the API-price equivalent of every reply since the week started (input, output,
cache writes and cache reads, priced per model), read from Claude Code's transcripts.
Anthropic does not publish how the subscription counts usage, so the split is an estimate.
"""
import datetime
import glob
import json
import os
import time
from collections import Counter

from board import sessions, store

LIMITS = "limits.json"
WEEK_S = 7 * 86400
FALLBACK_WEEKDAY, FALLBACK_HOUR = 2, 12   # Wednesday 12:00
SCAN_EVERY_S = 60
LIMITS_STALE_S = 1800
TOP_SESSIONS = 8
# $ per million tokens: input, output, cache read. Cache writes: 1.25x input (5 min), 2x (1 hour).
PRICES = {
    "claude-fable-5-2": (8, 40, 0.20), "claude-fable-5-1": (10, 50, 0.25), "claude-fable-5": (10, 50, 1.0),
    "claude-opus-5-5": (4, 20, 0.20), "claude-opus-5": (5, 25, 0.50), "claude-opus-4-8": (5, 25, 0.50),
    "claude-sonnet-5-5": (2, 10, 0.10), "claude-sonnet-5": (2, 10, 0.20), "claude-sonnet-4-6": (3, 15, 0.30),
    "claude-haiku-5-5": (0.10, 0.50, 0.01), "claude-haiku-4-5": (1, 5, 0.10),
}
FAMILIES = ("Fable", "Mythos", "Opus", "Sonnet", "Haiku")
FAST_FACTOR = 2

_cache = {"at": 0, "since": None, "files": {}, "result": None}


def limits():
    """The weekly limit as Claude Code last reported it, or None."""
    data = store.load(LIMITS)
    week = (data.get("rate_limits") or {}).get("seven_day")
    if not isinstance(week, dict) or not isinstance(week.get("resets_at"), (int, float)):
        return None
    return {"used_pct": week.get("used_percentage"), "resets_at": week["resets_at"], "at": data.get("at")}


def week_start(now, lim):
    if lim and lim["resets_at"] > now:
        return lim["resets_at"] - WEEK_S
    here = datetime.datetime.fromtimestamp(now).astimezone()
    start = (here - datetime.timedelta(days=(here.weekday() - FALLBACK_WEEKDAY) % 7)).replace(
        hour=FALLBACK_HOUR, minute=0, second=0, microsecond=0)
    if start > here:
        start -= datetime.timedelta(days=7)
    return start.timestamp()


def _price(model, usage):
    base = PRICES.get(model)
    if not base:
        family = next((f for f in FAMILIES if f.lower() in (model or "")), None)
        base = {"Fable": PRICES["claude-fable-5-2"], "Mythos": PRICES["claude-fable-5-2"],
                "Opus": PRICES["claude-opus-5-5"], "Sonnet": PRICES["claude-sonnet-5-5"],
                "Haiku": PRICES["claude-haiku-5-5"]}.get(family)
    if not base:
        return 0.0
    i, o, r = base
    writes = usage.get("cache_creation") or {}
    short = writes.get("ephemeral_5m_input_tokens", 0) if writes else usage.get("cache_creation_input_tokens", 0)
    long = writes.get("ephemeral_1h_input_tokens", 0)
    dollars = (usage.get("input_tokens", 0) * i + usage.get("output_tokens", 0) * o
               + usage.get("cache_read_input_tokens", 0) * r + short * i * 1.25 + long * i * 2) / 1e6
    return dollars * (FAST_FACTOR if usage.get("speed") == "fast" else 1)


def _family(model):
    return next((f for f in FAMILIES if f.lower() in (model or "")), "Other")


def _scan_file(path, since_iso):
    """Replies in one transcript since the week started: {msg key: (cost, family)}, plus titles and cwd."""
    replies, info = {}, {}
    with open(path, errors="ignore") as fh:
        for line in fh:
            if '"usage"' not in line and '-title"' not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            kind = entry.get("type")
            if kind == "custom-title":
                info["custom"] = entry.get("customTitle")
            elif kind == "ai-title":
                info["ai"] = entry.get("aiTitle")
            elif kind == "assistant" and entry.get("timestamp", "") >= since_iso:
                msg = entry.get("message") or {}
                info.setdefault("cwd", entry.get("cwd"))
                key = (msg.get("id"), entry.get("requestId"))   # one reply is written once per content block
                replies[key] = (_price(msg.get("model"), msg.get("usage") or {}), _family(msg.get("model")))
    return replies, info


def _owner(path):
    """The session a transcript belongs to; a subagent's file counts for the tab that started it."""
    parts = os.path.relpath(path, sessions.TRANSCRIPTS_ROOT).split(os.sep)
    return parts[1] if len(parts) > 2 else parts[1][:-len(".jsonl")]


def scan(since):
    """Cost per session and per model family since `since`. Re-reads only files that changed."""
    since_iso = datetime.datetime.fromtimestamp(since, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if _cache["since"] != since:
        _cache.update(since=since, files={})
    files = {}
    for path in glob.glob(os.path.join(sessions.TRANSCRIPTS_ROOT, "**", "*.jsonl"), recursive=True):
        try:
            st = os.stat(path)
        except OSError:
            continue
        if st.st_mtime < since:
            continue
        old = _cache["files"].get(path)
        stamp = (st.st_size, st.st_mtime)
        files[path] = old if old and old[0] == stamp else (stamp, *_scan_file(path, since_iso))
    _cache["files"] = files
    cost, families, info, seen = Counter(), Counter(), {}, set()
    for path, (_, replies, meta) in files.items():
        owner = _owner(path)
        if meta:
            info[owner] = {**info.get(owner, {}), **{k: v for k, v in meta.items() if v}}
        for key, (dollars, family) in replies.items():
            if key in seen:
                continue
            seen.add(key)
            cost[owner] += dollars
            families[family] += dollars
    return cost, families, info


def weekly(now=None):
    """The raw week: start, limit, cost per session, per model family. Scans at most once a minute."""
    now = now or time.time()
    if _cache["result"] and now - _cache["at"] < SCAN_EVERY_S:
        return _cache["result"]
    lim = limits()
    since = week_start(now, lim)
    cost, families, info = scan(since)
    _cache.update(at=now, result={"since": since, "limits": lim, "cost": cost, "families": families, "info": info})
    return _cache["result"]


def _project(sid, cwd, config, saved, project_match):
    for source in ("overrides", "parked", "sorted"):
        entry = saved[source].get(sid)
        name = entry if isinstance(entry, str) else (entry or {}).get("project")
        if name:
            return name
    return project_match(config, cwd or "")


def _title(sid, meta, saved):
    named = saved["names"].get(sid) or {}
    parked = saved["parked"].get(sid) or {}
    return named.get("name") or parked.get("title") or meta.get("custom") or meta.get("ai") or "Untitled session"


def summary(config, live, private, project_meta, project_match):
    """What the page shows: the weekly limit, and each project's and the biggest tabs' share of the week."""
    week = weekly()
    lim = week["limits"]
    out = {"since": week["since"], "resets_at": week["since"] + WEEK_S,
           "used_pct": lim["used_pct"] if lim else None,
           "limits_stale": bool(lim) and time.time() - (lim["at"] or 0) > LIMITS_STALE_S,
           "projects": [], "sessions": [], "models": []}
    total = sum(week["cost"].values())
    if total <= 0:
        return out
    saved = {"overrides": store.load("overrides.json"), "parked": store.load("parked.json"),
             "sorted": store.load("classify-cache.json"), "names": store.load("tab-names.json")}
    by_project, tabs = Counter(), []
    for sid, dollars in week["cost"].items():
        meta = week["info"].get(sid, {})
        row = live.get(sid)
        project = row["project"] if row else _project(sid, meta.get("cwd"), config, saved, project_match)
        title = row["title"] if row else _title(sid, meta, saved)
        by_project[project] += dollars
        tabs.append({"session_id": sid, "project": project, "share": dollars / total, "live": bool(row),
                     "title": "Private session" if project in private else title})
    out["projects"] = [{"name": n, "share": d / total, **project_meta(config, n)} for n, d in by_project.most_common()]
    out["sessions"] = sorted(tabs, key=lambda t: -t["share"])[:TOP_SESSIONS]
    out["models"] = [{"name": f, "share": d / total} for f, d in week["families"].most_common() if d > 0]
    return out
