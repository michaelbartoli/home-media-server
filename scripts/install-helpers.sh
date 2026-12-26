#!/usr/bin/env bash
# Install the optional background helpers described in scripts/README.md.
#
#   scripts/install-helpers.sh                    list the helpers
#   scripts/install-helpers.sh library-scan       install one (or several, separated by spaces)
#   scripts/install-helpers.sh --all              install every one
#
# For each helper this installs any missing Debian packages, copies its script into place, and
# sets up a systemd service or timer to run it. Run it as your normal user, not with sudo; it asks
# for your password when it needs it. It is safe to run again: only what changed is updated.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# File with SONARR_API_KEY and RADARR_API_KEY, for the helpers that talk to those apps.
ARR_ENV_FILE="${ARR_ENV_FILE:-$HOME/secrets/arr.env}"

HELPERS="download-scanner library-scan arr-reaper dead-torrents arr-backfill queue-janitor
         categorizer default-audio magazine-fixups hardcover-sync"

# Sets, for one helper:
#   script   file in scripts/            dest     folder it is installed to
#   units    files in systemd/           needs    commands it uses, as command:debian-package
#   secrets  settings files that must exist first      log  log file it needs permission to write
describe() {
  dest="$HOME/bin" needs="" secrets="" log=""
  units="artemis2-$1.service artemis2-$1.timer"
  case "$1" in
    download-scanner) script=scan-downloads.sh dest=/usr/local/bin units=download-scanner.service
                      needs="clamscan:clamav inotifywait:inotify-tools curl:curl"
                      log=/var/log/download-scanner.log ;;
    library-scan)     script=scan-library-new.sh dest=/usr/local/bin needs="clamscan:clamav file:file" ;;
    arr-reaper)       script=arr-fake-reaper.py secrets="$ARR_ENV_FILE" ;;
    dead-torrents)    script=arr-dead-torrents.py
                      secrets="$ARR_ENV_FILE $HOME/secrets/qbittorrent.env" ;;
    arr-backfill)     script=arr-backfill.py secrets="$ARR_ENV_FILE" ;;
    queue-janitor)    script=qbt-queue-janitor.py secrets="$HOME/secrets/qbittorrent.env" ;;
    categorizer)      script=categorize-downloads.sh needs="jq:jq curl:curl"
                      secrets="$HOME/secrets/qbittorrent.env" log=/var/log/artemis2-categorizer.log ;;
    default-audio)    script=fix-default-audio.py needs="mkvpropedit:mkvtoolnix ffprobe:ffmpeg" secrets="$ARR_ENV_FILE" ;;
    magazine-fixups)  script=ll-magazine-fixups.py needs="pdftotext:poppler-utils"
                      secrets="$HOME/secrets/lazylibrarian.env" ;;
    hardcover-sync)   script=hardcover-kavita-sync.py secrets="$HOME/secrets/kavita.env" ;;
    *) echo "Unknown helper: $1" >&2; return 1 ;;
  esac
}

# Print a unit file with this user's name and folders filled in.
render_unit() {
  sed -e "s|__USER__|$(id -un)|g" -e "s|__HOME__|$HOME|g" -e "s|__ARR_ENV__|$ARR_ENV_FILE|g" \
    "$REPO_DIR/systemd/$1"
}

install_helper() {
  local name="$1" script dest units needs secrets log item unit as_root="" changed=0
  describe "$name" || return 1

  for item in $secrets; do
    if ! sudo test -e "$item"; then
      echo "ERROR: $name needs $item, which doesn't exist. See scripts/README.md." >&2
      return 1
    fi
  done

  for item in $needs; do
    if ! command -v "${item%%:*}" >/dev/null; then
      echo "$name: installing package ${item##*:}"
      sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${item##*:}" || return 1
    fi
  done

  if [[ -n "$log" && ! -e "$log" ]]; then
    sudo install -m 644 -o "$(id -u)" -g "$(id -g)" /dev/null "$log" || return 1
  fi

  [[ "$dest" == "$HOME"/* ]] || as_root=sudo
  if ! cmp -s "$REPO_DIR/scripts/$script" "$dest/$script"; then
    echo "$name: installing $dest/$script"
    $as_root mkdir -p "$dest" || return 1
    $as_root install -m 755 "$REPO_DIR/scripts/$script" "$dest/$script" || return 1
    changed=1
  fi

  for unit in $units; do
    if ! render_unit "$unit" | cmp -s - "/etc/systemd/system/$unit"; then
      echo "$name: installing $unit"
      render_unit "$unit" | sudo tee "/etc/systemd/system/$unit" >/dev/null || return 1
      changed=1
    fi
  done

  # The last unit listed is the one to switch on: the timer, or the service if there is no timer.
  unit="${units##* }"
  if [[ $changed -eq 0 ]] && systemctl is-enabled --quiet "$unit" 2>/dev/null; then
    echo "$name: already up to date"
    return 0
  fi
  sudo systemctl daemon-reload || return 1
  sudo systemctl enable "$unit" || return 1
  sudo systemctl restart "$unit" || return 1
  echo "$name: running"
}

if [[ $# -eq 0 ]]; then
  echo "Usage: scripts/install-helpers.sh NAME... (or --all)"
  echo "Helpers:" $HELPERS
  echo "See scripts/README.md for what each one does."
  exit 0
fi
if [[ $(id -u) -eq 0 ]]; then
  echo "Run this as your normal user, without sudo." >&2
  exit 1
fi
[[ "$1" == "--all" ]] && set -- $HELPERS

failed=0
for name in "$@"; do
  install_helper "$name" || { echo "ERROR: $name was not installed" >&2; failed=1; }
done
exit $failed
