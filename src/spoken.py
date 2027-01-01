"""Do these subtitles say what is said in the film, and when?

Compares the words heard in a few 30-second pieces of the film (transcribe.py)
with the words of the subtitle. One piece says little: words are misheard, and
subtitles shorten what is said. But when several pieces point to the same
shift, that is no accident. No Qt in here.

check() asks for pieces until it is sure or has heard enough. Its answers:
  "fits"    the same words, with one shift (and speed) for the whole file
  "parts"   the same words, but the film was cut differently: every part has
            a shift of its own
  "wrong"   other words: another film, another episode
  "unsure"  say nothing, change nothing

How it was measured: DEVELOPMENT.md, "How Whisper checks subtitles"."""
import bisect
import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from subtiming import CLEAR, RATE, SPEEDS, Timing, exact, find_timing

PIECE = 30.0                      # seconds
FAR = 240.0                       # seconds the subtitles may be off
BIN = .25                         # seconds
COUNT = int(2 * FAR / BIN) + 1    # shifts that are looked at
SHIFT = np.arange(COUNT) * BIN - FAR
NEAR = int(1.25 / BIN)            # the same shift, give or take
AROUND = np.maximum(0, 1 - np.abs(np.arange(-6, 7)) * BIN / 1.5)        # a word is rarely heard at the exact moment
FIRST, MORE, MOST = 9, 5, 28      # pieces: to begin with, then each time, and at most
DOUBTS = 5                        # so many odd places are looked into (see _odd_places)
JUMP = .20                        # what another shift has to bring, to be believed
LEAST = .09                       # a piece that says "here"


# ── words ────────────────────────────────────────────────────────────
_NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0e00-\u0e7f]")      # Japanese, Chinese, Korean, Thai
_NOT_SAID = re.compile(r"<[^>]+>|\{[^}]*\}|\[[^\]]*\]|\([^)]*\)|♪")


def tokens(text):
    """"Don't (sighs) stop!" -> ["dont", "stop"]. Languages without spaces: pairs of signs."""
    text = unicodedata.normalize("NFKC", _NOT_SAID.sub(" ", text)).lower().replace("’", "'")
    out = []
    for word in re.findall(r"[^\W_]+(?:'[^\W_]+)*", text):
        word = word.replace("'", "")
        out += [word[i:i + 2] for i in range(max(1, len(word) - 1))] if _NO_SPACES.search(word) else [word]
    return out


def said(words):
    """[(word, second)] of what was heard, as tokens, without "(music)" and "[door slams]"."""
    found, noise = [], False
    for word, t in words:
        if re.match(r"[-\s]*[(\[♪*]", word):
            noise = True
        if not noise:
            # signs are paired below, across the pieces they come in
            found += [(None, t, word)] if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", word) else \
                [(x, t, "") for x in tokens(word)]
        if noise and re.search(r"[)\]♪*]\W*$", word):
            noise = False
    out, i = [], 0
    while i < len(found):
        if found[i][0] is not None:
            out.append(found[i][:2])
            i += 1
            continue
        signs = []
        while i < len(found) and found[i][0] is None:
            signs += [(c, found[i][1]) for c in found[i][2] if re.match(r"[^\W_]", c)]
            i += 1
        out += [(a + b, t) for (a, t), (b, _) in zip(signs, signs[1:])]
    return out


class Text:
    """Where each word is in the subtitle, and how much finding it says."""

    def __init__(self, cues):
        self.at, count = defaultdict(list), 0
        for c in cues:
            words, pos = tokens(c.text), 0
            total = sum(len(w) + 1 for w in words)
            for w in words:                               # a word's moment: by the letters before it
                self.at[w].append(c.start + (c.end - c.start) * pos / total)
                pos += len(w) + 1
            count += len(words)
        self.weight = {w: max(.15, min(1.0, -math.log10(len(ts) / max(1, count)) / 3)) * (.5 if len(w) <= 2 else 1)
                       for w, ts in self.at.items()}
        self.at = dict(self.at)


@dataclass
class Answer:
    verdict: str = "unsure"
    shift: float = 0.0
    speed: float = 1.0
    parts: list = field(default_factory=list)       # [(from which subtitle second on, shift)]
    pieces: int = 0
    strength: float = 0.0
    why: str = ""
    ask: list = field(default_factory=list)         # where to listen next, when it isn't sure
    again: bool = False                             # judge once more: a piece is doubted now


class Stopped(Exception):
    """Nobody wants the answer any more."""


def _curve(text, words, speed):
    """How much of what was heard is in the subtitle, for every shift."""
    s, total = np.zeros(COUNT + 12), 0.0
    for w, t in words:
        weight = text.weight.get(w, .6 if len(w) > 2 else .3)
        total += weight
        if w in text.at:
            x = np.round((t - np.asarray(text.at[w]) * speed + FAR) / BIN).astype(int)
            x = x[(x >= 0) & (x < COUNT)]
            if len(x):
                line = np.zeros(COUNT + 12)
                for j in x:
                    line[j:j + 13] = np.maximum(line[j:j + 13], AROUND)
                s += weight * line
    return s[6:6 + COUNT] / max(total, 1.5), total


def _wide(c):
    return np.lib.stride_tricks.sliding_window_view(np.pad(c, NEAR), 2 * NEAR + 1).max(1)


class _Heard:
    """One piece: its time, its words, and for each speed what speaks for every shift."""
    def __init__(self, text, t0, words):
        self.t0, self.words, self.text, self.by_speed = t0, words, text, {}
        self.doubted = False

    def evidence(self, speed):
        if speed not in self.by_speed:
            raw, self.weight = _curve(self.text, self.words, speed)
            wide = _wide(raw)
            top = np.sort(wide[::NEAR])[::-1]
            # as good as this it gets by chance, in this piece
            self.by_speed[speed] = raw, np.maximum(0, wide - top[min(len(top) - 1, 8)])
        return self.by_speed[speed]


def _path(E):
    """The best shift for every piece in film order; another shift than before costs JUMP."""
    score, back = E[0].copy(), []
    for e in E[1:]:
        best = int(score.argmax())
        stay = score >= score[best] - JUMP
        back.append(np.where(stay, np.arange(COUNT), best))
        score = np.where(stay, score, score[best] - JUMP) + e
    b = int(score.argmax())
    way = [b]
    for p in reversed(back):
        b = int(p[b])
        way.append(b)
    return float(score.max()), way[::-1]


def _small_steps(P, E, speed, w, ix):
    """[(shift, pieces)]: a part, split where its shift changes by only a second or two. _path can't see
    that: to it, such shifts are the same."""
    lo, hi = max(0, w - 12), min(COUNT, w + 13)
    yes = [i for i in ix if E[i][max(0, w - 4):w + 5].max() > LEAST]
    at = [SHIFT[lo + int(P[i].evidence(speed)[0][lo:hi].argmax())] for i in yes]
    best = None
    for k in range(2, len(yes) - 1):
        a, b = np.median(at[:k]), np.median(at[k:])
        spread = np.median(np.abs(np.array(at[:k] + at[k:]) - np.array([a] * k + [b] * (len(at) - k))))
        if abs(a - b) >= max(1.0, 3 * spread) and (best is None or abs(a - b) - spread > best[0]):
            best = abs(a - b) - spread, k, a, b
    if best is None:
        return [[w, ix]]
    _, k, a, b = best
    bins = [int(round((x + FAR) / BIN)) for x in (a, b)]
    return [half for v, part in zip(bins, ([i for i in ix if i < yes[k]], [i for i in ix if i >= yes[k]]))
            for half in _small_steps(P, E, speed, v, part)]


def _fine(pieces, speed, b):
    """The exact shift near b, from the pieces that speak for it."""
    lo, hi = max(0, b - NEAR), min(COUNT, b + NEAR + 1)
    at = [SHIFT[lo + int(p.evidence(speed)[0][lo:hi].argmax())] for p in pieces if p.evidence(speed)[1][b] > LEAST]
    return float(np.median(at)) if at else float(SHIFT[b])


def _break(text, lines, P, t1, t2, s, s2):
    """The line from which on the next shift counts: the one that explains most of the words heard around it."""
    lo, hi = min(t1 - s, t2 - s2) - 20, max(t1 - s, t2 - s2) + 20
    xs = [x for x in lines if lo <= x <= hi] or [(lo + hi) / 2]
    before, after = [], []                              # (moment in the subtitle, weight) of words that fit each shift
    for p in P:
        if p.t0 > t2 + PIECE or p.t0 + PIECE < t1 - PIECE:
            continue
        for w, t in p.words:
            at = text.at.get(w)
            for shift, out in ((s, before), (s2, after)) if at else ():
                k = bisect.bisect_left(at, t - shift)
                close = [x for x in at[max(0, k - 1):k + 1] if abs(x - t + shift) < .9]
                if close:
                    out.append((close[0], text.weight[w]))
    score = [sum(w for x, w in before if x < y - .05) + sum(w for x, w in after if x >= y - .05) for y in xs]
    same = [i for i, v in enumerate(score) if v >= max(score) - 1e-6]
    # equally good: where the longest pause is
    return xs[max(same, key=lambda i: xs[i] - xs[i - 1] if i else 0)] - .01


def _first_choice(talk, length, n):
    """n pieces spread over the film, each where most is said."""
    out = []
    for i in range(n):
        lo, hi = length * i / n, max(length * i / n, length * (i + 1) / n - PIECE)
        out.append(max(np.arange(lo, hi + .1, 3.0), key=talk))
    return out


def _rhythm(cues, speech, t1, t2, shift):
    """How well the lines fall together with the talking between two moments of the film: -1 to 1."""
    i, j = max(0, int(t1 * 10)), min(len(speech) // 10, int(t2 * 10))
    if j - i < 100:
        return 0.0
    x = speech[i * 10:j * 10].reshape(-1, 10).mean(1)
    best = -1.0
    for step in range(-10, 11, 2):                       # a second earlier or later is fine
        m = np.zeros(j - i, np.float32)
        for c in cues:
            a, b = int((c.start + shift) * 10) + step - i, int((c.end + shift) * 10) + step - i
            if b > 0 and a < j - i:
                m[max(0, a):b] = 1
        if x.std() and m.std():
            best = max(best, float(np.corrcoef(x, m)[0, 1]))
    return best


def _odd_places(cues, speech, place, length):
    """Where when people talk (known for the whole film) fits another shift much better than place(t),
    the shift found so far: [moment], the oddest first. Only a hint where to listen."""
    talk = speech[:len(speech) // 10 * 10].reshape(-1, 10).mean(1)                       # ten times a second
    shown = np.zeros(int(max(c.end for c in cues) * 10) + 1, np.float32)
    for c in cues:
        shown[int(c.start * 10):int(c.end * 10)] = 1
    pad, size, reach = 4000, 900, 700                    # 90 seconds of film, up to 70 seconds away
    shown, out = np.concatenate([np.zeros(pad), shown, np.zeros(pad + len(talk))]), []
    for t in range(0, max(1, len(talk) - size), 300):
        a = talk[t:t + size]
        a = a - a.mean()
        i = t - int(round(place(t / 10 + 45) * 10)) + pad - reach
        if a.std() < .05 or i < 0 or i + size + 2 * reach > len(shown):
            continue
        b = shown[i:i + size + 2 * reach]
        total = np.concatenate([[0], np.cumsum(b)])
        mean = (total[size:] - total[:-size]) / size
        fit = np.correlate(b, a, "valid") / (np.sqrt((a ** 2).sum())
                                             * np.sqrt(np.maximum(mean * (1 - mean) * size, 4)))
        here = fit[reach - 8:reach + 9].max()
        far = max(fit[:reach - 30].max(), fit[reach + 31:].max())
        close = max(fit[reach - 80:reach - 11].max(), fit[reach + 12:reach + 81].max())  # a step of one to eight seconds
        if here < .30 and far > here + .15 or close > max(.35, here + .15):
            out.append((max(far, close + .1) - here, t / 10 + 30))
    return [t for _, t in sorted(out, reverse=True)]


def _no_lines(lines, speech, place, length, speed=1.0):
    """Where people talk, but the subtitle has nothing with the shift found so far: [moment], the first and the
    last stretch of the film first. A whole part may be somewhere else."""
    have = np.zeros(int(length) + 2, bool)
    for x in lines:
        t = int(place(x))
        if -5 <= t <= length:
            have[max(0, t - 6):t + 9] = True
    talk = speech[:len(speech) // RATE * RATE].reshape(-1, RATE).mean(1)
    first, last = (int(np.flatnonzero(have)[0]), int(np.flatnonzero(have)[-1])) if have.any() else (0, 0)
    out = []
    for t in range(0, max(1, len(talk) - 20), 10):
        here = ~have[t:t + 30][:len(talk[t:t + 30])]
        much = float(talk[t:t + 30][here].sum())
        if here.sum() >= 18 and much >= 7:
            out.append((not (t + 30 <= first + 12 or t >= last - 12), -much, t))
    return [float(t) for _, _, t in sorted(out)]


def check(cues, hear, length, speech, near=lambda t: t, stop=lambda: False):
    """hear(t) -> [(word, second)] of the piece starting at t; speech: 0 or 1 for every 1/100 second (SpeechFinder)."""
    speech = np.asarray(speech)
    so_far = np.concatenate([[0], np.cumsum(speech > 0)])
    text, lines = Text(cues), sorted(c.start for c in cues)
    heard, asked, doubts = {}, set(), []

    def talk(t):
        """How much of the piece at t is talking."""
        a, b = (so_far[min(len(speech), max(0, int(x * 100)))] for x in (t, t + PIECE))
        return (b - a) / (PIECE * 100)

    def listen(places):
        for t in places:
            t = near(t)
            if stop():
                raise Stopped
            if t not in heard and len(heard) < MOST and 0 <= t <= max(0, length - 5):
                heard[t] = _Heard(text, t, hear(t))

    def spread(n):
        """Where nothing was heard yet, and most is said."""
        for _ in range(n):
            free = [t for t in (near(x) for x in np.arange(0, length - 5, 10.0))
                    if all(abs(t - h) >= PIECE for h in heard)]
            if not free:
                return
            listen([max(free, key=lambda t: (.15 + talk(t)) * min(min([abs(t - h) for h in heard] + [length]),
                                                                  length / 8))])

    listen(_first_choice(talk, length, FIRST))
    while True:
        answer = None
        while answer is None or answer.again:            # (again: without a piece that is doubted now)
            pieces = [h for _, h in sorted(heard.items()) if len(h.words) >= 4 and not h.doubted]
            answer = _judge(text, cues, lines, pieces, length, heard, near, speech, doubts)
        answer.pieces = len(heard)
        if answer.verdict != "unsure" or len(heard) >= MOST:
            return answer
        want = [t for t in map(near, answer.ask) if t not in heard and t not in asked][:MORE]
        before = len(heard)
        asked.update(want)
        listen(want)
        if len(heard) == before:
            spread(MORE)
        if len(heard) == before:
            return answer


def _judge(text, cues, lines, P, length, heard, near, speech, doubts):
    """The Answer from the pieces P heard so far, in film order. "unsure" comes with places to listen to (ask)."""
    def unsure(why, ask=()):
        return Answer(strength=strength, why=why, ask=list(ask))
    strength = 0.0
    if len(P) < 4:
        return unsure("too little is said")

    # The speed: another one only when it is clearly better
    found = []
    for v in SPEEDS:
        E = np.array([p.evidence(v)[1] for p in P])
        total = E.sum(0)
        found.append((float(total.max()), v, int(total.argmax()), E))
    one = max(found[1:], key=lambda f: f[0])
    if one[0] < found[0][0] * 1.25 + .1:
        one = found[0]
    alone, speed, b, E = one
    strength, way = _path(E)
    chance = .30 + .022 * len(P)                         # grows slowly with every piece that is heard
    if strength < chance:
        return Answer("wrong", strength=strength) if len(P) >= 8 else unsure("nothing found yet")
    if strength < chance + .45:
        return unsure("a little was found")

    # Parts of the film with the same shift: [[shift (its place in SHIFT), [pieces]]]
    parts = []
    for i, w in enumerate(way):
        if parts and abs(w - parts[-1][0]) <= 1:
            parts[-1][1].append(i)
        else:
            parts.append([w, [i]])
    if speed == 1.0:
        parts = [half for part in parts for half in _small_steps(P, E, speed, *part)]
    ask = []
    for k, (w, ix) in enumerate(parts):
        yes = [i for i in ix if E[i][w] > LEAST]
        power = sum(E[i][w] for i in yes)
        if len(yes) >= 2 and power >= .35:
            continue
        places = [x for i in yes or ix[:1] for x in (near(P[i].t0 + d * PIECE) for d in (-1, 1, -2, 2))
                  if 0 <= x <= length - 5 and x not in heard]
        if places:
            ask += places[:3]
        elif k in (0, len(parts) - 1) and power >= .20 and len(parts) > 1:
            # One piece alone, where there is no room for two. Whisper can be wrong about when a word
            # was said, so when people talk has to agree
            other = SHIFT[parts[1 if k == 0 else k - 1][0]]
            t = P[yes[0]].t0
            if _rhythm(cues, speech, t - 5, t + PIECE + 5, SHIFT[w]) <= \
                    _rhythm(cues, speech, t - 5, t + PIECE + 5, other) + .10:
                P[yes[0]].doubted = True
                return Answer(why="times that can't be right", again=True)
        else:
            return unsure("a part with too little behind it", ask)
    if ask:
        return unsure("a part with too little behind it", ask)
    if len(parts) > 1 and speed != 1.0:
        return unsure("parts and another speed")
    if len(parts) > 6:
        return unsure("too many parts")
    shifts = [_fine([P[i] for i in ix], speed, w) for w, ix in parts]

    # Where one part ends and the next begins: listen in between until the gap is small
    edges = []
    for (w, ix), (w2, ix2) in zip(parts, parts[1:]):
        t1 = P[max(i for i in ix if E[i][w] > LEAST)].t0 + PIECE
        t2 = P[min(i for i in ix2 if E[i][w2] > LEAST)].t0
        if t2 - t1 >= PIECE * .9:
            ask += [t for t in ((t1 + t2 - PIECE) / 2, t1, t2 - PIECE) if all(abs(t - h) > 8 for h in heard)][:1]
        edges.append((t1, t2))

    def inside(t):
        """The shift at a moment of the film."""
        return shifts[sum(t >= (t1 + t2) / 2 for t1, t2 in edges)]

    def put(x):
        """A line's moment in the film."""
        return min((x + s for s in shifts), key=lambda t: abs(t - inside(t) - x))

    # The first lines, the last ones and everything in between need somebody who confirmed them
    known = sorted(P[i].t0 + PIECE / 2 for w, ix in parts for i in ix if E[i][w] > LEAST)
    if len(parts) > 1:
        moments = [t for t in np.arange(0, length, 20.0)
                   if sum(1 for x in lines if abs(x + inside(t) - t) < 15) >= 2]
    else:
        moments = [t * speed + shifts[0] for t in lines]
    moments = [t for t in moments if 0 <= t <= length]
    limit = max(75.0, length / 9)
    for t, back, nearest in ((moments[0], 1, known[0]), (moments[-1], -1, known[-1])) if moments else ():
        # (a cut shortly before the end or after the beginning)
        away = min(abs(t - k) for k in known)
        if away <= 40:
            continue
        tried = sum(1 for h in heard if abs(h + PIECE / 2 - t) <= 75)
        if tried < 3:
            ask += [x for x in (t - PIECE / 2 + back * d for d in (12, 42, 72)) if near(x) not in heard][:3 - tried]
        elif away > limit:
            ask.append((t + nearest) / 2 - PIECE / 2)
    if moments:
        ask += [(k + k2) / 2 - PIECE / 2 for k, k2 in zip(known, known[1:]) if k2 - k > 2 * limit]
    # Pieces full of words that say nothing for the shift they should have
    for (w, ix), s in zip(parts, shifts):
        for i in ix:
            if E[i][w] <= LEAST and P[i].weight >= 6 and \
                    sum(1 for x in lines if 0 <= x * speed + s - P[i].t0 < PIECE) >= 3:
                ask += [P[i].t0 - PIECE, P[i].t0 + PIECE]
    ask = [t for t in ask if all(abs(t - h) > 8 for h in heard) and -5 <= t <= length]
    if not ask and speed == 1.0 and len(doubts) < DOUBTS:
        for t in _no_lines(lines, speech, put, length) + _odd_places(cues, speech, inside, length):
            if len(doubts) < DOUBTS and all(abs(near(t) - h) > 45 for h in [*heard, *doubts]):
                doubts.append(near(t))
                ask.append(t)
    if ask:
        return unsure("a part nobody confirmed", ask)

    if len(parts) == 1:
        total = E.sum(0)
        if alone < 1.9 * np.concatenate([total[:max(0, b - 16)], total[b + 17:]]).max():
            return unsure("two places fit")
        return Answer("fits", shifts[0], speed, strength=strength)
    begin = [_break(text, lines, P, t1, t2, s, s2) for (t1, t2), s, s2 in zip(edges, shifts, shifts[1:])]
    return Answer("parts", parts=list(zip([-1e9, *begin], shifts)), strength=strength)


# ── a film, its subtitles and Whisper ────────────────────────────────
@dataclass(frozen=True)
class Opinion:
    """What the words say about one subtitle."""
    verdict: str                     # "fits", "parts", "wrong", "unsure", or "language": spoken in another one
    timing: object = None            # the Timing that fits ("fits", "parts")
    spoken: str = ""                 # the language of the film, like "en"


def first_talk(speech, t):
    """After how many seconds of the piece at `t` somebody talks. Whisper wants to begin with a word: after a
    long silence or music it puts the first ones seconds too early."""
    x = np.asarray(speech[int(t * RATE):int((t + PIECE) * RATE)]) > 0
    if len(x) < 2 * RATE:
        return 0.0
    often = np.convolve(x, np.ones(RATE // 2), "valid") > RATE // 4       # half of half a second
    begin = (int(often.argmax()) / RATE if often.any() else 0.0) - .4
    return begin if 1.0 < begin < PIECE - 5 else 0.0


class Film:
    """What Whisper heard in one film so far: a second subtitle costs little."""

    def __init__(self, transcriber, sound, speech, memory=None):
        """sound: transcribe.Sound; speech: SpeechFinder.speech; memory: what an earlier Film of it heard"""
        self.transcriber, self.sound = transcriber, sound
        self.speech = np.frombuffer(bytes(speech), np.uint8)
        self.memory = memory if memory is not None else {}
        self.heard = self.memory.setdefault("heard", {})

    def _near(self, t):
        """Pieces start every 30 seconds, so they can be used again."""
        return min(max(0, int(self.sound.seconds - PIECE)), max(0, round(t / PIECE) * int(PIECE)))

    def _hear(self, t):
        if t not in self.heard:
            begin = t + first_talk(self.speech, t)
            words = self.transcriber.words(self.sound.piece(begin, PIECE - begin + t), self.memory["language"])
            self.heard[t] = said([(w, begin + at) for w, at in words])
        return self.heard[t]

    def find_language(self):
        """The language most is said in, from where most is said."""
        if "language" not in self.memory:
            count = np.concatenate([[0], np.cumsum(self.speech > 0)])
            step, size = int(PIECE * RATE), len(self.speech)
            by_talk = sorted(range(0, max(1, size - step // 2), step),
                             key=lambda i: count[i] - count[min(size, i + step)])
            found = [self.transcriber.language(self.sound.piece(i / RATE)) for i in by_talk[:2]]
            if len(set(found)) > 1 and len(by_talk) > 2:
                found.append(self.transcriber.language(self.sound.piece(by_talk[2] / RATE)))
            self.memory["language"] = max(found, key=found.count)
        return self.memory["language"]

    def compare(self, cues, language="", tell=lambda pieces: None, stop=lambda: False):
        """An Opinion about these lines. language: theirs, like "en", if it is known.
        tell(number of pieces heard) while it works; raises Stopped once stop() says so."""
        cues = [c for c in cues if c.spoken]
        spoken = self.find_language()
        if language and language != spoken and frozenset((language, spoken)) not in _ALIKE:
            return Opinion("language", None, spoken)
        count = [0]

        def hear(t):
            count[0] += 1
            tell(count[0])
            return self._hear(t)
        answer = check(cues, hear, self.sound.seconds, self.speech, self._near, stop)
        timing = timing_of(answer, cues, self.speech)
        verdict = answer.verdict if timing is None else "parts" if timing.parts else "fits"
        return Opinion(verdict, timing, spoken)


STEPS = np.arange(-80, 81) / 10   # seconds around the shift the words found
ANOTHER = 5.0                     # what one more part has to bring (see _divide)
CONFIRMED = 1.0                   # how much better its lines must like it there (see _confirmed)


class _Talk:
    """How well a line likes to be shown at some moment: people talk while it is there, and less around it."""

    def __init__(self, speech):
        self.sum = np.concatenate([[0], np.cumsum(np.asarray(speech) > 0)]).astype(np.float32)
        self.size = len(self.sum) - 1

    def _at(self, seconds):
        return self.sum[np.clip((seconds * RATE).astype(int), 0, self.size)]

    def likes(self, cue, starts):
        length, at = max(.6, min(6.0, cue.end - cue.start)), self._at
        inside = (at(starts + length) - at(starts)) / (length * RATE)
        around = (at(starts - .05) - at(starts - .65)
                  + at(starts + length + .65) - at(starts + length + .05)) / (1.2 * RATE)
        like = inside - .6 * around
        like[(starts < 0) | (starts + length > self.size / RATE)] = like.min()
        return like


def _confirmed(cues, talk, parts):
    """[(begin, shift)] without the small steps that the lines themselves don't confirm."""
    parts = list(parts)
    k = 1
    while k < len(parts):
        ends = [*(begin for begin, _ in parts[1:]), math.inf]
        a, b = parts[k - 1][1], parts[k][1]
        if abs(a - b) <= STEPS[-1]:
            sides = [[c for c in cues if parts[i][0] <= c.start < ends[i]] for i in (k - 1, k)]
            gain = [sum(float(np.subtract(*talk.likes(c, c.start + np.array([own, other])))) for c in lines)
                    for lines, own, other in ((sides[0], a, b), (sides[1], b, a))]
            weak = min((0, 1), key=lambda i: gain[i])
            if gain[weak] < CONFIRMED:
                parts[k - 1:k + 1] = [(parts[k - 1][0], (b, a)[weak])]
                k = max(1, k - 1)
                continue
        k += 1
    return parts


def _divide(cues, talk, timing):
    """[(line, shift)], in order: the same timing, divided further where small steps were missed.

    The words were heard in a few places only, but whether people talk while a line is shown is known for
    all of them. Every line says how well it likes each of STEPS; the best path through all lines wins,
    and each change of the step costs ANOTHER. On right subtitles this never found a step (measured)."""
    likes = []
    for c in cues:
        like = talk.likes(c, c.start + timing.off_at(c.start) + STEPS)
        likes.append(like - like.mean())
    best, back = likes[0].copy(), []
    for like in likes[1:]:
        top = int(best.argmax())
        stay = best >= best[top] - ANOTHER
        back.append(np.where(stay, np.arange(len(STEPS)), top))
        best = np.where(stay, best, best[top] - ANOTHER) + like
    step = int(best.argmax())
    way = [step]
    for before in reversed(back):
        step = int(before[step])
        way.append(step)
    return [(c, timing.shift_at(c.start) + float(STEPS[w])) for c, w in zip(cues, reversed(way))]


def timing_of(answer, cues, speech):
    """The words know which line is spoken, when people talk tells it to a hundredth of a second: the Timing
    for an Answer, or None."""
    if answer.verdict not in ("fits", "parts"):
        return None
    sound, talk, cues = bytes(speech), _Talk(speech), sorted(cues, key=lambda c: c.start)
    if answer.verdict == "fits":
        timing = Timing(round(exact(sound, cues, answer.shift, answer.speed), 2), answer.speed, CLEAR)
        whole = find_timing(sound, cues)
        if whole and whole.sure and all(abs(c.start * whole.speed + whole.shift - c.start * answer.speed
                                            - answer.shift) < 1.5 for c in (cues[0], cues[-1])):
            timing = whole
        if timing.speed != 1.0:
            return timing
    else:
        ends = [*(begin for begin, _ in answer.parts[1:]), math.inf]
        timing = Timing(0.0, 1.0, CLEAR, tuple(_confirmed(cues, talk, [
            (float(begin), float(round(exact(sound, [c for c in cues if begin <= c.start < end], shift), 2)))
            for (begin, shift), end in zip(answer.parts, ends)])))
    parts = []                                       # [lines, shift]
    for c, shift in _divide(cues, talk, timing):
        if parts and abs(shift - parts[-1][1]) <= .5:
            parts[-1][0].append(c)
        else:
            parts.append([[c], shift])
    if len(parts) == 1:
        return Timing(timing.shift_at(cues[0].start) if abs(parts[0][1] - timing.shift_at(cues[0].start)) <= .5
                      else round(parts[0][1], 2), 1.0, max(CLEAR, timing.clear))
    return Timing(0.0, 1.0, CLEAR, tuple(
        (-1e9 if i == 0 else lines[0].start - .01, float(round(exact(sound, lines, shift, near=2.0), 2)))
        for i, (lines, shift) in enumerate(parts)))


# Whisper mixes these up, and their words are close enough to compare
_ALIKE = {frozenset(p) for p in (("no", "nn"), ("no", "da"), ("zh", "yue"), ("hr", "sr"), ("hr", "bs"), ("sr", "bs"),
                                 ("id", "ms"), ("gl", "pt"), ("gl", "es"))}
