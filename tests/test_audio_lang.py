# GRIN Reels — © 2026 Ernest Grin (GRIN studio). All rights reserved.
import subprocess
import wave

import numpy as np

from autocut.audioclean import denoise, smacks
from autocut.transcribe import pick_language

SR = 48000


class _Model:
    def __init__(self, probs):
        self.probs = probs

    def detect_language(self, audio):
        return self.probs[0][0], self.probs[0][1], self.probs


def test_language_only_supported():
    assert pick_language(_Model([("la", 0.28), ("nn", 0.17), ("ru", 0.17)]), None) == "ru"
    assert pick_language(_Model([("ro", 0.6), ("ru", 0.3)]), None) == "ro"
    assert pick_language(_Model([("ja", 0.9), ("ru", 0.01)]), None) == "ru"  # nothing plausible -> Russian


def _tone(sec, f=180.0):  # voiced, harmonic «speech»
    t = np.arange(int(sec * SR)) / SR
    return 0.3 * np.sin(2 * np.pi * f * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t)) / 1.5


def _write(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def _clip(tmp_path, smack_gap):
    """word 1 s | pause 1 s with a 20 ms smack `smack_gap` s before word 2 | word 1 s"""
    rng = np.random.default_rng(0)
    pause = np.zeros(SR)
    k = int(0.02 * SR)
    pos = len(pause) - int(smack_gap * SR)
    pause[pos:pos + k] += rng.normal(0, 1, k) * np.hanning(k) * 0.08
    x = np.concatenate([np.zeros(SR // 2), _tone(1), pause, _tone(1), np.zeros(SR // 2)])
    x += rng.normal(0, 1, len(x)) * 0.0015
    p = tmp_path / "v.wav"
    _write(p, x)
    return str(p), 1.5 + 1 - smack_gap


def test_smack_before_word_found(tmp_path):
    p, at = _clip(tmp_path, 0.15)
    hits = smacks(p)
    assert len(hits) == 1 and hits[0][0] <= at <= hits[0][1]


def test_burst_right_after_word_left_alone(tmp_path):
    """the release of a final «т»/«к» comes ~0.1 s after the vowel: never touched"""
    rng = np.random.default_rng(1)
    k = int(0.02 * SR)
    x = np.concatenate([np.zeros(SR // 2), _tone(1), np.zeros(int(0.08 * SR)),
                        rng.normal(0, 1, k) * np.hanning(k) * 0.08, np.zeros(SR), _tone(1), np.zeros(SR // 2)])
    p = tmp_path / "t.wav"
    _write(p, x + rng.normal(0, 1, len(x)) * 0.0015)
    assert smacks(str(p)) == []


def test_denoise_only_when_asked(tmp_path):
    p, _ = _clip(tmp_path, 0.3)
    assert denoise(p) == "highpass=f=70"
    assert "afftdn=nr=8" in denoise(p, "light") and "afftdn=nr=18" in denoise(p, "strong")
