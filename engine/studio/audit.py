"""Sound-sync checks before anything is delivered.

Sync is placed carefully upstream (sync.place, the per-block mic alignment in audio.mix_cameras), but a
client should never receive an out-of-sync file because one step went wrong. These checks measure the
result itself:

  mix(final, reference)   the finished soundtrack vs the main camera's own sound, on the master timeline.
                          Every ~minute a few seconds are cross-correlated; speech lines up to the sample when
                          the mix is right. Disagreement => the pipeline falls back to the main camera's sound.
  episode(mp4, timeline)  the delivered file: its sound vs the cut soundtrack it was made from, and the
                          video length vs the sound length. Disagreement => the job stops instead of delivering.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import scipy.signal as ss

from . import media

TOL = 0.045            # 45 ms: about where people start to notice lips and voice disagreeing


def _lags(x: np.ndarray, ref: np.ndarray, sr: int, every: float = 60.0, win: float = 8.0, search: float = 0.6) -> list[tuple[float, float]]:
    """(time, lag in seconds) wherever both tracks have clear speech to compare; positive = x is late."""
    out = []
    n = min(len(x), len(ref)); W = int(win * sr); S = int(search * sr)
    for t in np.arange(10.0, n / sr - win - search - 1, every):
        a = int(t * sr)
        seg = x[a:a + W]; r = ref[max(0, a - S):a + W + S]
        if len(seg) < W or len(r) < W + 2 * S or seg.std() < 1e-4 or r.std() < 1e-4:
            continue
        c = ss.correlate(r, seg, "valid", method="fft"); k = int(np.argmax(np.abs(c)))
        sharp = np.abs(c[k]) / (np.median(np.abs(c)) + 1e-9)
        if sharp > 10:
            out.append((float(t), (S - k) / sr))
    return out


def _judge(lags: list[tuple[float, float]], what: str, log) -> bool:
    if len(lags) < 3:
        log(f"sync check: {what} - not enough clear speech to measure, skipped"); return True
    off = [(t, l) for t, l in lags if abs(l) > TOL]
    worst = max(abs(l) for _, l in lags)
    if len(off) >= 2 or (off and len(off) / len(lags) > 0.1):
        where = ", ".join(f"{t/60:.1f} min ({l*1000:+.0f} ms)" for t, l in off[:4])
        log(f"sync check: {what} FAILED - {len(off)} of {len(lags)} points out of sync: {where}")
        return False
    log(f"sync check: {what} ok - {len(lags)} points, worst {worst*1000:.0f} ms")
    return True


def mix(final: Path, reference: Path, log=print) -> bool:
    """Is the finished soundtrack in sync with the main camera's own sound?"""
    srx, x = media.read_wav(Path(final))
    srr, r = media.read_wav(Path(reference))
    if x.ndim > 1:
        x = x.mean(1)
    if r.ndim > 1:
        r = r.mean(1)
    if srx != 16000:
        x = ss.resample_poly(x, 16000, srx)
    if srr != 16000:
        r = ss.resample_poly(r, 16000, srr)
    return _judge(_lags(x.astype(np.float32), r.astype(np.float32), 16000), "soundtrack vs main camera", log)


def episode(mp4: Path, timeline_wav: Path, fps: int, log=print) -> bool:
    """Is the delivered file's sound where it should be, and as long as its picture?"""
    info = media.probe(str(mp4))
    vd, ad = info["v_duration"], info.get("a_duration") or info["duration"]
    if abs(vd - ad) > 2.0 / fps:
        log(f"sync check: delivered file FAILED - picture {vd:.3f}s vs sound {ad:.3f}s"); return False
    tmp = Path(mp4).with_suffix(".check16.wav")
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)], check=True)
        _, x = media.read_wav(tmp)
        sr, r = media.read_wav(Path(timeline_wav))
        if r.ndim > 1:
            r = r.mean(1)
        if sr != 16000:
            r = ss.resample_poly(r, 16000, sr)
        return _judge(_lags(x.astype(np.float32), r.astype(np.float32), 16000, every=90.0), "delivered file", log)
    finally:
        tmp.unlink(missing_ok=True)
