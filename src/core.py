"""PathRenamer's engine without any window: settings, scanning folders,
reading release names, looking titles up, building Plex names and
renaming with undo. The Windows app (main.py) and the command line /
Docker version (cli.py) both use it."""
import sys, os, json, re, shutil, gzip, time, xml.etree.ElementTree as ET, logging, traceback, html, functools
import dataclasses, hashlib, math
from collections import Counter
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Tuple, Any

from version import APP_VERSION
from matching import (Clues, FileClue, Matcher, Part, Scored, LOOSE, Title, best_episode_title, country_name,
                      episode_title_text, key as title_key, same_title, split_country, title_likeness)

# ── Logging / crash handler ───────────────────────────────────────────────────
# PATHRENAMER_CONFIG_DIR picks another settings folder (Docker: /config)
if os.environ.get("PATHRENAMER_CONFIG_DIR"):
    _APP_DIR = Path(os.environ["PATHRENAMER_CONFIG_DIR"])
else:
    _APPDATA_BASE = Path(os.getenv("APPDATA") or Path.home())
    _OLD_APP_DIR = _APPDATA_BASE / ("Plex" + "Renamer")
    _APP_DIR = _APPDATA_BASE / "PathRenamer"
    if _OLD_APP_DIR.exists() and not _APP_DIR.exists():
        try:
            _OLD_APP_DIR.rename(_APP_DIR)
        except OSError:
            pass


_LOG_DIR = _APP_DIR
_LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_PATH = _LOG_DIR / "pathrenamer.log"

import logging.handlers
# The console gets everything unless PATHRENAMER_CONSOLE_LOG says otherwise
# (the command line shows only warnings). The log files stay small: old
# lines roll over into .1 and .2 files (PathRenamer may run for weeks).
_console = logging.StreamHandler(sys.stdout)
_console.setLevel(getattr(logging, os.environ.get("PATHRENAMER_CONSOLE_LOG", "DEBUG").upper(), logging.DEBUG))
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=5_000_000, backupCount=2, encoding="utf-8"),
        _console,
    ]
)
log = logging.getLogger("PathRenamer")
tvmaze_log = logging.getLogger("TVMaze")
tvmaze_log.setLevel(logging.DEBUG)
tvmaze_handler = logging.handlers.RotatingFileHandler(_LOG_DIR / "tvmaze_debug.log", maxBytes=2_000_000,
                                                      backupCount=1, encoding="utf-8")
tvmaze_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
tvmaze_log.addHandler(tvmaze_handler)
tvmaze_log.info("=== TVMaze Debug Log ===")
log.info("=== PathRenamer starting up ===")
log.info(f"Log file: {LOG_PATH}")
log.info(f"Python: {sys.version}")

def _global_except_hook(exc_type, exc_value, exc_tb):
    msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    log.critical(f"UNHANDLED EXCEPTION:\n{msg}")
    try:
        from PyQt6.QtWidgets import QMessageBox, QApplication
        from PyQt6.QtCore import QThread
        app = QApplication.instance()

        if app and QThread.currentThread() is app.thread():
            QMessageBox.critical(None, "PathRenamer Crashed",
                f"An error occurred:\n\n{exc_value}\n\nFull log saved to:\n{LOG_PATH}")
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _global_except_hook


import errno
import tempfile
import threading
import uuid
import requests
import re
from parser import MediaGuess, analyse_path
from history import RenameHistory, describe as describe_batch
from mediainfo import read_media_info
from automation import after_rename as run_after_rename, fetch_subtitles
import licensing
from licensing import (License, PRO_FEATURES, STATE_KEYS as LICENSE_KEYS,
                       BUY_URL, MANAGE_URL)
licensing.DATA_DIR = _APP_DIR            # the license state's signing key lives with the settings
from opensubs import OpenSubtitlesClient, OpenSubtitlesError, parse_languages
from subtiming import write_atomic
from plex import PlexClient, PlexSignIn
from mediaservers import (SERVER_KINDS, VIDEO_LIBRARY_TYPES, JellyfinClient, KodiClient, MediaServerError,
                          server_from_config)
from secret import protect, unprotect
try:
    import build_info                    # written by the release build: the app's own API keys
except ImportError:
    build_info = None
OPENSUBTITLES_APP_KEY = getattr(build_info, "OPENSUBTITLES_API_KEY", "") or ""
TVDB_APP_KEY = getattr(build_info, "TVDB_API_KEY", "") or ""
WEBSITE_URL = "https://royalkiller2222.github.io/PathRenamer/"
from scanner import (SUBTITLE_EXTENSIONS, detect_subtitle_language, is_language_only_name,
                     unique_subtitle_filename)
from rapidfuzz import fuzz

# ═══════════════════════════════════════════════════════════════════
#  CONFIG
# ═══════════════════════════════════════════════════════════════════
CONFIG_PATH = _APP_DIR / "config.json"
HISTORY_PATH = _APP_DIR / "history.json"
DEFAULTS = {
    "tmdb_api_key": "",
    "tvdb_api_key": "",            # TheTVDB, for DVD/streaming/absolute orders (releases may have one built in)
    "tvdb_pin": "",                # a TheTVDB subscriber PIN, for keys that need one
    "last_source_folder": "",
    "root_tv": "",
    "root_movie": "",
    "root_anime": "",
    "media_type": "tv",
    "format_tv": "{show} ({year})/Season {s00}/{show} {s00e00} - {title}",
    # Each edition gets its own folder, as Plex wants when movies have folders
    "format_movie": "{title} ({year}) {edition}/{title} ({year}) {edition} {res} {vc} {ach} {c}",
    "format_anime": "{show} ({year})/Season {s00}/{show} {s00e00} - {title}",
    # Episode order: "aired" (as broadcast), "dvd", "streaming" or "absolute"
    "episode_tv": "aired",
    "episode_anime": "aired",
    "episode_orders_v2": True,     # (1.7: what was called "dvd" is the aired order)
    "rename_subtitles": True,
    "handle_extras": True,         # featurettes, trailers, ... go next to their movie or show
    "episode_match": "number",     # "number" | "title": match episodes by their title, not the numbers
    "use_tvmaze": True,            # data sources (Settings → Data Sources)
    "use_anidb": True,
    "use_cinemeta": True,
    "use_fingerprint": True,       # a name that finds nothing: ask OpenSubtitles which movie or episode the file is
    "style": "classic",           # "classic" (it has the themes) or a style of looks/
    "theme": "dark",               # of the Classic style
    "show_media_info": True,
    "cleanup_empty_folders": True,
    "confirm_rename": True,
    "first_run": True,
    # Window layout (Settings → Appearance → Layout)
    "layout": "modern",            # "modern" | "classic" (called Simple in the window)
    "panel_mode": "auto",          # modern: "auto" (by window width) | "side" | "stacked"
    "density": "comfortable",      # modern: "comfortable" | "compact"
    "show_details": True,          # modern: details panel under the preview
    "animations": True,            # modern: smooth panel animations
    "files_ratio": 0.3,            # modern: share of the window for the file list
    "player_volume": 80,           # of the Test Subtitles window
    "checkup_subtitles": False,    # Check My Library: also look for videos without subtitles
    "checkup_whole_seasons": True, # ... and list seasons of which nothing is there
    "checkup_hidden": [],          # ... but not these shows ("tvmaze:82") and seasons ("tvmaze:82:4")
    "rename_action": "move",       # "move" | "copy" | "hardlink" (keeps torrents seeding)
    "read_media_info": True,       # fill {res} {vc} {c} {ach} from the video when the name lacks them
    "presets": {},                 # name -> saved settings (PRESET_KEYS)
    # Automation (Settings → Automation and Subtitles). The automatic parts are Pro.
    "watch_enabled": False,
    "watch_folder": "",
    "watch_media_type": "auto",    # "auto" (TV or movie by name) | "tv" | "movie" | "anime"
    "watch_auto_rename": False,    # Pro: rename sure matches without asking
    "watch_include_existing": False,
    "plex_url": "",
    "plex_token": "",              # encrypted (secret.protect)
    "plex_client_id": "",
    "plex_auto_scan": False,       # Pro: ask the media server to scan after renaming
    "media_server": "plex",        # "plex" | "jellyfin" | "emby" | "kodi"
    "jellyfin_url": "",
    "jellyfin_key": "",            # encrypted
    "emby_url": "",
    "emby_key": "",                # encrypted
    "kodi_url": "",
    "kodi_user": "",
    "kodi_password": "",           # encrypted
    "subs_languages": "English",
    "subs_auto": False,            # download missing subtitles after renaming (own account, or Pro)
    "subs_hearing_impaired": False,
    "subs_words": True,            # compare what is said in the video with the subtitles, too (Whisper)
    "subs_fix_timing": True,       # move downloaded subtitles that don't fit the video (needs the window)
    "opensubtitles_api_key": "",   # the user's own key (releases have one built in)
    "opensubtitles_username": "",
    "opensubtitles_password": "",  # encrypted
    # Updates (Help → Check for Updates) and the tray (Settings → Options)
    "check_updates": True,         # look for a new version once a day
    "update_checked_at": 0,
    "update_available": "",        # the newer version the last check found
    "update_skip_version": "",     # "Skip This Version"
    "tray_on_close": False,        # closing the window keeps PathRenamer running in the tray
    "start_with_windows": False,   # start in the tray when Windows starts
}

# Episode orders (Settings → Formats, and the built-in presets)
EPISODE_ORDERS = (("aired", "Aired order (as broadcast)"), ("dvd", "DVD order"),
                  ("streaming", "Streaming order"), ("absolute", "Absolute order (1, 2, 3, … across seasons)"))

# Presets that come with PathRenamer (Presets menu). "Strip episode numbers"
# matches episodes by title and asks which order to name them in.
BUILTIN_PRESETS = {
    "Aired order": {"episode_tv": "aired", "episode_anime": "aired", "episode_match": "number"},
    "DVD order": {"episode_tv": "dvd", "episode_anime": "dvd", "episode_match": "number"},
    "Streaming order": {"episode_tv": "streaming", "episode_anime": "streaming", "episode_match": "number"},
    "Absolute order": {"episode_tv": "absolute", "episode_anime": "absolute", "episode_match": "number"},
    "Strip episode numbers": {"episode_match": "title"},
}

# What a preset remembers
PRESET_KEYS = ("media_type", "format_tv", "format_movie", "format_anime", "episode_tv", "episode_anime",
               "episode_match",
               "root_tv", "root_movie", "root_anime", "rename_action", "rename_subtitles",
               "use_tvmaze", "use_anidb", "use_cinemeta")

LAYOUTS = ("modern", "classic")
PANEL_MODES = ("auto", "side", "stacked")
DENSITIES = ("comfortable", "compact")

# Previous default movie templates. cfg_load() upgrades configs that still
# use one of them to the current default.
_OLD_MOVIE_DEFAULTS = {
    "{title} ({year})/{title} ({year})",
    "{title} ({year})/{title} ({year}).{ext}",
    "{title} ({year})/{title} ({year}) {res} {vc} {ach} {c}",     # 1.3.0, before editions
    "{title} ({year})/{title} ({year}) {edition} {res} {vc} {ach} {c}",   # 1.4: editions shared a folder
}

def cfg_load():
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            cfg = {**DEFAULTS, **saved}
            if cfg.get("format_movie") in _OLD_MOVIE_DEFAULTS:
                cfg["format_movie"] = DEFAULTS["format_movie"]
            if not saved.get("episode_orders_v2"):
                # Before 1.7 "dvd" (and "streaming") gave the aired order: keep the names people had
                for key in ("episode_tv", "episode_anime"):
                    if cfg.get(key) in ("dvd", "streaming"):
                        cfg[key] = "aired"
                cfg["episode_orders_v2"] = True
            return cfg
        except Exception:
            pass
    return dict(DEFAULTS)

def cfg_save(cfg):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

# ═══════════════════════════════════════════════════════════════════
#  SCANNER
# ═══════════════════════════════════════════════════════════════════
VIDEO_EXT = {".mkv",".mp4",".avi",".mov",".wmv",".m4v",".ts",".m2ts",".flv",".webm",".mpg",".mpeg"}
SUB_EXT   = set(SUBTITLE_EXTENSIONS)     # .srt .sub .idx .ass .ssa .vtt .sup .smi

# Sub-folders holding samples: never renamed
_SKIP_SCAN_DIRS = {"sample", "samples"}
# "Movie.2019.1080p-sample.mkv", "sample-movie.mkv"
_SAMPLE_FILE = re.compile(r"(?:^|[\s._-])sample(?:$|[\s._-])", re.IGNORECASE)

def scan_folder(folder, include_subtitles=False):
    """Video files (and optionally subtitles) under folder. Samples are
    skipped. Extras (Featurettes, Trailers, ... folders) are included:
    match_files puts them next to their movie or show (see extra_kind)."""
    result = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.strip().lower() not in _SKIP_SCAN_DIRS)
        for name in sorted(files):
            p = Path(root) / name
            if p.suffix.lower() in VIDEO_EXT:
                if _SAMPLE_FILE.search(p.stem):
                    continue
                result.append(p)
            elif include_subtitles and p.suffix.lower() in SUB_EXT:
                result.append(p)
    return result

def _watchable(path):
    """A video the watch folder should report (not a sample)."""
    return path.suffix.lower() in VIDEO_EXT and not _SAMPLE_FILE.search(path.stem)

def _skip_watch_dir(name):
    return name.strip().lower() in _SKIP_SCAN_DIRS

def _sub_matches_video(sub_stem, video_stem):
    """True if the subtitle is named after the video: "Movie" -> "Movie.en",
    "Movie_forced", "Movie (SDH)". "Show - 1" must not match "Show - 10"."""
    s, v = sub_stem.lower(), video_stem.lower()
    start = s.find(v)
    while start >= 0:
        after = s[start + len(v):start + len(v) + 1]
        before = s[start - 1:start] if start else ""
        if (not after or not after.isalnum()) and (not before or not before.isalnum()):
            return True
        start = s.find(v, start + 1)
    return False

# Folders next to a video that hold its subtitles (compared lower-case)
SUBTITLE_DIR_NAMES = {"subs", "subtitles", "subtitle", "sub", "captions", "vobsub", "english", "字幕"}
# S01E02 / 1x02, with the text before it (the show name)
_EPISODE_TAG = re.compile(r"(?i)(?<![a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,5})(?!\d)|(?<![0-9])(\d{1,2})x(\d{2,3})(?!\d)")

@functools.lru_cache(maxsize=8192)
def _episode_tag(stem):
    """(show name squashed to lower-case letters/digits, (season, episode)) or None."""
    m = _EPISODE_TAG.search(stem)
    if not m:
        return None
    season, episode = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return re.sub(r"[\W_]+", "", stem[:m.start()].lower()), (int(season), int(episode))

# What may follow a show name and still be the same show: a year or a country
# ("doctorwho" / "doctorwho2005", "theoffice" / "theofficeus"), not more words
# ("lost" / "lostgirl" are different shows).
_SAME_SHOW_SUFFIX = re.compile(r"(?:19|20)\d\d|us|uk|au|nz|ca")

def _same_show(a, b):
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return bool(short) and long_.startswith(short) and bool(_SAME_SHOW_SUFFIX.fullmatch(long_[len(short):]))

def _list_dir(folder):
    """(file names, folder names) in folder, sorted case-insensitively.
    os.scandir gives the entry types with the listing, which keeps this fast
    in download folders with thousands of entries."""
    files, dirs = [], []
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    if e.is_file():
                        files.append(e.name)
                    elif e.is_dir():
                        dirs.append(e.name)
                except OSError:
                    pass
    except OSError:
        return [], []
    files.sort(key=str.lower)
    dirs.sort(key=str.lower)
    return files, dirs

def _split_name(name):
    """("Movie.en", ".srt") like Path.stem / Path.suffix, for a bare file name."""
    i = name.rfind(".")
    return (name[:i], name[i:].lower()) if i > 0 else (name, "")

def find_subtitle_siblings(video):
    """Subtitles that belong to a video: next to it, in a Subs/Subtitles folder
    beside it, or in a per-episode folder inside that (season packs:
    "Subs/<video name>/2_English.srt").

    A subtitle belongs to the video when
      - it is named after the video ("Movie.en.srt"), unless another video in
        the folder has a longer name it also matches ("Movie.Extended.en.srt");
      - the video is the only one in its folder and the subtitle is named only
        by language ("English.srt"), or sits in the Subs folder (any name);
      - (season packs) it has the same SxxEyy and show name as the video and no
        other video in the folder has that episode.
    """
    parent = video.parent
    vstem = video.stem
    names, dirnames = _list_dir(parent)
    own = os.path.normcase(video.name)
    others = []                          # names (without extension) of the other videos
    for n in names:
        stem, ext = _split_name(n)
        if ext in VIDEO_EXT and os.path.normcase(n) != own and not _SAMPLE_FILE.search(stem):
            others.append(stem)
    only_video = not others
    tag = _episode_tag(vstem)
    episode_unique = tag is not None and not any(
        (t := _episode_tag(o)) and t[1] == tag[1] for o in others)

    def same_episode(stem, in_sub_dir):
        if not episode_unique:
            return False
        t = _episode_tag(stem)
        if not t or t[1] != tag[1]:
            return False
        if not t[0]:                     # "Subs/S01E02.eng.srt"
            return in_sub_dir
        return bool(tag[0]) and _same_show(t[0], tag[0])

    def other_episode(stem):
        # Named for another episode: e.g. one episode downloaded from a season
        # pack whose Subs folder still has every episode's subtitles
        t = _episode_tag(stem)
        return t is not None and tag is not None and t[1] != tag[1]

    def belongs(stem, in_sub_dir, folder=False):
        if _sub_matches_video(stem, vstem):
            # "Movie.Extended.en.srt" belongs to "Movie.Extended.mkv", not "Movie.mkv"
            return not any(len(o) > len(vstem) and _sub_matches_video(stem, o) for o in others)
        if other_episode(stem):
            return False
        lone = only_video and ((in_sub_dir and not folder) or is_language_only_name(stem))
        if not (lone or same_episode(stem, in_sub_dir)):
            return False
        return not any(_sub_matches_video(stem, o) for o in others)   # named after another video

    subs = []
    def _add(folder, name, where):
        f = folder / name
        subs.append(f)
        log.debug(f"Found sub ({where}): {f}")

    for n in names:
        stem, ext = _split_name(n)
        if ext in SUB_EXT and belongs(stem, False):
            _add(parent, n, "next to the video")

    for d in dirnames:
        if d.strip().lower() not in SUBTITLE_DIR_NAMES:
            continue
        sub_dir = parent / d
        files, nested = _list_dir(sub_dir)
        for n in files:
            stem, ext = _split_name(n)
            if ext in SUB_EXT and belongs(stem, True):
                _add(sub_dir, n, "Subs folder")
        for nd in nested:
            # Season packs: Subs/<video name>/ or Subs/S01E02/
            if belongs(nd.strip(), True, folder=True):
                for n in _list_dir(sub_dir / nd)[0]:
                    if _split_name(n)[1] in SUB_EXT:
                        _add(sub_dir / nd, n, "per-episode Subs folder")

    log.debug(f"Total subs found for {video.name}: {len(subs)}")
    return subs

def find_video_of(subtitle):
    """The video a subtitle belongs to (see find_subtitle_siblings), or None."""
    folder = subtitle.parent
    for _ in range(3):                       # beside it, above Subs, above Subs/<episode>
        for name in _list_dir(folder)[0]:
            stem, ext = _split_name(name)
            if ext in VIDEO_EXT and not _SAMPLE_FILE.search(stem) and subtitle in find_subtitle_siblings(folder / name):
                return folder / name
        if not {folder.name.lower(), folder.parent.name.lower()} & SUBTITLE_DIR_NAMES:
            return None
        folder = folder.parent
    return None

# ═══════════════════════════════════════════════════════════════════
#  FORMATTER
# ═══════════════════════════════════════════════════════════════════
ILLEGAL = r'[<>:"/\\|?*\x00-\x1f]'

def sanitize(name):
    return (re.sub(ILLEGAL, "", str(name)).strip(". ") or "Unknown")

def _normalize_rel(rel):
    """Clean a template-produced relative path: drop empty '()' left by a
    missing year, sanitize each path segment (illegal chars, trailing
    dots/spaces Windows can't create), and drop empty segments."""
    rel = re.sub(r"\(\s*\)", "", rel)
    segments = []
    for seg in re.split(r"[/\\]+", rel):
        seg = re.sub(ILLEGAL, "", seg).strip(". ")
        seg = re.sub(r"\s{2,}", " ", seg)
        if seg:
            segments.append(seg)
    return "/".join(segments)

def _to_int(value, default):
    """int(value), or default for None / "" / junk. Keeps 0 (Season 00, episode 0)."""
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default

def fmt_tv(show, season, episode, title, ext, template, video_codec="", audio_codec="", audio_channels="", media_source="", resolution="", episode_title=None, year="", episodes=None, air_date=None, digits=2):
    """episodes: all episode numbers in the file (multi-episode files become
    S01E01-E02, Plex's form). air_date: date-based shows become "2024-05-17"
    inside a "Season 2024" folder, as Plex expects. digits: how many an episode's
    number has at least (a show counted 1 to 1071 as one long season 1 sorts well
    with 0063)."""
    if isinstance(show, list):
        show = show[0] if show else "Unknown"
    if isinstance(title, list):
        title = title[0] if title else "Episode"
    if episode_title is None:
        episode_title = title or f"Episode {episode}"
    elif isinstance(episode_title, list):
        episode_title = episode_title[0] if episode_title else f"Episode {episode}"

    if isinstance(year, list):
        year = year[0] if year else ""

    show_san = sanitize(show)
    title_san = sanitize(episode_title)

    if isinstance(episode, (list, tuple)):
        episodes, episode = list(episode), (episode[0] if episode else None)
    s = _to_int(season, 1)
    eps = [n for n in (_to_int(x, None) for x in (episodes or [])) if n is not None]
    if not eps:
        eps = [_to_int(episode, 1)]
    e = eps[0]

    s00 = f"{s:02d}"
    e00 = f"{e:0{digits}d}"
    if len(eps) > 1:
        s00e00 = f"S{s00}E{e00}-E{eps[-1]:0{digits}d}"
        abs00 = f"{e00}-{eps[-1]:0{digits}d}"
    else:
        s00e00 = f"S{s00}E{e00}"
        abs00 = e00
    if air_date:
        s00 = str(air_date.year)
        s00e00 = abs00 = air_date.isoformat()

    ctx = {
        "show": show_san,
        "s": str(s),
        "s00": s00,
        "e": str(e),
        "e00": e00,
        "s00e00": s00e00,
        "abs00": abs00,
        "title": title_san,
        "year": year,
        "edition": "",
        "edition_name": "",
        "vc": video_codec,
        "c": audio_codec,
        "ach": audio_channels,
        "res": resolution,
        "ext": ext.lstrip("."),
    }

    log.debug(f"fmt_tv input: show='{show}', season='{season}', episode='{episode}', template='{template}'")

    if not template or not template.strip():
        template = "{show} ({year})/Season {s00}/{show} {s00e00} - {title}"

    try:
        rel = template.format(**ctx)
    except Exception as ex:
        log.warning(f"Template format failed: {ex}, using fallback")
        rel = f"{show_san}/Season {s00}/{show_san} - {s00e00} - {title_san}"

    rel = _normalize_rel(rel)

    # Append the extension unless the template already produced it ({ext})
    if ext and not rel.endswith(ext):
        rel = rel + ext

    return rel

# Movie editions, written the Plex way: "Aliens (1986) {edition-Special Edition}.mkv".
# Plex then shows both cuts of a movie under one title.
_EDITION_NAMES = {
    "special": "Special Edition", "extended": "Extended Edition", "collector": "Collector's Edition",
    "criterion": "Criterion Collection", "deluxe": "Deluxe Edition", "theatrical": "Theatrical Cut",
    "ultimate": "Ultimate Edition", "fan": "Fan Edit", "imax": "IMAX",
}
_EDITION_SKIP = {"limited", "festival"}          # release types, not cuts of the film
_PLEX_EDITION = re.compile(r"\{edition-([^}]+)\}", re.IGNORECASE)
_EDITION_EXTRA = [   # names guessit doesn't know; only looked for after the year
    (re.compile(r"(?i)(?<![a-z])final[ ._-]cut(?![a-z])"), "Final Cut"),
    (re.compile(r"(?i)(?<![a-z])redux(?![a-z])"), "Redux"),
    (re.compile(r"(?i)(?<![a-z])(?:(\d{1,3}(?:st|nd|rd|th))[ ._-])?anniversary[ ._-]edition(?![a-z])"),
     "Anniversary Edition"),
]
_YEAR_IN_NAME = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")

def detect_edition(name, raw=None):
    """The edition of a movie from its file name ("" if none): a Plex
    {edition-...} tag already in the name, else what guessit found
    ("Director's Cut", "Extended Edition", "IMAX", ...)."""
    m = _PLEX_EDITION.search(name)
    if m:
        return m.group(1).strip()
    found = []
    ed = (raw or {}).get("edition")
    for e in (ed if isinstance(ed, list) else [ed] if ed else []):
        key = str(e).lower()
        if key not in _EDITION_SKIP:
            label = _EDITION_NAMES.get(key, str(e))
            if label not in found:
                found.append(label)
    year = _YEAR_IN_NAME.search(name)
    if year:                                       # "The.Final.Cut.2004" is a title, not an edition
        after = name[year.end():]
        for rx, label in _EDITION_EXTRA:
            m = rx.search(after)
            if m:
                label = f"{m.group(1)} {label}" if m.lastindex and m.group(1) else label
                if label not in found:
                    found.append(label)
    return " ".join(found)

def fmt_movie(title, year, ext, template, video_codec="", audio_codec="", audio_channels="", media_source="", resolution="", edition=""):
    if not template or not template.strip():
        template = DEFAULTS["format_movie"]
    if isinstance(year, list):
        year = year[0] if year else None


    # No year: leave it out ("Title" rather than "Title (Unknown)", which Plex
    # would read as part of the title); _normalize_rel drops the empty "()".
    y = str(year) if year else ""

    ctx = {
        "title": sanitize(title),
        "year": y,
        "edition": f"{{edition-{sanitize(edition)}}}" if edition else "",
        "edition_name": sanitize(edition) if edition else "",
        "vc": video_codec,
        "c": audio_codec,
        "ach": audio_channels,
        "res": resolution,
        "ext": ext.lstrip("."),
    }

    try:
        rel = template.format(**ctx)
    except Exception as e:
        log.warning(f"Template format failed: {e}, using default")
        rel = f"{sanitize(title)} ({y})/{sanitize(title)} ({y})"

    rel = _normalize_rel(rel)

    # Append the extension unless the template already produced it ({ext})
    if not rel.endswith(ext) and ext:
        rel = rel + ext

    return rel

# ═══════════════════════════════════════════════════════════════════
#  RENAMER
# ═══════════════════════════════════════════════════════════════════
@dataclass
class RenameOp:
    src: Path; dst: Path; success: bool = False; error: str = ""
    method: str = "move"      # how the file was placed: move | copy | hardlink | none
    note: str = ""            # e.g. why a hard link became a copy

@dataclass
class RenameResult:
    ops: List[RenameOp] = field(default_factory=list)
    @property
    def succeeded(self): return [o for o in self.ops if o.success]
    @property
    def failed(self): return [o for o in self.ops if not o.success]

def _same_path(a: Path, b: Path) -> bool:
    """Windows-safe path equality (case-insensitive, separator-agnostic)."""
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))

def _is_inside(child: Path, root: Path) -> bool:
    """True if child is a strict descendant of root."""
    child_n = os.path.normcase(os.path.normpath(str(child)))
    root_n = os.path.normcase(os.path.normpath(str(root)))
    return child_n != root_n and child_n.startswith(root_n + os.sep)

RENAME_ACTIONS = ("move", "copy", "hardlink")

def _cross_device(e):
    """os.link failed because the two paths are on different drives."""
    return getattr(e, "errno", None) == errno.EXDEV or getattr(e, "winerror", None) == 17

class Renamer:
    """Puts files at their new names — moving, copying or hard-linking them —
    and undoes that. Every batch goes into a RenameHistory; with a history
    file, renames can still be undone after the app was closed."""

    def __init__(self, history=None):
        self.history = history if history is not None else RenameHistory(None)
        self.last_batch_id = None

    @staticmethod
    def _place(src, dst, action="move"):
        op = RenameOp(src=src, dst=dst, method=action)
        try:
            if not src.exists():
                raise FileNotFoundError(f"Source no longer exists: {src}")
            same = _same_path(dst, src)
            if dst.exists() and not same:
                raise FileExistsError(f"Exists: {dst}")
            if same and action != "move":
                op.method, op.success = "none", True      # already there: nothing to copy
                return op
            dst.parent.mkdir(parents=True, exist_ok=True)
            if action == "copy":
                shutil.copy2(str(src), str(dst))
            elif action == "hardlink":
                try:
                    os.link(str(src), str(dst))
                except OSError as e:
                    # Other drive, FAT/exFAT or a share without hard links: copy instead
                    log.info(f"Hard link not possible ({e}); copying {src.name}")
                    shutil.copy2(str(src), str(dst))
                    op.method = "copy"
                    op.note = ("copied: hard links only work on the same drive"
                               if _cross_device(e) else "copied: this drive can't hard-link")
            else:
                shutil.move(str(src), str(dst))
            op.success = True
        except Exception as e:
            op.error = str(e)
        return op

    def execute(self, ops, dest_root=None, action="move", source="manual"):
        """Place each (src, dst) pair on its own; one undo step for all."""
        return self.execute_groups([(op, []) for op in ops], dest_root, action, source)

    def execute_groups(self, groups, dest_root=None, action="move", source="manual"):
        """groups: [((video src, dst), [(subtitle src, dst), ...]), ...].
        A video's subtitles are placed only if the video was, so a failure
        never leaves its subtitles alone in the library. One undo step for all."""
        result, done = RenameResult(), []
        for (src, dst), sub_ops in groups:
            op = self._place(src, dst, action)
            result.ops.append(op)
            if op.success:
                done.append(op)
            for s, d in sub_ops:
                if not op.success:
                    result.ops.append(RenameOp(src=s, dst=d, error="Skipped: its video was not moved"))
                    continue
                sop = self._place(s, d, action)
                result.ops.append(sop)
                if sop.success:
                    done.append(sop)
        self.last_batch_id = None
        if done:
            try:
                self.last_batch_id = self.history.add([(o.src, o.dst, o.method) for o in done],
                                                      dest_root, source)["id"]
            except OSError as e:
                log.warning(f"Could not save the rename history: {e}")
        return result

    def save_subtitle(self, path, data):
        """Give a subtitle new content (its new timing); see save_subtitles."""
        for _, error in self.save_subtitles([(path, data)]):
            raise error

    def save_subtitles(self, files):
        """New content (new timing) for subtitles: [(path, data)]. The versions
        before are kept in the settings folder, so this can be undone like a
        rename, all in one step. Returns [(path, OSError)] for the ones that
        couldn't be written; those stay as they were."""
        folder = (self.history.path.parent if self.history.path else Path(tempfile.gettempdir())) / "subtitle originals"
        done, failed = [], []
        for path, data in files:
            path = Path(path)
            try:
                folder.mkdir(parents=True, exist_ok=True)
                # The name says what the subtitle is now, so undo can tell if it was changed since
                kept = folder / f"{uuid.uuid4().hex[:8]}-{_fingerprint(data)}{path.suffix}"
                shutil.copy2(str(path), str(kept))
                write_atomic(path, data)
                done.append((kept, path, "timing"))
            except OSError as e:
                failed.append((path, e))
        if done:
            try:
                self.history.add(done)
            except OSError as e:                      # (it can still be undone until the app is closed)
                log.warning(f"Could not save the rename history: {e}")
        if self.history.path and folder.exists():     # originals of changes that left the history
            used = {op["src"] for b in self.history.batches() for op in b["ops"]}
            for old in folder.iterdir():
                if str(old) not in used:
                    try:
                        old.unlink()
                    except OSError:
                        pass
        return failed

    def can_undo(self):
        return self.history.last_undoable() is not None

    def undo_last(self):
        batch = self.history.last_undoable()
        return self.undo_batch(batch["id"]) if batch else RenameResult()

    def undo_batch(self, batch_id):
        """Put a batch back: moved files go back where they were; copies and
        hard links are deleted (the originals never moved). A copy is only
        deleted while its original still exists and it wasn't changed."""
        batch = self.history.get(batch_id)
        result = RenameResult()
        if not batch or batch.get("undone"):
            return result
        dest_root = batch.get("dest_root") or None
        for entry in reversed(batch["ops"]):
            src, dst, method = Path(entry["src"]), Path(entry["dst"]), entry.get("method", "move")
            undo = RenameOp(src=dst, dst=dst if method == "timing" else src, method=method)
            try:
                if method == "timing":            # a subtitle got new times
                    if not dst.exists():
                        raise FileNotFoundError(f"File not found: {dst}")
                    if not src.exists():
                        raise FileNotFoundError(f"The kept original is gone, so nothing was changed: {dst}")
                    if _fingerprint(dst.read_bytes()) not in src.name:
                        raise ValueError(f"The subtitle was changed since, so it was kept: {dst}")
                    write_atomic(dst, src.read_bytes())
                    src.unlink()
                elif method == "download":          # a subtitle downloaded after the rename
                    if dst.exists():
                        dst.unlink()
                elif method == "none":
                    pass
                elif method == "move":
                    if not dst.exists():
                        raise FileNotFoundError(f"File not found: {dst}")
                    if src.exists() and not _same_path(src, dst):
                        raise FileExistsError(f"Original location occupied: {src}")
                    src.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(dst), str(src))
                else:
                    if not dst.exists():
                        raise FileNotFoundError(f"File not found: {dst}")
                    if not src.exists():
                        raise FileNotFoundError(f"The original is gone, so the copy was kept: {dst}")
                    if method == "copy" and dst.stat().st_size != src.stat().st_size:
                        raise ValueError(f"The copy was changed since, so it was kept: {dst}")
                    dst.unlink()
                undo.success = True
                if dest_root:
                    _cleanup_empty_dirs(dst.parent, stop=Path(dest_root))
            except Exception as e:
                undo.error = str(e)
            result.ops.append(undo)
        if not result.ops or any(o.success for o in result.ops):
            self.history.mark_undone(batch_id)
        return result

def _fingerprint(data):
    return hashlib.sha256(data).hexdigest()[:16]

def detect_conflicts(ops):
    return [(s, d) for s, d in ops if d.exists() and not _same_path(d, s)]

def _cleanup_empty_dirs(folder: Path, stop: Optional[Path] = None):
    """Remove empty directories walking upward. Never removes `stop` itself,
    and never climbs outside of it when given."""
    try:
        while folder.exists() and not any(folder.iterdir()):
            if stop is not None and not _is_inside(folder, stop):
                break
            parent = folder.parent
            folder.rmdir()
            folder = parent
    except Exception:
        pass

# ═══════════════════════════════════════════════════════════════════
#  API: SHARED HELPERS
# ═══════════════════════════════════════════════════════════════════
def _title_score(query: str, candidate: str) -> float:
    """Fuzzy title similarity resistant to the token-subset trap: pure
    token_set_ratio scores 100 for any candidate that merely CONTAINS all the
    query's words (e.g. 'Dr Strange' vs 'The Strange Case of Dr Jekyll...').
    Blending with token_sort_ratio penalizes all those extra words."""
    q = (query or "").lower()
    c = (candidate or "").lower()
    return 0.4 * fuzz.token_set_ratio(q, c) + 0.6 * fuzz.token_sort_ratio(q, c)

# ═══════════════════════════════════════════════════════════════════
#  ANSWERS OF THE DATABASES
# ═══════════════════════════════════════════════════════════════════
class Recent(dict):
    """What a database answered, kept for an hour: the files of a season ask the
    same things. Not longer, because PathRenamer can run for weeks, and new
    episodes come out."""
    KEEP = 3600
    clock = staticmethod(time.time)

    def __setitem__(self, question, answer):
        now = self.clock()
        for old, (until, _) in list(self.items()):
            if until + self.KEEP < now:              # (long gone: another thread may be reading the others)
                self.pop(old, None)
        super().__setitem__(question, (now + self.KEEP, answer))

    def __getitem__(self, question):
        return super().__getitem__(question)[1]

    def __contains__(self, question):
        return super().__contains__(question) and super().__getitem__(question)[0] > self.clock()


# ═══════════════════════════════════════════════════════════════════
#  API: TMDB
# ═══════════════════════════════════════════════════════════════════
class TMDBClient:
    BASE = "https://api.themoviedb.org/3"
    def __init__(self, key):
        self.key = key
        self.s = requests.Session()
        self.s.params = {"api_key": key, "language": "en-US"}
        self._cache = Recent()
    def _get(self, ep, **p):
        question = (ep, tuple(sorted((k, str(v)) for k, v in p.items())))
        if question in self._cache:
            return self._cache[question]
        try:
            r = self.s.get(f"{self.BASE}{ep}", params=p, timeout=10)
            r.raise_for_status()
            data = r.json()
        except Exception:
            return None
        self._cache[question] = data
        return data
    name = "tmdb"
    @staticmethod
    def _as_title(kind, r):
        date = r.get("release_date") or r.get("first_air_date") or ""
        countries = r.get("origin_country") or []
        t = Title(kind, r.get("title") or r.get("name") or "", date[:4],
                  country=countries[0] if len(countries) == 1 else "",
                  anime=16 in (r.get("genre_ids") or [g.get("id") for g in r.get("genres") or []])
                  and r.get("original_language") == "ja",
                  ids={"tmdb": r.get("id")}, popularity=min(1.0, math.log10(1 + (r.get("popularity") or 0)) / 2),
                  runtime=r.get("runtime") or 0, overview=r.get("overview") or "", poster=r.get("poster_path") or "",
                  rating=r.get("vote_average") or 0, known=(r.get("vote_count") or 0) >= 50)
        t.names = [n for n in (r.get("original_title"), r.get("original_name")) if n and n != t.name]
        for k, src in (("imdb_id", "imdb"), ("tvdb_id", "tvdb")):
            v = r.get(k) or (r.get("external_ids") or {}).get(k)
            if v:
                t.ids[src] = v
        return t
    def titles(self, kind, text):
        d = self._get(f"/search/{kind}", query=text, include_adult="false")
        return None if d is None else [self._as_title(kind, r) for r in (d.get("results") or [])[:10]]
    def title_by_id(self, tmdb_id, kind):
        d = self._get(f"/{kind}/{tmdb_id}", append_to_response="external_ids")
        return self._as_title(kind, d) if d else None
    def complete(self, t):
        full = self.title_by_id(t.ids["tmdb"], t.kind) if t.ids.get("tmdb") and t.kind == "movie" else None
        if full:
            t.merge(full)
    def by_number(self, kind, ids):
        return self.title_by_id(ids["tmdb"], kind) if ids.get("tmdb") else None
    def aliases(self, t):
        d = self._get(f"/{t.kind}/{t.ids['tmdb']}/alternative_titles") if t.ids.get("tmdb") else None
        return [x.get("title") for x in (d or {}).get("titles") or (d or {}).get("results") or []]
    def episode_list(self, t):
        if not t.ids.get("tmdb"):
            return None
        d = self._get(f"/tv/{t.ids['tmdb']}", append_to_response=",".join(f"season/{n}" for n in range(1, 21))) or {}
        return [{"season": e.get("season_number"), "number": e.get("episode_number"), "title": e.get("name") or "",
                 "date": e.get("air_date") or ""}
                for n in range(1, 21) for e in (d.get(f"season/{n}") or {}).get("episodes") or []]

# ═══════════════════════════════════════════════════════════════════
#  API: CINEMETA
# ═══════════════════════════════════════════════════════════════════
class CinemetaClient:
    """Movies and shows from Cinemeta (Stremio's public catalog), which knows
    IMDb's names in many languages — no key required."""
    BASE = "https://v3-cinemeta.strem.io"
    name = "cinemeta"
    def __init__(self):
        self.s = requests.Session()
        self._cache = Recent()
    def _get(self, ep):
        if ep in self._cache:
            return self._cache[ep]
        try:
            r = self.s.get(f"{self.BASE}{ep}", timeout=10)
            r.raise_for_status()
            data = r.json()
        except Exception:
            return None
        self._cache[ep] = data
        return data
    @classmethod
    def _as_title(cls, kind, m, place=None):
        info = re.findall(r"\d{4}", str(m.get("releaseInfo") or m.get("year") or ""))
        runtime = re.match(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?", str(m.get("runtime") or ""))
        return Title(kind, m.get("name") or "", info[0] if info else "", info[1] if len(info) > 1 else "",
                     ids={"imdb": m.get("id"), **({"tvdb": int(m["tvdb_id"])} if str(m.get("tvdb_id") or "").isdigit() else {})},
                     # it lists the best known first
                     popularity=0 if place is None else 1 / (1 + 1.2 * place),
                     runtime=int(runtime.group(1) or 0) * 60 + int(runtime.group(2) or 0),
                     overview=m.get("description") or "", poster=m.get("poster") or "", rating=cls._rating_of(m),
                     known=bool(m.get("awards")) or ((m.get("popularities") or {}).get("moviedb") or 0) >= 1)
    def titles(self, kind, text):
        from urllib.parse import quote
        # A "/" would be read as part of the address ("Face/Off")
        d = self._get(f"/catalog/{'movie' if kind == 'movie' else 'series'}/top/search="
                      f"{quote(str(text).replace('/', ' '))}.json")
        return None if d is None else [self._as_title(kind, m, i) for i, m in enumerate((d.get("metas") or [])[:20])]
    def _meta(self, imdb_id, kind):
        return (self._get(f"/meta/{'movie' if kind == 'movie' else 'series'}/{imdb_id}.json") or {}).get("meta") or {}
    def title_by_id(self, imdb_id, kind):
        m = self._meta(imdb_id, kind)
        return self._as_title(kind, m) if m.get("name") else None
    def by_number(self, kind, ids):
        return self.title_by_id(ids["imdb"], kind) if ids.get("imdb") else None
    def complete(self, t):
        full = self.title_by_id(t.ids["imdb"], t.kind) if t.ids.get("imdb") else None
        if full:
            t.merge(full)
    def episode_list(self, t):
        if not t.ids.get("imdb"):
            return None
        return [{"season": v.get("season"), "number": v.get("episode") or v.get("number"),
                 "title": v.get("name") or v.get("title") or "", "date": str(v.get("released") or "")[:10]}
                for v in self._meta(t.ids["imdb"], "tv").get("videos") or []
                if v.get("season") is not None and (v.get("episode") or v.get("number")) is not None]
    @staticmethod
    def _rating_of(meta):
        try:
            return float(meta.get("imdbRating") or 0)
        except (TypeError, ValueError):
            return 0

# ═══════════════════════════════════════════════════════════════════
#  API: TVMAZE
# ═══════════════════════════════════════════════════════════════════
def _last_number(text):
    m = re.search(r"(\d+)/?$", str(text or ""))
    return int(m.group(1)) if m else None


class TVMazeClient:
    name = "tvmaze"
    kinds = ("tv",)
    def __init__(self):
        self.s = requests.Session()
        self._cache = Recent()
    def _get(self, ep, **p):
        key = (ep, tuple(sorted((k, str(v)) for k, v in p.items())))
        if key in self._cache:
            return self._cache[key]
        try:
            for wait in (2, 4, 6, 0):
                r = self.s.get(f"https://api.tvmaze.com{ep}", params=p, timeout=10)
                if r.status_code != 429 or not wait:
                    break
                time.sleep(wait)         # it answers 20 questions per 10 seconds; a big folder has more
            if r.status_code == 404:
                self._cache[key] = None
                return None
            r.raise_for_status()
            data = r.json()
        except Exception:
            return None              # network trouble: not remembered, tried again next time
        self._cache[key] = data
        return data
    @staticmethod
    def _as_title(s):
        ids = s.get("externals") or {}
        channel = s.get("network") or s.get("webChannel") or {}
        country = (channel.get("country") or {}).get("code") or ""
        genres = s.get("genres") or []
        return Title("tv", s.get("name") or "", (s.get("premiered") or "")[:4], (s.get("ended") or "")[:4],
                     country=country,
                     anime="Anime" in genres or (s.get("type") == "Animation" and "Japanese" in (s.get("language") or "")),
                     ids={k: v for k, v in (("tvmaze", s.get("id")), ("imdb", ids.get("imdb")),
                                            ("tvdb", ids.get("thetvdb"))) if v},
                     popularity=(s.get("weight") or 0) / 100, runtime=s.get("averageRuntime") or s.get("runtime") or 0,
                     overview=s.get("summary") or "", poster=(s.get("image") or {}).get("medium") or "",
                     rating=(s.get("rating") or {}).get("average") or 0)
    def titles(self, kind, text):
        if kind != "tv":
            return []
        d = self._get("/search/shows", q=text)
        return [self._as_title(x["show"]) for x in d if x.get("show")] if isinstance(d, list) else None
    def title_by_id(self, show_id, kind="tv"):
        d = self._get(f"/shows/{show_id}")
        return self._as_title(d) if d else None
    def by_number(self, kind, ids):
        """The show with one of these numbers in a database (TVMaze knows IMDb's and TheTVDB's)."""
        if kind != "tv":
            return None
        if ids.get("tvmaze"):
            return self.title_by_id(ids["tvmaze"])
        for param, k in (("imdb", "imdb"), ("thetvdb", "tvdb")):
            d = self._get("/lookup/shows", **{param: ids[k]}) if ids.get(k) else None
            if d:
                return self._as_title(d)
    def aliases(self, t):
        d = self._get(f"/shows/{t.ids['tvmaze']}/akas") if t.ids.get("tvmaze") else None
        return [x.get("name") for x in d or []]
    def episode_list(self, t):
        if t.kind != "tv":
            return None
        if not t.ids.get("tvmaze"):
            here = self.by_number("tv", t.ids)      # found in another database: the same show here
            if here is None:
                return None
            t.names.append(t.name)
            t.name = here.name
            t.merge(here)
        return self.get_episodes(t.ids["tvmaze"])

    def get_episodes(self, show_id):
        """Every numbered episode of a show: [{"season", "number", "title", "date"}]."""
        d = self._get(f"/shows/{show_id}/episodes")
        return [{"id": e.get("id"), "season": e.get("season"), "number": e.get("number"),
                 "title": e.get("name") or "", "date": e.get("airdate") or ""}
                for e in (d if isinstance(d, list) else [])
                if e.get("season") is not None and e.get("number") is not None]

    def get_alternate_order(self, show_id, kind):
        """{TVMaze episode id: (season, number)} in the show's DVD ("dvd") or
        streaming ("streaming") order, or None when TVMaze has no such list
        for the show (most shows: their order is the aired one)."""
        lists = self._get(f"/shows/{show_id}/alternatelists")
        if not isinstance(lists, list) or not lists:
            return None
        if kind == "dvd":
            chosen = next((l for l in lists if l.get("dvd_release")), None)
        else:
            chosen = (next((l for l in lists if l.get("streaming_premiere") and l.get("webChannel")), None)
                      or next((l for l in lists if l.get("webChannel") and not l.get("dvd_release")), None))
        if not chosen or chosen.get("id") is None:
            return None
        items = self._get(f"/alternatelists/{chosen['id']}/alternateepisodes", embed="episodes")
        order = {}
        for item in items if isinstance(items, list) else []:
            if item.get("season") is None or item.get("number") is None:
                continue
            ids = [e.get("id") for e in ((item.get("_embedded") or {}).get("episodes") or [])]
            ids += [_last_number(l.get("href")) for l in ((item.get("_links") or {}).get("episodes") or [])
                    if isinstance(l, dict)]
            for eid in ids:
                if eid is not None:
                    order[int(eid)] = (int(item["season"]), int(item["number"]))
        return order or None


    def get_show_info(self, show_id: int):
        data = self._get(f"/shows/{show_id}")
        if not data:
            return None
        premiered = data.get("premiered", "")
        year = premiered[:4] if premiered else ""
        return {
            "show": data.get("name", ""),
            "id": show_id,
            "year": year,
            "tvdb": (data.get("externals") or {}).get("thetvdb"),
        }

    def get_show_by_tvdb_id(self, tvdb_id):
        d = self._get("/lookup/shows", thetvdb=tvdb_id)
        if not d:
            log.debug(f"TVMaze: No show found for TVDB ID {tvdb_id}")
            return None
        return {
            "show": d.get("name"),
            "id": d.get("id"),
            "overview": d.get("summary", ""),
            "poster": d.get("image", {}).get("medium", "") if d.get("image") else "",
            "first_air_date": d.get("premiered", ""),
            "rating": d.get("rating", {}).get("average", 0) if d.get("rating") else 0,
        }

# ═══════════════════════════════════════════════════════════════════
#  API: THETVDB (episode orders: aired, DVD, streaming/alternate, absolute)
# ═══════════════════════════════════════════════════════════════════
_TVDB_TOKENS = {}              # (key, pin) -> token; a token lasts a month


class TVDBClient:
    """TheTVDB API v4, for the episode orders TVMaze rarely has. Needs an API
    key (and, for some keys, a subscriber PIN)."""
    BASE = "https://api4.thetvdb.com/v4"
    name = "tvdb"
    kinds = ("tv",)
    ORDERS = {"dvd": ("dvd",), "streaming": ("alternate", "regional"), "absolute": ("absolute",)}

    def __init__(self, api_key, pin="", session=None, timeout=15):
        self.api_key, self.pin = (api_key or "").strip(), (pin or "").strip()
        self.s = session or requests.Session()
        self.timeout = timeout
        self._cache = Recent()

    def _token(self, fresh=False):
        key = (self.api_key, self.pin)
        if fresh or key not in _TVDB_TOKENS:
            body = {"apikey": self.api_key}
            if self.pin:
                body["pin"] = self.pin
            r = self.s.post(f"{self.BASE}/login", json=body, timeout=self.timeout)
            if r.status_code >= 400:
                log.warning(f"TheTVDB didn't accept the API key ({r.status_code})")
                return None
            _TVDB_TOKENS[key] = ((r.json() or {}).get("data") or {}).get("token")
        return _TVDB_TOKENS.get(key)

    def _get(self, path, **params):
        cache_key = (path, tuple(sorted(params.items())))
        if cache_key in self._cache:
            return self._cache[cache_key]
        try:
            for attempt in (0, 1):
                token = self._token(fresh=attempt == 1)
                if not token:
                    return None
                r = self.s.get(f"{self.BASE}{path}", params=params, timeout=self.timeout,
                               headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
                if r.status_code != 401:
                    break
            if r.status_code == 404:
                self._cache[cache_key] = None
                return None
            if r.status_code >= 400:
                log.debug(f"TheTVDB answered {r.status_code} for {path}")
                return None
            data = r.json()
        except Exception as e:
            log.debug(f"TheTVDB request failed: {path}: {e!r}")
            return None
        self._cache[cache_key] = data
        return data

    def titles(self, kind, text):
        if kind != "tv":
            return []
        d = self._get("/search", query=text, type="series")
        if d is None:
            return None
        out = []
        for x in (d.get("data") or [])[:10]:
            sid = x.get("tvdb_id") or str(x.get("id", "")).replace("series-", "")
            if not str(sid).isdigit():
                continue
            english = (x.get("translations") or {}).get("eng")
            name = english or x.get("name") or ""
            t = Title("tv", name, str(x.get("year") or ""), ids={"tvdb": int(sid)}, overview=x.get("overview") or "",
                      poster=x.get("image_url") or "",
                      names=[n for n in dict.fromkeys([x.get("name"), *(x.get("translations") or {}).values(),
                                                       *(x.get("aliases") or [])]) if n and n != name])
            t.ids.update({"imdb": r["id"] for r in x.get("remote_ids") or [] if str(r.get("id", "")).startswith("tt")})
            out.append(t)
        return out
    def title_by_id(self, series_id, kind="tv"):
        x = (self._get(f"/series/{series_id}") or {}).get("data")
        return Title("tv", x.get("name") or "", str(x.get("year") or ""), ids={"tvdb": series_id}) if x else None
    def by_number(self, kind, ids):
        return self.title_by_id(ids["tvdb"]) if kind == "tv" and ids.get("tvdb") else None
    def episode_list(self, t):
        return self.get_episodes(t.ids["tvdb"]) if t.ids.get("tvdb") else None
    def search_series(self, title, year=None):
        d = self._get("/search", query=title, type="series")
        items = (d or {}).get("data") or []
        if not items:
            return None
        def score(x):
            s = _title_score(title, x.get("name") or "")
            return s + (5 if year and str(x.get("year")) == str(year) else 0)
        best = max(items, key=score)
        sid = best.get("tvdb_id") or str(best.get("id", "")).replace("series-", "")
        return int(sid) if str(sid).isdigit() else None

    def get_episodes(self, series_id, season_type="default"):
        """[{"id", "season", "number", "absolute", "title"}] in that order (all pages)."""
        out, page = [], 0
        while page < 20:
            d = self._get(f"/series/{series_id}/episodes/{season_type}", page=page)
            eps = ((d or {}).get("data") or {}).get("episodes") or []
            for e in eps:
                if e.get("seasonNumber") is None or e.get("number") is None:
                    continue
                out.append({"id": e.get("id"), "season": int(e["seasonNumber"]), "number": int(e["number"]),
                            "absolute": e.get("absoluteNumber"), "title": e.get("name") or "", "date": e.get("aired") or ""})
            if not eps or not ((d or {}).get("links") or {}).get("next"):
                break
            page += 1
        return out

    def order(self, series_id, season, episodes, order):
        """(season, episodes) in the order for aired numbers, or None."""
        aired = {(e["season"], e["number"]): e for e in self.get_episodes(series_id, "default")}
        wanted = [aired.get((season, n)) for n in episodes]
        if not all(wanted) or (order == "absolute" and not season):        # (specials aren't counted)
            return None
        if order == "absolute":
            numbers = [e.get("absolute") for e in wanted]
            if all(isinstance(n, int) and n > 0 for n in numbers):
                return 1, numbers
        for season_type in self.ORDERS.get(order, ()):
            listed = {e["id"]: (e["season"], e["number"]) for e in self.get_episodes(series_id, season_type)}
            mapped = [listed.get(e["id"]) for e in wanted]
            if all(mapped) and len({s for s, _ in mapped}) == 1:
                if order == "absolute":
                    return (1, [n for _, n in mapped]) if mapped[0][0] else None
                return mapped[0][0], [n for _, n in mapped]
        return None


def tvdb_from_config(cfg):
    """The TheTVDB client the settings (or the release's built-in key) allow, or None."""
    key = unprotect(cfg.get("tvdb_api_key") or "").strip() or TVDB_APP_KEY
    return TVDBClient(key, unprotect(cfg.get("tvdb_pin") or "")) if key else None


def opensubtitles_from_config(cfg):
    """The OpenSubtitles client, with the user's own key or the release's built-in one."""
    key = (cfg.get("opensubtitles_api_key") or "").strip() or OPENSUBTITLES_APP_KEY
    return OpenSubtitlesClient(key, cfg.get("opensubtitles_username", ""),
                               unprotect(cfg.get("opensubtitles_password", "")), APP_VERSION)


def own_subtitle_account(cfg):
    """True when subtitle downloads count towards the user's own OpenSubtitles
    account (or API key): then they cost PathRenamer nothing and need no Pro."""
    return bool((cfg.get("opensubtitles_username") and cfg.get("opensubtitles_password"))
                or (cfg.get("opensubtitles_api_key") or "").strip())


def automatic_subtitles(cfg, lic):
    """Download missing subtitles after renaming? Free with an account of one's own, else Pro."""
    return bool(cfg.get("subs_auto")) and (own_subtitle_account(cfg) or lic.allows("subs_auto"))


def fingerprints_from_config(cfg):
    """The client that knows files by their fingerprint, or None (turned off, or no key)."""
    client = opensubtitles_from_config(cfg) if cfg.get("use_fingerprint", True) else None
    return client if client and client.api_key else None


# ═══════════════════════════════════════════════════════════════════
#  API: ANIDB
# ═══════════════════════════════════════════════════════════════════
CACHE_DIR = _APP_DIR / "cache"
TITLES_CACHE = CACHE_DIR / "anidb_titles.xml.gz"
SEASONS_CACHE = CACHE_DIR / "anime_seasons.xml.gz"
ANIME_LISTS = "https://raw.githubusercontent.com/Anime-Lists/anime-lists/master/anime-list.xml"


def _weekly(path, url, **headers):
    """A list that is downloaded once a week: its XML, or None."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not path.exists() or time.time() - path.stat().st_mtime > 86400 * 7:
        try:
            r = requests.get(url, headers=headers, timeout=15)
            r.raise_for_status()
            ET.fromstring(gzip.decompress(r.content) if r.content[:2] == b"\x1f\x8b" else r.content)
            path.write_bytes(r.content if r.content[:2] == b"\x1f\x8b" else gzip.compress(r.content))
        except Exception as e:                    # an older copy still helps
            log.warning(f"{path.name} couldn't be downloaded: {e!r}")
    try:
        with gzip.open(path, "rb") as f:
            return ET.parse(f).getroot()
    except Exception as e:
        log.warning(f"{path.name} can't be read: {e!r}")
        return None


def _anime_seasons(root):
    """{AniDB id: ({database: id}, Part)}, from the list the Anime-Lists
    project keeps: which TheTVDB show and season every AniDB title is."""
    out = {}
    for a in root.findall("anime") if root is not None else []:
        tvdb, season = a.get("tvdbid") or "", a.get("defaulttvdbseason") or ""
        ids = {"tvdb": int(tvdb)} if tvdb.isdigit() else {}
        if (a.get("imdbid") or "").startswith("tt") and "," not in a.get("imdbid"):
            ids["imdb"] = a.get("imdbid")
        ranges = [tuple(int(m.get(k) or 0) for k in ("tvdbseason", "start", "end", "offset"))
                  for m in a.iterfind("mapping-list/mapping")
                  if m.get("anidbseason") == "1" and m.get("tvdbseason") and m.get("start") and m.get("end")]
        if (a.get("anidbid") or "").isdigit() and ids:
            out[int(a.get("anidbid"))] = (ids, Part(int(season) if season.isdigit() else None,
                                                    int(a.get("episodeoffset") or 0), ranges))
    return out

def _bare(text):
    return re.sub(r"[\W_]+", "", (text or "").casefold())


class AniDBClient:
    """AniDB's list of every anime's names in every language, downloaded once
    a week, and which show and season each of them is."""
    name = "anidb"
    kinds = ("tv",)
    last_resort = True               # asked for shows only when the others know nothing
    def __init__(self):
        self._names, self._ids, self._episodes = {}, {}, {}       # id -> names; bare name -> ids
        self._seasons = None                                      # id -> (ids elsewhere, Part)
        self._until = 0.0                                         # when the lists are read again
    def _ensure(self):
        """Reads the lists, and again every day: PathRenamer can run for weeks."""
        if time.time() < self._until: return
        root = _weekly(TITLES_CACHE, "https://anidb.net/api/anime-titles.xml.gz",
                       **{"User-Agent": f"Mozilla/5.0 PathRenamer/{APP_VERSION}"})
        self._until = time.time() + (86400 if root is not None else 3600)
        if root is None: return
        all_names, all_ids = {}, {}
        LANG = "{http://www.w3.org/XML/1998/namespace}lang"
        for anime in root.findall("anime"):
            try: aid = int(anime.get("aid", "0"))
            except ValueError: continue
            def order(t):                    # the official English name, then the main one
                return (not (t.get(LANG) == "en" and t.get("type") == "official"), t.get("type") != "main",
                        t.get(LANG) != "en")
            titles = [t for t in sorted(anime.findall("title"), key=order) if t.text and t.get("type") != "short"]
            all_names[aid] = list(dict.fromkeys(t.text.strip() for t in titles))
            for n in all_names[aid]:
                all_ids.setdefault(_bare(n), []).append(aid)
        self._names, self._ids, self._episodes, self._seasons = all_names, all_ids, {}, None
    def _find(self, text):
        """Ids of the anime with this name (or nearly: a typo)."""
        self._ensure()
        want = _bare(text)
        if len(want) < 3 or not self._ids:
            return []
        if want in self._ids:
            return self._ids[want]
        from rapidfuzz import process
        near = process.extractOne(want, self._ids.keys(), scorer=fuzz.ratio, score_cutoff=90) if len(want) > 6 else None
        return self._ids[near[0]] if near else []
    def other_names(self, text):
        return [n for aid in self._find(text)[:2] for n in self._names[aid] if n != text and n.isascii()][:4]
    def aliases(self, t):
        return [n for aid in self._ids.get(_bare(t.name), [])[:2] for n in self._names[aid]]
    def titles(self, kind, text):
        found = [self.title_by_id(aid, kind) for aid in self._find(text)[:5]]
        # (a title without any id elsewhere: nothing says whether it is a movie)
        return [t for t in found if (t.ids.get("imdb") if kind == "movie" else t.ids.get("tvdb") or not t.ids.get("imdb"))]
    def title_by_id(self, aid, kind="tv"):
        self._ensure()
        names = self._names.get(int(aid))
        if not names:
            return None
        return Title(kind, names[0], names=names[1:], anime=True, ids={"anidb": int(aid), **self._elsewhere(aid)[0]})
    def _elsewhere(self, aid):
        """({database: id}, Part): what this title is in other databases."""
        if self._seasons is None:
            self._seasons = _anime_seasons(_weekly(SEASONS_CACHE, ANIME_LISTS))
        return self._seasons.get(int(aid), ({}, None))
    def part(self, text, t):
        """Which part of the show t this name stands for: "Chihayafuru 3" is
        season 3 of Chihayafuru."""
        for aid in self._find(text) if t.ids.get("tvdb") else []:
            ids, part = self._elsewhere(aid)
            if ids.get("tvdb") == t.ids["tvdb"] and part.season != 0:
                return part
    def episode_list(self, t):
        aid = t.ids.get("anidb")
        if not aid:
            return None
        if aid not in self._episodes:
            LANG, out = "{http://www.w3.org/XML/1998/namespace}lang", []
            r = requests.get("http://api.anidb.net:9001/httpapi",
                params={"request":"anime","client":"pathrenamer","clientver":1,"protover":1,"aid":aid},
                headers={"User-Agent":f"Mozilla/5.0 PathRenamer/{APP_VERSION}"}, timeout=15)
            for ep in ET.fromstring(r.text).iterfind("episodes/episode"):
                epno = ep.find("epno")
                if epno is None or epno.get("type", "1") != "1" or not (epno.text or "").isdigit(): continue
                names = sorted(ep.findall("title"), key=lambda x: x.get(LANG) != "en")
                out.append({"season": 1, "number": int(epno.text), "title": (names[0].text or "") if names else "",
                            "date": ep.findtext("airdate") or ""})
            self._episodes[aid] = out
        return self._episodes[aid]

# ═══════════════════════════════════════════════════════════════════
#  EXTRAS (featurettes, trailers, deleted scenes, ...)
# ═══════════════════════════════════════════════════════════════════
# Folder names in releases -> the folder Plex, Jellyfin and Emby read extras from
EXTRA_FOLDERS = {
    "featurettes": "Featurettes", "featurette": "Featurettes", "making of": "Featurettes",
    "behind the scenes": "Behind The Scenes", "behindthescenes": "Behind The Scenes", "bts": "Behind The Scenes",
    "deleted scenes": "Deleted Scenes", "deleted": "Deleted Scenes",
    "interviews": "Interviews", "interview": "Interviews",
    "scenes": "Scenes", "shorts": "Shorts",
    "trailers": "Trailers", "trailer": "Trailers", "teasers": "Trailers",
    "extras": "Other", "extra": "Other", "bonus": "Other", "bonus features": "Other",
    "special features": "Other", "other": "Other",
}
# What a file name says it is (checked inside an extras folder, and for a
# file lying next to its movie)
_EXTRA_NAME = [
    (re.compile(r"(?i)(?:^|[\s._\-\[(])featurettes?(?:$|[\s._\-\])])"), "Featurettes"),
    (re.compile(r"(?i)(?:^|[\s._\-\[(])(?:behind[\s._-]the[\s._-]scenes|making[\s._-]of)(?:$|[\s._\-\])])"), "Behind The Scenes"),
    (re.compile(r"(?i)(?:^|[\s._\-\[(])deleted[\s._-]scenes?(?:$|[\s._\-\])])"), "Deleted Scenes"),
    (re.compile(r"(?i)(?:^|[\s._\-\[(])(?:gag[\s._-]reel|bloopers)(?:$|[\s._\-\])])"), "Featurettes"),
]
_EXTRA_LOOSE_NAME = [               # only inside an extras folder: also common words in titles
    (re.compile(r"(?i)\binterviews?\b"), "Interviews"),
    (re.compile(r"(?i)\b(?:trailers?|teasers?)\b"), "Trailers"),
]
# Plex's own suffixes: "Dune (2021)-trailer.mkv"
_EXTRA_SUFFIX = re.compile(r"(?i)-(behindthescenes|deleted|featurette|interview|scene|short|trailer|other)$")
_SUFFIX_FOLDERS = {"behindthescenes": "Behind The Scenes", "deleted": "Deleted Scenes", "featurette": "Featurettes",
                   "interview": "Interviews", "scene": "Scenes", "short": "Shorts", "trailer": "Trailers",
                   "other": "Other"}


def _extras_folder(path: Path):
    """(the extras folder's Plex name, the release folder holding it) when the
    file lies in an extras folder (at most two levels down), else (None, None).
    "Extras/Season 1/Extras S01E01.mkv" is a show with that name."""
    for parent in list(Path(path).parents)[:2]:
        name = re.sub(r"[\s._-]+", " ", parent.name).strip().lower()
        kind = EXTRA_FOLDERS.get(name)
        if kind:
            tag = _episode_tag(Path(path).stem)
            return (None, None) if tag and _same_show(tag[0], name.replace(" ", "")) else (kind, parent.parent)
    return None, None


def extra_kind(path: Path):
    """(Plex extras folder, the folder its movie or show is in) for an extra,
    or (None, None). In an extras folder the name can make it more precise
    ("Extras/Deleted Scene 1.mkv" -> Deleted Scenes). Next to the movie, only
    an unmistakable name counts ("Dune.2021.Featurette.Spice.mkv",
    "Dune (2021)-trailer.mkv"); match_files still checks the movie is there."""
    path = Path(path)
    stem = path.stem
    kind, release = _extras_folder(path)
    for rx, named in _EXTRA_NAME:
        if rx.search(stem):
            return (named if kind in (None, "Other", named) else kind), (release or path.parent)
    m = _EXTRA_SUFFIX.search(stem)
    if m:
        return _SUFFIX_FOLDERS[m.group(1).lower()], (release or path.parent)
    if kind == "Other":
        for rx, named in _EXTRA_LOOSE_NAME:
            if rx.search(stem):
                return named, release
    return kind, release


_RELEASE_TAG = re.compile(
    r"(?i)^(?:\d{3,4}[pi]|4k|uhd|hdr\d*|dv|dovi|sdr|web(?:-?dl|rip)?|amzn|nf|dsnp|hmax|atvp|bluray|blu-ray|bdrip|brrip|"
    r"dvdrip|dvd|hdtv|hdrip|remux|x26[45]|h26[45]|h|264|265|hevc|avc|xvid|divx|aac\d*|ac3|eac3|dts(?:-?hd)?|"
    r"ddp?\d*|atmos|truehd|flac|10bit|8bit|proper|repack|internal|multi|subbed|dubbed)$")
_EXTRA_WORDS = re.compile(r"(?i)^(?:featurettes?|extras?|bonus|trailers?|teasers?|interviews?|"
                          r"behindthescenes|deleted|scenes?|shorts?|other)$")


_EXTRA_SINGULAR = {"Featurettes": "Featurette", "Behind The Scenes": "Behind the Scenes",
                   "Deleted Scenes": "Deleted Scene", "Interviews": "Interview", "Scenes": "Scene",
                   "Shorts": "Short", "Trailers": "Trailer", "Other": "Extra"}


def extra_name(path: Path, owner_title="", owner_year="", kind=None):
    """A readable name for an extra, as Plex shows it: release tags and the
    movie's own title and year are taken off, and a leading "Featurette -"
    after them. "Dune.2021.Featurette.The.Spice.Must.Flow.1080p.BluRay.x264-GRP"
    -> "The Spice Must Flow"; "Deleted Scene 1" stays as it is."""
    stem = _EXTRA_SUFFIX.sub("", Path(path).stem)
    stem = re.sub(r"-[A-Za-z0-9]{2,12}$", "", stem) if re.search(r"[._]", stem) else stem   # -GROUP
    words = [w for w in re.split(r"[\s._]+", stem) if w]
    for i, w in enumerate(words):                  # tags start where the useful name ends
        if _RELEASE_TAG.match(w.strip("[]()")):
            words = words[:i]
            break
    owner = [w.lower() for w in re.split(r"[^\w']+", owner_title or "") if w]
    lowered = [w.lower().strip("()[]-,:") for w in words]
    cut = bool(owner) and lowered[:len(owner)] == owner
    if cut:
        words = words[len(owner):]
    while words and (words[0].strip("()[]") == str(owner_year) or words[0] in ("-", "–")):
        words, cut = words[1:], True
    # "Featurette - The Making of Arrakis" or "<title> Featurette The ...": the word is a label
    if len(words) > 1 and _EXTRA_WORDS.match(words[0].strip("-:")) and (cut or words[1] in ("-", "–", ":")
                                                                       or words[0].endswith((":", "-"))):
        words = words[1:]
        while words and words[0] in ("-", "–", ":"):
            words = words[1:]
    name = sanitize(" ".join(words).strip(" -:")) if words else ""
    if not name or name.lower() == str(owner_year):
        name = _EXTRA_SINGULAR.get(kind or "", "") or sanitize(Path(path).stem)
    return name


# ═══════════════════════════════════════════════════════════════════
#  MATCH ENGINE
# ═══════════════════════════════════════════════════════════════════
@dataclass(eq=False)
class Candidate:
    source: Path
    dest_rel: str
    media_type: str
    confidence: float
    conflict: bool = False
    error: str = ""
    subtitles: List[Tuple[Path, str]] = field(default_factory=list)
    video_codec: str = ""
    audio_codec: str = ""
    audio_channels: str = ""
    media_source: str = ""
    resolution: str = ""
    # What the name was built from, so one row can be fixed by hand
    title: str = ""                       # show or movie title used
    year: str = ""                        # its year, when known
    season: Optional[int] = None
    episodes: List[int] = field(default_factory=list)
    manual: bool = False                  # new name typed by the user
    reason: str = ""                      # why this match, in a few words
    group: str = ""                       # the same for every file of one show (or movie)
    others: List[dict] = field(default_factory=list)     # the next best matches, for a quick fix
    extra: str = ""                       # an extra: its Plex folder ("Featurettes", "Trailers", ...)

def derive_title_for(path: Path, media_type: str = "tv") -> str:
    """Best-guess show/movie title for a file.

    The file name wins when it carries the show/movie name itself; the folder
    (or the show folder above a "Season N" folder) is used when the file name
    has no title, only an episode title or a scene short name, or when both
    agree. See parser.analyse_path."""
    return analyse_path(path, media_type).title or "Unknown"


CHOICES_FILE = _APP_DIR / "choices.json"

def _number_text(ids):
    """"|tvdb73244": the number in a name, to tell it from the same name with another one."""
    return next((f"|{db}{ids[db]}" for db in ("tvdb", "imdb", "tmdb", "tvmaze", "anidb") if (ids or {}).get(db)), "")


class Choices:
    """The shows and movies the user picked, by the name in the files (and the
    database number in it), so the same name is matched the same way next time."""
    def __init__(self, path=None):
        self.path = Path(path or CHOICES_FILE)
        self._all = self._read()
    def _read(self):
        try:
            kept = json.loads(self.path.read_text("utf-8"))
            return kept if isinstance(kept, dict) else {}
        except (OSError, ValueError):
            return {}
    @staticmethod
    def _key(kind, title, year, ids):
        return f"{'movie' if kind == 'movie' else 'tv'}|{title_key(title)}|{year or ''}{_number_text(ids)}"
    def get(self, kind, title, year, ids=None):
        found = self._all.get(self._key(kind, title, year, ids)) if title or ids else None
        return (found["title"], (found["source"], found["id"])) if isinstance(found, dict) and found.get("id") else None
    def remember(self, kind, title, year, chosen_title, chosen_id, ids=None):
        if not (title or ids) or not chosen_id or not chosen_id[1]:
            return
        key = self._key(kind, title, year, ids)
        self._all = self._read() or self._all        # (another window or the watch folder may have added some)
        self._all.pop(key, None)
        self._all[key] = {"title": chosen_title, "source": chosen_id[0], "id": chosen_id[1]}
        self._all = dict(list(self._all.items())[-2000:])
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._all, ensure_ascii=False, indent=1), "utf-8")
        except OSError as e:
            log.warning(f"Couldn't remember the choice: {e}")


SURE = 0.85                  # at least this likely: "Ready"
FINGERPRINT = 0.8            # a file known only by its fingerprint is always "Check": uploads can be mislabeled


class MatchEngine:
    def __init__(self, cfg, tvmaze=None, anidb=None, tmdb=None, cinemeta=None, tvdb=None, choices=None,
                 fingerprints=None):
        self.cfg = cfg; self.tvmaze = tvmaze; self.anidb = anidb
        self.tmdb = tmdb; self.cinemeta = cinemeta
        self.tvdb = tvdb if tvdb is not None else tvdb_from_config(cfg)
        self.choices = choices if choices is not None else Choices()
        # The first one that knows a title names it: TMDB (when the user has a
        # key) for movies, TVMaze for shows
        self.sources = [c for c in (tvmaze, tmdb, cinemeta, self.tvdb, anidb) if c is not None]
        self.matcher = Matcher(self.sources)
        self._guesses, self._groups, self._results, self._info = {}, {}, {}, {}
        self.fingerprints = fingerprints             # an OpenSubtitlesClient, or None
        self._known_files, self._known_titles = {}, {}

    # ── files of the same show together ──
    def guess(self, path, media_type):
        """What the file's name and folders say (a copy: callers change it)."""
        key = (str(path), media_type)
        if key not in self._guesses:
            self._guesses[key] = analyse_path(path, media_type)
        return dataclasses.replace(self._guesses[key], episodes=list(self._guesses[key].episodes))

    def media_info(self, path):
        if path not in self._info:
            self._info[path] = read_media_info(path) if (self.cfg.get("read_media_info", True)
                                                         and path.suffix.lower() in VIDEO_EXT) else None
        return self._info[path]

    def group_key(self, path, media_type):
        """The same text for every file of one show (or movie)."""
        g = self.guess(path, media_type)
        bare, country = split_country(g.title)
        return f"{title_key(bare) or g.title}|{g.year or ''}|{country or ''}{_number_text(g.ids)}"

    def plan(self, files, media_type):
        """Files of the same show (or movie) are matched together: ten
        episodes say more about which show it is than one."""
        groups = {}
        for f in files:
            groups.setdefault(self.group_key(f, media_type), []).append(f)
        for group in groups.values():
            for f in group:
                self._groups[(str(f), media_type)] = group
        return list(groups.values())

    def _clue(self, path, guess):
        return FileClue(guess.season, list(guess.episodes), guess.date, guess,
                        self.cfg.get("episode_match") == "title")

    def _about(self, path, media_type, guess, title):
        """Clues about one file of a show that is known already."""
        return Clues(media_type, [title], files=[self._clue(path, guess)],
                     runs_on=self.cfg.get("episode_tv") == "absolute")

    def clues(self, group, media_type):
        """Everything the names of these files (all of one show or movie) say about it."""
        guesses = [self.guess(f, media_type) for f in group]
        names = [t for t, _ in Counter(t for g in guesses for t in g.titles or [g.title] if t).most_common()]
        first = guesses[0].titles or [guesses[0].title]
        clues = Clues(media_type, list(dict.fromkeys([*first, *names]))[:4], guesses[0].year,
                      [self._clue(f, g) for f, g in zip(group, guesses)],
                      release=any(set(g.raw or {}) & {"screen_size", "source", "video_codec", "audio_codec",
                                                      "release_group", "edition"} for g in guesses),
                      ids={db: n for g in reversed(guesses) for db, n in g.ids.items()},
                      runs_on=self.cfg.get("episode_tv") == "absolute")
        for f, c in list(zip(group, clues.files))[:3]:
            c.minutes = getattr(self.media_info(f), "minutes", 0) or 0
        return clues

    def result(self, path, media_type):
        """(matching.Result, this file's place in its group)."""
        group = self._groups.get((str(path), media_type)) or [path]
        key = (media_type, tuple(map(str, group)))
        if key not in self._results:
            r = self._results[key] = self.matcher.match(self.clues(group, media_type))
            for x in r.ranked[:3]:
                log.debug(f"  {x.title.name} ({x.title.year}): {x.chance:.0%}, "
                          + ", ".join(f"{t} {w:+.1f}" for w, t in x.why))
        return self._results[key], group.index(path) if path in group else 0

    # ── files whose name says nothing ──
    def known_file(self, path):
        """What OpenSubtitles knows this exact file as (opensubs.KnownFile), or None."""
        key = str(path)
        if key not in self._known_files:
            self._known_files[key] = None
            if self.fingerprints and path.suffix.lower() in VIDEO_EXT and not extra_kind(path)[0]:
                try:
                    self._known_files[key] = self.fingerprints.identify(path)
                except OSError as e:
                    log.debug(f"{path.name} has no fingerprint: {e!r}")
                except Exception as e:      # (no network, a bad key) the others would fail too: not again in this preview
                    log.warning(f"Files can't be looked up by their fingerprint: {e}")
                    self.fingerprints = None
        return self._known_files[key]

    def by_fingerprint(self, path, media_type):
        """(Scored, reason) for the movie or episode this exact file is known
        as, or None when nobody knows it or its length says otherwise."""
        known = self.known_file(path)
        if known is None or known.is_episode == (media_type == "movie"):
            return None
        key = (known.is_episode, known.ids.get("imdb") or known.title)
        if key not in self._known_titles:
            found = (self._title((src, known.ids.get(k)), media_type) for src, k in (("tmdb", "tmdb"), ("cinemeta", "imdb")))
            t = next((t for t in found if t), None) or Title("tv" if known.is_episode else "movie", known.title,
                                                             str(known.year or ""))
            t.ids = {**known.ids, **t.ids}
            self._known_titles[key] = t
        s = Scored(self._known_titles[key], chance=FINGERPRINT * known.uploads / known.of)
        clue = FileClue(minutes=getattr(self.media_info(path), "minutes", 0) or 0)
        clues = Clues(media_type, [s.title.name], files=[clue])
        reason = (f"Found by the file's fingerprint: {known.uploads} subtitle{'s' * (known.uploads > 1)} on "
                  f"OpenSubtitles {'were' if known.uploads > 1 else 'was'} made for this exact file")
        if known.is_episode:
            named = self.guess(path, media_type)
            clue.season, clue.episodes = known.season, self._with_known(named, known)
            clue.guess = MediaGuess(s.title.name, season=clue.season, episodes=clue.episodes)
            s.files = self.matcher.find_files(clues, s.title)
            if named.episodes and (known.episode not in named.episodes or named.season not in (None, known.season)):
                s.chance *= 0.6
                reason += ", though the name has another episode number"
        self.matcher.runtime(clues, s)
        if s.score < 0:
            log.info(f"{path.name}: its fingerprint says {s.title.name}, but its length doesn't fit")
            return None
        return (s, reason + (", and its length fits" if s.score > 0 else "")) if s.chance >= LOOSE else None

    @staticmethod
    def _with_known(named, known):
        """The file's episodes: subtitles for "S01E01E02" are often listed as episode 1 only."""
        return named.episodes if known.episode in named.episodes else [known.episode]

    def _nothing_found(self, path, media_type):
        """Does the name (and its folders) lead nowhere?"""
        guess = self.guess(path, media_type)
        if not guess.title and not guess.ids:
            return True
        best = self.result(path, media_type)[0].best
        return best is None or best.chance < LOOSE

    def _kinds_by_fingerprint(self, group, kind):
        """{path: media type} for files whose names lead nowhere."""
        videos = {}
        for f in group:
            known = self.known_file(f)
            if known:
                found = self.by_fingerprint(f, "tv") if known.is_episode else None
                videos[f] = "movie" if not known.is_episode else "anime" if found and self._is_anime(found[0].title) else "tv"
        # (a subtitle goes with its video)
        return {f: videos.get(f) or next((k for v, k in videos.items() if f.suffix.lower() in SUB_EXT
                                          and f.parent == v.parent and f.stem.startswith(v.stem)), kind)
                for f in group}

    def _is_anime(self, title):
        """(Without an anime folder, anime goes to the TV shows.)"""
        return title.anime and not (self.cfg.get("root_tv") and not self.cfg.get("root_anime"))

    def _title(self, chosen, media_type, name=""):
        """The Title for a chosen (database, id), or None."""
        src, sid = self._split_selected_id(chosen)
        client = next((c for c in self.sources if c.name == src), None)
        kind = "movie" if media_type == "movie" else "tv"
        t = client.title_by_id(sid, kind) if client is not None and sid else None
        if t is None and name:
            t = Title(kind, name, ids={"imdb" if src == "cinemeta" else src: sid} if sid else {})
        return t


    def sort_types(self, files, chosen="auto"):
        """{media type: files}. In Auto, the show itself says whether it is
        anime, and a name without episode numbers ("Breaking Bad -
        Ozymandias") may still be a show's episode."""
        kinds = {}
        for f in files:
            kinds.setdefault(detect_media_type(f, chosen), []).append(f)
        if chosen != "auto" or not self.matcher.sources:
            return kinds
        out = {}
        for kind in ("tv", "movie"):
            for group in self.plan(kinds.get(kind, []), kind):
                real = self._tv_or_movie(group, kind)
                if real == "tv":
                    best = self.result(group[0], "tv")[0].best
                    if best and best.chance >= 0.5 and self._is_anime(best.title):
                        real = "anime"
                if self.fingerprints and real != "anime" and self._nothing_found(group[0], real):
                    for f, k in self._kinds_by_fingerprint(group, real).items():
                        out.setdefault(k, []).append(f)
                else:
                    out.setdefault(real, []).extend(group)
        order = {str(f): i for i, f in enumerate(files)}
        return {k: sorted(v, key=lambda f: order[str(f)]) for k, v in out.items()}

    def _tv_or_movie(self, group, kind):
        """The name alone can mislead: "Toradora! (2008) - 01" looks like a
        movie, "Apollo 13" like an episode. When it doesn't say clearly, the
        better match of the two decides."""
        first = group[0]
        name = self.guess(first, "tv")
        if name.date or (name.season is not None and name.episodes) or extra_kind(first)[0]:
            return kind
        if kind == "tv":
            if name.episodes and self._chance(first, "tv") >= 0.5:
                return kind
        elif not name.episodes and self._chance(first, "movie") >= SURE:
            return kind
        tv, movie = self._chance(first, "tv", group), self._chance(first, "movie", group)
        self.plan(group, kind)
        if name.episodes:
            return "tv" if tv > movie else "movie" if movie > tv else kind
        return "tv" if tv >= SURE > movie else "movie"            # an episode found by its title

    def _chance(self, path, kind, group=None):
        if group:
            self.plan(group, kind)
        r, place = self.result(path, kind)
        if not r.best or kind == "movie":
            return r.best.chance if r.best else 0
        episode = (r.best.files or [None])[place] if r.best.files else None
        return r.best.chance * episode.certain if episode else 0

    def match(self, path, media_type):
        return self.match_with_override(path, media_type)

    def _transform_subtitle_dest(self, cand, is_subtitle, output_counts=None):
        """For a subtitle file matched on its own (no video picked), turn the
        video-style destination into a Plex subtitle name next to where the
        video goes: "Show S01E01 - Title.eng.forced.srt".

        output_counts: {destination folder: set of names used}, shared across
        a scan so two subtitles never get the same name.
        """
        if not is_subtitle or cand.error:
            return cand
        src = cand.source
        lang, flags = detect_subtitle_language(src)
        dest_path = Path(cand.dest_rel)          # built as if the subtitle were the video
        taken = set() if output_counts is None else output_counts.setdefault(
            str(dest_path.parent).lower(), set())
        name = unique_subtitle_filename(dest_path.stem, lang, src.suffix.lower(), flags, taken)
        cand.dest_rel = str(dest_path.parent / name).replace("\\", "/")
        return cand

    def search_all_matches(self, path, media_type):
        """Matches for a file and its group, best first; one the user picked
        for this name before comes before all others."""
        try:
            r, _ = self.result(path, media_type)
            out = self._best_matches(r)
            by_file = self.by_fingerprint(path, media_type) if self._nothing_found(path, media_type) else None
            if by_file:
                out = self._first(by_file, out)
            guess = self.guess(path, media_type)
            known = self.choices.get(media_type, guess.title, guess.year, guess.ids)
            if known:
                same = [m for m in out if (m["src"], str(m["id"])) == (known[1][0], str(known[1][1]))]
                t = None if same else self._title(known[1], media_type, known[0])
                first = same[0] if same else self._for_chooser(Scored(t, chance=1.0)) if t and t.selected_id else None
                if first:
                    out = [dict(first, reason="You chose this before")] + [m for m in out if m is not first]
            return out
        except Exception as e:
            log.exception(f"search_all_matches failed for {path.name}: {e}")
            return []

    def _best_matches(self, r, limit=10):
        return [self._for_chooser(x, r.reason() if i == 0 else "") for i, x in enumerate(r.ranked[:limit])
                if x.title.selected_id]

    def _first(self, by_file, matches):
        """The matches for the chooser, the one found by the file's fingerprint first."""
        first = self._for_chooser(*by_file)
        return [first] + [m for m in matches if (m["src"], m["id"]) != (first["src"], first["id"])]

    def _looked_up(self, path, media_type):
        """What was found for this file before the user chose, if anything."""
        group = self._groups.get((str(path), media_type)) or [path]
        r = self._results.get((media_type, tuple(map(str, group))))
        return self._best_matches(r, 6) if r else []

    def remember(self, path, media_type, title, chosen_id):
        """The user says what this file's name stands for."""
        guess = self.guess(path, media_type)
        self.choices.remember(media_type, guess.title, guess.year, title, chosen_id, guess.ids)

    def to_ask_about(self, files, media_type):
        """[(name, files)]: one entry per show or movie. Extras go with their
        movie, and subtitles with their video, without a question."""
        videos = [f for f in files if not extra_kind(f)[0]]
        groups = []
        for group in self.plan(videos, media_type):
            if not self.fingerprints or len(group) == 1 or self.guess(group[0], media_type).title_source == "file" \
                    or not self._nothing_found(group[0], media_type):
                groups.append(group)
                continue
            different = {}                 # nameless files share no more than a folder: one question for each title
            for f in group:
                found = self.by_fingerprint(f, media_type)
                different.setdefault(found and id(found[0].title), []).append(f)
            groups += different.values()
        return [(self.guess(g[0], media_type).title or g[0].stem, g) for g in groups]

    @staticmethod
    def _for_chooser(scored, reason=""):
        t = scored.title
        src, sid = t.selected_id or ("", None)
        return {"title": t.name, "show": t.name, "year": t.year, "first_air_date": t.year, "id": sid, "src": src,
                "overview": t.overview, "poster": t.poster, "rating": t.rating, "chance": scored.chance,
                "country": country_name(t.country), "reason": reason}

    def search_title(self, title, media_type, year=None):
        """Shows or movies matching a title, for the match chooser."""
        try:
            r = self.matcher.match(Clues(media_type, [title], year))
            return [self._for_chooser(x) for x in r.ranked[:10] if x.title.selected_id]
        except Exception as e:
            log.exception(f"search_title failed for {title!r}: {e}")
            return []

    @staticmethod
    def _scalar(raw, key, default=""):
        """guessit may return a scalar or a list; always return a scalar."""
        v = raw.get(key, default)
        if isinstance(v, list):
            v = v[0] if v else default
        return v

    def is_episode(self, path, media_type):
        """Is "Show S01E02 - Behind the Scenes" the episode with that title,
        and not a film about it?"""
        if media_type == "movie" or _extras_folder(path)[0] or not _episode_tag(path.stem):
            return False
        r, place = self.result(path, media_type)
        episode = (r.best.files or [None] * (place + 1))[place] if r.best else None
        text = self._clue(path, self.guess(path, media_type)).text(r.best.title.name) if episode else ""
        return any(title_likeness(text, t) >= 90 for t in episode.titles) if text else False

    def match_with_override(self, path, media_type, selected_title=None, selected_id=None,
                            season=None, episodes=None):
        """season / episodes: numbers chosen by the user for this file (Change
        Episode, Number in Order); they replace what the name says."""
        try:
            ext = path.suffix.lower()
            chosen_numbers = bool(episodes)          # numbers picked by hand win over everything
            # Title, year, season, episode(s) / air date from the file name and
            # its folders. The file's own SxxEyy always wins; a folder's only
            # fills in what the file name lacks (e.g. obfuscated file names).
            guess = self.guess(path, media_type)
            if episodes:
                guess.episodes = [int(e) for e in episodes]
                guess.date = None
                if season is not None:
                    guess.season = int(season)
            raw = guess.raw
            title = guess.title
            tvmaze_log.debug(f"TITLE_DETECT: file='{path.name}' -> '{title}' (from {guess.title_source or 'nothing'})")
            video_codec = self._scalar(raw, "video_codec")
            audio_codec = self._scalar(raw, "audio_codec")
            audio_channels = self._scalar(raw, "audio_channels")
            media_source = self._scalar(raw, "source")
            resolution = self._scalar(raw, "screen_size")
            if (ext in VIDEO_EXT and self.cfg.get("read_media_info", True)
                    and not (video_codec and audio_codec and audio_channels and resolution)):
                # What the name doesn't say is read from the file itself
                info = self.media_info(path)
                if info:
                    resolution = resolution or info.resolution
                    video_codec = video_codec or info.video_codec
                    if not audio_codec or audio_codec == info.audio_codec:
                        # channels only when they belong to the codec the name gives
                        audio_codec = audio_codec or info.audio_codec
                        audio_channels = audio_channels or info.audio_channels

            tags = (video_codec, audio_codec, audio_channels, media_source, resolution)
            # A name can also be just a number: "{tvdb-73244}/S01E03.mkv"
            numbered = not title and guess.ids and not self._nothing_found(path, media_type)
            by_file = None if title or selected_title or numbered else self.by_fingerprint(path, media_type)
            if not title and not selected_title and not by_file and not numbered:
                return Candidate(path, path.name, media_type, 0.0,
                                 error="No title found in the file or folder name")

            # Which show or movie: picked by the user now, or before, or the best match
            found, chance, reason, episode, others = None, 0.0, "", None, []
            known = None if selected_title or selected_id else self.choices.get(media_type, title, guess.year, guess.ids)
            if selected_title or selected_id or known:
                chosen_title, chosen_id = known or (selected_title or title, selected_id)
                found, chance = self._title(chosen_id, media_type, chosen_title), 1.0
                others = self._looked_up(path, media_type)
                what = "movie" if media_type == "movie" else "show"
                reason = f"You chose this {what}" + (" before" if known else "")
                if media_type != "movie":
                    episode = self.matcher.find_files(self._about(path, media_type, guess, title), found)[0]
            elif (title or numbered) and self.matcher.covers(media_type):
                r, place = self.result(path, media_type)
                reason, others = r.reason(), self._best_matches(r, 6)
                chance = r.best.chance if r.best else 0.0
                if chance >= LOOSE:
                    found = r.best.title
                    if media_type != "movie":
                        episode = (self.matcher.find_files(self._about(path, media_type, guess, title), found)[0]
                                   if chosen_numbers else (r.best.files or [None] * (place + 1))[place])
                else:
                    by_file = self.by_fingerprint(path, media_type)
            elif title:                    # every database for this is turned off: the name is all there is
                chance = (0.9 if guess.year else 0.6) if media_type == "movie" else 0.5
                reason = f"From the name only: no {'movie ' if media_type == 'movie' else ''}database is turned on"
            if by_file:
                found, chance, reason = by_file[0].title, by_file[0].chance, by_file[1]
                others = self._first(by_file, others)
            elif found and media_type != "movie" and not (episode or guess.episodes or guess.date):
                # The show is known, but the name doesn't say which episode this is
                by_file = self.by_fingerprint(path, media_type)
                if by_file and same_title(by_file[0].title, found):
                    chance = min(chance, by_file[0].chance)
                    reason += "; the episode comes from subtitles made for this exact file"
                else:
                    by_file = None
            if by_file and media_type != "movie":
                if chosen_numbers:
                    episode = self.matcher.find_files(self._about(path, media_type, guess, found.name), found)[0]
                else:
                    known, episode = self.known_file(path), (by_file[0].files or [None])[0]
                    guess.season, guess.episodes, guess.date = known.season, self._with_known(guess, known), None
            if media_type == "movie":
                cand = self._movie(path, found, title, guess, tags, chance, reason, detect_edition(path.stem, raw))
            else:
                cand = self._episode(path, media_type, found, title, guess, tags, chance, reason, episode, chosen_numbers)
            cand.others = others
            return cand
        except Exception as e:
            log.exception(f"match_with_override failed for {path.name}: {e}")
            return Candidate(path, path.name, media_type, 0.0, error=str(e))

    def _in_order(self, show_id, season, episodes, order, show_name="", year=None):
        """(season, episodes) in the chosen episode order for numbers in the
        aired order. TheTVDB first (with a key): its DVD, alternate (streaming)
        and absolute orders. Then TVMaze's alternate lists; absolute counts
        every regular episode from the first, all in season 1. Numbers stay as
        they are when neither has such an order for the show, and for specials."""
        if order not in ("dvd", "streaming", "absolute") or not episodes:
            return season, episodes
        if self.tvdb:
            tvdb_id = None
            if self.tvmaze and show_id:
                tvdb_id = (self.tvmaze.get_show_info(show_id) or {}).get("tvdb")
            if not tvdb_id and show_name:
                tvdb_id = self.tvdb.search_series(show_name, year)
            found = self.tvdb.order(tvdb_id, season, episodes, order) if tvdb_id else None
            if found:
                return found
        if not self.tvmaze or not show_id:
            return season, episodes
        aired = self.tvmaze.get_episodes(show_id)
        by_number = {(e["season"], e["number"]): e for e in aired}
        if order == "absolute":
            regular = sorted((e for e in aired if e["season"] and e["season"] > 0),
                             key=lambda e: (e["season"], e["number"]))
            position = {(e["season"], e["number"]): i + 1 for i, e in enumerate(regular)}
            numbers = [position.get((season, n)) for n in episodes]
            return (1, numbers) if all(numbers) else (season, episodes)
        alternate = self.tvmaze.get_alternate_order(show_id, order)
        if not alternate:
            return season, episodes
        mapped = [alternate.get((by_number.get((season, n)) or {}).get("id")) for n in episodes]
        if not all(mapped) or len({s for s, _ in mapped}) != 1:
            return season, episodes
        return mapped[0][0], [n for _, n in mapped]

    @staticmethod
    def _split_selected_id(selected_id):
        """Selected ids carry their source database as ("tvmaze"|"anidb"|"tmdb", id).
        Bare ids (older callers) are assumed to be TVMaze."""
        if not selected_id:
            return None, None
        if isinstance(selected_id, (tuple, list)) and len(selected_id) == 2:
            return selected_id[0], selected_id[1]
        return "tvmaze", selected_id

    def _episode(self, path, media_type, found, title, guess, tags, chance, reason, episode, by_hand):
        """The Candidate for an episode. found: the matched Title or None;
        episode: which of its episodes (matching.Episode) or None."""
        season, numbers = guess.season if guess.season is not None else 1, guess.episodes
        if episode and episode.season is not None:
            season, numbers = episode.season, episode.numbers
        if not numbers and not guess.date:
            # Better to skip than to invent S01E01 (every such file would collide)
            return Candidate(path, path.name, media_type, 0.0,
                             error="No season/episode number in the name, and no episode title "
                                   "that matches the show's episodes")
        day = guess.date if not (episode and episode.season is not None) else None
        which = day.isoformat() if day else f"S{season:02d}" + "".join(f"E{n:02d}" for n in numbers)
        ep_title = (guess.episode_title if day else "") or (day.isoformat() if day else f"Episode {numbers[0]}")
        if episode:
            ep_title = " & ".join(list(dict.fromkeys(episode.titles))[:3]) or ep_title
            chance *= 1.0 if by_hand else episode.certain
            reason += f"; {episode.note}" if episode.note else ""
        elif found and not by_hand:
            listed = bool(self.matcher.episodes(found))
            chance *= 0.4 if listed else 0.7
            reason = f"{found.name} has no {which}" if listed else f"{reason}; its episodes couldn't be checked"
        show = found.name if found else title
        year = str((found.year if found else "") or guess.year or "")
        setting, template = ("episode_anime", self.cfg.get("format_anime", self.cfg.get("format_tv", ""))) \
            if media_type == "anime" else ("episode_tv", self.cfg.get("format_tv", ""))
        order = self.cfg.get(setting, "aired")
        name_season, name_eps = (season, numbers) if day else \
            self._in_order(found.ids.get("tvmaze") if found else None, season, numbers, order, show, year)
        digits = 2
        if order == "absolute" and found and name_season == 1:     # more than 99 episodes sort well with 001
            digits = max(2, len(str(sum(1 for e in self.matcher.episodes(found) if e["season"]))))
        rel = fmt_tv(show, name_season, name_eps[0] if name_eps else None, ep_title, path.suffix.lower(), template, *tags,
                     ep_title, year, episodes=name_eps, air_date=day, digits=digits)
        return self._candidate(path, rel, media_type, chance, tags, reason, title=show, season=season,
                               episodes=list(numbers), year=year)

    def _movie(self, path, found, title, guess, tags, chance, reason, edition):
        title = found.name if found else title
        year = (found.year if found else "") or guess.year
        rel = fmt_movie(title, year, path.suffix.lower(), self.cfg.get("format_movie", ""), *tags, edition)
        return self._candidate(path, rel, "movie", chance, tags, reason, title=title, year=str(year or ""))

    def _candidate(self, path, rel, media_type, chance, tags, reason, **known):
        c = Candidate(path, rel, media_type, round(chance, 3), reason=reason,
                      **dict(zip(("video_codec", "audio_codec", "audio_channels", "media_source", "resolution"), tags)),
                      **known)
        if path.suffix.lower() not in SUB_EXT:
            self._subs(path, rel, c)
        return c

    def _subs(self, video, video_rel, cand):
        """Add the video's subtitles to cand, each with its Plex name next to
        the renamed video: "Movie (2010).eng.srt", "Movie (2010).spa.forced.srt".
        Two subtitles with the same language and flags are numbered
        ("Movie (2010).2.eng.srt") so neither overwrites the other."""
        if not self.cfg.get("rename_subtitles", True):
            return
        dest = Path(video_rel)
        taken = set()
        for sub in find_subtitle_siblings(video):
            if _same_path(sub, video):
                continue
            lang, flags = detect_subtitle_language(sub, video.stem)
            name = unique_subtitle_filename(dest.stem, lang, sub.suffix.lower(), flags, taken)
            cand.subtitles.append((sub, str(dest.parent / name).replace("\\", "/")))


# ═══════════════════════════════════════════════════════════════════
#  MATCHING A LIST OF FILES (used by the window's worker and the command line)
# ═══════════════════════════════════════════════════════════════════
DUPLICATE_PREFIX = "Same new name as "

def mark_duplicates(cands, dest_root):
    """Flag every candidate whose new path an earlier one already takes
    (e.g. a 720p and a 1080p copy of the same episode); the first keeps it."""
    for c in cands:
        if c.error.startswith(DUPLICATE_PREFIX):
            c.error = ""
    owners = {}
    for c in cands:
        if c.error:
            continue
        key = os.path.normcase(os.path.normpath(str(Path(dest_root or ".") / c.dest_rel)))
        owner = owners.setdefault(key, c)
        if owner is not c:
            c.error = f"{DUPLICATE_PREFIX}{owner.source.name}"


def match_files(files, engine, media_type, dest_root, selected_overrides=None, episode_overrides=None):
    """Match files one by one and yield a Candidate for each (a subtitle that
    goes with a matched video is not yielded on its own). Conflicts with
    existing files and two files taking the same new name are flagged."""
    selected_overrides = selected_overrides or {}       # str(path) -> (title, id)
    episode_overrides = episode_overrides or {}         # str(path) -> (season, [episodes])
    sub_output_counts, dest_owner = {}, {}
    log.info(f"Scan started: {len(files)} file(s), type={media_type}, dest={dest_root}")
    # Extras (featurettes, trailers, ...) go next to their movie or show, after it is matched
    extras = []
    for f in files:
        if f.suffix.lower() in SUB_EXT or str(f) in selected_overrides or str(f) in episode_overrides:
            continue
        kind, release = extra_kind(f)
        if kind and not engine.is_episode(f, media_type):
            extras.append((f, kind, release))
    extra_paths = {os.path.normcase(str(f)) for f, _, _ in extras}
    files = [f for f in files if os.path.normcase(str(f)) not in extra_paths]
    engine.plan([f for f in files if str(f) not in selected_overrides], media_type)
    owners = []                                       # (release folder, candidate) of matched videos
    # Videos first: their subtitles are renamed with them, so a subtitle
    # file that was also added to the list on its own is not done twice.
    ordered = ([f for f in files if f.suffix.lower() not in SUB_EXT] +
               [f for f in files if f.suffix.lower() in SUB_EXT])
    claimed = set()      # subtitles already renamed together with a video
    for f in ordered:
        try:
            log.debug(f"Matching: {f.name}")
            if f.suffix.lower() in SUB_EXT and os.path.normcase(str(f)) in claimed:
                log.debug("  -> renamed with its video")
                continue
            if not f.exists():
                yield Candidate(f, f.name, media_type, 0.0,
                                error="Source file no longer exists (already renamed or removed)")
                continue
            key = str(f)
            selected_title, selected_id = selected_overrides.get(key, (None, None))
            season, episodes = episode_overrides.get(key, (None, None))
            cand = engine.match_with_override(f, media_type, selected_title, selected_id,
                                              season=season, episodes=episodes)
            cand.group = engine.group_key(f, media_type)
            # Subtitle files picked directly: give them Plex subtitle names
            if f.suffix.lower() in SUB_EXT:
                cand = engine._transform_subtitle_dest(cand, True, sub_output_counts)
            log.debug(f"  -> dest_rel={cand.dest_rel}  conf={cand.confidence:.2f}  err={cand.error!r}")
            dest = Path(dest_root) / cand.dest_rel
            if dest.exists() and not _same_path(dest, f):
                cand.conflict = True
                log.warning(f"  CONFLICT: {dest}")
            if not cand.error:
                # e.g. a 720p and a 1080p copy of the same episode: only the
                # first one can take the name, so flag the others now
                dkey = os.path.normcase(os.path.normpath(str(dest)))
                owner = dest_owner.setdefault(dkey, f)
                if not _same_path(owner, f):
                    cand.error = f"{DUPLICATE_PREFIX}{owner.name}"
                    log.warning(f"  DUPLICATE: {f.name} and {owner.name} -> {dest}")
                else:
                    claimed.update(os.path.normcase(str(s)) for s, _ in cand.subtitles)
            if not cand.error and f.suffix.lower() not in SUB_EXT:
                owners.append((f.parent, cand))
            yield cand
        except Exception as e:
            log.exception(f"Error matching {f.name}: {e}")
            yield Candidate(f, f.name, media_type, 0.0, error=str(e))
    yield from _place_extras(extras, owners, engine, media_type, dest_root, dest_owner)
    log.info("Scan finished.")


def _place_extras(extras, owners, engine, media_type, dest_root, dest_owner):
    """Candidates for extras: "Dune (2021)/Featurettes/The Spice Must Flow.mkv"
    next to the movie matched from the same release folder; for TV, in the
    show's folder. An extra whose movie isn't in the list waits with a note;
    a name that only looked like an extra is matched like any other file."""
    on = engine.cfg.get("handle_extras", True)
    for f, kind, release in extras:
        owner = next((c for folder, c in owners if _same_path(folder, release)), None)
        if owner is None and release is not None:   # an extras folder inside a season folder
            owner = next((c for folder, c in owners if _same_path(folder.parent, release)), None)
        in_folder = _extras_folder(f)[0] is not None
        if owner is None and not in_folder:          # "Making of ..." alone: just a video
            cand = engine.match_with_override(f, media_type)
            cand_dest = Path(dest_root or ".") / cand.dest_rel
            cand.conflict = not cand.error and cand_dest.exists() and not _same_path(cand_dest, f)
            yield cand
            continue
        if not on:
            yield Candidate(f, f.name, media_type, 0.0, extra=kind,
                            error=f"{kind[:-1] if kind.endswith('s') else kind}: extras are turned off "
                                  "(Settings → Options)")
            continue
        if owner is None:
            yield Candidate(f, f.name, media_type, 0.0, extra=kind,
                            error=f"Extra ({kind}): add its movie or episode to the list too, so it "
                                  "knows where to go")
            continue
        parts = Path(owner.dest_rel).parts
        if len(parts) < 2:
            yield Candidate(f, f.name, media_type, 0.0, extra=kind,
                            error="Extras need a folder per movie or show in the naming format")
            continue
        home = Path(parts[0]) if owner.media_type in ("tv", "anime") else Path(owner.dest_rel).parent
        name = extra_name(f, owner.title, owner.year, kind)
        rel = home / kind / f"{name}{f.suffix.lower()}"
        n = 2
        while os.path.normcase(os.path.normpath(str(Path(dest_root or ".") / rel))) in dest_owner:
            rel = home / kind / f"{name} {n}{f.suffix.lower()}"
            n += 1
        dest = Path(dest_root or ".") / rel
        dest_owner[os.path.normcase(os.path.normpath(str(dest)))] = f
        cand = Candidate(f, str(rel).replace("\\", "/"), owner.media_type, owner.confidence, extra=kind,
                         title=owner.title, year=owner.year, resolution=owner.resolution)
        cand.conflict = dest.exists() and not _same_path(dest, f)
        log.debug(f"Extra: {f.name} -> {cand.dest_rel}")
        yield cand


def rename_groups(cands, dst):
    """(video op, [subtitle ops]) per renameable candidate, so subtitles follow their video."""
    groups = []
    for cand in cands:
        if cand.error:
            continue
        groups.append(((cand.source, Path(dst) / cand.dest_rel),
                       [(s, Path(dst) / rel) for s, rel in cand.subtitles]))
    return groups


ACTION_WORDS = {  # rename action -> (verb, past tense)
    "move": ("Move", "Renamed"), "copy": ("Copy", "Copied"), "hardlink": ("Hard-link", "Hard-linked"),
}


def place_groups(renamer, groups, dst, action="move", source="manual", cleanup_root=None, cleanup=True):
    """Rename (move / copy / hard-link) the groups, then remove folders left
    empty under cleanup_root. A subtitle whose new name already exists stays
    where it is. Returns (result, a one-line summary for people)."""
    sub_skipped = sum(1 for _, sub_ops in groups for s in sub_ops if detect_conflicts([s]))
    groups = [(main_op, [s for s in sub_ops if not detect_conflicts([s])]) for main_op, sub_ops in groups]
    if action not in RENAME_ACTIONS:
        action = "move"
    result = renamer.execute_groups(groups, dest_root=dst, action=action, source=source)
    ok_subs = sum(1 for op in result.succeeded if op.src.suffix.lower() in SUB_EXT)
    ok_files = len(result.succeeded) - ok_subs
    fallbacks = sum(1 for op in result.succeeded if op.note)
    # Remove folders left empty in the source tree (only moving empties them)
    if action == "move" and cleanup and cleanup_root and os.path.isdir(str(cleanup_root)):
        for op in result.succeeded:
            if _is_inside(op.src, Path(cleanup_root)):
                _cleanup_empty_dirs(op.src.parent, stop=Path(cleanup_root))
    msg = f"{ACTION_WORDS[action][1]} {ok_files} file(s)"
    if ok_subs:
        msg += f" and {ok_subs} subtitle(s)"
    if result.failed:
        msg += f", {len(result.failed)} failed"
    if fallbacks:
        msg += f" · {fallbacks} copied instead (hard links only work on the same drive)"
    if sub_skipped:
        msg += f" · {sub_skipped} subtitle(s) left in place (new name already exists)"
    return result, msg


def match_by_type(files, engine, chosen, dest):
    """Match files of any kind: [(media type, library folder, [Candidate])].
    dest: the library folder for a media type."""
    out = []
    for kind, batch in engine.sort_types(files, chosen).items():
        dst = (dest(kind) or "").strip()
        out.append((kind, dst, list(match_files(batch, engine, kind, dst or "."))))
    return out


def detect_media_type(path, chosen="auto"):
    """TV or movie by the name, unless a type was chosen. "Dune Part Two
    2024" has a part number and a year: a movie."""
    if chosen in ("tv", "movie", "anime"):
        return chosen
    guess = analyse_path(Path(path), "tv")
    year = guess.year or (guess.raw or {}).get("year")
    episodic = guess.season is not None or guess.date or (guess.episodes and not year)
    return "tv" if episodic else "movie"


def make_engine(cfg, anidb=None):
    """A MatchEngine with its own connections to the metadata sources."""
    key = (cfg.get("tmdb_api_key") or "").strip()
    return MatchEngine(cfg=dict(cfg),
                       tvmaze=TVMazeClient() if cfg.get("use_tvmaze", True) else None,
                       anidb=(anidb or AniDBClient()) if cfg.get("use_anidb", True) else None,
                       tmdb=TMDBClient(key) if key else None,
                       cinemeta=CinemetaClient() if cfg.get("use_cinemeta", True) else None,
                       fingerprints=fingerprints_from_config(cfg))
