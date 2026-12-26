# Maintenance

Run these in the `~/media-server` folder.

## Everyday commands

| To | Run |
|---|---|
| See what's running | `docker compose ps` |
| Restart one app | `docker compose restart sonarr` |
| Restart the VPN | `docker compose up -d --force-recreate gluetun qbittorrent` |
| Read an app's messages | `docker compose logs --tail 50 sonarr` (LazyLibrarian's are in `~/docker/books/lazylibrarian/config/log`) |
| Stop everything | `docker compose down` |
| Start everything, or apply a change to `.env` | `docker compose up -d` |
| Check free space | `df -h / /mnt/media` (both lines are the same if you have one drive) |

The apps start by themselves when the server does. Always restart Gluetun and qBittorrent together:
qBittorrent loses its connection if Gluetun restarts alone. After restarting the server, check
`docker compose ps`; if qBittorrent isn't "Up", run `docker compose up -d`.

## Updating the apps

About once a month, when nobody is watching anything:

```bash
docker compose pull
docker compose up -d
docker image prune -f
```

This gets new versions, restarts the apps that changed, and deletes the old versions. Back up first
(see below): an update can change an app's database in a way that can't be undone.

## Updating Debian

```bash
sudo apt update && sudo apt upgrade
```

Restart with `sudo reboot` if it installed a new kernel.

## Backing up

Your settings in `~/docker` represent hours of setup and are small enough to copy. The `.env` file and
`~/secrets`, if you have it, matter too. Stop the apps so that their databases are copied cleanly:

```bash
docker compose down
sudo tar czf ~/media-settings-$(date +%F).tar.gz -C ~ docker media-server/.env $(cd ~ && ls -d secrets 2>/dev/null)
docker compose up -d
```

**Copy that file to another computer**, and keep it private, because it contains your passwords. A
backup on the same drive is lost with the drive.

To restore on a new server: do [step 1](1-prepare-the-server.md), clone this repo and make the folders as in
[step 2](2-install-the-apps.md), copy the backup to your home folder, and run:

```bash
sudo tar xzpf ~/media-settings-DATE.tar.gz -C ~
cd ~/media-server
docker compose up -d
```

Then install any background helpers again.

The library is usually too big to back up. RAID helps if a drive fails, but not if you delete something.
Keep a separate copy of anything you couldn't download again, such as home videos.

## Moving the library to another drive

If you started with one drive and it's filling up, you can move the library to a new one. The apps won't
notice, because the folder keeps its name.

1. Stop the apps and set the current library aside:

   ```bash
   docker compose down
   sudo mv /mnt/media /mnt/media-old
   ```

2. Set up the new drive with [these steps](1-prepare-the-server.md#use-a-separate-drive). Don't go on until
   `df -h /mnt/media` shows the new drive's size.
3. Copy everything over, which can take hours, and start the apps:

   ```bash
   cp -a /mnt/media-old/. /mnt/media/
   docker compose up -d
   ```

4. Play a few things in Plex. When you're sure that everything is there, delete the old copy to free the
   space. This can't be undone:

   ```bash
   sudo rm -r /mnt/media-old
   ```

## Using it away from home

**Don't open these apps to the internet** by forwarding ports on your router. They aren't built for it,
and anyone who gets in controls your server.

- Plex is the one exception, because it is built for this. Use its own **Remote Access** setting, which may
  open a port on your router for you. Watching video this way needs a paid Plex Pass or Remote Watch Pass.
- For everything else, use [Tailscale](https://tailscale.com/): it makes your phone or laptop act as if
  it were at home.
