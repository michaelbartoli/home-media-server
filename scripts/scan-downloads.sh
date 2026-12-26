#!/bin/bash
# Download scanner: watches complete/, scans with ClamAV, routes to verified/ or quarantine/

STAGING="${DOWNLOADS_DIR:-$HOME/downloads}/staging"
COMPLETE="$STAGING/complete"
VERIFIED="$STAGING/verified"
QUARANTINE="$STAGING/quarantine"
LOG="/var/log/download-scanner.log"

# Minimum age (seconds) before a directory is considered fully written and safe to scan
DIR_SETTLE_SECS=120

# Extensions that should never legitimately appear in a movie/TV/music release.
# Fake torrents disguised as episodes (e.g. "Show S01E01 ... .exe") have been
# observed slipping past ClamAV signature/PUA detection, so these are blocked
# on filename alone, independent of what clamscan says.
BLOCKED_EXT_REGEX='\.(exe|scr|bat|cmd|com|msi|jar|vbs|ps1|js)$'

# LazyLibrarian imports a book as soon as qBittorrent reports it complete; if that lands before this
# scanner has moved it to verified/ (the only download folder LazyLibrarian can see), it marks the book
# Failed and blocks the release. Its PP_DELAY setting doesn't help: it never records a completion time
# for qBittorrent. So LazyLibrarian's own import run is set to once a day, and this scanner asks it to
# import right after a clean scan instead. Key file (optional): LL_URL=..., LL_API_KEY=...
LL_ENV="$HOME/secrets/lazylibrarian.env"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG"
}

has_blocked_extension() {
    local item="$1"
    if [[ -d "$item" ]]; then
        # BDMV/JAR/*.jar are legitimate Blu-ray menu files in disc rips.
        find "$item" -regextype posix-extended -type f -iregex ".*${BLOCKED_EXT_REGEX}" -not -ipath '*/BDMV/*' 2>/dev/null | grep -q .
    else
        [[ "$item" =~ $BLOCKED_EXT_REGEX ]]
    fi
}

scan_item() {
    local item="$1"
    # Strip any trailing slash
    item="${item%/}"
    local name
    name=$(basename "$item")

    # Guard: item must still exist (avoid races)
    if [[ ! -e "$item" ]]; then
        log "SKIP: $name no longer exists"
        return
    fi

    if has_blocked_extension "$item"; then
        log "BLOCKED EXTENSION: $name → quarantine/ (skipped scan, executable/script file in a media download)"
        mv "$item" "$QUARANTINE/"
        return
    fi

    log "SCAN START: $name"
    clamscan -r --quiet --infected --detect-pua=yes "$item" >> "$LOG" 2>&1
    local exit_code=$?

    case $exit_code in
        0)
            log "CLEAN: $name → verified/"
            mv "$item" "$VERIFIED/"
            notify_lazylibrarian
            ;;
        1)
            log "THREAT DETECTED: $name → quarantine/"
            mv "$item" "$QUARANTINE/"
            ;;
        *)
            log "SCAN ERROR (exit $exit_code): $name — leaving in complete/ for manual review"
            ;;
    esac
}

# Ask LazyLibrarian to import, but only once nothing else is waiting in complete/: a book that finished
# downloading but isn't scanned yet would be marked Failed by the same import run. Items untouched for an
# hour (e.g. a scan error left for manual review) don't hold it up; the daily import run is the fallback.
notify_lazylibrarian() {
    [[ -r "$LL_ENV" ]] || return 0
    local pending
    pending=$(find "$COMPLETE" -mindepth 1 -maxdepth 1 -mmin -60 2>/dev/null | head -1)
    [[ -n "$pending" ]] && return 0
    (
        # shellcheck disable=SC1090
        . "$LL_ENV"
        # forceProcess only answers once the import run has finished, which takes longer than
        # 30 s, so the old -m 30 logged "import request failed" on every successful import.
        curl -s -m 900 -o /dev/null "${LL_URL}/api?apikey=${LL_API_KEY}&cmd=forceProcess" \
            || log "LazyLibrarian import request failed"
    ) &
}

# Background sweep: every 5 minutes, pick up anything in complete/ that inotifywait missed.
# Only processes items that have settled (not modified in the last DIR_SETTLE_SECS seconds).
sweep_complete() {
    while true; do
        sleep 300
        for item in "$COMPLETE"/*; do
            [[ -e "$item" ]] || continue
            local name
            name=$(basename "$item")
            # Skip if already queued/processed (in verified or quarantine)
            [[ -e "$VERIFIED/$name" ]]    && continue
            [[ -e "$QUARANTINE/$name" ]]  && continue
            # Only process if settled (last modification older than DIR_SETTLE_SECS)
            local mtime
            mtime=$(stat -c %Y "$item" 2>/dev/null) || continue
            local now
            now=$(date +%s)
            (( now - mtime < DIR_SETTLE_SECS )) && continue
            log "SWEEP: picking up missed item: $name"
            scan_item "$item"
        done
    done
}

log "Download scanner started. Watching $COMPLETE"

# Start background sweep loop
sweep_complete &

# Scan anything already sitting in complete/ at startup (caught after a restart)
for item in "$COMPLETE"/*; do
    [[ -e "$item" ]] || continue
    log "STARTUP SCAN: $(basename "$item")"
    scan_item "$item"
done

# -e moved_to  catches qBittorrent moving a completed single-file torrent into complete/
# -e close_write catches direct file drops into complete/
# NOTE: qBittorrent v5 multi-file torrents create the directory directly (not moved_to),
#       so they are picked up by the sweep loop above instead.
inotifywait -m -e moved_to -e close_write --format '%w%f' "$COMPLETE" | while IFS= read -r item; do
    scan_item "$item"
done
