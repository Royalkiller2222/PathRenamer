PathRenamer 1.11.1 fixes a crash: the program could close by itself after you closed a window while something was still running in the background, for example a subtitle test.

New since 1.10.0: PathRenamer tells you whether your subtitles fit, and which episodes you don't have.

**Test your subtitles**

Select a video and click **▶ Test Subtitles** (or double-click it in the file list). It plays with its subtitles in the picture, and PathRenamer listens for where people talk. After a few seconds it says, for example, *The subtitles come 7.5 seconds too early*. Click **Fix It**, and all of them move together.

- Prefer to do it yourself? Move all subtitles with the buttons, or drag them under the talking.
- **Tools → Test All Subtitles…** checks a whole season or folder and fixes everything that is off with one click. One Undo puts it all back.
- Subtitles PathRenamer downloads are checked too, and moved when they clearly don't fit.

**Check your library**

Click **Check Library**. PathRenamer goes through your TV, movie and anime folders and lists:

- **missing episodes**, by show and season, with their titles
- episodes and movies you have **twice**, the best copy first
- files that **can't be recognized**
- videos **without subtitles**
- when the **next episodes** of your shows air

It only looks. Nothing is renamed, moved or deleted until you click a button for it. In Docker: `pathrenamer check`.

**Also new**

- Folders named by Sonarr or Radarr, like `The Office (2005) {tvdb-73244}`, are matched by that number.
- Absolute order writes `Season 01/One Piece S01E1071`, which Plex, Jellyfin, Emby and Kodi can read.
- Long file names in the preview wrap instead of being cut off.
- Fixed: closing the video window could freeze PathRenamer.
- Fixed: a Docker watch folder that had been running for weeks didn't recognize newly aired episodes.

All of this is free. Install with **PathRenamer-Setup-1.11.1.exe**, or click **Update to 1.11.1** in PathRenamer. It keeps your settings. Docker: `docker compose pull && docker compose up -d`.
