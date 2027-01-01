"""The Test Subtitles window: plays a video with its subtitles, says whether
they fit, and moves them when they don't. TestAllDialog does it for many videos.

Uses Qt's own video player, which comes with everything needed to play and
read the usual formats. The timing itself is worked out in subtiming.py.
"""
import bisect
import logging
import re
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PyQt6.QtMultimedia import (QAudioDecoder, QAudioFormat, QAudioOutput, QMediaMetaData, QMediaPlayer,
                                QVideoFrame)
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                             QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QStyle, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from mediainfo import read_media_info
from subtiming import (ENOUGH, FILM, FITS, PAL, RATE, SOUND_RATE, SPEEDS, TIMED_EXT, SpeechFinder, SubtitleFile,
                       Timing, TimingError, early_timing, find_timing)
from ui import BackgroundJobs, WrapDelegate

log = logging.getLogger("PathRenamer")

SPEED_NAMES = {
    1.0: "Normal",
    PAL / FILM: "Slower: made for 25 fps, video is 23.976",
    FILM / PAL: "Faster: made for 23.976 fps, video is 25",
    PAL / 24: "Slower: made for 25 fps, video is 24",
    24 / PAL: "Faster: made for 24 fps, video is 25",
    24 / FILM: "Slower: made for 24 fps, video is 23.976",
    FILM / 24: "Faster: made for 23.976 fps, video is 24",
}
LEAD = 1.0                   # seconds before a line where it starts playing


def settle(obj, signal):
    """Call for every object that Qt's own threads connect to. When such a
    connection ends, Qt holds the object's lock and PyQt looks whether Python
    wants to know, for which it needs Python's lock: when the window has that one
    and waits for the first, both wait forever. PyQt remembers the answer, so
    this makes it look now, while nobody else is around."""
    signal.connect(settle)
    signal.disconnect(settle)
    return obj


def clock(ms):
    s = max(0, int(ms)) // 1000
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def short_clock(seconds):
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def amount(seconds):
    """"2.3 seconds", "4:10 minutes"."""
    s = abs(seconds)
    if s >= 90:
        return f"{int(s) // 60}:{int(s) % 60:02d} minutes"
    return f"{s:.1f} seconds" if s >= 1 else f"{s:.2f} seconds"


def moved(shift):
    """"2.30 seconds later" for people."""
    if abs(shift) < 0.005:
        return "not moved"
    return f"{abs(shift):.2f} seconds {'later' if shift > 0 else 'earlier'}"


def what_is_off(timing, cues):
    """One sentence for subtitles that don't fit."""
    if timing.parts:
        return (f"These subtitles were made for another cut of this video: they come in {len(timing.parts)} parts "
                "that are off by different amounts.")
    if timing.speed == 1.0:
        return f"The subtitles come {amount(timing.shift)} too {'early' if timing.shift > 0 else 'late'}."
    first, last = timing.off_at(cues[0].start), timing.off_at(cues[-1].start)
    return (f"The subtitles run too {'fast' if timing.speed > 1 else 'slow'} for this video: {amount(first)} off at "
            f"the start, {amount(last)} at the end.")


class SoundReader(QThread):
    """Reads a video's sound as fast as the disk allows and marks where people
    talk. The signals bring the reader itself: sender() can't be trusted while
    another thread runs Python slots, and one lost piece shifts everything
    after it."""
    heard = pyqtSignal(object, bytes)    # the next piece of SpeechFinder.speech
    done = pyqtSignal(object, str)       # everything was read, or an error

    def __init__(self, path, parent=None, keep=False):
        """keep: the sound itself is needed afterwards (see WordCheck): then it is in `sound`."""
        super().__init__(parent)
        self.path, self.keep = Path(path), keep
        self.sound = None                # transcribe.Sound, once everything was read

    def run(self):
        try:
            finder = SpeechFinder()
        except ImportError:
            self.done.emit(self, "This copy of PathRenamer can't listen to videos (webrtcvad is missing).")
            return
        problem = []
        sound = None
        if self.keep:
            from transcribe import Sound
            try:
                sound = Sound()
            except OSError as e:                                 # no room: then only the rhythm is compared
                log.warning(f"The sound can't be kept: {e}")
        decoder = QAudioDecoder()
        # Not a lower rate: Qt then gets stuck on TrueHD sound
        want = QAudioFormat()
        want.setSampleRate(SOUND_RATE)
        want.setChannelCount(1)
        want.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        decoder.setAudioFormat(want)
        told = [0]

        def tell(at_least=0):
            if len(finder.speech) - told[0] > at_least:
                piece = bytes(finder.speech[told[0]:])
                told[0] += len(piece)
                self.heard.emit(self, piece)

        def read():
            nonlocal sound
            try:
                while decoder.bufferAvailable():
                    if self.isInterruptionRequested():
                        self.exit()
                        return
                    piece = decoder.read()
                    data = piece.constData().asstring(piece.byteCount())
                    finder.feed(data)
                    if sound is not None:
                        try:
                            sound.feed(data)
                        except OSError as e:
                            log.warning(f"The sound can't be kept: {e}")
                            sound = None
                tell(10 * RATE)
            except Exception as e:                               # (would stay silent in a thread)
                problem.append(str(e) or type(e).__name__)
                self.exit()

        def failed(_error):
            problem.append(decoder.errorString() or "unknown error")
            self.exit()

        # Stopping must also work while no sound arrives (a slow network drive)
        watch = QTimer()
        watch.timeout.connect(lambda: self.isInterruptionRequested() and self.exit())
        watch.start(200)
        decoder.bufferReady.connect(read)
        decoder.finished.connect(lambda: self.exit())
        decoder.error.connect(failed)
        decoder.setSource(QUrl.fromLocalFile(str(self.path)))
        decoder.start()
        self.exec()
        decoder.stop()
        sip.delete(watch)
        sip.delete(decoder)                  # now, in this thread: it keeps the video open
        if self.isInterruptionRequested():
            return
        tell()
        self.sound = sound
        self.done.emit(self, "" if finder.speech else "No sound could be read from this video"
                       + (f" ({problem[0]})." if problem else "."))

    def stop(self):
        self.requestInterruption()
        self.wait()


def language_of(video, subtitle):
    """The language in a subtitle's name as Whisper writes it ("en"), or "" when the name doesn't say."""
    from opensubs import to_opensubtitles
    from scanner import detect_subtitle_language
    named = re.sub(r"(?i)^" + re.escape(Path(video).stem), "", Path(subtitle).stem)
    if not re.search(r"[^\W\d_]{2}", named):
        return ""                            # nothing after the video's name
    code = detect_subtitle_language(Path(subtitle), Path(video).stem)[0]
    return ((to_opensubtitles(code) or [""])[0] if code else "")[:2].lower()


def compare_words(video, subtitles, sound, speech, tell=lambda pieces: None, stop=lambda: False, memory=None):
    """{subtitle's path: spoken.Opinion} for SubtitleFiles of one video. Takes some 20 seconds each: not for
    the window's thread. Raises spoken.Stopped once stop() says so. memory: a dictionary that is given again
    for the same video, so nothing has to be heard twice."""
    from spoken import Film
    from transcribe import Transcriber
    whisper = Transcriber()
    try:
        film = Film(whisper, sound, speech, memory)
        return {s.path: film.compare(s.cues, language_of(video, s.path), tell, stop) for s in subtitles}
    finally:
        whisper.close()


def can_compare_words():
    try:
        import transcribe
        return transcribe.available()
    except ImportError:
        return False


class SubtitleChecker(QObject):
    """Tests the subtitles of many videos, one video after the other."""
    listening = pyqtSignal(object, int)              # a video, and how much of it was heard (percent, -1: unknown)
    comparing = pyqtSignal(object)                   # a video: now its words are compared
    # a video, its SubtitleFile (or path), the Timing, a problem, and what the words say (spoken.Opinion or None)
    tested = pyqtSignal(object, object, object, str, object)
    finished = pyqtSignal()

    def __init__(self, todo, parent=None, words=True):
        """todo: [(video, [subtitle files])]; words: also compare what is said (Whisper)"""
        super().__init__(parent)
        self.words = words and can_compare_words()
        self._stopped = [False]                      # (a list: the background thread looks at it)
        self.todo = [(Path(v), [Path(s) for s in subs]) for v, subs in todo if subs]
        self.jobs = BackgroundJobs(self)
        self._reader = None
        self._speech = bytearray()
        self._length = 0

    def start(self):
        if not self.todo:
            self.finished.emit()
            return
        video = self.todo[0][0]
        self._speech = bytearray()
        self._length = (getattr(read_media_info(video), "minutes", 0) or 0) * 60
        self._reader = SoundReader(video, self, keep=True) if self.words else SoundReader(video, self)
        self._reader.heard.connect(self._hear)
        self._reader.done.connect(self._heard)
        self._reader.start()
        self.listening.emit(video, 0 if self._length else -1)

    def stop(self):
        self.todo = []
        self._stopped[0] = True
        reader, self._reader = self._reader, None
        if reader is not None:
            reader.stop()

    def _hear(self, reader, speech):
        if reader is self._reader:
            self._speech += speech
            if self._length:
                self.listening.emit(self.todo[0][0], min(99, int(len(self._speech) / RATE / self._length * 100)))

    def _heard(self, reader, problem):
        if reader is not self._reader:
            return
        self._reader = None
        reader.wait()
        video, subtitles = self.todo[0]
        speech, sound, stopped = bytes(self._speech), getattr(reader, "sound", None), self._stopped

        def work():
            answers = []
            for path in subtitles:
                try:
                    subtitle = SubtitleFile(path)
                    answers.append([subtitle, None if problem else find_timing(speech, subtitle.cues), problem, None])
                except (OSError, TimingError) as e:
                    answers.append([path, None, str(e), None])
            readable = [a for a in answers if isinstance(a[0], SubtitleFile)]
            if sound is not None and not problem and readable:
                try:
                    said = compare_words(video, [a[0] for a in readable], sound, speech, stop=lambda: stopped[0])
                    for a in readable:
                        a[3] = said[a[0].path]
                except Exception as e:               # the rhythm alone is an answer, too
                    log.warning(f"The words of {video.name} couldn't be compared: {e!r}")
            return answers
        if sound is not None and not problem:
            self.comparing.emit(video)

        def done(answers, error):
            if not self.todo or self.todo[0][0] != video:
                return                               # stopped meanwhile
            for subtitle, timing, wrong, words in answers or [(s, None, str(error), None) for s in subtitles]:
                if words is not None and words.timing is not None:
                    timing = words.timing            # the words tell it for sure
                self.tested.emit(video, subtitle, timing, wrong, words)
            self.todo.pop(0)
            self.start()
        self.jobs.run(work, done)


# ═══════════════════════════════════════════════════════════════════
#  THE PARTS OF THE WINDOW
# ═══════════════════════════════════════════════════════════════════
class SeekSlider(QSlider):
    """A slider that jumps to where it is clicked."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                                   round(event.position().x()), max(1, self.width()))
            self.setValue(value)
            self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class Picture(QVideoWidget):
    """The video, with the subtitle drawn into it as a player shows it."""
    clicked = pyqtSignal()
    double_clicked = pyqtSignal()

    def say(self, text, still=False):
        """still: no new pictures are coming (paused), so the one on screen is drawn again."""
        sink = self.videoSink()
        if sink.subtitleText() == text:
            return
        sink.setSubtitleText(text)
        if still:
            frame = sink.videoFrame()
            if frame.isValid():
                sink.setVideoFrame(QVideoFrame())        # (the same picture twice in a row is ignored)
                sink.setVideoFrame(frame)

    def blank(self):
        """Something to write on when the video has no picture."""
        image = QImage(1280, 720, QImage.Format.Format_RGB32)
        image.fill(QColor("black"))
        try:
            self.videoSink().setVideoFrame(QVideoFrame(image))
        except TypeError:                                # Qt before 6.8
            pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event):
        self.clicked.emit()                  # the first click has paused the video: play on
        self.double_clicked.emit()


class TalkStrip(QWidget):
    """The seconds around this moment: where people talk, and below it the
    subtitle lines. Dragging them moves the whole subtitle."""
    dragged = pyqtSignal(float)          # how far the subtitles are moved now, in seconds
    wanted = pyqtSignal(float)           # a moment of the video to go to
    REACH = 9.0                          # seconds shown on each side
    TALKING = re.compile(rb"\x01+(?:\x00{1,15}\x01+)*")          # short breaths don't end a sentence

    def __init__(self, colors, parent=None):
        super().__init__(parent)
        self.colors = colors
        self.now, self.speech, self.reading = 0.0, bytearray(), False
        self.cues, self.starts, self.shift, self.speed = [], [], 0.0, 1.0
        self._drag = None                # (what, where it began, its value then)
        self.setFixedHeight(92)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip("Drag the subtitles left or right until they are under the talking. They all move together.")

    # ── where things are ──
    def _area(self):
        """The part with the time: (left, width). The names of the two rows are to its left."""
        left = self.fontMetrics().horizontalAdvance("Subtitles") + 26
        return left, max(1, self.width() - left - 8)

    def _scale(self):
        return self._area()[1] / (2 * self.REACH)

    def _x(self, t):
        left, width = self._area()
        return left + width / 2 + (t - self.now) * self._scale()

    def _time_at(self, x):
        left, width = self._area()
        return self.now + (x - left - width / 2) / self._scale()

    def _rows(self):
        h = (self.height() - 28) / 2
        return QRectF(0, 7, self.width(), h), QRectF(0, 7 + h + 2, self.width(), h)

    def visible_lines(self):
        """[(start, end, text)] of the lines in sight, in the video's time."""
        first = (self.now - self.REACH - self.shift) / self.speed
        last = (self.now + self.REACH - self.shift) / self.speed
        near = self.cues[max(0, bisect.bisect_left(self.starts, first) - 5):bisect.bisect_right(self.starts, last)]
        return [(c.start * self.speed + self.shift, c.end * self.speed + self.shift, c.text) for c in near
                if c.end > first]

    def talking(self):
        """[(start, end)] of the talking in sight, as far as it was heard."""
        first = max(0, int((self.now - self.REACH) * RATE))
        piece = bytes(self.speech[first:int((self.now + self.REACH) * RATE)])
        return [((first + m.start()) / RATE, (first + m.end()) / RATE) for m in self.TALKING.finditer(piece)
                if m.end() - m.start() >= 6]

    # ── drawing ──
    def paintEvent(self, event):
        c, p = self.colors, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, width = self._area()
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(QColor(c["surface"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 6, 6)
        talk, lines = self._rows()
        small = self.font()
        small.setPixelSize(11)
        p.setPen(QColor(c["muted"]))
        for row, name in ((talk, "Talking"), (lines, "Subtitles")):
            p.drawText(row.adjusted(12, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
        p.setFont(small)
        p.setClipRect(QRectF(left, 1, width, self.height() - 2))
        faint = QColor(c["border"])
        for t in range(int(max(0, self.now - self.REACH) // 5) * 5, int(self.now + self.REACH) + 5, 5):
            x = self._x(t)
            p.setPen(QPen(faint, 1))
            p.drawLine(QPointF(x, talk.top()), QPointF(x, lines.bottom()))
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(x - 40, lines.bottom() + 2, 80, 16), Qt.AlignmentFlag.AlignCenter, short_clock(t))
        p.setPen(Qt.PenStyle.NoPen)
        talking = QColor(c["row_ok_fg"])
        talking.setAlpha(170)
        p.setBrush(talking)
        for a, b in self.talking():
            p.drawRoundedRect(QRectF(self._x(a), talk.top() + 5, max(2, self._x(b) - self._x(a)), talk.height() - 10),
                              3, 3)
        heard = self._x(len(self.speech) / RATE)
        if heard < left + width and self.reading:
            rest = QRectF(max(left, heard), talk.top() + 5, left + width - max(left, heard), talk.height() - 10)
            p.fillRect(rest, QBrush(faint, Qt.BrushStyle.BDiagPattern))
        for a, b, text in self.visible_lines():
            box = QRectF(self._x(a), lines.top() + 2, max(4, self._x(b) - self._x(a) - 1), lines.height() - 4)
            on = a <= self.now < b
            p.setPen(QPen(QColor(c["row_low_fg"]), 1))
            p.setBrush(QColor(c["row_low_fg" if on else "row_low_bg"]))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor(c["row_low_bg" if on else "row_low_fg"]))
            words = p.fontMetrics().elidedText(" ".join(text.split()), Qt.TextElideMode.ElideRight,
                                               int(box.width() - 10))
            p.drawText(box.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, words)
        middle = left + width / 2
        p.setPen(QPen(QColor(c["text"]), 2))
        p.drawLine(QPointF(middle, 4), QPointF(middle, lines.bottom() + 2))
        p.setBrush(QColor(c["text"]))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(middle - 5, 1), QPointF(middle + 5, 1), QPointF(middle, 8)]))

    # ── dragging ──
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            on_lines = self._rows()[1].contains(event.position()) and bool(self.cues)
            self._drag = ("lines", event.position().x(), self.shift) if on_lines else \
                ("video", event.position().x(), self.now)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if self._drag is None:
            on_lines = self._rows()[1].contains(event.position()) and bool(self.cues)
            self.setCursor(Qt.CursorShape.SizeHorCursor if on_lines else Qt.CursorShape.PointingHandCursor)
            return
        what, began, value = self._drag
        if what == "lines":
            self.dragged.emit(round(value + (x - began) / self._scale(), 2))
        elif abs(x - began) > 3:
            self.wanted.emit(max(0.0, value - (x - began) / self._scale()))

    def mouseReleaseEvent(self, event):
        x = event.position().x()
        if self._drag and self._drag[0] == "video" and abs(x - self._drag[1]) <= 3:
            self.wanted.emit(max(0.0, self._time_at(x)))
        self._drag = None


# ═══════════════════════════════════════════════════════════════════
#  THE WINDOW
# ═══════════════════════════════════════════════════════════════════
class TimingDialog(QDialog):
    TITLE = "Test Subtitles"

    def __init__(self, video, renamer, subtitles, first=None, parent=None, colors=None, volume=80, listen=True,
                 words=True):
        """subtitles: the video's subtitle files; first: the one to start with.
        listen=False: don't check the timing before being asked to. words: compare what is said, too (Whisper)."""
        super().__init__(parent)
        self.compares_words = words and can_compare_words()
        self.video, self.renamer, self.listen = Path(video), renamer, listen
        if colors is None:
            from themes import THEMES
            colors = THEMES["dark"]
        self.colors = colors
        self.jobs = BackgroundJobs(self)
        self.subtitle = None                 # SubtitleFile
        self.track = None                    # or the number of a subtitle inside the video
        self.shift, self.speed = 0.0, 1.0
        self.saved = []                      # subtitles given a new timing
        self._reader = None
        self._speech = bytearray()           # where people talk in this video, as far as it was heard
        self._heard_all = False
        self._problem = ""                   # why the subtitle can't be read, or the video not be heard
        self._sound = None                   # all of its sound, for Whisper (None again once the window is closed)
        self._memory = {}                    # what Whisper heard in it
        self._words = None                   # what the words say about this subtitle (spoken.Opinion)
        self._comparing = None               # [False] while they are compared; [True] stops it
        self._pieces = 0
        self._recut = False                  # the lines were moved in parts
        self._answer = None                  # the Timing that fits, once it is known
        self._judged = False                 # nothing more to find out about this subtitle
        self._judging = False
        self._tried_at = 0
        self._fixed = None                   # the answer Fix It used
        self._news = ""
        self._starts = []
        self._loading = False
        self._started = False
        self._flash = ""
        self.setWindowTitle(f"{self.TITLE} — {self.video.name}")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        room = self.screen().availableSize()
        self.resize(min(1040, room.width() - 40), min(860, room.height() - 60))
        self._build(volume)

        self.player = QMediaPlayer(self)
        self.sound = QAudioOutput(self)
        settle(self.sound, self.sound.volumeChanged)
        self.sound.setVolume(self.volume.value() / 100)
        self.player.setAudioOutput(self.sound)
        self.player.setVideoOutput(self.picture)
        self.player.durationChanged.connect(lambda ms: self.seek.setRange(0, ms))
        self.player.positionChanged.connect(self._show_position)
        self.player.playbackStateChanged.connect(self._show_state)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.tracksChanged.connect(self._show_tracks)
        self.player.errorOccurred.connect(self._cant_play)
        self._ticks = QTimer(self)           # subtitles follow the video more closely than positionChanged
        self._ticks.setInterval(40)
        self._ticks.timeout.connect(self._show_line)
        self._watch = QTimer(self)           # shows how far Whisper is
        self._watch.setInterval(500)
        self._watch.timeout.connect(self._tell)
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(lambda: self._tell_in_picture(""))

        for path in subtitles:
            if path.suffix.lower() in TIMED_EXT:
                self.files.addItem(path.name, path)
        if first is not None:
            self._add_file(first)
        self.files.activated.connect(self._file_chosen)
        self._load(self.files.currentData())
        self.player.setSource(QUrl.fromLocalFile(str(self.video)))
        if self.subtitle is not None and self.listen:
            self._listen()

    # ── window ───────────────────────────────────────────────────────
    def _row(self, *widgets, stretch=None):
        """Widgets side by side, as one that can be hidden (full screen)."""
        row = QWidget()
        L = QHBoxLayout(row)
        L.setContentsMargins(0, 0, 0, 0)
        for w in widgets:
            if w is None:
                L.addStretch()
            else:
                L.addWidget(w, 1 if w is stretch else 0)
        return row

    def _button(self, text, tip, slot, name=""):
        b = QPushButton(text)
        b.setObjectName(name)
        b.setToolTip(tip)
        b.setAutoDefault(False)              # Enter in the seconds box must not press a button
        b.clicked.connect(lambda: slot())
        return b

    def _build(self, volume):
        L = QVBoxLayout(self)
        L.setSpacing(8)
        self.files = QComboBox()
        self.files.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.files.setMinimumContentsLength(20)
        self.files.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.btn_other = self._button("Choose Another…", "Use a subtitle file from somewhere else", self._choose_file)
        self.sounds = QComboBox()
        self.sounds.setToolTip("This video has more than one sound track")
        self.sounds.activated.connect(lambda i: self.player.setActiveAudioTrack(i))
        self.sounds_label = QLabel("Sound:")
        top = self._row(QLabel("Subtitle:"), self.files, self.btn_other, self.sounds_label, self.sounds,
                        stretch=self.files)
        self.sounds.hide()
        self.sounds_label.hide()

        # Do they fit? One line, and the button that fixes them
        self.verdict = QFrame()
        self.verdict.setObjectName("verdict")
        V = QHBoxLayout(self.verdict)
        V.setContentsMargins(14, 8, 8, 8)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(32)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        keep = self.progress.sizePolicy()
        keep.setRetainSizeWhenHidden(True)   # nothing jumps when it comes and goes
        self.progress.setSizePolicy(keep)
        column = QVBoxLayout()
        column.setSpacing(3)
        column.addWidget(self.note, 1)
        column.addWidget(self.progress)
        V.addLayout(column, 1)
        self.btn_check = self._button("Check the Timing", "Listens for where people talk in the video and compares it "
                                      "with the subtitles", self._check)
        self.btn_fix = self._button("Fix It", "Moves all subtitles to where they fit. Nothing is saved yet.", self._fix,
                                    "btn_rename")
        V.addWidget(self.btn_check)
        V.addWidget(self.btn_fix)

        self.picture = Picture()
        self.picture.setMinimumSize(400, 225)
        self.picture.clicked.connect(self._play_pause)
        self.picture.double_clicked.connect(self._full_screen)
        self.strip = TalkStrip(self.colors)
        self.strip.dragged.connect(lambda shift: self._set(shift, self.speed))
        self.strip.wanted.connect(lambda t: self.player.setPosition(round(t * 1000)))

        self.btn_play = self._button("▶  Play", "Play or pause (Space)", self._play_pause)
        self.btn_before = self._button("Previous Line", "Play the line before this one", lambda: self._jump(-1))
        self.btn_next = self._button("Next Line", "Jump to just before the next line and play it",
                                     lambda: self._jump(1))
        self.seek = SeekSlider(Qt.Orientation.Horizontal)
        self.seek.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek.sliderMoved.connect(lambda ms: self.player.setPosition(ms))
        self.time = QLabel("0:00:00 / 0:00:00")
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(volume)
        self.volume.setFixedWidth(80)
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.valueChanged.connect(lambda v: self.sound.setVolume(v / 100))
        self.btn_full = self._button("Full Screen", "The video on the whole screen (F, or double-click it). Esc comes "
                                     "back.", self._full_screen)
        playing = self._row(self.btn_play, self.btn_before, self.btn_next, self.seek, self.time, QLabel("Volume"),
                            self.volume, self.btn_full, stretch=self.seek)

        self.nudges = [self._button(f"{'−' if step < 0 else '+'}{abs(step):g} s",
                                    f"All subtitles {abs(step):g} seconds {'earlier' if step < 0 else 'later'}"
                                    + ({-0.1: " (G)", 0.1: " (H)"}.get(step, "")), lambda step=step: self._nudge(step))
                       for step in (-1, -0.1, 0.1, 1)]
        self.exact = QDoubleSpinBox()
        self.exact.setRange(-3600, 3600)
        self.exact.setSingleStep(0.1)
        self.exact.setSuffix(" s")
        self.exact.setMinimumWidth(110)
        self.exact.setToolTip("How far all subtitles are moved: above zero later, below zero earlier")
        self.exact.valueChanged.connect(lambda v: self._set(v, self.speed))
        self.speeds = QComboBox()
        for speed in SPEEDS:
            self.speeds.addItem(SPEED_NAMES[speed], speed)
        self.speeds.setToolTip("For subtitles that fit at the start but are further off the longer the video plays")
        self.speeds.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.speeds.setMinimumContentsLength(16)
        self.speeds.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.speeds.activated.connect(lambda: self._set(self.shift, self.speeds.currentData()))
        moving = self._row(QLabel("Move all subtitles:   Earlier"), *self.nudges[:2], self.exact, *self.nudges[2:],
                           QLabel("Later"), QLabel("   Speed"), self.speeds, stretch=self.speeds)

        self.btn_reset = self._button("Reset", "Back to the timing in the file", self._reset)
        self.btn_save = self._button("Save New Timing", "Writes the new times into the subtitle file. Undo (Ctrl+Z in "
                                     "the main window) puts the old ones back.", self._save, "btn_rename")
        self.btn_close = self._button("Close", "", self.close)
        ending = self._row(self.btn_reset, None, self.btn_save, self.btn_close)

        for w in (top, self.verdict):
            L.addWidget(w)
        L.addWidget(self.picture, 1)
        for w in (self.strip, playing, moving, ending):
            L.addWidget(w)
        self._around = [top, self.verdict, playing, moving, ending]     # not in full screen
        self._margins = L.contentsMargins()

        for keys, slot in ((Qt.Key.Key_Space, self._play_pause), ("G", lambda: self._nudge(-0.1)),
                           ("H", lambda: self._nudge(0.1)), ("F", self._full_screen),
                           ("F11", self._full_screen), (Qt.Key.Key_Left, lambda: self._skip(-5)),
                           (Qt.Key.Key_Right, lambda: self._skip(5))):
            QShortcut(QKeySequence(keys), self, activated=slot)

    def _full_screen(self):
        """Only the picture, on the whole screen; or back."""
        full = not self.isFullScreen()
        for w in self._around:
            w.setVisible(not full)
        self.strip.setVisible(not full and self.subtitle is not None)
        if full:
            self.layout().setContentsMargins(0, 0, 0, 0)
            self.showFullScreen()
        else:
            self.layout().setContentsMargins(self._margins)
            self.showNormal()

    # ── the subtitle ─────────────────────────────────────────────────
    def _add_file(self, path):
        path = Path(path)
        i = next((i for i in range(self.files.count()) if self.files.itemData(i) == path), -1)
        if i < 0:
            i = sum(1 for i in range(self.files.count()) if isinstance(self.files.itemData(i), Path))
            self.files.insertItem(i, path.name, path)
        self.files.setCurrentIndex(i)

    def _choose_file(self):
        kinds = " ".join(f"*{e}" for e in sorted(TIMED_EXT))
        name, _ = QFileDialog.getOpenFileName(self, "Choose a Subtitle", str(self.video.parent), f"Subtitles ({kinds})")
        if name and self._may_leave():
            self._add_file(name)
            self._load(Path(name))

    def _file_chosen(self):
        chosen = self.files.currentData()
        if chosen == (self.subtitle.path if self.subtitle is not None else self.track):
            return
        if self._may_leave():
            self._load(chosen)
        else:
            self._add_file(self.subtitle.path)               # stay with this one

    def _load(self, chosen):
        """Use a subtitle file (Path), a subtitle inside the video (its number) or none."""
        self.subtitle, self.track, self._problem = None, None, ""
        self._stop_comparing()
        self._words, self._recut = None, False
        self._answer, self._judged, self._fixed, self._news = None, False, None, ""
        self._tried_at = 0
        if isinstance(chosen, int):
            self.track = chosen
        elif chosen is not None:
            try:
                self.subtitle = SubtitleFile(chosen)
            except (OSError, TimingError) as e:
                self._problem = str(e)
        self._use_lines()
        if self._started and self.player.activeSubtitleTrack() != (-1 if self.track is None else self.track):
            self.player.setActiveSubtitleTrack(-1 if self.track is None else self.track)
        self._set(0.0, 1.0)
        self._judge()

    def _use_lines(self):
        cues = self.subtitle.cues if self.subtitle else []
        self._starts = [c.start for c in cues]
        self.strip.cues, self.strip.starts = cues, self._starts
        self.strip.setVisible(bool(cues) and not self.isFullScreen())

    def _show_tracks(self):
        """Subtitles inside the video can be watched too, and its sound tracks chosen."""
        for i in reversed(range(self.files.count())):
            if isinstance(self.files.itemData(i), int):
                self.files.removeItem(i)
        K, known = QMediaMetaData.Key, getattr(read_media_info(self.video), "subtitles", [])
        tracks = self.player.subtitleTracks()
        drawn = [t.pictures for t in known] if len(known) == len(tracks) else [False] * len(tracks)
        for i, about in enumerate(tracks):
            name = " – ".join(filter(None, (about.stringValue(K.Language), about.stringValue(K.Title)))) or f"Track {i + 1}"
            self.files.addItem(f"In the video: {name}" + ("  (pictures: can't be shown here)" if drawn[i] else ""), i)
            self.files.model().item(self.files.count() - 1).setEnabled(not drawn[i])
        sounds = self.player.audioTracks()
        self.sounds.clear()
        for i, about in enumerate(sounds):
            self.sounds.addItem(" – ".join(filter(None, (about.stringValue(K.Language), about.stringValue(K.Title))))
                                or f"Track {i + 1}")
        self.sounds.setCurrentIndex(max(0, self.player.activeAudioTrack()))
        self.sounds.setVisible(len(sounds) > 1)
        self.sounds_label.setVisible(len(sounds) > 1)
        if self.subtitle is None and self.track is None and not self._problem and False in drawn:
            self.files.setCurrentIndex(self.files.findData(drawn.index(False)))      # nothing next to the video
            self._load(self.files.currentData())
        self._tell()

    # ── timing ───────────────────────────────────────────────────────
    def _changed(self):
        return self.subtitle is not None and (abs(self.shift) >= 0.005 or self.speed != 1.0 or self._recut)

    def _set(self, shift, speed):
        """Use this timing, and show it everywhere."""
        if self._loading:
            return
        self._loading = True
        self.shift, self.speed = round(shift, 2), speed
        if self.exact.value() != self.shift:         # (left alone while someone types in it)
            self.exact.setValue(self.shift)
        self.speeds.setCurrentIndex(SPEEDS.index(self.speed))
        self._loading = False
        self.strip.shift, self.strip.speed = self.shift, self.speed
        self.strip.update()
        if self._changed():
            self._news = ""
        self._tell()
        self._show_line()

    def _nudge(self, step):
        if self.subtitle is not None:
            self._set(self.shift + step, self.speed)
            self._tell_in_picture(f"Subtitles {moved(self.shift)}")

    def _reset(self):
        if self._recut:
            words = self._words
            self._load(self.subtitle.path)
            self._words, self._answer = words, words.timing
        self._news = "Back to the timing in the file."
        self._set(0.0, 1.0)

    # ── do they fit? ─────────────────────────────────────────────────
    def _listen(self):
        """Read the video's sound; the answer often comes before the end."""
        self._speech = self.strip.speech = bytearray()
        self._heard_all, self._tried_at, self._judged = False, 0, False
        self._reader = SoundReader(self.video, self, keep=True) if self.compares_words else \
            SoundReader(self.video, self)
        self._reader.heard.connect(self._hear)
        self._reader.done.connect(self._heard)
        self._reader.start()
        self.strip.reading = True
        self._tell()

    def _stop_listening(self):
        reader, self._reader = self._reader, None
        if reader is not None:
            reader.stop()
        self.strip.reading = False
        self.strip.update()

    def _check(self):
        if self._reader is not None:
            self._stop_listening()
            self._tell()
        else:
            self._listen()

    def _hear(self, reader, speech):
        if reader is not self._reader:
            return                               # stopped just before it arrived
        self._speech += speech
        if self._answer is None and len(self._speech) >= max(ENOUGH, self._tried_at + 60) * RATE:
            self._judge()
        self.strip.update()
        self._tell()

    def _heard(self, reader, problem):
        if reader is not self._reader:
            return
        self._sound = getattr(reader, "sound", None)
        self._stop_listening()
        self._heard_all = not problem
        if problem and not self._problem:
            self._problem = problem
        self._judge()
        self._tell()

    def _judge(self):
        """Work out whether this subtitle fits what was heard so far."""
        heard = len(self._speech) / RATE
        if self.subtitle is None or self._judging or not (self._heard_all or heard >= ENOUGH):
            return
        self._judging, self._tried_at = True, heard
        subtitle, speech, whole = self.subtitle, bytes(self._speech), self._heard_all

        def done(timing, error):
            self._judging = False
            if subtitle is not self.subtitle or (self._heard_all and not whole):
                self._judge()                    # another subtitle was chosen, or more is known now
                return
            if timing is not None or whole:
                same_as_fixed = self._fixed is not None and (self.shift, self.speed) == (self._fixed.shift,
                                                                                          self._fixed.speed)
                known = self._words.timing if self._words is not None else None
                self._answer, self._judged = known or timing, whole      # (the words know better)
                if same_as_fixed and timing is not None and timing.sure and timing != self._fixed:
                    self._fix()                  # the rest of the video tells it more exactly
                if whole:
                    self._compare()
            self._tell()
        self.jobs.run(lambda: (find_timing if whole else early_timing)(speech, subtitle.cues), done)

    def _compare(self):
        """The rhythm is known; now Whisper listens to what is said, in a few places."""
        if self._sound is None or self.subtitle is None or self._comparing or self._words is not None:
            return
        subtitle, sound, speech = self.subtitle, self._sound, bytes(self._speech)
        stopped, self._pieces = [False], 0
        self._comparing = stopped

        def tell(pieces):                        # (in the background; the window only looks at the number)
            if not stopped[0]:
                self._pieces = pieces

        def done(answers, error):
            if stopped[0]:
                return
            self._comparing = None
            self._watch.stop()
            if error is not None:
                log.warning(f"The words couldn't be compared: {error!r}")
            else:
                self._words = answers[subtitle.path]
                if self._words.timing is not None and not self._changed():
                    self._answer = self._words.timing
                elif self._words.timing is not None and self._fixed is not None:
                    self._answer = self._words.timing
                    if not self._is_answer():
                        self._news = ""
            self._tell()
        self._watch.start()
        self.jobs.run(lambda: compare_words(self.video, [subtitle], sound, speech, tell, lambda: stopped[0],
                                            self._memory), done)

    def _stop_comparing(self):
        if self._comparing:
            self._comparing[0] = True
        self._comparing = None
        self._watch.stop()

    def _fix(self):
        if self._answer is not None and self._answer.parts:
            self.subtitle, self._recut = self.subtitle.moved_by(self._answer), True
            self._fixed = self._answer = Timing(0.0, 1.0, self._answer.clear)
            self._use_lines()
            self._set(0.0, 1.0)
        elif self._answer is not None:
            self._fixed = self._answer
            self._set(self._answer.shift, self._answer.speed)

    def _is_answer(self):
        """Is the timing used now the one that fits?"""
        a, cues = self._answer, self.subtitle.cues
        return not a.parts and all(abs((a.speed - self.speed) * c.start + a.shift - self.shift) < FITS for c in (cues[0], cues[-1]))

    def _tell(self):
        """The line at the top: whether they fit, and what to do next."""
        reading, answer, words = self._reader is not None, self._answer, self._words
        sure = answer is not None and answer.sure
        said = words.verdict if words is not None else ""
        alike = ": the same words are spoken." if said in ("fits", "parts") else "."
        mood, fix, check = "", False, False
        if self.track is not None:
            text = ("These subtitles are inside the video. You can watch them here, but only subtitle files next to "
                    "a video can be moved.")
        elif self.subtitle is None:
            text = self._problem or "No subtitle was found with this video. Click Choose Another… to pick one."
        elif self._changed():
            text = f"All subtitles moved {moved(self.shift)}" if abs(self.shift) >= 0.005 else \
                "The parts were moved one by one" if self._recut else "Changed"
            if self.speed != 1.0:
                text += f", running {'slower' if self.speed > 1 else 'faster'}"
            if sure and self._is_answer():
                mood, text = "ok", text + ": now they fit. Play a few lines to check, then save."
            else:
                mood, fix = "low", sure
                text += ". Play a few lines to check, then save."
        elif said == "wrong":
            mood, text = "error", ("These subtitles belong to something else: other words are spoken in this video. Look "
                                   "for other subtitles, or play a few lines yourself.")
        elif sure and answer.fits(self.subtitle.cues):
            mood, text = "ok", "The subtitles fit this video" + alike
        elif sure:
            mood, fix, text = "low", True, what_is_off(answer, self.subtitle.cues)
        elif reading:
            check, text = True, "Checking whether the subtitles fit…"
            if self.player.duration() > 0:
                text += f" {min(99, len(self._speech) * 100000 // RATE // self.player.duration())}%"
        elif self._judging:
            text = "Checking whether the subtitles fit…"
        elif self._comparing:
            text = "Comparing what is said with the subtitles…"
        elif self._heard_all and answer is None:
            text = "There is too little talking to check the timing by itself. Play a few lines yourself."
        elif self._heard_all:
            mood, text = "low", ("Can't tell whether these subtitles fit: they may belong to another version of the "
                                 "video, or to another video. Play a few lines yourself.")
        else:
            check, text = True, self._problem or "Play a few lines to see whether the subtitles fit."
        if self._comparing and not reading and sure and not self._changed():
            text += "  Comparing the words, too…"
        c = self.colors
        back, fore, edge = (c[f"row_{mood}_bg"], c[f"row_{mood}_fg"], c[f"row_{mood}_fg"]) if mood else \
            (c["surface"], c["text"], c["border"])
        look = (f"QFrame#verdict{{background:{back};border:1px solid {edge};border-radius:8px}}"
                f"QFrame#verdict QLabel{{background:transparent;color:{fore};font-size:15px;font-weight:bold}}")
        if self.verdict.styleSheet() != look:
            self.verdict.setStyleSheet(look)
        self.note.setText(self._news + text if self._news.endswith(" ") else self._news or text)
        self.btn_check.setText("Stop" if reading else "Check the Timing")
        self.btn_check.setVisible(check)
        self.btn_fix.setVisible(fix)
        self.progress.setVisible(reading or bool(self._comparing))
        if self._comparing and not reading:
            self.progress.setRange(0, 12)            # (usually 9 to 12 pieces)
            self.progress.setValue(min(11, self._pieces))
        else:
            self.progress.setRange(0, max(0, self.player.duration() // 1000))
            self.progress.setValue(len(self._speech) // RATE)
        have = self.subtitle is not None
        for w in (self.btn_before, self.btn_next, self.exact, self.speeds, *self.nudges):
            w.setEnabled(have)
        self.btn_reset.setEnabled(self._changed())
        self.btn_save.setEnabled(self._changed())

    # ── playing ──────────────────────────────────────────────────────
    def _cant_play(self, _error, text):
        self._news = f"This video can't be played here ({text}). "
        self._tell()

    def _play_pause(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _skip(self, seconds):
        self.player.setPosition(max(0, self.player.position() + round(seconds * 1000)))

    def _media_status(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia and not self._started:
            self._started = True             # show a picture near the first line
            self.player.pause()
            if self.track is not None:
                self.player.setActiveSubtitleTrack(self.track)
            if self.subtitle is not None:
                self._go(self.subtitle.cues[0].start)
            if not self.player.hasVideo():
                self.picture.blank()
                self._news = "This video's picture can't be shown here. "
                self._tell()

    def _still(self):
        """Does the picture on screen stay the same?"""
        return self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState or not self.player.hasVideo()

    def _show_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setText("⏸  Pause" if playing else "▶  Play")
        self._ticks.start() if playing else self._ticks.stop()

    def _show_position(self, ms):
        if not self.seek.isSliderDown():
            self.seek.setValue(ms)
        self.time.setText(f"{clock(ms)} / {clock(self.player.duration())}")
        self._show_line()

    def text_at(self, seconds):
        """The subtitle on screen at this moment of the video, with the current timing."""
        if self.subtitle is None:
            return ""
        t = (seconds - self.shift) / self.speed
        i = bisect.bisect_right(self._starts, t)
        return "\n".join(c.text for c in self.subtitle.cues[max(0, i - 20):i] if t < c.end)

    def _show_line(self):
        now = self.player.position() / 1000
        self.strip.now = now
        self.strip.update()
        if self.track is None or self._flash:            # (Qt writes the ones inside the video itself)
            self.picture.say("\n".join(filter(None, (self._flash, self.text_at(now)))), self._still())

    def _tell_in_picture(self, text):
        """A short message in the video, for the keys (full screen shows nothing else)."""
        if not text or self.isFullScreen():
            self._flash = text
            if text:
                self._flash_timer.start(1500)
            self._show_line()

    def _go(self, start):
        """To just before a line that starts at `start` in the file."""
        self.player.setPosition(max(0, round((start * self.speed + self.shift - LEAD) * 1000)))

    def _jump(self, way):
        now = (self.player.position() / 1000 + LEAD - self.shift) / self.speed
        if way > 0:
            i = bisect.bisect_right(self._starts, now + 0.1)
        else:
            i = bisect.bisect_left(self._starts, now - 1.0) - 1
        if 0 <= i < len(self._starts):
            self._go(self._starts[i])
            self.player.play()

    # ── saving and leaving ───────────────────────────────────────────
    def _save(self):
        """True when the new timing is in the file."""
        path = self.subtitle.path
        try:
            self.renamer.save_subtitle(path, self.subtitle.retimed(self.shift, self.speed))
        except OSError as e:
            QMessageBox.warning(self, self.TITLE, f"The new timing could not be saved:\n{e}")
            return False
        self.saved.append(path)
        self._load(path)
        self._news = "Saved. To get the old timing back, use Undo in the main window."
        self._tell()
        return True

    def _may_leave(self):
        """Ask about a timing that wasn't saved; False: stay here."""
        if not self._changed():
            return True
        B = QMessageBox.StandardButton
        answer = QMessageBox.question(self, self.TITLE,
                                      f"Save the new timing of {self.subtitle.path.name}?",
                                      B.Save | B.Discard | B.Cancel, B.Save)
        return self._save() if answer == B.Save else answer == B.Discard

    def reject(self):                        # Esc, Close and the window's X
        if self.isFullScreen():
            self._full_screen()
            return
        if not self._may_leave():
            return
        self._stop_listening()
        self._stop_comparing()
        self._sound = None
        self._ticks.stop()
        self.player.stop()
        self.player.setSource(QUrl())        # let go of the file: Windows can't rename an open one
        super().reject()

    def keyPressEvent(self, event):          # Space plays the video, so Enter presses the chosen button
        button = self.focusWidget()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(button, QPushButton):
            button.click()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.reject()
        event.setAccepted(not self.isVisible())


# ═══════════════════════════════════════════════════════════════════
#  MANY VIDEOS
# ═══════════════════════════════════════════════════════════════════
class TestAllDialog(QDialog):
    """Tests the subtitles of a list of videos and fixes all that don't fit."""
    TITLE = "Test All Subtitles"
    __test__ = False                         # (not a test, for pytest)

    def __init__(self, videos, renamer, subtitles_of, parent=None, colors=None, open_one=None, words=True):
        """subtitles_of: a video -> its subtitle files. open_one(video, subtitle): the window for one video;
        gives back the subtitles that got a new timing there."""
        super().__init__(parent)
        self.renamer, self.colors, self.open_one = renamer, colors or {}, open_one
        self.setWindowTitle(self.TITLE)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(900, 560)
        L = QVBoxLayout(self)
        self.note = QLabel()
        self.note.setWordWrap(True)
        L.addWidget(self.note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Video", "Subtitle", "Result"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.setWordWrap(True)
        self.table.setItemDelegate(WrapDelegate(self.table))
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        for col in range(3):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(lambda row, _col: self._open(row))
        self.table.itemSelectionChanged.connect(self._update)
        L.addWidget(self.table, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        L.addWidget(self.progress)
        row = QHBoxLayout()
        self.btn_open = QPushButton("Watch This One…")
        self.btn_open.setToolTip("Play the chosen video with its subtitles (or double-click it)")
        self.btn_open.clicked.connect(lambda: self._open(self.table.currentRow()))
        self.btn_fix = QPushButton()
        self.btn_fix.setObjectName("btn_rename")
        self.btn_fix.setToolTip("Writes the new times into these subtitles. One Undo puts all the old ones back.")
        self.btn_fix.clicked.connect(self._fix)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_open)
        row.addStretch()
        row.addWidget(self.btn_fix)
        row.addWidget(self.btn_close)
        L.addLayout(row)
        for b in (self.btn_open, self.btn_fix, self.btn_close):
            b.setAutoDefault(False)

        self.rows = []                       # [video, subtitle path or None, what was found, Timing, SubtitleFile]
        todo = []
        for video in videos:
            subtitles = [s for s in subtitles_of(video) if s.suffix.lower() in TIMED_EXT]
            todo.append((video, subtitles))
            for s in subtitles or [None]:
                self.rows.append([Path(video), s, "" if s else "none", None, None])
        self.total = sum(1 for _, subs in todo if subs)
        self.table.setRowCount(len(self.rows))
        for i, (video, subtitle, *_rest) in enumerate(self.rows):
            for col, text in enumerate((video.name, subtitle.name if subtitle else "", "" if subtitle else
                                        "No subtitles")):
                self.table.setItem(i, col, QTableWidgetItem(text))
        self.progress.setRange(0, max(1, self.total * 100))
        self.checker = SubtitleChecker(todo, self, words)
        self.checker.listening.connect(self._listening)
        self.checker.comparing.connect(self._comparing)
        self.checker.tested.connect(self._tested)
        self.checker.finished.connect(self._update)
        self._update()
        self.checker.start()

    def _say(self, row, text, mood=""):
        item = self.table.item(row, 2)
        item.setText(text)
        if mood and self.colors:
            item.setForeground(QColor(self.colors[f"row_{mood}_fg"]))

    def _listening(self, video, percent):
        for i, (v, subtitle, found, *_rest) in enumerate(self.rows):
            if v == video and subtitle and not found:
                self._say(i, "Listening…" + (f" {percent}%" if percent > 0 else ""))
        self.progress.setValue((self.total - len(self.checker.todo)) * 100 + max(0, percent))
        self._update()

    def _comparing(self, video):
        for i, (v, subtitle, found, *_rest) in enumerate(self.rows):
            if v == video and subtitle and not found:
                self._say(i, "Comparing the words…")

    def _tested(self, video, subtitle, timing, problem, words=None):
        path = getattr(subtitle, "path", subtitle)
        i = next(i for i, r in enumerate(self.rows) if r[0] == video and r[1] == path)
        if problem:
            found, text, mood = "problem", problem, "error"
        elif words is not None and words.verdict == "wrong":
            found, text, mood = "wrong", "Belongs to something else: other words are spoken", "error"
        elif timing is None:
            found, text, mood = "unsure", "Too little talking to tell", ""
        elif not timing.sure:
            found, text, mood = "unsure", "Can't tell. They may belong to another version or another video.", "low"
        elif timing.fits(subtitle.cues):
            found, text, mood = "fits", "Fits" + (", and the words match" if words is not None and
                                                  words.verdict == "fits" else ""), "ok"
        else:
            found, text, mood = "off", what_is_off(timing, subtitle.cues), "low"
        self.rows[i][2:] = [found, timing, subtitle]
        self._say(i, text, mood)
        self._update()

    def _update(self):
        def count(*what):
            return sum(1 for r in self.rows if r[2] in what)
        left, off = len(self.checker.todo), count("off")
        parts = [f"{n} {text}" for n, text in ((count("fits"), "fit"), (off, "don't fit"), (count("fixed"), "fixed"),
                                               (count("wrong"), "for something else"),
                                               (count("unsure", "problem"), "to watch yourself"),
                                               (count("none"), "without subtitles")) if n]
        self.note.setText((f"Testing video {self.total - left + 1} of {self.total}.  " if left else
                           "Done.  " if self.total else "None of these videos has subtitles next to it.  ")
                          + "  ·  ".join(parts))
        self.btn_fix.setText(f"Fix {off} Subtitle{'s' if off != 1 else ''}" if off else "Fix")
        self.btn_fix.setEnabled(off > 0)
        self.btn_open.setEnabled(self.open_one is not None and self.table.currentRow() >= 0)
        self.progress.setVisible(left > 0)

    def _fix(self):
        """All the ones that are off, in one undo step."""
        rows = [r for r in self.rows if r[2] == "off"]
        failed = dict(self.renamer.save_subtitles([(r[1], r[4].retimed(r[3].shift, r[3].speed, r[3].parts)) for r in rows]))
        for i, r in enumerate(self.rows):
            if r[2] == "off":
                if r[1] in failed:
                    self._say(i, f"Couldn't be saved: {failed[r[1]]}", "error")
                    r[2] = "problem"
                else:
                    self._say(i, (f"Fixed: {len(r[3].parts)} parts moved" if r[3].parts else
                                  f"Fixed: moved {moved(r[3].shift)}")
                              + ("" if r[3].speed == 1.0 else ", with another speed"), "ok")
                    r[2] = "fixed"
        self._update()

    def _open(self, row):
        if self.open_one is None or not 0 <= row < len(self.rows):
            return
        video, subtitle = self.rows[row][:2]
        changed = self.open_one(video, subtitle)
        for i, r in enumerate(self.rows):
            if r[0] == video and r[1] in changed:
                r[2] = "fixed"
                self._say(i, "Changed by you", "ok")
        self._update()

    def reject(self):
        self.checker.stop()
        super().reject()

    def closeEvent(self, event):
        self.reject()
        super().closeEvent(event)
