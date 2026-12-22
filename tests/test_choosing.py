"""Preview asks which show it is, picks are remembered, and one click fixes
a whole show. The window runs against a small made-up TVMaze."""
import pytest

from conftest import fake_maze, make_files, wait_until

EPISODES = [(1, n, f"Part {n}") for n in range(1, 7)]
OFFICES = [dict(id=1, name="The Office", year=2005, weight=98, episodes=EPISODES,
                network={"name": "NBC", "country": {"name": "United States", "code": "US"}}),
           dict(id=2, name="The Office", year=2001, weight=80, episodes=EPISODES,
                network={"name": "BBC", "country": {"name": "United Kingdom", "code": "GB"}})]


@pytest.fixture
def office(make_window, tmp_path):
    w = make_window(media_type="tv", root_tv=str(tmp_path / "tv"), use_tvmaze=True)
    w.tvmaze = fake_maze(*OFFICES)
    return w


def _answer(monkeypatch, main, *answers):
    """Stand-ins for the user, one per question; returns the questions asked."""
    asked = []

    def exec_(dlg):
        asked.append(dlg)
        return answers[min(len(asked), len(answers)) - 1](dlg)
    monkeypatch.setattr(main.MatchSelectorDialog, "exec", exec_)
    monkeypatch.setattr(main.MatchSelectorDialog, "_load_poster", lambda *a: None)
    return asked


def _pick(year):
    def answer(dlg):
        dlg.selected_match = next(m for m in dlg.matches if str(m["year"]) == year)
        return dlg.DialogCode.Accepted
    return answer


def _preview(w, qapp, files):
    w._add_files_to_list(files)
    w._preview()
    assert wait_until(qapp, lambda: not w._scanning, timeout=10)
    return w.table.get_cands()


def test_preview_always_asks_and_offers_the_best_match_first(main, office, qapp, tmp_path, monkeypatch):
    asked = _answer(monkeypatch, main, _pick("2005"))
    files = make_files(tmp_path / "dl", "The.Office.US.S01E01.720p.mkv", "The.Office.US.S01E02.720p.mkv")
    cands = _preview(office, qapp, files)
    assert len(asked) == 1 and asked[0].matches[0]["year"] in (2005, "2005") and asked[0].matches[0]["reason"]
    assert [(c.title, c.year) for c in cands] == [("The Office", "2005")] * 2
    assert all(c.reason.startswith("You chose this show") and c.confidence > 0.85 for c in cands)
    _preview(office, qapp, files)                         # sure or not: it asks every time
    assert len(asked) == 2 and asked[1].matches[0]["reason"] == "You chose this before"


def test_preview_asks_even_when_nothing_is_found(main, office, qapp, tmp_path, monkeypatch):
    office.tvmaze = fake_maze()
    asked = _answer(monkeypatch, main, lambda dlg: dlg.DECIDE)
    cands = _preview(office, qapp, make_files(tmp_path / "dl", "Zzqx.Unheard.Of.S01E01.mkv"))
    assert len(asked) == 1 and not asked[0].matches and "Nothing found" in asked[0].note.text()
    assert cands[0].confidence < 0.85


def test_one_answer_for_all_the_rest(main, office, qapp, tmp_path, monkeypatch):
    asked = _answer(monkeypatch, main, lambda dlg: dlg.DECIDE_ALL)
    files = make_files(tmp_path / "dl", "The.Office.US.S01E01.720p.mkv", "Other.Show.S01E01.mkv", "Third.S01E01.mkv")
    assert len(_preview(office, qapp, files)) == 3 and len(asked) == 1


def test_cancel_stops_the_preview(main, office, qapp, tmp_path, monkeypatch):
    asked = _answer(monkeypatch, main, lambda dlg: dlg.DialogCode.Rejected)
    files = make_files(tmp_path / "dl", "The.Office.US.S01E01.720p.mkv", "Other.Show.S01E01.mkv")
    assert _preview(office, qapp, files) == [] and len(asked) == 1
    assert office.btn_preview.isEnabled() and "cancelled" in office.status.currentMessage()


def test_one_click_changes_the_whole_show_and_is_remembered(main, office, qapp, tmp_path, monkeypatch):
    _answer(monkeypatch, main, _pick("2005"))
    files = make_files(tmp_path / "dl", *(f"The.Office.S01E0{n}.720p.mkv" for n in (1, 2, 3)))
    _preview(office, qapp, files)
    from PyQt6.QtWidgets import QMenu
    office.table.clearSelection(); office.table.selectRow(1)
    menu = QMenu()
    office._fill_other_matches(menu)
    assert menu.title() == "Wrong Show? Change All 3 Files To"
    uk = next(a for a in menu.actions() if "2001" in a.text())
    uk.trigger()
    assert wait_until(qapp, lambda: not office._scanning, timeout=10)
    assert {c.year for c in office.table.get_cands()} == {"2001"}
    # the next batch of this name, also in the watch folder and the command line
    new = make_files(tmp_path / "dl2", "The.Office.S01E04.720p.mkv")[0]
    cand = office._engine().match(new, "tv")
    assert cand.year == "2001" and cand.reason.startswith("You chose this show before")


def test_searching_in_the_chooser(main, office, qapp):
    engine = office._engine()
    dlg = main.MatchSelectorDialog("x", [], office, search=lambda t: engine.search_title(t, "tv"), query="the office", more=0)
    dlg._load_poster = lambda *a: None
    dlg._search()
    assert wait_until(qapp, lambda: dlg.btn_search.isEnabled(), timeout=10)
    assert {str(m["year"]) for m in dlg.matches} == {"2005", "2001"}
    dlg.close()
