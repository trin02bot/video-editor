"""Line a camera up by its picture, for cameras whose sound can't be used (no mic, mic off, unreadable track).

Two cameras filming the same people see the same events at the same moment: someone leans in, gestures,
laughs, the light shifts. The amount of movement in each picture over time therefore rises and falls
together, from any angle. Correlating those movement curves finds the offset:

  1. one decode of each camera at 30 fps, 64x36 grey: a movement value per frame (mean change from the
     previous frame), on each file's own picture clock;
  2. coarse: the whole show at 10 fps, searched end to end (FFT cross-correlation of the normalised curves);
  3. fine: several one-minute checkpoints at 30 fps around the coarse answer, each giving its own lag;
     they must agree to within ~2 frames, and their trend gives any clock drift.

Result has the same shape as sync.place (offset, slope, residual_ms, ok, valid) plus by="picture".
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from . import media

FPS = 30
W, H = 64, 36


def motion(path: str, cache: Path | None = None) -> np.ndarray:
    """Movement per frame at 30 fps on the file's picture clock (value i = change into frame i)."""
    if cache and cache.exists():
        return np.load(cache)
    m = _decode(path, ["-hwaccel", "cuda"]) if _has_cuda() else None      # 4K phone video decodes far faster on the GPU
    if m is None or len(m) < FPS:
        m = _decode(path, [])
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True); np.save(cache, m)
    return m


def _has_cuda() -> bool:
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def _decode(path: str, hw: list[str]) -> np.ndarray | None:
    p = subprocess.Popen(["ffmpeg", "-v", "error"] + hw + ["-i", path, "-an", "-vf", f"fps={FPS},scale={W}:{H}:flags=area,format=gray",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, prev, n = [], None, W * H
    while True:
        b = p.stdout.read(n * 300)                       # 10 s of frames at a time
        if not b:
            break
        fr = np.frombuffer(b[: len(b) // n * n], np.uint8).reshape(-1, H, W).astype(np.float32)
        if prev is not None:
            fr = np.concatenate([prev[None], fr])
        d = np.abs(np.diff(fr, axis=0)).mean((1, 2))
        if prev is None:
            d = np.concatenate([[0.0], d])
        out.append(d); prev = fr[-1]
    if p.wait() != 0 and hw:
        return None
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32)


def _norm(x: np.ndarray, rate: float) -> np.ndarray:
    """Compress spikes (cuts, flashes), remove the slow level, unit variance."""
    y = np.log1p(np.asarray(x, np.float64))
    k = max(1, int(rate * 4))
    base = np.convolve(y, np.ones(k) / k, "same")
    y = y - base
    return (y / (y.std() + 1e-9)).astype(np.float64)


def _xcorr(a: np.ndarray, b: np.ndarray) -> tuple[int, float]:
    """Lag L (samples) maximising sum a[t] * b[t - L], and peak sharpness (peak / spread)."""
    n = 1 << int(np.ceil(np.log2(len(a) + len(b) + 1)))
    c = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    k = int(np.argmax(c)); peak = c[k] / (np.std(c) + 1e-12)
    if k > n // 2:
        k -= n
    return k, float(peak)


def place(master_files: list[str], master_starts: list[float], f: str, work: Path, log=print) -> dict:
    """Where camera file f sits on the master timeline, by picture. master_starts: each master file's start on
    the master timeline (master time 0 = the master's sound sample 0)."""
    name = Path(f).name
    bad = {"offset": 0.0, "slope": 0.0, "residual_ms": float("nan"), "peak": 0.0, "ok": False, "by": "picture"}
    # master curve on the master timeline (picture shifted by each file's sound/picture offset)
    parts = []
    for k, mf in enumerate(master_files):
        mm = motion(mf, work / f"motion_master_{k:02d}.npy")
        parts.append((master_starts[k] - media.av_offset(mf), mm))   # master time of picture frame 0
    t_end = max(s + len(m) / FPS for s, m in parts)
    t0m = min(s for s, _ in parts)
    M = np.zeros(int((t_end - t0m) * FPS) + 1, np.float32)
    for s, m in parts:
        i = int(round((s - t0m) * FPS)); M[i:i + len(m)] = m[: len(M) - i]
    B = motion(f, work / f"motion_{abs(hash(f)) % 10**8}.npy")
    if len(B) < FPS * 30 or len(M) < FPS * 30:
        log(f"  {name}: too short to line up by picture"); return bad
    # coarse: whole show at 10 fps
    Mc = _norm(M[: len(M) // 3 * 3].reshape(-1, 3).mean(1), 10); Bc = _norm(B[: len(B) // 3 * 3].reshape(-1, 3).mean(1), 10)
    L, peak = _xcorr(Mc, Bc)
    lag = L / 10.0                                          # master-curve time = B picture time + lag (on M's axis)
    if peak < 6:
        log(f"  {name}: the pictures don't move together clearly enough (match strength {peak:.1f}) - left out of the edit")
        return {**bad, "peak": peak}
    # fine: one-minute checkpoints at 30 fps, each searched +-1.5 s around the coarse lag
    Mn, Bn = _norm(M, FPS), _norm(B, FPS)
    pts = []
    win, srch = 60 * FPS, int(1.5 * FPS)
    for st in np.linspace(FPS * 10, len(B) - win - FPS * 10, num=max(3, min(12, len(B) // (FPS * 150)))):
        st = int(st); seg = Bn[st:st + win]
        c0 = int(round(st + lag * FPS)) - srch
        ref = Mn[max(c0, 0):c0 + win + 2 * srch]
        if c0 < 0 or len(ref) < win + 2 * srch or seg.std() < 0.2:
            continue
        cc = np.correlate(ref, seg, "valid"); k = int(np.argmax(cc))
        sharp = cc[k] / (np.median(np.abs(cc)) + 1e-9)
        if sharp > 3:
            pts.append((st / FPS, (c0 + k - st) / FPS))
    if len(pts) < 3:
        log(f"  {name}: only {len(pts)} picture checkpoints matched - left out of the edit"); return {**bad, "peak": peak}
    P = np.array(pts)
    med = np.median(P[:, 1]); keep = np.abs(P[:, 1] - med) <= 2.5 / FPS
    if keep.sum() < 3:
        log(f"  {name}: picture checkpoints disagree - left out of the edit"); return {**bad, "peak": peak}
    sl, of = np.polyfit(P[keep, 0], P[keep, 1], 1) if np.ptp(P[keep, 0]) > 300 else (0.0, float(np.median(P[keep, 1])))
    if abs(sl) > 5e-4:
        sl, of = 0.0, float(np.median(P[keep, 1]))
    resid = float(np.abs(P[keep, 1] - (of + sl * P[keep, 0])).max() * 1000)
    # B picture time tb  <->  master time = t0m + tb + lag(tb);  file (sound) clock = picture time - av_offset(B)
    avb = media.av_offset(f)
    offset = t0m + of + avb
    dur = len(B) / FPS
    log(f"  lined up by picture: offset {offset:.3f}s, {int(keep.sum())}/{len(P)} checkpoints agree within "
        f"{resid:.0f} ms, match strength {peak:.0f}")
    return {"offset": float(offset), "slope": float(sl), "residual_ms": resid, "peak": float(peak),
            "ok": resid <= 70.0, "valid": [0.0, dur], "by": "picture"}
