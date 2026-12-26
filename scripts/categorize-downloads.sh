#!/bin/bash
set -euo pipefail

ENV_FILE="$HOME/secrets/qbittorrent.env"
LOG="/var/log/artemis2-categorizer.log"
COOKIE_JAR="$(mktemp)"
trap 'rm -f "$COOKIE_JAR"' EXIT

# shellcheck source=/dev/null
source "$ENV_FILE"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG"
}

# Check the HTTP status, not the body. Older qBittorrent replied "Ok." on a
# successful login; current versions return 204 No Content with an EMPTY body.
login_code=$(curl -s -o /dev/null -w "%{http_code}" -c "$COOKIE_JAR" \
    --data-urlencode "username=${QBT_USER}" --data-urlencode "password=${QBT_PASS}" \
    "${QBT_URL}/api/v2/auth/login")

if [[ "$login_code" != "200" && "$login_code" != "204" ]]; then
    log "ERROR: qBittorrent login failed (HTTP $login_code)"
    exit 1
fi

torrents_json=$(curl -s -b "$COOKIE_JAR" "${QBT_URL}/api/v2/torrents/info")

# Guess the category from the name. This script never touches files — Sonarr/Radarr/Lidarr
# do all actual importing once a torrent is categorized correctly.
detect_category() {
    local name="$1"

    if [[ "$name" =~ [Ss][0-9]{2}[Ee][0-9]{2} ]] || [[ "$name" =~ [Ss]eason ]] || [[ "$name" =~ [Ee]pisode ]] || \
       [[ "$name" =~ [Ss][0-9]{2}\.?(COMPLETE|Complete) ]]; then
        echo "sonarr"
        return
    fi

    if [[ "$name" =~ FLAC ]] || [[ "$name" =~ \.mp3 ]] || [[ "$name" =~ Album ]] || \
       [[ "$name" =~ Vinyl ]] || [[ "$name" =~ Acoustic ]]; then
        echo "lidarr"
        return
    fi

    if [[ "$name" =~ \(19[0-9]{2}\) ]] || [[ "$name" =~ \(20[0-9]{2}\) ]] || \
       [[ "$name" =~ BluRay ]] || [[ "$name" =~ REMUX ]] || [[ "$name" =~ WEB-DL ]] || [[ "$name" =~ WEBRip ]]; then
        echo "radarr"
        return
    fi

    echo ""
}

echo "$torrents_json" | jq -c '.[] | select(.category == "")' | while IFS= read -r torrent; do
    hash=$(echo "$torrent" | jq -r '.hash')
    name=$(echo "$torrent" | jq -r '.name')

    category=$(detect_category "$name")

    if [[ -z "$category" ]]; then
        log "SKIP (ambiguous, needs manual category): $name"
        continue
    fi

    curl -s -b "$COOKIE_JAR" --data "hashes=${hash}&category=${category}" \
        "${QBT_URL}/api/v2/torrents/setCategory" >/dev/null
    log "TAGGED: $name -> $category"
done
