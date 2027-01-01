"""Writes down what is said in short pieces of sound, on this computer: Whisper
(OpenAI, MIT license), run by whisper.cpp (MIT license) through pywhispercpp.
Nothing is sent anywhere. No Qt in here; what the words are good for is in
spoken.py."""
import ctypes
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path

log = logging.getLogger("PathRenamer")

MODEL = "ggml-base-q5_1.bin"             # knows about 100 languages
MODEL_SHA256 = "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"
RATE = 16000                             # samples a second, one channel


def model_path():
    """The model's file, or None: next to the program, inside it, or in src/model."""
    here = Path(__file__).resolve().parent
    places = [Path(getattr(sys, "_MEIPASS", here)) / "model", here / "model"]
    if getattr(sys, "frozen", False):
        places.insert(0, Path(sys.executable).resolve().parent / "model")
    if os.environ.get("PATHRENAMER_MODEL"):
        places.insert(0, Path(os.environ["PATHRENAMER_MODEL"]))
    return next((p / MODEL for p in places if (p / MODEL).is_file()), None)


def processor_can():
    """The engine is built for AVX2, which PCs have since about 2013; on others it would crash."""
    if sys.platform == "win32":
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))      # PF_AVX2_INSTRUCTIONS_AVAILABLE
    try:
        cpu = Path("/proc/cpuinfo").read_text(errors="replace")
    except OSError:
        return True
    return "avx2" in cpu or "flags" not in cpu                                 # (ARM has no such flags)


def available():
    """Can this copy on this computer write down what is said?"""
    if model_path() is None or not processor_can():
        return False
    try:
        import _pywhispercpp                                                   # noqa: F401
    except ImportError as e:
        log.warning(f"Whisper can't be used: {e!r}")
        return False
    return True


class Transcriber:
    """The model in memory. Use it in one thread at a time, and close it."""

    def __init__(self, path=None, threads=None):
        import _pywhispercpp as engine
        self._engine = engine
        path = path or model_path()
        if path is None:
            raise FileNotFoundError("Whisper's model is missing.")
        self._lock = threading.Lock()
        self._ctx = engine.whisper_init_from_file_with_params(str(path), engine.whisper_context_default_params())
        if not self._ctx:
            raise OSError("Whisper's model can't be read.")
        # One core stays free, so the window and the video keep running smoothly
        self.threads = threads or max(1, min(8, (os.cpu_count() or 2) - 1))

    def _params(self, language):
        e = self._engine
        p = e.whisper_full_default_params(e.whisper_sampling_strategy.WHISPER_SAMPLING_GREEDY)
        for name, value in dict(n_threads=self.threads, language=language, no_context=True, token_timestamps=True,
                                max_len=1, split_on_word=True, print_progress=False, print_realtime=False,
                                print_timestamps=False, print_special=False).items():
            setattr(p, name, value)
        return p

    def words(self, sound, language="en"):
        """[(word, second)] in up to 30 seconds of sound (numpy float32, 16 kHz, one channel)."""
        e = self._engine
        with self._lock:
            e.whisper_full(self._ctx, self._params(language), sound, len(sound))
            out = []
            for i in range(e.whisper_full_n_segments(self._ctx)):
                text = e.whisper_full_get_segment_text(self._ctx, i).decode("utf-8", "replace").strip()
                if text:
                    out.append((text, e.whisper_full_get_segment_t0(self._ctx, i) / 100))
            return out

    def language(self, sound):
        """The language that is spoken, like "en". (Not whisper_lang_auto_detect: that
        one doesn't let go of Python, and the window would stand still.)"""
        e = self._engine
        with self._lock:
            params = self._params("auto")
            params.detect_language = True              # only that, no words
            e.whisper_full(self._ctx, params, sound, len(sound))
            return e.whisper_lang_str(e.whisper_full_lang_id(self._ctx))

    def close(self):
        with self._lock:
            if self._ctx:
                self._engine.whisper_free(self._ctx)
                self._ctx = None


class Sound:
    """The sound of a film, kept in a temporary file until it is closed: small enough to have all of it."""

    def __init__(self):
        self._file = tempfile.TemporaryFile(prefix="PathRenamer-")
        self._rest = b""
        self._samples = 0

    def feed(self, sound: bytes):
        """The next piece: 48 kHz, one channel, 16 bits (subtiming.SOUND_RATE)."""
        import numpy as np
        sound = self._rest + sound
        whole = len(sound) - len(sound) % 6
        self._rest = sound[whole:]
        # A third of the samples: the mean of three keeps higher tones from turning into noise
        small = np.frombuffer(sound[:whole], np.int16).reshape(-1, 3).mean(1).astype(np.int16)
        self._file.write(small.tobytes())
        self._samples += len(small)

    @property
    def seconds(self):
        return self._samples / RATE

    def piece(self, start, seconds=30.0):
        """That part of it, as Transcriber.words wants it."""
        import numpy as np
        self._file.seek(max(0, int(start * RATE)) * 2)
        return np.frombuffer(self._file.read(int(seconds * RATE) * 2), np.int16).astype(np.float32) / 32768

    def close(self):
        self._file.close()
