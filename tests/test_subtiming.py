"""Subtitle timing: files keep everything but their times, and the right timing
is found from where people talk, or none at all."""
import random

import pytest

from subtiming import (FILM, PAL, Cue, SubtitleFile, Timing, TimingError, early_timing, find_timing, write_atomic)

SRT = ("1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>Hello</i> there.\r\n\r\n"
       "2\r\n00:01:00,250 --> 00:01:02,000\r\n[door slams]\r\n\r\n"
       "3\r\n01:00:00,000 --> 01:00:01,999\r\nTwo\r\nlines\r\n")
ASS = ("[Script Info]\nTitle: x\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
       "Comment: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,note\n"
       "Dialogue: 0,0:00:03.00,0:00:04.50,Default,,0,0,0,,{\\i1}Hello,{\\i0} you\\Ntwo\n"
       "Dialogue: 0,0:00:03.00,0:00:09.00,Sign,,0,0,0,,{\\pos(10,20)}SHOP\n")
VTT = "WEBVTT\n\nintro\n00:01.000 --> 00:02.500 align:start\nHello <00:01.500>there\n\n01:00:00.000 --> 01:00:02.000\nBye\n"
SMI = ('<SAMI><BODY>\n<SYNC Start=1000><P Class=ENCC>Hello<br>there\n<SYNC Start=2500><P Class=ENCC>&nbsp;\n'
       '<SYNC Start="9000"><P Class=ENCC>Bye\n</BODY></SAMI>\n')


def subtitle(tmp_path, name, text, encoding="utf-8"):
    p = tmp_path / name
    p.write_bytes(text if isinstance(text, bytes) else text.encode(encoding))
    return SubtitleFile(p)


def test_srt_only_its_times_change(tmp_path):
    s = subtitle(tmp_path, "a.srt", SRT)
    assert [(c.start, c.end) for c in s.cues] == [(1.0, 2.5), (60.25, 62.0), (3600.0, 3601.999)]
    assert [c.text for c in s.cues] == ["Hello there.", "[door slams]", "Two\nlines"]
    assert [c.spoken for c in s.cues] == [True, False, True]
    assert s.retimed() == SRT.encode()
    moved = s.retimed(shift=2.25).decode()
    assert "00:00:03,250 --> 00:00:04,750\r\n<i>Hello</i> there.\r\n" in moved
    assert "01:00:02,250 --> 01:00:04,249" in moved
    assert len(moved) == len(SRT)
    # Never below zero
    assert "00:00:00,000 --> 00:00:00,500" in s.retimed(shift=-2).decode()


def test_speed_and_shift_go_together(tmp_path):
    s = subtitle(tmp_path, "a.srt", SRT)
    last = SubtitleFile_of(tmp_path, s.retimed(1.0, PAL / FILM)).cues[-1]
    assert last.start == pytest.approx(3600 * PAL / FILM + 1, abs=0.001)


def SubtitleFile_of(tmp_path, data, name="again.srt"):
    (tmp_path / name).write_bytes(data)
    return SubtitleFile(tmp_path / name)


def test_ass_keeps_styles_and_moves_comments_too(tmp_path):
    s = subtitle(tmp_path, "a.ass", ASS)
    assert [c.text for c in s.cues] == ["Hello, you\ntwo"]          # the sign belongs on its shop
    assert s.retimed() == ASS.encode()
    moved = s.retimed(shift=0.5).decode()
    assert "Comment: 0,0:00:01.50,0:00:02.50,Default,,0,0,0,,note" in moved
    assert "Dialogue: 0,0:00:03.50,0:00:05.00,Default,,0,0,0,,{\\i1}Hello,{\\i0} you\\Ntwo" in moved
    assert "Dialogue: 0,0:00:03.50,0:00:09.50,Sign,,0,0,0,,{\\pos(10,20)}SHOP" in moved


def test_an_ass_file_with_only_signs_can_be_moved(tmp_path):
    only = "\n".join(line for line in ASS.splitlines() if "Hello" not in line)
    assert [c.text for c in subtitle(tmp_path, "a.ass", only).cues] == ["SHOP"]


def test_vtt(tmp_path):
    s = subtitle(tmp_path, "a.vtt", VTT)
    assert [c.text for c in s.cues] == ["Hello there", "Bye"]
    assert s.retimed() == VTT.encode()
    moved = s.retimed(shift=1).decode()
    assert "intro\n00:02.000 --> 00:03.500 align:start\nHello <00:02.500>there" in moved
    assert "01:00:01.000 --> 01:00:03.000" in moved
    assert "01:00:00.500 --> 01:00:02.000" in s.retimed(shift=3599.5).decode()     # needs hours now


def test_smi(tmp_path):
    s = subtitle(tmp_path, "a.smi", SMI)
    assert [(c.start, c.end, c.text) for c in s.cues] == [(1.0, 2.5, "Hello\nthere"), (9.0, 13.0, "Bye")]
    assert s.retimed() == SMI.encode()
    assert '<SYNC Start=1500>' in s.retimed(0.5).decode() and '<SYNC Start="9500">' in s.retimed(0.5).decode()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1251"])
def test_other_encodings_stay_as_they_are(tmp_path, encoding):
    words = "Привет, как у тебя сегодня дела? Мне нужно с тобой поговорить."
    text = SRT.replace("Two\r\nlines", words)
    data = text.encode(encoding)
    s = subtitle(tmp_path, "a.srt", data)
    assert s.cues[-1].text == words
    assert s.retimed() == data
    assert words.encode(encoding).lstrip(b"\xff\xfe\xef\xbb\xbf") in s.retimed(shift=3)


def test_old_line_endings_are_moved_too(tmp_path):
    s = subtitle(tmp_path, "a.srt", SRT.replace("\r\n", "\r"))
    assert len(s.cues) == 3
    assert b"\r00:01:01,250 --> 00:01:03,000\r" in s.retimed(shift=1)


@pytest.mark.parametrize("name, data", [("a.srt", b""), ("a.srt", b"just some text"), ("a.sub", b"\x00\x00\x01\xba"),
                                        ("a.srt", b"\xff\xfe1\x00\r")])
def test_files_that_cannot_be_moved_say_so(tmp_path, name, data):
    with pytest.raises(TimingError):
        subtitle(tmp_path, name, data)


def test_write_atomic_leaves_a_hard_linked_copy_alone(tmp_path):
    a, b = tmp_path / "a.srt", tmp_path / "b.srt"
    a.write_bytes(b"old")
    b.hardlink_to(a)
    write_atomic(a, b"new")
    assert (a.read_bytes(), b.read_bytes()) == (b"new", b"old")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.srt", "b.srt"]


# ── finding the timing ───────────────────────────────────────────────
def talk(seed, minutes=20):
    """Made-up lines: [(start, end)] in seconds."""
    rnd, t, out = random.Random(seed), 5.0, []
    while t < minutes * 60 - 10:
        long = rnd.uniform(0.8, 4)
        out.append((t, t + long))
        t += long + (rnd.uniform(0.2, 2) if rnd.random() < 0.8 else rnd.uniform(5, 25))
    return out


def heard(lines, seed=0):
    """What SpeechFinder would say: never exactly the subtitle lines."""
    rnd = random.Random(seed)
    speech = bytearray(int(lines[-1][1] + 20) * 100)
    for start, end in lines:
        for i in range(int((start + rnd.uniform(-0.1, 0.2)) * 100), int((end - rnd.uniform(0, 0.4)) * 100)):
            speech[i] = rnd.random() < 0.85
    for _ in range(len(lines) // 4):                       # noises taken for talking
        i = rnd.randrange(len(speech) - 100)
        speech[i:i + 60] = b"\x01" * 60
    return bytes(speech)


def cues(lines, shift=0.0, speed=1.0):
    """The lines as a subtitle that needs this shift and speed to fit."""
    return [Cue((a - shift) / speed, (b - shift) / speed, "words") for a, b in lines if (a - shift) / speed >= 0]


@pytest.mark.parametrize("shift, speed", [(0, 1.0), (7.4, 1.0), (-42.0, 1.0), (3.0, PAL / FILM), (-1.5, FILM / PAL)])
def test_the_right_timing_is_found(shift, speed):
    pytest.importorskip("numpy")
    lines = talk(1)
    t = find_timing(heard(lines), cues(lines, shift, speed))
    assert t.sure
    assert t.speed == speed
    assert t.shift == pytest.approx(shift, abs=0.25)


@pytest.mark.parametrize("seed", range(2, 8))
def test_subtitles_of_another_video_are_refused(seed):
    pytest.importorskip("numpy")
    assert not find_timing(heard(talk(1)), cues(talk(seed))).sure


def test_too_little_to_go_by():
    pytest.importorskip("numpy")
    lines = talk(1)
    assert find_timing(heard(lines), cues(lines[:5])) is None
    assert find_timing(bytes(6000), cues(lines)) is None
    assert find_timing(heard(lines), [Cue(c.start, c.end, "[music]", False) for c in cues(lines)]) is None


def test_an_early_answer_only_when_it_is_clear():
    pytest.importorskip("numpy")
    lines = talk(1)
    speech, subs = heard(lines), cues(lines, 7.4)
    assert early_timing(speech[:4 * 60 * 100], subs) is None                 # not enough heard
    early = early_timing(speech[:15 * 60 * 100], subs)
    assert early.shift == pytest.approx(7.4, abs=0.4) and early.speed == 1.0
    assert early_timing(speech[:15 * 60 * 100], cues(talk(3))) is None       # another film


def test_does_the_file_fit_as_it_is():
    subs = [Cue(10, 12, "a"), Cue(5400, 5402, "b")]
    assert Timing(0.2, 1.0, 9).fits(subs) and not Timing(0.3, 1.0, 9).fits(subs)
    assert not Timing(0.0, FILM / 24, 9).fits(subs)                          # 5 seconds off at the end


def test_the_exact_shift_close_to_a_known_one():
    from subtiming import exact
    cues, speech = [Cue(a, b, "x") for a, b in talk(3)], heard(talk(3))
    early = [Cue(c.start - 20, c.end - 20, c.text) for c in cues if c.start > 20]
    for guess in (19.0, 20.0, 21.6):
        assert exact(speech, early, guess) == pytest.approx(20, abs=.15)
    assert exact(speech, early[:3], 20.4) == 20.4               # too few lines: the guess stays


def test_parts_move_by_themselves(tmp_path):
    f = tmp_path / "a.srt"
    f.write_text("1\n00:00:01,000 --> 00:00:02,000\nA\n\n2\n00:00:09,500 --> 00:00:10,500\nB\n\n3\n00:00:20,000 --> 00:00:21,000\nC\n")
    timing = Timing(0.0, 1.0, 3.0, ((-1e9, 0.5), (10.0, -3.0)))
    new = SubtitleFile(f).moved_by(timing)
    # a line moves as a whole, also when the next part begins while it is shown
    assert [(c.start, c.end) for c in new.cues] == [(1.5, 2.5), (10.0, 11.0), (17.0, 18.0)]
    assert not timing.fits(SubtitleFile(f).cues) and f.read_text().startswith("1\n00:00:01,000")

