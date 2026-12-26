# Troubleshooting

Start with these two, from the `~/media-server` folder. The answer is usually in the last few lines.

```bash
docker compose ps
docker compose logs --tail 50 sonarr      # or whichever app has the problem
```

LazyLibrarian is the exception: its messages are in `~/docker/books/lazylibrarian/config/log`.

## Starting the apps

### "required variable ... is missing a value"

That setting is empty in `.env`. If there is no `.env` file, run `cp .env.example .env`.

### Gluetun is "unhealthy" and qBittorrent won't start

The VPN isn't connecting. Read `docker compose logs --tail 50 gluetun`, then check in `.env`:

- `VPN_SERVICE_PROVIDER` is spelled as on
  [Gluetun's provider list](https://github.com/qdm12/gluetun-wiki/tree/main/setup/providers), and you
  added any extra setting that page asks for. Extra settings go under `environment:` for `gluetun` in
  `compose.yaml`.
- `WIREGUARD_PRIVATE_KEY` is the *private* key, copied whole, including the `=` at the end.
- `VPN_CITY` is a city your provider has. Leave it empty to rule this out.

### Plex won't start, with an error about `/dev/dri`

The server has no graphics chip that Docker can use. Set `GRAPHICS_DEVICE=/dev/null` in
`.env`, then run `docker compose up -d`.

### "range of CPUs is from 0.01 to ..."

`PLEX_CPUS` or `BOOKS_CPUS` in `.env` is higher than what your server has. Set it to `0`.

### "permission denied" or "not writable"

The folder belongs to another user, often because Docker created it. First check that `PUID` and
`PGID` in `.env` match what `id` shows. Then take the folders back:

```bash
sudo chown -R "$USER": ~/docker ~/downloads/
sudo chown "$USER": /mnt/media /mnt/media/*
```

If it says this but permissions are fine, the drive may be [full](#the-drive-is-full).

### Plex says "Not authorized", or I can't find my server

The claim code probably expired. Get a new one from [plex.tv/claim](https://www.plex.tv/claim), put it
in `.env`, and within 4 minutes run `docker compose up -d plex`.

If that doesn't help, connect in a way that makes Plex think you're on the server itself. On your own
computer, run the command below, leave it open, and go to `http://localhost:32400/web`:

```bash
ssh -L 32400:localhost:32400 yourname@YOUR-SERVER-IP
```

## Finding and downloading

### Nothing is found

1. In Prowlarr, use **Search** for the title. If nothing comes up there, your sites don't have it, or
   they are failing: look for warnings under **Indexers** and **System → Status**.
2. If Prowlarr finds it but Sonarr doesn't, check that Sonarr lists your sites under **Settings →
   Indexers**.
3. In Sonarr, use the person icon (**Interactive Search**) on an episode. It shows every result and why
   it was rejected.

Sonarr and Radarr only search by themselves when you tick "Start search" while adding something, or when
a new release appears. For something you added without it, press the search button.

### The download is stuck at 0% or "stalled"

Usually nobody is sharing it. The number of seeders a site shows is often out of date. In Sonarr or
Radarr, go to **Activity → Queue**, remove the item, and choose **Blocklist and Search**. The
`dead-torrents` [helper](../scripts/README.md) does this for you after 7 days.

If *everything* is stuck, check the VPN as described in
[step 2](2-install-the-apps.md#check-the-vpn).

### It downloaded, but never reaches the library

Look in **Activity → Queue** in Sonarr or Radarr. The icon next to the item says why.

- **The file isn't in `/downloads/staging/arr-complete`:** the qBittorrent category has the wrong
  save path, or Torrent Management Mode isn't **Automatic**. See
  [step 3](3-connect-the-apps.md#qbittorrent).
- **"No files found are eligible for import":** it's a fake, or packed in an archive. Remove it with
  blocklist. The `arr-reaper` [helper](../scripts/README.md) does this for you.
- **It's a book:** the scanner must be running. Check with `systemctl status download-scanner`.

### It's in the library folder, but not in Plex

In Plex, open the menu next to the library and choose **Scan Library Files**. To make this automatic, set
up the connection described in [step 3](3-connect-the-apps.md#plex).

## Running

### The library is suddenly empty

This applies if your library is on a separate drive, which probably isn't attached. Run `df -h /mnt/media`. If it shows the size of your system drive,
stop the apps before they write to the wrong place, reconnect the drive, and start again:

```bash
docker compose down
sudo mount -a
df -h /mnt/media        # should now show the library drive's size
docker compose up -d
```

### The drive is full

Everything misbehaves when this happens: apps stop, and Plex says it can't convert video. Find out what is
using the space:

```bash
df -h / /mnt/media
du -sh ~/downloads/staging/* ~/docker/* /mnt/media/*
docker system df
```

It's usually finished downloads in `arr-complete`: either still being shared (set the seeding limits in
[step 3](3-connect-the-apps.md#qbittorrent)) or never imported. Remove them in qBittorrent, with their files,
after checking that they are in your library. If the library itself has outgrown the drive, delete things you
no longer want in Sonarr, Radarr or Plex, or [add a drive](maintenance.md#moving-the-library-to-another-drive).

### Video stutters

In Plex, open **Settings → Dashboard** while it plays. If it says "Transcode" without "(hw)", the
processor is doing the work. If your server has a graphics chip Plex can use, turn on
hardware acceleration (needs Plex Pass). Otherwise, set the quality in the
Plex app to **Original** so that no conversion is needed.

### The server gets hot or freezes

Computers, especially small ones, can overheat when they work hard for long. Clean the fan and vents first. Then set `PLEX_CPUS`
in `.env` to about half the number that `nproc` shows, and run `docker compose up -d`.
