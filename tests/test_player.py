"""The Test Subtitles windows: saying whether subtitles fit, moving them by
hand and by ear, saving and undoing."""
import math
import re
import struct
import wave
from pathlib import Path

import pytest

import core
from conftest import make_files, wait, wait_until
from core import Renamer, find_subtitle_siblings, find_video_of
from history import RenameHistory, describe
from subtiming import FILM, PAL, SubtitleFile
from test_subtiming import heard, talk

SAMPLES = Path(__file__).parent / "data" / "media"


@pytest.fixture
def player(qapp):
    pytest.importorskip("PyQt6.QtMultimediaWidgets", exc_type=ImportError)
    import player
    return player


def srt(lines, shift=0.0, speed=1.0):
    """Subtitles that need this shift and speed to fit the lines."""
    def at(t):
        ms = round((t - shift) / speed * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    return "".join(f"{i}\n{at(a)} --> {at(b)}\nLine {i}\n\n" for i, (a, b) in enumerate(lines, 1)
                   if a >= shift).encode()


@pytest.fixture
def film(tmp_path):
    """A film (an empty file) whose subtitle comes 6.5 seconds too early."""
    folder = tmp_path / "Film (2020)"
    folder.mkdir()
    (folder / "Film (2020).mkv").write_bytes(b"")
    (folder / "Film (2020).en.srt").write_bytes(srt(talk(1), 6.5))
    return folder / "Film (2020).mkv"


@pytest.fixture
def dialog(player, film, tmp_path):
    renamer = Renamer(RenameHistory(tmp_path / "settings" / "history.json"))
    d = player.TimingDialog(film, renamer, find_subtitle_siblings(film), listen=False)
    yield d
    d._set(0.0, 1.0)                         # nothing to ask about
    d.reject()


def hear(qapp, d, speech, whole=True):
    """As if the video's sound had been read (or only its beginning)."""
    d._speech[:] = speech
    d._heard_all = whole
    d._judged = False
    d._judge()
    assert wait_until(qapp, lambda: not d._judging, 20)


# ── does it fit? ─────────────────────────────────────────────────────
def test_it_says_what_is_wrong_and_fixes_it(dialog, qapp, film):
    sub = film.with_name("Film (2020).en.srt")
    before = sub.read_bytes()
    first = dialog.subtitle.cues[0]
    assert dialog.text_at(first.start + 0.1) == "Line 2"          # (line 1 came before the video)
    assert dialog.btn_fix.isHidden() and not dialog.btn_save.isEnabled()

    hear(qapp, dialog, heard(talk(1)))
    assert re.search(r"The subtitles come 6\.\d seconds too early\.$", dialog.note.text())
    assert dialog.shift == 0 and not dialog.btn_fix.isHidden()    # nothing is moved before it is asked to
    dialog.btn_fix.click()
    assert dialog.shift == pytest.approx(6.5, abs=0.25) == dialog.exact.value() == dialog.strip.shift
    assert "now they fit" in dialog.note.text() and dialog.btn_fix.isHidden()
    assert dialog.text_at(first.start + 0.1) == ""
    assert dialog.text_at(first.start + dialog.shift + 0.1) == "Line 2"
    assert sub.read_bytes() == before        # only Save writes

    shift = dialog.shift
    dialog.btn_save.click()
    assert SubtitleFile(sub).cues[0].start == pytest.approx(first.start + shift, abs=0.002)
    assert dialog.shift == 0 and not dialog.btn_save.isEnabled() and dialog.note.text().startswith("Saved.")
    assert wait_until(qapp, lambda: dialog._judged, 20)
    dialog._news = ""
    dialog._tell()
    assert dialog.note.text() == "The subtitles fit this video."

    batch = dialog.renamer.history.last_undoable()
    assert describe(batch) == "New timing for Film (2020).en.srt"
    again = Renamer(RenameHistory(dialog.renamer.history.path))      # the app was closed in between
    result = again.undo_last()
    assert [str(o.dst) for o in result.succeeded] == [str(sub)]
    assert sub.read_bytes() == before
    assert list((film.parents[1] / "settings" / "subtitle originals").iterdir()) == []


def test_subtitles_of_another_film_are_left_alone(dialog, qapp):
    hear(qapp, dialog, heard(talk(5)))
    assert "Can't tell" in dialog.note.text() and dialog.btn_fix.isHidden()
    dialog._set(1.2, 1.0)
    assert dialog.btn_fix.isHidden() and dialog.shift == 1.2


def test_the_beginning_is_often_enough_and_the_rest_makes_it_exact(dialog, qapp, film):
    speech = heard(talk(1))
    hear(qapp, dialog, speech[:4 * 60 * 100], whole=False)
    assert dialog._answer is None                                 # too early to say anything
    hear(qapp, dialog, speech[:12 * 60 * 100], whole=False)
    assert dialog._answer.shift == pytest.approx(6.5, abs=0.4) and not dialog._judged
    dialog.btn_fix.click()
    used = dialog.shift
    dialog._answer = dialog._fixed = type(dialog._answer)(used + 0.3, 1.0, 9.0)      # (a less exact first answer)
    dialog._set(used + 0.3, 1.0)
    hear(qapp, dialog, speech)
    assert dialog.shift == pytest.approx(used, abs=0.1) and dialog._judged           # moved to the better one
    dialog._set(3.0, 1.0)
    hear(qapp, dialog, speech)
    assert dialog.shift == 3.0                                    # never over a timing set by hand


def test_a_wrong_speed_is_named(dialog, player, qapp, film):
    sub = film.with_name("Film (2020).en.srt")
    sub.write_bytes(srt(talk(1), 3.0, PAL / FILM))
    dialog._load(sub)
    hear(qapp, dialog, heard(talk(1)))
    assert "run too fast for this video: 3" in dialog.note.text() and "minutes" not in dialog.note.text()
    dialog.btn_fix.click()
    assert dialog.speed == PAL / FILM and dialog.speeds.currentIndex() == 1
    assert "running slower: now they fit" in dialog.note.text()


# ── moving by hand ───────────────────────────────────────────────────
def test_moving_by_hand(dialog, player):
    for b in dialog.nudges[:2]:              # -1 s, -0.1 s
        b.click()
    assert dialog.shift == -1.1 and dialog.exact.value() == -1.1
    dialog.exact.setValue(95.3)
    assert dialog.shift == 95.3 == dialog.strip.shift
    dialog.speeds.setCurrentIndex(1)
    dialog.speeds.activated.emit(1)
    assert (dialog.shift, dialog.speed) == (95.3, player.SPEEDS[1])
    assert "95.30 seconds later, running slower" in dialog.note.text()
    dialog.btn_reset.click()
    assert (dialog.shift, dialog.speed, dialog.exact.value()) == (0, 1.0, 0)


def SubtitleFile_of(d):
    """The lines as Save New Timing would write them."""
    copy = d.subtitle.path.with_name("copy.srt")
    copy.write_bytes(d.subtitle.retimed(d.shift, d.speed))
    return SubtitleFile(copy).cues


def test_dragging_moves_the_whole_subtitle(dialog, player, qapp):
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    strip = dialog.strip
    strip.resize(1000, 92)
    cue = dialog.subtitle.cues[3]
    strip.now, strip.speech = cue.start, bytearray(heard(talk(1)))
    assert (cue.start, cue.end, cue.text) in strip.visible_lines()
    assert all(b > a for a, b in strip.talking()) and strip.talking()
    strip.grab()                             # draws without errors

    def mouse(kind, x, y):
        event = QMouseEvent(kind, QPointF(x, y), strip.mapToGlobal(QPointF(x, y)), Qt.MouseButton.LeftButton,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        qapp.sendEvent(strip, event)
    talking, lines = (row.center().y() for row in strip._rows())
    T = QMouseEvent.Type
    mouse(T.MouseButtonPress, 500, lines)
    mouse(T.MouseMove, 500 + 2 * strip._scale(), lines)
    mouse(T.MouseButtonRelease, 500 + 2 * strip._scale(), lines)
    assert dialog.shift == pytest.approx(2.0, abs=0.01)
    moved = SubtitleFile_of(dialog)
    assert {round(b.start - a.start, 2) for a, b in zip(dialog.subtitle.cues, moved)} == {dialog.shift}

    wanted = []
    strip.wanted.connect(wanted.append)
    mouse(T.MouseButtonPress, strip._x(cue.start + 3), talking)          # a click goes there
    mouse(T.MouseButtonRelease, strip._x(cue.start + 3), talking)
    assert wanted == [pytest.approx(cue.start + 3, abs=0.02)]


def test_the_subtitle_is_drawn_into_the_picture(dialog, qapp):
    from PyQt6.QtGui import QImage
    from PyQt6.QtMultimedia import QVideoFrame
    sink = dialog.picture.videoSink()
    if not hasattr(QVideoFrame, "toImage"):
        pytest.skip("Qt is too old")
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(0)
    try:
        sink.setVideoFrame(QVideoFrame(image))
    except TypeError:
        pytest.skip("Qt before 6.8")
    dialog.picture.say("Hello", still=True)
    assert sink.videoFrame().isValid() and sink.videoFrame().subtitleText() == "Hello"
    dialog.picture.say("", still=True)
    assert sink.videoFrame().subtitleText() == ""


def test_every_speed_has_a_name(player):
    assert list(player.SPEED_NAMES) == list(player.SPEEDS)


def test_closing_asks_about_changes(dialog, player, film, monkeypatch):
    B = player.QMessageBox.StandardButton
    answers = [B.Cancel, B.Save]
    monkeypatch.setattr(player.QMessageBox, "question", lambda *a: answers.pop(0))
    before = film.with_name("Film (2020).en.srt").read_bytes()
    dialog.show()
    dialog._set(2.0, 1.0)
    dialog.close()
    assert dialog.isVisible()
    dialog.close()
    assert not dialog.isVisible() and answers == []
    assert film.with_name("Film (2020).en.srt").read_bytes() != before


def test_full_screen_shows_only_the_picture(dialog, qapp):
    dialog.show()
    dialog._full_screen()
    assert dialog.isFullScreen() and dialog.verdict.isHidden() and dialog.strip.isHidden()
    dialog._nudge(0.1)
    assert dialog._flash == "Subtitles 0.10 seconds later"
    dialog.reject()                          # Esc: back, not closed
    assert dialog.isVisible() and not dialog.isFullScreen() and not dialog.verdict.isHidden()
    assert not dialog.strip.isHidden()


# ── what can't be tested ─────────────────────────────────────────────
def test_a_video_without_subtitles_opens_and_says_so(player, tmp_path):
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"")
    d = player.TimingDialog(video, Renamer(), [])
    assert "No subtitle was found" in d.note.text() and d._reader is None
    assert d.btn_fix.isHidden() and d.btn_check.isHidden() and d.strip.isHidden()
    assert not (d.btn_save.isEnabled() or d.exact.isEnabled() or d.nudges[0].isEnabled())
    d.reject()


def test_subtitles_inside_the_video_can_be_watched(player, qapp):
    video = SAMPLES / "subtitles_inside.mkv"
    d = player.TimingDialog(video, Renamer(), [])
    d.show()
    if not wait_until(qapp, lambda: d.files.count() == 2, 10):
        pytest.skip("Qt can't open videos here")
    assert [d.files.itemText(i) for i in range(2)] == ["In the video: English", "In the video: German – Signs"]
    assert d.track == 0 and "inside the video" in d.note.text()
    assert wait_until(qapp, lambda: d.player.activeSubtitleTrack() == 0, 5)
    d.files.setCurrentIndex(1)
    d.files.activated.emit(1)
    assert d.track == 1 and d.player.activeSubtitleTrack() == 1 and not d.btn_save.isEnabled()
    d.reject()


def test_the_sound_of_a_video_is_read_and_the_file_let_go(player, qapp, tmp_path):
    pytest.importorskip("webrtcvad")
    sound = tmp_path / "sound.wav"
    with wave.open(str(sound), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<hh", v, v) for v in
                               (int(9000 * math.sin(i / 20)) for i in range(44100 * 32))))
    pieces, end = [], []
    reader = player.SoundReader(sound)
    reader.heard.connect(lambda who, speech: pieces.append((who, speech)))
    reader.done.connect(lambda who, problem: end.append((who, problem)))
    reader.start()
    assert wait_until(qapp, lambda: end, 30)
    assert reader.wait(5000)
    assert end == [(reader, "")] and {who for who, _ in pieces} == {reader}
    assert len(pieces) > 2 and sum(len(p) for _, p in pieces) == pytest.approx(3200, abs=10)          # 32 seconds
    sound.rename(tmp_path / "moved.wav")                          # Windows refuses this for an open file


def test_nothing_asks_qt_who_sent_a_signal():
    """sender() can name another thread's object: pieces of sound got lost that way."""
    for f in (Path(core.__file__).parent / n for n in ("player.py", "ui.py", "watchfolder.py")):
        assert not re.search(r"\.sender\(\)", f.read_text("utf-8")), f.name


def test_a_file_without_sound_gives_a_message(player, qapp, film):
    pytest.importorskip("webrtcvad")
    film.write_bytes(b"not a video")
    d = player.TimingDialog(film, Renamer(), find_subtitle_siblings(film))
    assert wait_until(qapp, lambda: d._reader is None, 30)
    assert "No sound could be read" in d._problem and not d.btn_check.isHidden()
    d.reject()


# ── many videos ──────────────────────────────────────────────────────
@pytest.fixture
def fake_sound(player, monkeypatch):
    """Videos whose sound is in a table: {video name: speech or an error}."""
    from PyQt6.QtCore import QObject, QTimer, pyqtSignal
    table, log = {}, []

    class Reader(QObject):
        heard = pyqtSignal(object, bytes)
        done = pyqtSignal(object, str)

        def __init__(self, path, parent=None):
            super().__init__(parent)
            self.path, self.stopped = Path(path), False

        def start(self):
            log.append(self.path.name)
            QTimer.singleShot(10, self._tell)

        def _tell(self):
            if self.stopped or self.path.name not in table:      # (unknown videos are never finished)
                return
            sound = table[self.path.name]
            if isinstance(sound, bytes):
                self.heard.emit(self, sound)
            self.done.emit(self, sound if isinstance(sound, str) else "")

        def stop(self):
            self.stopped = True
            log.append("stop")

        def wait(self, *_):
            return True
    monkeypatch.setattr(player, "SoundReader", Reader)
    Reader.table, Reader.log = table, log
    return Reader


@pytest.fixture
def season(tmp_path, fake_sound):
    folder = tmp_path / "Season 01"
    videos = make_files(folder, *(f"Show S01E0{n}.mkv" for n in range(1, 6)))
    for n, shift in ((1, 0.0), (2, -4.0), (3, 12.5), (4, 0.0)):
        (folder / f"Show S01E0{n}.en.srt").write_bytes(srt(talk(n), shift))
        fake_sound.table[f"Show S01E0{n}.mkv"] = heard(talk(n if n != 4 else 9))
    return videos


def test_a_whole_season_is_tested_and_fixed_at_once(player, qapp, season, tmp_path):
    renamer = Renamer(RenameHistory(tmp_path / "settings" / "history.json"))
    d = player.TestAllDialog(season, renamer, find_subtitle_siblings)
    assert wait_until(qapp, lambda: not d.checker.todo, 30)
    assert [r[2] for r in d.rows] == ["fits", "off", "off", "unsure", "none"]
    assert re.search(r"[34]\.\d seconds too late", d.table.item(1, 2).text())
    assert re.search(r"12\.\d seconds too early", d.table.item(2, 2).text())
    assert d.note.text() == "Done.  1 fit  ·  2 don't fit  ·  1 to watch yourself  ·  1 without subtitles"
    assert d.btn_fix.text() == "Fix 2 Subtitles"
    before = [find_subtitle_siblings(v)[0].read_bytes() for v in season[:4]]
    d.btn_fix.click()
    after = [find_subtitle_siblings(v)[0].read_bytes() for v in season[:4]]
    assert [a == b for a, b in zip(before, after)] == [True, False, False, True]
    assert d.table.item(2, 2).text().startswith("Fixed: moved 12.") and not d.btn_fix.isEnabled()
    assert len(renamer.history.batches()) == 1                    # one undo for all
    renamer.undo_last()
    assert [find_subtitle_siblings(v)[0].read_bytes() for v in season[:4]] == before
    d.reject()


def test_closing_while_testing_stops_it(player, qapp, season, fake_sound):
    fake_sound.table.clear()                 # nothing is ever finished
    d = player.TestAllDialog(season, Renamer(), find_subtitle_siblings)
    assert "Testing video 1 of 4" in d.note.text()
    d.reject()
    assert fake_sound.log == ["Show S01E01.mkv", "stop"] and d.checker.todo == []


def test_a_double_click_opens_that_video(player, qapp, season):
    opened, changed = [], []
    (season[3].parent / "Show S01E04.de.srt").write_bytes(srt(talk(4)))
    d = player.TestAllDialog(season, Renamer(), find_subtitle_siblings,
                             open_one=lambda *a: opened.append(a) or changed)
    assert wait_until(qapp, lambda: not d.checker.todo, 30)
    german, english = 3, 4
    assert [d.table.item(row, 1).text() for row in (german, english)] == ["Show S01E04.de.srt", "Show S01E04.en.srt"]
    d.table.cellDoubleClicked.emit(english, 0)               # only watched
    assert [(v.name, s.name) for v, s in opened] == [("Show S01E04.mkv", "Show S01E04.en.srt")]
    assert "Changed" not in d.table.item(german, 2).text() + d.table.item(english, 2).text()
    changed.append(season[3].parent / "Show S01E04.de.srt")  # the other one was chosen there and moved
    d.table.cellDoubleClicked.emit(english, 0)
    assert d.table.item(german, 2).text() == "Changed by you"
    assert "Changed" not in d.table.item(english, 2).text()
    d.reject()


# ── saving and undoing ───────────────────────────────────────────────
def test_undo_keeps_a_subtitle_that_was_changed_since(tmp_path):
    sub = tmp_path / "a.srt"
    sub.write_bytes(b"one")
    r = Renamer(RenameHistory(tmp_path / "settings" / "history.json"))
    r.save_subtitle(sub, b"two")
    sub.write_bytes(b"downloaded again")
    result = r.undo_last()
    assert "changed since" in result.failed[0].error
    assert sub.read_bytes() == b"downloaded again"
    sub.write_bytes(b"two")
    assert r.undo_last().succeeded and sub.read_bytes() == b"one"


def test_two_changes_are_undone_one_by_one(tmp_path):
    sub = tmp_path / "a.srt"
    sub.write_bytes(b"one")
    r = Renamer()                            # no history file (temp folder)
    r.save_subtitle(sub, b"two")
    r.save_subtitle(sub, b"three")
    r.undo_last()
    assert sub.read_bytes() == b"two"
    r.undo_last()
    assert sub.read_bytes() == b"one"


def test_originals_leave_with_the_history(tmp_path):
    sub = tmp_path / "a.srt"
    sub.write_bytes(b"0")
    r = Renamer(RenameHistory(tmp_path / "settings" / "history.json", limit=3))
    for i in range(1, 8):
        r.save_subtitle(sub, str(i).encode())
    kept = tmp_path / "settings" / "subtitle originals"
    assert sorted(p.read_bytes() for p in kept.iterdir()) == [b"4", b"5", b"6"]


def test_a_failed_save_changes_nothing(tmp_path, monkeypatch):
    sub = tmp_path / "a.srt"
    sub.write_bytes(b"one")
    r = Renamer(RenameHistory(tmp_path / "settings" / "history.json"))

    def full(*a):
        raise OSError("disk full")
    monkeypatch.setattr(core, "write_atomic", full)
    with pytest.raises(OSError):
        r.save_subtitle(sub, b"two")
    assert sub.read_bytes() == b"one" and not r.can_undo()


def test_many_at_once_with_one_that_fails(tmp_path):
    subs = [tmp_path / f"{n}.srt" for n in "abcd"]
    for s in subs[:3]:
        s.write_bytes(b"old")
    r = Renamer(RenameHistory(tmp_path / "settings" / "history.json"))
    failed = r.save_subtitles([(s, b"new") for s in subs])        # the last one doesn't exist
    assert [p for p, _ in failed] == [subs[3]]
    assert [s.read_bytes() for s in subs[:3]] == [b"new"] * 3
    assert describe(r.history.last_undoable()) == "New timing for 3 subtitles"
    assert len(r.undo_last().succeeded) == 3 and subs[0].read_bytes() == b"old"


# ── which video a subtitle belongs to ────────────────────────────────
@pytest.mark.parametrize("sub", ["Show.S01E02.en.srt", "Subs/Show.S01E02.srt", "Subs/Show.S01E02/2_English.srt"])
def test_the_video_of_a_subtitle(tmp_path, sub):
    for name in ("Show.S01E01.mkv", "Show.S01E02.mkv", "Show.S01E02-sample.mkv"):
        (tmp_path / name).write_bytes(b"")
    (tmp_path / sub).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / sub).write_bytes(b"")
    assert find_video_of(tmp_path / sub) == tmp_path / "Show.S01E02.mkv"


def test_a_subtitle_without_a_video(tmp_path):
    (tmp_path / "Other.mkv").write_bytes(b"")
    (tmp_path / "Film.srt").write_bytes(b"")
    assert find_video_of(tmp_path / "Film.srt") is None


# ── from the main window ─────────────────────────────────────────────
@pytest.fixture
def opened(player, film, monkeypatch):
    """What the main window opens the player with."""
    log = []

    class Fake:
        def __init__(self, video, renamer, subtitles, first, parent, colors=None, volume=80, words=True):
            log.append((video, [s.name for s in subtitles], first))
            self.saved = [film.with_name("Film (2020).en.srt")]
            self.volume = type("V", (), {"value": lambda self: 35})()

        def exec(self):
            pass

        def deleteLater(self):
            pass
    monkeypatch.setattr(player, "TimingDialog", Fake)
    return log


def test_the_button_asks_for_a_video_when_the_list_is_empty(make_window, main, film, opened, monkeypatch):
    w = make_window()
    monkeypatch.setattr(main.QFileDialog, "getOpenFileName", lambda *a: (str(film), ""))
    w.btn_test.click()
    assert opened == [(film, ["Film (2020).en.srt"], None)]
    assert "New timing saved" in w.status.currentMessage()
    assert make_window.saved["player_volume"] == 35
    monkeypatch.setattr(main.QFileDialog, "getOpenFileName", lambda *a: ("", ""))
    w.act_timing.trigger()
    assert len(opened) == 1


def test_the_chosen_file_is_tested(make_window, film, opened, tmp_path):
    w = make_window()
    other, = make_files(tmp_path, "Other (2021).mkv")
    w._add_files_to_list([film, film.with_name("Film (2020).en.srt"), other])
    w.act_timing.trigger()                   # nothing chosen: the first video
    w.file_list.item(2).setSelected(True)
    w.act_timing.trigger()
    w.file_list.itemDoubleClicked.emit(w.file_list.item(1))       # a subtitle: its video, starting with it
    assert [(v, first) for v, _, first in opened] == [(film, None), (other, None),
                                                      (film, film.with_name("Film (2020).en.srt"))]
    assert not w.btn_test.isHidden()
    w._set_layout("classic")
    assert not w.btn_test.isHidden()


def test_test_all_takes_the_list_or_a_folder(make_window, main, player, season, monkeypatch):
    seen = []

    class Fake:
        def __init__(self, videos, renamer, subtitles_of, parent, colors, open_one, words):
            seen.append([v.name for v in videos])

        def exec(self):
            pass

        def deleteLater(self):
            pass
    monkeypatch.setattr(player, "TestAllDialog", Fake)
    monkeypatch.setattr(main.QFileDialog, "getExistingDirectory", lambda *a: str(season[0].parent))
    w = make_window()
    w.act_test_all.trigger()
    w._add_files_to_list(season[:2])
    w.act_test_all.trigger()
    assert [len(s) for s in seen] == [5, 2]


def test_downloaded_subtitles_that_dont_fit_are_moved(make_window, qapp, season):
    w = make_window()
    subs = [find_subtitle_siblings(v)[0] for v in season[:4]]
    before = [s.read_bytes() for s in subs]
    w._fix_downloaded(subs)
    assert wait_until(qapp, lambda: w._checker is None, 30)
    assert [s.read_bytes() == b for s, b in zip(subs, before)] == [True, False, False, True]
    assert SubtitleFile(subs[1]).cues[5].start == pytest.approx(SubtitleFile(subs[0].with_name("Show S01E02.en.srt"))
                                                                .cues[5].start)
    assert "2 downloaded subtitles" in w.status.currentMessage()
    w = make_window(subs_fix_timing=False)
    w._fix_downloaded(subs)
    assert w._checker is None


def test_renaming_waits_for_nobody_and_the_check_goes_on(make_window, qapp, season, fake_sound, tmp_path):
    """The check keeps a video open, and Windows doesn't rename open files."""
    w = make_window()
    speech = fake_sound.table.pop("Show S01E02.mkv")              # this one takes long
    w._fix_downloaded([find_subtitle_siblings(season[1])[0]])
    wait(qapp, 50)
    new = tmp_path / "lib" / "New S01E02.mkv"
    new.parent.mkdir()
    fake_sound.table["New S01E02.mkv"] = speech
    old = find_subtitle_siblings(season[1])[0].read_bytes()
    w._place_groups([((season[1], new), [(find_subtitle_siblings(season[1])[0], new.with_suffix(".en.srt"))])],
                    str(new.parent))
    assert fake_sound.log[:3] == ["Show S01E02.mkv", "stop", "New S01E02.mkv"]
    assert wait_until(qapp, lambda: w._checker is None, 30)
    assert new.with_suffix(".en.srt").read_bytes() != old


@pytest.mark.parametrize("way", ["menu", "history"])
def test_undo_waits_for_nobody_either(make_window, main, qapp, season, fake_sound, monkeypatch, way):
    from PyQt6.QtWidgets import QMessageBox
    w = make_window()
    subs = [find_subtitle_siblings(v)[0] for v in season[:2]]
    assert w.renamer.save_subtitle(subs[0], b"changed") is None
    fake_sound.table.clear()                                     # listening never ends
    w._fix_downloaded(subs[1:])
    wait(qapp, 50)
    busy, real = [], w.renamer.undo_batch
    monkeypatch.setattr(w.renamer, "undo_batch", lambda b: busy.append(w._checker) or real(b))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    if way == "menu":
        w._undo()
    else:
        def use(dlg):
            assert w._checker is not None                        # only looking at the list stops nothing
            dlg.batch_list.selectRow(0)
            dlg.btn_undo.click()
        monkeypatch.setattr(main.HistoryDialog, "exec", use)
        w._show_history()
    assert busy == [None] and subs[0].read_bytes() != b"changed"
    assert fake_sound.log == ["Show S01E02.mkv", "stop", "Show S01E02.mkv"]      # and goes on, as the video is still there
    w._stop_checker()


def test_only_one_check_runs_at_a_time(make_window, qapp, season, fake_sound):
    w = make_window()
    fake_sound.table.clear()
    subs = [find_subtitle_siblings(v)[0] for v in season[:3]]
    w._fix_downloaded(subs[:1])
    w._start_checker([(season[1], [subs[1]])])                   # more to do while the first one is listening
    assert fake_sound.log == ["Show S01E01.mkv", "stop", "Show S01E01.mkv"]
    assert [v.name for v, _ in w._checker.todo] == ["Show S01E01.mkv", "Show S01E02.mkv"]
    w._start_checker([])
    assert len(fake_sound.log) == 3                              # nothing new: it isn't disturbed
    w._stop_checker()


def test_what_the_user_saved_is_not_moved_again(make_window, qapp, season, fake_sound, monkeypatch):
    """The subtitle was just downloaded and is still being tested, when the user sets its timing by hand."""
    import player
    w = make_window()
    sub, speech = find_subtitle_siblings(season[1])[0], fake_sound.table.pop("Show S01E02.mkv")
    w._fix_downloaded([sub, find_subtitle_siblings(season[2])[0]])
    wait(qapp, 50)
    mine = SubtitleFile(sub).retimed(1.0)

    def by_hand(dlg):
        assert w._checker is None                                # (it would read the same video)
        w.renamer.save_subtitle(sub, mine)
        dlg.saved.append(sub)
    monkeypatch.setattr(player.TimingDialog, "exec", by_hand)
    fake_sound.table["Show S01E02.mkv"] = speech
    w._open_player(season[1])
    assert wait_until(qapp, lambda: w._checker is None, 30)
    assert sub.read_bytes() == mine and "Show S01E03" in w.status.currentMessage()      # the other one goes on
    w._undo()
    assert sub.read_bytes() != mine


def test_a_double_click_does_not_pause(player, qapp):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    picture, seen = player.Picture(), []
    picture.clicked.connect(lambda: seen.append("play or pause"))
    picture.double_clicked.connect(lambda: seen.append("full screen"))
    left = Qt.MouseButton.LeftButton
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
                 QEvent.Type.MouseButtonRelease):
        qapp.sendEvent(picture, QMouseEvent(kind, QPointF(5, 5), QPointF(5, 5), left, left, Qt.KeyboardModifier.NoModifier))
    assert seen == ["play or pause", "play or pause", "full screen"]       # paused for a moment, and plays on


# ── the words (Whisper) ──────────────────────────────────────────────
@pytest.fixture
def whisper(player, monkeypatch):
    """Whisper with answers from a table: {subtitle's name: spoken.Opinion}."""
    answers, asked = {}, []

    def compare(video, subtitles, sound, speech, tell=lambda n: None, stop=lambda: False, memory=None):
        asked.append([s.path.name for s in subtitles])
        tell(3)
        return {s.path: answers[s.path.name] for s in subtitles}
    monkeypatch.setattr(player, "can_compare_words", lambda: True)
    monkeypatch.setattr(player, "compare_words", compare)
    compare.answers, compare.asked = answers, asked
    return compare


@pytest.fixture
def word_dialog(player, whisper, film, tmp_path):
    d = player.TimingDialog(film, Renamer(RenameHistory(tmp_path / "settings" / "history.json")),
                            find_subtitle_siblings(film), listen=False)
    d._sound = object()
    yield d
    d._reset()
    d.reject()


def test_subtitles_of_something_else_are_recognized(word_dialog, whisper, qapp):
    from spoken import Opinion
    whisper.answers["Film (2020).en.srt"] = Opinion("wrong", None, "en")
    hear(qapp, word_dialog, heard(talk(1)))                      # even when the rhythm seems to fit
    assert wait_until(qapp, lambda: word_dialog._words is not None)
    assert "other words are spoken" in word_dialog.note.text()
    assert word_dialog.btn_fix.isHidden()


def test_another_cut_is_fixed_in_parts_and_saved(word_dialog, whisper, qapp, film):
    from spoken import Opinion
    from subtiming import Timing
    d, before = word_dialog, SubtitleFile(find_subtitle_siblings(film)[0]).cues
    middle = before[len(before) // 2].start
    whisper.answers["Film (2020).en.srt"] = Opinion("parts", Timing(0.0, 1.0, 3.0, ((-1e9, 1.0), (middle, -4.0))), "en")
    hear(qapp, d, heard(talk(1)))
    assert wait_until(qapp, lambda: d._words is not None)
    assert "another cut" in d.note.text() and not d.btn_fix.isHidden()
    d.btn_fix.click()
    assert d._changed() and d.btn_save.isEnabled() and "one by one" in d.note.text() and "now they fit" in d.note.text()
    assert d.subtitle.cues[0].start == pytest.approx(before[0].start + 1)
    d.btn_reset.click()                                          # back, and again
    assert not d._changed() and d.subtitle.cues[0].start == before[0].start and not d.btn_fix.isHidden()
    d.btn_fix.click()
    assert d._save()
    after = {c.text: c.start for c in SubtitleFile(find_subtitle_siblings(film)[0]).cues}
    assert {round(after[c.text] - c.start, 2) for c in before[:len(before) // 2]} == {1.0}
    assert {round(after[c.text] - c.start, 2) for c in before[len(before) // 2:]} == {-4.0}


def test_words_tell_the_timing_when_the_rhythm_cant(word_dialog, whisper, qapp):
    from spoken import Opinion
    from subtiming import Timing
    whisper.answers["Film (2020).en.srt"] = Opinion("fits", Timing(6.5, 1.0, 3.0), "en")
    hear(qapp, word_dialog, heard(talk(5)))                      # a rhythm that fits nowhere
    assert wait_until(qapp, lambda: word_dialog._words is not None)
    assert "6.5 seconds too early" in word_dialog.note.text()


def test_closing_stops_comparing(player, whisper, film, tmp_path, qapp, monkeypatch):
    import threading
    stopped, go = [], threading.Event()

    def slow(video, subtitles, sound, speech, tell, stop, memory):
        go.wait(10)
        stopped.append(stop())
        return {}
    monkeypatch.setattr(player, "compare_words", slow)
    d = player.TimingDialog(film, Renamer(RenameHistory(tmp_path / "h.json")), find_subtitle_siblings(film), listen=False)
    d._sound = object()
    hear(qapp, d, heard(talk(1)))
    assert wait_until(qapp, lambda: d._comparing)
    d.reject()
    go.set()
    assert wait_until(qapp, lambda: stopped == [True])


def test_the_language_in_a_name(player):
    assert player.language_of("Film (2020).mkv", "Film (2020).en.srt") == "en"
    assert player.language_of("Film (2020).mkv", "Film (2020).ger.forced.srt") == "de"
    assert player.language_of("Film (2020).mkv", "Film (2020).srt") == ""

