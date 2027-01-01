"""Comparing spoken words with subtitles, with a made-up film: invented words,
some of them misheard, lost or shortened, like in real life. How it does on
real recordings is in DEVELOPMENT.md."""
import random

import numpy as np
import pytest

pytest.importorskip("numpy")
from spoken import Answer, Film, Stopped, check, first_talk, said, timing_of, tokens      # noqa: E402
from subtiming import RATE, Cue, Timing            # noqa: E402

LENGTH = 1500


def film(seed):
    """[(start, end, words)] of everything that is said, with the common words all films share."""
    r = random.Random(seed)
    common = "the you i to a and it that is of what we in no this do me on for not".split()
    own = ["".join(r.choice("bdfgklmnprst") + r.choice("aeiou") for _ in range(r.choice((2, 2, 3)))) for _ in range(700)]
    out, t = [], 8.0
    while t < LENGTH - 10:
        n = r.randint(3, 9)
        out.append((t, t + n * .36, [r.choice(common) if r.random() < .55 else r.choice(own) for _ in range(n)]))
        t += n * .36 + r.choice((.3, .8, 2.0, 5.0))
    return out


def lines(said_lines, seed=1):
    """The subtitle: some lines left out, some words changed."""
    r = random.Random(seed)
    return [Cue(a + r.gauss(0, .1), b, " ".join(w if r.random() > .12 else "well" for w in words))
            for a, b, words in said_lines if r.random() > .07]


def hear(said_lines, seed=2, lost=.3):
    r = random.Random(seed)
    words = [(w if r.random() > .1 else "hm", a + i * .36 + r.gauss(0, .15)) for a, b, ws in said_lines
             for i, w in enumerate(ws) if r.random() > lost]
    return lambda t: [(w, x) for w, x in words if t <= x < t + 30]


def speech(said_lines):
    out = np.zeros(LENGTH * RATE, np.uint8)
    for a, b, _ in said_lines:
        out[int(a * RATE):int(b * RATE)] = 1
    return out


def moved(cues, at):
    return [Cue(at(c.start), at(c.start) + c.end - c.start, c.text) for c in cues]


@pytest.mark.parametrize("seed", range(4))
def test_the_right_subtitle_wherever_it_is(seed):
    f = film(seed)
    a = check(moved(lines(f), lambda t: t - 41.5), hear(f), LENGTH, speech(f))
    assert a.verdict == "fits" and a.shift == pytest.approx(41.5, abs=.4) and a.speed == 1.0
    assert a.pieces < 20


@pytest.mark.parametrize("seed", range(4))
def test_another_film_is_recognized(seed):
    assert check(lines(film(seed + 50)), hear(film(seed)), LENGTH, speech(film(seed))).verdict == "wrong"


def test_another_speed():
    f = film(7)
    a = check([Cue(c.start * 24 / 25, c.end * 24 / 25, c.text) for c in lines(f)], hear(f), LENGTH, speech(f))
    assert a.verdict == "fits" and a.speed == pytest.approx(25 / 24, abs=.002)        # (25 from 24 or from 23.976)


@pytest.mark.parametrize("seed", (0, 1, 3))         # (with 2, too many words are lost: it says it isn't sure)
def test_another_cut(seed):
    """The subtitle's film has 25 seconds more from minute 9 on."""
    f = film(seed)
    cues = moved(lines(f), lambda t: t + (25 if t > 540 else 0))
    a = check(cues, hear(f), LENGTH, speech(f))
    assert a.verdict == "parts" and [round(s) for _, s in a.parts] == [0, -25]
    timing, back = Timing(0, 1.0, 3.0, tuple(a.parts)), lines(f)
    off = [abs(c.start + timing.off_at(c.start) - b.start) for c, b in zip(cues, back)]
    assert sum(o > 1 for o in off) <= 2


def test_silence_says_nothing():
    f = film(3)
    assert check(lines(f), lambda t: [], LENGTH, np.zeros(LENGTH * RATE)).verdict == "unsure"


def test_noises_are_not_words_and_signs_come_in_pairs():
    assert tokens("<i>Don’t</i> (sighs) STOP! ♪") == ["dont", "stop"]
    assert said([("(door", 1), ("slams)", 1.2), ("Hello,", 2)]) == [("hello", 2)]
    assert tokens("全国から") == ["全国", "国か", "から"]
    assert said([("全", 1), ("国", 2), ("から", 3)]) == [("全国", 1), ("国か", 2), ("から", 3)]


class FakeWhisper:
    def __init__(self, said_lines, language="en"):
        self.hear, self.spoken, self.asked = hear(said_lines), language, []

    def language(self, sound):
        return self.spoken

    def words(self, sound, language):
        self.asked.append(sound)
        return [(w, t - sound) for w, t in self.hear(sound)]


class FakeSound:
    seconds = LENGTH

    def piece(self, start, seconds=30.0):
        return start                               # (the fake only needs to know where)


def test_a_film_remembers_what_it_heard():
    f = film(1)
    whisper, told, memory = FakeWhisper(f), [], {}
    one = Film(whisper, FakeSound(), bytes(speech(f)), memory)
    good = one.compare(moved(lines(f), lambda t: t - 3), "en", told.append)
    assert good.verdict == "fits" and good.timing.shift == pytest.approx(3, abs=.15) and good.timing.sure
    heard = len(whisper.asked)
    assert told[-1] == heard and len(set(whisper.asked)) == heard
    again = Film(whisper, FakeSound(), bytes(speech(f)), memory)
    assert again.compare(lines(film(60)), "en").verdict == "wrong"
    assert len(whisper.asked) <= heard + 6         # most pieces were known already


def test_another_language_isnt_called_wrong():
    f = film(2)
    opinion = Film(FakeWhisper(f, "de"), FakeSound(), bytes(speech(f))).compare(lines(f), "en")
    assert (opinion.verdict, opinion.spoken, opinion.timing) == ("language", "de", None)


def test_it_can_be_stopped():
    f = film(2)
    with pytest.raises(Stopped):
        Film(FakeWhisper(f), FakeSound(), bytes(speech(f))).compare(lines(f), stop=lambda: True)


def test_whisper_gets_a_piece_from_the_first_word_on():
    quiet = np.zeros(60 * RATE, np.uint8)
    assert first_talk(quiet, 0) == 0                                # nobody talks: all of it
    quiet[12 * RATE:20 * RATE] = 1
    quiet[3 * RATE:3 * RATE + 10] = 1                               # (a tenth of a second isn't talking)
    assert first_talk(quiet, 0) == pytest.approx(11.6, abs=.3)
    assert first_talk(quiet, 12) == 0                               # somebody talks right away


def test_one_piece_with_wrong_times_is_no_other_cut():
    """After a long silence Whisper once put the first words nine seconds too early."""
    f = [x for x in film(5) if x[0] > 30]
    right = hear(f)
    a = check(lines(f), lambda t: [(w, x - (9 if t < 60 else 0)) for w, x in right(t)], LENGTH, speech(f),
              lambda t: round(t / 30) * 30)
    assert a.verdict == "fits" and a.shift == pytest.approx(0, abs=.4)


def test_a_small_step_needs_the_lines_to_agree():
    """Two pieces with imprecise times once looked like a step of a second (right subtitles were divided)."""
    f = film(4)
    cues = lines(f)
    early = [Cue(c.start - 12.3, c.end - 12.3, c.text) for c in cues if c.start > 13]
    wrong = timing_of(Answer("parts", parts=[(-1e9, 12.4), (900.0, 11.0)]), early, speech(f))
    assert not wrong.parts and wrong.shift == pytest.approx(12.3, abs=.15)
    # and a real one stays
    later = [Cue(c.start + (1.5 if c.start > 900 else 0), c.end + (1.5 if c.start > 900 else 0), c.text) for c in cues]
    right = timing_of(Answer("parts", parts=[(-1e9, 0.1), (901.0, -1.4)]), later, speech(f))
    assert [round(s, 1) for _, s in right.parts] == pytest.approx([0, -1.5], abs=.11)
