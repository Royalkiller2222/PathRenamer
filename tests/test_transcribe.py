"""Whisper itself, and the sound that is kept for it.

talk.wav: nine seconds of Tears of Steel, (CC) Blender Foundation, mango.blender.org"""
import wave
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
import transcribe                                  # noqa: E402
from spoken import said                            # noqa: E402

TALK = Path(__file__).parent / "data" / "media" / "talk.wav"


def talk():
    with wave.open(str(TALK)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def test_it_writes_down_what_is_said(real_whisper):
    sound = talk().astype(np.float32) / 32768
    assert real_whisper.language(sound) == "en"
    words = said(real_whisper.words(sound, "en"))
    text = [w for w, _ in words]
    assert {"follow", "passions", "robotics"} <= set(text)
    times = [t for _, t in words]
    assert times == sorted(times) and 0 <= times[0] and times[-1] < 9.5
    assert 3 < times[text.index("robotics")] < 7


def test_silence_is_no_problem_and_closing_twice_neither(real_whisper):
    assert said(real_whisper.words(np.zeros(30 * transcribe.RATE, np.float32), "en")) in ([], [("you", 0.0)])
    real_whisper.close()
    real_whisper.close()


def test_the_sound_is_kept_as_it_was():
    high = np.repeat(talk(), 3).tobytes()          # 48 kHz
    sound = transcribe.Sound()
    for i in range(0, len(high), 9999):            # pieces that end in the middle of a number
        sound.feed(high[i:i + 9999])
    assert sound.seconds == pytest.approx(9, abs=.01)
    piece = sound.piece(2, 3)
    assert len(piece) == 3 * transcribe.RATE and piece.dtype == np.float32
    assert np.array_equal(np.round(piece * 32768).astype(np.int16), talk()[2 * transcribe.RATE:5 * transcribe.RATE])
    assert len(sound.piece(8.5)) == pytest.approx(.5 * transcribe.RATE, abs=2)
    sound.close()


def test_old_processors_are_left_alone(monkeypatch, tmp_path):
    (tmp_path / transcribe.MODEL).write_bytes(b"x")
    monkeypatch.undo()                             # (the real available())
    monkeypatch.setenv("PATHRENAMER_MODEL", str(tmp_path))
    monkeypatch.setattr(transcribe, "processor_can", lambda: False)
    assert transcribe.model_path() == tmp_path / transcribe.MODEL and not transcribe.available()
