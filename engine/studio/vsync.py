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


def keyframes(path: str, cache: Path | None = None) -> tuple[np.ndarray, np.ndarray]:
    """(times, movement) from the file's keyframes only - phones write one about every second, and keyframes
    decode without the frames between them, so a whole 4K show takes a minute or two instead of half an hour."""
    if cache and cache.exists():
        z = np.load(cache); return z["t"], z["m"]
    # keyframe times straight from the container's index (no decoding)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    ts = []
    for ln in r.stdout.split():
        v = ln.split(",")
        if len(v) >= 2 and "K" in v[1] and v[0] not in ("", "N/A"):
            ts.append(float(v[0]))
    ts.sort()
    p = subprocess.run(["ffmpeg", "-v", "error", "-threads", "0", "-skip_frame", "nokey", "-i", path, "-an", "-vf", f"scale={W}:{H}:flags=area,format=gray",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "-"], capture_output=True)
    fr = np.frombuffer(p.stdout[: len(p.stdout) // (W * H) * (W * H)], np.uint8).reshape(-1, H, W).astype(np.float32)
    n = min(len(fr), len(ts))
    t = np.array(ts[:n]) - (media.probe(path).get("f_start") or 0.0)
    m = np.concatenate([[0.0], np.abs(np.diff(fr[:n], axis=0)).mean((1, 2))]) if n else np.zeros(0)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True); np.savez(cache, t=t, m=m)
    return t, m


def recorded_at(path: str) -> float | None:
    """When recording started (epoch seconds) from the file's own metadata - phones stamp it to the second."""
    import json as _j
    from datetime import datetime
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags:stream_tags", "-of", "json", path], capture_output=True, text=True)
    try:
        d = _j.loads(r.stdout or "{}")
    except Exception:
        return None
    tags = dict(d.get("format", {}).get("tags", {}))
    for st in d.get("streams", []):
        for k, v in (st.get("tags") or {}).items():
            tags.setdefault(k, v)
    for k in ("com.apple.quicktime.creationdate", "creation_time"):
        v = tags.get(k)
        if not v:
            continue
        try:
            v = v.replace("Z", "+00:00")
            if len(v) > 5 and v[-5] in "+-" and v[-3] != ":":
                v = v[:-2] + ":" + v[-2:]
            t = datetime.fromisoformat(v).timestamp()
            if t > 1e9:
                return t
        except ValueError:
            continue
    return None


def window(path: str, start: float, dur: float) -> np.ndarray:
    """Movement per frame at 30 fps for [start, start+dur) of the picture clock."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{dur:.3f}", "-i", path, "-an", "-vf",
                        f"fps={FPS},scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    fr = np.frombuffer(p.stdout[: len(p.stdout) // (W * H) * (W * H)], np.uint8).reshape(-1, H, W).astype(np.float32)
    return np.concatenate([[0.0], np.abs(np.diff(fr, axis=0)).mean((1, 2))]).astype(np.float32) if len(fr) else np.zeros(0, np.float32)


def place(master_files: list[str], master_starts: list[float], f: str, work: Path, log=print) -> dict:
    """Where camera file f sits on the master timeline, by picture. master_starts: each master file's start on
    the master timeline (master time 0 = the master's sound sample 0)."""
    name = Path(f).name
    bad = {"offset": 0.0, "slope": 0.0, "residual_ms": float("nan"), "peak": 0.0, "ok": False, "by": "picture"}
    dur_b = float(media.probe(f).get("v_duration") or media.probe(f)["duration"])
    m_file = lambda tm: next(((mf, tm - (master_starts[k] - media.av_offset(mf))) for k, mf in reversed(list(enumerate(master_files)))
                              if master_starts[k] - media.av_offset(mf) <= tm), (master_files[0], tm))

    def fine(lag: float, srch: float, n: int) -> dict | None:
        """n sections of 15 s at 30 fps, each searched +-srch around lag (master time of B picture 0)."""
        pts = []
        for tb in np.linspace(20, max(21, dur_b - 40), n):
            seg = window(f, tb, 15.0)
            mf, tm = m_file(lag + tb - srch)
            ref = window(mf, tm, 15.0 + 2 * srch)
            if len(seg) < FPS * 10 or len(ref) < len(seg) + FPS:
                continue
            a, b = _norm(ref, FPS), _norm(seg, FPS)
            cc = np.correlate(a, b, "valid"); k = int(np.argmax(cc))
            if cc[k] / (np.median(np.abs(cc)) + 1e-9) > 3:
                pts.append((tb, lag - srch + k / FPS))
        if len(pts) < 3:
            return None
        P = np.array(pts); med = np.median(P[:, 1]); keep = np.abs(P[:, 1] - med) <= 2.5 / FPS
        if keep.sum() < 3:
            return None
        sl, of = (np.polyfit(P[keep, 0], P[keep, 1], 1) if np.ptp(P[keep, 0]) > 300 else (0.0, float(np.median(P[keep, 1]))))
        if abs(sl) > 5e-4:
            sl, of = 0.0, float(np.median(P[keep, 1]))
        resid = float(np.abs(P[keep, 1] - (of + sl * P[keep, 0])).max() * 1000)
        if resid > 70.0:
            return None
        offset = of + media.av_offset(f)                        # B sound clock = picture time - av_offset
        log(f"  lined up by picture: offset {offset:.3f}s, {int(keep.sum())}/{len(P)} sections agree within {resid:.0f} ms")
        return {"offset": float(offset), "slope": float(sl), "residual_ms": resid, "peak": float(keep.sum()),
                "ok": True, "valid": [0.0, dur_b], "by": "picture"}

    # fastest: both files carry the time recording started - the offset to within a second or two, no decoding
    tm0, tb0 = recorded_at(master_files[0]), recorded_at(f)
    if tm0 and tb0 and abs(tb0 - tm0) < 6 * 3600:
        guess = master_starts[0] - media.av_offset(master_files[0]) + (tb0 - tm0)
        log(f"  recording times say {Path(f).name} starts at {guess:.1f}s - checking it against the picture")
        r = fine(guess, 3.0, 5)
        if r:
            return r
        log("  the recording times were off - searching the whole show instead")
    R = 2.0                                                     # coarse grid, samples per second
    # coarse: keyframe movement of both, on a 2 Hz grid, searched across the whole show
    def grid(t, m, t0, n):
        g = np.zeros(n, np.float64)
        if len(t) > 1:
            g = np.interp(t0 + np.arange(n) / R, t, m, left=0.0, right=0.0)
        return g
    mt, mm = [], []
    for k, mf in enumerate(master_files):
        t, m = keyframes(mf, work / f"kf_master_{k:02d}.npz")
        mt.append(t + master_starts[k] - media.av_offset(mf)); mm.append(m)
    mt, mm = np.concatenate(mt), np.concatenate(mm)
    bt, bm = keyframes(f, work / f"kf_{abs(hash(f)) % 10**8}.npz")
    if len(mt) < 30 or len(bt) < 30:
        log(f"  {name}: too short to line up by picture"); return bad
    t0m = float(mt.min()); M = grid(mt, mm, t0m, int((mt.max() - t0m) * R) + 1)
    B = grid(bt, bm, 0.0, int(bt.max() * R) + 1)
    L, peak = _xcorr(_norm(M, R), _norm(B, R))
    lag = t0m + L / R                                           # master time of B picture time 0, roughly
    log(f"  rough match: B starts at {lag:.1f}s on the main camera (match strength {peak:.1f})")
    if peak < 5:
        log(f"  {name}: the pictures don't move together clearly enough - left out of the edit"); return {**bad, "peak": peak}
    r = fine(lag, 2.0, 6)
    if r:
        return r
    log(f"  {name}: sections didn't agree closely enough - left out of the edit")
    return {**bad, "peak": peak}
