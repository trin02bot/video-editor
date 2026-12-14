"""Audio: speaker-aware leveling, loudness normalization and sample-exact timeline assembly."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np
import scipy.signal as ss
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from . import media
from .config import Project
from .media import FPS, SR, run


def master48(proj: Project) -> Path:
    return media.extract_audio_joined(proj.master.files, proj.work_dir / "audio" / "master48.wav", sr=SR, fmt="pcm_f32le")[0]


CHUNK = 1 << 23          # samples per processing block (~3 min at 48 kHz) keeps 3-hour episodes in memory


def _aligned_track(proj: Project, sync: dict, cam, n: int, master: np.ndarray, log=print) -> tuple[np.ndarray, np.ndarray]:
    """A camera's mic on the master timeline (48 kHz, drift-corrected) + 10 ms coverage mask.
    The camera sync (good to a video frame) is refined per 20 s block by correlating against the master mic
    at full rate, so mic switches are sample-tight. Drift is followed with whole-sample shifts, cross-faded
    over 10 ms: no resampling filter touches the audio, so it stays exactly as recorded."""
    H = SR // 100; y = np.zeros(n, np.float32); cov = np.zeros(n // H + 1, bool)
    B, X, W, S = 20 * SR, SR // 100, 3 * SR, int(0.02 * SR)
    ramp = np.linspace(0, 1, X, dtype=np.float32)
    from .sync import trusted
    for k, f in enumerate(cam.files):
        s = sync["files"][f]
        if not trusted(s):                               # couldn't be lined up: never play it out of sync
            log(f"audio mix: {Path(f).name} left out (it couldn't be lined up with the cameras)")
            continue
        wav = media.extract_audio(f, proj.work_dir / "audio" / f"mic_{cam.id}_{k:02d}.wav", sr=SR, fmt="pcm_f32le")
        _, x = media.read_wav(wav)
        v0, v1 = s.get("valid", [0.0, len(x) / SR])        # only the stretch the sync check actually confirmed
        a = max(0, int(np.ceil((s["offset"] + v0 * (1 + s["slope"])) * SR)) + X + S)
        b = min(n, int((s["offset"] + min(v1, len(x) / SR) * (1 + s["slope"])) * SR) - X - S)
        blocks = list(range(a, b, B))
        # model shift per block (master index - file index), then refine by local correlation (+-20 ms)
        d0 = [int(round(((n0 + min(n0 + B, b)) / 2 / SR - ((n0 + min(n0 + B, b)) / 2 / SR - s["offset"]) / (1 + s["slope"])) * SR)) for n0 in blocks]
        fine = []
        for n0, d in zip(blocks, d0):
            c0 = n0 + B // 2 - W // 2; ref = master[c0:c0 + W]; seg = x[max(0, c0 - d - S):c0 - d + W + S]
            if len(ref) < W or len(seg) < W + 2 * S or ref.std() < 1e-4:
                fine.append(np.nan); continue
            cc = ss.correlate(seg, ref, "valid", method="fft"); j = int(np.argmax(np.abs(cc)))
            sharp = np.abs(cc[j]) / (np.median(np.abs(cc)) + 1e-9)
            fine.append(S - j if sharp > 6 else np.nan)
        fine = np.array(fine, float)
        if np.isfinite(fine).sum() >= 3:
            fill = np.interp(np.arange(len(fine)), np.flatnonzero(np.isfinite(fine)), fine[np.isfinite(fine)])
            from scipy.ndimage import median_filter
            fine = median_filter(fill, 5, mode="nearest")
            log(f"audio mix: {cam.id} file {k + 1} mic aligned (fine correction median {np.median(fine) / SR * 1000:+.1f} ms)")
        else:
            fine = np.zeros(len(blocks))
        prev_end = None
        for n0, d, df in zip(blocks, d0, fine):
            n1 = min(n0 + B, b); d = d + int(round(df))
            lo = n0 - X if prev_end == n0 else n0
            i0, i1 = lo - d, n1 - d
            if i0 < 0 or i1 > len(x):
                prev_end = None; continue
            seg = x[i0:i1]
            if lo < n0:                                                          # cross-fade the drift step
                y[lo:n0] = y[lo:n0] * (1 - ramp) + seg[:X] * ramp; seg = seg[X:]
            y[n0:n1] = seg; cov[n0 // H:n1 // H] = True; prev_end = n1
        del x
        wav.unlink(missing_ok=True)
    return y, cov


def main_source(proj: Project):
    """The recording or camera the user chose as the only soundtrack, or None for automatic."""
    want = (proj.audio.main or "").strip()
    if not want or want == "auto":
        return None
    for s in list(proj.audio_tracks) + list(proj.cameras):
        if s.id == want:
            return s
    return None


def main_span(proj: Project, sync: dict) -> tuple[float, float] | None:
    """Master-time span covered by a chosen separate audio recording (the episode is trimmed to it)."""
    s = main_source(proj)
    if s is None or s not in proj.audio_tracks:
        return None
    from .sync import trusted
    rs = [sync["files"][f] for f in s.files if f in sync["files"] and trusted(sync["files"][f])]
    if not rs:
        return None
    a = min(r["offset"] for r in rs); b = max(r["offset"] + r["duration"] * (1 + r["slope"]) for r in rs)
    return a, b


def mix_cameras(proj: Project, sync: dict, path: np.ndarray, segs, log=print) -> Path:
    """Combine the camera mics: while a person talks, use the mic that hears them most directly (biggest
    level gap between them and everyone else), loudness-matched to the master, with 60 ms equal-power
    cross-fades at switches. Mics are switched, never summed, so voices never pick up comb-filter echo."""
    src = master48(proj)
    out = proj.work_dir / "audio" / "mixed48.wav"
    main = main_source(proj)
    if main is not None:                                # the user picked THE soundtrack: use it alone, nothing mixed in
        if main is proj.master:
            log(f"audio: main audio = camera {main.id} (as chosen)"); return src
        if out.exists():
            return out
        _, m = media.read_wav(src)
        y, cv = _aligned_track(proj, sync, main, len(m), m, log)
        if cv.mean() < 0.5:                             # the chosen recording mostly couldn't be lined up
            log(f"audio: {main.id} covers only {cv.mean()*100:.0f}% in sync - using camera {proj.master.id}'s sound instead")
            return src
        log(f"audio: main audio = {main.id} ({Path(main.files[0]).name}) only, as chosen - covers {cv.mean()*100:.0f}% of the cameras' time")
        media.write_wav(out, SR, y)
        return out
    # a camera lined up by picture or by hand has no usable sound (that's why): never mix its microphone in
    silent = lambda c: any(sync["files"].get(f, {}).get("by") in ("picture", "lips", "lips-check", "manual", "lips-unsure") for f in c.files)
    cams = [c for c in proj.cameras if not c.master_audio and not silent(c)]
    ext = list(proj.audio_tracks)                       # recorder / mixer / lav-mic recordings
    if not ext and (proj.audio.mix != "auto" or not cams):   # "master": recordings if any, else the main camera
        return src
    if out.exists():
        return out
    _, m = media.read_wav(src); n = len(m); H = SR // 100; N10 = n // H
    tracks, covs, names = [m], [np.ones(N10 + 1, bool)], [proj.master.id]
    for c in (cams if proj.audio.mix == "auto" else []) + ext:
        y, cv = _aligned_track(proj, sync, c, n, m, log); tracks.append(y); covs.append(cv); names.append(c.id)
    T = len(tracks); P = len(proj.people)
    pidx = {p.id: i for i, p in enumerate(proj.people)}
    lav = {pidx[t.person]: names.index(t.id) for t in ext if t.person}      # person -> their own mic track
    mixes = [names.index(t.id) for t in ext if not t.person]               # full-mix / room recordings
    lab = np.repeat(path, 10)[:N10]; lab = np.pad(lab, (0, max(0, N10 - len(lab))), constant_values=P)
    iw = np.zeros(N10, bool)
    for sgm in segs:
        for a, b, _ in sgm["words"]:
            iw[int(a * 100):min(int(np.ceil(b * 100)), N10)] = True
    lv = np.stack([10 * np.log10((t[:N10 * H].reshape(N10, H) ** 2).mean(1) + 1e-12) for t in tracks])   # T x N10 dB
    cov = np.stack([c[:N10] for c in covs])
    best = np.zeros(P, int); gain = np.zeros((T, P), np.float32)
    for p in range(P):
        me = (lab == p) & iw; oth = (lab < P) & (lab != p) & iw
        rel = np.full(T, -np.inf); lvl = np.full(T, np.nan)
        for t in range(T):
            a, o = me & cov[t], oth & cov[t]
            if a.sum() < 300:
                continue
            lvl[t] = np.percentile(lv[t, a], 80)                  # voiced moments, not the pauses between words
            rel[t] = lvl[t] - (np.percentile(lv[t, o], 80) if o.sum() >= 300 else lvl[t] - 6)
        if np.isfinite(rel[0]):
            gain[:, p] = np.nan_to_num(np.clip(lvl[0] - lvl, -18, 18))
        if p in lav and np.isfinite(lvl[lav[p]]):
            best[p] = lav[p]; why = "their own mic recording"
        elif mixes and np.isfinite(lvl[mixes[0]]) and np.isfinite(lvl[0]) and lvl[mixes[0]] < lvl[0] - 30:
            best[p] = 0; why = "full-mix recording is nearly silent - using the camera mic (check the file)"
        elif mixes:                                     # a full mix covers everyone without their own mic
            best[p] = mixes[0]; why = "the full-mix recording"
        else:
            cand = int(np.argmax(rel))
            best[p] = cand if cand and rel[cand] - rel[0] >= 3.0 else 0
            why = f"+{rel[best[p]] - rel[0]:.1f} dB closer than the master mic" if best[p] else "master camera mic"
        log(f"audio mix: {proj.people[p].name} -> {names[best[p]]} ({why}; gain {gain[best[p], p]:+.1f} dB)")
    if not best.any():
        log("audio mix: the master mic is best for everyone - keeping it")
        return src
    # who is talking (held through pauses), the mic for them, and fall back to master where a camera has no footage
    who = np.where(lab < P, lab, -1)
    idx = np.where(who >= 0, np.arange(N10), 0); np.maximum.accumulate(idx, out=idx)
    who = np.where(who[idx] >= 0, who[idx], 0)
    sel = best[who]
    base = np.zeros(N10, int)                           # where the chosen mic has no recording: full mix, else master
    for mi in mixes:
        base = np.where(cov[mi], mi, base)
    sel = np.where(cov[sel, np.arange(N10)], sel, base)
    # drop switches shorter than 0.6 s (back-channel "mm-hm"s) so the room sound doesn't flicker
    ch = np.flatnonzero(np.diff(sel)) + 1; runs = np.split(np.arange(N10), ch)
    for r0, r in enumerate(runs[1:], 1):
        if len(r) < 60:
            sel[r] = sel[runs[r0 - 1][-1]] if r0 else 0
    wts = [np.sin(np.pi / 2 * np.clip(uniform_filter1d((sel == t).astype(np.float32), 6), 0, 1)) for t in range(T)]
    gdb = [uniform_filter1d(gain[t, who], 30) for t in range(T)]
    y = np.zeros(n, np.float32); fr = (np.arange(N10) + 0.5) * H
    for s0 in range(0, n, CHUNK):
        s1 = min(n, s0 + CHUNK); xs = np.arange(s0, s1)
        for t in range(T):
            w = np.interp(xs, fr, wts[t]).astype(np.float32)
            if not w.any():
                continue
            y[s0:s1] += tracks[t][s0:s1] * w * (10 ** (np.interp(xs, fr, gdb[t]) / 20)).astype(np.float32)
    media.write_wav(out, SR, y)
    return out


PAUSE_DB = 9.0
NR_DB = 14.0                                                     # most the noise remover takes off (keeps voices natural)


def sync_len(f: Path) -> float:
    return media.probe(f)["duration"]


def spectral_denoise(x: np.ndarray, words: np.ndarray, log=print, n=2048) -> np.ndarray:
    """Remove steady room noise (hiss, hum, air conditioning): learn its spectrum from the pauses between
    words (`words`: 10 ms speech mask), then spectral subtraction with a floor, smoothed in time and
    frequency so voices stay natural. Chunked: a 3-hour file never holds its whole spectrogram."""
    hop = n // 4; win = ss.windows.hann(n, sym=False).astype(np.float32)
    quiet = ~maximum_filter1d(words.astype(np.uint8), 15).astype(bool)          # 70 ms clear of any word
    idx = np.flatnonzero(quiet)
    if len(idx) < 100:                                          # wall-to-wall talking: no reliable profile
        log("audio: no pauses to learn the room noise from - skipping noise removal"); return x
    pick = idx[np.linspace(0, len(idx) - 1, min(len(idx), 6000)).astype(int)]
    frames = np.stack([x[i * 480: i * 480 + n] for i in pick if i * 480 + n <= len(x)])
    noise = np.median(np.abs(np.fft.rfft(frames * win, axis=1)), axis=0).astype(np.float32)
    noise = uniform_filter1d(noise, 5)
    floor = 10 ** (-NR_DB / 20)
    log(f"audio: room noise learned from {len(frames)} pause frames, removing up to {NR_DB:.0f} dB")
    out = np.zeros_like(x); C = 1 << 22; pad = n
    for c0 in range(0, len(x), C):
        a, b = max(0, c0 - pad), min(len(x), c0 + C + pad)
        seg = x[a:b]
        L = len(seg); m = int(np.ceil(max(L - n, 0) / hop)) + 1
        segp = np.pad(seg, (0, (m - 1) * hop + n - L))
        st = np.lib.stride_tricks.sliding_window_view(segp, n)[::hop][:m] * win
        X = np.fft.rfft(st, axis=1); mag = np.abs(X) + 1e-9
        G = np.clip(1 - 1.6 * noise / mag, floor, 1).astype(np.float32)
        G = uniform_filter1d(G, 3, axis=1)                       # smooth across frequency
        G = np.maximum(G, uniform_filter1d(G, 3, axis=0))        # and time (no "musical" chirps)
        y = np.fft.irfft(X * G, n, axis=1).astype(np.float32) * win
        rec = np.zeros(len(segp), np.float32); wsum = np.zeros(len(segp), np.float32)
        for k in range(m):
            rec[k * hop:k * hop + n] += y[k]; wsum[k * hop:k * hop + n] += win ** 2
        rec = rec[:L] / np.maximum(wsum[:L], 1e-3)
        e = min(len(x), c0 + C)
        out[c0:e] = rec[c0 - a:e - a]
    return out


def level(proj: Project, path: np.ndarray, segs, log=print, src: Path | None = None) -> Path:
    """Broadcast cleanup for every voice: rumble high-pass, adaptive denoise, presence EQ, de-essing, room tone
    pulled down between words; quieter speakers raised toward the host (only while they speak); then
    compress + two-pass loudness normalize. Output: float wav on the master timeline."""
    out = proj.work_dir / "audio" / "master_final.wav"
    if out.exists():
        return out
    src = src or master48(proj)
    if not proj.audio.level_guests:
        _loudnorm(src, out, proj.audio.loudness_lufs, proj.audio.true_peak)
        return out
    H = 480                                                      # 10 ms frames
    iw_all = np.zeros(int(sync_len(src) * 100) + 1, bool)
    for s in segs:
        for a, b, _ in s["words"]:
            iw_all[int(a * 100):int(np.ceil(b * 100))] = True
    dn = proj.work_dir / "audio" / "master48_dn.wav"
    if not dn.exists():
        tmp = dn.with_name("dn.part.wav")
        run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", "highpass=f=70,deesser=i=0.35:m=0.5:f=0.5",
             "-ac", "1", "-c:a", "pcm_f32le", str(tmp)])
        _, y0 = media.read_wav(tmp)
        media.write_wav(tmp, SR, spectral_denoise(y0, iw_all, log)); del y0
        tmp.replace(dn)
    _, x = media.read_wav(src); _, xd = media.read_wav(dn); xd = np.pad(xd[:len(x)], (0, max(0, len(x) - len(xd))))
    N10 = len(x) // H
    P = len(proj.people)
    lab = np.repeat(path, 10)[:N10]; lab = np.pad(lab, (0, max(0, N10 - len(lab))), constant_values=P)
    iw = np.zeros(N10, bool)
    for s in segs:
        for a, b, _ in s["words"]:
            iw[int(a * 100):min(int(np.ceil(b * 100)), N10)] = True
    iw = maximum_filter1d(iw.astype(np.uint8), 25).astype(bool)
    lv = 10 * np.log10(uniform_filter1d((x[:N10 * H].reshape(N10, H) ** 2).mean(1), 40) + 1e-12)
    hosts = [i for i, p in enumerate(proj.people) if p.role == "host"] or [0]
    hm = np.isin(lab, hosts) & iw
    target = float(np.median(lv[hm][lv[hm] > np.percentile(lv[hm], 30)])) if hm.sum() > 100 else -12.0
    g = np.zeros(N10, np.float32); guest = np.zeros(N10, bool)
    for i, p in enumerate(proj.people):
        if i in hosts:
            continue
        m = (lab == i) & iw; guest |= (lab == i)
        g[m] = np.clip(target - lv[m], 0, 18)
        if m.sum():
            log(f"audio: {p.name} median boost {np.median(g[m]):.1f} dB")
    g = uniform_filter1d(maximum_filter1d(g, 15), 30)
    # room tone between words sits 9 dB lower (smooth 120 ms ramps; laughs/breaths near words are kept)
    g += (uniform_filter1d(iw.astype(np.float32), 12) - 1) * PAUSE_DB
    A = 10 ** (3.0 / 40); w0 = 2 * np.pi * 3200 / SR; al = np.sin(w0) / 2
    b, a = [1 + al * A, -2 * np.cos(w0), 1 - al * A], [1 + al / A, -2 * np.cos(w0), 1 - al / A]
    sos = np.vstack([ss.tf2sos(np.array(b) / a[0], np.array(a) / a[0]), ss.butter(2, 90, "hp", fs=SR, output="sos")])
    zi = ss.sosfilt_zi(sos) * 0; tt = np.arange(N10) * H + H / 2
    y = np.empty_like(x)
    for s0 in range(0, len(x), CHUNK):                         # chunked: a 3-hour episode never holds 64-bit copies
        s1 = min(len(x), s0 + CHUNK); xs = np.arange(s0, s1)
        xe, zi = ss.sosfilt(sos, xd[s0:s1], zi=zi)
        y[s0:s1] = xe.astype(np.float32) * (10 ** (np.interp(xs, tt, g) / 20)).astype(np.float32)
    del xd
    pre = proj.work_dir / "audio" / "master_leveled_pre.wav"
    media.write_wav(pre, SR, y)
    _loudnorm(pre, out, proj.audio.loudness_lufs, proj.audio.true_peak,
              pre_filter="acompressor=threshold=-20dB:ratio=2.5:attack=15:release=250:makeup=1")
    for tmp in (pre, dn, proj.work_dir / "audio" / "mixed48.wav"):                     # large intermediates; the final file is all later stages need
        tmp.unlink(missing_ok=True)
    return out


def _loudnorm(src: Path, dst: Path, I: float, tp: float, pre_filter: str = "") -> None:
    chain = (pre_filter + "," if pre_filter else "")
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(src), "-af", f"{chain}loudnorm=I={I}:TP={tp}:LRA=9:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    j = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S).group(0))
    if not all(np.isfinite(float(j[k])) for k in ("input_i", "input_tp", "input_lra", "input_thresh")):
        # silence (or near it): nothing to level - pass the sound through instead of failing the whole edit
        run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", f"{chain}aresample={SR}", "-c:a", "pcm_f32le", str(dst)])
        return
    meas = f"measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}"
    tmp = dst.with_name(dst.stem + ".part.wav")
    run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", f"{chain}loudnorm=I={I}:TP={tp}:LRA=9:{meas}:linear=true,aresample={SR}",
         "-c:a", "pcm_f32le", str(tmp)])
    tmp.replace(dst)


def timeline(src: Path, keep: list[tuple[int, int]], out: Path, xfade: float = 0.012) -> Path:
    """Concatenate kept master-frame ranges with tiny crossfades; length = exactly the kept frames."""
    total = sum(b - a for a, b in keep)
    _, x = media.read_wav(src)
    if x.ndim > 1:
        x = x.mean(1)
    n = int(round(xfade * SR)); parts = []
    for a, b in keep:
        seg = x[a * SR // FPS:b * SR // FPS].copy()
        if len(seg) < b * SR // FPS - a * SR // FPS:
            seg = np.pad(seg, (0, b * SR // FPS - a * SR // FPS - len(seg)))
        if n and len(seg) > 2 * n:
            seg[:n] *= np.linspace(0, 1, n); seg[-n:] *= np.linspace(1, 0, n)
        parts.append(seg)
    y = np.concatenate(parts)[:total * SR // FPS]
    y = np.pad(y, (0, total * SR // FPS - len(y)))
    import scipy.io.wavfile as wf
    wf.write(str(out), SR, np.stack([y, y], 1).astype(np.float32))
    return out
