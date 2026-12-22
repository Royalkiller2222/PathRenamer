PathRenamer 1.9.0 has a built-in player that fixes subtitles that come too early or too late, and it can work out files whose name says nothing, like `3f2a9c7e5b1d.mkv`.

- **Fix Subtitle Timing**: right-click a video, or use the Tools menu. It plays the video with its subtitles. **Fix Automatically** listens for where people talk and lines the subtitles up, or you move them with a slider. Free, and nothing leaves your PC.
- **Safe to try**: if it isn't sure, it changes nothing. After saving, Undo puts the old timing back.
- **Found by their fingerprint**: when a name finds nothing, PathRenamer asks OpenSubtitles which movie or episode subtitles were made for that exact file. It works when someone has uploaded subtitles for the file.
- **Never renamed without you**: people sometimes upload subtitles for the wrong video, so these files always say **Check**.
- **Private**: only a number made from the file is sent, not its name. You can turn it off under Settings → API Keys.
- **One question per title**: files without real names in one folder are no longer asked about all at once.
- **Bigger download**: the app now contains a video player.

Install with **PathRenamer-Setup-1.9.0.exe**, or click **Update to 1.9.0** in PathRenamer. It keeps your settings. Docker: `docker compose pull && docker compose up -d`.
