#!/usr/bin/env python3
"""Keep qBittorrent's queue moving when dead torrents hold every active slot.

qBittorrent runs the torrents at the top of its queue (max_active_torrents = 12) and
queues the rest. A release with no seeders sits in stalledDL / metaDL forever and keeps
its slot even with "Do not count slow torrents" on, so a dozen dead releases can block
every healthy download behind them.

Each run:

1. Dead torrents go to the bottom of the queue. "Dead" = stalledDL / metaDL, no seeders
   connected, and no new bytes for DEAD_AFTER_HOURS (tracked in a state file, because a
   torrent that trickles a few KB a day never looks idle to qBittorrent). Nothing is
   deleted; the torrent just waits behind live ones and gets another turn when the queue
   empties. Sonarr/Radarr still own the decision to give up on a release.
2. Small queued downloads in the reading categories (books, magazines) go to the top.
   They are a few MB each and LazyLibrarian has no priority setting of its own, so
   without this a weekly magazine waits behind multi-GB remuxes. Torrents step 1 marked
   dead are left at the bottom.

Runs as a oneshot from artemis2-queue-janitor.timer. Use --dry-run to only report.
"""
import argparse
import http.cookiejar
import json
import os
import time
import urllib.parse
import urllib.request

ENV_FILE = os.environ.get("QBT_ENV", os.path.expanduser("~/secrets/qbittorrent.env"))
STATE_FILE = os.environ.get("JANITOR_STATE", os.path.expanduser("~/.local/state/qbt-queue-janitor.json"))
LOG_FILE = os.environ.get("JANITOR_LOG", os.path.expanduser("~/logs/qbt-queue-janitor.log"))
DEAD_AFTER_HOURS = float(os.environ.get("JANITOR_DEAD_AFTER_HOURS", "6"))
READING_CATEGORIES = {"books", "magazines"}
READING_MAX_BYTES = 300 * 1024 * 1024
STALLED_STATES = {"stalledDL", "metaDL"}


def log(msg):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")


def read_env(path):
    env = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


class Qbt:
    def __init__(self, url, user, password):
        self.url = url.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.post("/api/v2/auth/login", {"username": user, "password": password})

    def get(self, path):
        with self.opener.open(self.url + path, timeout=30) as r:
            return json.load(r)

    def post(self, path, data):
        body = urllib.parse.urlencode(data).encode()
        with self.opener.open(self.url + path, body, timeout=30) as r:
            return r.read()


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
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    env = read_env(ENV_FILE)
    qbt = Qbt(env["QBT_URL"], env["QBT_USER"], env["QBT_PASS"])
    torrents = qbt.get("/api/v2/torrents/info")
    now = time.time()
    old = load_state()
    state = {}

    dead = []
    for t in torrents:
        if t["state"] not in STALLED_STATES:
            continue
        h = t["hash"]
        prev = old.get(h)
        if prev is None or t["downloaded"] > prev["downloaded"] or t["num_seeds"] > 0:
            # New, still progressing, or a seeder showed up: restart its clock.
            state[h] = {"downloaded": t["downloaded"], "since": now, "dead": False}
            continue
        state[h] = prev
        if (now - prev["since"]) / 3600 >= DEAD_AFTER_HOURS:
            state[h]["dead"] = True
            if t["priority"] > 0 and not prev.get("bottomed"):
                dead.append(t)

    dead_hashes = {h for h, s in state.items() if s.get("dead")}
    for t in torrents:
        # A dead torrent the queue moved back to queuedDL keeps its verdict.
        if t["state"] == "queuedDL" and old.get(t["hash"], {}).get("dead"):
            state[t["hash"]] = old[t["hash"]]
            dead_hashes.add(t["hash"])

    reading = [t for t in torrents
               if t["state"] == "queuedDL"
               and t["category"] in READING_CATEGORIES
               and 0 < t["size"] <= READING_MAX_BYTES
               and t["hash"] not in dead_hashes]

    for t in dead:
        hours = (now - state[t["hash"]]["since"]) / 3600
        log(f"{'DRY ' if args.dry_run else ''}bottom: {t['category'] or '-'} | {t['name']} "
            f"({t['progress'] * 100:.0f}%, no progress for {hours:.0f}h)")
        state[t["hash"]]["bottomed"] = True
    if dead and not args.dry_run:
        qbt.post("/api/v2/torrents/bottomPrio", {"hashes": "|".join(t["hash"] for t in dead)})

    for t in reading:
        log(f"{'DRY ' if args.dry_run else ''}top: {t['category']} | {t['name']}")
    if reading and not args.dry_run:
        qbt.post("/api/v2/torrents/topPrio", {"hashes": "|".join(t["hash"] for t in reading)})

    if not args.dry_run:
        save_state(state)
    print(f"dead->bottom: {len(dead)}, reading->top: {len(reading)}, tracked: {len(state)}")


if __name__ == "__main__":
    main()
