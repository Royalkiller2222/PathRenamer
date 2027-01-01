# Changelog

## 1.13.0

- **Whisper is built in.** Test Subtitles, Test All Subtitles and the check after
  downloads now compare the words that are spoken with the subtitles, not only when
  people talk. New with it:
  - Subtitles that belong to another film or episode are recognized.
  - Subtitles made for another cut are fixed part by part.
  - It works when the timing alone can't tell.
- It runs on your own PC and sends nothing anywhere. It is part of the download, which
  grows to about 130 MB. Settings → Subtitles turns it off.

## 1.12.0

- **Automatic subtitles are free with your own OpenSubtitles account.** Sign in
  under Settings → Subtitles (a free account is enough) and missing subtitles are
  downloaded after every rename, without Pro and without a trial. **Test Sign-In**
  shows how many downloads a day the account allows. The same in Docker.
- Settings and messages say why Pro costs money: only because downloads without
  your own account cost us money.

## 1.11.1

- Fixed a crash: PathRenamer could close by itself after a window was closed
  while something still ran in the background, for example a subtitle test.

## 1.11.0

- **Test Subtitles** (the ▶ button above the preview, Ctrl+T, or double-click a
  file in the list) replaces Fix Subtitle Timing. The window now tells you by
  itself whether the subtitles fit, usually within seconds, with one button to
  fix them. New in it:
  - The subtitles are shown in the picture, also in full screen (F).
  - Two rows show where people talk and where the subtitles are. Drag them to
    where they belong; they all move together.
  - Buttons and keys to move all subtitles by 1 or 0.1 seconds (G and H).
  - Subtitles inside the video can be watched, and its sound track chosen.
- **Test All Subtitles** (Tools, Ctrl+Shift+T): checks every video in the list or
  in a folder, one after the other, and fixes all that are off with one click and
  one undo.
- Subtitles PathRenamer downloads are checked in the background and moved when
  they clearly don't fit the video. Settings → Subtitles turns this off.
- **Check My Library** (Check Library above the preview, Tools, Ctrl+L): goes
  through the TV, movie and anime folders and lists missing episodes, episodes and
  movies that are there twice, files that can't be recognized, videos without
  subtitles, and when the next episodes air. It only looks. From there, files can
  be put in the list to rename them, copies moved to the Recycle Bin, unknown shows
  named, shows and seasons hidden, and the lists copied or saved for Excel.
  Command line and Docker: `pathrenamer check`.
- Names with a show's or movie's number in a database (`{tvdb-73244}`,
  `[tmdbid-438631]`, `{imdb-tt1160419}`, as Sonarr, Radarr, Plex and Jellyfin
  write them) are matched by it, also when the number is all there is. Before, the
  number was read as part of the title.
- "Season 2024" folders (daily shows) are read as season folders.
- Absolute order writes one long season 1 ("Season 01/One Piece S01E1071"), the
  form Plex, Jellyfin, Emby and Kodi read. Before, it wrote "One Piece 1071", which
  most of them don't. For the old form, use {abs00} in your format.
- Website: guides about missing episodes, subtitles out of sync, Plex without
  TheTVDB, anime, subtitle names and movie editions.
- Right-click in the file list: Test Subtitles, Show in Folder, Remove.
- Long file names in the preview wrap at their dots and dashes; before, the
  Classic style cut them off in narrow columns. The Simple layout shows how many
  subtitles a file has (their names when you hover).
- Fixed: closing the video window, or jumping around in a video, could freeze
  PathRenamer.
- Fixed: an episode whose title sounds like bonus material ("Behind the Scenes")
  went into the show's extras, and the show "Extras" wasn't recognized.
- Fixed: subtitles in a Subs folder weren't found for episodes with a number above
  999.
- Fixed: the Docker watch folder kept each show's list of episodes until it was
  restarted, so episodes that came out later weren't recognized ("The show has no
  S01E05"). The window did the same for previews made by hand. Answers of the
  databases are now kept for an hour.

## 1.10.0

- New menu **Styles** (Ctrl+1 to Ctrl+6, also Settings → Appearance), with five
  new window styles: **Marquee** (an old cinema front, files as tickets),
  **Departures** (an airport board whose letters flip into place), **Ink** (a
  manga page), **Mixtape** (tapes with handwritten labels) and **Dusk** (an
  evening sky with a progress ring). Each has its own fonts, colors, header and
  preview rows.
- The look from before is the style **Classic**, unchanged and still the default.
  The themes (Dark, Emerald, Midnight, Light, Custom) belong to it and moved
  from View to Styles → Classic. Choosing one switches to Classic.
- The Classic layout is now called **Simple** (View → Layout), so that only one
  thing is called Classic. The setting is kept.
- In Rename History, Enter now closes the window instead of asking to clear
  the history.

## 1.9.0

- Fix Subtitle Timing (Tools, or right-click a video): a built-in player that
  shows the video with its subtitles. "Fix Automatically" listens for where
  people talk and finds the timing that fits, also for subtitles made for
  another frame rate; when the match isn't clear it changes nothing. Or move
  them by hand. Saving only rewrites the times, and Undo puts the old file
  back. Works with .srt, .ass, .ssa, .vtt and .smi. Free. Not in the Docker
  version (it needs a window).
- The app is bigger, because it now contains a video player.
- Files whose name says nothing ("3f2a9c7e5b1d.mkv") are looked up by their
  OpenSubtitles fingerprint: which movie or episode subtitles were made for
  this exact file. The file's length has to fit, most of the subtitles have to
  agree, and the match always says "Check". Only when the name finds nothing;
  it can be turned off under Settings → API Keys.
- Files in one folder whose names say nothing are asked about one title at a
  time, not all in one question.

## 1.8.0

- New matching (`src/matching.py`). Every database that is turned on is asked,
  and each show or movie found is weighed on its title (also its original and
  other-language titles), year, country, whether the season and episode exist,
  the episode's title, the video's length and how well known it is. The
  confidence comes from that evidence and from how far ahead the best one is;
  before, it was mostly a fixed 95%.
- Unsure matches are marked "Check" and left alone by the watch folder and the
  command line. A show without the file's episode, a wrong year, or two shows
  with the same name are never taken for sure.
- Every match says why: "Title matches, year 2005 matches, the episode exists"
  or "Could also be The Office (2001)". In the window under the match, and on
  the command line.
- Files of the same show are matched together, so ten episodes decide which
  show it is, not each on its own.
- Preview asks which show or movie it is, every time, with the best guess
  first (Enter takes it), a search box, "Not Sure, Decide for Me" and "Decide
  the Other N Too".
- Fix a whole show with one click: right-click a file → "Wrong Show? Change
  All N Files To". Your pick is remembered for files with the same name.
- Auto recognizes anime. AniDB's titles are connected to their season, so
  "Chihayafuru 3 - 21" becomes S03E21, and numbers that run on ("- 63") become
  a season and an episode. Without an anime folder, anime goes to the TV shows.
- Auto also compares the best show with the best movie when a name could be
  either ("Apollo 13", "Toradora! (2008) - 01").
- Fansub names that are all brackets are read with signs between them.
- A benchmark of 819 checked file names (`benchmark/`) that runs offline. On the
  161 nobody tuned for, wrong but confident went from 45 to 1 and correct from
  96 to 132.

## 1.7.0

- Extras: files in Featurettes, Behind The Scenes, Deleted Scenes, Interviews,
  Scenes, Shorts, Trailers or Extras folders (and names like
  "Movie.2021.Featurette.Title" or "Movie (2021)-trailer") are renamed into
  the movie's folder, or the show's, in the subfolder Plex, Jellyfin and Emby
  read extras from: `Dune (2021)/Featurettes/The Spice Must Flow.mkv`.
  Release tags and the movie's title are taken off their names. They used to
  be skipped. Settings → Options can turn this off.
- Episodes by title: a TV file without SxxEyy is matched by its episode title
  ("The Office - The Dundies.mkv" -> S02E01). Settings → Options → "Match TV
  episodes by their title" also ignores wrong numbers in names
  ("Show.S02E05.The.Dundies.mkv" -> S02E01). Close but not exact titles, and
  two equally close ones ("The Job (1)" / "(2)"), are marked for a look.
  Command line: `pathrenamer rename --by-title`.
- TVMaze answers are remembered while PathRenamer runs, so a season pack asks
  for each show and episode list once.
- Episode orders: aired (as broadcast), DVD, streaming and absolute. DVD and
  streaming orders come from TVMaze's alternate episode lists, for shows whose
  DVD or streaming release numbers episodes differently; absolute counts every
  regular episode across seasons, without a season folder. The old "DVD"
  setting gave the aired order, so existing settings become "aired" and names
  don't change. Command line: `pathrenamer rename --order dvd`.
  With a TheTVDB API key (built into releases when the TVDB_API_KEY secret
  is set, or your own under Settings → API Keys), the orders come from
  TheTVDB: its DVD, alternate (streaming) and absolute orders. Without one,
  from TVmaze.
- Five presets come with PathRenamer (Presets menu): Aired order, DVD order,
  Streaming order, Absolute order, and Strip episode numbers (episodes found by their
  title, named in the order you pick).
- Free: the watch folder that renames on its own, and media server scans after
  renaming. Pro is only for what costs money to run: subtitles downloaded
  automatically after every rename.

## 1.6.0

- Jellyfin, Emby and Kodi: Settings → Automation → Media Server connects
  any of them next to Plex. After renaming (Pro), or with Tools → Scan Media
  Server Now (free), the server scans only the folders that changed, or the
  whole library when it sees the files under other paths (another computer
  or Docker). Apps playing from these servers, like Plezy, see the new files
  right away.
- Updates: PathRenamer checks GitHub once a day (Settings → About to turn it
  off). "Update to …" at the bottom right downloads the new version, checks
  its size and SHA-256 against GitHub, installs it and starts it again; the
  portable PathRenamer.exe is swapped in place. Help → Check for Updates
  checks by hand.
- Tray and Windows start (Settings → Options): closing the window can keep
  PathRenamer running in the tray with the watch folder working, and it can
  start in the tray when Windows starts. Starting PathRenamer a second time
  shows the running window instead of a second copy. File → Quit (Ctrl+Q)
  really quits.
- Docker and command line: `pathrenamer rename`, `watch`, `undo`,
  `history`, `subtitles`, `scan`, `plex-signin`, `config`, `license` and
  `update`, with the same settings and names as the app. The image
  (ghcr.io/royalkiller2222/pathrenamer) runs as PUID/PGID, keeps its
  settings in /config, and is built for Intel/AMD and ARM. See DOCKER.md.
- Pro is harder to unlock without paying: the license and trial state are
  sealed (encrypted for the Windows user, or signed in Docker), so editing
  config.json unlocks nothing; activations are tied to the computer they
  were made on; deleting the settings doesn't restart the trial, and
  setting the clock back doesn't stretch it.
- Log files roll over at 5 MB instead of growing forever.
- The engine (core.py) is separate from the window (main.py), so the Docker
  version runs without Qt.

## 1.5.0

- Watch folder (Tools → Watch Folder, Settings → Automation): new videos in a
  folder such as Downloads are matched as soon as they finish downloading.
  Matches PathRenamer is sure about can be renamed on their own (Pro); the
  rest go into the preview to check. Renames from the watch folder are undone
  like any other.
- Plex: Sign in with Plex finds the server and token. Plex can scan the
  changed folders right after each rename (Pro), or every library on request
  (Tools → Ask Plex to Scan Now).
- Subtitles from OpenSubtitles.com: Tools → Download Subtitles for the
  selected files, or missing languages after every rename (Pro). Subtitles
  made for the exact file are picked first; downloads get Plex names and are
  removed again when the rename is undone.
- Resolution, video codec, audio codec and channels are read from the file
  itself (MKV, WebM, MP4, M4V, MOV, AVI) when the name doesn't say, for
  `{res}` `{vc}` `{c}` `{ach}` (Settings → Options to turn off).
- PathRenamer Pro: everything done by hand stays free; the automatic parts
  are Pro, with a 14-day trial. Until licensing is switched on, everything is
  unlocked.
- Movie editions get their own folder, with the tag in the folder and file
  name (`Aliens (1986) {edition-Special Edition}/...`), as Plex wants when
  each movie has a folder. Configs with the 1.4 default are upgraded.
- The Plex token and OpenSubtitles password are stored encrypted for the
  Windows user.
- New Tools and Help menus.

## 1.4.1

- Preview table: every column is resizable in both layouts; long text wraps
  onto more lines instead of being cut to "…", and rows grow to fit.
- README is for users; developer notes moved to DEVELOPMENT.md.

## 1.4.0

- Fix single rows in the preview: edit the new name (F2), change the episode
  (Ctrl+E), choose a different match (Ctrl+M), move rows up/down
  (Ctrl+Up/Down) and number selected rows in list order (Ctrl+N). Right-click
  menu, double-click, and a Fix button in the Modern layout.
- Rename mode: move, copy, or hard-link (falls back to copying across drives).
- Rename history saved to `history.json`; Edit → Rename History undoes any
  past rename, also after a restart. Copies are only deleted on undo while the
  original still exists and the copy is unchanged.
- Movie editions as Plex `{edition-...}` tags (`{edition}` variable, now in
  the default movie format; the 1.3.0 default is upgraded automatically).
- Presets of naming formats, library folders, data sources and rename mode.
- Themes are palettes (src/themes.py). Dark is neutral grey; the former green
  Dark is Emerald (unchanged, checked against a 1.3.0 snapshot); new Custom
  theme with an editor for every colour, live preview, import/export.

## 1.3.0

Built with Python 3.13 (1.2.0 used 3.12) and current libraries: PyQt6 6.11,
guessit 4.4 (was 3.8), rapidfuzz 3.14, requests 2.34.

Renaming fixes, found by running about 1,900 real-world release names (from the
test data of Sonarr, Radarr, guessit and other release-name parsers) through the
app offline. With the files in a download folder named "Incoming", 71% of them
were renamed wrongly before; 6.5% are now. Most of the rest are batch packs,
reversed or garbled names, or names the reference data numbers differently
(absolute "512" where the app writes S05E12).

**Titles**
- A loose file is no longer named after the folder it sits in
  (`Incoming/The.Office.US.S02E03.mkv` became "Incoming", now "The Office (US)").
  The folder still decides when the file name has no show name, only an episode
  title, or an obfuscated name like `abc123.mkv`.
- Hyphenated titles are kept whole: "Spider-Man", "Obi-Wan Kenobi", "She-Hulk".
- Numeric titles work: "1923", "1883", "1917", "9", "24".
- Title words guessit mistakes for tags are kept: "The Last of Us",
  "It Ends With Us", "The Collector", "Johnny English", "Dune Part Two", "Kill Bill Vol 1".
- Website prefixes are dropped ("www.Site.org - Show.S01E01...").
- Foreign season folders ("Saison 6", "Temporada 2", "Staffel 1") lead to the
  show folder above them; library folders like "Babylon 5" and "The 4400" are
  read as titles, not episode numbers.

**Seasons and episodes**
- Multi-episode files are named the Plex way: `S01E01-E03` (was `S01E01`).
- Daily shows use the air date: `Season 2024/Show 2024-05-17 - Title`
  (every episode used to become `S01E01` and collide).
- Season 0 and episode 0 are kept (they used to become 1).
- A season-pack folder name no longer overrides the episode number in the file name.
- Anime forms: `[Group] Title - 01`, `Title S2 - 03`, `2nd Season 24`, `(S4-24)`,
  `Episode 161`, `SP01` (Season 00), absolute numbers.
- Foreign forms: `Staffel 2 Folge 5`, `Saison 2 Épisode 5`, `Säsong 2 Avsnitt 5`,
  `Temporada 2 [Cap.201]`, `2×7`, `T02E22`, `第二季 第3集`, `Сезон 3, Эпизод 21`.
- Years are no longer taken for seasons ("Show (2011) - 141" was Season 2011).

**Movies**
- No year: `Title/Title.mkv` instead of `Title (Unknown)/...`.
- The year from the folder is used when the file name has none
  (`Movie (1998)/Movie.720p.mkv`).

**Safety**
- Files with no recognisable title or episode number are shown as errors and
  skipped, instead of being renamed to "Unknown" or `S01E01`.
- Two files that would get the same name (e.g. 720p and 1080p copies) are flagged;
  only the first is renamed.
- Samples and extras folders (`Sample`, `Featurettes`, `Extras`, ...) are skipped
  when scanning a folder.

**Subtitles**
- `Show - 1.srt` is no longer attached to `Show - 10.mkv`.
- Subtitles in a release's `Subs` folder are found even when they are not named
  after the video (`Subs/2_English.srt`), and per-episode folders in season packs
  (`Subs/Show.S01E01/2_English.srt`, `Subs/S01E01/`) are picked up.
- Also found: subtitles named only by language next to a single video
  (`English.srt`), `SUBS`/`SubTitles` folders in any letter case, season-pack
  subtitles with shorter names than the episodes (`Subs/Lost.S01E01.eng.srt`),
  and `.sup` (PGS) and `.smi` files.
- Languages are read correctly from 639-2/T codes (`fra`, `deu`), region codes
  (`pt-BR`, `es-419`, `zh-Hans`, `fr-CA`) and names like
  `Spanish (Latin America)` or `Portuguese (Brazil)`; these all used to be
  labelled English. Words in a title are no longer read as tags
  ("The IT Crowd" was Italian, "Hi Score Girl" was hearing-impaired).
- All languages use Plex's three-letter codes (`.eng`, `.spa`, ...).
- A second subtitle with the same language is numbered before the language
  (`Movie.2.eng.srt`) so Plex still sees its language (was `Movie.eng-1.srt`).
- A subtitle that matches two videos goes to the one it is named after
  (`Movie.Extended.en.srt` → the Extended cut).
- Subtitles are moved only if their video is; one that was also added to the
  list on its own is no longer processed twice.
- The status bar says how many subtitles were moved, and which were left in
  place because their new name already exists. Hovering the Subtitles cell
  shows each subtitle's new name.

**Layout**
- New Modern layout (the default): toolbar with the source folder, media type
  buttons and matching mode; file list and preview side by side in resizable
  panes that stack on narrow windows; a details panel showing where the
  selected file and each of its subtitles will go; a summary bar
  ("3 ready · 1 conflict · 4 subtitles"); a drop zone when the list is empty.
  Long names are shortened instead of wrapped, scrolling is smooth, and panels
  slide in and out.
- The original layout is kept as Classic. Settings → Appearance → Layout (or
  View → Layout) switches between them without restarting; Modern has options
  for file list position, row spacing, the details panel and animations.
  Colours are the same in both.
- Settings opens with a sidebar in the Modern layout.
- In Modern, matching mode (automatic or forced TVDB ID) sits in the toolbar
  instead of being asked on every preview.
- The window remembers its size and position.
- Keyboard: F5 preview, Ctrl+O browse, Ctrl+Enter rename, Ctrl+Z undo,
  Delete removes the selected rows or files.
- Dropping a mix of files adds only videos and subtitles (not .nfo or .jpg).

**Metadata lookups**
- Multi-episode files get every episode title from TVMaze ("Part 1 & Part 2"),
  daily shows are looked up by air date, and the show year from the file or
  folder name is used when TVMaze has none.
