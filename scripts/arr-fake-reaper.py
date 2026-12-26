#!/usr/bin/env python3
"""Get Sonarr/Radarr to replace fake or malicious downloads instead of waiting forever.

Two ways a bad release dead-ends today, both handled here:

1. Stuck in the queue. qBittorrent's excluded-file-names list drops the .exe from a
   fake torrent (or the payload is a .7z/.rar), so the download "completes" with
   nothing importable. Sonarr/Radarr park it as importPending with a warning such as
   "No files found are eligible for import" -- not "failed" -- so their own
   Failed Download Handling never fires, and the parked item stops any new search
   for that episode/movie. Fix: remove it from the queue WITH blocklist and let the
   app search for a replacement.

2. Quarantined after the fact. scan-downloads.sh and scan-library-new.sh move flagged
   files into staging/quarantine/, but nothing tells Sonarr/Radarr. Fix: parse each new
   quarantined file name, mark that release's grab as failed (blocklist + redownload),
   or just search again when there's no grab in the history.

Runs as a oneshot from artemis2-arr-reaper.timer. Use --dry-run to only report.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

QUARANTINE_DIR = os.environ.get("QUARANTINE_DIR", os.path.expanduser("~/downloads/staging/quarantine"))
STATE_FILE = os.environ.get("REAPER_STATE", os.path.expanduser("~/.local/state/arr-fake-reaper.json"))
LOG_FILE = os.environ.get("REAPER_LOG", os.path.expanduser("~/logs/arr-fake-reaper.log"))

# Only reap items that have sat completed-but-unimportable for this long, so we never
# race a normal import that is still being processed.
MIN_STUCK_MINUTES = int(os.environ.get("REAPER_MIN_STUCK_MINUTES", "30"))

# Queue warnings that mean "this download contains nothing usable".
DEAD_END_PATTERNS = [
    r"No files found are eligible for import",
    r"unsupported extension",
    r"executable file",
    r"dangerous file",
    r"Sample",
    r"No video files were found",
    r"No audio files were found",
]
DEAD_END_RE = re.compile("|".join(DEAD_END_PATTERNS), re.IGNORECASE)
STUCK_STATES = {"importPending", "importBlocked", "importFailed", "failedPending"}

APPS = {
    "sonarr": {
        "url": os.environ.get("SONARR_URL", "http://127.0.0.1:8989"),
        "key": os.environ.get("SONARR_API_KEY", ""),
        "grabbed_event": "grabbed",
    },
    "radarr": {
        "url": os.environ.get("RADARR_URL", "http://127.0.0.1:7878"),
        "key": os.environ.get("RADARR_API_KEY", ""),
        "grabbed_event": "grabbed",
    },
}

DRY_RUN = False


def log(msg):
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]{' [dry-run]' if DRY_RUN else ''} {msg}"
    print(line)
    if not DRY_RUN:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")


def api(app, method, path, params=None, body=None):
    cfg = APPS[app]
    url = f"{cfg['url']}/api/v3/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"X-Api-Key": cfg["key"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def minutes_since(iso):
    if not iso:
        return 0
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - t).total_seconds() / 60


# ---------------------------------------------------------------- 1. stuck queue items

def queue_already_has_files(app, item):
    """True when every episode/movie this item was for already has a file (a real copy
    arrived some other way), so there is no point searching again."""
    try:
        if app == "sonarr":
            eps = [api(app, "GET", f"episode/{eid}") for eid in item.get("episodeIds") or [item.get("episodeId")] if eid]
            return bool(eps) and all(e.get("hasFile") for e in eps)
        movie = api(app, "GET", f"movie/{item['movieId']}")
        return bool(movie.get("hasFile"))
    except Exception:
        return False


def stuck_minutes(app, item, state):
    """How long this item has been in the queue. Normally that's the grab time ('added').
    Items Sonarr/Radarr can't link to a grab have no 'added' -- e.g. LimeTorrents served
    a torrent whose hash differs from the one in the grab record -- so for those we
    remember when this script first saw them and age them from that."""
    if item.get("added"):
        return minutes_since(item["added"])
    seen = state.setdefault("queue_first_seen", {})
    key = f"{app}:{item.get('downloadId') or item['id']}"
    if key not in seen:
        seen[key] = datetime.now(timezone.utc).isoformat()
    return minutes_since(seen[key])


def prune_first_seen(app, records, state):
    live = {f"{app}:{r.get('downloadId') or r['id']}" for r in records}
    seen = state.get("queue_first_seen", {})
    for key in [k for k in seen if k.startswith(app + ":") and k not in live]:
        del seen[key]


def reap_queue(app, state):
    records = api(app, "GET", "queue", {"pageSize": 500, "includeUnknownSeriesItems": "false"})["records"]
    prune_first_seen(app, records, state)
    reaped = 0
    for item in records:
        if item.get("trackedDownloadState") not in STUCK_STATES:
            continue
        if item.get("sizeleft", 1) not in (0, 0.0) and item.get("status") != "completed":
            continue
        messages = [m for s in item.get("statusMessages") or [] for m in s.get("messages", [])]
        reason = next((m for m in messages if DEAD_END_RE.search(m)), None)
        if not reason:
            continue  # stuck for some other reason (e.g. path mapping) -- leave for a human
        # The queue only shows when it was grabbed; a fake 'completes' within minutes,
        # so grab age is a safe lower bound on how long it's been stuck.
        if stuck_minutes(app, item, state) < MIN_STUCK_MINUTES:
            continue
        has_files = queue_already_has_files(app, item)
        params = {"removeFromClient": "true", "blocklist": "true",
                  "skipRedownload": "true" if has_files else "false"}
        log(f"{app}: reaping queue item '{item['title']}' from {item.get('indexer') or '?'} "
            f"-- {reason[:120]} -- {'already has a file, no re-search' if has_files else 'blocklisted, searching for a replacement'}")
        if not DRY_RUN:
            api(app, "DELETE", f"queue/{item['id']}", params)
        reaped += 1
    return reaped


# ---------------------------------------------------------------- 2. quarantined files

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"handled": {}}


def save_state(state):
    if DRY_RUN:
        return
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE_FILE)


def release_name(path):
    name = os.path.basename(path.rstrip("/"))
    # Strip a scanner suffix like ".20261005-0130" and the extension so the apps' parser sees a release title.
    name = re.sub(r"\.\d{8}-\d{4,6}$", "", name)
    return re.sub(r"\.(exe|scr|bat|cmd|com|msi|vbs|ps1|lnk|jar|js|7z|rar|zip|mkv|mp4|avi|m4v|ts)$", "", name, flags=re.I)


def fail_grab_or_search(app, title):
    """Mark the most recent grab of this release's episodes/movie as failed (which blocklists
    it and triggers Sonarr/Radarr's own redownload). Fall back to a plain search."""
    parsed = api(app, "GET", "parse", {"title": title})
    if app == "sonarr":
        series = parsed.get("series")
        episodes = parsed.get("episodes") or []
        if not series or not episodes:
            return f"could not match '{title}' to a series/episode"
        target_ids = [e["id"] for e in episodes]
        label = f"{series['title']} " + ",".join(
            f"S{e['seasonNumber']:02d}E{e['episodeNumber']:02d}" for e in episodes)
        history = []
        for eid in target_ids:
            history += api(app, "GET", "history", {"episodeId": eid, "eventType": 1, "pageSize": 20,
                                                   "sortKey": "date", "sortDirection": "descending"})["records"]
        search_cmd = {"name": "EpisodeSearch", "episodeIds": target_ids}
        has_file = all(e.get("hasFile") for e in episodes)
    else:
        movie = parsed.get("movie")
        if not movie:
            return f"could not match '{title}' to a movie"
        label = f"{movie['title']} ({movie.get('year')})"
        history = api(app, "GET", "history/movie", {"movieId": movie["id"], "eventType": 1})
        search_cmd = {"name": "MoviesSearch", "movieIds": [movie["id"]]}
        has_file = bool(movie.get("hasFile"))

    if has_file:
        # A good copy arrived some other way; re-searching would only invite an "upgrade" to another fake.
        return f"{label}: already has a good file, nothing to do"

    norm = lambda s: re.sub(r"[^a-z0-9]", "", (s or "").lower())
    grabs = sorted([h for h in history if h.get("eventType") == "grabbed"],
                   key=lambda h: h.get("date", ""), reverse=True)
    match = next((h for h in grabs if norm(h.get("sourceTitle")) == norm(title)), None)
    if match:
        if not DRY_RUN:
            api(app, "POST", f"history/failed/{match['id']}")
        return f"{label}: marked grab '{match['sourceTitle']}' as failed (blocklisted + redownload)"
    if not DRY_RUN:
        api(app, "POST", "command", body=search_cmd)
    return f"{label}: no matching grab in history, started a new search"


def reap_quarantine(state):
    if not os.path.isdir(QUARANTINE_DIR):
        return 0
    handled = state.setdefault("handled", {})
    done = 0
    for entry in sorted(os.listdir(QUARANTINE_DIR)):
        path = os.path.join(QUARANTINE_DIR, entry)
        key = f"{entry}|{int(os.path.getmtime(path))}"
        if key in handled:
            continue
        title = release_name(entry)
        result = None
        for app in ("sonarr", "radarr"):
            try:
                outcome = fail_grab_or_search(app, title)
            except Exception as e:  # app down etc. -- retry next run
                outcome = f"error: {e}"
                result = None
                break
            if not outcome.startswith("could not match"):
                result = f"{app}: {outcome}"
                break
            result = outcome
        if result is None:
            log(f"quarantine: '{entry}' -- {outcome}; will retry next run")
            continue
        log(f"quarantine: '{entry}' -- {result}")
        handled[key] = {"at": int(time.time()), "result": result}
        done += 1
    return done


def main():
    global DRY_RUN
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="report what would be done, change nothing")
    args = ap.parse_args()
    DRY_RUN = args.dry_run

    missing = [a for a, c in APPS.items() if not c["key"]]
    if missing:
        sys.exit(f"missing API key for: {', '.join(missing)} (set {', '.join(m.upper() + '_API_KEY' for m in missing)})")

    total = 0
    state = load_state()
    for app in APPS:
        try:
            total += reap_queue(app, state)
        except Exception as e:
            log(f"{app}: queue check failed: {e}")
    total += reap_quarantine(state)
    save_state(state)
    if total == 0:
        print("nothing to do")


if __name__ == "__main__":
    main()
