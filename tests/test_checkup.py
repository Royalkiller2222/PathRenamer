"""The Check My Library window, on made-up shows."""
import csv
from pathlib import Path

import pytest

import core
import library
from mediainfo import MediaInfo
from conftest import fake_maze, make_files, wait_until
from test_library import HARBOR, PATROL, season

pytest.importorskip("PyQt6.QtWidgets")


@pytest.fixture
def media(tmp_path):
    tv, movies = tmp_path / "tv", tmp_path / "movies"
    season(tv, "Harbor Lights", 1, (1, 2, 4, 5, 6))
    season(tv, "Galaxy Patrol", 1, (1, 2, 3, 4, 5, 9))
    make_files(tv, "Something Else/Something Else S01E01.mkv", "Something Else/Something Else S01E02.mkv")
    make_files(movies, "Old Film (1939)/Old Film (1939) 1080p.mkv", "Old Film (1939)/Old Film (1939) 720p.mkv",
               "Old Film (1939)/Old Film (1939) 720p.eng.srt")
    return tmp_path


@pytest.fixture
def window(make_window, qapp, media, monkeypatch):
    """The main window and its check-up window, after a check."""
    monkeypatch.setattr(library, "library_engine", lambda cfg: core.MatchEngine(cfg, tvmaze=fake_maze(
        dict(HARBOR, episodes=HARBOR["episodes"] + [(4, 1, "Soon", "2126-01-02")]), PATROL)))
    w = make_window(root_tv=str(media / "tv"), root_movie=str(media / "movies"), root_anime="")
    w.btn_checkup.click()
    d = w._checkup
    assert d.isVisible() and d.missing.topLevelItem(0).text(0) == "Click Check Now to begin."
    d.btn_check.click()
    assert wait_until(qapp, lambda: not d.running(), 20)
    yield w, d
    d.close()


def rows(tree, item=None):
    """[(texts, children)] of a page."""
    items = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())] if item is None else \
        [item.child(i) for i in range(item.childCount())]
    return [([i.text(c) for c in range(tree.columnCount())], rows(tree, i)) for i in items]


def choose(d, page, *texts):
    """Select the rows with these texts on a page."""
    from PyQt6.QtCore import Qt
    tree = d.pages[page][0]
    d.tabs.setCurrentWidget(tree)
    tree.clearSelection()
    for text in texts:
        found = tree.findItems(text, Qt.MatchFlag.MatchContains | Qt.MatchFlag.MatchRecursive, 0)
        assert found, text
        found[0].setSelected(True)


def test_every_page(window):
    _, d = window
    assert d.status.text() == "Checked 3 shows and 2 movies."
    assert [d.tabs.tabText(i) for i in range(5)] == ["Missing Episodes (8)", "Twice (1)", "Not Recognized (2)",
                                                     "No Subtitles", "Coming Up (1)"]
    assert not d.tabs.isTabVisible(3)        # nobody asked for that
    (show, seasons), = rows(d.missing)
    assert show == ["▸  Harbor Lights (2002)", "1 episode and 2 whole seasons", "5 of 13"]
    assert seasons[0] == (["▾  Season 1", "3", "5 of 6"], [(["3.  Chapter 1.3", "Aired Jan 3, 2002", ""], [])])
    assert seasons[1] == (["Season 2", "All of it", "0 of 4"], [])
    (film, copies), = rows(d.twice)
    assert film[0] == "▾  Old Film (1939)" and [c[0][1] for c in copies] == ["1080p\nThe best one", "720p"]
    assert [r[0] for r in rows(d.unknown)] == [["Galaxy Patrol S01E09.mkv", "Galaxy Patrol has no S01E09"],
                                               ["Something Else", "Nothing found with this name"]]
    assert rows(d.coming) == [(["Jan 2, 2126", "Harbor Lights (2002)", "S04E01  Soon"], [])]


def test_opening_a_show_and_leaving_out_whole_seasons(window, make_window):
    _, d = window
    d.missing.itemClicked.emit(d.missing.topLevelItem(0), 0)
    assert d.missing.topLevelItem(0).isExpanded() and d.missing.topLevelItem(0).text(0).startswith("▾")
    d.whole.setChecked(False)
    assert d.missing.topLevelItem(0).isExpanded()                 # stays open
    assert rows(d.missing)[0][0][1] == "1 episode" and d.tabs.tabText(0) == "Missing Episodes (1)"
    assert make_window.saved["checkup_whole_seasons"] is False


def test_hiding_seasons_and_shows(window, make_window):
    _, d = window
    assert d.btn_hidden.isHidden()
    d._hide("tvmaze:1:2")
    assert rows(d.missing)[0][0][1] == "1 episode and 1 whole season"
    d._hide("tvmaze:1")
    assert rows(d.missing)[0][0][0] == "Nothing is missing." and d.btn_hidden.text() == "2 Hidden: Show Again"
    assert make_window.saved["checkup_hidden"] == ["tvmaze:1", "tvmaze:1:2"]
    d.btn_hidden.click()
    assert rows(d.missing)[0][0][1] == "1 episode and 2 whole seasons" and make_window.saved["checkup_hidden"] == []


def test_naming_an_unknown_show(window, main, qapp, monkeypatch):
    w, d = window
    seen = []

    class Dialog:
        def __init__(self, name, matches, parent, search, query, files, kind):
            seen.append((name, query, len(files), search("Galaxy Patrol")[0]["title"]))
            self.selected_match = search("Harbor Lights")[0]

        def exec(self):
            return 1
    monkeypatch.setattr(main, "MatchSelectorDialog", Dialog)
    choose(d, 2, "Galaxy Patrol S01E09")
    assert not d.btn_choose.isEnabled()      # that show is known: only its file isn't
    choose(d, 2, "Something Else")
    assert d.btn_choose.isEnabled() and not d.btn_choose.isHidden()
    d.btn_choose.click()
    assert seen == [("Something Else", "Something Else", 2, "Galaxy Patrol")]
    assert wait_until(qapp, lambda: not d.running(), 10)
    assert [r[0][0] for r in rows(d.unknown)] == ["Galaxy Patrol S01E09.mkv"]
    assert core.Choices().get("tv", "Something Else", None) == ("Harbor Lights", ("tvmaze", 1))


def test_a_show_without_a_list_of_episodes_can_be_corrected(window, qapp, media, monkeypatch):
    """A folder can have the name of some forgotten show that nobody has the episodes of."""
    _, d = window
    make_files(media / "tv", "Obscure/Obscure S01E01.mkv")
    monkeypatch.setattr(library, "library_engine", lambda cfg: core.MatchEngine(cfg, tvmaze=fake_maze(
        HARBOR, PATROL, dict(id=9, name="Obscure", year=1971, episodes=[]))))
    d.btn_check.click()
    assert wait_until(qapp, lambda: not d.running(), 20)
    d.choose = lambda found, engine: ("Harbor Lights", ("tvmaze", 1))
    choose(d, 2, "Obscure")
    assert "couldn't be loaded" in d.unknown.selectedItems()[0].text(1) and d.btn_choose.isEnabled()
    d.btn_choose.click()
    assert wait_until(qapp, lambda: not d.running(), 10)
    assert not any("Obscure" in r[0][0] for r in rows(d.unknown))


def test_files_go_to_the_main_list(window, media):
    w, d = window
    choose(d, 2, "Something Else")
    d.btn_list.click()
    assert [w.file_list.item(i).text() for i in range(w.file_list.count())] == ["Something Else S01E01.mkv",
                                                                                "Something Else S01E02.mkv"]
    assert w._media_type() == "tv" and "Click Preview" in w.status.currentMessage()
    d.unknown.clearSelection()               # nothing chosen: everything on the page
    d.btn_list.click()
    assert w.file_list.count() == 3


def test_the_main_list_is_not_wiped(window, media, monkeypatch, tmp_path):
    """Someone may have corrected two hundred matches there."""
    from PyQt6.QtWidgets import QMessageBox
    w, d = window
    mine = make_files(tmp_path / "dl", "Mine.S01E01.mkv", "Mine.S01E02.mkv")
    w.combo.setCurrentIndex(w.MEDIA_TYPES.index("tv"))
    w._add_files_to_list(mine)
    choose(d, 2, "Something Else")
    d.btn_list.click()                       # the same kind: added, as if dropped there
    assert w.file_list.count() == 4
    w.combo.setCurrentIndex(w.MEDIA_TYPES.index("movie"))        # another kind: only after a question
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No)
    d.btn_list.click()
    assert "4 files" in asked[0] and w.file_list.count() == 4 and w._media_type() == "movie"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    d.btn_list.click()
    assert w.file_list.count() == 2 and w._media_type() == "tv"


def test_copies_go_to_the_recycle_bin_only_when_asked(window, monkeypatch, media):
    from PyQt6.QtWidgets import QMessageBox
    import checkup
    _, d = window
    folder, gone, asked = media / "movies" / "Old Film (1939)", [], []
    monkeypatch.setattr(checkup.CheckupWindow, "_bin", staticmethod(lambda p: gone.append(p.name) or True))
    choose(d, 1, "Old Film (1939) 720p.mkv")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No)
    d.btn_bin.click()
    assert gone == [] and "Move 1 file to the Recycle Bin?" in asked[0] and "no longer" not in asked[0]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
    d.btn_bin.click()
    assert gone == ["Old Film (1939) 720p.mkv", "Old Film (1939) 720p.eng.srt"]          # with its own subtitles
    assert rows(d.twice)[0][0][0] == "Nothing is there twice." and folder.exists()


@pytest.fixture
def bin_(window, qapp, monkeypatch):
    """bin_(files to add, text of a row): what goes to the Recycle Bin, and what was asked before."""
    from PyQt6.QtWidgets import QMessageBox
    import checkup
    _, d = window

    def put(folder, files, *texts):
        gone, asked = [], []
        monkeypatch.setattr(checkup.CheckupWindow, "_bin", staticmethod(lambda p: gone.append(p.name) or True))
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
        make_files(folder, *files)
        d.btn_check.click()
        assert wait_until(qapp, lambda: not d.running(), 20)
        choose(d, 1, *texts)
        d.btn_bin.click()
        return gone, asked[0]
    return put


def test_it_says_when_an_episode_would_be_gone(bin_, media):
    double = "Harbor Lights S01E02-E03.mkv"
    gone, asked = bin_(media / "tv/Harbor Lights/Season 01", [double], double)
    assert gone == [double] and asked.endswith("After this you no longer have Harbor Lights S01E03.")


def test_an_episode_without_any_file_left_is_missing(bin_, window, qapp, media):
    _, d = window
    assert "2, 3" not in rows(d.missing)[0][1][0][0][1]
    bin_(media / "tv/Harbor Lights/Season 01", ["Harbor Lights S01E02 again.mkv"], "S01E02.mkv", "S01E02 again.mkv")
    assert wait_until(qapp, lambda: not d.running(), 10)
    (show, seasons), = rows(d.missing)
    assert show[1:] == ["2 episodes and 2 whole seasons", "4 of 13"] and seasons[0][0][1] == "2, 3"
    assert not any("Harbor" in r[0][0] for r in rows(d.twice))


def test_a_film_in_the_bin_leaves_every_page(bin_, window, media, monkeypatch):
    _, d = window
    monkeypatch.setattr(core, "read_media_info", lambda p: MediaInfo())
    d.with_subtitles.setChecked(True)
    folder = media / "movies/Old Film (1939)"
    bin_(folder, ["Old Film (1939) 480p.mkv"], "Old Film (1939) 480p.mkv")
    silent = [text for r in rows(d.silent) for text in [r[0][0], *(c[0][0] for c in r[1])]]
    assert "Old Film (1939) 1080p.mkv" in silent and "Old Film (1939) 480p.mkv" not in silent


def test_only_a_known_quality_is_called_the_best(window, qapp, media):
    _, d = window
    make_files(media / "movies", "New Film (2010)/New Film (2010) 4K.ts", "New Film (2010)/New Film (2010) 1080p.ts",
               "Odd Film (2011)/Odd Film (2011).ts", "Odd Film (2011)/Odd Film (2011) 720p.ts",
               "Two Film (2012)/Two Film (2012) 720p a.ts", "Two Film (2012)/Two Film (2012) 720p b.ts")
    d.btn_check.click()
    assert wait_until(qapp, lambda: not d.running(), 20)
    best = {r[0][0][3:]: [(c[0][0].split("\n")[0], c[0][1]) for c in r[1]] for r in rows(d.twice)}
    assert best["New Film (2010)"] == [("New Film (2010) 4K.ts", "2160p\nThe best one"), ("New Film (2010) 1080p.ts", "1080p")]
    assert [q for _, q in best["Odd Film (2011)"]] == ["720p", ""]
    assert [q for _, q in best["Two Film (2012)"]] == ["720p", "720p"]


def test_no_warning_while_another_file_has_the_episode(bin_, media):
    gone, asked = bin_(media / "tv/Harbor Lights/Season 01", ["Harbor Lights S01E01-E02.mkv"], "S01E01.mkv", "S01E02.mkv")
    assert gone == ["Harbor Lights S01E01.mkv", "Harbor Lights S01E02.mkv"] and "no longer have" not in asked


def test_a_subtitle_stays_while_another_copy_uses_it(bin_, media):
    gone, asked = bin_(media / "movies/Old Film (1939)", ["Old Film (1939) 720p.mp4"], "720p.mp4")
    assert gone == ["Old Film (1939) 720p.mp4"] and "no longer have" not in asked
    gone, asked = bin_(media / "movies/Old Film (1939)", [], "720p.mp4", "720p.mkv", "1080p.mkv")
    assert sorted(gone) == ["Old Film (1939) 1080p.mkv", "Old Film (1939) 720p.eng.srt", "Old Film (1939) 720p.mkv",
                            "Old Film (1939) 720p.mp4"]
    assert asked.endswith("After this you no longer have Old Film (1939).")


def test_the_parts_of_a_video_go_together(bin_, media):
    parts = [f"Old Film (1939) - cd{n}.avi" for n in (1, 2)]
    gone, asked = bin_(media / "movies/Old Film (1939)", parts, "cd1.avi")
    assert gone == parts and "Move 2 files" in asked


def test_a_drive_without_a_recycle_bin_keeps_the_file(window, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    import checkup
    _, d = window
    told = []
    monkeypatch.setattr(checkup.CheckupWindow, "_bin", staticmethod(lambda p: False))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    choose(d, 1, "720p.mkv", "1080p.mkv")
    d.btn_bin.click()
    assert "left alone" in told[0] and len(rows(d.twice)[0][1]) == 2


def test_the_lists_as_text_and_for_excel(window, qapp, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QFileDialog
    _, d = window
    d.tabs.setCurrentIndex(0)
    d.btn_copy.click()
    assert qapp.clipboard().text() == "Harbor Lights (2002)\n  Season 1: 3 Chapter 1.3\n  Whole seasons: 2, 3\n"
    out = tmp_path / "missing.csv"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    d.btn_save.click()
    with open(out, encoding="utf-8-sig", newline="") as f:
        table = list(csv.reader(f))
    assert table[0] == ["Show", "Season", "Episode", "Title", "Aired"] and len(table) == 9
    assert table[1] == ["Harbor Lights (2002)", "1", "3", "Chapter 1.3", "2002-01-03"]
    out = tmp_path / "twice.txt"
    d.tabs.setCurrentIndex(1)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(out), ""))
    d.btn_save.click()
    assert out.read_text("utf-8").count("Old Film (1939)  ") == 2


def test_chosen_rows_stay_chosen_while_it_goes_on(window, qapp):
    """The pages are filled again and again; without a choice, the buttons mean the whole page."""
    _, d = window
    choose(d, 2, "Galaxy Patrol S01E09")
    d._fill()
    assert [i.text(0) for i in d.unknown.selectedItems()] == ["Galaxy Patrol S01E09.mkv"]
    choose(d, 0, "Chapter 1.3")
    d.missing.topLevelItem(0).setExpanded(True)
    d._fill()
    assert [i.text(0) for i in d.missing.selectedItems()] == ["3.  Chapter 1.3"] and d.missing.topLevelItem(0).isExpanded()
    choose(d, 1, "720p.mkv")
    d._fill()
    assert d.btn_bin.isEnabled() and len(d.twice.selectedItems()) == 1


def test_stopping_and_starting_again(window, qapp, monkeypatch):
    import threading
    _, d = window
    go = threading.Event()
    monkeypatch.setattr(library.LibraryCheck, "_recognize", lambda self, *a: go.wait(10) and (None, library.Found("tv", "x", files=[Path("x")])))
    d.btn_check.click()
    assert d.running() and d.btn_check.text() == "Stop" and not d.with_subtitles.isEnabled()
    assert rows(d.missing)[0][0][0] == "Still looking…"
    d.btn_check.click()
    assert not d.running() and d.status.text().startswith("Stopped.")
    go.set()
    wait_until(qapp, lambda: False, 0.3)
    assert d.found == {} and d.btn_check.text() == "Check Now"


def test_naming_a_show_after_stopping(window, main, qapp, monkeypatch):
    """What was found before Stop can still be worked with."""
    import threading
    w, d = window
    go = threading.Event()
    d.btn_check.click()
    monkeypatch.setattr(library.LibraryCheck, "_movies", lambda self, files: [] if go.wait(10) else [])       # still busy
    assert wait_until(qapp, lambda: any("Something Else" in r[0][0] for r in rows(d.unknown)), 20)
    d.btn_check.click()
    assert not d.running()

    def pick(found, engine):
        m = {"title": "Harbor Lights", "src": "tvmaze", "id": 1}
        return m["title"], (m["src"], m["id"])
    d.choose = pick
    choose(d, 2, "Something Else")
    d.btn_choose.click()
    assert wait_until(qapp, lambda: not d.running(), 10)
    go.set()
    assert not any("Something Else" in r[0][0] for r in rows(d.unknown))
    assert d.status.text().startswith("Checked 3 shows")         # (it isn't counted a second time)


def test_an_error_is_told_and_no_end_is_missed(window, qapp, monkeypatch):
    _, d = window

    def broken(self, *a):
        raise OSError("the drive is gone")
    monkeypatch.setattr(library.LibraryCheck, "_by_folder", broken)
    d.btn_check.click()
    assert wait_until(qapp, lambda: not d.running(), 10)
    assert "It stopped early: the drive is gone" in d.status.text()


def test_without_library_folders(make_window, qapp, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QFileDialog
    w = make_window(root_tv="", root_movie="", root_anime="")
    w.act_checkup.trigger()
    d = w._checkup
    assert "No library folder is set yet" in d.status.text() and not d.btn_check.isEnabled()
    w._set_style("dusk")                     # the window follows the style
    assert d.colors["bg"] == w._look.colors["bg"]
    w.act_checkup.trigger()
    assert w._checkup is d
    d.extra.append(("tv", str(tmp_path)))
    d.show_folders()
    assert d.btn_check.isEnabled()
    d.close()
