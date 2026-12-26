# 2. Install the apps

At the end of this page every app is running and your downloads are going through the VPN.

## Get this repo

On the server, using this repo's address. To find it, press the green **Code** button on GitHub and pick
the **HTTPS** tab; it starts with `https://`.

```bash
git clone REPO-ADDRESS ~/media-server
cd ~/media-server
```

Run every later command that starts with `docker compose` from this folder.

## Make the folders

The apps can't write to a folder that Docker had to create itself, so make them first:

```bash
mkdir -p ~/docker/{plex/config,plex/transcode,qbittorrent/config}
mkdir -p ~/docker/arr/{prowlarr,sonarr,radarr,lidarr}/config
mkdir -p ~/downloads/staging/{active,arr-complete,complete,verified,quarantine}
mkdir -p /mnt/media/{movies,tv_shows,music}
```

[How it works](how-it-works.md#where-everything-lives) explains what each one is for.

## Fill in your settings

```bash
cp .env.example .env
nano .env
```

The file explains each setting. You must:

- replace `yourname` in the folder paths (run `whoami` if unsure)
- set your time zone
- fill in the VPN section
- if your server has no `/dev/dri` folder, set `GRAPHICS_DEVICE=/dev/null`

In `nano`, save with Ctrl+O then Enter, and leave with Ctrl+X.

**Where to find the VPN values.** Log in to your provider's website and look for "manual setup" and
"WireGuard". Generate a key pair or download a configuration file. You need its `PrivateKey` and
`Address`.

Leave `PLEX_CLAIM` empty for now.

## Download the apps

This is several gigabytes, so it can take a while:

```bash
docker compose pull
```

If it stops with a message like "set TZ in .env", that setting is still empty.

## Start everything

First link the server to your Plex account. The code expires after 4 minutes, so do this and the next
command one right after the other: open [plex.tv/claim](https://www.plex.tv/claim), copy the code into
`PLEX_CLAIM` in `.env`, and save. Then:

```bash
docker compose up -d
```

It pauses for a minute or so while the VPN connects.

**Check:** `docker compose ps` should list seven apps, all "Up", with `gluetun` "healthy".

## Check the VPN

Don't skip this. The first command shows your home address, the second the one qBittorrent uses:

```bash
curl -s https://api.ipify.org; echo
docker exec qbittorrent curl -s https://api.ipify.org; echo
```

You should see two addresses, and **they must be different.** Now check that downloads stop if the VPN does:

```bash
docker stop gluetun
docker exec qbittorrent curl -s -m 10 https://api.ipify.org || echo "no connection - good"
docker compose up -d --force-recreate gluetun qbittorrent
```

The middle command should say "no connection - good". The last one brings both back.

Next: **[Connect the apps](3-connect-the-apps.md)**
