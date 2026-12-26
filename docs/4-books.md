# 4. Books, audiobooks and magazines (optional)

Do this after movies and TV are working. Books use three extra apps:

| App | Job | Like |
|---|---|---|
| LazyLibrarian | Finds, downloads and files books | Sonarr |
| Kavita | Lets you read them, and emails them to a Kindle | Plex |
| Audiobookshelf | Plays audiobooks | Plex |

**Why aren't books handled like TV and movies?** The matching app in the Sonarr family, Readarr, was
shut down by its makers. LazyLibrarian fills the gap, but it needs one extra step: a virus scanner,
because book files come from less reliable sources. LazyLibrarian only ever sees files that passed the
scan.

## Start the apps

```bash
cd ~/media-server
mkdir -p ~/docker/books/{lazylibrarian,kavita,audiobookshelf}/config ~/docker/books/audiobookshelf/metadata
mkdir -p /mnt/media/reading/{books,audiobooks,magazines,comics,manga}
nano .env      # set COMPOSE_PROFILES=books  (or music,books)
docker compose up -d
```

## Install the scanner

```bash
scripts/install-helpers.sh download-scanner
```

This is required. Without it, finished books are never passed on to LazyLibrarian.

## qBittorrent

Add a category named `books` with the save path `/downloads/staging/complete`. This is **not** the
folder the other categories use: it is the one the scanner watches.

## LazyLibrarian

Open `http://YOUR-SERVER-IP:5299` and go to its configuration page. Save at the bottom when done.

| Tab | Setting | Value |
|---|---|---|
| Interface | Username and Password | Your own |
| Interface | Enable API | On, and generate a full access key |
| Downloaders | qBitTorrent | On. Host `gluetun`, port `8080`, your qBittorrent login, label/category `books` |
| Downloaders | Keep seeding after processing | Off |
| Downloaders | Delete failed tasks from downloader | Off (see below) |
| Processing | Download Directories | `/downloads/staging/verified` |
| Processing | eBook Library Folder | `/books` |
| Processing | AudioBook Library Folder | `/audiobooks` |
| Processing | Magazines inside book folder | Off, or magazines get mixed in with your books |
| Processing | Magazine Foldername Pattern | `/magazines/$Title` |
| Processing | Magazine Filename Pattern | `$Title Vol.$IssueYear #$IssueMNum$IssueDay`, so that Kavita sorts issues by date |
| Processing | Post-Processing Interval | `1440` minutes, which is once a day (see below) |

A setting may be on a neighbouring tab in your version.

**Why once a day?** LazyLibrarian tries to import a book the moment it finishes downloading, often
before the virus scan is done, and then marks it as failed. So its own import is set to run rarely, and
the scanner tells it when a book is ready instead. To set that up:

1. Create a settings file for the scanner:

   ```bash
   mkdir -p ~/secrets && chmod 700 ~/secrets
   nano ~/secrets/lazylibrarian.env
   ```

   Put these two lines in it, with your own key:

   ```
   LL_URL=http://127.0.0.1:5299
   LL_API_KEY=your-lazylibrarian-full-access-key
   ```

2. Save with Ctrl+O then Enter, and leave with Ctrl+X. The scanner reads it each time, so there is nothing to restart.

## Prowlarr

**Settings → Apps:** add LazyLibrarian. Prowlarr server `http://prowlarr:9696`, LazyLibrarian server
`http://lazylibrarian:5299`, and its API key.

## Kavita

Open `http://YOUR-SERVER-IP:5000`, create your account, and add a library for each kind you use:

| Library | Type | Folder |
|---|---|---|
| Books | Book | `/reading/books` |
| Comics | Comic | `/reading/comics` |
| Manga | Manga | `/reading/manga` |
| Magazines | Comic (Kavita has no magazine type) | `/reading/magazines` |

LazyLibrarian doesn't download comics or manga. Copy those into `/mnt/media/reading/comics` and
`/mnt/media/reading/manga` yourself.

**Sending books to a Kindle:** in Kavita's server settings, fill in the email section (with Gmail, you
need an "app password"). On Amazon's website, add that email address to your "Approved Personal
Document E-mail List". Then add your `@kindle.com` address as a device in your Kavita user settings.

## Audiobookshelf

Open `http://YOUR-SERVER-IP:13378`, create your account, and add a library with the folder `/audiobooks`.

## Try it

In LazyLibrarian, search for a public-domain book, such as *Pride and Prejudice*, and add it. Open its
author's page and check that the book is marked **Wanted**; if not, mark it. It should pass through
qBittorrent and the scanner within a few minutes of downloading. Then, in Kavita, open the menu next to the
Books library and choose the scan option to make it show up right away. To watch the scanner work:

```bash
tail -f /var/log/download-scanner.log
```

Next: [add your own discs](5-add-your-own-discs.md) (optional).
