# Home media server

Everything you need to run your own streaming service at home. You add a movie or show to a
wish list; the server finds it, downloads it through a VPN, files it neatly, and it appears in Plex
on your TV. You can add your own CDs, DVDs and Blu-rays too.

It is a set of free apps that run on one always-on computer. This repo holds the setup for all of
them in a single file, and a guide for putting it together.

**Who this is for:** someone comfortable following instructions and typing commands into a terminal.
You don't need to have run a server or used Docker before.

> Only download things you have the right to. The apps are legal; what you do with them is up to you
> and the law where you live.

## What you get

| App | What it does | |
|---|---|---|
| **Plex** | Streams your library to TVs, phones and browsers | Always on |
| **Sonarr** | Finds and organises TV shows | Always on |
| **Radarr** | Finds and organises movies | Always on |
| **Prowlarr** | Keeps the list of sites the others search | Always on |
| **FlareSolverr** | Gets Prowlarr past "checking your browser" pages | Always on |
| **qBittorrent** | Downloads the files | Always on |
| **Gluetun** | The VPN that qBittorrent is locked to | Always on |
| **Lidarr** | Finds and organises music | Optional: `music` |
| **LazyLibrarian** | Finds and organises books, audiobooks and magazines | Optional: `books` |
| **Kavita** | Reads books, comics and magazines in a browser | Optional: `books` |
| **Audiobookshelf** | Plays audiobooks | Optional: `books` |
| **Watchtower** | Reports available updates to Prometheus, a monitoring system. Skip it unless you already run that. | Optional: `updates` |

Sonarr, Radarr, Lidarr and Prowlarr are often called "the arr stack" because of their names.

![You add a show in Sonarr or Radarr. It searches through Prowlarr and sends the download to qBittorrent, which uses the internet through the VPN. The finished file goes back to Sonarr or Radarr, which renames it and files it in your library. Plex plays it on your TV.](docs/images/overview.png)

## What you need

**A computer that stays on.** An old desktop, a laptop, a mini PC or a home-built server all work. You don't
need to match any particular model.

| | Minimum | Comfortable | Example: the server this was built on |
|---|---|---|---|
| Processor | Any 64-bit processor | One with built-in graphics that Plex can use (see below) | Intel Core i5, 8th generation |
| Memory | 8 GB | 16 GB | 32 GB (the apps use about 4 GB) |
| Storage | One drive with 250 GB free | 4 TB or more, on one drive or several | A 500 GB SSD, plus four 6 TB hard drives |
| Network | Wi-Fi works | Ethernet cable | Ethernet |

- **One drive or several?** Either works. Everything can live on a single drive, or you can keep the library
  on a second one, inside the computer or connected by USB. Step 1 covers both.
- **Hard drive or SSD?** Either works. If you have both, put the system and app settings on the SSD, which makes
  the apps feel quicker, and the library on the hard drive.
- **How much space?** Roughly 5 to 15 GB per HD movie, 1 to 3 GB per HD episode, and up to 100 GB for a 4K
  movie. Leave room for downloads too: a finished one can take up space twice until it stops being shared.
  A full drive stops every app.
- **Do I need a graphics chip?** No. It helps when a TV or phone can't play a file as it is, so Plex has to
  convert it live. The built-in graphics in most Intel processors since about 2017 do this easily, and are the
  simplest to set up. NVIDIA cards can work too, but need extra setup that this guide doesn't cover. Without
  one, the processor does the work, which is slow for 4K. Files your devices can play directly need no
  converting.
- **Raspberry Pi and other ARM computers:** people do run similar setups on these, and all the apps have ARM
  versions. This particular setup hasn't been run on one, so you may need to adjust a few things. Expect
  little or no live converting.

**Software:** Debian 13, installed in step 1. Ubuntu Server works too, with small differences noted in
the guide. This guide doesn't cover Windows, macOS or ready-made NAS boxes.

**Accounts:**

| | Cost | Notes |
|---|---|---|
| VPN with WireGuard support | Paid | Must be on [Gluetun's provider list](https://github.com/qdm12/gluetun-wiki/tree/main/setup/providers). If you're choosing one, prefer a provider that offers "port forwarding": it finds more sources for rare downloads. This guide works without it; turning it on is described in [Gluetun's docs](https://github.com/qdm12/gluetun-wiki/blob/main/setup/advanced/vpn-port-forwarding.md). |
| Plex | Free | Plex Pass (paid) is needed to convert video with the graphics chip, and Plex also charges for watching away from home. |

## Set it up

Do these in order.

1. **[Prepare the server](docs/1-prepare-the-server.md)**: install Debian, decide where your library
   goes, install Docker.
2. **[Install the apps](docs/2-install-the-apps.md)**: fill in your settings and start everything.
3. **[Connect the apps](docs/3-connect-the-apps.md)**: introduce them to each other and request your
   first show.
4. **[Add books](docs/4-books.md)** (optional).
5. **[Add your own discs](docs/5-add-your-own-discs.md)** (optional): copy CDs, DVDs, Blu-rays and audiobooks
   you own onto the server.

## Look things up

- **[How it works](docs/how-it-works.md)**: what happens to a download, where files live, and a glossary.
- **[Maintenance](docs/maintenance.md)**: updating, backing up, and using it away from home.
- **[Troubleshooting](docs/troubleshooting.md)**: when something doesn't work.
- **[Background helpers](scripts/README.md)**: optional extras, such as virus scanning and replacing
  fake downloads.

## What's in this repo

| | |
|---|---|
| `compose.yaml` | Every app and how it is set up. Start here if you're curious. |
| `.env.example` | The settings you fill in |
| `docs/` | The guide |
| `scripts/`, `systemd/` | The optional background helpers |
