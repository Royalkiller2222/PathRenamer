PathRenamer 1.8.0 is much better at working out which show or movie a file is, and it asks instead of guessing.

- **Smarter matching**: PathRenamer now compares the title (in any language), the year, the country, whether the episode really exists, the episode's title and the video's length. When it isn't sure, the file is marked **Check** and nothing is renamed without you.
- **Preview asks which show it is**, every time, with its best guess first: press Enter to take it, pick another one, or search. Not sure? Let PathRenamer decide.
- **Fix a whole show with one click**: right-click any file → **Wrong Show? Change All Files To**. PathRenamer remembers your pick for the next episodes.
- **Every match says why**, in a few words: "Title matches, year 2005 matches, the episode exists".
- **Files whose name says nothing** (`3f2a9c7e5b1d.mkv`) can now be found by their fingerprint, when someone made subtitles for that exact file. These always say **Check**.
- **Auto recognizes anime** and turns numbers like "- 63" into the right season and episode.

Install with **PathRenamer-Setup-1.8.0.exe**, or click **Update to 1.8.0** in PathRenamer. It keeps your settings. Docker: `docker compose pull && docker compose up -d`.
