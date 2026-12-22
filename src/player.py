"""The Fix Subtitle Timing window: plays a video with its subtitles, finds
their timing from the sound, and lets you move them yourself.

Uses Qt's own video player, which comes with everything needed to play and
read the usual formats. The timing itself is worked out in subtiming.py.
"""
import bisect
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtCore import Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtMultimedia import QAudioDecoder, QAudioFormat, QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                             QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QStyle, QVBoxLayout)

from subtiming import (FILM, PAL, SOUND_RATE, SPEEDS, TIMED_EXT, SpeechFinder, SubtitleFile, TimingError,
                       find_timing)

SPEED_NAMES = {
    1.0: "Normal",
    PAL / FILM: "Slower: made for 25 fps, video is 23.976",
    FILM / PAL: "Faster: made for 23.976 fps, video is 25",
    PAL / 24: "Slower: made for 25 fps, video is 24",
    24 / PAL: "Faster: made for 24 fps, video is 25",
    24 / FILM: "Slower: made for 24 fps, video is 23.976",
    FILM / 24: "Faster: made for 23.976 fps, video is 24",
}
LEAD = 1.0                   # seconds before a line where Next Line starts playing
ALREADY = 0.25               # seconds; closer than this can't be heard, so nothing is moved
NEAR = 10                    # the slider's reach in seconds, until a bigger move is needed


def clock(ms):
    s = max(0, int(ms)) // 1000
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def moved(shift):
    """"2.30 seconds later" for people."""
    if abs(shift) < 0.005:
        return "not moved"
    return f"{abs(shift):.2f} seconds {'later' if shift > 0 else 'earlier'}"


class SoundReader(QThread):
    """Reads a video's sound as fast as the disk allows and marks where people talk."""
    progress = pyqtSignal(float)         # seconds of sound read so far
    done = pyqtSignal(bytes, str)        # SpeechFinder.speech, or an error

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = Path(path)

    def run(self):
        try:
            finder = SpeechFinder()
        except ImportError:
            self.done.emit(b"", "This copy of PathRenamer can't listen to videos (webrtcvad is missing).")
            return
        problem = []
        decoder = QAudioDecoder()
        # Not a lower rate: Qt then gets stuck on TrueHD sound
        want = QAudioFormat()
        want.setSampleRate(SOUND_RATE)
        want.setChannelCount(1)
        want.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        decoder.setAudioFormat(want)
        told = [0]

        def read():
            try:
                while decoder.bufferAvailable():
                    if self.isInterruptionRequested():
                        self.exit()
                        return
                    piece = decoder.read()
                    finder.feed(piece.constData().asstring(piece.byteCount()))
                if len(finder.speech) - told[0] > 1000:          # every 10 seconds of sound
                    told[0] = len(finder.speech)
                    self.progress.emit(told[0] / 100)
            except Exception as e:                               # (would stay silent in a thread)
                problem.append(str(e) or type(e).__name__)
                self.exit()

        def failed(_error):
            problem.append(decoder.errorString() or "unknown error")
            self.exit()

        # Cancel must also work while no sound arrives (a slow network drive)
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
        if not finder.speech:
            self.done.emit(b"", "No sound could be read from this video"
                                + (f" ({problem[0]})." if problem else "."))
        else:
            self.done.emit(bytes(finder.speech), "")


class SeekSlider(QSlider):
    """A slider that jumps to where it is clicked."""

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                                   round(event.position().x()), max(1, self.width()))
            self.setValue(value)
            self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class TimingDialog(QDialog):
    def __init__(self, video, renamer, subtitles, first=None, parent=None):
        """subtitles: the video's subtitle files; first: the one to start with."""
        super().__init__(parent)
        self.video, self.renamer = Path(video), renamer
        self.subtitle = None                 # SubtitleFile
        self.shift, self.speed = 0.0, 1.0
        self.saved = []                      # subtitles given a new timing
        self._speech = None                  # of this video, once it was read
        self._reader = None
        self._starts = []
        self._loading = False
        self._started = False
        self.setWindowTitle(f"Fix Subtitle Timing — {self.video.name}")
        room = self.screen().availableSize()
        self.resize(min(960, room.width() - 40), min(760, room.height() - 60))
        self._build()

        self.player = QMediaPlayer(self)
        self.sound = QAudioOutput(self)
        self.sound.setVolume(self.volume.value() / 100)
        self.player.setAudioOutput(self.sound)
        self.player.setVideoOutput(self.picture)
        self.player.durationChanged.connect(lambda ms: self.seek.setRange(0, ms))
        self.player.positionChanged.connect(self._show_position)
        self.player.playbackStateChanged.connect(self._show_state)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.errorOccurred.connect(
            lambda _e, text: self._say(f"This video can't be played here ({text}). Fix Automatically may still work."))
        self._ticks = QTimer(self)           # subtitles follow the video more closely than positionChanged
        self._ticks.setInterval(40)
        self._ticks.timeout.connect(self._show_line)

        for path in subtitles:
            if path.suffix.lower() in TIMED_EXT:
                self.files.addItem(path.name, path)
        if first is not None:
            self._add_file(first)
        self.files.activated.connect(self._file_chosen)
        self._load(self.files.currentData())
        self.player.setSource(QUrl.fromLocalFile(str(self.video)))

    # ── window ───────────────────────────────────────────────────────
    def _build(self):
        L = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Subtitle:"))
        self.files = QComboBox()
        self.files.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self.files, 1)
        other = QPushButton("Choose Another…")
        other.clicked.connect(self._choose_file)
        row.addWidget(other)
        L.addLayout(row)

        self.picture = QVideoWidget()
        self.picture.setMinimumSize(480, 270)
        L.addWidget(self.picture, 1)
        self.line = QLabel()                 # under the picture, so it never hides anything
        self.line.setObjectName("subtitle_line")
        self.line.setTextFormat(Qt.TextFormat.PlainText)
        self.line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.line.setWordWrap(True)
        self.line.setFixedHeight(76)
        self.line.setStyleSheet("background:#000;color:#fff;font-size:20px;font-weight:bold;padding:4px 24px")
        L.addWidget(self.line)

        row = QHBoxLayout()
        self.btn_play = QPushButton("▶  Play")
        self.btn_play.setToolTip("Play or pause (Space)")
        self.btn_play.clicked.connect(self._play_pause)
        self.btn_before = QPushButton("Previous Line")
        self.btn_before.clicked.connect(lambda: self._jump(-1))
        self.btn_next = QPushButton("Next Line")
        self.btn_next.setToolTip("Jump to just before the next subtitle and play it")
        self.btn_next.clicked.connect(lambda: self._jump(1))
        for b in (self.btn_play, self.btn_before, self.btn_next):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.seek = SeekSlider(Qt.Orientation.Horizontal)
        self.seek.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek.sliderMoved.connect(lambda ms: self.player.setPosition(ms))
        row.addWidget(self.seek, 1)
        self.time = QLabel("0:00:00 / 0:00:00")
        row.addWidget(self.time)
        row.addWidget(QLabel("Volume"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(80)
        self.volume.valueChanged.connect(lambda v: self.sound.setVolume(v / 100))
        row.addWidget(self.volume)
        L.addLayout(row)

        grid = QGridLayout()
        self.btn_auto = QPushButton("Fix Automatically")
        self.btn_auto.setObjectName("btn_preview")
        self.btn_auto.setToolTip("Listens for where people talk in the whole video and lines the subtitles up with it")
        self.btn_auto.clicked.connect(self._auto)
        grid.addWidget(self.btn_auto, 0, 0)
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(36)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        keep = self.progress.sizePolicy()
        keep.setRetainSizeWhenHidden(True)   # nothing jumps when it comes and goes
        self.progress.setSizePolicy(keep)
        self.progress.hide()
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addWidget(self.note)
        column.addWidget(self.progress)
        grid.addLayout(column, 0, 1, 1, 2)
        grid.addWidget(QLabel("Move the subtitles"), 1, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Earlier"))
        self.slider = QSlider(Qt.Orientation.Horizontal)        # hundredths of a second
        self.slider.setRange(-NEAR * 100, NEAR * 100)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(50)
        self.slider.valueChanged.connect(lambda v: self._set(v / 100, self.speed, "slider"))
        row.addWidget(self.slider, 1)
        row.addWidget(QLabel("Later"))
        grid.addLayout(row, 1, 1)
        self.exact = QDoubleSpinBox()
        self.exact.setRange(-3600, 3600)
        self.exact.setSingleStep(0.1)
        self.exact.setSuffix(" s")
        self.exact.setToolTip("Seconds: above zero shows the subtitles later, below zero earlier")
        self.exact.valueChanged.connect(lambda v: self._set(v, self.speed, "exact"))
        grid.addWidget(self.exact, 1, 2)
        grid.addWidget(QLabel("Speed"), 2, 0)
        self.speeds = QComboBox()
        for speed in SPEEDS:
            self.speeds.addItem(SPEED_NAMES[speed], speed)
        self.speeds.setToolTip("For subtitles that fit at the start but are further off the longer the video plays")
        self.speeds.activated.connect(lambda: self._set(self.shift, self.speeds.currentData(), "speeds"))
        grid.addWidget(self.speeds, 2, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        L.addLayout(grid)

        row = QHBoxLayout()
        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setToolTip("Back to the timing in the file")
        self.btn_reset.clicked.connect(self._reset)
        row.addWidget(self.btn_reset)
        row.addStretch()
        self.btn_save = QPushButton("Save New Timing")
        self.btn_save.setObjectName("btn_rename")
        self.btn_save.setToolTip("Writes the new times into the subtitle file. Undo (Ctrl+Z in the main window) puts "
                                 "the old ones back.")
        self.btn_save.clicked.connect(self._save)
        row.addWidget(self.btn_save)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        L.addLayout(row)
        for b in (other, self.btn_auto, self.btn_reset, self.btn_save, close):
            b.setAutoDefault(False)          # Enter in the seconds box must not press a button
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, activated=self._play_pause)

    def _say(self, text):
        self.note.setText(text)

    # ── the subtitle file ────────────────────────────────────────────
    def _add_file(self, path):
        path = Path(path)
        i = next((i for i in range(self.files.count()) if self.files.itemData(i) == path), -1)
        if i < 0:
            self.files.addItem(path.name, path)
            i = self.files.count() - 1
        self.files.setCurrentIndex(i)

    def _choose_file(self):
        kinds = " ".join(f"*{e}" for e in sorted(TIMED_EXT))
        name, _ = QFileDialog.getOpenFileName(self, "Choose a Subtitle", str(self.video.parent), f"Subtitles ({kinds})")
        if name and self._may_leave():
            self._add_file(name)
            self._load(Path(name))

    def _file_chosen(self):
        path = self.files.currentData()
        if self.subtitle is not None and path == self.subtitle.path:
            return
        if self._may_leave():
            self._load(path)
        else:
            self._add_file(self.subtitle.path)               # stay with this one

    def _load(self, path):
        self.subtitle = None
        if path is None:
            self._say("No subtitle was found with this video. Click Choose Another… to pick one.")
        else:
            try:
                self.subtitle = SubtitleFile(path)
                self._say("Play a few lines. If they don't fit, click Fix Automatically or move them yourself.")
            except (OSError, TimingError) as e:
                self._say(str(e))
        self._starts = [c.start for c in self.subtitle.cues] if self.subtitle else []
        self._set(0.0, 1.0)

    # ── timing ───────────────────────────────────────────────────────
    def _changed(self):
        return self.subtitle is not None and (abs(self.shift) >= 0.005 or self.speed != 1.0)

    def _set(self, shift, speed, source=None):
        """Use this timing, and show it in every control but the one that was used."""
        if self._loading:
            return
        self._loading = True
        self.shift, self.speed = round(shift, 2), speed
        if source != "slider":
            reach = NEAR if abs(self.shift) <= NEAR else int(abs(self.shift)) + NEAR
            self.slider.setRange(-reach * 100, reach * 100)
            self.slider.setValue(round(self.shift * 100))
        if source != "exact":
            self.exact.setValue(self.shift)
        self.speeds.setCurrentIndex(SPEEDS.index(self.speed))
        self._loading = False
        self._update_buttons()
        self._show_line()

    def _update_buttons(self):
        have, reading = self.subtitle is not None, self._reader is not None
        for w in (self.btn_before, self.btn_next, self.slider, self.exact, self.speeds):
            w.setEnabled(have)
        self.btn_auto.setEnabled(have or reading)
        self.btn_auto.setMinimumWidth(self.btn_auto.width() if reading else 0)
        self.btn_auto.setText("Cancel" if reading else "Fix Automatically")
        self.btn_reset.setEnabled(self._changed())
        self.btn_save.setEnabled(self._changed() and not reading)
        self.progress.setVisible(reading)

    def _reset(self):
        self._set(0.0, 1.0)
        self._say("Back to the timing in the file.")

    def _auto(self):
        if self._reader is not None:
            self._stop_reading()
            self._say("Cancelled.")
            self._update_buttons()
        elif self._speech is not None:
            self._fit()
        else:
            self.progress.setRange(0, max(0, self.player.duration() // 1000))
            self.progress.setValue(0)
            self._say("Listening to the video…")
            self._reader = SoundReader(self.video, self)
            self._reader.progress.connect(self._listening)
            self._reader.done.connect(self._heard)
            self._reader.start()
            self._update_buttons()

    def _stop_reading(self):
        reader, self._reader = self._reader, None
        if reader is not None:
            reader.requestInterruption()
            reader.wait()

    def _listening(self, seconds):
        if self.sender() is self._reader:
            self.progress.setValue(int(seconds))
            if self.progress.maximum() > 0:
                self._say(f"Listening to the video… {min(99, int(seconds) * 100 // self.progress.maximum())}%")

    def _heard(self, speech, error):
        if self.sender() is not self._reader:
            return                               # cancelled just before it was done
        self._reader.wait()
        self._reader = None
        if error:
            self._say(error)
        else:
            self._speech = speech
            self._fit()
        self._update_buttons()

    def _fit(self):
        if self.subtitle is None:                # another file was chosen meanwhile
            return
        timing = find_timing(self._speech, self.subtitle.cues)
        if timing is None:
            self._say("There is too little talking to go by. Move the subtitles yourself with the slider.")
        elif not timing.sure:
            self._say("No clear match between the talking in this video and these subtitles, so nothing was moved. "
                      "They may belong to another version or another video. You can still move them yourself.")
        elif timing.speed == 1.0 and abs(timing.shift) < ALREADY:
            self._set(0.0, 1.0)
            self._say("The timing in the file already fits. Nothing was moved.")
        else:
            self._set(timing.shift, timing.speed)
            how = moved(self.shift)
            if self.speed != 1.0:
                how += f", running {'slower' if self.speed > 1 else 'faster'}"
            self._say(f"Found it: {how}. Play a few lines at the start and near the end, then save.")

    # ── playing ──────────────────────────────────────────────────────
    def _play_pause(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _media_status(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia and not self._started:
            self._started = True             # show a picture near the first line
            self.player.pause()
            if self.subtitle is not None:
                self._go(self.subtitle.cues[0].start)
            if self.player.hasVideo() is False:
                self._say("This video's picture can't be shown here, but its sound can be used.")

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
        text = self.text_at(self.player.position() / 1000)
        if text != self.line.text():
            self.line.setText(text)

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
            QMessageBox.warning(self, "Fix Subtitle Timing", f"The new timing could not be saved:\n{e}")
            return False
        self.saved.append(path)
        self._load(path)
        self._say("Saved. To get the old timing back, use Undo in the main window.")
        return True

    def _may_leave(self):
        """Ask about a timing that wasn't saved; False: stay here."""
        if not self._changed():
            return True
        B = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "Fix Subtitle Timing",
                                      f"Save the new timing of {self.subtitle.path.name}?",
                                      B.Save | B.Discard | B.Cancel, B.Save)
        return self._save() if answer == B.Save else answer == B.Discard

    def reject(self):                        # Esc, Close and the window's X
        if not self._may_leave():
            return
        self._stop_reading()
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
