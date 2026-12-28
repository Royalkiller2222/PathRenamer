"""Which show or movie is it: the matcher weighs every clue, says how sure it
is and why, and asks when it can't tell. Everything runs on made-up databases."""
import gzip
from pathlib import Path

import pytest

import core
from conftest import FakeResponse, FakeSession, fake_maze
from mediainfo import MediaInfo

TEN = [(1, n, f"Chapter {n}") for n in range(1, 11)]
US = {"country": {"name": "United States", "code": "US"}}
UK = {"country": {"name": "United Kingdom", "code": "GB"}}


class Movies:
    """A made-up movie database: (name, year, popularity[, other names])."""
    name = "tmdb"

    def __init__(self, *movies, minutes=None, known=()):
        self.movies, self.minutes, self.known = movies, minutes or {}, known

    def titles(self, kind, text):
        words = text.lower().split()
        return [self._title(i) for i, m in enumerate(self.movies)
                if kind == "movie" and any(w in " ".join([m[0], *(m[3] if len(m) > 3 else [])]).lower() for w in words)]

    def _title(self, i):
        name, year, popularity, *names = self.movies[i]
        return core.Title("movie", name, str(year), ids={"tmdb": i + 1}, popularity=popularity,
                          names=list(names[0]) if names else [])

    def title_by_id(self, movie_id, kind):
        return self._title(int(movie_id) - 1)

    def complete(self, t):
        t.runtime = self.minutes.get(t.name, 0)
        t.known = t.name in self.known


def engine(*shows, movies=(), minutes=None, known=(), anidb=None, **cfg):
    return core.MatchEngine({**core.DEFAULTS, **cfg}, tvmaze=fake_maze(*shows) if shows else None, anidb=anidb,
                            tmdb=Movies(*movies, minutes=minutes, known=known) if movies else None)


def match(e, name, kind="tv"):
    return e.match(Path(name), kind)


def sure(cand):
    return not cand.error and cand.confidence >= core.SURE


# ── the show ──
def test_the_year_tells_a_remake_from_the_original():
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN),
               dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN))
    old, new = (match(e, f"Galaxy.Patrol.{y}.S01E02.720p.mkv") for y in (1978, 2004))
    assert (old.year, new.year) == ("1978", "2004") and sure(old) and sure(new)
    assert "year 1978 matches" in old.reason


def test_two_equal_shows_are_asked_about():
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN),
               dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN))
    c = match(e, "Galaxy.Patrol.S01E02.720p.mkv")
    assert not sure(c) and c.reason.startswith("Could also be Galaxy Patrol")


def test_the_country_in_the_name_counts():
    e = engine(dict(id=1, name="Night Desk", year=2001, episodes=TEN, network=UK),
               dict(id=2, name="Night Desk", year=2005, episodes=TEN, network=US))
    uk, us = match(e, "Night.Desk.UK.S01E02.mkv"), match(e, "Night.Desk.US.S01E02.mkv")
    assert (uk.year, us.year) == ("2001", "2005") and sure(uk) and sure(us)
    assert "the UK version" in uk.reason


def test_a_wrong_year_or_a_missing_episode_is_never_sure():
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, ended="1980-01-01", episodes=TEN))
    assert not sure(match(e, "Galaxy.Patrol.2019.S01E02.mkv"))
    c = match(e, "Galaxy.Patrol.S03E02.mkv")
    assert not sure(c) and ("no such episode" in c.reason or "has no S03E02" in c.reason)


def test_files_of_one_show_are_weighed_together():
    """Both shows have an episode 3; only one of them has an episode 9."""
    e = engine(dict(id=1, name="Harbor", year=1999, weight=95, episodes=TEN[:4]),
               dict(id=2, name="Harbor", year=2015, weight=60, episodes=TEN))
    files = [Path(f"Harbor.S01E{n:02d}.720p.mkv") for n in range(1, 11)]
    alone = match(e, str(files[2]))
    e.plan(files, "tv")
    together = [e.match(f, "tv") for f in files]
    assert alone.year == "1999" and not sure(alone)
    assert {c.year for c in together} == {"2015"} and all(map(sure, together))


def test_the_episode_title_decides_between_same_named_shows():
    other = [(1, n, f"The Long Way {n}") for n in range(1, 11)]
    e = engine(dict(id=1, name="Harbor", year=1999, episodes=TEN), dict(id=2, name="Harbor", year=2015, episodes=other))
    c = match(e, "Harbor - S01E04 - The Long Way 4.mkv")
    assert c.year == "2015" and sure(c) and "Episode title matches" in c.reason


def test_another_name_of_the_show_is_known():
    e = engine(dict(id=1, name="Money Robbery", year=2017, finds="papel", aliases=["La Casa de Papel"], episodes=TEN))
    c = match(e, "La.Casa.de.Papel.S01E02.1080p.mkv")
    assert c.title == "Money Robbery" and sure(c)


def test_a_year_after_the_episode_is_when_it_aired():
    long_ago, lately = ([(*x, f"{y}-01-{x[1]:02d}") for x in TEN] for y in (1978, 2004))
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, episodes=long_ago),
               dict(id=2, name="Galaxy Patrol", year=2004, episodes=lately))
    assert match(e, "Galaxy.Patrol.S01E02.2004.720p.mkv").year == "2004"
    assert match(e, "Galaxy.Patrol.S01E02.1978.720p.mkv").year == "1978"


def test_a_little_known_show_needs_more_than_a_number():
    e = engine(dict(id=1, name="Gameplay", year=2009, weight=40, episodes=TEN))
    assert not sure(match(e, "gameplay 01.mkv")) and sure(match(e, "Gameplay.S01E01.mkv"))


def test_nothing_found_keeps_the_name_and_asks():
    c = match(engine(dict(id=1, name="Harbor", year=1999, episodes=TEN)), "Totally.Unknown.S01E02.mkv")
    assert not sure(c) and c.title == "Totally Unknown" and "Nothing found" in c.reason


# ── movies ──
def test_movies_by_year_and_other_names():
    e = engine(movies=[("Harbor Lights", 1960, .3), ("Harbor Lights", 2016, .5), ("Parasite", 2019, .9, ["Gisaengchung"])])
    assert match(e, "Harbor.Lights.1960.1080p.mkv", "movie").year == "1960"
    c = match(e, "Gisaengchung.2019.1080p.mkv", "movie")
    assert c.title == "Parasite" and sure(c)
    assert not sure(match(e, "Harbor.Lights.1080p.mkv", "movie"))        # which one?


def test_a_movie_that_almost_has_the_name_is_not_taken():
    e = engine(movies=[("Some Harbor", 1998, .9), ("Some Harbors", 1998, .05)])
    c = match(e, "Some.Harbors.1998.DVDRip.mkv", "movie")
    assert c.title == "Some Harbors" or not sure(c)


def test_the_maker_in_front_of_a_title_is_optional():
    e = engine(movies=[("Ada Brook's Harbor Lights", 2016, .5)])
    assert sure(match(e, "Harbor.Lights.2016.1080p.mkv", "movie"))


def test_a_home_video_with_the_name_of_an_unknown_film_is_asked_about():
    """There is a film "Graduation Day" (2015). Hardly anyone has it; many have
    a video of a graduation day in 2015."""
    e = engine(movies=[("Harbor Trip", 2015, .5), ("Harbor Lights", 2016, .9)], known={"Harbor Lights"})
    assert not sure(match(e, "Harbor Trip 2015.mp4", "movie"))
    assert sure(match(e, "Harbor.Trip.2015.1080p.BluRay.mkv", "movie"))
    assert sure(match(e, "Harbor Lights 2016.mp4", "movie"))


def test_without_a_movie_database_the_name_is_enough():
    """The user turned them off; TVmaze is still on, but knows no movies."""
    e = engine(dict(id=1, name="Harbor", year=1999, episodes=TEN))
    c = match(e, "Heat.1995.1080p.BluRay.x264.mkv", "movie")
    assert sure(c) and c.dest_rel == "Heat (1995)/Heat (1995) 1080p H.264.mkv" and "no movie database" in c.reason


def test_the_length_of_the_video_counts(monkeypatch):
    e = engine(movies=[("Harbor Lights", 2016, .5)], minutes={"Harbor Lights": 120})
    info = MediaInfo()
    monkeypatch.setattr(e, "media_info", lambda path: info)
    info.minutes = 118
    good = match(e, "Harbor.Lights.2016.mkv", "movie").confidence
    e._results.clear()
    info.minutes = 3                                       # a trailer or a sample
    assert good > core.SURE > match(e, "Harbor.Lights.2016.mkv", "movie").confidence


# ── anime ──
@pytest.fixture
def anidb(tmp_path, monkeypatch):
    """AniDB with a show whose three seasons are titles of their own."""
    lang = 'xml:lang="x-jat" type="main"'
    titles = "".join(f'<anime aid="{i}"><title {lang}>{n}</title></anime>'
                     for i, n in enumerate(["Hanafuda", "Hanafuda 2", "Hanafuda Final"], 1))
    seasons = ('<anime anidbid="1" tvdbid="77" defaulttvdbseason="1"/>'
               '<anime anidbid="2" tvdbid="77" defaulttvdbseason="2"/>'
               '<anime anidbid="3" tvdbid="77" defaulttvdbseason="3" episodeoffset="2"/>')
    for const, xml in (("TITLES_CACHE", f"<animetitles>{titles}</animetitles>"),
                       ("SEASONS_CACHE", f"<anime-list>{seasons}</anime-list>")):
        path = tmp_path / f"{const}.xml.gz"
        path.write_bytes(gzip.compress(xml.encode()))
        monkeypatch.setattr(core, const, path)
    return core.AniDBClient()


HANAFUDA = dict(id=9, name="Hanafuda", year=2011, genres=["Anime"], externals={"thetvdb": 77},
                episodes=[(s, n, f"Card {s}-{n}") for s in (1, 2, 3) for n in range(1, 13)])


@pytest.mark.parametrize("name, tag", [
    ("[Group] Hanafuda - 05 [1080p].mkv", "S01E05"),
    ("[Group] Hanafuda 2 - 05 [1080p].mkv", "S02E05"),              # AniDB's second title is season 2
    ("[Group] Hanafuda Final - 05 [1080p].mkv", "S03E07"),          # starts at the third episode of season 3
    ("[Group] Hanafuda - 30 [1080p].mkv", "S03E06"),                # counted from the very first episode
    ("Hanafuda.S02E03.1080p.mkv", "S02E03")])
def test_anime_numbers_become_seasons(anidb, name, tag):
    e = engine(HANAFUDA, anidb=anidb)
    assert list(e.sort_types([Path(name)])) == ["anime"]
    c = match(e, name, "anime")
    assert tag in c.dest_rel and c.title == "Hanafuda" and sure(c)


def test_auto_tells_shows_movies_and_anime_apart(anidb):
    e = engine(HANAFUDA, dict(id=1, name="Harbor", year=1999, episodes=TEN), anidb=anidb,
               movies=[("Apollo 7", 1995, .8), ("Harbor Lights", 2016, .5)])
    files = [Path(n) for n in ("Hanafuda (2011) - 05.mkv", "Harbor.S01E03.mkv", "Harbor - Chapter 3.mkv",
                               "Apollo 7 (1995) [1080p].mkv", "Harbor.Lights.2016.1080p.mkv")]
    assert e.sort_types(files) == {"anime": files[:1], "tv": files[1:3], "movie": files[3:]}
    assert list(e.sort_types(files[:1], "tv")) == ["tv"]            # a type that was chosen stays


def test_anime_without_a_folder_goes_to_the_tv_shows(anidb):
    e = engine(HANAFUDA, anidb=anidb, root_tv="/tv")
    assert list(e.sort_types([Path("Hanafuda - 05.mkv")])) == ["tv"]


# ── remembered picks ──
def test_a_pick_is_remembered_for_the_same_name(tmp_path):
    shows = [dict(id=1, name="Harbor", year=1999, episodes=TEN), dict(id=2, name="Harbor", year=2015, episodes=TEN)]
    first = engine(*shows)
    first.remember(Path("Harbor.S01E01.mkv"), "tv", "Harbor", ("tvmaze", 1))
    later = engine(*shows)                                          # the next time the app is started
    c = match(later, "Harbor.S01E07.1080p.mkv")
    assert c.year == "1999" and sure(c) and c.reason.startswith("You chose this show before")
    assert not match(later, "Harbor.2015.S01E07.mkv").reason.startswith("You chose")    # another name


# ── the databases ──
def test_tvmaze_is_asked_again_when_it_is_busy(monkeypatch):
    waits, answers = [], [FakeResponse(429), FakeResponse(429), FakeResponse(200, json=[{"show": {"id": 1, "name": "Harbor"}}])]
    monkeypatch.setattr(core.time, "sleep", waits.append)
    client = core.TVMazeClient()
    client.s = FakeSession({("GET", "https://api.tvmaze.com/search/shows"): lambda **k: answers.pop(0)})
    assert [t.name for t in client.titles("tv", "harbor")] == ["Harbor"] and len(waits) == 2


def test_tmdb_answers_become_titles(monkeypatch):
    client = core.TMDBClient("key")
    pages = {"/search/movie": {"results": [{"id": 5, "title": "Parasite", "original_title": "Gisaengchung",
                                            "release_date": "2019-05-30", "popularity": 80, "genre_ids": [35]}]},
             "/movie/5": {"id": 5, "title": "Parasite", "release_date": "2019-05-30", "runtime": 133, "imdb_id": "tt1"},
             "/tv/7": {"id": 7, "name": "Harbor", "season/1": {"episodes": [
                 {"season_number": 1, "episode_number": 1, "name": "Pilot", "air_date": "2020-01-01"}]}}}
    monkeypatch.setattr(client, "_get", lambda ep, **p: pages.get(ep))
    t = client.titles("movie", "gisaengchung")[0]
    assert (t.name, t.year, t.names, t.selected_id) == ("Parasite", "2019", ["Gisaengchung"], ("tmdb", 5))
    client.complete(t)
    assert t.runtime == 133 and t.ids["imdb"] == "tt1"
    assert client.episode_list(core.Title("tv", "Harbor", ids={"tmdb": 7})) == [
        {"season": 1, "number": 1, "title": "Pilot", "date": "2020-01-01"}]
    assert client.titles("tv", "nothing") is None                  # not reached: not the same as "not found"


def test_tvdb_answers_become_titles(monkeypatch):
    client = core.TVDBClient("key", session=FakeSession({
        ("POST", client_url("/login")): FakeResponse(200, json={"data": {"token": "t"}}),
        ("GET", client_url("/search")): FakeResponse(200, json={"data": [
            {"tvdb_id": "77", "name": "花札", "year": "2011", "translations": {"eng": "Hanafuda"},
             "remote_ids": [{"id": "tt9"}]}]})}))
    t, = client.titles("tv", "hanafuda")
    assert (t.name, t.names, t.ids) == ("Hanafuda", ["花札"], {"tvdb": 77, "imdb": "tt9"})


def client_url(path):
    return core.TVDBClient.BASE + path


# ── the show's number in the name ──
def test_the_number_in_the_name_says_which_show():
    shows = [dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN, externals={"thetvdb": 11}),
             dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN, externals={"thetvdb": 22, "imdb": "tt0000022"})]
    e = engine(*shows)
    for name in ("Galaxy Patrol {tvdb-22}/S01E02.mkv", "Galaxy Patrol [tvdbid-22]/Season 01/Galaxy Patrol S01E02.mkv",
                 "Sternenpatrouille {imdb-tt0000022}/Season 01/S01E02.mkv"):
        c = match(e, name)
        assert (c.year, c.reason.split(",")[0]) == ("2004", "The name has its database number") and sure(c)
    assert not sure(match(engine(*shows), "Galaxy Patrol/S01E02.mkv"))       # without it, two shows fit
    assert "{tvdb-22}/S01E02" not in str(e.tvmaze.searches)


def test_a_number_alone_is_enough():
    """"tt0000022/S01E02.mkv" has no title, but says exactly which show it is."""
    e = engine(dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN, externals={"thetvdb": 22, "imdb": "tt0000022"}))
    for name in ("{tvdb-22}/S01E02.mkv", "tt0000022/Season 01/S01E02.mkv"):
        c = match(e, name)
        assert (c.title, c.year, c.episodes) == ("Galaxy Patrol", "2004", [2]) and sure(c)
    assert match(e, "{tvdb-99}/S01E02.mkv").error == "No title found in the file or folder name"        # nobody knows that one


def test_the_number_wins_over_an_earlier_choice(tmp_path):
    """Two shows with one name: the choice was made for files without a number."""
    shows = [dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN, externals={"thetvdb": 11}),
             dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN, externals={"thetvdb": 22})]
    e = engine(*shows)
    e.remember(Path("Galaxy Patrol S01E01.mkv"), "tv", "Galaxy Patrol", ("tvmaze", 2))
    assert match(e, "Galaxy Patrol S01E02.mkv").year == "2004"
    numbered = "Galaxy Patrol {tvdb-11}/Season 01/Galaxy Patrol S01E02.mkv"
    assert match(e, numbered).year == "1978"
    e.remember(Path(numbered), "tv", "Galaxy Patrol", ("tvmaze", 2))                    # but the user may know better
    assert match(e, numbered).year == "2004"


def test_a_wrong_number_does_not_beat_the_title_and_the_year():
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN, externals={"thetvdb": 11}),
               dict(id=2, name="Harbor Lights", year=2004, episodes=TEN, externals={"thetvdb": 22}))
    assert match(e, "Harbor Lights (2004) {tvdb-11}/Season 01/Harbor Lights S01E02.mkv").title == "Harbor Lights"


def test_files_with_different_numbers_are_different_shows():
    e = engine(dict(id=1, name="Galaxy Patrol", year=1978, episodes=TEN, externals={"thetvdb": 11}),
               dict(id=2, name="Galaxy Patrol", year=2004, episodes=TEN, externals={"thetvdb": 22}))
    files = [Path("a/Galaxy Patrol {tvdb-11}/S01E01.mkv"), Path("b/Galaxy Patrol {tvdb-22}/S01E01.mkv")]
    assert len(e.plan(files, "tv")) == 2 and [e.match(f, "tv").year for f in files] == ["1978", "2004"]


# ── answers don't stay forever ───────────────────────────────────────
@pytest.mark.parametrize("make", [core.TVMazeClient, core.CinemetaClient, lambda: core.TMDBClient("key"),
                                  lambda: core.TVDBClient("key")])
def test_answers_are_kept_for_an_hour(monkeypatch, make):
    """PathRenamer can run for weeks: a new episode must be found without a restart."""
    now, asked = [1000.0], []

    class Session:
        def get(self, url, **kw):
            asked.append(url)
            return FakeResponse(json={"answer": len(asked)})

        def post(self, url, **kw):
            return FakeResponse(json={"data": {"token": "t"}})
    monkeypatch.setattr(core.Recent, "clock", staticmethod(lambda: now[0]))
    client = make()
    client.s = Session()
    assert [client._get("/shows/1") for _ in range(3)] == [{"answer": 1}] * 3
    now[0] += 3601
    assert client._get("/shows/1") == {"answer": 2} and len(asked) == 2
    now[0] += 7201
    client._get("/shows/2")
    assert len(client._cache) == 1               # old answers don't pile up


def test_the_lists_of_anime_are_read_again(monkeypatch, tmp_path):
    names = tmp_path / "titles.xml.gz"
    monkeypatch.setattr(core, "TITLES_CACHE", names)
    monkeypatch.setattr(core, "SEASONS_CACHE", tmp_path / "seasons.xml.gz")
    monkeypatch.setattr(core, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(core.requests, "get", lambda *a, **k: FakeResponse(500))
    now = [2_000_000_000.0]
    monkeypatch.setattr(core.time, "time", lambda: now[0])

    def write(*titles):
        xml = "".join(f'<anime aid="{i}"><title type="main">{t}</title></anime>' for i, t in enumerate(titles, 1))
        names.write_bytes(gzip.compress(f"<animetitles>{xml}</animetitles>".encode()))
    a = core.AniDBClient()
    assert a._find("Galaxy Patrol") == []        # no connection yet
    write("Galaxy Patrol")
    assert a._find("Galaxy Patrol") == []        # (doesn't try again at once)
    now[0] += 3601
    assert a._find("Galaxy Patrol") == [1]
    write("Galaxy Patrol", "Harbor Lights")
    assert a._find("Harbor Lights") == []
    now[0] += 86401
    assert a._find("Harbor Lights") == [2]


def test_two_windows_remember_choices_side_by_side(tmp_path):
    """Check My Library stays open next to the main window, with an engine of its own."""
    first, second = core.Choices(tmp_path / "choices.json"), core.Choices(tmp_path / "choices.json")
    first.remember("tv", "Show A", None, "Show A (US)", ("tvmaze", 1))
    second.remember("tv", "Show B", None, "Show B", ("tvmaze", 2))
    kept = core.Choices(tmp_path / "choices.json")
    assert kept.get("tv", "Show A", None) == ("Show A (US)", ("tvmaze", 1))
    assert kept.get("tv", "Show B", None) == ("Show B", ("tvmaze", 2))
