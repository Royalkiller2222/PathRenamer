"""A file whose name says nothing is found by its fingerprint: OpenSubtitles
says which movie or episode subtitles were made for this exact file. (Offline:
a stand-in answers like OpenSubtitles.) Never sure, because people upload
subtitles for the wrong video too."""
import pytest
import requests

import core
from conftest import FakeResponse, FakeSession, fake_maze
from mediainfo import MediaInfo
from opensubs import API_URL, OpenSubtitlesClient, OpenSubtitlesError, opensubtitles_hash
from test_matcher import Movies

SHOW = dict(id=1, name="Galaxy Patrol", year=2004, episodes=[(2, n, f"Chapter {n}") for n in range(1, 11)],
            externals={"imdb": "tt0000042", "thetvdb": 7})
FILM = ("Harbor Lights", 1999, 0.5)


def movie(title="Harbor Lights", year=1999, imdb=77, tmdb=1, match=True):
    return {"attributes": {"moviehash_match": match, "feature_details": {
        "feature_type": "Movie", "title": title, "year": year, "imdb_id": imdb, "tmdb_id": tmdb,
        "movie_name": f"{year} - {title}"}}}


def episode(number=5, season=2, title="Galaxy Patrol", imdb=42, match=True):
    return {"attributes": {"moviehash_match": match, "feature_details": {
        "feature_type": "Episode", "title": f"Chapter {number}", "year": 2006, "imdb_id": 4200 + number, "tmdb_id": 9,
        "season_number": season, "episode_number": number, "parent_title": title, "parent_imdb_id": imdb,
        "parent_tmdb_id": 8}}}


class Films(Movies):
    def title_by_id(self, movie_id, kind):
        return super().title_by_id(movie_id, kind) if kind == "movie" else None


class Library:
    """Videos on disk, and what OpenSubtitles knows them as."""
    def __init__(self, folder):
        self.folder, self.known, self.made = folder, {}, 0
        self.session = FakeSession({("GET", f"{API_URL}/subtitles"): self.answer})
        self.client = OpenSubtitlesClient("app-key", app_version="1.8.0", session=self.session)
        self.client.PAUSE = 0

    def answer(self, params, **kw):
        return FakeResponse(json={"data": self.known.get(dict(params)["moviehash"], [])})

    def video(self, name, *subtitles):
        self.made += 1
        f = self.folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(bytes([self.made]) * 200_000)
        self.known[opensubtitles_hash(f)] = list(subtitles)
        return f

    def engine(self, minutes=None, films=(FILM,), **cfg):
        e = core.MatchEngine({**core.DEFAULTS, **cfg}, tvmaze=fake_maze(SHOW), fingerprints=self.client,
                             tmdb=Films(*films, minutes={FILM[0]: 100}))
        e.media_info = lambda path: MediaInfo(minutes=minutes) if minutes else None
        return e


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "downloads")


# ── asking OpenSubtitles ──
def test_only_the_fingerprint_is_sent(library):
    f = library.video("My Private Name.mkv", movie())
    known = library.client.identify(f)
    assert (known.is_episode, known.title, known.year, known.ids) == \
        (False, "Harbor Lights", 1999, {"imdb": "tt0000077", "tmdb": 1})
    (method, url, kw), = library.session.calls
    assert kw["params"] == [("moviehash", opensubtitles_hash(f))] and "Private" not in str(kw)
    library.client.identify(f)
    assert len(library.session.calls) == 1                       # asked once


def test_an_episode_is_named_after_its_show(library):
    known = library.client.identify(library.video("a.mkv", episode(5)))
    assert (known.is_episode, known.title, known.season, known.episode, known.ids) == \
        (True, "Galaxy Patrol", 2, 5, {"imdb": "tt0000042", "tmdb": 8})


def test_most_subtitles_must_agree(library):
    ask = library.client.identify
    most = ask(library.video("a.mkv", movie(), movie(), movie("Other Film", 2001, 88)))
    assert (most.title, most.uploads, most.of) == ("Harbor Lights", 2, 3)
    assert ask(library.video("b.mkv", movie(), movie("Other Film", 2001, 88))) is None
    assert ask(library.video("c.mkv", movie(match=False))) is None         # not made for this file
    assert ask(library.video("d.mkv", episode(0), episode(5, season=None), {"attributes": {}})) is None
    assert ask(library.video("e.mkv")) is None


def test_a_real_answer_with_five_titles_for_one_file(library):
    """What OpenSubtitles really has for the fingerprint 8e245d9679d31e12."""
    answer = [episode(1, 2, "Vikings", 2306299), episode(2, 5, "Futurama", 149460), movie("Island", 2004, 449986, None),
              *[movie("Breakin'", 1984, 86998, 15259)] * 4, *[movie("The Sea Inside", 2004, 369702, 1913)] * 2,
              *[movie("Breakin' 2: Electric Boogaloo", 1984, 86999, 17464)] * 2]
    assert library.client.identify(library.video("a.mkv", *answer)) is None


def test_files_without_a_real_fingerprint_are_not_looked_up(library):
    small, empty = library.folder / "small.mkv", library.folder / "downloading.mkv"
    library.folder.mkdir()
    small.write_bytes(b"x" * 1000)
    empty.write_bytes(bytes(200_000))                           # nothing downloaded yet: all zeros
    assert library.client.identify(small) is None and library.client.identify(empty) is None
    assert library.session.calls == []


# ── matching ──
NAMELESS = "3f2a9c7e5b1d4e6f8a0b.mkv"


@pytest.mark.parametrize("name", [NAMELESS, "a8f3k2b1c9d.mkv", "00001.m2ts"])
def test_a_nameless_movie_is_found_but_never_sure(library, name):
    c = library.engine().match(library.video(name, movie(), movie()), "movie")
    assert not c.error and (c.title, c.year) == ("Harbor Lights", "1999")
    assert core.LOOSE <= c.confidence < core.SURE
    assert c.reason == "Found by the file's fingerprint: 2 subtitles on OpenSubtitles were made for this exact file"
    assert c.others[0]["title"] == "Harbor Lights"


def test_a_nameless_episode_is_found_with_its_number_and_title(library):
    c = library.engine().match(library.video(NAMELESS, episode(5)), "tv")
    assert not c.error and (c.title, c.year, c.season, c.episodes) == ("Galaxy Patrol", "2004", 2, [5])
    assert "S02E05 - Chapter 5" in c.dest_rel and core.LOOSE <= c.confidence < core.SURE


def test_a_length_that_fits_is_said_and_one_that_does_not_rules_it_out(library):
    f = library.video(NAMELESS, movie())
    assert library.engine(minutes=101).match(f, "movie").reason.endswith(", and its length fits")
    assert library.engine(minutes=24).match(f, "movie").error             # a cartoon with a film's subtitles


def test_an_episode_the_show_does_not_have_is_not_believed(library):
    c = library.engine().match(library.video(NAMELESS, episode(5, season=9)), "tv")
    assert c.confidence < core.LOOSE and "has no S09E05" in c.reason


def test_a_name_that_is_found_is_never_looked_up(library):
    c = library.engine().match(library.video("Galaxy.Patrol.S02E03.720p.mkv", episode(5)), "tv")
    assert c.episodes == [3] and c.confidence >= core.SURE and library.session.calls == []


def test_a_name_with_another_number_lowers_the_trust(library):
    e = library.engine()
    same, other, double = (e.match(library.video(n, episode(5)), "tv") for n in
                           ("S02E05.mkv", "S02E08.mkv", "x/S02E05E06.mkv"))
    assert same.episodes == [5] and other.episodes == [5] and double.episodes == [5, 6]
    assert other.confidence < same.confidence and "the name has another episode number" in other.reason


def test_the_episode_of_a_known_show(library):
    """The name has the show, but not which episode it is."""
    e = library.engine()
    f, wrong = library.video("Galaxy.Patrol.720p.WEB-DL.mkv", episode(5)), library.video(NAMELESS, episode(5, imdb=43, title="X"))
    c = e.match(f, "tv")
    assert c.episodes == [5] and c.confidence < core.SURE
    c = e.match_with_override(f, "tv", "Galaxy Patrol", ("tvmaze", 1))
    assert c.episodes == [5] and c.confidence < core.SURE \
        and c.reason == "You chose this show; the episode comes from subtitles made for this exact file"
    assert e.match_with_override(wrong, "tv", "Galaxy Patrol", ("tvmaze", 1)).error       # it is another show's episode
    picked = e.match_with_override(f, "tv", "Galaxy Patrol", ("tvmaze", 1), season=2, episodes=[7])
    assert picked.episodes == [7]                                # numbers picked by hand win


def test_auto_learns_the_type_from_the_fingerprint(library):
    ep, film, home = library.video(NAMELESS, episode(5)), library.video("00002.mkv", movie()), library.video("clip.mkv")
    subtitle = ep.with_suffix(".eng.srt")
    subtitle.write_text("1")
    kinds = library.engine().sort_types([ep, subtitle, film, home])
    assert kinds == {"tv": [ep, subtitle], "movie": [film, home]}
    (kind, _, cands), = core.match_by_type([ep, subtitle], library.engine(), "auto", lambda k: "/lib")
    assert kind == "tv" and [c.source for c in cands] == [ep] and cands[0].subtitles[0][0] == subtitle


@pytest.mark.parametrize("folder", ["", "stuff/"])               # (a folder's name is no title either)
def test_nameless_files_are_asked_about_one_title_at_a_time(library, folder):
    a, b, c = (library.video(folder + n, *known) for n, known in (
        ("11aa22bb33cc44dd55ee.mkv", [episode(1)]), ("22bb33cc44dd55ee66ff.mkv", [episode(2)]), ("33cc44dd55ee66ff77aa.mkv", [])))
    e = library.engine()
    assert [files for _, files in e.to_ask_about([a, b, c], "tv")] == [[a, b], [c]]
    first = e.search_all_matches(a, "tv")[0]
    assert (first["title"], first["src"], first["id"]) == ("Galaxy Patrol", "tvmaze", 1)
    assert first["reason"].startswith("Found by the file's fingerprint")


@pytest.mark.parametrize("answer", [None, FakeResponse(403, json={"message": "no"}), FakeResponse(json=["odd"])])
def test_a_failed_lookup_is_not_repeated_and_harms_nothing(library, answer):
    library.session.error = None if answer else requests.ConnectionError("offline")
    library.session.routes = {("GET", f"{API_URL}/subtitles"): answer}
    e, files = library.engine(), [library.video(n, movie()) for n in (NAMELESS, "22bb33cc44dd55ee66ff.mkv")]
    assert e.sort_types(files) == {"movie": files}
    assert all("No title found" in e.match(f, "movie").error for f in files) and len(library.session.calls) == 1


def test_no_network_is_said_in_plain_words(library):
    library.session.error = requests.ConnectionError("offline")
    with pytest.raises(OpenSubtitlesError):
        library.client.identify(library.video("x.mkv"))


def test_it_needs_a_key_and_can_be_turned_off(monkeypatch):
    monkeypatch.setattr(core, "OPENSUBTITLES_APP_KEY", "")
    assert core.fingerprints_from_config({}) is None
    assert core.fingerprints_from_config({"opensubtitles_api_key": "k"}).api_key == "k"
    monkeypatch.setattr(core, "OPENSUBTITLES_APP_KEY", "built-in")
    assert core.fingerprints_from_config({}).api_key == "built-in"
    assert core.make_engine(dict(core.DEFAULTS, use_fingerprint=False)).fingerprints is None


def test_the_setting_in_the_window(main, make_window, monkeypatch):
    w = make_window(opensubtitles_api_key="k")
    assert w.fingerprints is not None and w._engine().fingerprints is w.fingerprints
    dlg = main.SettingsDialog(w.cfg, w)
    assert dlg.use_fingerprint.isChecked()
    dlg.use_fingerprint.setChecked(False)
    dlg._save()
    assert dlg.cfg["use_fingerprint"] is False
