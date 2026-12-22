PathRenamer 1.9.0 can work out files whose name says nothing, like `3f2a9c7e5b1d.mkv`.

- **Found by their fingerprint**: when a name finds nothing, PathRenamer asks OpenSubtitles which movie or episode subtitles were made for that exact file. It works when someone has uploaded subtitles for the file.
- **Never renamed without you**: people sometimes upload subtitles for the wrong video, so these files always say **Check**.
- **Private**: only a number made from the file is sent, not its name. You can turn it off under Settings → API Keys.
- **One question per title**: files without real names in one folder are no longer asked about all at once.

Install with **PathRenamer-Setup-1.9.0.exe**, or click **Update to 1.9.0** in PathRenamer. It keeps your settings. Docker: `docker compose pull && docker compose up -d`.
