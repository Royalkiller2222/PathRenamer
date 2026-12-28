"""Looks through a media library: which episodes are missing, what is there
twice, which files can't be recognized, and which videos have no subtitles.

It only looks. Nothing is renamed, moved or deleted here. No Qt either: the
window (checkup.py) and the command line (pathrenamer check) both use it.
"""
import copy
import datetime
import json
import logging
import os
import re
import sqlite3
import time
import zlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from automation import languages_present
from core import (CACHE_DIR, SUB_EXT, SURE, _extras_folder, _same_show, detect_edition, extra_kind,
                  find_subtitle_siblings, make_engine, scan_folder)
from matching import FileClue, find_episode, key as title_key
from parser import is_seasonish_folder, parse_sxxeyy
from scanner import LANGUAGE_WORDS, detect_subtitle_language

log = logging.getLogger("PathRenamer")

SAMPLE = 8                   # files that say which show a folder is
SPLIT = 3                    # a season's finale counted as this many episodes more by one database
SETTLED = 60                 # days after which every database should know an episode
_LINES = re.compile(r"(?i)(?<![0-9a-z])(?:4320|2160|1440|1080|720|576|480|360)(?=[pi](?![a-z]))")       # in a name
_ULTRA = re.compile(r"(?i)(?<![0-9a-z])(?:4k|uhd|ultra[ ._-]?hd)(?![0-9a-z])")
_PART = re.compile(r"(?i)(?:^|[\s._-]+)(?:cd|dis[ck]|dvd|part|pt)[\s._-]?\d{1,2}$")       # "Movie (2010) - cd1", "CD1"


def runs(numbers) -> str:
    """"5, 9–11" for 5, 9, 10, 11."""
    out = []
    for n in sorted(numbers):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}" if a == b else f"{a}, {b}" if b == a + 1 else f"{a}–{b}" for a, b in out)


def _whole(path):
    """What all parts of a video have in common ("Movie - cd1" and "Movie - cd2",
    or "CD1/Movie" and "CD2/Movie"), or None when it isn't a part."""
    folder, name = path.parent, _PART.sub("", path.stem).lower()
    if _PART.fullmatch(folder.name):
        return folder.parent, name
    return (folder, name) if name != path.stem.lower() else None


def parts_of(path, files) -> List[Path]:
    """All files of a video that comes in parts, or only itself."""
    whole = _whole(path)
    return sorted(f for f in files if _whole(f) == whole) if whole else [path]


# ── what was found ───────────────────────────────────────────────────────────
@dataclass
class Season:
    number: int
    total: int                                 # its episodes that have aired
    missing: List[dict] = field(default_factory=list)      # [{"number", "title", "date"}]

    @property
    def whole(self):
        """Is none of its episodes there?"""
        return len(self.missing) == self.total

    def numbers(self):
        """The missing ones for people: "5, 9–11"."""
        return runs(e["number"] for e in self.missing)


@dataclass
class Copies:
    """Files of the same episode or movie, the best one first."""
    name: str
    files: List[Path]


@dataclass
class Found:
    """One show or movie of the library."""
    kind: str                                  # "tv" | "anime" | "movie"
    name: str
    year: str = ""
    id: Optional[Tuple[str, object]] = None    # (database, number)
    folder: Optional[Path] = None
    files: List[Path] = field(default_factory=list)
    placed: Dict[Tuple[int, int], List[Path]] = field(default_factory=dict)      # (season, number) -> its files
    there: int = 0                             # its episodes in the library,
    total: int = 0                             # and all that have aired
    absolute: bool = False                     # its episodes are counted 1, 2, 3 … without seasons
    seasons: List[Season] = field(default_factory=list)            # the ones with something missing
    twice: List[Copies] = field(default_factory=list)
    unknown: List[Tuple[Path, str]] = field(default_factory=list)  # files it can't place, and why
    matches: List[dict] = field(default_factory=list)              # what an unknown show might be, for a chooser
    silent: List[Path] = field(default_factory=list)               # videos without subtitles
    upcoming: Optional[dict] = None            # the next episode to air

    @property
    def title(self):
        return f"{self.name} ({self.year})" if self.year else self.name

    @property
    def key(self):
        """Names it in the list of hidden shows."""
        return f"{self.id[0]}:{self.id[1]}" if self.id else ""

    def tag(self, season, number):
        """"S02E05", or "episode 63" for a show without seasons."""
        return f"episode {number}" if self.absolute else f"S{season:02d}E{number:02d}"

    def without(self, hidden, whole=True):
        """The seasons with something missing, without the hidden ones ("tvmaze:82"
        is a whole show, "tvmaze:82:4" a season) and, if not wanted, without
        seasons of which nothing is there."""
        if self.key in hidden:
            return []
        return [s for s in self.seasons if f"{self.key}:{s.number}" not in hidden and (whole or not s.whole)]

    def lost_without(self, files):
        """What no other file has: ["The Office S02E05"]."""
        files = set(files)
        if not self.placed:                    # a movie
            return [c.name for c in self.twice if files.issuperset(c.files)]
        return [f"{self.name} {self.tag(*spot)}" for spot, its in sorted(self.placed.items())
                if its and files.issuperset(its)]

    def forget(self, file):
        """This file isn't there any more."""
        for its in (self.files, self.silent, *self.placed.values(), *(c.files for c in self.twice)):
            its[:] = [f for f in its if f != file]
        self.twice = [c for c in self.twice if len(c.files) > 1]
        self.unknown = [(f, why) for f, why in self.unknown if f != file]


# ── answers kept on disk ─────────────────────────────────────────────────────
class Answers:
    """The cache of a database client (it looks like a dict), kept on disk. A
    library asks about hundreds of shows, and most of them never change."""
    DAY = 86400

    def __init__(self, client, path=None, clock=time.time):
        self.client, self.clock, self.memory = client, clock, {}
        self.db = None
        try:
            path = Path(path or CACHE_DIR / "library.db")
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, timeout=5, check_same_thread=False, isolation_level=None)
            self.db.execute("CREATE TABLE IF NOT EXISTS answers (client TEXT, question TEXT, until REAL, data BLOB, "
                            "PRIMARY KEY (client, question))")
            self.db.execute("DELETE FROM answers WHERE until < ?", (clock(),))
        except (OSError, sqlite3.Error) as e:
            log.warning(f"Answers can't be kept on disk: {e}")
            self.db = None

    def _keep_for(self, data):
        """Days until an answer is asked for again. Shows that still run get new episodes."""
        if not data:
            return 1
        text = json.dumps(data)                # (every database has its own word for the day)
        days = re.findall(r'"(?:airdate|air_date|aired|released|ended)": "(\d{4}-\d\d-\d\d)', text)
        if days:
            newest = datetime.date.fromisoformat(max(days))
            return 7 if (datetime.date.fromtimestamp(self.clock()) - newest).days > 365 else 1
        return 1 if re.search(r'"(?:airdate|air_date|aired|released)":', text) else 14

    def __contains__(self, question):
        if question in self.memory:
            return True
        if self.db is not None:
            try:
                row = self.db.execute("SELECT data FROM answers WHERE client = ? AND question = ? AND until > ?",
                                      (self.client, repr(question), self.clock())).fetchone()
                if row:
                    self.memory[question] = json.loads(zlib.decompress(row[0]))
                    return True
            except (sqlite3.Error, zlib.error, ValueError) as e:
                log.debug(f"Kept answer can't be read: {e!r}")
        return False

    def __getitem__(self, question):
        return self.memory[question]

    def __setitem__(self, question, data):
        self.memory[question] = data
        if self.db is not None:
            try:
                until = self.clock() + self._keep_for(data) * self.DAY
                self.db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?, ?, ?)",
                                (self.client, repr(question), until, zlib.compress(json.dumps(data).encode())))
            except (sqlite3.Error, TypeError, ValueError) as e:
                log.debug(f"Answer can't be kept: {e!r}")

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None


def _politely(seconds):
    """A pause after every answer (TVMaze: 20 questions per 10 seconds)."""
    def rest(response, *_args, **_kw):
        time.sleep(max(0.0, seconds - response.elapsed.total_seconds()))
    return rest


def library_engine(cfg, anidb=None):
    """A MatchEngine that remembers answers between check-ups."""
    engine = make_engine(dict(cfg, read_media_info=True), anidb)       # (that setting is about names)
    engine.fingerprints = None                 # names only: thousands of files would be asked about
    for client in engine.sources:
        if hasattr(client, "_cache"):
            client._cache = Answers(client.name)
    if engine.tvmaze:
        engine.tvmaze.s.hooks["response"].append(_politely(0.5))
    return engine


# ── the check-up ─────────────────────────────────────────────────────────────
class LibraryCheck:
    """run() goes through the folders and yields a Found for every show, and for
    every movie something is wrong with. A show that turns up in another folder
    too comes again, now with the files of both. Meanwhile done, total and now
    say how far it is; stop() ends it."""

    def __init__(self, engine, folders, languages=(), today=None):
        """folders: [(kind, folder)], kind "tv", "movie" or "anime".
        languages: also look for videos without subtitles in any of these."""
        self.engine, self.languages = engine, set(languages)
        self.problem = ""                      # why it stopped early
        self.folders = [(kind, Path(f)) for kind, f in folders]
        self.today = (today or datetime.date.today()).isoformat()
        self.settled = ((today or datetime.date.today()) - datetime.timedelta(days=SETTLED)).isoformat()
        self.done, self.total, self.now = 0, 0, ""
        self.shows, self.movies = 0, 0         # looked at so far
        self.unreachable = []                  # folders that aren't there
        self.stopped = False
        self._chosen = None                    # (title, (database, number)): what the user says these files are
        self._known = {}                       # a show's id -> (its folder, [(file, FileClue, Part)])

    def use(self, engine):
        """The engine, when it is made later (in the thread that runs this)."""
        self.engine = engine

    def stop(self):
        self.stopped = True

    def run(self):
        shows, movies, seen = [], [], set()
        for kind, root in sorted(self.folders, key=lambda f: -len(f[1].parts)):        # the innermost folder decides
            self.now = f"Looking through {root}"
            if not root.is_dir():
                self.unreachable.append(root)
                continue
            files = [f for f in scan_folder(str(root)) if str(f) not in seen and not self._is_extra(kind, root, f)]
            seen.update(map(str, files))
            if kind == "movie":
                movies += files
            else:
                shows += [(kind, root, folder, files) for folder, files in self._by_folder(root, files)]
        self.total = len(shows) + len(movies)
        for kind, root, folder, files in shows:
            if self.stopped:
                return
            self.now = folder.name if folder != root else files[0].name
            yield from self._shows(kind, root, folder, files)
            self.done += 1
        yield from self._movies(movies)

    @staticmethod
    def _is_extra(kind, root, f):
        """Bonus material isn't counted. An episode can be called "Behind the
        Scenes" though, and a show "Extras"."""
        return bool(extra_kind(f)[0]) and (kind == "movie" or not parse_sxxeyy(f.stem)
                                           or _extras_folder(f)[1] not in (None, root))

    # ── shows ──
    @staticmethod
    def _by_folder(root, files):
        """[(the show's folder, its files)]: "Show (2005)" for "Show (2005)/Season 02/…"."""
        out = defaultdict(list)
        for f in files:
            folder = f.parent
            while folder != root and folder.parent != folder and is_seasonish_folder(folder.name):
                folder = folder.parent
            out[folder].append(f)
        return sorted(out.items())

    def _shows(self, kind, root, folder, files):
        """The shows in one folder: usually one, but a folder can hold several."""
        groups = []                            # [(name before the episode number, [(file, FileClue)])]
        for f in files:
            tag = parse_sxxeyy(f.stem)
            if tag and folder != root:         # quick: reading a whole name takes a hundred times longer
                name, clue = re.sub(r"[\W_]+", "", f.stem[:tag[2]].lower()), FileClue(tag[0], tag[1])
            else:
                g = self.engine.guess(f, kind)
                clue = FileClue(g.season, g.episodes, g.date, g)
                # Loose files: "Doctor Who (1963)" and "Doctor Who (2005)" are two shows
                name = title_key(g.title) if folder != root else self.engine.group_key(f, kind)
            group = next((g for g in groups if g[0] == name or (folder != root and (
                not name or not g[0] or _same_show(g[0], name)))), None)
            if group is None:
                groups.append((name, [(f, clue)]))
            else:
                group[1].append((f, clue))
        found = {}
        for _, group in groups:
            title, unsure = self._recognize(kind, folder if folder != root else None, group)
            if unsure:
                self.shows += 1
                yield unsure
                continue
            part = self._part(kind, title, group)
            files = found.setdefault(title.selected_id, (title, []))[1]
            files += [(f, clue, part) for f, clue in group]
        for number, (title, files) in found.items():
            if number not in self._known:
                self.shows += 1
                self._known[number] = (folder if folder != root else files[0][0].parent, [])
            home, everything = self._known[number]
            everything[:] = [x for x in everything if x[0].exists()] + files       # (some may be in the Recycle Bin)
            yield self._show(kind, home, title, everything)

    def _part(self, kind, title, group):
        """AniDB keeps every season of an anime as a title of its own: which one the name means."""
        if not (title.anime or kind == "anime"):
            return None
        name = self.engine.guess(group[0][0], kind).title
        m = self.engine.matcher
        return next((p for source in m.sources if (p := m._ask(source, "part", name, title))), None)

    def _recognize(self, kind, folder, group):
        """(Title, None) when the names say clearly which show it is, else (None, Found)."""
        step = max(1, len(group) // SAMPLE)
        files = [f for f, _ in group[::step]][:SAMPLE]
        guess = self.engine.guess(files[0], kind)
        known = self._chosen or self.engine.choices.get(kind, guess.title, guess.year, guess.ids)
        if known:
            title = self.engine._title(known[1], kind, known[0])
            if title is not None:
                return title, None
        why, matches = "No title in the names", []
        if guess.title or guess.ids:
            result = self.engine.matcher.match(self.engine.clues(files, kind))
            if result.best and result.best.chance >= SURE:
                return result.best.title, None
            why, matches = result.reason(), self.engine._best_matches(result, 6)
        everything = [f for f, _ in group]
        return None, Found(kind, folder.name if folder else guess.title or files[0].stem, folder=folder, files=everything,
                           matches=matches, unknown=[(p, why) for p in ([folder] if folder else everything)])

    def _lists(self, title):
        """[(database, its episodes)]: every list there is of this show."""
        m = self.engine.matcher
        lists = [(s.name, m._ask(s, "episode_list", title)) for s in m.sources if s.name != "anidb"]
        lists = [(name, eps) for name, eps in lists if eps]
        return lists or [("", m.episodes(title))]          # (AniDB only when nobody else knows it: it is slow)

    def _show(self, kind, folder, title, group):
        out = Found(kind, title.name, title.year, title.selected_id, folder, [f for f, _, _ in group])
        anime = title.anime or kind == "anime"
        order = self.engine.cfg.get("episode_anime" if kind == "anime" else "episode_tv", "aired")
        lists, placed = [], []
        for name, episodes in self._lists(title):
            episodes = self._in_order(order, title, episodes)
            absolute = self._absolute(group, episodes, order == "absolute")
            if absolute:
                episodes = absolute
            lists.append((episodes, bool(absolute)))
            placed.append([self._episodes_of(clue, episodes, anime, title.name, None if absolute else part)
                           for _, clue, part in group])
        # Databases number some shows differently: the one that fits the library's names counts
        best = max(range(len(lists)), key=lambda i: (sum(1 for p in placed[i] if p), not lists[i][1], -i))
        episodes, out.absolute = lists[best]
        if not episodes:
            out.unknown.append((folder, f"{title.name}: the list of its episodes couldn't be loaded"))
        there = defaultdict(list)
        for i, (f, clue, _) in sorted(enumerate(group), key=lambda x: bool(extra_kind(x[1][0])[0])):
            for spot in placed[best][i]:
                if not (there[spot] and extra_kind(f)[0]):      # (a film about an episode that is there itself)
                    there[spot].append(f)
            if not any(p[i] for p in placed) and episodes and clue.season != 0:
                out.unknown.append((f, self._why_unknown(title, clue)))
        out.placed = {spot: list(dict.fromkeys(files)) for spot, files in there.items()}
        self._missing(out, episodes, [other for i, (other, _) in enumerate(lists) if i != best], there)
        self._twice(out, there)
        if self.languages:
            out.silent = self._silent(out.files)
        coming = [e for e in episodes if (e.get("date") or "") >= self.today and e["season"]]
        out.upcoming = min(coming, key=lambda e: (e["date"], e["season"], e["number"]), default=None)
        return out

    @staticmethod
    def _absolute(group, episodes, wanted):
        """The list counted 1, 2, 3 … when the library's names count like that
        ("One Piece - 1015"), else None. wanted: the settings name shows this way."""
        group = [g for g in group if g[1].season != 0]             # specials keep their own numbers
        numbers = [n for _, clue, _ in group for n in clue.episodes]
        if not numbers or any(clue.season not in (None, 1) or clue.date or (part and part.season not in (None, 1))
                              for _, clue, part in group):
            return None
        regular = sorted((e for e in episodes if (e["season"] or 0) > 0), key=lambda e: (e["season"], e["number"]))
        first = max((e["number"] for e in regular if e["season"] == regular[0]["season"]), default=0)
        beyond = {n for n in numbers if n > first}
        if all(clue.season == 1 for _, clue, _ in group) and len(beyond) <= (0 if wanted else SPLIT):
            return None                        # an ordinary first season, maybe with its finale counted as two
        return [dict(e, season=1, number=i) for i, e in enumerate(regular, 1)]

    def _in_order(self, order, title, episodes):
        """The list, numbered the way the settings name this library (DVD or
        streaming order; absolute numbers are understood without this)."""
        if order not in ("dvd", "streaming"):
            return episodes
        out = []
        for e in episodes:
            season, numbers = self.engine._in_order(title.ids.get("tvmaze"), e["season"], [e["number"]], order,
                                                    title.name, title.year)
            out.append(dict(e, season=season, number=numbers[0]))
        return out

    @staticmethod
    def _episodes_of(clue, episodes, anime, show, part):
        """[(season, number)] of a file, or [] when the show has no such episode."""
        if clue.date:
            return [(e["season"], e["number"]) for e in episodes if e.get("date") == clue.date.isoformat()]
        found = find_episode(clue, episodes, anime, show, part)
        return [(found.season, n) for n in found.numbers] if found and found.season is not None else []

    @staticmethod
    def _why_unknown(title, clue):
        if clue.date:
            return f"{title.name} has no episode of {clue.date.isoformat()}"
        if not clue.episodes:
            return "No episode number in the name, and no title that one of the episodes has"
        season = clue.season if clue.season is not None else 1
        return f"{title.name} has no S{season:02d}" + "".join(f"E{n:02d}" for n in clue.episodes)

    def _missing(self, out, listed, others, there):
        aired = defaultdict(dict)              # season -> {number: episode}
        for e in listed:
            if e["season"] and e["season"] > 0 and "" < (e.get("date") or "") < self.today:
                aired[e["season"]][e["number"]] = e
        for season, episodes in sorted(aired.items()):
            gone = [n for n in sorted(episodes) if (season, n) not in there]
            gone = [n for n in gone if n not in self._counted_twice(season, episodes, others, there)]
            if 0 < len(gone) <= SPLIT and len(gone) < len(episodes):
                gone = [n for n in gone if not self._in_the_file_before(season, n, there)]
            total = len(gone) + sum(1 for n in episodes if (season, n) in there)
            out.total += total
            out.there += total - len(gone)
            if gone:
                out.seasons.append(Season(season, total, [
                    {"number": n, "title": episodes[n].get("title") or "", "date": episodes[n]["date"]} for n in gone]))

    def _counted_twice(self, season, episodes, others, there):
        """The last numbers of a season that another database doesn't have: a
        double-length finale is one episode there and two here."""
        for other in others:
            numbers = {e["number"] for e in other if e["season"] == season}
            extra = {n for n in episodes if n not in numbers}
            if numbers and 0 < len(extra) <= SPLIT and min(extra) > max(numbers) \
                    and not any((season, n) in there for n in extra) \
                    and max(episodes[n]["date"] for n in extra) < self.settled:
                return extra
        return set()

    def _in_the_file_before(self, season, number, there):
        """Is it in the file of the episode before it? That one is then about
        twice as long as the others."""
        before = there.get((season, number - 1))
        if not before:
            return False
        others = [fs[0] for (s, n), fs in there.items() if s == season and fs[0] != before[0]][:3]
        lengths = [getattr(self.engine.media_info(f), "minutes", 0) or 0 for f in [before[0], *others]]
        usual = sorted(x for x in lengths[1:] if x)
        return bool(lengths[0] and usual and lengths[0] > 1.7 * usual[len(usual) // 2])

    def _twice(self, out, there):
        done = set()
        for (season, number), files in sorted(there.items()):
            files = self._copies(files)
            if len(files) > 1 and tuple(files) not in done:           # (both episodes of a double file: once)
                done.add(tuple(files))
                out.twice.append(Copies(f"{out.name} {out.tag(season, number)}", files))

    def _copies(self, files):
        """The files that really are copies, best first: not the two halves of
        one video ("… - cd1", "… - cd2")."""
        halves = defaultdict(list)
        for f in dict.fromkeys(files):
            halves[_whole(f) or f].append(f)
        whole = [sorted(h)[0] for h in halves.values()]
        return sorted(whole, key=lambda f: (-self.quality(f)[0], -self.quality(f)[1], str(f))) if len(whole) > 1 else whole

    def again(self, found, chosen=None):
        """Look at one show again, after the user said which one it is:
        chosen = (title, (database, number))."""
        for old in [k for k, (_, files) in self._known.items() if {f for f, _, _ in files} & set(found.files)]:
            del self._known[old]
        look = copy.copy(self)                 # this one may have been stopped, and has counted the show already
        look.stopped, look._chosen = False, chosen
        folder = found.folder or found.files[0].parent
        return list(look._shows(found.kind, None if found.folder else folder, folder, found.files))

    def quality(self, path):
        """(lines of the picture, 0 when nothing tells; bytes): what makes one copy better than another."""
        info = self.engine.media_info(path)
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        lines = re.match(r"\d+", getattr(info, "resolution", "") or "") or _LINES.search(path.stem)
        return int(lines.group()) if lines else 2160 if _ULTRA.search(path.stem) else 0, size

    # ── movies ──
    def _movies(self, files):
        """A name with a title and a year is enough for a media server, so only
        the others are looked up."""
        copies = defaultdict(list)
        for f in files:
            if self.stopped:
                return
            self.now = f.name
            g = self.engine.guess(f, "movie")
            self.movies += 1
            self.done += 1
            problem, matches = "", []
            if parse_sxxeyy(f.stem):
                problem = "Looks like an episode of a TV show"
            elif not g.title:
                problem = "No title in the name"
            elif not g.year:
                result = self.engine.result(f, "movie")[0]
                matches = self.engine._best_matches(result, 6)
                best = result.best
                problem = f"No year in the name. It looks like {best.title.name} ({best.title.year})" \
                    if best and best.chance >= SURE and best.title.year else "No year in the name, and not clear which movie it is"
            else:
                about = str((g.raw or {}).get("other") or "")
                copies[(title_key(g.title), g.year, detect_edition(f.stem, g.raw), "3D" in about)].append(f)
            silent = self._silent([f]) if self.languages else []
            if problem or silent:
                yield Found("movie", g.title or f.stem, str(g.year or ""), None, f.parent, [f], matches=matches,
                            unknown=[(f, problem)] if problem else [], silent=silent)
        for (_, year, edition, _), files in sorted(copies.items(), key=lambda c: str(c[0])):
            best = self._copies(files)
            if len(best) > 1:
                g = self.engine.guess(best[0], "movie")
                name = f"{g.title} ({year})" + (f" {edition}" if edition else "")
                yield Found("movie", g.title, str(year), None, best[0].parent, files, twice=[Copies(name, best)])

    # ── subtitles ──
    def _silent(self, videos):
        """The videos without subtitles in any of the wanted languages, next to
        them or inside them. Only the ones that can be looked into."""
        out = []
        for f in videos:
            if self.stopped:
                break
            if f.suffix.lower() in SUB_EXT or languages_present(f) & self.languages:
                continue
            folder = (detect_subtitle_language(s, f.stem) for s in find_subtitle_siblings(f))       # (Subs, too)
            if any(language in self.languages and "forced" not in flags for language, flags in folder):
                continue
            info = self.engine.media_info(f)
            if info is None:                   # (.ts, .wmv …) nothing tells what is inside
                continue
            tracks = getattr(info, "subtitles", [])
            inside = {LANGUAGE_WORDS.get(re.split(r"[-_]", t.language.lower())[0], "") for t in tracks if not t.forced}
            if not (inside & self.languages or any(not t.language and not t.forced for t in tracks)):
                out.append(f)
        return out


def folders_from_config(cfg) -> List[Tuple[str, str]]:
    """[(kind, folder)]: the library folders in the settings."""
    return [(kind, cfg[f"root_{kind}"].strip()) for kind in ("tv", "movie", "anime")
            if (cfg.get(f"root_{kind}") or "").strip()]


def size_text(path) -> str:
    """"4.2 GB"."""
    try:
        size = os.stat(path).st_size
    except OSError:
        return ""
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"


def day_text(date) -> str:
    """"Jan 4, 2027" for "2027-01-04"."""
    try:
        d = datetime.date.fromisoformat(date)
    except ValueError:
        return str(date)
    return f"{d:%b} {d.day}, {d.year}"


def missing_lines(found, hidden=(), whole=True, titles=True) -> List[str]:
    """What is missing of a show, for people:
        Season 2: 5 Halloween, 9 E-Mail Surveillance
        Whole seasons: 1, 3–9"""
    out, nothing = [], []
    for s in found.without(hidden, whole):
        if s.whole and not found.absolute:
            nothing.append(s.number)
            continue
        names = [f"{e['number']} {e['title']}".strip() for e in s.missing]
        out.append(("Episodes: " if found.absolute else f"Season {s.number}: ")
                   + (", ".join(names) if titles and len(names) <= 30 else s.numbers()))
    if nothing:
        out.append(f"Whole season{'s' if len(nothing) > 1 else ''}: {runs(nothing)}")
    return out


def as_dict(found: Found) -> Dict:
    """For saving as JSON."""
    return {"kind": found.kind, "name": found.name, "year": found.year, "id": found.key, "folder": str(found.folder or ""),
            "there": found.there, "total": found.total, "absolute": found.absolute,
            "missing": [{"season": s.number, "whole": s.whole, "episodes": s.missing} for s in found.seasons],
            "twice": [{"name": c.name, "files": [str(f) for f in c.files]} for c in found.twice],
            "unknown": [{"file": str(f), "why": why} for f, why in found.unknown],
            "no_subtitles": [str(f) for f in found.silent], "next": found.upcoming}
