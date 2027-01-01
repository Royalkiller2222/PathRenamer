# PathRenamer

PathRenamer renames your TV shows, movies and anime so Plex, Jellyfin, Emby and Kodi recognize them, and moves their subtitles along. Renaming is free.

**[Download the latest version](https://github.com/Royalkiller2222/PathRenamer/releases/latest)** for Windows: run `PathRenamer-Setup-x.x.x.exe`. On a server, NAS, Linux or Mac: **[use Docker](DOCKER.md)**. Guides and FAQ: **[royalkiller2222.github.io/PathRenamer](https://royalkiller2222.github.io/PathRenamer/)**

<p align="center">
  <a href="https://royalkiller2222.github.io/PathRenamer/"><img width="720" alt="The PathRenamer film: messy file names in PathRenamer get clean new names, for example Movies, Dune Part Two (2024)" src="website/static/film/preview.webp" /></a><br>
  <sub><a href="https://royalkiller2222.github.io/PathRenamer/">Watch the whole film with sound</a> (74 seconds)</sub>
</p>

**The whole app can be free.** Only one thing costs us money when you use it: downloading subtitles for you. Sign in with your own free OpenSubtitles account and that's free too. **Pro** does it without an account.

See every new name before anything moves:

<p align="center">
  <img width="1280" alt="PathRenamer app preview" src="website/static/img/app-dark.webp" />
</p>

Tells you whether the subtitles fit, and fixes them with one click:

<p align="center">
  <img width="900" alt="The Test Subtitles window: the subtitles come 7.5 seconds too early" src="website/static/img/app-subtitles.webp" /><br>
  <sub>Film: <a href="https://mango.blender.org/">Tears of Steel</a>, © Blender Foundation, <a href="https://creativecommons.org/licenses/by/3.0/">CC BY 3.0</a></sub>
</p>

Finds the episodes you don't have:

<p align="center">
  <img width="900" alt="The Check My Library window with missing episodes" src="website/static/img/app-library.webp" />
</p>

Wrong match? Pick the right one from up to 10 similar titles:

<p align="center">
  <img width="899" height="677" alt="Similar results preview" src="https://github.com/user-attachments/assets/e1a88523-efdc-4a16-aed9-c1483d67e398" />
</p>

Feel free to leave suggestions/comments but please keep in mind this is a passion project. It's going to have bugs, I'll try my best to fix what I can in future releases!

Support me at: https://ko-fi.com/pathrenamer

## How to use it

1. The first time, pick your library folders (TV Shows, Movies, Anime) in Settings.
2. Choose or drop your downloads folder. Pick TV Shows, Movies or Anime, or leave it on Auto.
3. Click **Preview**. PathRenamer asks which show or movie it is, with its best guess first: press Enter to take it.
4. Check the new names, then click **Rename Files**.

Wrong show? Right-click a file → **Wrong Show? Change All Files To** fixes every file of it at once, and PathRenamer remembers your pick. You can also right-click a row to fix its name or episode. **Undo** puts files back, and **Edit → Rename History** can undo older renames too.

**On its own:** turn on **Tools → Watch Folder**, pick your downloads folder and tick **Rename the files PathRenamer is sure about automatically**. New files then go into your library as soon as they finish downloading; the ones PathRenamer isn't sure about wait for you.

## Highlights

- Knows shows and movies by their title in many languages, tells remakes and same-name shows apart, and says why it chose a match
- Asks when it isn't sure: a file marked **Check** is never renamed on its own
- Clean names for Plex, Jellyfin, Emby and Kodi (and apps that play from them, like Plezy), including multi-episode files, daily shows, specials and movie editions
- Subtitles are found and renamed with their video, with the right language
- Featurettes, trailers and other extras go into their movie's folder, where Plex, Jellyfin and Emby show them
- Episodes without numbers, or with wrong ones, are found by their episode title
- Folders with a database number, as Sonarr and Radarr write them (`The Office (2005) {tvdb-73244}`), are matched by that number
- Aired, DVD, streaming or absolute order. Absolute order writes one long season 1 (`One Piece S01E1071`), which media servers can read
- Files whose name says nothing (`3f2a9c7e5b1d.mkv`) can be found by their fingerprint, when someone made subtitles for that exact file
- Download missing subtitles from OpenSubtitles.com
- Check your library: which episodes are missing, what you have twice, what can't be recognized, and what airs next
- Test your subtitles: a built-in player shows the video with them, tells you whether they fit, and fixes them when they come too early or too late
- Resolution and codecs read from the video when the name doesn't say
- Move, copy or hard-link files (hard links keep torrents seeding)
- Ask Plex, Jellyfin, Emby or Kodi to scan, so new files show up in seconds
- Runs in the tray and can start with Windows; a Docker version runs on servers and NAS boxes
- Updates itself: when a new version is out, one click installs it
- Six window styles: Classic (with Dark, Emerald, Midnight, Light or your own Custom theme), Marquee, Departures, Ink, Mixtape and Dusk
- Presets, and a Modern or Simple layout

## Check your library

**Check Library** (or **Tools → Check My Library…**) goes through your TV, movie and anime folders and lists:

- **Missing episodes**, by show and season. Episodes that haven't aired yet don't count, and you can hide shows and seasons you don't want.
- **Twice**: episodes and movies you have more than once, with the best copy first. Move the others to the Recycle Bin if you like.
- **Not recognized**: files and folders a media server will struggle with. Put them in the list to rename them, or say which show it is.
- **No subtitles**: videos without subtitles next to them or inside them (tick the box for it).
- **Coming up**: when the next episodes of your shows air.

It only looks: nothing is renamed, moved or deleted unless you click a button for it. The first time takes about a second per show; after that it's quick. Copy the lists, or save them for Excel. Docker: `pathrenamer check`.

## Test your subtitles

Select a video and click **▶ Test Subtitles** (or double-click it in the file list; **Tools → Test Subtitles…** opens any video on your PC). It plays with its subtitles, and PathRenamer listens and tells you whether they fit. First it hears *when* people talk. Then Whisper, a speech recognition built into PathRenamer, compares *what* they say with the subtitles.

1. **Too early or too late?** Click **Fix It**: all subtitles move together to where they fit. When PathRenamer isn't sure, it says so and changes nothing.
2. **Made for another cut of the film?** Then different parts are off by different amounts. **Fix It** moves each part by itself.
3. **From another film or episode?** PathRenamer tells you that other words are spoken, so you can look for other subtitles.
4. Or move them all yourself, with the buttons (or the G and H keys) or by dragging them under the talking.
5. Click **Save New Timing**. **Undo** in the main window puts the old timing back.

**A whole season at once:** **Tools → Test All Subtitles…** checks every video in the list, or in a folder, and fixes all the ones that are off with one click.

Subtitles PathRenamer downloads are checked too, and moved when they clearly don't fit (Settings → Subtitles turns this off).

It's free, and nothing leaves your PC: Whisper is part of the download and runs on your own processor, about half a minute per video. (It needs one with AVX2, which PCs have since about 2013; on older ones only the timing is checked.) It works with `.srt`, `.ass`, `.ssa`, `.vtt` and `.smi` files. Subtitles inside the video file can be watched, but not moved.

## Updates

PathRenamer checks for a new version once a day. When there is one, **Update to …** appears at the bottom right of the window: click it, and the new version is downloaded, checked and installed, and PathRenamer starts again. You can also use **Help → Check for Updates**. Turn the daily check off under Settings → About.

## Docker, servers and NAS boxes

The same renaming, without a window: `docker compose up -d` with [docker-compose.yml](docker-compose.yml) watches your downloads folder, and `pathrenamer rename /data/downloads` renames by hand. Every free feature is included, except the subtitle player, which needs a window. See **[DOCKER.md](DOCKER.md)**.

## Free and Pro

Almost everything is free, forever: renaming, the watch folder that renames new downloads on its own, Plex, Jellyfin, Emby and Kodi scans, presets for aired, DVD, streaming and absolute order, Docker, everything.

**Subtitles downloaded automatically after every rename** are free too, with your own OpenSubtitles account:

1. Create a free account at [OpenSubtitles.com](https://www.opensubtitles.com/en/users/sign_up).
2. Type its username and password under **Settings → Subtitles**. **Test Sign-In** shows how many downloads a day it allows.
3. Turn on **Download missing subtitles after renaming**.

**PathRenamer Pro** is for people who don't want an account. It only costs money because it costs us money: we pay OpenSubtitles for those downloads. Without an account, turning on automatic subtitles starts a free 14-day trial. Pro costs $5 a year or $19 once ([pricing](https://royalkiller2222.github.io/PathRenamer/pricing/)), with a 14-day refund.

## License

PathRenamer is free software under the [GNU General Public License v3.0](LICENSE): you may use, study, share and change it, and anything you share that is built from it must stay under the same license. PathRenamer Pro is a paid license key for automatic subtitle downloads without an account of your own.
