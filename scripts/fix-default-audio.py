#!/usr/bin/env python3
"""Make the original-language audio track the default in newly imported MKVs.

Multi-audio releases (say, Italian and English) often put the dub first and/or
flag it as the default track, so Plex starts playing the dub. This rewrites only the MKV track headers
(mkvpropedit, no remux, a second or two per file) so that exactly one audio track
is flagged default:

  1. the first non-commentary track in the title's original language, as recorded
     by Radarr (movie) or Sonarr (series), else
  2. the first non-commentary English track, else
  3. nothing: the file is left alone.

A file is only touched when the track that plays today (the first one flagged
default, else the first track) is neither in the original language nor English
(see KEEP_ENGLISH), or is a commentary/description track.

Files whose flags are already right are never written. Changing the header bumps
the file's mtime, and the script then asks Plex to rescan that folder so it picks
up the new default.

Modes:
  (default)      MKVs under the library roots changed since the last run
  --all          every MKV under the library roots
  PATH ...       just these files or directories
  --dry-run      report what would change, write nothing

Runs as a oneshot from artemis2-default-audio.timer.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

MEDIA_HOST = os.environ.get("MEDIA_HOST_ROOT", "/mnt/media")
MEDIA_CONTAINER = "/media"  # how Sonarr/Radarr/Plex see MEDIA_HOST
LIBRARY_DIRS = [os.path.join(MEDIA_HOST, d) for d in ("movies", "tv_shows")]
STATE_FILE = os.environ.get("DEFAULT_AUDIO_STATE", os.path.expanduser("~/.local/state/fix-default-audio.stamp"))
LOG_FILE = os.environ.get("DEFAULT_AUDIO_LOG", os.path.expanduser("~/logs/fix-default-audio.log"))
ARR_CONFIG = os.path.expanduser("~/docker/arr/{app}/config/config.xml")
PLEX_PREFS = os.path.expanduser("~/docker/plex/config/Library/Application Support/"
                                "Plex Media Server/Preferences.xml")
PLEX_URL = os.environ.get("PLEX_URL", "http://127.0.0.1:32400")

# Files younger than this may still be mid-import (cross-filesystem copies); they
# get picked up next run because the stamp only advances to this cutoff.
SETTLE_SECONDS = 120

APPS = {
    "radarr": {"url": os.environ.get("RADARR_URL", "http://127.0.0.1:7878"),
               "key": os.environ.get("RADARR_API_KEY", ""), "endpoint": "movie"},
    "sonarr": {"url": os.environ.get("SONARR_URL", "http://127.0.0.1:8989"),
               "key": os.environ.get("SONARR_API_KEY", ""), "endpoint": "series"},
}

# Arr language name -> tags seen in MKV language fields (ISO 639-2 B/T and 639-1).
LANG_CODES = {
    "English": {"eng", "en"}, "Italian": {"ita", "it"}, "Japanese": {"jpn", "ja"},
    "French": {"fre", "fra", "fr"}, "German": {"ger", "deu", "de"},
    "Spanish": {"spa", "es"}, "Portuguese": {"por", "pt"}, "Korean": {"kor", "ko"},
    "Chinese": {"chi", "zho", "zh", "cmn", "yue"}, "Cantonese": {"yue", "chi", "zho"},
    "Mandarin": {"cmn", "chi", "zho"}, "Hindi": {"hin", "hi"}, "Danish": {"dan", "da"},
    "Swedish": {"swe", "sv"}, "Norwegian": {"nor", "nob", "nno", "no"},
    "Dutch": {"dut", "nld", "nl"}, "Russian": {"rus", "ru"}, "Polish": {"pol", "pl"},
    "Arabic": {"ara", "ar"}, "Hebrew": {"heb", "he"}, "Turkish": {"tur", "tr"},
    "Greek": {"gre", "ell", "el"}, "Finnish": {"fin", "fi"}, "Czech": {"cze", "ces", "cs"},
    "Hungarian": {"hun", "hu"}, "Thai": {"tha", "th"}, "Icelandic": {"ice", "isl", "is"},
}
ENGLISH = LANG_CODES["English"]

# An English default is left alone even when the original language is something else
# (e.g. Japanese anime or Ghibli with an English dub flagged default). Set
# DEFAULT_AUDIO_KEEP_ENGLISH=0 to always switch to the original language.
KEEP_ENGLISH = os.environ.get("DEFAULT_AUDIO_KEEP_ENGLISH", "1") != "0"

# Track titles that mark something other than the main mix.
NOT_MAIN_RE = re.compile(r"comment|descri|narrat|\bAD\b|isolated|score only|karaoke",
                         re.IGNORECASE)


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line)
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, "a") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def arr_key(app):
    if APPS[app]["key"]:
        return APPS[app]["key"]
    try:
        return ET.parse(ARR_CONFIG.format(app=app)).getroot().findtext("ApiKey") or ""
    except (OSError, ET.ParseError):
        return ""


def http_json(url, headers=None, method="GET"):
    req = urllib.request.Request(url, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
    return json.loads(body) if body else None


def original_languages():
    """Map host folder path -> original language name, from Radarr and Sonarr."""
    folders = {}
    for app, cfg in APPS.items():
        key = arr_key(app)
        if not key:
            log(f"WARN: no API key for {app}; its titles fall back to English")
            continue
        try:
            items = http_json(f"{cfg['url']}/api/v3/{cfg['endpoint']}", {"X-Api-Key": key})
        except Exception as exc:  # noqa: BLE001 - keep going with the other app
            log(f"WARN: {app} API unavailable ({exc}); its titles fall back to English")
            continue
        for item in items:
            lang = (item.get("originalLanguage") or {}).get("name")
            path = item.get("path") or ""
            if lang and path.startswith(MEDIA_CONTAINER + "/"):
                folders[MEDIA_HOST + path[len(MEDIA_CONTAINER):]] = lang
    return folders


def language_for(path, folders):
    d = os.path.dirname(path)
    while d.startswith(MEDIA_HOST) and d != MEDIA_HOST:
        if d in folders:
            return folders[d]
        d = os.path.dirname(d)
    return None


def audio_tracks(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
         "stream=index:stream_tags=language,title:stream_disposition=default",
         "-of", "json", path],
        capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:200] or "ffprobe failed")
    tracks = []
    for n, s in enumerate(json.loads(out.stdout).get("streams", []), start=1):
        tags = {k.lower(): v for k, v in (s.get("tags") or {}).items()}
        tracks.append({
            "n": n,  # 1-based position among audio tracks = mkvpropedit's track:aN
            "lang": (tags.get("language") or "und").lower(),
            "title": tags.get("title") or "",
            "default": bool((s.get("disposition") or {}).get("default")),
        })
    return tracks


def pick(tracks, orig_lang):
    main = [t for t in tracks if not NOT_MAIN_RE.search(t["title"])]
    wanted = [LANG_CODES.get(orig_lang, set())] if orig_lang else []
    wanted.append(ENGLISH)
    for codes in wanted:
        for t in main:
            if t["lang"] in codes:
                return t
    return None


def process(path, folders, dry_run):
    """Return True if the file was (or, in dry-run, would be) changed."""
    tracks = audio_tracks(path)
    if len(tracks) < 2:
        return False
    orig = language_for(path, folders)
    target = pick(tracks, orig)
    if target is None:
        return False
    # What plays today: the first track flagged default, else the first track.
    playing = next((t for t in tracks if t["default"]), tracks[0])
    ok_langs = set(LANG_CODES.get(orig, set()))
    if KEEP_ENGLISH:
        ok_langs |= ENGLISH
    if playing["lang"] in ok_langs and not NOT_MAIN_RE.search(playing["title"]):
        return False
    before = ",".join(f"{t['lang']}{'*' if t['default'] else ''}" for t in tracks)
    rel = os.path.relpath(path, MEDIA_HOST)
    log(f"{'WOULD SET' if dry_run else 'SET'} default=a{target['n']} ({target['lang']}, "
        f"original={orig or 'unknown'}) was [{before}] {rel}")
    if dry_run:
        return True
    cmd = ["mkvpropedit", "--quiet", path]
    for t in tracks:
        cmd += ["--edit", f"track:a{t['n']}",
                "--set", f"flag-default={1 if t['n'] == target['n'] else 0}"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode not in (0, 1):  # 1 = warnings only
        raise RuntimeError(res.stdout.strip()[:300] or res.stderr.strip()[:300])
    return True


def plex_rescan(dirs):
    try:
        token = ET.parse(PLEX_PREFS).getroot().get("PlexOnlineToken")
    except (OSError, ET.ParseError):
        token = None
    if not token:
        log("WARN: no Plex token readable; Plex will pick changes up on its next scan")
        return
    try:
        root = ET.fromstring(urllib.request.urlopen(
            f"{PLEX_URL}/library/sections?X-Plex-Token={token}", timeout=30).read())
    except Exception as exc:  # noqa: BLE001
        log(f"WARN: Plex unreachable ({exc}); it will pick changes up on its next scan")
        return
    sections = [(d.get("key"), loc.get("path")) for d in root.findall("Directory")
                for loc in d.findall("Location")]
    for host_dir in sorted(dirs):
        cdir = MEDIA_CONTAINER + host_dir[len(MEDIA_HOST):]
        for key, loc in sections:
            if loc and (cdir == loc or cdir.startswith(loc.rstrip("/") + "/")):
                qs = urllib.parse.urlencode({"path": cdir, "X-Plex-Token": token})
                try:
                    urllib.request.urlopen(urllib.request.Request(
                        f"{PLEX_URL}/library/sections/{key}/refresh?{qs}"), timeout=30)
                except Exception as exc:  # noqa: BLE001
                    log(f"WARN: Plex rescan of {cdir} failed ({exc})")
                break


def changed_at(path):
    # ctime, not mtime: Sonarr/Radarr import by rename, which keeps the download's old
    # mtime but always bumps ctime.
    return os.stat(path).st_ctime


def candidates(args, since):
    if args.paths:
        roots = args.paths
    else:
        roots = LIBRARY_DIRS
    for root in roots:
        root = os.path.abspath(root)
        if os.path.isfile(root):
            yield os.path.abspath(root)
            continue
        for dirpath, _, files in os.walk(root):
            for name in files:
                low = name.lower()
                if not low.endswith(".mkv") or name.startswith("._") or "sample" in low:
                    continue
                p = os.path.join(dirpath, name)
                if since is not None:
                    try:
                        if changed_at(p) <= since:
                            continue
                    except OSError:
                        continue
                yield p


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    incremental = not args.paths and not args.all
    since = None
    cutoff = time.time() - SETTLE_SECONDS
    if incremental:
        try:
            since = os.path.getmtime(STATE_FILE)
        except OSError:
            # First run: only look back a day; use --all for a full backfill.
            since = time.time() - 86400

    folders = original_languages()
    changed_dirs, changed, errors = set(), 0, 0
    for path in candidates(args, since):
        if incremental and changed_at(path) > cutoff:
            continue
        try:
            if process(path, folders, args.dry_run):
                changed += 1
                changed_dirs.add(os.path.dirname(path))
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the run
            errors += 1
            log(f"ERROR {os.path.relpath(path, MEDIA_HOST)}: {exc}")

    if changed_dirs and not args.dry_run:
        plex_rescan(changed_dirs)
    if incremental and not args.dry_run:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "a"):
            pass
        os.utime(STATE_FILE, (cutoff, cutoff))
    if changed or errors or not incremental:
        log(f"done: {changed} file(s) {'to change' if args.dry_run else 'changed'}, {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
