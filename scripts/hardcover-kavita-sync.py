#!/usr/bin/env python3
"""Mirror Hardcover shelves onto Kavita's Books library.

  Read              -> series marked read (plus your Hardcover star rating)
  Currently Reading -> "Currently Reading" collection, and the reading position
                       Hardcover holds (a percentage) as Kavita page progress
  Want to Read      -> Want to Read list

Each book is applied once (state file), so progress made in Kavita afterwards isn't
overwritten; a book that moves shelf on Hardcover is re-applied. A reading position is
only ever moved forward, and only re-applied when Hardcover's percentage changes. It
lands on the right Kavita page (an EPUB page is a chapter), not the exact line. Books LazyLibrarian
hasn't delivered yet are picked up by a later run -- each run asks Kavita to scan the
Books library first, since folder watching is off. (LazyLibrarian's own Hardcover
sync is what queues Want to Read books for download.)

Runs as a oneshot from artemis2-hardcover-sync.timer. Needs ~/secrets/kavita.env with
KAVITA_URL and KAVITA_API_KEY (Kavita > User settings > API key); the Hardcover token
is the one saved on LazyLibrarian's admin user. --dry-run only reports matches.
"""
import json, os, re, sqlite3, sys, time, unicodedata, urllib.request

HC_URL = "https://api.hardcover.app/v1/graphql"
LL_DB = os.path.expanduser("~/docker/books/lazylibrarian/config/lazylibrarian.db")
ENV = os.path.expanduser("~/secrets/kavita.env")
DB = os.path.expanduser("~/docker/books/kavita/config/kavita.db")
STATE = os.path.expanduser("~/.local/state/hardcover-kavita-sync.json")
LIBRARY_ID = 1
COLLECTION = "Currently Reading"


def env():
    out = {}
    for line in open(ENV):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            out[k] = v
    return out


def norm(title):
    title = re.sub(r"\s*\([^)]*#[\d.]+\)\s*$", "", title)   # "(Dune, #1)"
    title = title.split(":")[0]                              # subtitle
    title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    title = re.sub(r"[^a-z0-9 ]", "", title.lower().replace("&", "and"))
    return re.sub(r"^(the|a|an) ", "", re.sub(r"\s+", " ", title).strip())


class Kavita:
    def __init__(self, url, key):
        self.url = url.rstrip("/")
        auth = self.call("POST", f"/api/Plugin/authenticate?apiKey={key}&pluginName=hardcover-sync", auth=False)
        self.token = auth["token"]

    def call(self, method, path, body=None, auth=True):
        req = urllib.request.Request(self.url + path, method=method,
                                     data=None if body is None else json.dumps(body).encode())
        req.add_header("Content-Type", "application/json")
        if auth:
            req.add_header("Authorization", "Bearer " + self.token)
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
        return json.loads(data) if data[:1] in (b"{", b"[") else None


def hardcover_books():
    c = sqlite3.connect(f"file:{LL_DB}?mode=ro", uri=True)
    token = c.execute("select hc_token from users where UserName='admin'").fetchone()[0].strip()
    if not token.startswith("Bearer "):
        token = "Bearer " + token
    query = "{ me { user_books { id status_id rating book { title } user_book_reads(order_by: {id: desc}, limit: 1) { progress } } } }"
    req = urllib.request.Request(HC_URL, data=json.dumps({"query": query}).encode(), headers={
        "Content-Type": "application/json", "Authorization": token,
        "User-Agent": "hardcover-kavita-sync"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    if "errors" in data:
        sys.exit(f"Hardcover: {data['errors']}")
    shelves = {1: "to-read", 2: "currently-reading", 3: "read"}
    return [{"key": str(b["id"]), "shelf": shelves[b["status_id"]], "title": b["book"]["title"],
             "rating": b["rating"] or 0,
             "progress": (b["user_book_reads"] or [{}])[0].get("progress") or 0}
            for b in data["data"]["me"][0]["user_books"] if b["status_id"] in shelves]


def series_by_title():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    out = {}
    for sid, name, local in c.execute("select Id, Name, LocalizedName from Series where LibraryId=?", (LIBRARY_ID,)):
        for t in (name, local):
            if t:
                out.setdefault(norm(t), sid)
    return out


def chapter_of(sid):
    """(volume id, chapter id, pages) when the series is a single file, else None."""
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = c.execute("select v.Id, c.Id, c.Pages from Chapter c join Volume v on v.Id=c.VolumeId "
                     "where v.SeriesId=?", (sid,)).fetchall()
    return rows[0] if len(rows) == 1 else None


def apply_positions(k, books, series, state, dry):
    for b in books:
        sid = series.get(norm(b["title"]))
        pct = round(b["progress"], 1)
        mark = b["key"] + ":progress"
        if b["shelf"] != "currently-reading" or not pct or sid is None or state.get(mark) == pct:
            continue
        ch = chapter_of(sid)
        if ch is None:
            continue
        vol, chap, pages = ch
        page = min(pages, round(pct / 100 * pages))
        print(f"position {pct:5.1f}% -> series {sid} page {page}/{pages}: {b['title']}")
        if dry:
            continue
        now = (k.call("GET", f"/api/Reader/get-progress?chapterId={chap}") or {}).get("pageNum", 0)
        if page > now:
            k.call("POST", "/api/Reader/progress", {"volumeId": vol, "chapterId": chap, "pageNum": page,
                                                   "seriesId": sid, "libraryId": LIBRARY_ID})
        state[mark] = pct


def main():
    dry = "--dry-run" in sys.argv
    if not dry and not os.path.exists(ENV):
        print(f"skipping: need {ENV}")
        return
    books = hardcover_books()
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    k = None
    if not dry:
        e = env()
        k = Kavita(e["KAVITA_URL"], e["KAVITA_API_KEY"])
        k.call("POST", f"/api/Library/scan?libraryId={LIBRARY_ID}")
        time.sleep(120)  # the scan runs in the background
    series = series_by_title()

    todo = []
    for b in books:
        shelf, key = b["shelf"], b["key"]
        sid = series.get(norm(b["title"]))
        if sid is None or state.get(key) == shelf:
            continue
        todo.append((b, shelf, sid))
    for b, shelf, sid in todo:
        print(f"{shelf:18} -> series {sid}: {b['title']}")
    if dry:
        apply_positions(k, books, series, state, dry)
        return

    reading = [sid for _, shelf, sid in todo if shelf == "currently-reading"]
    wanted = [sid for _, shelf, sid in todo if shelf == "to-read"]
    finished = [sid for _, shelf, sid in todo if shelf == "read"]

    if finished + reading:  # no longer "want to read" once started
        k.call("POST", "/api/want-to-read/remove-series", {"seriesIds": finished + reading})
    if wanted:
        k.call("POST", "/api/want-to-read/add-series", {"seriesIds": wanted})
    if reading:
        tags = k.call("GET", "/api/Collection") or []
        tag = next((t["id"] for t in tags if t["title"] == COLLECTION), 0)
        k.call("POST", "/api/Collection/update-for-series",
               {"collectionTagId": tag, "collectionTagTitle": COLLECTION, "seriesIds": reading})
    for b, shelf, sid in todo:
        if shelf == "read":
            k.call("POST", "/api/Reader/mark-read", {"seriesId": sid})
            rating = float(b["rating"])
            if rating:
                k.call("POST", "/api/Rating/series", {"seriesId": sid, "userRating": rating})
        state[b["key"]] = shelf
    apply_positions(k, books, series, state, dry)

    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(state, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main()
