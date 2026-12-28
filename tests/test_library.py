"""The library check-up: what is missing, there twice or unknown. Everything
runs on made-up databases and empty files."""
import datetime
import json
import shutil
from pathlib import Path

import pytest

import cli
import core
import library
from conftest import fake_maze, make_files
from library import Answers, LibraryCheck, missing_lines, runs
from mediainfo import MediaInfo, SubtitleTrack

TODAY = datetime.date(2026, 6, 1)
SAMPLES = Path(__file__).parent / "data" / "media"


def episodes(*lengths, year=2001):
    """[(season, number, title, date)]: that many episodes in season 1, 2, …"""
    return [(s, n, f"Chapter {s}.{n}", f"{year + s}-01-{n:02d}") for s, many in enumerate(lengths, 1)
            for n in range(1, many + 1)]


HARBOR = dict(id=1, name="Harbor Lights", year=2002, episodes=episodes(6, 4, 3), externals={"thetvdb": 77, "imdb": "tt0000077"})
PATROL = dict(id=2, name="Galaxy Patrol", year=2010, episodes=episodes(5, year=2009))


class Second:
    """Another database, which may number a show differently."""
    name = "cinemeta"

    def __init__(self, *shows):
        self.shows = shows

    def titles(self, kind, text):
        return [core.Title("tv", s["name"], str(s["year"]), ids={"imdb": s["externals"]["imdb"]}, popularity=.9)
                for s in self.shows if kind == "tv" and s["name"].lower() in text.lower()]

    def episode_list(self, t):
        return next(([{"season": e[0], "number": e[1], "title": e[2], "date": e[3]} for e in s["episodes"]]
                     for s in self.shows if s["name"] == t.name), None)


def check(folders, *shows, second=(), languages=(), engine=None, **cfg):
    engine = engine or core.MatchEngine({**core.DEFAULTS, **cfg}, tvmaze=fake_maze(*shows) if shows else None,
                                        cinemeta=Second(*second) if second else None)
    c = LibraryCheck(engine, folders, languages, TODAY)
    return c, list(c.run())


def season(tmp_path, show, number, numbers, style="{show} S{s:02d}E{e:02d}.mkv", folder="{show}/Season {s:02d}"):
    kw = dict(show=show, s=number)
    return make_files(tmp_path, *(f"{folder.format(**kw)}/{style.format(e=e, **kw)}" for e in numbers))


# ── missing episodes ─────────────────────────────────────────────────────────
def test_gaps_and_whole_seasons(tmp_path):
    season(tmp_path, "Harbor Lights", 1, (1, 2, 4))
    season(tmp_path, "Harbor Lights", 3, (1, 2, 3))
    season(tmp_path, "Harbor Lights", 0, (1,), folder="{show}/Specials")
    _, (f,) = check([("tv", tmp_path)], HARBOR)
    assert (f.title, f.there, f.total, f.unknown) == ("Harbor Lights (2002)", 6, 13, [])
    assert [(s.number, s.numbers(), s.whole) for s in f.seasons] == [(1, "3, 5, 6", False), (2, "1–4", True)]
    assert f.seasons[0].missing[0] == {"number": 3, "title": "Chapter 1.3", "date": "2002-01-03"}
    assert missing_lines(f) == ["Season 1: 3 Chapter 1.3, 5 Chapter 1.5, 6 Chapter 1.6", "Whole season: 2"]
    assert missing_lines(f, whole=False, titles=False) == ["Season 1: 3, 5, 6"]
    assert missing_lines(f, hidden={"tvmaze:1:1"}) == ["Whole season: 2"] and missing_lines(f, hidden={"tvmaze:1"}) == []


def test_what_has_not_aired_is_not_missing_but_comes_up(tmp_path):
    season(tmp_path, "Harbor Lights", 1, range(1, 7))
    soon = [(1, n, "x", "2002-01-01") for n in range(1, 7)] + [(2, 1, "Tomorrow", "2026-06-02"), (2, 2, "Later", ""),
                                                              (2, 3, "Next week", "2026-06-09")]
    _, (f,) = check([("tv", tmp_path)], dict(HARBOR, episodes=soon))
    assert f.seasons == [] and f.upcoming["title"] == "Tomorrow"


def test_runs_of_numbers():
    assert runs([5, 9, 10, 11, 13, 14]) == "5, 9–11, 13, 14"
    assert runs([]) == ""


@pytest.mark.parametrize("folder, style", [
    ("{show} (2002) {{tvdb-77}}/Season {s:02d}", "{show} (2002) - S{s:02d}E{e:02d} - Title [WEBDL-1080p].mkv"),     # Sonarr
    ("{show}/Season {s}", "{s}x{e:02d}.avi"),
    ("{show}", "Harbor.Lights.S{s:02d}E{e:02d}.720p.BluRay.x264-GRP.mkv"),
    ("{show}/Staffel {s}", "S{s:02d}E{e:02d} - Titel.mkv"),
    (".", "Harbor.Lights.S{s:02d}E{e:02d}.1080p.WEB.mkv"),                                 # no folder at all
])
def test_other_ways_to_name_a_library(tmp_path, folder, style):
    season(tmp_path, "Harbor Lights", 1, (1, 2, 3, 6), style, folder)
    _, (f,) = check([("tv", tmp_path)], HARBOR, PATROL)
    assert f.name == "Harbor Lights" and [s.numbers() for s in f.seasons] == ["4, 5", "1–4", "1–3"]


def test_two_episodes_in_one_file(tmp_path):
    make_files(tmp_path / "Galaxy Patrol", "Galaxy Patrol S01E01E02.mkv", "Galaxy Patrol S01E03-E04.mkv")
    _, (f,) = check([("tv", tmp_path)], PATROL)
    assert f.there == 4 and [s.numbers() for s in f.seasons] == ["5"]


def test_daily_shows_by_date_in_year_folders(tmp_path):
    news = dict(id=5, name="Evening Wire", year=1999, episodes=[(2025, n, "x", f"2025-03-0{n}") for n in range(1, 6)])
    make_files(tmp_path / "Evening Wire (1999)" / "Season 2025", "Evening Wire - 2025-03-01 - Guest.mkv",
               "Evening Wire - 2025-03-04.mkv", "Evening Wire - 2025-03-09.mkv")
    _, (f,) = check([("tv", tmp_path)], news)
    assert [s.numbers() for s in f.seasons] == ["2, 3, 5"]
    assert [why for _, why in f.unknown] == ["Evening Wire has no episode of 2025-03-09"]


def test_numbers_that_run_on_across_seasons(tmp_path):
    make_files(tmp_path / "Galaxy Patrol", *(f"[Group] Galaxy Patrol - {n:02d} [1080p].mkv" for n in (1, 2, 3, 6, 7, 9)))
    _, (f,) = check([("anime", tmp_path)], dict(PATROL, episodes=episodes(5, 5), genres=["Anime"]))
    assert f.absolute and f.there == 6 and [s.numbers() for s in f.seasons] == ["4, 5, 8, 10"]
    assert missing_lines(f, titles=False) == ["Episodes: 4, 5, 8, 10"] and f.tag(1, 8) == "episode 8"


def test_a_season_that_is_longer_here_is_not_a_show_without_seasons(tmp_path):
    """One database counts a double-length finale once, the library's names count it twice."""
    files = season(tmp_path, "Harbor Lights", 1, range(1, 8))
    more = dict(HARBOR, episodes=episodes(7, 4, 3))
    for second in ((), (more,)):
        _, (f,) = check([("tv", tmp_path)], HARBOR, second=second)
        assert not f.absolute and [s.number for s in f.seasons] == [2, 3] and all(s.whole for s in f.seasons)
        assert f.unknown == ([] if second else [(files[6], "Harbor Lights has no S01E07")])


def test_a_library_named_in_absolute_order(tmp_path):
    """... but if that is how the settings name shows, the numbers do run on."""
    season(tmp_path, "Harbor Lights", 1, range(1, 8))
    _, (f,) = check([("tv", tmp_path)], HARBOR, episode_tv="absolute")
    assert f.absolute and (f.there, f.total) == (7, 13) and not f.unknown


def test_specials_next_to_numbers_that_run_on(tmp_path):
    """One special must not make the rest look like a very long first season."""
    season(tmp_path, "Harbor Lights", 1, range(1, 14))
    make_files(tmp_path, "Harbor Lights/Specials/Harbor Lights S00E01.mkv")
    _, (f,) = check([("tv", tmp_path)], HARBOR)
    assert f.absolute and (f.there, f.total) == (13, 13) and not f.seasons and not f.unknown


def test_the_order_the_library_is_named_in(tmp_path):
    """DVD order: the names have the DVD's numbers, and so has the list."""
    show = dict(HARBOR, episodes=episodes(4))
    season(tmp_path, "Harbor Lights", 1, (1, 3))
    maze = fake_maze(show)
    maze.get_alternate_order = lambda show_id, kind: {1: (1, 4), 2: (1, 1), 3: (1, 2), 4: (1, 3)}
    _, (f,) = check([("tv", tmp_path)], engine=core.MatchEngine({**core.DEFAULTS, "episode_tv": "dvd"}, tvmaze=maze))
    assert [(e["number"], e["title"]) for e in f.seasons[0].missing] == [(2, "Chapter 1.3"), (4, "Chapter 1.1")]


# ── two databases that count differently ─────────────────────────────────────
SPLIT = dict(HARBOR, episodes=episodes(6)), dict(HARBOR, episodes=episodes(5))


def test_a_long_finale_counted_as_two_is_not_missing(tmp_path):
    season(tmp_path, "Harbor Lights", 1, (1, 2, 4, 5))
    _, (f,) = check([("tv", tmp_path)], SPLIT[0], second=[SPLIT[1]])
    assert [s.numbers() for s in f.seasons] == ["3"] and (f.there, f.total) == (4, 5)


def test_it_is_missing_when_the_library_counts_like_that(tmp_path):
    longer = dict(HARBOR, episodes=episodes(7))
    season(tmp_path, "Harbor Lights", 1, (1, 2, 3, 4, 5, 6))
    _, (f,) = check([("tv", tmp_path)], longer, second=[SPLIT[1]])       # 6 is there, so 7 counts too
    assert [s.numbers() for s in f.seasons] == ["7"]


def test_new_episodes_count_even_if_only_one_database_knows_them(tmp_path):
    new = dict(HARBOR, episodes=episodes(5) + [(1, 6, "Fresh", "2026-05-20")])
    season(tmp_path, "Harbor Lights", 1, range(1, 6))
    _, (f,) = check([("tv", tmp_path)], new, second=[SPLIT[1]])
    assert [s.numbers() for s in f.seasons] == ["6"]


def test_the_list_that_fits_the_names_is_used(tmp_path):
    """Seasons by year in one database, 1 and 2 in the other: the library decides."""
    by_year = dict(HARBOR, episodes=[(s + 2001, *rest) for s, *rest in episodes(4, 4)])
    season(tmp_path, "Harbor Lights", 1, range(1, 5))
    season(tmp_path, "Harbor Lights", 2, (1, 2, 4))
    _, (f,) = check([("tv", tmp_path)], by_year, second=[dict(HARBOR, episodes=episodes(4, 4))])
    assert [(s.number, s.numbers()) for s in f.seasons] == [(2, "3")] and f.unknown == []


def test_a_file_twice_as_long_holds_the_next_episode_too(tmp_path):
    season(tmp_path, "Harbor Lights", 1, (1, 3, 4, 5, 6))
    engine = core.MatchEngine(dict(core.DEFAULTS), tvmaze=fake_maze(dict(HARBOR, episodes=episodes(6))))
    engine.media_info = lambda p: MediaInfo(minutes=88 if "E01" in p.name else 43)
    _, (f,) = check([("tv", tmp_path)], engine=engine)
    assert f.seasons == []
    engine.media_info = lambda p: MediaInfo(minutes=43)
    _, (f,) = check([("tv", tmp_path)], engine=engine)
    assert [s.numbers() for s in f.seasons] == ["2"]


# ── which show is it ─────────────────────────────────────────────────────────
def test_a_show_spread_over_two_drives(tmp_path):
    season(tmp_path / "D", "Harbor Lights", 1, range(1, 7))
    season(tmp_path / "E", "Harbor Lights (2002)", 2, (1, 2, 4))
    season(tmp_path / "E", "Harbor Lights (2002)", 3, (1, 2, 3))
    c, found = check([("tv", tmp_path / "D"), ("tv", tmp_path / "E")], HARBOR)
    assert len(found) == 2 and {f.key for f in found} == {"tvmaze:1"} and c.shows == 1
    assert [s.numbers() for s in found[-1].seasons] == ["3"]             # the second one has the files of both


def test_an_unknown_show_can_be_named(tmp_path):
    files = season(tmp_path, "Something Else", 1, (1, 2, 3))
    c, (f,) = check([("tv", tmp_path)], HARBOR)
    assert f.id is None and f.unknown == [(tmp_path / "Something Else", "Nothing found with this name")] and f.files == files
    c.engine.remember(files[0], "tv", "Harbor Lights", ("tvmaze", 1))
    again, = c.again(f)
    assert again.name == "Harbor Lights" and [s.numbers() for s in again.seasons][0] == "4–6"
    _, (f,) = check([("tv", tmp_path)], HARBOR)                         # remembered the next time
    assert f.name == "Harbor Lights"


def test_two_shows_in_one_folder(tmp_path):
    make_files(tmp_path / "Mixed", "Harbor.Lights.S01E01.mkv", "Harbor.Lights.S01E02.mkv", "Galaxy.Patrol.S01E01.mkv")
    _, found = check([("tv", tmp_path)], HARBOR, PATROL)
    assert sorted(f.name for f in found) == ["Galaxy Patrol", "Harbor Lights"]


def test_loose_files_of_two_shows_with_one_name(tmp_path):
    """Taken for one show, the first episode would be offered as a copy to delete."""
    old = dict(id=11, name="Doctor Whom", year=1963, episodes=episodes(4, year=1962))
    new = dict(id=12, name="Doctor Whom", year=2005, episodes=episodes(4, year=2004))
    make_files(tmp_path, "Doctor.Whom.1963.S01E01.mkv", "Doctor.Whom.1963.S01E02.mkv", "Doctor.Whom.2005.S01E01.mkv",
               "Doctor.Whom.2005.S01E03.mkv")
    _, found = check([("tv", tmp_path)], old, new)
    assert sorted((f.title, f.there, len(f.twice)) for f in found) == [("Doctor Whom (1963)", 2, 0),
                                                                       ("Doctor Whom (2005)", 2, 0)]


def test_every_loose_file_of_an_unknown_show_is_listed(tmp_path):
    files = make_files(tmp_path, *(f"Something.Else.S01E{n:02d}.mkv" for n in range(1, 5)))
    _, (f,) = check([("tv", tmp_path)], HARBOR)
    assert [p for p, _ in f.unknown] == files


def test_a_name_without_a_title_can_be_given_one(tmp_path):
    make_files(tmp_path / "TV Shows", "S01E05.mkv")
    c, (f,) = check([("tv", tmp_path / "TV Shows")], HARBOR)
    assert f.unknown[0][1] == "No title in the names"
    again, = c.again(f, ("Harbor Lights", ("tvmaze", 1)))
    assert (again.name, again.there) == ("Harbor Lights", 1)


def test_without_a_connection_nothing_counts_as_complete(tmp_path):
    files = season(tmp_path, "Harbor Lights", 1, (1, 2))
    maze = fake_maze(HARBOR)
    engine = core.MatchEngine(dict(core.DEFAULTS), tvmaze=maze)
    engine.remember(files[0], "tv", "Harbor Lights", ("tvmaze", 1))
    maze._get = lambda ep, **p: None
    _, (f,) = check([("tv", tmp_path)], engine=engine)
    assert f.total == 0 and f.unknown == [
        (tmp_path / "Harbor Lights", "Harbor Lights: the list of its episodes couldn't be loaded")]


def test_episodes_that_sound_like_bonus_material(tmp_path):
    zoo = dict(id=5, name="Zoo Time", year=2015, episodes=[(1, 1, "Pilot", "2015-01-01"), (1, 2, "Behind the Scenes", "2015-01-08"),
                                                           (1, 3, "Three", "2015-01-15")])
    extras = dict(id=6, name="Extras", year=2005, episodes=[(1, n, f"Guest {n}", f"2005-07-{n:02d}") for n in (1, 2)])
    make_files(tmp_path, "Zoo Time/Zoo Time S01E01.mkv", "Zoo Time/Zoo Time S01E02 - Behind the Scenes.mkv",
               "Zoo Time/Zoo Time S01E03.mkv", "Zoo Time/Zoo Time S01E03 - Behind the Scenes.mkv",       # a film about it
               "Zoo Time/Featurettes/Zoo Time S01E01 - Making of.mkv",
               "Extras/Season 1/Extras S01E01.mkv", "Extras/Season 1/Extras S01E02.mkv")
    _, found = check([("tv", tmp_path)], zoo, extras)
    assert sorted((f.name, f.there, f.total, len(f.twice), len(f.unknown)) for f in found) == [
        ("Extras", 2, 2, 0, 0), ("Zoo Time", 3, 3, 0, 0)]


def test_a_file_that_is_gone_does_not_come_back(tmp_path):
    files = season(tmp_path, "Harbor Lights", 1, (1, 2))
    second, = make_files(tmp_path, "Harbor Lights/Season 01/Harbor Lights S01E01 again.mkv")
    unknown = season(tmp_path, "Qwerty", 1, (3,))
    c, found = check([("tv", tmp_path)], HARBOR)
    show, other = sorted(found, key=lambda f: f.id is None)
    assert len(show.twice) == 1
    second.unlink()                          # (in the Recycle Bin)
    show.forget(second)
    again, = c.again(other, ("Harbor Lights", ("tvmaze", 1)))
    assert again.files == [*files, *unknown] and not again.twice and again.there == 3


def test_a_file_the_show_does_not_have(tmp_path):
    season(tmp_path, "Galaxy Patrol", 1, (1, 2, 3, 4, 5, 9))
    make_files(tmp_path / "Galaxy Patrol", "Galaxy Patrol - behind the camera.mkv", "Extras/Making of.mkv")
    _, (f,) = check([("tv", tmp_path)], PATROL)
    assert [(p.name, why) for p, why in f.unknown] == [
        ("Galaxy Patrol - behind the camera.mkv", "No episode number in the name, and no title that one of the "
                                                  "episodes has"),
        ("Galaxy Patrol S01E09.mkv", "Galaxy Patrol has no S01E09")]


# ── copies ───────────────────────────────────────────────────────────────────
def test_the_best_copy_comes_first(tmp_path):
    season(tmp_path, "Galaxy Patrol", 1, (1, 2))
    show = tmp_path / "Galaxy Patrol"
    a, b, c = show / "Galaxy.Patrol.S01E03.720p.mkv", show / "Galaxy.Patrol.S01E03.1080p.mkv", show / "Galaxy.Patrol.S01E03.avi"
    a.write_bytes(b"x" * 900)
    b.write_bytes(b"x" * 500)
    c.write_bytes(b"x" * 100)
    _, (f,) = check([("tv", tmp_path)], PATROL)
    assert [(x.name, x.files) for x in f.twice] == [("Galaxy Patrol S01E03", [b, a, c])]


def test_parts_in_folders_of_their_own_are_no_copies(tmp_path):
    """Heat (1995)/CD1/Heat (1995).avi and CD2/Heat (1995).avi are one film."""
    halves = make_files(tmp_path, "Heat (1995)/CD1/Heat (1995).avi", "Heat (1995)/CD2/Heat (1995).avi")
    make_files(tmp_path, "Dune (2021)/Disc 1/Dune (2021) CD1.avi", "Dune (2021)/Disc 2/Dune (2021) CD2.avi")
    _, found = check([("movie", tmp_path)])
    assert not found
    whole, = make_files(tmp_path, "Heat (1995)/Heat (1995) 1080p.mkv")
    _, (f,) = check([("movie", tmp_path)])
    assert f.twice[0].files == [whole, halves[0]] and library.parts_of(halves[0], f.files) == halves


def test_two_copies_that_both_come_in_parts(tmp_path):
    parts = ["Old Film (1939) - cd1.avi", "Old Film (1939) - cd2.avi"]
    make_files(tmp_path / "a", *parts)
    make_files(tmp_path / "b", *parts)
    _, (f,) = check([("movie", tmp_path)])
    assert [p.relative_to(tmp_path).as_posix() for p in f.twice[0].files] == [f"a/{parts[0]}", f"b/{parts[0]}"]


def test_two_halves_of_one_video_are_no_copies(tmp_path):
    make_files(tmp_path / "tv" / "Galaxy Patrol", "Galaxy Patrol S01E01 - cd1.avi", "Galaxy Patrol S01E01 - cd2.avi")
    make_files(tmp_path / "movies" / "Old Film (1939)", "Old Film (1939) - pt1.mkv", "Old Film (1939) - pt2.mkv")
    _, found = check([("tv", tmp_path / "tv"), ("movie", tmp_path / "movies")], PATROL)
    assert [f.twice for f in found] == [[]]


def test_movies_twice_but_not_other_editions(tmp_path):
    make_files(tmp_path, "Old Film (1939)/Old Film (1939) 1080p.mkv", "Old Film (1939) 4K/Old.Film.1939.2160p.mkv",
               "Space (1986)/Space (1986).mkv", "Space (1986)/Space (1986) {edition-Special Edition}.mkv",
               "Space (2010)/Space (2010).mkv")
    c, (f,) = check([("movie", tmp_path)])
    assert f.twice[0].name == "Old Film (1939)" and [p.name for p in f.twice[0].files] == ["Old.Film.1939.2160p.mkv",
                                                                                          "Old Film (1939) 1080p.mkv"]
    assert c.movies == 5


# ── movies and subtitles ─────────────────────────────────────────────────────
def test_movies_that_are_hard_to_recognize(tmp_path):
    make_files(tmp_path, "Good Film (2001)/Good Film (2001).mkv", "No Year/No Year.mkv", "Harbor Lights S01E01.mkv")
    _, found = check([("movie", tmp_path)], HARBOR)
    assert sorted((p.name, why) for f in found for p, why in f.unknown) == [
        ("Harbor Lights S01E01.mkv", "Looks like an episode of a TV show"),
        ("No Year.mkv", "No year in the name, and not clear which movie it is")]


def test_videos_without_subtitles(tmp_path, monkeypatch):
    names = ("Beside", "Forced Only", "Other Language", "Inside", "Inside Unnamed", "None")
    for n in names:
        make_files(tmp_path, f"{n} (2001)/{n} (2001).mkv")
    make_files(tmp_path, "Beside (2001)/Beside (2001).eng.srt", "Forced Only (2001)/Forced Only (2001).eng.forced.srt",
               "Other Language (2001)/Other Language (2001).ger.srt")
    engine = core.MatchEngine(dict(core.DEFAULTS))
    inside = {"Inside (2001).mkv": [SubtitleTrack("en-US")], "Inside Unnamed (2001).mkv": [SubtitleTrack("")],
              "None (2001).mkv": [SubtitleTrack("ger"), SubtitleTrack("eng", forced=True)]}
    engine.media_info = lambda p: MediaInfo(subtitles=inside.get(p.name, []))
    _, found = check([("movie", tmp_path)], engine=engine, languages=["eng"])
    assert sorted(f.name for f in found if f.silent) == ["Forced Only", "None", "Other Language"]


def test_videos_nobody_can_look_into_are_left_out(tmp_path):
    """There may well be subtitles in a recording (.ts); saying "none" would be a guess."""
    make_files(tmp_path, "Film (2001)/Film (2001).m2ts", "Other (2002)/Other (2002).ts")
    _, found = check([("movie", tmp_path)], languages=["eng"])
    assert not found


def test_subtitles_in_a_folder_of_their_own_count(tmp_path, monkeypatch):
    make_files(tmp_path, "One (2001)/One (2001).mkv", "One (2001)/Subs/English.srt", "Two (2002)/Two (2002).mkv",
               "Two (2002)/Subs/German.srt")
    monkeypatch.setattr(core, "read_media_info", lambda p: MediaInfo())
    _, found = check([("movie", tmp_path)], languages=["eng"])
    assert [f.name for f in found if f.silent] == ["Two"]


def test_subtitles_inside_count_whatever_the_names_use(tmp_path):
    """The setting is about names: "Read quality and codecs from the video"."""
    (tmp_path / "Inside (2001)").mkdir()
    shutil.copy(SAMPLES / "subtitles_inside.mkv", tmp_path / "Inside (2001)" / "Inside (2001).mkv")
    engine = library.library_engine(dict(core.DEFAULTS, read_media_info=False))
    _, found = check([("movie", tmp_path)], engine=engine, languages=["eng"])
    assert not found


# ── folders and stopping ─────────────────────────────────────────────────────
def test_a_folder_inside_another_one_counts_once(tmp_path):
    season(tmp_path, "Harbor Lights", 1, (1,))
    season(tmp_path / "Anime", "Galaxy Patrol", 1, (1,))
    c, found = check([("tv", tmp_path), ("anime", tmp_path / "Anime"), ("tv", tmp_path / "gone")], HARBOR, PATROL)
    assert sorted((f.kind, f.name) for f in found) == [("anime", "Galaxy Patrol"), ("tv", "Harbor Lights")]
    assert c.unreachable == [tmp_path / "gone"] and (c.done, c.total) == (2, 2)


def test_it_can_be_stopped(tmp_path):
    for n in range(5):
        make_files(tmp_path, f"Show {n}/Show {n} S01E01.mkv")
    c = LibraryCheck(core.MatchEngine(dict(core.DEFAULTS), tvmaze=fake_maze(HARBOR)), [("tv", tmp_path)], today=TODAY)
    for _ in c.run():
        c.stop()
    assert (c.done, c.shows, c.total) == (1, 1, 5)


def test_nothing_is_changed(tmp_path):
    season(tmp_path, "Harbor Lights", 1, (1, 2))
    make_files(tmp_path, "Harbor Lights/Harbor Lights S01E01 again.mkv")
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    check([("tv", tmp_path), ("movie", tmp_path)], HARBOR, languages=["eng"])
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


# ── answers kept on disk ─────────────────────────────────────────────────────
def test_answers_are_kept_and_forgotten_in_time(tmp_path):
    now = [datetime.datetime(2026, 6, 1).timestamp()]
    path = tmp_path / "cache" / "library.db"

    def answers():
        return Answers("tvmaze", path, clock=lambda: now[0])
    running = [{"airdate": "2026-05-20", "name": "Ünü"}]
    ended = [{"airdate": "2004-01-01"}]
    a = answers()
    a[("/shows/1/episodes", ())] = running
    a[("/shows/2/episodes", ())] = ended
    a[("/shows/3", ())] = None
    a.close()
    b = answers()
    assert ("/shows/1/episodes", ()) in b and b[("/shows/1/episodes", ())] == running
    assert ("/shows/2/episodes", ()) in b and ("/shows/4", ()) not in b
    assert ("/shows/1/episodes", ()) not in Answers("cinemeta", path, clock=lambda: now[0])
    now[0] += 2 * 86400                      # a running show is asked about again, an ended one not yet
    assert ("/shows/1/episodes", ()) not in answers() and ("/shows/3", ()) not in answers()
    assert ("/shows/2/episodes", ()) in answers()
    now[0] += 6 * 86400                      # ... but it may come back after years
    assert ("/shows/2/episodes", ()) not in answers()


def test_every_database_s_dates_are_understood():
    a = Answers("x", ":memory:", clock=lambda: datetime.datetime(2026, 6, 1).timestamp())
    for name in ("airdate", "air_date", "aired", "released"):          # TVMaze, TMDB, TheTVDB, Cinemeta
        assert [a._keep_for([{name: day}]) for day in ("2026-05-20", "2004-01-01", None)] == [1, 7, 1], name
    assert a._keep_for({"name": "x", "ended": None}) == 14


def test_a_damaged_file_of_answers_does_no_harm(tmp_path):
    (tmp_path / "library.db").write_bytes(b"not a database at all" * 100)
    a = Answers("tvmaze", tmp_path / "library.db")
    a["question"] = {"x": 1}
    assert "question" in a and a["question"] == {"x": 1} and "other" not in a


def test_the_engine_asks_politely_and_keeps_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "CACHE_DIR", tmp_path)
    engine = library.library_engine(dict(core.DEFAULTS, tmdb_api_key="k"))
    assert engine.fingerprints is None and engine.tvmaze.s.hooks["response"]
    assert all(isinstance(c._cache, Answers) for c in (engine.tvmaze, engine.cinemeta, engine.tmdb))


# ── the command line ─────────────────────────────────────────────────────────
@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "CONFIG_PATH", tmp_path / "config" / "config.json")
    for var in list(cli.ENV_SETTINGS) + ["PATHRENAMER_LICENSE_KEY", "PATHRENAMER_DOCKER"]:
        monkeypatch.delenv(var, raising=False)
    core.cfg_save(dict(core.DEFAULTS, checkup_hidden=["tvmaze:1:3"]))
    monkeypatch.setattr(library, "library_engine", lambda cfg: core.MatchEngine(cfg, tvmaze=fake_maze(
        dict(HARBOR, episodes=HARBOR["episodes"] + [(4, 1, "Soon", "2126-01-02")]))))
    season(tmp_path / "tv", "Harbor Lights", 1, (1, 2, 4, 5, 6))
    make_files(tmp_path / "movies", "Old Film (1939)/Old Film (1939) 1080p.mkv", "Old Film (1939)/Old Film (1939) 720p.mkv")
    return tmp_path


def run(capsys, *args):
    code = cli.main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out + out.err


def test_check_command(home, capsys, monkeypatch):
    code, out = run(capsys, "check")
    assert code == 1 and "No library folder is set" in out
    monkeypatch.setenv("PATHRENAMER_TV", str(home / "tv"))
    monkeypatch.setenv("PATHRENAMER_MOVIES", str(home / "movies"))
    code, out = run(capsys, "check")
    assert code == 0 and "Harbor Lights (2002): 5 of 13 episodes are there" in out
    assert "Season 1: 3 Chapter 1.3" in out and "Whole season: 2\n" in out          # (season 3 is hidden)
    assert "There twice\n  Old Film (1939)\n    1080p" in out and "Nothing was changed" in out
    code, out = run(capsys, "check", "--gaps", "--type", "tv")
    assert "Whole season" not in out and "Old Film" not in out
    code, out = run(capsys, "check", home / "movies", "--json")
    assert json.loads(out)[0]["twice"][0]["name"] == "Old Film (1939)"
    code, out = run(capsys, "check", home / "tv", "--json")
    assert {f["name"]: f["next"] for f in json.loads(out)}["Harbor Lights"]["date"] == "2126-01-02"
    (home / "other").mkdir()
    code, out = run(capsys, "check", home / "other")
    assert code == 1 and "--type" in out


def test_check_finds_real_subtitles_inside(home, capsys, monkeypatch):
    for sample, quality in (("subtitles_inside.mkv", "1080p"), ("h264_ac3_51.mkv", "720p")):
        shutil.copy(SAMPLES / sample, home / "movies" / "Old Film (1939)" / f"Old Film (1939) {quality}.mkv")
    code, out = run(capsys, "check", home / "movies", "--type", "movie", "--subtitles")
    assert code == 0 and "Without subtitles" in out and "720p.mkv" in out.split("Without subtitles")[1]
    assert "1080p.mkv" not in out.split("Without subtitles")[1]
