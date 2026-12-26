# 5. Add your own discs (optional)

You can copy CDs, DVDs, Blu-rays and audiobooks you own onto the server, and play them next to everything
else. Copying a disc to files is called **ripping**.

You only need Plex (and Audiobookshelf for audiobooks). The download apps and the VPN play no part in this.

> **Check the law where you live.** Most DVDs and Blu-rays are encrypted. As of December 2026, US law has no
> exemption for bypassing that encryption to make personal copies, even of discs you own, and the UK doesn't
> allow personal copies either. Other countries differ. Ordinary music CDs generally aren't encrypted.

## What you need

Do the ripping on your everyday computer, then copy the files to the server.

| Disc | Drive | Free app to use | Space per disc, roughly |
|---|---|---|---|
| Music or audiobook CD | Any CD or DVD drive | [fre:ac](https://www.freac.org/downloads-mainmenu-33) | 300 to 450 MB |
| DVD | Any DVD drive | [MakeMKV](https://www.makemkv.com/download/) | 6 GB |
| Blu-ray | A Blu-ray drive | MakeMKV (free trial, then a paid key) | 30 GB |
| 4K Blu-ray | A "LibreDrive compatible" Blu-ray drive. Check [MakeMKV's forum](https://forum.makemkv.com/forum/viewtopic.php?t=18856) before buying. | MakeMKV (free trial, then a paid key) | 60 GB or more |

USB drives are fine. Both apps run on Windows, Mac and Linux (MakeMKV's Linux version is on its forum). If a Mac refuses to open MakeMKV, allow it in
**System Settings → Privacy & Security**.

## Movies

1. Put the disc in, open MakeMKV, and click the drive to read the disc.
2. You get a list of "titles". The movie is normally the longest one. Untick the rest, which are trailers
   and extras.
3. Open the movie's entry and keep the languages and subtitles you want.
4. Choose an output folder and press **Make MKV**. Expect anything from 15 minutes to over an hour.
5. Rename the file, and put it in a folder with the same name. The year matters: Plex uses it to find
   the right movie.

   ```
   Night of the Living Dead (1968)/
   └── Night of the Living Dead (1968).mkv
   ```

Now [copy it to the server](#copy-the-files-to-the-server), into `/mnt/media/movies`.

## TV shows

Rip them the same way, but keep every title that is about as long as an episode. Skip a very long one:
it is usually all the episodes joined together.

**Discs don't always list episodes in order.** Play the start of each file and compare it with an episode
list before you name it. Then arrange them like this, where `s01e02` means season 1, episode 2:

```
The Example Show (1995)/
├── Season 01/
│   ├── The Example Show (1995) - s01e01.mkv
│   └── The Example Show (1995) - s01e02.mkv
└── Season 00/                                  specials and extras
    └── The Example Show (1995) - s00e01.mkv
```

Copy the show's folder into `/mnt/media/tv_shows`. If the server already has that show, use the
folder that is there and add your files to it.

## Music CDs

1. Put the CD in and open fre:ac. It should look up the album and fill in the track names. Correct
   anything that's wrong, because Plex reads these names too.
2. Choose **FLAC** as the output format. It keeps the full quality of the CD. (Choose MP3 if you would
   rather have small files.)
3. Start the conversion, then arrange the files like this:

   ```
   Artist Name/
   └── Album Name/
       ├── 01 - First Track.flac
       └── 02 - Second Track.flac
   ```

Copy the artist's folder into `/mnt/media/music`. If Plex has no music library yet, add one that points to
`/media/music`.

If the names can't be found, or come out wrong, [MusicBrainz Picard](https://picard.musicbrainz.org/) can
identify the tracks and fill them in.

## Audiobook CDs

These need Audiobookshelf, from [step 4](4-books.md). Rip them with fre:ac as above; MP3 is fine for
speech. Give each book its own folder, with one folder inside it per CD:

```
Author Name/
└── Book Title/
    ├── CD 1/
    └── CD 2/
```

Copy the author's folder into `/mnt/media/reading/audiobooks`.

## Copy the files to the server

First check that there is room. On the server:

```bash
df -h /mnt/media
```

Then, on **your computer**, open a terminal (PowerShell on Windows) in the folder that holds your finished
folders. Use your own server user name and address:

```bash
scp -r "Night of the Living Dead (1968)" yourname@YOUR-SERVER-IP:/mnt/media/movies/
```

Keep the quotes, because of the spaces and brackets in the name. Change the end for other kinds:

| Kind | Copy to |
|---|---|
| Movies | `/mnt/media/movies/` |
| TV shows | `/mnt/media/tv_shows/` |
| Music | `/mnt/media/music/` |
| Audiobooks | `/mnt/media/reading/audiobooks/` |

If you'd rather drag and drop, [FileZilla](https://filezilla-project.org/) does the same: connect to
`sftp://YOUR-SERVER-IP` with your server user name and password.

**Check:** in Plex, open the menu (⋮) next to the library and choose **Scan Library Files**. The new item
should appear within a minute or so, with its poster. In Audiobookshelf, use the library's scan button.
Keep the disc and your own copy until you have played a little of it from the server.

## If you also use Sonarr, Radarr or Lidarr

They don't need to know about your discs: Plex shows whatever is in the folders. The simplest choice is
not to add those titles.

If you do add one, for example to download the later seasons of a show, **set your ripped movie or
episodes to unmonitored**. Otherwise the app may download a "better" version and replace your rip. Don't
press its search buttons for them either: a search you start yourself can still replace them.

## Optional: make the files smaller

Ripped movies are large because nothing is thrown away. [HandBrake](https://handbrake.fr/downloads.php)
can shrink them, with a small loss of quality. Open the MKV file, pick a preset, and start:

| Source | Preset |
|---|---|
| DVD from North America or Japan | `HQ 480p30 Surround` |
| DVD from Europe or Australia | `HQ 576p25 Surround` |
| Blu-ray | `HQ 1080p30 Surround` |

It can take hours per movie. Watch some of the result before you delete the original file.

## If something goes wrong

| Problem | Try |
|---|---|
| MakeMKV says it has expired | Install the newest version. DVDs stay free; Blu-rays need a [key](https://www.makemkv.com/buy/) once the trial ends. |
| Read errors | Wipe the disc from the middle outwards. If that doesn't help, try another drive. |
| `Permission denied` while copying | See [Troubleshooting](troubleshooting.md#permission-denied-or-not-writable) |
| Plex shows the wrong movie, or none | Check the name and year, scan again, then use **Fix Match** in the item's menu |
| It plays but stutters | Plex may be converting it. See [Troubleshooting](troubleshooting.md#video-stutters). |
