With PathRenamer 1.12.0, the whole app can be free.

**Automatic subtitles with your own account**

Until now, downloading missing subtitles after every rename was part of Pro, because OpenSubtitles charges us for those downloads. Now you can use your own OpenSubtitles account instead, and it costs nothing:

1. Create a free account at [OpenSubtitles.com](https://www.opensubtitles.com/en/users/sign_up).
2. Type its username and password under **Settings → Subtitles**. **Test Sign-In** shows how many downloads a day your account allows.
3. Turn on **Download missing subtitles after renaming**.

Pro stays for people who don't want an account. It costs money only because those downloads cost us money. Everything else in PathRenamer is free, as before.

In Docker: `pathrenamer config set opensubtitles_username YOUR_NAME`, then the same with `opensubtitles_password`, then `pathrenamer config set subs_auto true`.

Install with **PathRenamer-Setup-1.12.0.exe**, or click **Update to 1.12.0** in PathRenamer. It keeps your settings. Docker: `docker compose pull && docker compose up -d`.
