# Development notes

For working on PathRenamer itself. Users don't need any of this — see the [README](README.md).

## Source code

The Python source is in [`src/`](src/):

| File | Purpose |
| --- | --- |
| `src/main.py` | The Windows app: window, dialogs, tray |
| `src/core.py` | The engine without a window: settings, scanning, matching, naming, renaming |
| `src/matching.py` | Which show or movie is it: gathers candidates and weighs the evidence for each |
| `src/version.py` | The version number (`APP_VERSION`) |
| `src/parser.py` | Reads title, year, season and episode from release names and folders |
| `src/library.py` | The library check-up without Qt: missing episodes, copies, unknown files |
| `src/checkup.py` | The Check My Library window |
| `src/scanner.py` | Subtitle language/flag detection and Plex subtitle names |
| `src/themes.py` | Colour themes (palettes) and the stylesheets built from them |
| `src/looks/` | The window styles (Marquee, Departures, Ink, Mixtape, Dusk) with their fonts and drawings |
| `src/history.py` | Rename history kept on disk, for undo |
| `src/mediainfo.py` | Resolution and codecs read from MKV / MP4 / AVI headers |
| `src/watchscan.py` | Watch folder logic without Qt: which new videos finished arriving |
| `src/watchfolder.py` | The window's watch folder (runs watchscan in a thread) |
| `src/mediaservers.py` | Jellyfin, Emby and Kodi scans; matching files to library folders |
| `src/plex.py` | Plex scans and Sign in with Plex |
| `src/opensubs.py` | OpenSubtitles.com search and download, and which movie or episode a file is by its fingerprint |
| `src/subtiming.py` | Reads subtitle files, moves their times, and finds the timing that fits a video's sound (no Qt) |
| `src/player.py` | The Test Subtitles windows: play the video, read its sound, move the subtitles |
| `src/ui.py` | Small helpers several windows use: background jobs, wrapped table rows |
| `src/automation.py` | After-rename jobs: subtitles, then the media server scan |
| `src/licensing.py` | Free / Pro: trial, Polar license keys, the sealed license state |
| `src/secret.py` | Encrypts tokens and passwords in config.json (Windows DPAPI) |
| `src/updates.py` | Update check on GitHub, verified download, installing it |
| `src/startup.py` | Start with Windows (the Run key in the registry) |
| `src/cli.py` | The command line and Docker version (`pathrenamer rename`, `watch`, …) |
| `src/docker_start.py` | Docker entry point: runs the CLI as PUID/PGID |
| `src/newicon.ico` | App and window icon |
| `src/build_exe.bat` | Builds `dist\PathRenamer.exe` with PyInstaller |

The window has two layouts, chosen in Settings → Appearance → Layout (or
View → Layout): **Modern** (default; file list and preview side by side, details
panel, resizable panes that stack on narrow windows) and **Simple** (the
original 1.2.0 layout; `classic` in the settings and the code). Both work with
every style.

### Window styles

The Styles menu (`style` in the settings) switches between **Classic**, which is
`themes.py` and nothing else, and the styles in `src/looks/`. Themes (`theme`)
belong to Classic only: they are in Styles → Classic, and choosing one switches
to Classic.

A style is one file with one `Look` (see `base.py`): its colours for every role
in `themes.ROLES`, its fonts, extra stylesheet rules, and the methods that paint
its header, panes, empty list and preview rows. `widgets.py` holds the parts
that call them, `kit.py` the drawing helpers. `main.py` only asks
`looks.look_for(cfg)`; None means Classic.

To remove a style, delete its file, its line in `looks/__init__.py`, its fonts
in `looks/fonts` and its key in `tests/test_looks.py`. Someone who had chosen
it gets Classic.

The fonts are under the SIL Open Font License (the texts are next to them) and
were cut down to the characters the app needs; other characters come from
the computer's own fonts. The exe build has to include `looks/fonts` and
`looks/img` (`--add-data`); the release workflow checks that.

Run from source:

```
cd src
pip install -r requirements.txt
python main.py
```

The command line version needs no PyQt6:

```
pip install -r src/requirements-cli.txt
python src/cli.py --help
```

### Docker

`Dockerfile` builds the command line version on `python:3.13-slim`
(`docker build -t pathrenamer .`). The image's entry point is
`docker_start.py`, which runs `cli.py` as `PUID`/`PGID`; settings live in
`/config` (`PATHRENAMER_CONFIG_DIR`). `.github/workflows/docker.yml` builds
and tries the image on every pull request; publishing a release pushes it to
`ghcr.io/royalkiller2222/pathrenamer` for amd64 and arm64 (the `docker` job in
`release.yml`). One-time setup after the first release: on GitHub open your
profile → **Packages** → **pathrenamer** → **Package settings** → **Change
visibility** → **Public**, so people can pull it without signing in.

### Updates

`updates.py` asks `api.github.com/repos/Royalkiller2222/PathRenamer/releases/latest`
for the newest release, picks `PathRenamer-Setup-*.exe` (installed copies) or
`PathRenamer.exe` (portable copies), and checks the download's size and the
SHA-256 GitHub publishes for each release file. The installer then runs with
`/SILENT /CLOSEAPPLICATIONS /relaunch=1`; `installer/PathRenamer.iss` starts
the new version afterwards as the user. A portable exe is swapped in by a
small script once PathRenamer has closed. Copies run from source open the
release page.

### How this source was recovered

The working copy of the v1.2.0 source was lost, so it was rebuilt from
`PathRenamer-Setup-1.2.0.exe`: the program was unpacked from the installer and
the PyInstaller bundle, and the Python files were rebuilt from the bytecode
inside it. Each recovered file compiles to exactly the bytecode that shipped,
checked code object by code object, including line and column positions.
Code, strings and docstrings are therefore original. Comments are not stored
in bytecode, so the comments in these files were written afresh.

### Running the tests

```
pip install -r src/requirements.txt pytest
python -m pytest
```

The tests feed real-world release names (scene, P2P, anime fansub, foreign and
daily-show names) through the same code the app uses, and check renaming,
undo, subtitle pickup and naming, and duplicate detection on real files in a
temp folder. They also build the real window offscreen in both layouts (switching
layouts, the details panel, Settings, drag & drop). They pass with guessit 3.8
(the version in the 1.2.0 build) and guessit 4.x.

### How matching works

`parser.py` reads what a name says. `MatchEngine` (core.py) puts files of the
same show together and hands their clues to `Matcher` (matching.py), which:

1. asks every database that is turned on (TVmaze, Cinemeta, AniDB's title
   list; TMDB and TheTVDB with a key) and merges the same show into one
   candidate by its ids;
2. adds up the evidence for each candidate. Every clue has a weight in the
   table in matching.py ("the weights"): title, year, country, episodes that
   exist, episode titles, length, popularity;
3. turns the scores into chances that add up to 100% together with "none of
   these". A match is only sure (85% or more) when it fits well and nothing
   else fits about as well.

The weights describe kinds of clues. Never add a rule for one title: find out
which clue was read or weighed wrong, and fix that.

A new database needs a `name` and `titles(kind, text)`; the `Matcher`
docstring lists what else it can offer. Picks the user made are kept in
`choices.json` in the settings folder and win over everything else.

AniDB keeps every season of an anime as a title of its own. Which TheTVDB show
and season each one is comes from the community's
[Anime-Lists](https://github.com/Anime-Lists/anime-lists), downloaded once a
week like AniDB's titles.

When a name leads nowhere, `MatchEngine.by_fingerprint` asks OpenSubtitles which
movie or episode subtitles were made for this exact file (`moviehash`). Uploads
can be mislabeled, so this is capped at `FINGERPRINT` (80%): always "Check". It
is not part of the benchmark, which has names but no video files.

A name can also carry the show's number in a database (`{tvdb-73244}`,
`[imdbid-tt0386676]`: Sonarr, Radarr, Plex, Jellyfin). `take_ids` in parser.py
takes it out of the title, and the sources look it up with `by_number`. It is a
strong clue, not the last word: a title and year that say otherwise win.

### How the library check-up works

`LibraryCheck.run()` (library.py) goes show folder by show folder. Eight of its
files say which show it is, with the same matcher as a preview; only a sure match
counts, the rest is "Not recognized". Then every file's numbers are compared with
the show's episode list.

- TVmaze and Cinemeta number about one show in six differently. The list that has
  the most of the library's episodes is used.
- A season's last one to three episodes that the other list doesn't have are
  usually an hour-long finale counted twice, so they aren't reported unless the
  library has one of them (or they are new).
- Numbers past the end of season 1 are read as absolute ones (S01E63 = the 63rd of
  all) only when there are more than three of them, or when the settings name shows
  that way.
- A copy is another file of the same episode or movie; the parts of one video (cd1,
  cd2) aren't, and a film about an episode isn't the episode.
- Answers are kept in `cache/library.db` in the settings folder: a day for running
  shows, a week for the others. TVmaze is asked twice a second at most.
- Measured on the real lists of 60 shows (7,500 files, 4% taken away): 1,013 of
  1,016 gaps found, none reported wrongly.

### How subtitle timing works

The method is [ffsubsync](https://github.com/smacke/ffsubsync)'s, without the
package: it needs a separate ffmpeg, and Qt Multimedia already contains one.
`SoundReader` (player.py) reads the video's sound, `SpeechFinder` marks where
people talk (webrtcvad, 100 looks a second), and `find_timing` slides the
subtitle's lines along that at seven speeds (frame rate mix-ups) with an FFT.
Changes slower than 15 seconds are filtered out first, or loud scenes would
count for more than the talking. `Timing.clear` says how far the best place
stands out; under `CLEAR` nothing is moved.

The window starts listening when it opens and shows an answer as soon as
`early_timing` is beyond doubt (often after 5 to 10 minutes of sound, read in
seconds); the rest of the video then makes it exact. Then the words are compared, see
below. `SubtitleChecker` does the same for many videos in a row: Test All
Subtitles, and subtitles that were just downloaded.

- The subtitle is drawn by Qt into the video (`QVideoSink.setSubtitleText`), so
  it also shows in full screen. A paused picture has to be set again to change
  its text (`Picture.say`). `tests/check_picture.py` looks at a real screen
  whether that works; the release workflow runs it on Windows.
- Never use `sender()` in a slot: while another thread runs Python slots it can
  name that thread's object. Let the signal bring its sender.
- Pass every Qt object that the video player's threads connect to through
  `settle()`, or the window freezes now and then (see there).
- Start threads with `run_in_background()` (ui.py), never with `threading.Thread`
  directly, and leave Python's clean-up to `keep_tidy()`. Python would otherwise
  destroy closed windows in a busy background thread while their timers still
  fire in the UI thread. That crashed 12 of 13 first test runs on fresh Windows
  machines, and none on Linux.
- `QMediaMetaData.keys()` crashes PyQt; ask for one key at a time.
- Always ask Qt for 48 kHz sound: with TrueHD at lower rates it waits forever.
- numpy and webrtcvad are only imported when needed. The Docker version
  doesn't have them, so core.py must not import them.
- The subtitle's old version is kept in `subtitle originals` in the settings
  folder for as long as the change is in the rename history.

### How Whisper checks subtitles

The rhythm of talking can't tell one episode from another, and it is sure of itself
when a film was cut differently. So once the whole sound was read, `transcribe.py`
writes down what is said in a few 30-second pieces ([whisper.cpp](https://github.com/ggml-org/whisper.cpp),
model `base`, 57 MB), and `spoken.py` looks for the words in the subtitle.

- `check()` begins with 9 pieces where most is said. Each piece votes for the shifts at
  which its words are in the subtitle; rare words count more. What a piece finds by
  chance is taken off first.
- `_path` follows the best shift through the film. Another shift has to bring enough to be
  believed: that's how other cuts are found. `_small_steps` splits parts whose shift changes
  by only a second or two.
- It isn't sure before the first lines, the last lines and everything in between were
  confirmed by something it heard, and it listens in more places until they are (28 at most).
  It also listens where the rhythm doesn't fit (`_odd_places`) and where people talk but the
  subtitle has nothing (`_no_lines`).
- Whisper gets each piece from the first talking on (`first_talk`): after a long silence or
  music it puts the first words up to nine seconds too early.
- The words say which line is spoken; `timing_of` then uses the rhythm to get it right to a
  few hundredths of a second. All lines together have to confirm small steps (`_confirmed`), and
  they decide where a part begins (`_divide`).
- Subtitles in another language than the film are not judged by their words.

Measured with the `base` model on meetings from the [AMI corpus](https://groups.inf.ed.ac.uk/ami/corpus/)
(CC BY 4.0, text written by people), 20 minutes each, mixed with a film's music and noises. The
subtitles were shortened and changed like real ones. Always four recordings have the same people
and the same topic, like episodes of a show. The last six, with long music at the beginning and
long pauses, were kept for the end (after them, only `_confirmed` was added):

| Subtitles | | Right | Not sure | Sure but false |
|---|---|---|---|---|
| the right ones, moved or at another speed | 18 | 18 | 0 | 0 |
| of another "episode" or something else | 30 | 30 | 0 | 0 |
| for another cut, 1 to 3 cuts of 3 to 60 seconds | 48 | 42 | 5 | 1 (95% of its lines right) |
| for another cut, half of the cuts under 6 seconds | 72 | 48 | 17 | 7 (89 to 97% of their lines right) |

"Right" means that at least 97% of the lines are less than 1.2 seconds off. Over 32 recordings
and four films of 80 minutes, 147 of 148 right subtitles were fixed, 1 was "not sure", and none got
worse or was called wrong. In 24 recordings in English, Spanish, French, German, Portuguese and
Japanese (FLEURS), 20 right subtitles were fixed, 4 were "not sure", and all 24 wrong ones recognized.

To run it from source: `python src/get_model.py` once. The release build puts the model
next to `PathRenamer.exe` (installer) or inside it (portable). Without the model, or on a
processor without AVX2, only the rhythm is compared. `whisper_lang_auto_detect` must not be
used: it doesn't let go of Python, and the window stands still.

### The matching benchmark

```
python benchmark/run.py --details
```

scores matching on 819 file names with checked answers, offline. Run it
before and after every change to matching.py or parser.py, and undo a change
that makes the held-out score worse. [benchmark/README.md](benchmark/README.md)
explains the sets and how to record answers for new questions.

### Making a release

Releases are built by GitHub Actions (`.github/workflows/release.yml`) on Windows
with Python 3.13 and the versions in `src/requirements-lock.txt`. Everything is
done on the GitHub website:

1. Make sure `APP_VERSION` in `src/version.py` is the new version and
   `RELEASE_NOTES.md` describes it (the release page shows that text).
2. Open the **Actions** tab, click **Release** on the left, then
   **Run workflow** → **Run workflow** (branch `main`).
3. After about five minutes the run turns green and **Releases** has
   "Version X.Y.Z" with `PathRenamer-Setup-X.Y.Z.exe` and `PathRenamer.exe`.
   The Docker image is pushed to ghcr.io in the same run. Everyone with
   1.6.0 or newer sees "Update to X.Y.Z" in the app within a day.

The workflow runs the tests, builds `PathRenamer.exe` with PyInstaller and
`PathRenamer-Setup-<version>.exe` with Inno Setup (`installer/PathRenamer.iss`),
and publishes release tag `V<version>`. If that version was already released
it stops and says so; a tag left behind by a deleted release is moved to the
new build. Publishing a release on the website with a new tag, or pushing a
tag (`git tag V1.3.0 && git push origin V1.3.0`), also works: the installer is
attached a few minutes later.

## Pro, licensing and the app's API keys

Only features that cost money to run are Pro: today that is downloading
subtitles after every rename (OpenSubtitles' API), later the hosted metadata
service. The watch folder, media server scans and everything else are free.
Turning automatic subtitles on starts a 14-day trial (`PRO_FEATURES` in
`src/licensing.py`).

The license and trial live sealed in config.json under `license_state`:
encrypted with DPAPI for the Windows user, or signed with HMAC-SHA256 and a
random key in `seal.key` next to the settings (Docker, Linux). Plain
`license_*` or `trial_started` values are ignored and removed. Activations
send Polar `conditions: {"machine": <hash>}` (a SHA-256 of the Windows
MachineGuid, or of the install's key), so Polar only validates them on that
computer. On Windows the trial's start is also kept in
`HKCU\Software\PathRenamer` (value `State`), and the latest time seen is kept
so setting the clock back doesn't help. See `src/licensing.py`. The code is
GPL, so anyone can build a copy without the checks; the official builds are
what Pro pays for.

Licensing is **off** until an organization ID is set: then every feature is
unlocked ("early access"). The release build writes `src/build_info.py` (not in
git) from the repository's settings, under **Settings → Secrets and variables →
Actions**:

| Name | Kind | What it is |
| --- | --- | --- |
| `POLAR_ORGANIZATION_ID` | Variable | Your Polar organization ID. Setting it switches licensing on. |
| `POLAR_PORTAL_URL` | Variable | Your Polar customer portal link (Manage My License). |
| `OPENSUBTITLES_API_KEY` | Secret | The app's OpenSubtitles API key, for subtitles and for finding files by their fingerprint. Without it, users enter their own. |
| `TVDB_API_KEY` | Secret | The app's TheTVDB API key, for DVD, streaming and absolute orders. Without it, users can enter their own (Settings → API Keys); otherwise those orders come from TVmaze. |

The build also accepts the two Polar values as secrets, and warns on the run's page
about every one of these that is missing.

To start selling Pro:

1. Create an organization on [polar.sh](https://polar.sh). Polar is the
   merchant of record: it takes the payment and handles sales tax and VAT.
2. Add a product "PathRenamer Pro" with a **License Keys** benefit. Set an
   activation limit (for example 3 computers) so keys can't be shared widely.
   Fill in a support email in your Polar settings: buyers use it for refunds
   (14 days, no questions asked).
3. Copy the organization ID into the `POLAR_ORGANIZATION_ID` variable, and the
   product's checkout link into `website/site.json` (`checkout_url`).
4. Release a new version. Keys are checked with Polar's public customer-portal
   API (`/v1/customer-portal/license-keys/activate|validate|deactivate`), which
   needs no secret in the app. The app re-checks once a week and keeps Pro for
   30 days offline.

For subtitles, register the app at
[opensubtitles.com/consumers](https://www.opensubtitles.com/consumers) and add
the key as the `OPENSUBTITLES_API_KEY` secret.

## Website

The website is plain HTML in [`website/`](website/), built by
`website/build.py` (no dependencies) and published to GitHub Pages by
`.github/workflows/pages.yml` on every push to `main` that changes it.
Prices, links and the address live in `website/site.json`.

The film on the start page is made by code too, in [`website/film-source/`](website/film-source/).
`shoot.py` photographs real windows of the app, `film.js` flies the camera to them
with three.js and sets the words (it moves first and then stands still while there is
something to read), `sound.py` makes the music and noises (no recordings, so no rights
to clear), `render.cjs` takes the pictures with Playwright and ffmpeg. To change it, run
`npm install three` there, copy the Figtree fonts from `src/looks/fonts` and the app's
icon as `icon-192.png` into the folder, serve it on port 8757 and render. The page itself
uses `static/film/` (film, still picture, moving preview for the README) and
`static/film.js`. The clip in the player is from Tears of Steel (CC BY 3.0): keep its credit.

One-time setup: **Settings → Pages → Build and deployment → Source: GitHub
Actions**. The site is then at https://royalkiller2222.github.io/PathRenamer/.

## License

GPL-3.0 (see `LICENSE`). PyQt6 is itself GPL-3.0 (or a paid Riverbank license), so any build that ships PyQt6 must stay GPL-compatible. guessit (LGPL-3.0), rapidfuzz (MIT), requests (Apache-2.0), numpy (BSD), webrtcvad (MIT), Whisper, whisper.cpp and pywhispercpp (MIT, see `src/model/LICENSES.txt`) and the FFmpeg inside Qt Multimedia (LGPL-2.1) are compatible. Moving to a closed license would mean buying a PyQt6 commercial license or switching to PySide6 (LGPL).
