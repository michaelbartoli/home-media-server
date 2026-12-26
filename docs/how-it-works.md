# How it works

## What happens when you request something

1. You add a show in **Sonarr** (or a movie in **Radarr**, or an album in **Lidarr**).
2. Sonarr asks **Prowlarr** to search all your sites, and picks the best result that fits your
   quality settings. **FlareSolverr** helps with sites that check for a real browser.
3. Sonarr hands it to **qBittorrent**, labelled with the category `sonarr`.
4. qBittorrent downloads it. All its traffic goes through **Gluetun**, the VPN. If the VPN
   drops, qBittorrent has no connection at all, so nothing leaks.
5. The finished file lands in the folder for that category. Sonarr notices, renames it, and moves
   it into your library.
6. **Plex** shows it.

Sonarr also keeps watching for new episodes, so this repeats without you.

Discs you own skip all of this: you copy the files straight into the library. See
[Add your own discs](5-add-your-own-discs.md).

Books take a slightly different route, with a virus scan in the middle:
**LazyLibrarian** → qBittorrent → scanner → LazyLibrarian → **Kavita** or **Audiobookshelf**.

## Where everything lives

There are three main folders, set in `.env`. They can all be on one drive, or
on different ones. Keeping them apart means you can replace or back up one without touching the others.

```
~/docker/                      SETTINGS (CONFIG_DIR). Small but precious: back this up.
├── arr/                         prowlarr, sonarr, radarr, lidarr
├── books/                       lazylibrarian, kavita, audiobookshelf
├── plex/
└── qbittorrent/

~/downloads/staging/           DOWNLOADS (DOWNLOADS_DIR). Temporary.
├── active/                      still downloading
├── arr-complete/                finished, waiting for Sonarr, Radarr or Lidarr
├── complete/                    finished, waiting for the virus scanner (books, and anything you add by hand)
├── verified/                    passed the scan
└── quarantine/                  failed the scan

/mnt/media/                    LIBRARY (MEDIA_DIR). Big.
├── movies/
├── tv_shows/
├── music/
└── reading/                     books, audiobooks, magazines, comics, manga
```

Each app sees these folders under a different, shorter name. `/mnt/media/movies` on the server is
`/media/movies` inside Radarr and Plex, and `~/downloads` is `/downloads`. That's why the guide has you
type `/media/movies` into Radarr.

## Addresses

| App | In your browser | From another app |
|---|---|---|
| Plex | `http://YOUR-SERVER-IP:32400/web` | `YOUR-SERVER-IP`, port `32400` |
| Sonarr | `http://YOUR-SERVER-IP:8989` | `http://sonarr:8989` |
| Radarr | `http://YOUR-SERVER-IP:7878` | `http://radarr:7878` |
| Lidarr | `http://YOUR-SERVER-IP:8686` | `http://lidarr:8686` |
| Prowlarr | `http://YOUR-SERVER-IP:9696` | `http://prowlarr:9696` |
| qBittorrent | `http://YOUR-SERVER-IP:8080` | `gluetun`, port `8080` |
| FlareSolverr | none | `http://flaresolverr:8191` |
| LazyLibrarian | `http://YOUR-SERVER-IP:5299` | `http://lazylibrarian:5299` |
| Kavita | `http://YOUR-SERVER-IP:5000` | not needed |
| Audiobookshelf | `http://YOUR-SERVER-IP:13378` | not needed |

## Glossary

| Word | Meaning |
|---|---|
| **Container** | An app in its own sealed box, with everything it needs. Removing one doesn't delete your settings, which live in `~/docker`. |
| **Docker Compose** | The tool that reads `compose.yaml` and starts all the containers. |
| **Image** | The downloadable package a container is made from. Updating an app means getting a newer image. |
| **Port** | The number after the `:` in an address. It says which app on the server you want. |
| **Torrent** | A way of downloading a file in pieces from other people who have it. |
| **Seeder** | Someone sharing the complete file. No seeders means the download never finishes. |
| **Indexer** | A site that lists torrents. |
| **VPN** | A private tunnel to another company's servers. Others see its address instead of yours. |
| **Transcoding** | Converting a video while you watch, because your device can't play the original. |
| **RAID** | Several drives acting as one, so that one can fail without losing everything. |
