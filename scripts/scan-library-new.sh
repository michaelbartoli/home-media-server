#!/bin/bash
# Scan files newly added to the media library (by Radarr/Sonarr/Lidarr/LazyLibrarian imports) and quarantine anything that
# is not what its name claims. Complements qBittorrent's excluded-file-names and the arr apps' own checks.
#   1. File-type sanity check (any size, reads only the first bytes): e.g. a Windows executable named *.mkv.
#   2. ClamAV with PUA detection (clamscan skips files >100MB by default, so this covers small files only).
#      One clamscan run for all new files: it loads its signatures once (~10 s of CPU), so running it
#      per file made a loose-image comic (thousands of jpgs) take hours on an already-hot box.
# Flagged files are moved to the quarantine folder and logged; nothing is ever deleted.
set -uo pipefail

LIB_DIRS=${LIB_DIRS:-"/mnt/media/movies /mnt/media/tv_shows /mnt/media/music /mnt/media/reading"}
STATE_DIR=${STATE_DIR:-"$HOME/.local/state/library-scan"}
QUAR_DIR=${QUAR_DIR:-"$HOME/downloads/staging/quarantine"}
FIRST_RUN_MINUTES=${FIRST_RUN_MINUTES:-1440}
BAD_EXT='\.(exe|scr|bat|cmd|com|msi|vbs|ps1|lnk)$'
BAD_MIME='^(application/x-dosexec|application/x-msdownload|application/vnd\.microsoft\.portable-executable|application/x-executable|application/x-pie-executable|application/x-sharedlib|application/x-elf|text/x-shellscript|application/x-msi|application/x-ms-shortcut)$'
MEDIA_EXT='\.(mkv|mp4|m4v|avi|m2ts|ts|wmv|mov|mpg|mpeg|flv|webm|mp3|flac|m4a|aac|ogg|opus|wav|m4b|epub|pdf|mobi|azw3|cbz|cbr)$'

mkdir -p "$STATE_DIR" "$QUAR_DIR"
STATE="$STATE_DIR/last-run"
START=$(mktemp "$STATE_DIR/start.XXXXXX")
trap 'rm -f "$START"' EXIT

if [ -f "$STATE" ]; then NEWER=(-cnewer "$STATE"); else NEWER=(-cmin "-$FIRST_RUN_MINUTES"); fi

scanned=0; flagged=0
CLAM_LIST=$(mktemp "$STATE_DIR/clamlist.XXXXXX")
trap 'rm -f "$START" "$CLAM_LIST"' EXIT
flag() {  # file, reason
    local f="$1" why="$2" dest
    dest="$QUAR_DIR/$(date +%Y%m%d-%H%M%S)-$(basename "$f")"
    if mv -- "$f" "$dest"; then echo "FLAGGED ($why): $f -> $dest"; else echo "FLAGGED ($why) but could not move: $f"; fi
    flagged=$((flagged + 1))
}

while IFS= read -r -d '' f; do
    scanned=$((scanned + 1))
    name=$(basename "$f")
    shopt -s nocasematch
    if [[ "$name" =~ $BAD_EXT ]]; then flag "$f" "executable/script extension"; shopt -u nocasematch; continue; fi
    if [[ "$name" =~ $MEDIA_EXT ]]; then
        mime=$(file -b --mime-type -- "$f" 2>/dev/null || true)
        if [[ "$mime" =~ $BAD_MIME ]]; then flag "$f" "media file is really $mime"; shopt -u nocasematch; continue; fi
    fi
    shopt -u nocasematch
    size=$(stat -c %s -- "$f" 2>/dev/null || echo 0)
    # --file-list is newline-separated, so a name containing a newline can't go in it.
    if [ "$size" -lt 104857600 ] && [[ "$f" != *$'\n'* ]]; then printf '%s\n' "$f" >> "$CLAM_LIST"; fi
done < <(find $LIB_DIRS -type f "${NEWER[@]}" -print0 2>/dev/null)

# Detections print as "<path>: <signature> FOUND"; split on the last ": " since paths can contain one.
if [ -s "$CLAM_LIST" ]; then
    while IFS= read -r line; do
        [[ "$line" == *" FOUND" ]] || continue
        f="${line%: *}"
        [ -f "$f" ] && flag "$f" "ClamAV detection (${line##*: })"
    done < <(nice -n 19 clamscan --no-summary --infected --detect-pua=yes --file-list="$CLAM_LIST" 2>/dev/null)
fi

touch -r "$START" "$STATE"
echo "library scan complete: $scanned new file(s) checked, $flagged flagged"
