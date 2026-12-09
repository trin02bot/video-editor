"""Sound diagnostics: for every source and the finished audio, measure level, clipping, hiss floor and
crackle (sample-to-sample jumps), so a complaint like "static" can be traced to its cause."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from . import media


def _fmt(path: str) -> str:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=codec_name,sample_rate,channels,bits_per_sample,bits_per_raw_sample,sample_fmt",
                        "-of", "json", str(path)], capture_output=True, text=True)
    s = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    return f"{s.get('codec_name')} {s.get('sample_rate')}Hz {s.get('channels')}ch {s.get('sample_fmt')} {s.get('bits_per_raw_sample') or s.get('bits_per_sample')}bit"


def count_clicks(x: np.ndarray, sr: int) -> int:
    """Impulsive clicks/pops: a sample spike in the >4 kHz band far above that band's level in the
    surrounding 20 ms. Loud "s"/"t" sounds raise their own surroundings, so they are not counted."""
    import scipy.signal as ss
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    e = ss.sosfilt(ss.butter(4, 4000, "hp", fs=sr, output="sos"), x).astype(np.float32)
    a = np.abs(e); local = np.sqrt(np.maximum(uniform_filter1d(e * e, int(0.02 * sr)), 0)) + 1e-5
    hit = (a > 10 * local) & (a > 0.02)
    peaks = hit & (a == maximum_filter1d(a, int(0.005 * sr)))     # one count per click
    return int(peaks.sum())


def stats(x: np.ndarray, sr: int) -> str:
    if x.ndim > 1:
        x = x.mean(1)
    x = x.astype(np.float32)
    H = sr // 20; n = len(x) // H
    fr = 20 * np.log10(np.sqrt((x[:n * H].reshape(n, H) ** 2).mean(1)) + 1e-9)
    clip = float((np.abs(x) >= 0.999).mean() * 100)
    clicks = count_clicks(x, sr)
    hf = np.fft.rfft(x[: min(len(x), sr * 60)])          # first minute: share of energy above 8 kHz (hiss)
    f = np.fft.rfftfreq(min(len(x), sr * 60), 1 / sr)
    hiss = 10 * np.log10((np.abs(hf[f > 8000]) ** 2).sum() / ((np.abs(hf) ** 2).sum() + 1e-12) + 1e-12)
    return (f"peak {20*np.log10(np.abs(x).max()+1e-9):.1f} dBFS, speech {np.percentile(fr, 90):.1f} dB, "
            f"hiss floor {np.percentile(fr, 10):.1f} dB (gap {np.percentile(fr, 90) - np.percentile(fr, 10):.0f} dB), "
            f"clipped {clip:.3f}%, clicks {clicks}, >8kHz share {hiss:.1f} dB")


def run(proj, log=print) -> None:
    a = proj.work_dir / "audio"; a.mkdir(parents=True, exist_ok=True)
    srcs = [(f"camera {c.id}", f) for c in proj.cameras for f in c.files[:1]] + [(f"recording {t.id}", f) for t in proj.audio_tracks for f in t.files]
    for i, (name, f) in enumerate(srcs):
        log(f"check {name} ({Path(f).name}): {_fmt(f)}")
        tmp = a / f"check_{i:02d}.wav"
        media.run(["ffmpeg", "-v", "error", "-y", "-i", str(f)] + media.amap(str(f)) + ["-t", "600", "-c:a", "pcm_f32le", "-ar", "48000", str(tmp)])
        sr, x = media.read_wav(tmp)
        if x.ndim > 1:
            for ch in range(x.shape[1]):
                log(f"  ch{ch + 1}: {stats(x[:, ch], sr)}")
        log(f"  mono: {stats(x, sr)}")
        tmp.unlink(missing_ok=True)
    for label, p in (("camera-mic/recording mix", a / "mixed48.wav"), ("final master", a / "master_final.wav"),
                     ("episode audio", proj.work_dir / "episode" / "audio.wav")):
        if p.exists():
            sr, x = media.read_wav(p)
            log(f"check {label}: {stats(x[: sr * 600], sr)}")
        else:
            log(f"check {label}: (not cached)")
