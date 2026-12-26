#!/usr/bin/env python3
"""Patch three LazyLibrarian magazine bugs that hit weeklies like The New Yorker.

LazyLibrarian's date parser (magazinescan.get_dateparts) has no form for a day range,
so a double issue such as "The New Yorker - August 24 - 31, 2026" or "... December 22 &
29, 2025" parses as just the year (style 15, date "2026"). That causes:

1. Double issues are never grabbed. A search compares each result's date with the
   newest issue on file; "2026" sorts before "2026-11-02", so the double issue counts as
   old and goes into pastissues as Skipped. Fix: for each active magazine, mark Wanted
   (LazyLibrarian's own mark_past_issues handler) every Skipped past issue whose real
   date, read here, is newer than the newest issue on file and not already present.
2. Double issues get a year-only name. An import names the file with mag_dest_file
   ("$Title Vol.$IssueYear #$IssueMNum$IssueDay"), which falls back to "$Title - 2026",
   so every double issue of a year would land on the same file name. Fix: for issues
   whose IssueDate is only a year, read the real date from the PDF text, rename the
   .pdf/.jpg/.opf to the normal pattern and update the issues row.
3. Each .opf points its cover at the previous issue's .jpg (seen on every import
   2026-11-17). Fix: point it at its own .jpg.

Runs as a oneshot from artemis2-magazine-fixups.timer. Use --dry-run to only report.
LazyLibrarian's own library scan is NOT used for (2): it reads "Vol.2026 #914" back as
volume/issue 20260914, not as a date.
"""
import argparse
import collections
import datetime as dt
import glob
import os
import re
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request

LL_CONFIG = os.environ.get("LL_CONFIG", os.path.expanduser("~/docker/books/lazylibrarian/config"))
LL_DB = os.path.join(LL_CONFIG, "lazylibrarian.db")
LL_ENV = os.environ.get("LL_ENV", os.path.expanduser("~/secrets/lazylibrarian.env"))
# The container sees magazines at /magazines; this host path is the same directory.
MAG_HOST_DIR = os.environ.get("MAG_HOST_DIR", "/mnt/media/reading/magazines")
MAG_CONTAINER_DIR = "/magazines"
LOG_FILE = os.environ.get("MAGFIX_LOG", os.path.expanduser("~/logs/ll-magazine-fixups.log"))

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
# "August 24 - 31, 2026", "December 22 & 29, 2025", "Dec 29, 2025 - Jan 5, 2026",
# "February 16 & 23 2026", and LazyLibrarian's stored form with the dash or & already
# turned into spaces: "August 24   31, 2026". Only the first day matters: it is the
# issue's cover date. Groups: month, day, first year (optional), second year.
DOUBLE_RE = re.compile(MON + r"\.?\s+(\d{1,2})(?:,?\s*(\d{4}))?\s*(?:-|–|—|&|and|\s)\s*(?:"
                       + MON + r"\.?\s+)?\d{1,2},?\s+(\d{4})", re.I)
SINGLE_RE = re.compile(MON + r"\.?\s+(\d{1,2}),?\s+(\d{4})", re.I)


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


def normalise(text):
    # Uploaders use runs of spaces, underscores and dots for separators.
    return re.sub(r"[\s_.]+", " ", text)


def to_date(mon, day, year):
    key = mon.lower().rstrip(".")
    month = MONTHS.get(key) or MONTHS.get(key[:3])
    try:
        return dt.date(int(year), month, int(day)) if month else None
    except ValueError:
        return None


def double_match_date(m):
    return to_date(m.group(1), m.group(2), m.group(3) or m.group(5))


def double_issue_date(title):
    m = DOUBLE_RE.search(normalise(title))
    return double_match_date(m) if m else None


def date_from_pdf(path, year):
    """Most frequent cover-style date on the first pages, restricted to the expected year."""
    try:
        text = subprocess.run(["pdftotext", "-l", "4", path, "-"], capture_output=True,
                              text=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = normalise(text)
    found = collections.Counter()
    dates = [double_match_date(m) for m in DOUBLE_RE.finditer(text)]
    dates += [to_date(m.group(1), m.group(2), m.group(3)) for m in SINGLE_RE.finditer(text)]
    for d in dates:
        if d and str(d.year) == year:
            found[d] += 1
    return found.most_common(1)[0][0] if found else None


def issue_basename(title, d):
    # Same pattern as config.ini mag_dest_file: $Title Vol.$IssueYear #$IssueMNum$IssueDay
    return f"{title} Vol.{d.year} #{d.month}{d.day:02d}"


def host_path(container_path):
    return MAG_HOST_DIR + container_path[len(MAG_CONTAINER_DIR):] if container_path.startswith(MAG_CONTAINER_DIR) else container_path


def container_path(host):
    return MAG_CONTAINER_DIR + host[len(MAG_HOST_DIR):]


def connect(readonly):
    if readonly:
        return sqlite3.connect(f"file:{LL_DB}?mode=ro", uri=True, timeout=30)
    return sqlite3.connect(LL_DB, timeout=30)


def grab_double_issues(dry_run):
    db = connect(readonly=True)
    mags = db.execute("SELECT Title FROM magazines WHERE Status='Active'").fetchall()
    wanted = []
    for (title,) in mags:
        dates = {r[0] for r in db.execute("SELECT IssueDate FROM issues WHERE Title=?", (title,))}
        full = sorted(d for d in dates if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""))
        if not full:
            continue  # nothing on file yet: LazyLibrarian decides what "new" means
        newest = dt.date.fromisoformat(full[-1])
        seen = set()
        for url, nzbtitle in db.execute(
                "SELECT NZBurl, NZBtitle FROM pastissues WHERE BookID=? AND Status='Skipped'", (title,)):
            d = double_issue_date(nzbtitle)
            if not d or d <= newest or d.isoformat() in dates or d in seen:
                continue
            seen.add(d)
            wanted.append((title, nzbtitle, url))
    db.close()
    if not wanted:
        return 0
    for title, nzbtitle, _ in wanted:
        log(f"{'DRY ' if dry_run else ''}want double issue: {title} | {nzbtitle}")
    if not dry_run:
        ll_url = read_env(LL_ENV)["LL_URL"].rstrip("/")
        form = [(url, "on") for _, _, url in wanted] + [("action", "Wanted")]
        req = urllib.request.Request(ll_url + "/mark_past_issues", urllib.parse.urlencode(form).encode())
        opener = urllib.request.build_opener(NoRedirect)
        try:
            opener.open(req, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303):  # it redirects back to the page on success
                raise
    return len(wanted)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fix_year_only_issues(dry_run):
    db = connect(readonly=True)
    rows = db.execute("SELECT Title, IssueID, IssueDate, IssueFile FROM issues "
                      "WHERE length(IssueDate)=4").fetchall()
    db.close()
    fixed = 0
    for title, issueid, year, ifile in rows:
        pdf = host_path(ifile)
        if not os.path.exists(pdf):
            continue
        d = date_from_pdf(pdf, year)
        if not d:
            log(f"no date found in {pdf}, left as is")
            continue
        folder = os.path.dirname(pdf)
        new_base = issue_basename(title, d)
        new_pdf = os.path.join(folder, new_base + os.path.splitext(pdf)[1])
        if os.path.exists(new_pdf):
            log(f"skip {pdf}: {new_pdf} already exists")
            continue
        log(f"{'DRY ' if dry_run else ''}rename {os.path.basename(pdf)} -> {os.path.basename(new_pdf)} ({d})")
        if dry_run:
            continue
        old_base = os.path.splitext(pdf)[0]
        for ext in (os.path.splitext(pdf)[1], ".jpg", ".opf"):
            if os.path.exists(old_base + ext):
                os.rename(old_base + ext, os.path.join(folder, new_base + ext))
        opf = os.path.join(folder, new_base + ".opf")
        if os.path.exists(opf):
            with open(opf) as f:
                s = f.read()
            s = s.replace(os.path.basename(old_base), new_base)
            with open(opf, "w") as f:
                f.write(s)
        db = connect(readonly=False)
        db.execute("UPDATE issues SET IssueDate=?, IssueFile=? WHERE IssueID=?",
                   (d.isoformat(), container_path(new_pdf), issueid))
        db.commit()
        db.close()
        fixed += 1
    return fixed


def fix_opf_covers(dry_run):
    fixed = 0
    for opf in glob.glob(os.path.join(MAG_HOST_DIR, "*", "*.opf")):
        base = os.path.splitext(os.path.basename(opf))[0]
        if not os.path.exists(os.path.join(os.path.dirname(opf), base + ".jpg")):
            continue
        with open(opf) as f:
            s = f.read()
        new = re.sub(r'<reference href="[^"]*" type="cover"',
                     lambda _: f'<reference href="{base}.jpg" type="cover"', s)
        if new != s:
            fixed += 1
            if not dry_run:
                with open(opf, "w") as f:
                    f.write(new)
    if fixed:
        log(f"{'DRY ' if dry_run else ''}fixed cover reference in {fixed} .opf file(s)")
    return fixed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    n1 = grab_double_issues(args.dry_run)
    n2 = fix_year_only_issues(args.dry_run)
    n3 = fix_opf_covers(args.dry_run)
    print(f"double issues wanted: {n1}, year-only issues renamed: {n2}, opf covers fixed: {n3}")


if __name__ == "__main__":
    main()
