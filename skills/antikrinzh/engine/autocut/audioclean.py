"""Clean voice for every output (MP4 render, studio, CapCut).

Phone audio is usually quiet (-20..-28 LUFS) and may have a mouth smack before a sentence.
clean() makes a copy of a talking clip with:
  highpass 70 Hz (rumble) -> mouth smacks/clicks in pauses ducked (always, see smacks()) ->
  noise reduction ONLY when the person asked (denoise="light" | "strong") -> gain to -14 LUFS
  (Reels/TikTok level) without squashing: if the voice is very peaky, a gentle 3:1 compressor
  takes the tops off first, the limiter never works harder than ~3 dB -> ceiling -1.5 dBFS.
Video is stream-copied, so it is fast and lossless; the copy is cached next to the job.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .media import FFMPEG

TARGET_LUFS = -14.0
CEILING_DB = -1.5      # limiter ceiling (leaves room for AAC / Instagram transcode)
MAX_LIMIT_DB = 3.0     # the limiter may shave at most this much off the peaks
VERSION = 2            # bump when the processing changes: cached copies are rebuilt

SR = 16000
HOP = 80               # 5 ms frames for smack detection


def _levels(path: str) -> tuple[float, float]:
    """(speech level, noise floor) in dBFS from 50 ms frames: loud 95th vs quiet 3rd percentile."""
    import numpy as np
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-af", "highpass=f=80",
                          "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = len(x) // 800
    if n < 10:
        return -20.0, -80.0
    rms = 20 * np.log10(np.sqrt((x[: n * 800].reshape(n, 800) ** 2).mean(1) + 1e-12))
    return float(np.percentile(rms, 95)), float(np.percentile(rms, 3))


def denoise(path: str, mode: str = "off") -> str:
    """Voice as recorded unless the person asks: every denoiser dulls consonants and 'air'.
    light («убери шум»): mild FFT denoise tuned to the recording's own noise floor.
    strong («сильно шумит»): deeper, for fans, street, air conditioning. Never a gate (it chops breaths)."""
    if mode not in ("light", "strong"):
        return "highpass=f=70"
    _, floor = _levels(path)
    nf = max(-70, min(-30, round(floor)))
    nr = 8 if mode == "light" else 18
    return f"highpass=f=70,afftdn=nr={nr}:nf={nf}:tn=1"


def smacks(path: str) -> list[tuple[float, float]]:
    """Mouth smacks, tongue clicks, lip pops between words (source seconds, padded for ducking).

    A smack is a short (<= 40 ms) broadband burst in a pause: quiet on both sides, no voice
    within 150 ms before it (so the release of a word-final «т», «к», «п», which comes 50-120 ms
    after the vowel, is never touched) and none within 80 ms after it. Voice = >= 60 ms of sound
    near speech level; breaths are longer than 40 ms and stay. Spectral flatness tells a click
    (noise-like) from the start of a soft voiced syllable (harmonic)."""
    import numpy as np
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR),
                          "-af", "highpass=f=300", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    n = len(x) // HOP
    if n < 100:
        return []
    fr = x[: n * HOP].reshape(n, HOP)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
    floor, loud = float(np.percentile(db, 10)), float(np.percentile(db, 95))
    if loud - floor < 20:  # noisy recording: a smack is buried in the noise anyway, don't guess
        return []

    up = db > loud - 25
    voiced = np.zeros(n, bool)
    i = 0
    while i < n:
        if up[i]:
            j = i
            while j < n and up[j]:
                j += 1
            if j - i >= 12:  # >= 60 ms: a word
                voiced[i:j] = True
            i = j
        else:
            i += 1
    vidx = np.flatnonzero(voiced)

    quiet = db < floor + 8
    burst = db > floor + 12
    out = []
    i = 0
    while i < n:
        if not burst[i] or voiced[i]:
            i += 1
            continue
        j = i
        while j < n and burst[j] and not voiced[j]:
            j += 1
        a, b = i, j
        i = j
        if b - a > 8:  # longer than 40 ms: a breath or a sound, not a click
            continue
        k = np.searchsorted(vidx, a)
        prev_v = vidx[k - 1] if k > 0 else -10 ** 9
        next_v = vidx[k] if k < len(vidx) else 10 ** 9
        if a - prev_v < 30 or next_v - b < 16:  # 150 ms after a word / 80 ms before the next one
            continue
        left, right = quiet[max(0, a - 16):a], quiet[b:b + 16]
        if len(left) < 8 or len(right) < 8 or left.mean() < 0.8 or right.mean() < 0.8:
            continue
        seg = x[a * HOP:b * HOP]
        sp = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) + 1e-9
        if np.exp(np.log(sp).mean()) / sp.mean() < 0.25:  # harmonic = voice, leave it
            continue
        r = (round(max(0.0, a * HOP / SR - 0.01), 3), round(b * HOP / SR + 0.015, 3))
        if out and r[0] <= out[-1][1]:  # a double click: one range
            out[-1] = (out[-1][0], r[1])
        else:
            out.append(r)
    return out


def _measure(path: str, af: str) -> tuple[float | None, float]:
    """(integrated LUFS, true peak dBTP) of path's audio after af."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", path, "-vn", "-af",
                        f"{af},loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    try:
        d = json.loads(m.group(0)) if m else {}
        i, tp = float(d["input_i"]), float(d["input_tp"])
    except (ValueError, KeyError, TypeError):
        return None, 0.0
    return (i if i > -70 else None), tp


def has_audio(path: str) -> bool:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True)
    return "Audio:" in r.stderr


def _dur(path: str) -> float:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _duck(ranges: list[tuple[float, float]]) -> str:
    if not ranges:
        return ""
    expr = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)
    # enable= is checked once per audio frame: 5 ms frames, or most of a smack slips through
    return f",asetnsamples=n=240:p=0,volume=0.03:enable='{expr}'"  # -30 dB, no hole in the room tone


def level_chain(path: str, pre: str) -> str:
    """Filters after `pre` that bring the voice to TARGET_LUFS without squashing it.
    Plain gain when the peaks allow it. A peaky voice (phone mic close to the mouth, loud «п»/«т»)
    first gets a gentle 3:1 compressor on its tops only, sized to the peak reduction it needs, so the
    limiter never shaves more than MAX_LIMIT_DB."""
    lufs, tp = _measure(path, pre)
    ceiling = f",alimiter=limit={10 ** (CEILING_DB / 20):.3f}:attack=3:release=80:level=disabled"
    if lufs is None:
        return ceiling
    comp = ""
    need = (TARGET_LUFS - lufs) - (CEILING_DB - tp + MAX_LIMIT_DB)  # dB the peaks are too high
    if need > 0.5:
        thr_db = max(tp - 1.5 * need - 2, lufs + 5)  # never compress the body of the speech
        c = (f",acompressor=threshold={10 ** (thr_db / 20):.5f}:ratio=3:attack=2:release=150"
             f":knee=4:makeup=1")
        lufs2, tp2 = _measure(path, pre + c)
        if lufs2 is not None:
            comp, lufs, tp = c, lufs2, tp2
    gain = max(-12.0, min(20.0, TARGET_LUFS - lufs, CEILING_DB - tp + MAX_LIMIT_DB))
    return f"{comp},volume={gain:.2f}dB{ceiling}"


def clean(src: str | Path, cache_dir: str | Path, suffix: str = " (чистый звук)", voice: str | None = None,
          denoise: str = "off") -> str:
    """Return the path of a copy of src with its voice brought to -14 LUFS (made once, reused while
    src and the settings are unchanged). voice = the same recording's audio processed elsewhere
    (Adobe Podcast Enhance, same length): it replaces the camera audio, so the montage stays frame-exact.
    denoise: "off" (default) | "light" | "strong" — only when the person asked."""
    src = Path(src)
    if not src.exists() or src.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".heic"} or not has_audio(str(src)):
        return str(src)
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    mode = denoise if denoise in ("light", "strong") else "off"
    label = {"off": "", "light": ", шумодав", "strong": ", сильный шумодав"}[mode]
    tag = f"{suffix[:-1]}{label}){'' if not voice else ' + ' + Path(voice).stem}"
    dst = cache / f"{src.stem}{tag}.mov"  # PCM inside: no second lossy encode before the final one
    meta = cache / ".clean" / f"{dst.stem}.json"  # hidden: the CapCut assets folder stays tidy
    settings = {"v": VERSION, "denoise": mode, "voice": str(voice or "")}
    newest = max(src.stat().st_mtime, Path(voice).stat().st_mtime if voice else 0)
    if (dst.exists() and dst.stat().st_mtime >= newest and dst.stat().st_size > 0 and meta.exists()
            and json.loads(meta.read_text() or "{}") == settings):
        return str(dst)
    asrc = str(voice) if voice else str(src)
    if voice and abs(_dur(asrc) - _dur(str(src))) > 0.3:
        raise RuntimeError(f"voice file {Path(voice).name} is {_dur(asrc):.1f} s, the video {_dur(str(src)):.1f} s: "
                           "it must be the same recording, processed whole (same length)")
    if voice:  # an enhanced voice is never processed again, only levelled
        pre = "highpass=f=70"
    else:
        pre = "highpass=f=70" + _duck(smacks(asrc)) + denoise_tail(str(src), mode)
    af = f"{pre}{level_chain(asrc, pre)},aresample=48000"
    tmp = dst.with_suffix(".part.mov")
    cmd = [FFMPEG, "-v", "error", "-y", "-i", str(src)] + (["-i", asrc] if voice else []) + [
        "-map", "0:v:0?", "-map", "1:a:0" if voice else "0:a:0", "-c:v", "copy", "-af", af,
        "-c:a", "pcm_s16le", "-ar", "48000", str(tmp)]
    subprocess.run(cmd, check=True)
    tmp.replace(dst)
    meta.parent.mkdir(exist_ok=True)
    meta.write_text(json.dumps(settings))
    return str(dst)


def denoise_tail(path: str, mode: str) -> str:
    """The denoise filters without the leading highpass (it is already in the chain)."""
    f = denoise(path, mode)
    return f[len("highpass=f=70"):]
