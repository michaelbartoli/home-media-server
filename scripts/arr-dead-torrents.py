#!/usr/bin/env python3
"""Give up on Sonarr/Radarr torrents that have had no seeds and no progress for 7 days.

Some indexers list seed counts for torrents nobody seeds, so
a dead release passes the minimum-seeders rule, never downloads, and stops Sonarr/Radarr
from looking for another copy. When a torrent has been dead for DEAD_AFTER_DAYS this
removes it from the queue WITH blocklist, and the app searches for a replacement.

What counts as dead time:
  - only time qBittorrent was actually trying (stalledDL / metaDL). A queued torrent does
    not announce, so waiting for a slot never counts against it;
  - only while qBittorrent has a working connection, so a VPN outage never counts.
The clock restarts whenever new data arrives, a seed connects, or any tracker reports a
seed. Seven days because some releases that looked dead finished after about six.

qbt-queue-janitor.py is separate: it only reorders the queue and deletes nothing.
Runs as a oneshot from artemis2-dead-torrents.timer. Use --dry-run to only report.
"""
import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.parse
import urllib.request

QBT_ENV = os.environ.get("QBT_ENV", os.path.expanduser("~/secrets/qbittorrent.env"))
STATE_FILE = os.environ.get("DEAD_STATE", os.path.expanduser("~/.local/state/arr-dead-torrents.json"))
LOG_FILE = os.environ.get("DEAD_LOG", os.path.expanduser("~/logs/arr-dead-torrents.log"))
DEAD_AFTER_DAYS = float(os.environ.get("DEAD_AFTER_DAYS", "7"))
MAX_PER_RUN = int(os.environ.get("DEAD_MAX_PER_RUN", "5"))
# Longest gap between runs that counts as dead time (the timer runs every 30 minutes), so
# time the host was off or the timer was stopped is not counted.
MAX_STEP = 45 * 60
TRYING = {"stalledDL", "metaDL", "forcedMetaDL", "forcedDL"}
WAITING = {"queuedDL", "stoppedDL", "pausedDL", "checkingDL", "checkingResumeData", "moving", "allocating"}

APPS = {
    "sonarr": (os.environ.get("SONARR_URL", "http://127.0.0.1:8989"), os.environ.get("SONARR_API_KEY", "")),
    "radarr": (os.environ.get("RADARR_URL", "http://127.0.0.1:7878"), os.environ.get("RADARR_API_KEY", "")),
}


def log(msg, dry):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}]{' [dry-run]' if dry else ''} {msg}"
    print(line)
    if not dry:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")


def api(app, method, path, params=None):
    url, key = APPS[app]
    url = f"{url}/api/v3/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, method=method, headers={"X-Api-Key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


class Qbt:
    def __init__(self, path):
        env = {}
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
        self.url = env["QBT_URL"].rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        body = urllib.parse.urlencode({"username": env["QBT_USER"], "password": env["QBT_PASS"]}).encode()
        self.opener.open(self.url + "/api/v2/auth/login", body, timeout=30).read()

    def get(self, path):
        with self.opener.open(self.url + "/api/v2/" + path, timeout=30) as r:
            return json.load(r)


def advance(prev, state, completed, seeds, online, now):
    """Return the torrent's updated clock: {completed, dead_seconds, last}."""
    if prev is None or completed > prev["completed"] or seeds > 0 or state not in TRYING | WAITING:
        return {"completed": completed, "dead_seconds": 0, "last": now}
    step = min(max(now - prev["last"], 0), MAX_STEP) if state in TRYING and online else 0
    return {"completed": prev["completed"], "dead_seconds": prev["dead_seconds"] + step, "last": now}


def has_files(app, items):
    """True when everything this download was for has already arrived some other way."""
    if app == "radarr":
        return bool(api(app, "GET", f"movie/{items[0]['movieId']}").get("hasFile"))
    ids = {i["episodeId"] for i in items if i.get("episodeId")}
    return bool(ids) and all(api(app, "GET", f"episode/{e}").get("hasFile") for e in ids)


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE_FILE)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    dry = ap.parse_args().dry_run
    missing = [a for a, (_, key) in APPS.items() if not key]
    if missing:
        sys.exit(f"missing API key for: {', '.join(missing)}")

    qbt = Qbt(QBT_ENV)
    info = qbt.get("transfer/info")
    online = info.get("connection_status") != "disconnected" and info.get("dht_nodes", 0) > 0
    old, state, dead = load_state(), {}, {}
    now = time.time()
    for t in qbt.get("torrents/info"):
        if t["category"] not in APPS or t["progress"] >= 1:
            continue
        seeds = max(t["num_seeds"], t["num_complete"], 0)
        if not seeds and t["state"] in TRYING:
            seeds = max([r["num_seeds"] for r in qbt.get("torrents/trackers?hash=" + t["hash"])] + [0])
        clock = state[t["hash"]] = advance(old.get(t["hash"]), t["state"], t["completed"], seeds, online, now)
        clock["name"] = t["name"]
        if online and t["state"] in TRYING and clock["dead_seconds"] >= DEAD_AFTER_DAYS * 86400:
            dead[t["hash"].lower()] = t

    done = 0
    for app in APPS:
        if not any(t["category"] == app for t in dead.values()):
            continue
        try:
            groups = {}
            for r in api(app, "GET", "queue", {"pageSize": 1000})["records"]:
                groups.setdefault((r.get("downloadId") or "").lower(), []).append(r)
        except Exception as e:
            log(f"{app}: queue check failed: {e}", dry)
            continue
        for h, t in dead.items():
            if t["category"] != app or h not in groups or done >= MAX_PER_RUN:
                continue
            try:
                got = has_files(app, groups[h])
                if not dry:
                    # A season pack is one queue row per episode; removing one row removes the download.
                    api(app, "DELETE", f"queue/{groups[h][0]['id']}", {
                        "removeFromClient": "true", "blocklist": "true",
                        "skipRedownload": "true" if got else "false"})
                done += 1
                log(f"{app}: gave up on '{t['name']}' from {groups[h][0].get('indexer') or '?'} "
                    f"({t['progress'] * 100:.0f}%, no seeds or progress for {DEAD_AFTER_DAYS:g} days) -- blocklisted, "
                    f"{'already have a copy' if got else 'searching for another'}", dry)
            except Exception as e:
                log(f"{app}: could not remove '{t['name']}': {e}", dry)
    if not dry:
        save_state(state)
    print(f"tracked: {len(state)}, dead: {len(dead)}, removed: {done}, online: {online}")


if __name__ == "__main__":
    main()
