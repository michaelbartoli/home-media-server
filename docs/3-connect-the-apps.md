# 3. Connect the apps

The apps are running but don't know about each other yet. You do this once, in your browser, in this
order. Menus move around a little between versions; the names should still be close.

Two things to know first:

- **Addresses.** In *your browser*, use `http://YOUR-SERVER-IP:port`. When one *app* asks for the
  address of another, use its name, such as `http://sonarr:8989`. The apps share a private network
  where those names work.
- **API keys.** An API key is a password that apps use with each other. Each app shows its own under
  **Settings → General**.

## qBittorrent

Open `http://YOUR-SERVER-IP:8080`. The user is `admin`, and the first password is in its log:

```bash
docker logs qbittorrent 2>&1 | grep -i password
```

Open the options (the gear icon) and set:

| Tab | Setting | Value |
|---|---|---|
| Web UI | Password | Your own. Otherwise a new one is made at every restart. |
| Downloads | Default Torrent Management Mode | **Automatic** |
| Downloads | Default Save Path | `/downloads/staging/complete` |
| Downloads | Keep incomplete torrents in | `/downloads/staging/active` |
| Downloads | Excluded file names (turn on) | `*.exe`, `*.scr`, `*.bat`, `*.cmd`, `*.com`, `*.msi`, `*.vbs`, `*.ps1`, `*.lnk`, one per line |
| BitTorrent | Seeding Limits: When ratio reaches | `1` |
| BitTorrent | Seeding Limits: When total seeding time reaches | `10080` minutes (7 days), then **Stop torrent** |
| Advanced | Network interface | `tun0` (this is the VPN) |

"Automatic" matters: without it, the folders you set next are ignored and nothing reaches your library.
The seeding limit matters too: Sonarr and Radarr only clear a finished download once it has stopped. Without a time limit, unpopular
downloads would never stop, and would slowly fill your drive.
While a finished download is still being shared, it takes up space twice: once in downloads and once in
your library. If space is tight, use a shorter time.

Save. Then, in the left column, right-click **Categories**, choose **Add category**, and add these, all with
the save path `/downloads/staging/arr-complete`:

- `sonarr`
- `radarr`
- `lidarr` (if you use music)

## Sonarr (TV) and Radarr (movies)

Open Sonarr at `http://YOUR-SERVER-IP:8989`. It asks you to create a login. Then:

1. **Settings → Media Management:** turn on **Rename Episodes**. Under **Root Folders**, add
   `/media/tv_shows`.
2. **Settings → Download Clients:** add **qBittorrent**. Host `gluetun`, port `8080`, your
   qBittorrent login, category `sonarr`. Press **Test**, then **Save**. (The host is `gluetun`
   because qBittorrent lives inside its network.)
3. **Settings → General:** copy the API key for later.

Do the same in Radarr at `http://YOUR-SERVER-IP:7878`, with **Rename Movies**, root folder
`/media/movies` and category `radarr`.

For music, first set `COMPOSE_PROFILES=music` in `.env` and run `docker compose up -d`. Then do the same in Lidarr at `http://YOUR-SERVER-IP:8686`, with **Rename Tracks**, root
folder `/media/music` and category `lidarr`.

## Prowlarr

Open `http://YOUR-SERVER-IP:9696` and create a login.

1. **Settings → Indexers**, under **Indexer Proxies**: add **FlareSolverr**. Host `http://flaresolverr:8191`, and give it a tag
   named `flaresolverr`.
2. **Indexers → Add Indexer:** add the sites you want searched. If one fails its test with a
   message about Cloudflare, give it the `flaresolverr` tag and test again. If you can, press
   **Show Advanced** and set **Apps Minimum Seeders** to about 5, so you don't get downloads nobody is sharing.
3. **Settings → Apps:** add each app, with its API key.

| App | Prowlarr Server | App Server |
|---|---|---|
| Sonarr | `http://prowlarr:9696` | `http://sonarr:8989` |
| Radarr | `http://prowlarr:9696` | `http://radarr:7878` |
| Lidarr | `http://prowlarr:9696` | `http://lidarr:8686` |

**Check:** in Sonarr, **Settings → Indexers** should now list your sites. If you use tags on an app
here, it only receives indexers that share a tag with it, so leave app tags empty.

## Plex

Open `http://YOUR-SERVER-IP:32400/web` and sign in.

1. Add a **Movies** library pointing to `/media/movies`, and a **TV Shows** library pointing to
   `/media/tv_shows`. For music, add `/media/music`.
2. With Plex Pass, go to **Settings → Transcoder** and turn on **Use hardware acceleration when
   available**.

So that new items show up right away, go back to Sonarr and Radarr: **Settings → Connect → Plex
Media Server**, host YOUR-SERVER-IP, port `32400`, and sign in.

If Plex says "Not authorized" or doesn't offer to set up the server, see
[Troubleshooting](troubleshooting.md#plex-says-not-authorized-or-i-cant-find-my-server).

## Try it

1. In Radarr, choose **Add New** and search for a public-domain film, such as *Night of the Living
   Dead* (1968). Tick **Start search for missing movie** and add it.
2. **Activity → Queue** shows it downloading. qBittorrent shows it too.
3. When it finishes, Radarr moves it to your library within a few minutes, and Plex shows it.

That's the whole system working. If it gets stuck, [Troubleshooting](troubleshooting.md) goes through
it step by step.

Next: [add books](4-books.md), [add your own discs](5-add-your-own-discs.md), look at the [background helpers](../scripts/README.md), and read
[Maintenance](maintenance.md) so you know how to update and back up.
