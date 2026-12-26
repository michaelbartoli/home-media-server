# Background helpers

Small programs that run on the server, next to the apps, and fix things the apps don't handle
themselves. **All of them are optional**, except that books need `download-scanner`. Get
everything else working first.

## Which ones do I want?

| Helper | What it does | Runs | Settings file |
|---|---|---|---|
| **`download-scanner`** | Scans finished book downloads for viruses. **Required for books.** | Always | Optional: `lazylibrarian.env` |
| **`library-scan`** | Checks new files in your library for viruses and for programs disguised as videos. Recommended. | Hourly | none |
| **`arr-reaper`** | When a TV or movie download turns out to be fake, removes it and finds another. Recommended. | Every 15 min | `arr.env` |
| **`dead-torrents`** | When nobody has shared a TV or movie download for 7 days, gives up on it and finds another. Recommended. | Every 30 min | `arr.env` and `qbittorrent.env` |
| `arr-backfill` | Slowly searches for older movies and episodes that were never found. Pauses when less than 120 GB is free; on a smaller drive, lower `BACKFILL_MIN_FREE_GB` near the top of the script. | Every 2 hours | `arr.env` |
| `queue-janitor` | Moves downloads nobody is sharing to the back of the queue so they don't block others | Every 15 min | `qbittorrent.env` |
| `categorizer` | Gives a category to torrents you add to qBittorrent by hand | Every 5 min | `qbittorrent.env` |
| `default-audio` | Makes videos with several languages start in the original one | Every 10 min | `arr.env` |
| `magazine-fixups` | Works around LazyLibrarian bugs with weekly magazines | Hourly | `lazylibrarian.env` |
| `hardcover-sync` | Copies your reading lists from hardcover.app to Kavita. Your Hardcover token must be set in LazyLibrarian, and Books must be the first library you made in Kavita. | Every 3 hours | `kavita.env` |

None of them delete files from your library. The scanners move suspicious files to
`~/downloads/staging/quarantine`. `arr-reaper` and `dead-torrents` do delete the bad download itself.

They expect the default folders: `~/docker`, `~/downloads` and `/mnt/media`. If you chose others in
`.env`, change the paths near the top of the script before installing it.

## Installing

First create the settings files for the helpers you chose. Sonarr and Radarr show
their API key under **Settings → General**, Kavita in your user settings, and LazyLibrarian on the Interface
tab of its configuration page.

```bash
mkdir -p ~/secrets && chmod 700 ~/secrets
nano ~/secrets/arr.env
```

| File | Contents |
|---|---|
| `~/secrets/arr.env` | `SONARR_API_KEY=...`<br>`RADARR_API_KEY=...` |
| `~/secrets/qbittorrent.env` | `QBT_URL=http://127.0.0.1:8080`<br>`QBT_USER=admin`<br>`QBT_PASS='...'` |
| `~/secrets/lazylibrarian.env` | `LL_URL=http://127.0.0.1:5299`<br>`LL_API_KEY=...` |
| `~/secrets/kavita.env` | `KAVITA_URL=http://127.0.0.1:5000`<br>`KAVITA_API_KEY=...` |

Then, from the `~/media-server` folder, name the ones you want:

```bash
scripts/install-helpers.sh library-scan arr-reaper
```

It installs what they need and starts them. Run it again after changing a script.

## Checking on them

Most are named `artemis2-` plus the name above, after the server they were written for.
`download-scanner` has no prefix.

```bash
systemctl list-timers 'artemis2-*'             # when each one runs next
journalctl -u artemis2-arr-reaper -n 20        # what one did recently
sudo systemctl disable --now artemis2-arr-reaper.timer    # turn one off
```

Several also write a log in `~/logs`. The scripts ending in `.py`
also have a `--dry-run` option, for testing changes to them: it shows what they would do without doing it. The ones that use
`arr.env` need it loaded first:

```bash
set -a; . ~/secrets/arr.env; set +a
python3 scripts/arr-fake-reaper.py --dry-run
```

## For the curious

Each helper is a script in this folder plus one or two files in [`systemd/`](../systemd), which tell
Debian when to run it. The comment at the top of each script explains the problem it solves. In the
`systemd/` files, `__USER__`, `__HOME__` and `__ARR_ENV__` are filled in by `install-helpers.sh`.
