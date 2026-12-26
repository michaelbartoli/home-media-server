#!/usr/bin/env python3
"""Slowly search for monitored movies/episodes that Sonarr/Radarr never found.

Sonarr and Radarr only search when an item is added (and only if the add asked for
it) or when a new release shows up in an indexer's RSS feed. Anything that missed
both -- added without a search, or added before a release existed, or whose only
grab was a fake -- stays missing forever.

Each run searches a small batch, oldest-searched first:
  - Radarr: up to BACKFILL_MOVIES missing, monitored, available movies.
  - Sonarr: up to BACKFILL_SEASONS (series, season) groups. A season with every aired
    episode missing gets a SeasonSearch (finds season packs); otherwise an
    EpisodeSearch for just the missing episodes.
An item is not searched again for BACKFILL_RETRY_DAYS. The run is skipped entirely
when the download staging disk is low or the queue is already busy, because staging
often shares a disk with the system, and a full system disk breaks every app.

Runs as a oneshot from artemis2-arr-backfill.timer. Use --dry-run to only report.
"""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

STATE_FILE = os.environ.get("BACKFILL_STATE", os.path.expanduser("~/.local/state/arr-backfill.json"))
LOG_FILE = os.environ.get("BACKFILL_LOG", os.path.expanduser("~/logs/arr-backfill.log"))
STAGING_DIR = os.environ.get("BACKFILL_STAGING_DIR", os.path.expanduser("~/downloads"))

MAX_MOVIES = int(os.environ.get("BACKFILL_MOVIES", "3"))
MAX_SEASONS = int(os.environ.get("BACKFILL_SEASONS", "4"))
RETRY_DAYS = float(os.environ.get("BACKFILL_RETRY_DAYS", "7"))
MIN_FREE_GB = float(os.environ.get("BACKFILL_MIN_FREE_GB", "120"))
# Don't pile on while earlier grabs are still downloading/importing.
MAX_QUEUE = int(os.environ.get("BACKFILL_MAX_QUEUE", "20"))

APPS = {
    "sonarr": {
        "url": os.environ.get("SONARR_URL", "http://127.0.0.1:8989"),
        "key": os.environ.get("SONARR_API_KEY", ""),
    },
    "radarr": {
        "url": os.environ.get("RADARR_URL", "http://127.0.0.1:7878"),
        "key": os.environ.get("RADARR_API_KEY", ""),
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
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    if DRY_RUN:
        return
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, STATE_FILE)


def due(state, key, now):
    return now - state.get(key, 0) >= RETRY_DAYS * 86400


def queue_size(app):
    """Distinct downloads, not queue rows: Sonarr lists a season pack once per episode."""
    records = api(app, "GET", "queue", {"pageSize": 1000})["records"]
    return len({r.get("downloadId") or r["id"] for r in records})


def queued_ids(app, field):
    records = api(app, "GET", "queue", {"pageSize": 1000})["records"]
    return {r.get(field) for r in records if r.get(field)}


def is_aired(ep, now):
    air = ep.get("airDateUtc")
    return bool(air) and datetime.fromisoformat(air.replace("Z", "+00:00")).timestamp() < now


# ---------------------------------------------------------------- radarr

def backfill_radarr(state, now):
    in_queue = queued_ids("radarr", "movieId")
    candidates = [m for m in api("radarr", "GET", "movie")
                  if m["monitored"] and not m.get("hasFile") and m.get("isAvailable")
                  and m["id"] not in in_queue and due(state, f"radarr:{m['id']}", now)]
    candidates.sort(key=lambda m: state.get(f"radarr:{m['id']}", 0))
    batch = candidates[:MAX_MOVIES]
    log(f"radarr: {len(candidates)} missing movies due for a search, searching {len(batch)}")
    if not batch:
        return
    for m in batch:
        log(f"radarr: search {m['title']} ({m.get('year')})")
        state[f"radarr:{m['id']}"] = now
    if not DRY_RUN:
        api("radarr", "POST", "command", body={"name": "MoviesSearch", "movieIds": [m["id"] for m in batch]})


# ---------------------------------------------------------------- sonarr

def missing_episodes():
    page, out = 1, []
    while True:
        res = api("sonarr", "GET", "wanted/missing",
                  {"page": page, "pageSize": 500, "monitored": "true", "includeSeries": "true"})
        out += res["records"]
        if page * 500 >= res["totalRecords"]:
            return out
        page += 1


def backfill_sonarr(state, now):
    in_queue = queued_ids("sonarr", "episodeId")
    groups = {}
    for ep in missing_episodes():
        if ep["seasonNumber"] == 0 or ep["id"] in in_queue or not is_aired(ep, now):
            continue
        groups.setdefault((ep["seriesId"], ep["seasonNumber"]), []).append(ep)

    candidates = [k for k in groups if due(state, f"sonarr:{k[0]}:{k[1]}", now)]
    candidates.sort(key=lambda k: state.get(f"sonarr:{k[0]}:{k[1]}", 0))
    batch = candidates[:MAX_SEASONS]
    log(f"sonarr: {len(groups)} seasons with missing episodes, {len(candidates)} due, searching {len(batch)}")

    for series_id, season in batch:
        eps = groups[(series_id, season)]
        title = eps[0].get("series", {}).get("title", series_id)
        season_eps = api("sonarr", "GET", "episode", {"seriesId": series_id, "seasonNumber": season})
        aired = [e for e in season_eps if e["monitored"] and is_aired(e, now)]
        whole_season = len(aired) > 1 and all(not e.get("hasFile") for e in aired)
        if whole_season:
            log(f"sonarr: season search {title} S{season:02d} ({len(aired)} episodes)")
            body = {"name": "SeasonSearch", "seriesId": series_id, "seasonNumber": season}
        else:
            log(f"sonarr: episode search {title} S{season:02d} ({len(eps)} missing episodes)")
            body = {"name": "EpisodeSearch", "episodeIds": [e["id"] for e in eps]}
        state[f"sonarr:{series_id}:{season}"] = now
        if not DRY_RUN:
            api("sonarr", "POST", "command", body=body)


def main():
    global DRY_RUN
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="report what would be searched, change nothing")
    args = parser.parse_args()
    DRY_RUN = args.dry_run

    missing_keys = [a for a, c in APPS.items() if not c["key"]]
    if missing_keys:
        log(f"ERROR: no API key for {', '.join(missing_keys)} (expected *_API_KEY in the environment)")
        sys.exit(1)

    free_gb = shutil.disk_usage(STAGING_DIR).free / 1e9
    if free_gb < MIN_FREE_GB:
        log(f"skip: only {free_gb:.0f} GB free on {STAGING_DIR} (need {MIN_FREE_GB:.0f})")
        return

    state = load_state()
    now = time.time()
    failed = False
    for app, run in (("radarr", backfill_radarr), ("sonarr", backfill_sonarr)):
        try:
            busy = queue_size(app)
            if busy >= MAX_QUEUE:
                log(f"{app}: skip, {busy} items already in the queue (limit {MAX_QUEUE})")
                continue
            run(state, now)
        except Exception as e:
            log(f"{app}: ERROR {e}")
            failed = True
        save_state(state)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
