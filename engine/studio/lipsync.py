"""Check (and correct) the timing of a camera that has no usable sound, using its people's lips over the whole show.

A silent camera is first placed by its recording time and picture movement; between two different angles that
can land a second or more off. Once its faces have been tracked (faces stage), every visible person's mouth
movement is known on the master timeline at 10 Hz for the entire recording. Mouths move when voices sound, so
the mouth-movement curves, shifted by the right amount, line up with the loudness of the main camera's sound.
Using the full length (an hour of speech, not a few short clips) makes the peak unambiguous; the first and second
halves are checked separately and must agree.

When the check finds a different timing, the camera's offset in sync.json is corrected and its face tracks are
shifted to match (no new face tracking needed). When it can't be sure, the camera is left out of the edit rather
than shown out of sync.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import media
from .config import Project

RATE = 10                     # face tracks are on a 10 Hz master grid
SEARCH = 12.0                 # seconds either side of the current placement
AGREE = 0.08                  # the two halves must agree within this (s)


def _z(x: np.ndarray) -> np.ndarray:
    ok = ~np.isnan(x)
    if ok.sum() < 50:
        return np.zeros_like(x)
    y = np.where(ok, x, np.nan)
    y = (y - np.nanmean(y)) / (np.nanstd(y) + 1e-9)
    return np.nan_to_num(y)


def voice_curve(proj: Project, n: int) -> np.ndarray:
    """How strongly someone is speaking, 10 Hz on the master timeline (log loudness, slow drift removed)."""
    from scipy.ndimage import uniform_filter1d
    sr, x = media.read_wav(proj.work_dir / "audio" / "master16.wav")
    hop = sr // RATE; m = min(n, len(x) // hop)
    e = np.log10(np.sqrt((x[: m * hop].astype(np.float64).reshape(m, hop) ** 2).mean(1)) + 1e-5)
    e = e - uniform_filter1d(e, 31)                             # remove room/level drift (3 s)
    e = uniform_filter1d(e, 7)                                  # same smoothing as the mouth activity (0.7 s)
    out = np.zeros(n); out[:m] = e
    return _z(out)


def lag_curve(acts: list[np.ndarray], V: np.ndarray, lo: int, hi: int, maxlag: int) -> np.ndarray:
    """c[L] for L in [-maxlag, maxlag]: how well the mouths at t match the voice at t-L, over t in [lo, hi)."""
    out = np.zeros(2 * maxlag + 1)
    for a in acts:
        for i, L in enumerate(range(-maxlag, maxlag + 1)):
            t0, t1 = max(lo, L, 0), min(hi, len(V) + L, len(a))
            if t1 - t0 > 100:
                out[i] += float(np.dot(a[t0:t1], V[t0 - L:t1 - L])) / (t1 - t0)
    return out


def _peak(c: np.ndarray, maxlag: int) -> tuple[float, float] | None:
    k = int(np.argmax(c))
    if not 0 < k < len(c) - 1:
        return None
    y0, y1, y2 = c[k - 1], c[k], c[k + 1]; den = y0 - 2 * y1 + y2
    kf = k + (0.5 * (y0 - y2) / den if den else 0.0)
    away = np.abs(np.arange(len(c)) - k) > RATE // 2               # best match more than 0.5 s from the peak
    second = float(c[away].max()) if away.any() else 0.0
    return (kf - maxlag) / RATE, float(c[k] / (abs(second) + 1e-9))


def check(proj: Project, sync: dict, fc: dict, log=print) -> set[str]:
    """Correct silent cameras by lips. Returns the cameras whose timing changed (their tracks are shifted in fc)."""
    from .faces import activity
    from .sync import trusted
    changed = set()
    n = int(sync["master"]["duration"] * RATE) + 1
    V = None
    for cam in proj.cameras:
        if cam.id == proj.master.id or cam.id not in fc:
            continue
        files = [f for f in cam.files if f in sync["files"]]
        silent = [f for f in files if trusted(sync["files"][f]) and sync["files"][f].get("by") in ("picture", "lips", "lips-check")]
        if not silent:
            continue
        acts, refs = [], []
        ref_cams = [c for c in proj.cameras if c.id != cam.id and c.id in fc
                    and all(trusted(sync["files"][f]) and sync["files"][f].get("by") not in ("picture", "lips", "lips-check")
                            for f in c.files if f in sync["files"])]
        for p in dict.fromkeys(cam.order):                     # each person once
            m = fc[cam.id].get(f"mouth_{p}")
            if m is None or (~np.isnan(m)).sum() <= 600:        # at least a minute of this person's lips
                continue
            a = _z(activity(m))
            acts.append(a)
            for c in ref_cams:                                  # the same person's lips on a camera with sound
                r = fc[c.id].get(f"mouth_{p}")
                if r is not None and (~np.isnan(r)).sum() > 600:
                    refs.append((a, _z(activity(r))))
        if not acts:
            if any(sync["files"][f].get("by") == "lips-check" for f in silent):
                log(f"lips: camera {cam.id} can't be confirmed (no clear faces) - left out of the edit")
                _drop(sync, silent, fc, cam.id); changed.add(cam.id); continue
            log(f"lips: camera {cam.id} shows no clear faces - keeping its timing"); continue
        V = voice_curve(proj, n) if V is None else V
        L = int(SEARCH * RATE); N = len(V)

        def curve(lo, hi):
            c = lag_curve(acts, V, lo, hi, L)                   # mouths vs voices
            for a_, r_ in refs:                                 # mouths vs the same mouths seen in sync (stronger)
                c = c + 2.0 * lag_curve([a_], r_, lo, hi, L)
            return c
        whole, a, b = (_peak(curve(lo, hi), L) for lo, hi in ((0, N), (0, N // 2), (N // 2, N)))
        log(f"lips: camera {cam.id} compared {len(acts)} people's lips with the voices"
            + (f" and with {len(refs)} in-sync views of the same people" if refs else ""))
        if not (whole and a and b):
            log(f"lips: camera {cam.id} - no clear match within {SEARCH:.0f} s; left out of the edit so it can't show out of sync")
            _drop(sync, silent, fc, cam.id); changed.add(cam.id); continue
        d, clarity = whole
        log(f"lips: camera {cam.id} mouths match the voices {d:+.3f}s from its current timing "
            f"(halves {a[0]:+.3f}s / {b[0]:+.3f}s, clarity {clarity:.2f})")
        if abs(a[0] - b[0]) > AGREE or abs(a[0] - d) > AGREE or clarity < 1.15:
            log(f"lips: camera {cam.id} - the match isn't consistent; left out of the edit so it can't show out of sync")
            _drop(sync, silent, fc, cam.id); changed.add(cam.id); continue
        if abs(d) < 0.02:
            for f in silent:
                sync["files"][f]["by"] = "lips"
            log(f"lips: camera {cam.id} timing confirmed over the whole show"); changed.add(cam.id); continue
        for f in silent:                                        # mouths at t match voice at t-d: picture is d late
            s = sync["files"][f]
            s["offset"] = float(s["offset"]) - d; s["by"] = "lips"; s["lips_shift"] = round(-d, 3)
        sh = int(round(d * RATE))
        for k, v in list(fc[cam.id].items()):                   # same tracks, moved to the corrected time
            fc[cam.id][k] = _shift(v, sh)
        log(f"lips: camera {cam.id} moved {-d:+.3f}s to match the lips")
        changed.add(cam.id)
    if changed:
        (proj.work_dir / "sync.json").write_text(json.dumps(sync, indent=1))
        for cid in changed:
            f = proj.work_dir / f"faces_{cid}.npz"
            if any(not trusted(sync["files"][x]) for x in proj.cam(cid).files if x in sync["files"]):
                f.unlink(missing_ok=True)                       # left out: track again if it comes back
            else:
                np.savez(f, **fc[cid])
    return changed


def _shift(v: np.ndarray, sh: int) -> np.ndarray:
    """out[t] = v[t + sh] (nan outside)."""
    out = np.full_like(v, np.nan, dtype=np.float32) if v.dtype.kind == "f" else np.zeros_like(v)
    n = len(v)
    if sh >= 0:
        out[: n - sh] = v[sh:]
    else:
        out[-sh:] = v[: n + sh]
    return out


def _drop(sync: dict, files: list[str], fc: dict, cid: str) -> None:
    for f in files:
        sync["files"][f]["ok"] = False; sync["files"][f]["by"] = "lips-unsure"
    for k, v in list(fc[cid].items()):                          # no faces from a camera that isn't used
        fc[cid][k] = np.full_like(v, np.nan, dtype=np.float32)
