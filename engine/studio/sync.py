"""Audio-based multicam sync.

Every camera file is aligned to the master-audio camera with GCC-PHAT
cross-correlation, then drift is measured with local correlations every two
minutes and fitted linearly. Result per file: master_time = file_time*(1+slope) + offset.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import scipy.signal as ss

from . import media
from .config import Project


def _gcc(a: np.ndarray, b: np.ndarray) -> tuple[int, float]:
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    A = np.fft.rfft(a, n); B = np.fft.rfft(b, n)
    R = A * np.conj(B); R /= np.abs(R) + 1e-9
    c = np.fft.irfft(R, n); k = int(np.argmax(np.abs(c))); peak = abs(c[k]) / (np.std(c) + 1e-12)   # either polarity
    if k > n // 2:
        k -= n
    return k, float(peak)


MAX_RESID_MS = 60.0     # a placement whose checkpoints disagree by more than this is not trusted
MAX_SLOPE = 5e-4        # real recorder/camera clocks differ by well under 0.05% (about 1 s an hour)


def place(M4: np.ndarray, M16: np.ndarray, B16: np.ndarray, name: str, log=print) -> dict:
    """Where a recording sits on the master timeline: offset + clock drift, checked at many points.

    Every 15 s checkpoint of the recording is searched across the WHOLE master track (not just near one guess),
    then the line that the most checkpoints agree on is kept (outliers - music, applause, a different room -
    can't drag it). The placement is refined at 16 kHz and trusted only if the checkpoints agree within
    MAX_RESID_MS. Untrusted files come back with ok=False and are left out of the edit instead of being used
    out of sync. `valid` is the stretch of the recording (its own seconds) the agreement actually covers."""
    B4 = ss.resample_poly(B16, 1, 4); dur = len(B16) / 16000.0
    n = 1 << int(np.ceil(np.log2(len(M4) + 15 * 4000 + 1)))
    FM = np.fft.rfft(M4, n)
    pts = []
    step = 45.0 if dur > 600 else max(10.0, dur / 12)
    for t in np.arange(5.0, max(dur - 15.0, 5.1), step):
        seg = B4[int(t * 4000):int((t + 15) * 4000)]
        if len(seg) < 4000 * 8 or seg.std() < 1e-4:
            continue
        R = FM * np.conj(np.fft.rfft(seg, n)); R /= np.abs(R) + 1e-9
        c = np.fft.irfft(R, n); k = int(np.argmax(np.abs(c))); peak = abs(c[k]) / (np.std(c) + 1e-12)
        if k > n // 2:
            k -= n
        if peak > 5:
            pts.append((t, k / 4000.0 - t, peak))       # offset: master time minus recording time
    P = np.array(pts) if pts else np.zeros((0, 3))
    bad = {"offset": 0.0, "slope": 0.0, "residual_ms": float("nan"), "peak": 0.0, "ok": False, "valid": [0.0, dur]}
    if len(P) < 2:
        log(f"  could not find {name} anywhere in the main camera's sound - it will be left out of the edit")
        return bad
    # consensus line: every pair (and every single point, slope 0) is a hypothesis; most peak-weighted agreement wins
    best, tol = (0.0, 0.0, -1.0), 0.06
    for i in range(len(P)):
        hyps = [(0.0, P[i, 1] - 0.0 * P[i, 0])]
        for j in range(i + 1, len(P)):
            if P[j, 0] - P[i, 0] > 60:
                sl = (P[j, 1] - P[i, 1]) / (P[j, 0] - P[i, 0])
                if abs(sl) <= MAX_SLOPE:
                    hyps.append((sl, P[i, 1] - sl * P[i, 0]))
        for sl, of in hyps:
            inl = np.abs(P[:, 1] - (of + sl * P[:, 0])) < tol
            sc = P[inl, 2].sum()
            if sc > best[2]:
                best = (sl, of, sc)
    sl, of, _ = best
    inl = np.abs(P[:, 1] - (of + sl * P[:, 0])) < tol
    need = 3 if len(P) >= 4 else 2
    if inl.sum() < need:
        log(f"  {name}: only {int(inl.sum())} of {len(P)} checkpoints agree - it will be left out of the edit")
        return bad
    lo, hi = float(P[inl, 0].min()), float(P[inl, 0].max()) + 15
    # refine at 16 kHz around the agreed line, inside the agreed stretch
    fine = []
    for t in np.arange(max(lo, 5.0), max(min(hi, dur - 25), lo + 0.1), 60.0 if hi - lo > 600 else 20.0):
        seg = B16[int(t * 16000):int((t + 20) * 16000)]
        m0 = int((t + of + sl * t - 2) * 16000)
        ref = M16[max(m0, 0):m0 + 24 * 16000]
        if len(ref) < len(seg) + 16000 or len(seg) < 16000 * 10:
            continue
        c = ss.correlate(ref, seg, "valid", method="fft"); k = int(np.argmax(np.abs(c)))
        sharp = np.abs(c[k]) / (np.median(np.abs(c)) + 1e-9)
        if sharp > 8:
            fine.append((t, (max(m0, 0) + k) / 16000.0 - t))
    F = np.array(fine) if fine else np.zeros((0, 2))
    if len(F) >= 3:
        s2, o2 = np.polyfit(F[:, 0], F[:, 1], 1)
        dev = np.abs(F[:, 1] - (o2 + s2 * F[:, 0]))
        keep = dev <= max(3 * np.median(dev), 0.004)
        if keep.sum() >= 3:
            s2, o2 = np.polyfit(F[keep, 0], F[keep, 1], 1)
            dev = np.abs(F[keep, 1] - (o2 + s2 * F[keep, 0]))
        resid = float(dev.max() * 1000)
        if abs(s2) <= MAX_SLOPE:
            sl, of = float(s2), float(o2)
    else:
        resid = float(np.abs(P[inl, 1] - (of + sl * P[inl, 0])).max() * 1000)
    ok = resid <= MAX_RESID_MS
    valid = [max(0.0, lo - 30.0), min(dur, hi + 30.0)]
    cover = (valid[1] - valid[0]) / max(dur, 1e-6)
    log(f"  offset {of:.3f}s, drift {sl*1800*1000:.1f} ms/30min, worst residual {resid:.1f} ms, "
        f"{int(inl.sum())}/{len(P)} checkpoints agree" + ("" if cover > 0.98 else f", usable {valid[0]/60:.1f}-{valid[1]/60:.1f} min"))
    if not ok:
        log(f"  {name} could not be lined up reliably - it will be left out of the edit")
    return {"offset": float(of), "slope": float(sl), "residual_ms": resid, "peak": float(P[inl, 2].max()), "ok": ok, "valid": valid}


def trusted(s: dict) -> bool:
    """Older sync results have no 'ok': trust them unless their own residual says otherwise."""
    if "ok" in s:
        return bool(s["ok"])
    r = s.get("residual_ms", 0.0)
    return not (isinstance(r, float) and r == r and r > MAX_RESID_MS)


def recheck(proj: Project, log=print) -> set:
    """Re-place only the files whose sync isn't trusted (cached results for good files stay exactly as they were).
    Returns the cameras whose placement changed."""
    out = proj.work_dir / "sync.json"
    if not out.exists():
        return set()
    res = json.loads(out.read_text())
    # untrusted files, and any lined up by picture motion alone (between two angles it can land a second or two
    # off): those are placed again - by lips against the voices first
    manual = set((proj.outputs.camera_offsets or {}).keys())
    todo = [f for f, s in res["files"].items() if (not trusted(s) or s.get("by") == "picture") and s.get("camera") not in manual]
    if not todo:
        log("sync: every file is lined up - nothing to re-check"); return set()
    aud = proj.work_dir / "audio"
    _, M16 = media.read_wav(aud / "master16.wav"); M4 = ss.resample_poly(M16, 1, 4)
    srcs = {f: (c.id, k) for c in list(proj.cameras) + list(proj.audio_tracks) for k, f in enumerate(c.files)}
    before = {f: (res["files"][f].get("offset"), res["files"][f].get("ok")) for f in todo}
    for f in todo:
        cid, k = srcs.get(f, (res["files"][f]["camera"], 0))
        log(f"sync: re-checking {Path(f).name}")
        b16 = media.extract_audio(f, aud / f"sync_{cid}_{k:02d}_16.wav")
        _, B16 = media.read_wav(b16)
        res["files"][f].update(place(M4, M16, B16, Path(f).name, log))
        if not res["files"][f]["ok"]:
            m = proj.master
            starts = [res["files"][x]["offset"] for x in m.files]
            res["files"][f].update(_by_picture(proj, m.files, starts, cid, f, log))
    out.write_text(json.dumps(res, indent=1))
    moved = {res["files"][f]["camera"] for f in todo
             if before[f][1] != res["files"][f].get("ok") or abs((before[f][0] or 0) - (res["files"][f].get("offset") or 0)) > 0.005}
    for f in todo:
        if res["files"][f]["camera"] in moved:
            log(f"sync: {Path(f).name} now at {res['files'][f].get('offset', 0):.3f}s "
                f"(was {before[f][0] or 0:.3f}s) by {res['files'][f].get('by', 'sound')}")
    return moved


def run(proj: Project, log=print) -> dict:
    out = proj.work_dir / "sync.json"
    if out.exists():
        return json.loads(out.read_text())
    aud = proj.work_dir / "audio"; aud.mkdir(exist_ok=True)
    m = proj.master
    # A long recording the camera split into several files: one continuous master track, each file placed
    # on the camera's own (gapless) video timeline - see media.split_starts.
    m16, starts, lens = media.extract_audio_joined(m.files, aud / "master16.wav")
    _, M16 = media.read_wav(m16)
    M4 = ss.resample_poly(M16, 1, 4)
    res: dict = {"master": {"file": m.files[0], "files": m.files, "duration": len(M16) / 16000.0}, "files": {}}
    for k, f in enumerate(m.files):
        res["files"][f] = {"camera": m.id, "offset": float(starts[k]), "slope": 0.0, "duration": lens[k] / 16000.0, "residual_ms": 0.0}
    if len(m.files) > 1:
        log(f"sync: master camera {m.id} has {len(m.files)} files, joined into {len(M16)/16000/60:.1f} min")
    sources = [(c.id, c.files, c.master_audio) for c in proj.cameras] + [(t.id, t.files, False) for t in proj.audio_tracks]
    manual = {str(k): float(v) for k, v in (proj.outputs.camera_offsets or {}).items() if v is not None}
    for cid, files, is_master in sources:
        for k, f in enumerate(files):
            if is_master:
                continue
            if cid in manual:                              # timing set by hand: no search
                res["files"][f] = {"camera": cid, "duration": media.probe(f)["duration"]}
                continue
            log(f"sync: {Path(f).name}")
            # named by source + position, never by file name: "Guest1.mp4" and "Guest1.wav" are different recordings
            b16 = media.extract_audio(f, aud / f"sync_{cid}_{k:02d}_16.wav")
            _, B16 = media.read_wav(b16)
            res["files"][f] = {"camera": cid, "duration": media.probe(f)["duration"], **place(M4, M16, B16, Path(f).name, log)}
            if not res["files"][f]["ok"]:
                res["files"][f].update(_by_picture(proj, m.files, starts, cid, f, log))
    apply_manual(proj, res, log)
    out.write_text(json.dumps(res, indent=1))
    return res


def add_files(proj: Project, log=print) -> list[str]:
    """Footage added to a project that is already lined up (a new camera angle): place just the new files against
    the main sound (by sound, else by lips/picture), keeping every existing placement exactly as it is."""
    out = proj.work_dir / "sync.json"
    res = json.loads(out.read_text())
    srcs = [(c.id, c.files, c.master_audio) for c in proj.cameras] + [(t.id, t.files, False) for t in proj.audio_tracks]
    new = [(cid, k, f) for cid, files, m in srcs if not m for k, f in enumerate(files) if f not in res["files"]]
    if not new:
        return []
    aud = proj.work_dir / "audio"; aud.mkdir(exist_ok=True)
    _, M16 = media.read_wav(aud / "master16.wav")
    M4 = ss.resample_poly(M16, 1, 4)
    mfiles = res["master"].get("files") or [res["master"]["file"]]
    starts = [float(res["files"][f]["offset"]) for f in mfiles]
    for cid, k, f in new:
        log(f"sync: new footage {Path(f).name}")
        b16 = media.extract_audio(f, aud / f"sync_{cid}_{k:02d}_16.wav")
        _, B16 = media.read_wav(b16)
        res["files"][f] = {"camera": cid, "duration": media.probe(f)["duration"], **place(M4, M16, B16, Path(f).name, log)}
        if not res["files"][f]["ok"]:
            res["files"][f].update(_by_picture(proj, mfiles, starts, cid, f, log))
    apply_manual(proj, res, log)
    out.write_text(json.dumps(res, indent=1))
    return [f for _, _, f in new]


def apply_manual(proj: Project, res: dict, log=print) -> set:
    """Cameras whose timing was set by hand (outputs.camera_offsets): the given master time of the first frame.
    Returns the cameras whose stored timing changed."""
    changed = set()
    for cid, v in (proj.outputs.camera_offsets or {}).items():
        if v is None or not any(c.id == cid for c in proj.cameras):
            continue
        cam = proj.cam(cid); t = float(v)
        for k, f in enumerate(cam.files):
            s = res["files"].setdefault(f, {"camera": cid, "duration": media.probe(f)["duration"]})
            off = t if k == 0 else s.get("offset", t)          # the stored sync offset, as the job log shows it
            new = {"offset": round(off, 4), "slope": 0.0, "residual_ms": 0.0, "ok": True, "by": "manual",
                   "valid": [0.0, float(s.get("duration") or media.probe(f)["duration"])]}
            if any(s.get(x) != new[x] for x in ("offset", "ok", "by")):
                changed.add(cid)
            s.update(new)
        if cid in changed:
            log(f"sync: camera {cid} set by hand to {t:.3f}s")
    return changed


def _by_picture(proj: Project, master_files, starts, cid, f, log) -> dict:
    """A camera whose sound can't be lined up (no mic, mic off, silent track): line it up by its picture."""
    cams = {c.id for c in proj.cameras}
    if cid not in cams or media.picture_end(f) is None or media.picture_end(master_files[0]) is None:
        return {}
    log(f"sync: lining up {Path(f).name} by its picture instead of its sound")
    from . import vsync
    try:
        r = vsync.place(list(master_files), list(starts), f, proj.work_dir / "audio" / "motion", log)
    except Exception as e:
        log(f"  couldn't compare pictures ({e}) - left out of the edit"); return {}
    return r if r.get("ok") else {}


def file_at(sync: dict, cam_id: str, t0: float, t1: float, margin: float = 0.5) -> tuple[str, float] | None:
    """Which file of a camera covers master interval [t0,t1], and the file-time at t0."""
    for f, s in sync["files"].items():
        if s["camera"] != cam_id or not trusted(s):
            continue
        v0, v1 = s.get("valid", [0.0, s["duration"]])
        pe = media.picture_end(f) if Path(f).exists() else None
        if pe is not None:                                # a camera: only where it actually has picture
            v1 = min(v1, pe)
        a = s["offset"] + v0 * (1 + s["slope"]) + margin
        b = s["offset"] + v1 * (1 + s["slope"]) - margin
        if t0 >= a and t1 <= b:
            return f, (t0 - s["offset"]) / (1 + s["slope"])
    return None


def picture_span(proj: Project, sync: dict) -> tuple[float, float] | None:
    """First and last master moment any camera has picture."""
    lo, hi = None, None
    for c in proj.cameras:
        for f in c.files:
            s = sync["files"].get(f)
            if not s or not trusted(s):
                continue
            v0, v1 = s.get("valid", [0.0, s["duration"]])
            pe = media.picture_end(f) if Path(f).exists() else None
            if pe is not None:
                v1 = min(v1, pe)
            a = s["offset"] + v0 * (1 + s["slope"]); b = s["offset"] + v1 * (1 + s["slope"])
            lo = a if lo is None else min(lo, a); hi = b if hi is None else max(hi, b)
    return (lo, hi) if lo is not None else None


def coverage(sync: dict, cam_id: str) -> list[tuple[float, float]]:
    """Master-time spans where a camera has usable footage (picture, for cameras)."""
    out = []
    for f, s in sync["files"].items():
        if s["camera"] != cam_id or not trusted(s):
            continue
        v0, v1 = s.get("valid", [0.0, s["duration"]])
        pe = media.picture_end(f) if Path(f).exists() else None
        if pe is not None:
            v1 = min(v1, pe)
        out.append((s["offset"] + v0 * (1 + s["slope"]), s["offset"] + v1 * (1 + s["slope"])))
    return sorted(out)
