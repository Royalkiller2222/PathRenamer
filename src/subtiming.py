"""Subtitle timing: read a subtitle's lines, move them, and find the timing
that fits a video's sound.

No Qt in here; the window that plays the video is player.py.

Finding the timing works like ffsubsync (https://github.com/smacke/ffsubsync):
mark where people talk in the sound and where the subtitle has lines, then
slide one along the other until they overlap best. Subtitles made for a video
that ran faster or slower (25 instead of 23.976 pictures a second) are tried
at those speeds too.
"""
import bisect
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

TIMED_EXT = {".srt", ".ass", ".ssa", ".vtt", ".smi"}      # .sub, .idx and .sup hold pictures

# How much slower the subtitles must run: made for one frame rate, video in another
FILM, PAL = 24000 / 1001, 25.0
SPEEDS = (1.0, PAL / FILM, FILM / PAL, PAL / 24, 24 / PAL, 24 / FILM, FILM / 24)


class TimingError(Exception):
    """A message that can be shown to the user."""


@dataclass(frozen=True)
class Cue:
    start: float             # seconds
    end: float
    text: str
    spoken: bool = True      # False: a sign, a sound or a song title, not someone talking


# ═══════════════════════════════════════════════════════════════════
#  SUBTITLE FILES
# ═══════════════════════════════════════════════════════════════════
def _seconds(h, m, s, fraction):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(fraction) / 10 ** len(fraction)


def _clock(seconds, digits):
    """(hours, minutes, seconds, fraction as text) of a moment, never below zero."""
    units = 10 ** digits
    total = max(0, round(seconds * units))
    whole, fraction = divmod(total, units)
    return whole // 3600, whole // 60 % 60, whole % 60, f"{fraction:0{digits}d}"


_SRT_TIME = r"(\d+):(\d\d):(\d\d)([,.])(\d{1,3})"
_LINE = r"(?<![^\r\n])"                                   # a line starts here (old files end lines with \r alone)
_SRT = re.compile(rf"{_LINE}([ \t]*){_SRT_TIME}([ \t]*-->[ \t]*){_SRT_TIME}")
_VTT_TIME = r"(?:(\d+):)?(\d\d):(\d\d)\.(\d{3})"
_VTT = re.compile(rf"{_LINE}([ \t]*){_VTT_TIME}([ \t]+-->[ \t]+){_VTT_TIME}")
_VTT_WORD = re.compile(rf"<{_VTT_TIME}>")                 # karaoke: the time of one word
_ASS_TIME = r"(\d+):(\d\d):(\d\d)([.:])(\d\d)"
_ASS = re.compile(rf"{_LINE}((Dialogue|Comment):[^,\r\n]*,[ \t]*){_ASS_TIME}([ \t]*,[ \t]*){_ASS_TIME}")
_SMI = re.compile(r"(?i)(<sync\b[^>]*?\bstart\s*=\s*[\"']?)(-?\d+)")

_TAGS = re.compile(r"<[^<>\n]*>")
_ASS_TAGS = re.compile(r"\{[^{}]*\}")


def _srt_clock(t, sep, digits):
    h, m, s, f = _clock(t, digits)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{f}"


def _vtt_clock(t, hours):
    h, m, s, f = _clock(t, 3)
    return f"{h:0{len(hours) if hours else 2}d}:{m:02d}:{s:02d}.{f}" if hours or h else f"{m:02d}:{s:02d}.{f}"


def _ass_clock(t, sep):
    h, m, s, f = _clock(t, 2)
    return f"{h}:{m:02d}:{s:02d}{sep}{f}"


_NOT_SPOKEN = re.compile(r"\[[^\]]*\]|\([^)]*\)|（[^）]*）|【[^】]*】|[♪♫#][^♪♫#]*[♪♫#]?", re.S)
_PLACED = re.compile(r"\\(?:pos|move)\(|\\p[1-9]")


def _spoken(text):
    return any(c.isalnum() for c in _NOT_SPOKEN.sub("", text))


def _plain(text):
    text = _TAGS.sub("", _ASS_TAGS.sub("", text))
    for code, char in (("&nbsp;", " "), ("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
        text = text.replace(code, char)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


class SubtitleFile:
    """A subtitle whose times can be moved. Only the times are ever rewritten:
    text, styles, encoding and line endings stay byte for byte the same."""

    def __init__(self, path, data=None):
        """data: what would be in the file (see moved_by), instead of what is."""
        self.path = Path(path)
        self.kind = self.path.suffix.lower()
        if self.kind not in TIMED_EXT:
            raise TimingError(f"The timing of {self.kind or 'these'} subtitles can't be changed. "
                              f"It works for {', '.join(sorted(TIMED_EXT))}.")
        self.data = self.path.read_bytes() if data is None else data
        # Latin-1 turns any bytes into text and back without changing one of
        # them, and times are plain digits in all encodings except UTF-16
        self._codec = {b"\xff\xfe": "utf-16-le", b"\xfe\xff": "utf-16-be"}.get(self.data[:2], "latin-1")
        try:
            self._raw = self.data.decode(self._codec)
        except UnicodeDecodeError:
            raise TimingError(f"{self.path.name} is damaged and can't be read.") from None
        self._placed = []                 # signs, drawn on a spot in the picture (ASS)
        lines = list(self._read(self._readable()))
        self.cues: List[Cue] = sorted(lines or self._placed, key=lambda c: (c.start, c.end))
        if not self.cues:
            raise TimingError(f"No subtitle lines were found in {self.path.name}.")

    def _readable(self):
        """The text in its real encoding, to show it."""
        if self._codec != "latin-1":
            text = self._raw.lstrip("\ufeff")
        else:
            try:
                text = self.data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = None
                try:
                    from charset_normalizer import from_bytes
                    best = from_bytes(self.data).best()
                    text = str(best) if best else None
                except Exception:          # only the looks of the preview depend on it
                    pass
                text = text or self.data.decode("cp1252", "replace")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _read(self, text):
        if self.kind in (".ass", ".ssa"):
            for m in _ASS.finditer(text):
                if m.group(2) != "Dialogue":
                    continue
                g = m.groups()
                line = text[m.end():].split("\n", 1)[0]
                # after the two times: Style, Name, three margins, Effect, Text
                words = line.split(",", 7)[-1].replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
                cue = Cue(_seconds(*g[2:5], g[6]), _seconds(*g[8:11], g[12]), _plain(words), _spoken(_plain(words)))
                if _PLACED.search(words):
                    self._placed.append(cue)
                else:
                    yield cue
        elif self.kind == ".smi":
            marks = list(_SMI.finditer(text))
            for m, after in zip(marks, marks[1:] + [None]):
                start = max(0, int(m.group(2))) / 1000
                body = text[text.find(">", m.end()) + 1:after.start() if after else len(text)]
                words = _plain(re.sub(r"(?i)<br\s*/?>", "\n", re.sub(r"\s+", " ", body)))
                if words:
                    yield Cue(start, int(after.group(2)) / 1000 if after else start + 4, words, _spoken(words))
        else:
            rule = _VTT if self.kind == ".vtt" else _SRT
            for m in rule.finditer(text):
                g = m.groups()
                a, b = ((g[1:5], g[6:10]) if self.kind == ".vtt" else
                        ((*g[1:4], g[5]), (*g[7:10], g[11])))
                rest = text[m.end():].split("\n", 1)
                body = re.split(r"\n[ \t]*\n", rest[1], maxsplit=1)[0] if len(rest) > 1 else ""
                if body[:1] == "\n":
                    body = ""
                yield Cue(_seconds(*a), _seconds(*b), _plain(body), _spoken(_plain(body)))

    def moved_by(self, timing):
        """This subtitle as it is with that Timing; nothing is written."""
        return SubtitleFile(self.path, self.retimed(timing.shift, timing.speed, timing.parts))

    def retimed(self, shift=0.0, speed=1.0, parts=()) -> bytes:
        """The file with every time `t` moved to t × speed + shift seconds. parts: see Timing.parts."""
        timing = Timing(shift, speed, 0.0, tuple(parts))
        # A line moves as a whole: both its times with the part it starts in
        begun = [0.0]

        def at(*clock, start=True):
            t = _seconds(*clock)
            if start:
                begun[0] = t
            return t * speed + timing.shift_at(begun[0])

        if self.kind in (".ass", ".ssa"):
            def move(m):
                g = m.groups()
                return (f"{g[0]}{_ass_clock(at(*g[2:5], g[6]), g[5])}{g[7]}"
                        f"{_ass_clock(at(*g[8:11], g[12], start=False), g[11])}")
            text = _ASS.sub(move, self._raw)
        elif self.kind == ".smi":
            def move(m):
                t = int(m.group(2)) / 1000
                return f"{m.group(1)}{max(0, round((t * speed + timing.shift_at(t)) * 1000))}"
            text = _SMI.sub(move, self._raw)
        elif self.kind == ".vtt":
            def move(m):
                g = m.groups()
                return f"{g[0]}{_vtt_clock(at(*g[1:5]), g[1])}{g[5]}{_vtt_clock(at(*g[6:10], start=False), g[6])}"
            text = _VTT.sub(move, self._raw)
            text = _VTT_WORD.sub(lambda m: f"<{_vtt_clock(at(*m.groups()), m.group(1))}>", text)
        else:
            def move(m):
                g = m.groups()
                return (f"{g[0]}{_srt_clock(at(*g[1:4], g[5]), g[4], 3)}{g[6]}"
                        f"{_srt_clock(at(*g[7:10], g[11], start=False), g[10], 3)}")
            text = _SRT.sub(move, self._raw)
        return text.encode(self._codec)


def write_atomic(path, data):
    """Write a file in one step, so a crash never leaves half a file. A file
    that is hard-linked elsewhere is not changed there."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# ═══════════════════════════════════════════════════════════════════
#  FINDING THE TIMING
# ═══════════════════════════════════════════════════════════════════
RATE = 100                   # looks per second, for speech and subtitles
SOUND_RATE = 48000           # one channel, 16 bits
_WINDOW = SOUND_RATE // RATE * 2          # bytes per look


class SpeechFinder:
    """Marks where people talk, from the sound fed to it piece by piece."""

    def __init__(self):
        import webrtcvad
        self._vad = webrtcvad.Vad(3)
        self._rest = b""
        self.speech = bytearray()         # one 0 or 1 per 1/RATE second

    def feed(self, sound: bytes):
        sound = self._rest + sound
        whole = len(sound) - len(sound) % _WINDOW
        is_speech = self._vad.is_speech
        self.speech.extend(is_speech(sound[i:i + _WINDOW], SOUND_RATE) for i in range(0, whole, _WINDOW))
        self._rest = sound[whole:]


@dataclass(frozen=True)
class Timing:
    """Where the subtitles fit: each time `t` becomes t × speed + shift."""
    shift: float
    speed: float
    clear: float             # how far the best place stands out from the next best one
    # A film that was cut differently: ((from which second of the subtitle on, how far these lines move), …)
    parts: tuple = ()

    @property
    def sure(self):
        return self.clear >= CLEAR

    def shift_at(self, t):
        """The shift of the part that the line at `t` belongs to."""
        i = bisect.bisect_right(self.parts, t, key=lambda p: p[0]) if self.parts else 0
        return self.shift + (self.parts[max(0, i - 1)][1] if self.parts else 0.0)

    def off_at(self, t):
        """How many seconds a line at `t` has to move (above zero: later)."""
        return t * self.speed + self.shift_at(t) - t

    def fits(self, cues):
        """Is the file fine as it is, from its first line to its last?"""
        return all(abs(self.off_at(c.start)) < FITS for c in (cues if self.parts else (cues[0], cues[-1])))


# Measured on 15 minutes of 24 films: lines of another film never got past 1.7
# (120 tries); a film's own lines were above 3 in 91 of 96 tries, and then never
# more than 0.7 seconds off.
CLEAR = 3.0
FITS = 0.25                  # seconds; closer than this can't be heard
FURTHEST = 180               # seconds the subtitles may be off
SAME_SPEED = 0.95            # keep the speed unless another one fits clearly better
FEWEST = 10                  # spoken lines needed to say anything
_SLOW = 1 / 15               # Hz; slower changes (loud scenes, long quiet ones) say nothing


# An answer before the whole video was heard. Measured on the same films after
# 5, 8, 10 and 15 minutes: all 179 answers above this bar were right, at most
# 0.43 seconds off, and lines of another film never got past 2.9.
ENOUGH = 5 * 60              # seconds of sound to begin with
EARLY = 5.0


def early_timing(speech, cues) -> Optional[Timing]:
    """find_timing with only the beginning of the sound; None until the
    answer is clear beyond doubt. (Subtitles that slowly drift away need the
    rest of the video.)"""
    heard = len(speech) / RATE
    if heard < ENOUGH:
        return None
    timing = find_timing(speech, [c for c in cues if c.start < heard + FURTHEST])
    return timing if timing and timing.clear >= EARLY else None


def find_timing(speech, cues, furthest=FURTHEST) -> Optional[Timing]:
    """The timing that makes the lines in `cues` fall together with `speech`
    (SpeechFinder.speech). None when there is too little to go by; look at
    Timing.sure before using the answer."""
    import numpy as np
    cues = [c for c in cues if c.spoken and c.end > c.start]
    speech = np.frombuffer(bytes(speech), np.uint8).astype(np.float32)
    if len(cues) < FEWEST or not speech.any() or speech.all():
        return None
    reach = furthest * RATE
    longest = int(max(c.end for c in cues) * max(SPEEDS) * RATE) + 2
    size = 1 << (len(speech) + longest + reach).bit_length()
    pitch = np.fft.rfftfreq(size, 1 / RATE)
    heard = np.fft.rfft(speech - speech.mean(), size) / (1 + (_SLOW / np.maximum(pitch, 1e-9)) ** 4)

    found = []                                       # (speed, how well each shift fits)
    for speed in SPEEDS:
        lines = np.zeros(int(max(c.end for c in cues) * speed * RATE) + 1, np.float32)
        for c in cues:
            lines[int(c.start * speed * RATE):int(c.end * speed * RATE)] = 1
        fit = np.fft.irfft(heard * np.conj(np.fft.rfft(lines - lines.mean(), size)), size)
        found.append((speed, np.concatenate([fit[-reach:], fit[:reach + 1]])))
    noise = float(np.median([fit.std() for _, fit in found])) or 1.0
    speed, fit = max(found, key=lambda f: f[1].max())
    if found[0][1].max() >= SAME_SPEED * fit.max():
        speed, fit = found[0]                        # no real reason to change the speed
    best = int(fit.argmax())
    others = np.concatenate([fit[:max(0, best - 3 * RATE)], fit[best + 3 * RATE + 1:]])
    next_best = others.max() if len(others) else fit.min()           # (none when only a few seconds are searched)
    return Timing((best - reach) / RATE, speed, float(fit[best] - next_best) / noise)


def exact(speech, cues, shift, speed=1.0, near=3.0):
    """The words say which line is spoken, the rhythm says when: the shift close to
    `shift` at which the lines in `cues` fall together with the talking."""
    moved = [Cue(c.start * speed + shift, c.end * speed + shift, c.text) for c in cues if c.spoken]
    if not moved:
        return shift
    first, last = max(0, int((moved[0].start - 20) * RATE)), int((moved[-1].end + 20) * RATE)
    moved = [Cue(c.start - first / RATE, c.end - first / RATE, c.text) for c in moved if c.start >= first / RATE]
    found = find_timing(bytes(speech[first:last]), moved, int(near)) if moved else None
    return shift + found.shift if found and found.speed == 1.0 and abs(found.shift) < near - .1 else shift
