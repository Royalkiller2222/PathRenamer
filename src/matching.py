"""Which show or movie is this? Gathers candidates from every database and
weighs the evidence for each one.

Every clue adds to or takes from a candidate's score: the title (also its
other-language names), the year, the country, whether the files' episodes
exist, episode titles, running time and how well known it is. The scores are
turned into chances that add up to 1 together with "none of these", so the
confidence is high only when one candidate fits well AND clearly better than
the next one. Files of the same show are weighed together.

No Qt and no file access here: core.py supplies the clients and the files."""
import logging
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple

from rapidfuzz import fuzz

log = logging.getLogger("pathrenamer")

# ── comparing titles ─────────────────────────────────────────────────────────
_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10",
          "xi": "11", "xii": "12", "xiii": "13"}
_WORD_NUMBERS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                 "eight": "8", "nine": "9", "ten": "10"}
_NUMBERED = {"part", "chapter", "episode", "vol", "volume", "season", "book", "act"}
_LETTERS = str.maketrans({"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "đ": "d", "ł": "l", "×": "x", "ð": "d", "þ": "th",
                          "ı": "i"})
_COUNTRIES = {"us": "US", "usa": "US", "uk": "GB", "gb": "GB", "au": "AU", "nz": "NZ", "ca": "CA", "ie": "IE",
              "dk": "DK", "se": "SE", "no": "NO", "de": "DE", "fr": "FR", "jp": "JP", "kr": "KR", "in": "IN",
              "nl": "NL", "es": "ES", "it": "IT", "br": "BR", "mx": "MX", "za": "ZA"}
_LOOSE_COUNTRY = ("us", "usa", "uk", "au", "nz", "ca")      # also without brackets: "Shameless US"
_COUNTRY_NAMES = {"united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB", "japan": "JP",
                  "australia": "AU", "canada": "CA", "new zealand": "NZ", "south korea": "KR", "france": "FR",
                  "germany": "DE", "spain": "ES", "italy": "IT", "denmark": "DK", "sweden": "SE", "norway": "NO",
                  "india": "IN", "china": "CN", "ireland": "IE", "netherlands": "NL"}


def country_name(code) -> str:
    return {"GB": "UK"}.get(code or "", code or "")


def words(text) -> List[str]:
    """The words of a title in a form that can be compared: no accents, case
    or punctuation; "&" is "and", "Part III", "Vol. 3" and "3" are the same,
    and so are "S H I E L D" and "S.H.I.E.L.D."."""
    text = unicodedata.normalize("NFKD", str(text or "").casefold().translate(_LETTERS))
    text = "".join(c for c in text if not unicodedata.combining(c)).replace("&", " and ")
    text = re.sub(r"(?<=\w)['’`´](?=\w)", "", text)                       # Marvel's -> marvels
    text = re.sub(r"\b(?:\w\.){2,}", lambda m: m.group().replace(".", ""), text + " ")   # S.H.I.E.L.D. -> shield
    text = re.sub(r"(?<!\w)[a-z](?:[\s._]+[a-z](?!\w)){2,}", lambda m: re.sub(r"[\s._]", "", m.group()), text)
    out = []
    for w in re.sub(r"[^\w]|_", " ", text).split():
        if out and w in _ROMAN:
            w = _ROMAN[w]
        elif out and out[-1] in _NUMBERED and w in _WORD_NUMBERS:
            w = _WORD_NUMBERS[w]
        if len(out) > 1 and out[-1] in _NUMBERED and w.isdigit():
            out.pop()
        out.append(w)
    return out[1:] if len(out) > 1 and out[0] in ("the", "a", "an") else out


def key(text) -> str:
    return "".join(words(text))


def similarity(a, b) -> float:
    """0 to 1: how alike two titles are. Different numbers ("Rocky 2" and
    "Rocky 4") are never nearly the same."""
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return 0.0
    ja, jb = "".join(wa), "".join(wb)
    if ja == jb:
        return 1.0
    s = max(fuzz.ratio(ja, jb), fuzz.ratio(" ".join(sorted(wa)), " ".join(sorted(wb)))) / 100
    if re.findall(r"\d+", " ".join(sorted(wa))) != re.findall(r"\d+", " ".join(sorted(wb))):
        s = min(s, 0.75)
    return min(s, 0.99)


def _inside(short: List[str], long: List[str]) -> Optional[int]:
    """Where the words of one title start inside another, or None."""
    n = len(short)
    return next((i for i in range(len(long) - n + 1) if long[i:i + n] == short), None) if n < len(long) else None


def _initials(short: str, long) -> bool:
    """"tbbt" for "The Big Bang Theory"."""
    letters = [w[0] for w in re.sub(r"[\W_]+", " ", str(long).lower()).split()]
    s = re.sub(r"[\W_]+", "", short or "").lower()
    return len(s) >= 3 and (s == "".join(letters) or (letters[:1] == ["t"] and s == "".join(letters[1:])))


def _short_end(short: List[str], long: List[str]) -> bool:
    """"Law and Order SVU" for "Law & Order: Special Victims Unit"."""
    n = len(short) - 1
    return n > 0 and long[:n] == short[:n] and len(short[n]) >= 3 and short[n] == "".join(w[0] for w in long[n:])


def _without_maker(name: str) -> str:
    """"Pinocchio" for "Guillermo del Toro's Pinocchio"; '' without a maker."""
    m = re.match(r"^\S.{1,30}?['’]s\s+(\S.+)$", str(name or ""))
    return m.group(1) if m else ""


def split_country(title: str) -> Tuple[str, str]:
    """("The Office", "US") for "The Office (US)" or "The Office US"."""
    m = re.search(r"[\s._]*\(([A-Za-z]{2,3})\)\s*$", title or "")
    if m and m.start() and m.group(1).lower() in _COUNTRIES:
        return title[:m.start()].strip(), _COUNTRIES[m.group(1).lower()]
    m = re.search(r"\s([A-Z]{2,3})$", title or "")
    if m and m.group(1).lower() in _LOOSE_COUNTRY:
        return title[:m.start()].strip(), _COUNTRIES[m.group(1).lower()]
    return title, ""


# ── what is known ────────────────────────────────────────────────────────────
@dataclass
class Part:
    """The part of a show that a name stands for. AniDB keeps every season of
    an anime as a title of its own: episode 21 of "Chihayafuru 3" is S03E21."""
    season: Optional[int] = None               # None: counted on from the very first episode
    offset: int = 0
    ranges: List[Tuple[int, int, int, int]] = field(default_factory=list)      # (season, first, last, offset)

    def place(self, number):
        for season, first, last, offset in self.ranges:
            if first <= number <= last:
                return season, number + offset
        return (self.season, number + self.offset) if self.season is not None else None


@dataclass(eq=False)
class Title:
    """One show or movie, with what every database says about it."""
    kind: str                                  # "tv" | "movie"
    name: str
    year: str = ""
    end: str = ""                              # the year a show ended, when known
    names: List[str] = field(default_factory=list)      # every other name it is known by
    country: str = ""
    anime: bool = False
    ids: Dict[str, object] = field(default_factory=dict)     # {"tvmaze": 82, "imdb": "tt0944947", ...}
    found: Dict[str, Tuple[int, int]] = field(default_factory=dict)   # database -> (place, number of results)
    popularity: float = 0.0                    # 0 to 1
    runtime: int = 0                           # minutes
    overview: str = ""
    poster: str = ""
    rating: float = 0
    known: bool = False                        # a film more than a handful of people know (after "complete")
    episodes: Optional[List[dict]] = None      # filled in by the matcher
    aliases_known: bool = False

    @property
    def selected_id(self):
        """(database, id): how the rest of the app names this title."""
        order = ("tmdb", "imdb") if self.kind == "movie" else ("tvmaze", "imdb", "tvdb", "tmdb", "anidb")
        return next((("cinemeta" if k == "imdb" else k, self.ids[k]) for k in order if self.ids.get(k)), None)

    def merge(self, other: "Title"):
        """The same show from a second database."""
        for n in [other.name, *other.names]:
            if n and n != self.name and n not in self.names:
                self.names.append(n)
        for k, v in other.ids.items():
            self.ids.setdefault(k, v)
        for k, v in other.found.items():
            self.found.setdefault(k, v)
        self.year = self.year or other.year
        self.end = self.end or other.end
        self.country = self.country or other.country
        self.anime = self.anime or other.anime
        self.runtime = self.runtime or other.runtime
        self.popularity = max(self.popularity, other.popularity)
        self.overview = self.overview or other.overview
        self.poster = self.poster or other.poster
        self.rating = self.rating or other.rating
        self.known = self.known or other.known


@dataclass
class FileClue:
    """What one file's name says about its episode."""
    season: Optional[int] = None
    episodes: List[int] = field(default_factory=list)
    date: Optional[date] = None
    guess: object = None                       # the parsed name, for the episode's title in it
    by_title: bool = False                     # trust the episode's title over the numbers
    minutes: float = 0                         # the video's length, when it could be read

    def text(self, show) -> str:
        """The words that name the episode, given the show's name."""
        if self.guess is None:
            return ""
        text = episode_title_text(self.guess, show, only_title=bool(self.episodes or self.date))
        return "" if set(words(text)) <= set(words(show)) else text      # the show's name is not an episode's


@dataclass
class Clues:
    """What the names of one group of files say."""
    kind: str                                  # "tv" | "movie" | "anime"
    titles: List[str]                          # best first
    year: Optional[int] = None
    files: List[FileClue] = field(default_factory=list)
    release: bool = False                      # the name has release tags (1080p, BluRay, ...)
    ids: Dict[str, object] = field(default_factory=dict)     # its numbers in databases, written in the name
    runs_on: bool = False                      # "S01E63" may be the 63rd episode of all, not only for anime

    def __post_init__(self):
        self.country = ""
        names = []
        for t in self.titles:
            if self.kind != "movie":
                t, country = split_country(t)
                self.country = self.country or country
            if t and t not in names:
                names.append(t)
        self.titles = names


@dataclass
class Scored:
    title: Title
    score: float = 0.0
    chance: float = 0.0
    why: List[Tuple[float, str]] = field(default_factory=list)      # (weight, what fits or doesn't)
    files: List[Optional["Episode"]] = field(default_factory=list)
    fits: float = 0.0                          # how well its title fits

    def add(self, weight, text=""):
        self.score += weight
        if text:
            self.why.append((weight, text))


@dataclass
class Episode:
    """The episode a file is, in the matched show."""
    season: Optional[int]
    numbers: List[int]
    titles: List[str] = field(default_factory=list)
    certain: float = 1.0                       # how sure the numbers are, given the show
    note: str = ""
    by_title: bool = False                     # found by its title, not by numbers


@dataclass
class Result:
    ranked: List[Scored]                       # best first
    none: float = 1.0                          # the chance that it is none of them
    answered: bool = True                      # False: no database could be reached

    @property
    def best(self) -> Optional[Scored]:
        return self.ranked[0] if self.ranked else None

    def reason(self) -> str:
        """One short line: why this one, or why it isn't sure."""
        best = self.best
        if not best:
            return "Nothing found with this name" if self.answered else "The databases couldn't be reached"
        if best.chance < LOOSE:
            name = best.title.name + (f" ({best.title.year})" if best.title.year else "")
            against = [text for _, text in sorted(best.why, key=lambda x: x[0]) if _ < 0]
            return f"Closest: {name}, but {against[0]}" if against else f"Nothing fits this name well. Closest: {name}"
        good = [text for w, text in sorted(best.why, key=lambda x: -x[0]) if w > 0]
        bad = [text for w, text in sorted(best.why, key=lambda x: x[0]) if w < 0]
        text = ", ".join(good[:3]) or "only a loose match"
        if best.chance < 0.85:
            rival = self.ranked[1] if len(self.ranked) > 1 else None
            if bad:
                text = ", ".join(bad[:2] + good[:1])
            elif rival and rival.chance > max(self.none, 0.08):
                text = f"could also be {rival.title.name}{f' ({rival.title.year})' if rival.title.year else ''}"
        return text[0].upper() + text[1:]


# ── the weights ──────────────────────────────────────────────────────────────
# Each clue's worth, in steps of the natural logarithm: +2 makes a candidate
# about 7 times as likely. They describe the clue, never a particular title.
TITLE_CURVE = ((0.0, -5.0), (0.55, -4.0), (0.7, -2.2), (0.8, -0.8), (0.88, 0.8), (0.93, 1.8), (0.97, 2.6), (1.0, 3.2))
ALIAS = 3.0                    # a known other name is exactly the name in the file
BEGINS_WITH = 1.2              # "Birdman" for "Birdman or (The Unexpected Virtue of Ignorance)"
WITH_MAKER = 2.4               # "Dracula" for "Bram Stoker's Dracula"
CONTAINS = 0.4                 # "Lost in Space" for "Irwin Allen's Lost in Space"
INITIALS = 0.6                 # "himym"
SHORT_END = 2.4                # "Law and Order SVU"
OTHER_ARTICLE = -0.8           # "The Missing" and "Missing"
ABOUT_ANOTHER = -1.5           # "Rogue One: A Star Wars Story - World Premiere": another candidate's title and more
ONE_DATABASE = -0.6            # a show that only one of the databases knows
EXACT_ELSEWHERE = -2.0         # another candidate has exactly the name in the file, this one hasn't
INSIDE_THE_NAME = -1.5         # "Andor" for "Star Wars Andor", when a database answers with it first
INSIDE_WITH_YEAR = 0.0         # ... and the year fits: "Amélie" for "Le fabuleux destin d'Amélie Poulain 2001"
SAME_NUMBER, OTHER_NUMBER = 8.0, -4.0      # "{tvdb-73244}": the name has this show's number, or another's
KNOWN_BY_SEARCH = 1.2          # the database's first answer has no word in common: it knows the name
SECOND_NAME = -0.8             # the title that fits is not the file's first choice
YEAR_RIGHT, YEAR_CLOSE, YEAR_WRONG, YEAR_UNKNOWN = 2.6, -0.4, -4.5, -0.8
WHILE_RUNNING = 0.0            # the year in a show's file is one the show ran in
AIRED_THEN, NOT_AIRED_THEN = 1.0, -2.5     # a year after the episode's number: when it aired
COUNTRY_RIGHT, COUNTRY_WRONG = 2.8, -4.0
EPISODES_EXIST, EPISODES_MISSING, EPISODES_UNKNOWN = 1.0, -4.5, -1.0
EPISODE_TITLE_RIGHT, EPISODE_TITLE_OTHER = 3.5, -0.4
RUNTIME_RIGHT, RUNTIME_WRONG, FAR_TOO_SHORT = 0.8, -3.0, -6.5     # too short: a trailer or a sample
POPULAR = 2.4                  # the best known show, against one nobody has heard of
HARDLY_KNOWN = -5.0            # a film hardly anyone knows, for a video that might be a home video
BOTH_DATABASES = 0.5           # two databases put it first
NOT_ANIME = -1.5               # the user (or the name) says it is anime and the show isn't
NONE_OF_THESE = 1.0            # the bar every candidate has to clear
NO_YEAR_MOVIE = 1.4            # ... higher for a movie without a year,
NO_RELEASE_TAGS = 0.8          # ... or for a video that might be a home video,
ONLY_A_NUMBER = 3.0            # ... or one that says no more than "gameplay 01"
LOOSE = 0.35                   # less likely than this: it is not taken at all


EXACT = ALIAS + OTHER_ARTICLE  # from here a title is the name in the file


def _curve(x, points):
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def _article(text) -> bool:
    return str(text or "").lower().startswith("the ")


def title_evidence(wanted: List[str], t: Title, direct=False, year=None) -> Tuple[float, str]:
    """(weight, reason) for how well the names in the file fit the title's."""
    best, why = _curve(0, TITLE_CURVE), ""
    for i, want in enumerate(wanted):
        less = SECOND_NAME if i else 0.0
        ww = words(want)
        if not ww:
            continue
        for j, name in enumerate([t.name, *t.names]):
            s = similarity(want, name)
            w = min(_curve(s, TITLE_CURVE), ALIAS if j else 99)
            text = ""
            if s >= 0.97:
                text = "title matches" if not j else f"also known as “{name}”"
                if _article(want) != _article(name):
                    w += OTHER_ARTICLE
            elif s >= 0.85:
                text = "title nearly matches"
            else:
                wn = words(name)
                at = _inside(ww, wn)
                if similarity(want, _without_maker(name)) >= 0.97:
                    w, text = WITH_MAKER, "title matches"
                elif _short_end(ww, wn):
                    w, text = SHORT_END, "the title's initials"
                elif at is not None and len("".join(ww)) >= 3:
                    w2 = BEGINS_WITH if at == 0 else CONTAINS
                    if w2 > w:
                        w, text = w2, "part of the full title"
                elif len(ww) == 1 and _initials(want, name) and INITIALS > w:
                    w, text = INITIALS, "the title's initials"
            if w + less > best:
                best, why = w + less, text
        # A database that answers "Gisaengchung" with "Parasite" knows that name:
        # nothing else could have led to it. (Sharing SOME words is no proof.)
        place = min((p for p, _ in t.found.values()), default=9)
        if direct and place == 0 and not i and best < INSIDE_WITH_YEAR:
            if any(_inside(n, ww) is not None and len("".join(n)) >= 5 for n in (words(x) for x in [t.name, *t.names])):
                w = INSIDE_WITH_YEAR if year and str(year) == t.year else INSIDE_THE_NAME
                if w > best:
                    best, why = w, "its title is part of the name"
        if direct and place == 0 and best < KNOWN_BY_SEARCH and i == 0:
            shared = set(ww) & {w for n in [t.name, *t.names] for w in words(n)}
            if not {w for w in shared if len(w) > 3 or not w.isalpha()} and len("".join(ww)) >= 5:
                few = min((n for p, n in t.found.values() if p == 0), default=99)
                best = KNOWN_BY_SEARCH + (0.4 if few <= 3 else 0)
                why = "the database knows it by this name"
    return best, why


def year_evidence(year, t: Title) -> Tuple[float, str]:
    if not year:
        return 0.0, ""
    if not str(t.year).isdigit():
        return YEAR_UNKNOWN, ""
    first, year = int(t.year), int(year)
    if year == first:
        return YEAR_RIGHT, f"year {year} matches"
    if t.kind == "tv" and first < year and (not t.end or year <= int(t.end)):
        return WHILE_RUNNING, ""
    if abs(first - year) == 1:
        return YEAR_CLOSE, f"year is {first}, the name says {year}"
    return YEAR_WRONG, f"year is {first}, the name says {year}"


# ── episodes ─────────────────────────────────────────────────────────────────
def _regular(episodes):
    return sorted((e for e in episodes if (e.get("season") or 0) > 0), key=lambda e: (e["season"], e["number"]))


def by_absolute(episodes, number) -> Optional[dict]:
    """Episode 63 counted from the very first one."""
    regular = _regular(episodes)
    return regular[number - 1] if 0 < number <= len(regular) else None


_EP_NUMBERS = re.compile(r"(?i)\b(?:s\d{1,2}\s*e\d{1,3}(?:\s*-?\s*e\d{1,3})*|\d{1,2}x\d{2,3}|"
                         r"(?:season|series|episode|ep|part)\s*\d+|e\d{1,3})\b")


def _norm_words(text):
    return re.sub(r"[^\w\s]", " ", str(text).lower().replace("&", " and ")).split()


def episode_title_text(guess, show_name="", only_title=False):
    """The words in a file name that name the episode, without the show's
    name, numbers or release tags: "The.Office.US.S02E01.The.Dundies.720p"
    -> "The Dundies"; "Breaking Bad - Ozymandias.mkv" -> "Ozymandias".
    only_title: words before the episode's number only count after the show's
    name; on their own they are the show's name."""
    raw = guess.raw or {}
    text, before = "", False
    for key in ("episode_title", "alternative_title"):
        v = raw.get(key)
        if isinstance(v, list):
            v = " ".join(str(x) for x in v)
        if v:
            text = str(v)
            break
    if not text:
        v = raw.get("title")
        text, before = " ".join(str(x) for x in v) if isinstance(v, list) else str(v or ""), True
    words = _norm_words(_EP_NUMBERS.sub(" ", text))
    show = [w for w in _norm_words(show_name) if not re.fullmatch(r"(?:19|20)\d\d|us|uk", w)]
    if show and words[:len(show)] == show and len(words) > len(show):   # "The Office US The Dundies"
        words = words[len(show):]
        while len(words) > 1 and re.fullmatch(r"(?:19|20)\d\d|us|uk", words[0]):
            words = words[1:]
    elif before and only_title:
        return ""
    if not words or words == show:
        return ""
    return " ".join(words)


def title_likeness(text, title) -> float:
    """0 to 100: how alike an episode's title in a name and a real one are."""
    a, b = " ".join(_norm_words(text)), " ".join(_norm_words(title))
    if not a or not b:
        return 0
    if a.replace(" ", "") == b.replace(" ", ""):
        return 100
    enough = min(len(a), len(b)) >= 0.5 * max(len(a), len(b))         # one word of a long title proves nothing
    return max(fuzz.ratio(a, b), 0.95 * fuzz.token_set_ratio(a, b) if enough else 0)


def best_episode_title(text, episodes, threshold=82, margin=6):
    """(season, number, score) of the episode whose title best matches text,
    or None when nothing is close or two episodes are about as close
    ("Part 1" vs "Part 2")."""
    scored = [(title_likeness(text, e.get("title", "")), e) for e in episodes if e.get("title")]
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    best, e = scored[0]
    if best < threshold or (len(scored) > 1 and scored[1][0] > best - margin):
        return None
    return int(e["season"]), int(e["number"]), best


def _tag(season, numbers):
    return f"S{season:02d}" + "".join(f"E{n:02d}" for n in numbers)


def find_episode(clue: FileClue, episodes: List[dict], anime: bool, show="", part=None) -> Optional[Episode]:
    """The show's episode a file means, or None when there is no such
    episode. Without numbers it is found by its title; numbers that run on
    across seasons (anime: "- 63") become a season and an episode."""
    text = clue.text(show)
    found = _by_numbers(clue, episodes, anime, part)
    if text and (clue.by_title or not (clue.episodes or clue.date)):
        best = best_episode_title(text, episodes)
        if best:
            s, n, score = best
            title = next(e["title"] for e in episodes if (e["season"], e["number"]) == (s, n))
            return Episode(s, [n], [title], 1.0 if score >= 95 else 0.8,
                           "found by its title" if score >= 95 else f"closest episode title: {title}", True)
        if found and clue.by_title:                # its title wasn't found: the numbers from the name
            found.certain, found.note = 0.6, "no episode has the title in the name"
        return found
    if found and found.titles and text and not clue.date and not found.note:
        if max(title_likeness(text, t) for t in [*found.titles, " ".join(found.titles)]) < 60:
            other = best_episode_title(text, episodes, threshold=95)
            if other and (other[0], [other[1]]) != (found.season, found.numbers) and len(text) > 5:
                found.certain, found.note = 0.7, f"the title in the name is {_tag(other[0], [other[1]])}'s"
    return found


def _by_numbers(clue: FileClue, episodes: List[dict], anime: bool, part=None) -> Optional[Episode]:
    at = {(e["season"], e["number"]): e for e in episodes}
    if clue.date:
        same = [e for e in episodes if e.get("date") == clue.date.isoformat()]
        return Episode(None, [], [e["title"] for e in same if e["title"]]) if same else None
    if not clue.episodes:
        return None
    if part and clue.season in (None, 1):
        spots = [part.place(n) for n in clue.episodes]
        if all(s in at for s in spots) and len({s for s, _ in spots}) == 1:
            s, numbers = spots[0][0], [n for _, n in spots]
            same = numbers == clue.episodes and s == (clue.season or 1)
            return Episode(s, numbers, [at[x]["title"] for x in spots if at[x]["title"]],
                           note="" if same else f"episode {clue.episodes[0]} of this part is {_tag(s, numbers)}")
        if part.season not in (None, 0, 1) and part.season not in {s for s, _ in at}:
            return None                # the part is a later season this list doesn't have, not season 1
    season = clue.season if clue.season is not None else 1
    found = [at.get((season, n)) for n in clue.episodes]
    if all(found):
        return Episode(season, list(clue.episodes), [e["title"] for e in found if e["title"]])
    last = max((n for s, n in at if s == season), default=0)
    if clue.season is None or (anime and season == 1 and min(clue.episodes) > last):
        found = [by_absolute(episodes, n) for n in clue.episodes]
        if all(found) and len({e["season"] for e in found}) == 1:
            s, numbers = found[0]["season"], [e["number"] for e in found]
            return Episode(s, numbers, [e["title"] for e in found if e["title"]],
                           note=f"episode {clue.episodes[0]} overall is {_tag(s, numbers)}")
    return None


class Matcher:
    """Finds candidates in the databases and weighs them.

    A source is a database client with a `name` and titles(kind, text) ->
    [Title], or None when it can't be reached. It may also have
    episode_list(title) -> [{"season", "number", "title", "date"}],
    aliases(title) -> [other names], other_names(text) -> [names of the same
    thing], part(text, title) -> the Part of the show a name stands for,
    by_number(kind, {database: number}) -> the Title with that number, and
    complete(title), which fills in the running time and how well known a film
    is. kinds = ("tv",) says that it isn't a movie database."""

    def __init__(self, sources):
        self.sources = [s for s in sources if s is not None and hasattr(s, "titles")]
        self._searches = {}

    def covers(self, kind) -> bool:
        """Is a database for movies (or for shows) turned on?"""
        return any(("movie" if kind == "movie" else "tv") in getattr(s, "kinds", ("tv", "movie")) for s in self.sources)

    # ── candidates ──
    def search(self, kind, text, last_resort=False) -> Tuple[List[Title], bool]:
        """Every database's answers, the same show merged into one."""
        if (kind, text, last_resort) in self._searches:
            return self._searches[(kind, text, last_resort)], True
        out, answered = [], False
        for source in self.sources:
            if getattr(source, "last_resort", False) != last_resort:
                continue
            hits = self._ask(source, "titles", kind, text)
            if hits is None:
                continue
            answered = True
            for place, t in enumerate(hits):
                t.found = {source.name: (place, len(hits))}
                same = next((o for o in out if same_title(o, t, by_name=source.name not in o.found)), None)
                if same:
                    same.merge(t)
                else:
                    out.append(t)
        if answered:
            self._searches[(kind, text, last_resort)] = out
        return out, answered

    def _ask(self, source, what, *args):
        method = getattr(source, what, None)
        if method is None:
            return None
        try:
            return method(*args)
        except Exception as e:
            log.debug(f"{source.name}.{what}{args!r} failed: {e!r}")
            return None

    def candidates(self, clues: Clues):
        """(titles, the ones found by the first name itself, any answer?)"""
        kind = "movie" if clues.kind == "movie" else "tv"
        out, direct, answered = [], set(), False

        def ask(text, first=False, last_resort=False):
            nonlocal answered
            hits, ok = self.search(kind, text, last_resort)
            answered = answered or ok
            for t in hits:
                same = next((o for o in out if o is t or same_title(o, t)), None)
                if same is None:
                    out.append(t)
                elif same is not t:
                    same.merge(t)
                if first:
                    direct.add(id(same or t))

        def good():
            return any(title_evidence(clues.titles, t)[0] >= 2.4 and year_evidence(clues.year, t)[0] >= WHILE_RUNNING
                       for t in out)
        for source in self.sources if clues.ids else ():     # the name has its number: no need to search
            t = self._ask(source, "by_number", kind, clues.ids)
            same = t and next((o for o in out if same_title(o, t)), None)
            if same:
                same.merge(t)
            elif t:
                out.append(t)
                direct.add(id(t))
        if good():
            return out, direct, True
        for i, text in enumerate(clues.titles):
            ask(text, not i)
            if good():
                return out, direct, answered
        # Nothing fits yet: the names an anime also has, then a shorter name
        extra = []
        for text in clues.titles[:2]:
            for source in self.sources:
                extra += (self._ask(source, "other_names", text) or [])[:3]
        for text in clues.titles[:1]:
            extra += shorter(text)
        for text in dict.fromkeys(extra):
            ask(text)
            if good():
                return out, direct, answered
        for text in clues.titles[:1]:
            ask(text, last_resort=True)
        return out, direct, answered

    # ── evidence ──
    def episodes(self, t: Title) -> List[dict]:
        if t.episodes is None:
            t.episodes = next((e for e in (self._ask(s, "episode_list", t) for s in self.sources) if e), [])
        return t.episodes

    def _second_list(self, t: Title) -> List[dict]:
        """The episodes as the next database numbers them (specials, or
        seasons counted 1, 2, 3 where the first one uses years)."""
        lists = [e for e in (self._ask(s, "episode_list", t) for s in self.sources) if e]
        return lists[1] if len(lists) > 1 else []

    def _learn_names(self, t: Title):
        if not t.aliases_known:
            t.aliases_known = True
            for source in self.sources:
                for n in self._ask(source, "aliases", t) or []:
                    if n and n != t.name and n not in t.names:
                        t.names.append(n)

    def _basic(self, clues: Clues, t: Title, direct) -> Scored:
        s = Scored(t)
        s.fits, why = title_evidence(clues.titles, t, id(t) in direct, clues.year)
        s.add(s.fits, why)
        s.add(*year_evidence(clues.year, t))
        if clues.country and t.country:
            right = clues.country == t.country
            s.add(COUNTRY_RIGHT if right else COUNTRY_WRONG, f"{'' if right else 'not '}the {country_name(clues.country)} version")
        numbers = [str(t.ids[db]) == str(clues.ids[db]) for db in clues.ids if t.ids.get(db)]
        if numbers:
            s.add(SAME_NUMBER if any(numbers) else OTHER_NUMBER,
                  "the name has its database number" if any(numbers) else "the name has another title's database number")
        s.add(POPULAR * t.popularity)
        if sum(1 for p, _ in t.found.values() if p == 0) > 1:
            s.add(BOTH_DATABASES)
        elif t.kind == "tv" and len({"tvmaze", "imdb", "tvdb", "tmdb"} & set(t.ids)) < 2 and len(self.sources) > 1:
            s.add(ONE_DATABASE)
        if clues.kind == "anime" and not t.anime:
            s.add(NOT_ANIME)
        return s

    def find_files(self, clues: Clues, t: Title) -> List[Optional[Episode]]:
        """Which episode of the show each file is."""
        eps = self.episodes(t)
        if not eps:
            return [None] * len(clues.files)
        part = next((p for text in clues.titles[:2] for s in self.sources if (p := self._ask(s, "part", text, t))), None)
        anime = t.anime or clues.kind == "anime" or clues.runs_on
        found = [find_episode(f, eps, anime, t.name, part) for f in clues.files]
        if None in found:
            other = self._second_list(t)
            found = [e or (find_episode(f, other, False, t.name, part) if other else None)
                     for f, e in zip(clues.files, found)]
        return found

    def _with_episodes(self, clues: Clues, s: Scored):
        s.files = self.find_files(clues, s.title)
        if not self.episodes(s.title):
            s.add(EPISODES_UNKNOWN)
            return
        years = [e["date"][:4] for e in self.episodes(s.title) if e.get("date")]
        first = str(s.title.year)
        if clues.year and first.isdigit() and years and int(clues.year) > int(max(years)) + 1 > int(first):
            s.add(YEAR_WRONG, f"it ended in {max(years)}, the name says {clues.year}")
        aired = next((y for f in clues.files if (y := getattr(f.guess, "aired", None))), None)
        if aired and years:
            when = int(min(years)), int(max(years))
            if not when[0] - 1 <= int(aired) <= when[1] + 1:
                s.add(NOT_AIRED_THEN, f"it didn't air in {aired}")
            elif when[1] - when[0] <= 2:
                s.add(AIRED_THEN, f"it aired in {aired}")
        there = sum(1 for e in s.files if e)
        n = len(clues.files)
        if there == n:
            s.add(EPISODES_EXIST, ("the episode exists" if n == 1 else "both episodes exist" if n == 2 else f"all {n} episodes exist")
                  if not any(e.by_title for e in s.files) else "")
        elif n:
            s.add(EPISODES_MISSING * (1 - there / n),
                  "it has no such episode" if n == 1 else f"{n - there} of {n} episodes don't exist")
        fits = other = close = 0
        for f, e in zip(clues.files, s.files):
            text = f.text(s.title.name) if e and e.titles else ""
            if text:
                like = max(title_likeness(text, x) for x in [*e.titles, " ".join(e.titles)])
                if like >= 80:
                    fits += 1
                    close += 0.5 + (like - 80) / 40              # 80: half the evidence, 100: all of it
                elif text != "pilot":              # (any show's first episode is called that)
                    other += 1
        if fits:
            s.add(EPISODE_TITLE_RIGHT * close / (fits + other), "episode title matches")
        elif other:
            s.add(EPISODE_TITLE_OTHER)

    def runtime(self, clues: Clues, s: Scored):
        lengths = sorted(f.minutes for f in clues.files if f.minutes)
        if not lengths:
            return
        if not s.title.runtime:
            for source in self.sources:
                self._ask(source, "complete", s.title)
        if not s.title.runtime:
            return
        ratio = lengths[len(lengths) // 2] / s.title.runtime
        if clues.kind != "movie":                      # a show's slot includes the adverts; episodes can be joined
            if ratio < 0.4 or ratio > 2.6:
                s.add(RUNTIME_WRONG / 2, "its length doesn't fit")
        elif 0.93 <= ratio <= 1.07:
            s.add(RUNTIME_RIGHT, "length matches")
        elif ratio < 0.7 or ratio > 1.6:
            s.add(FAR_TOO_SHORT if ratio < 0.35 else RUNTIME_WRONG, "its length doesn't fit")

    # ── the answer ──
    def match(self, clues: Clues) -> Result:
        titles, direct, answered = self.candidates(clues)

        def rank():
            ranked = [self._basic(clues, t, direct) for t in titles]
            exact = any(s.fits >= EXACT for s in ranked)
            partly = [words(s.title.name) for s in ranked if 0 < s.fits < EXACT]
            for s in ranked:
                if exact and s.fits < EXACT:
                    s.add(EXACT_ELSEWHERE, "another title is exactly the name in the file")
                w = words(s.title.name)
                if s.fits < EXACT and any(len(p) < len(w) and w[:len(p)] == p for p in partly):
                    s.add(ABOUT_ANOTHER)
            ranked.sort(key=lambda s: -s.score)
            return ranked, [s for s in ranked[:5] if s.score > ranked[0].score - 5.5]
        ranked, near = rank()
        # A name that doesn't fit may still be one of the title's other names
        if near and title_evidence(clues.titles, near[0].title)[0] < 2.4:
            for s in near:
                self._learn_names(s.title)
            ranked, near = rank()
        if clues.kind != "movie" and any(not t.title.ids.get("tvmaze") for t in near):
            for s in near:
                self.episodes(s.title)         # (also completes its names, year and country)
            ranked, near = rank()
        for s in near:
            if clues.kind != "movie":
                self._with_episodes(clues, s)
            self.runtime(clues, s)
        near.sort(key=lambda s: -s.score)
        if near and clues.kind == "movie" and not clues.release:
            best = near[0]                     # "Graduation Day 2015.mp4": there is such a film, but who has it?
            for source in self.sources if not best.title.known else ():
                self._ask(source, "complete", best.title)
            if not best.title.known:
                best.add(HARDLY_KNOWN, "hardly anyone knows this film")
                near.sort(key=lambda s: -s.score)
        ranked = near + [s for s in ranked if s not in near]
        none = NONE_OF_THESE
        if clues.kind == "movie":
            none += 0 if clues.year else NO_YEAR_MOVIE
            none += 0 if clues.release or clues.year else NO_RELEASE_TAGS
        elif not (clues.release or clues.year or any(f.season is not None or f.date for f in clues.files)):
            none += ONLY_A_NUMBER
        weights = [math.exp(min(s.score, 50)) for s in ranked]
        total = sum(weights) + math.exp(none)
        for s, w in zip(ranked, weights):
            s.chance = w / total
        return Result(ranked, math.exp(none) / total, answered)


def same_title(a: Title, b: Title, by_name=True) -> bool:
    """The same show or movie from two databases?"""
    shared = [k for k in a.ids if k in b.ids]
    if shared:
        return any(a.ids[k] == b.ids[k] for k in shared)
    return by_name and bool(a.year) and a.year == b.year and bool(
        {key(n) for n in [a.name, *a.names]} & {key(n) for n in [b.name, *b.names]})


def shorter(text: str) -> List[str]:
    """Less of a title to search with, when all of it finds nothing: without
    what is in brackets, and the parts on either side of a dash."""
    out = []
    bare = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*", " ", text).strip()
    if bare and bare != text:
        out.append(bare)
    parts = [p.strip() for p in re.split(r"\s+[-–:~]\s+|:\s+", bare or text) if len(p.strip()) > 2]
    if len(parts) > 1:
        out += [parts[0], parts[-1]]
    w = (bare or text).split()
    if len(w) > 3:
        out.append(" ".join(w[:-1]))
    return [t for t in dict.fromkeys(out) if t != text]
