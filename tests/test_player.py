"""The Fix Subtitle Timing window: moving, finding, saving and undoing."""
import math
import struct
import wave
from pathlib import Path

import pytest

import core
from conftest import wait_until
from core import Renamer, find_subtitle_siblings, find_video_of
from history import RenameHistory, describe
from subtiming import SubtitleFile
from test_subtiming import heard, talk


@pytest.fixture
def player(qapp):
    pytest.importorskip("PyQt6.QtMultimediaWidgets", exc_type=ImportError)
    import player
    return player


def srt(lines, shift=0.0):
    def at(t):
        ms = round((t - shift) * 1000)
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
    d = player.TimingDialog(film, renamer, find_subtitle_siblings(film))
    d._speech = heard(talk(1))
    yield d
    d._set(0.0, 1.0)                         # nothing to ask about
    d.reject()


def test_fix_save_and_undo(dialog, film):
    sub = film.with_name("Film (2020).en.srt")
    before = sub.read_bytes()
    first = dialog.subtitle.cues[0]
    assert dialog.text_at(first.start + 0.1) == "Line 2"          # (line 1 came before the video)
    assert not dialog.btn_save.isEnabled()

    dialog.btn_auto.click()
    assert dialog.shift == pytest.approx(6.5, abs=0.25)
    assert "seconds later" in dialog.note.text()
    assert dialog.exact.value() == dialog.shift and dialog.slider.value() == round(dialog.shift * 100)
    assert dialog.text_at(first.start + 0.1) == ""
    assert dialog.text_at(first.start + dialog.shift + 0.1) == "Line 2"
    assert sub.read_bytes() == before        # only Save writes

    shift = dialog.shift
    dialog.btn_save.click()
    assert SubtitleFile(sub).cues[0].start == pytest.approx(first.start + shift, abs=0.002)
    assert dialog.shift == 0 and not dialog.btn_save.isEnabled()
    dialog.btn_auto.click()
    assert "already fits" in dialog.note.text()

    batch = dialog.renamer.history.last_undoable()
    assert describe(batch) == "New timing for Film (2020).en.srt"
    again = Renamer(RenameHistory(dialog.renamer.history.path))      # the app was closed in between
    result = again.undo_last()
    assert [str(o.dst) for o in result.succeeded] == [str(sub)]
    assert sub.read_bytes() == before
    assert list((film.parents[1] / "settings" / "subtitle originals").iterdir()) == []


def test_subtitles_of_another_film_are_left_alone(dialog):
    dialog._speech = heard(talk(5))
    dialog._set(1.2, 1.0)
    dialog.btn_auto.click()
    assert dialog.shift == 1.2 and "nothing was moved" in dialog.note.text()


def test_moving_by_hand(dialog, player):
    dialog.slider.setValue(-250)
    assert dialog.shift == -2.5 and dialog.exact.value() == -2.5
    dialog.exact.setValue(95.3)              # further than the slider reached
    assert dialog.shift == 95.3 and dialog.slider.value() == 9530
    dialog.speeds.setCurrentIndex(1)
    dialog.speeds.activated.emit(1)
    assert (dialog.shift, dialog.speed) == (95.3, player.SPEEDS[1])
    dialog.btn_reset.click()
    assert (dialog.shift, dialog.speed, dialog.exact.value(), dialog.slider.maximum()) == (0, 1.0, 0, 1000)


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


def test_a_video_without_subtitles_opens_and_says_so(player, tmp_path):
    video = tmp_path / "Film.mkv"
    video.write_bytes(b"")
    d = player.TimingDialog(video, Renamer(), [])
    assert "No subtitle was found" in d.note.text()
    assert not (d.btn_auto.isEnabled() or d.btn_save.isEnabled() or d.slider.isEnabled())
    d.reject()


def test_the_sound_of_a_video_is_read_and_the_file_let_go(player, qapp, tmp_path):
    pytest.importorskip("webrtcvad")
    sound = tmp_path / "sound.wav"
    with wave.open(str(sound), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"".join(struct.pack("<hh", v, v) for v in
                               (int(9000 * math.sin(i / 20)) for i in range(44100 * 12))))
    got = []
    reader = player.SoundReader(sound)
    reader.done.connect(lambda speech, error: got.append((speech, error)))
    reader.start()
    assert wait_until(qapp, lambda: got, 30)
    assert reader.wait(5000)
    assert got[0][1] == ""
    assert len(got[0][0]) == pytest.approx(1200, abs=10)          # 12 seconds
    sound.rename(tmp_path / "moved.wav")                          # Windows refuses this for an open file


def test_a_file_without_sound_gives_a_message(player, qapp, tmp_path):
    pytest.importorskip("webrtcvad")
    (tmp_path / "a.mkv").write_bytes(b"not a video")
    got = []
    reader = player.SoundReader(tmp_path / "a.mkv")
    reader.done.connect(lambda speech, error: got.append((speech, error)))
    reader.start()
    assert wait_until(qapp, lambda: got, 30)
    reader.wait(5000)
    assert got[0][0] == b"" and "No sound could be read" in got[0][1]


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
def test_the_menu_opens_the_player_for_the_chosen_video(make_window, main, player, film, monkeypatch):
    w = make_window()
    opened = []

    class Fake:
        def __init__(self, video, renamer, subtitles, first, parent):
            opened.append((video, [s.name for s in subtitles], first))
            self.saved = [film.with_name("Film (2020).en.srt")]

        def exec(self):
            pass

        def deleteLater(self):
            pass
    monkeypatch.setattr(player, "TimingDialog", Fake)
    monkeypatch.setattr(main.QFileDialog, "getOpenFileName", lambda *a: (str(film), ""))
    w.act_timing.trigger()                   # nothing chosen in the list: asks for a video
    assert opened == [(film, ["Film (2020).en.srt"], None)]
    assert "New timing saved" in w.status.currentMessage()
    monkeypatch.setattr(main.QFileDialog, "getOpenFileName", lambda *a: ("", ""))
    w.act_timing.trigger()
    assert len(opened) == 1
