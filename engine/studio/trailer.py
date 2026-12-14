"""Cinematic cold-open trailer: 8-9 lines in a tension -> advice -> emotion arc, animated keyword
typography (bold sans + elegant italic serif + one accent word), slow push-ins, branded title card,
and an original generated score ducked under the voices."""
from __future__ import annotations

import json
import shutil
import re
from pathlib import Path

import numpy as np
from PIL import ImageFont

from . import framing, llm, media, multicam, render, score
from .config import Project
from .media import FPS, SR, run
from .sync import file_at

FD = Path(__file__).parent / "fonts"
SANS, SANS2, SERIF = str(FD / "Inter-Black.otf"), str(FD / "Inter-ExtraBold.otf"), str(FD / "Caladea-BoldItalic.ttf")
SEMI, MED = str(FD / "Inter-SemiBold.otf"), str(FD / "Inter-Medium.otf")


def _fit(txt, font, size, maxw):
    while size > 30 and ImageFont.truetype(font, size).getlength(txt) > maxw:
        size -= 4
    return size


def _esc(s): return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")
def _hex(c): return "0x" + c.lstrip("#")


def _norm(w): return re.sub(r"[^a-z0-9']", "", w.lower())


def _fallback_bites(proj, segs, removals):
    """Without an LLM: short complete sentences spread through the episode."""
    cand = []
    for s in segs:
        d = s["end"] - s["start"]
        if 2.8 <= d <= 5.5 and len(s["text"].split()) >= 6 and not any(a <= s["start"] <= b for a, b in removals):
            cand.append(s)
    if not cand:
        return []
    pick = [cand[int(i)] for i in np.linspace(0, len(cand) - 1, min(9, len(cand)))]
    out = []
    for s in pick:
        ws = s["text"].split(); big = max(ws, key=len).strip(".,?!").upper()
        out.append({"start": s["start"], "end": s["end"], "lead": " ".join(ws[:3]).upper(), "serif": "", "big": big})
    return out


def _snap(b, words, db100):
    hard = b.get("_hard_end")                           # the producer set where this line stops: never run past it
    ws = [w for w in words if w[0] >= b["start"] - 0.35 and (w[1] <= b["end"] + 0.35 if not hard else w[0] < b["end"] - 0.05)]
    if not ws:
        return None
    a, e = ws[0][0], ws[-1][1]
    i0, i1 = int((a - 0.3) * 100), int(a * 100)
    if i1 > i0:
        a = (i0 + int(np.argmin(db100[i0:i1]))) / 100
    j0, j1 = int(e * 100), int((min(e + 0.4, float(b["end"])) if hard else e + 0.4) * 100)
    if j1 > j0:
        e = (j0 + int(np.argmin(db100[j0:j1]))) / 100
    return int(np.floor(a * FPS)), int(np.ceil(e * FPS)), ws


# Trailer looks. Each has a default caption style; any caption style can be paired with any look.
STYLES = {
    "cinematic":   {"label": "Cinematic",   "captions": "keyword",  "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": ""},
    "hype":        {"label": "Hype",        "captions": "impact",   "leaks": "burst", "push": "punch", "dip": False, "bars": False, "grain": 0,
                    "grade": "eq=contrast=1.08:saturation=1.18,"},
    "documentary": {"label": "Documentary", "captions": "subtitle", "leaks": "drift", "push": "slow",  "dip": True,  "bars": True,  "grain": 9,
                    "grade": "eq=saturation=0.84:contrast=1.05,colorbalance=rs=0.04:gs=0.01:bs=-0.05,"},
    "clean":       {"label": "Clean",       "captions": "minimal",  "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": ""},
    "doac":        {"label": "Podcast",     "captions": "doac",     "leaks": "none",  "push": "slow",  "dip": False, "bars": False, "grain": 3,
                    "grade": "eq=contrast=1.08:saturation=0.9:brightness=-0.01,colorbalance=rs=-0.02:bs=0.04:rh=0.04:bh=-0.03,vignette=PI/5,"},
    "network":     {"label": "Promo",       "captions": "promo",    "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": "eq=brightness=0.02:saturation=1.1:contrast=1.04,", "wipe": True},
    "thriller":    {"label": "Thriller",    "captions": "spaced",   "leaks": "none",  "push": "slow",  "dip": False, "bars": False, "grain": 5,
                    "grade": "eq=saturation=0.55:contrast=1.14:brightness=-0.03,colorbalance=rs=-0.06:gs=-0.01:bs=0.08:rm=-0.03:bm=0.05,vignette=PI/4.2,"},
    "bright":      {"label": "Bright",      "captions": "boxed",    "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": "eq=brightness=0.03:saturation=1.12:contrast=1.03,colorbalance=rs=0.03:bs=-0.02,"},
    "editorial":   {"label": "Editorial",   "captions": "keyword",  "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": "eq=contrast=1.16:saturation=1.05,", "whip": True},
}
CAPTIONS = {"keyword": "Keyword (bold + serif + color word)", "impact": "Impact (one big word at a time)",
            "spaced": "Spaced (thin, wide-set capitals)", "doac": "Podcast (status line + a few big keywords)",
            "promo": "Promo (show opener, guest name, keyword pills)", "boxed": "Boxed (white on the show color)",
            "subtitle": "Subtitle (full line, elegant)", "minimal": "Minimal (small lower line)"}
ZOOM_SRC = "3840:2160"                                  # zoom from 4K so push-ins stay sharp (previews may lower it)
BAR = 138                                                # 2.39:1 letterbox on 1080p
OW, OH = 1920, 1080                                      # trailer frame; 1080x1920 for shows filmed vertically (set in build)


def _mw(x: int) -> int:
    """A text width limit designed for 1920 wide, kept inside the frame."""
    return min(x, OW - 160)


def _vert() -> bool:
    return OH > OW


def _wrap2(txt: str, font: str, size: int, maxw: int) -> list[str]:
    f = ImageFont.truetype(font, size); words = txt.split(); lines, cur = [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    if len(lines) > 2:                                   # keep it to two lines: shrink until it fits
        return _wrap2(txt, font, size - 4, maxw) if size > 30 else lines[:2]
    return lines


def _captions(kind: str, b: dict, ws: list, t0: float, t1: float, mode: str, accent: str, alert: str, bars: bool, when) -> list[str]:
    """drawtext filters for one bite in the chosen caption style."""
    from .transcribe import is_filler
    fade = lambda ta, d=0.14: f"if(lt(t\\,{ta:.2f})\\,0\\,min(1\\,(t-{ta:.2f})/{d}))"
    lead, serif, big = b.get("lead", "").strip(), b.get("serif", "").strip(), b.get("big", "").strip().upper()
    sh = "shadowcolor=black@0.55:shadowx=0:shadowy=4"
    if _vert():                                          # 9:16: text in the middle/lower part, never beside a face
        bars = False
        if mode in ("left", "right"):
            mode = "bottom"
    if kind == "impact":                                 # one big word at a time, the key word in the show color
        spoken = [(a, e, re.sub(r"[^\w'’-]", "", w).upper()) for a, e, w in ws if not is_filler(w) and re.sub(r"[^\w]", "", w)]
        out = []
        for i, (a, e, w) in enumerate(spoken):
            s0 = max(0.0, a - t0); s1 = (spoken[i + 1][0] - t0) if i + 1 < len(spoken) else (t1 - t0)
            col = (alert if w in ("WRONG", "NO", "NEVER") else accent) if big and _norm(w) == _norm(big) else "white"
            size = _fit(w, SANS, 150 if col == "white" else 176, _mw(1600))
            out.append(f"drawtext=fontfile={SANS}:text='{_esc(w)}':fontsize={size}:fontcolor={col}:x=(w-tw)/2:y=(h-th)/2+230"
                       f":borderw=7:bordercolor=black@0.75:enable='between(t\\,{s0:.3f}\\,{s1:.3f})'")
        return out
    if kind == "flash":                                  # montage hit: one huge word for the whole beat
        w = (b.get("big") or "").strip().upper()
        if not w:
            return []
        return [f"drawtext=fontfile={SANS}:text='{_esc(w)}':fontsize={_fit(w, SANS, 210, _mw(1700))}:fontcolor=white:x=(w-tw)/2:y=(h-th)/2"
                f":borderw=8:bordercolor=black@0.6:shadowcolor={accent}:shadowx=8:shadowy=8"]
    if kind == "doac":                                   # podcast trailer: who they are once, then only a few big keywords
        out = []
        st_ = b.get("_status")
        if st_ is not None:
            name, line = st_
            out += [f"drawbox=x=96:y=h-262:w=6:h=96:color={accent}:t=fill:enable='between(t\\,0.3\\,4.5)'",
                    f"drawtext=fontfile={SANS2}:text='{_esc(name.upper())}':fontsize=54:fontcolor=white:x=124:y=h-266:alpha='{fade(0.3, 0.3)}':{sh}:enable='lt(t\\,4.5)'"]
            if line:
                out.append(f"drawtext=fontfile={SEMI}:text='{_esc(line.upper())}':fontsize={_fit(line.upper(), SEMI, 34, _mw(1500))}:fontcolor=white@0.85:x=124:y=h-200"
                           f":alpha='{fade(0.55, 0.3)}':{sh}:enable='lt(t\\,4.5)'")
        if big:
            ta = when(big, 0.35); size = _fit(big, SANS, 150, _mw(1500))
            out.append(f"drawtext=fontfile={SANS}:text='{_esc(big)}':fontsize={size}:fontcolor=white:x=(w-tw)/2"
                       f":y='h-{size + 150}+18*(1-min(1\\,max(0\\,t-{ta:.2f})/0.25))':alpha='{fade(ta, 0.18)}':{sh}")
        return out
    if kind == "promo":                                  # network promo: THIS WEEK ON / guest name super / keyword pills
        out = []
        op = b.get("_opener")
        if op:
            kicker, show = op
            ks = "  ".join(" ".join(x) for x in kicker.split())
            out += [f"drawtext=fontfile={SEMI}:text='{_esc(ks)}':fontsize=34:fontcolor=white:x=(w-tw)/2:y=360:alpha='{fade(0.15, 0.25)}':{sh}:enable='lt(t\\,3.2)'",
                    f"drawtext=fontfile={SANS}:text='{_esc(show.upper())}':fontsize={_fit(show.upper(), SANS, 120, _mw(1600))}:fontcolor=white:x=(w-tw)/2:y=420"
                    f":box=1:boxcolor={accent}@0.92:boxborderw=26:alpha='{fade(0.35, 0.2)}':enable='lt(t\\,3.2)'"]
        sp = b.get("_super")
        if sp:
            name, line = sp
            out += [f"drawtext=fontfile={SANS2}:text='{_esc(name.upper())}':fontsize=50:fontcolor=white:x=110:y=h-250:box=1:boxcolor={accent}@0.95:boxborderw=16"
                    f":alpha='{fade(0.25, 0.2)}':enable='lt(t\\,4)'"]
            if line:
                out.append(f"drawtext=fontfile={SEMI}:text='{_esc(line.upper())}':fontsize=32:fontcolor=0x111111:x=110:y=h-172:box=1:boxcolor=white@0.95:boxborderw=12"
                           f":alpha='{fade(0.4, 0.2)}':enable='lt(t\\,4)'")
        if big and not op:
            ta = when(big, 0.3)
            out.append(f"drawtext=fontfile={SANS}:text='{_esc(big)}':fontsize={_fit(big, SANS, 84, _mw(1200))}:fontcolor=white:x=w-tw-120:y=120:box=1:boxcolor={accent}@0.95"
                       f":boxborderw=20:alpha='{fade(ta, 0.15)}'")
        return out
    if kind == "spaced":                                 # thriller: a few thin, wide-set capitals, low and quiet
        text = (lead or " ".join(w for _, _, w in ws if not is_filler(w))).strip().upper()
        if not text:
            return []
        if len(text.split()) > 6:
            text = " ".join(text.split()[:6]) + "…"
        spaced = "  ".join(" ".join(wd) for wd in text.split())
        size = _fit(spaced, SEMI, 34, _mw(1600))
        return [f"drawtext=fontfile={SEMI}:text='{_esc(spaced)}':fontsize={size}:fontcolor=white@0.9:x=(w-tw)/2:y=h-170:alpha='{fade(0.15, 0.5)}':{sh}"]
    if kind == "boxed":                                  # bright: the whole line, white on the show color, two lines max
        text = " ".join(w for _, _, w in ws if not is_filler(w)).strip()
        if not text:
            return []
        lines = _wrap2(text, SANS2, 50, _mw(1300)); lh = 84
        y0 = OH - (110 if not _vert() else 420) - lh * len(lines)
        return [f"drawtext=fontfile={SANS2}:text='{_esc(ln)}':fontsize=50:fontcolor=white:x=(w-tw)/2:y={y0 + k * lh}:box=1:boxcolor={accent}@0.94"
                f":boxborderw=16:alpha='{fade(0.05 + 0.06 * k, 0.15)}'" for k, ln in enumerate(lines)]
    if kind == "subtitle" and _vert():                   # 9:16: the exact words, a few at a time, as they are said
        spoken = [(a, e, w.strip()) for a, e, w in ws if not is_filler(w) and w.strip()]
        groups, cur = [], []
        for x in spoken:
            cur.append(x)
            if len(cur) >= 5 or x[2][-1:] in ".?!,":
                groups.append(cur); cur = []
        if cur:
            groups.append(cur)
        out = []
        for i, g in enumerate(groups):
            s0 = max(0.0, g[0][0] - t0 - 0.05); s1 = (groups[i + 1][0][0] - t0 - 0.05) if i + 1 < len(groups) else (t1 - t0)
            text = " ".join(w for _, _, w in g)
            size = _fit(text, SANS2, 78, _mw(960))
            out.append(f"drawtext=fontfile={SANS2}:text='{_esc(text)}':fontsize={size}:fontcolor=white"
                       f":x=(w-tw)/2:y={int(OH * 0.66)}:borderw=6:bordercolor=black@0.7:enable='between(t\\,{s0:.3f}\\,{s1:.3f})'")
        return out
    if kind == "subtitle":                               # the whole line, elegant serif, like a film subtitle
        text = " ".join(w for _, _, w in ws if not is_filler(w)).strip()
        if not text:
            return []
        lines = _wrap2(text, SERIF, 50, _mw(1500)); lh = 58
        y0 = (OH - BAR - 40 if bars else OH - (120 if not _vert() else 420)) - lh * len(lines)       # just above the letterbox bar
        return [f"drawtext=fontfile={SERIF}:text='{_esc(ln)}':fontsize=50:fontcolor=white@0.96:x=(w-tw)/2:y={y0 + k * lh}:alpha='{fade(0.05, 0.3)}':{sh}"
                for k, ln in enumerate(lines)]
    if kind == "minimal":                                # one quiet lower line with a color bar
        text = (lead or " ".join(w for _, _, w in ws[:7] if not is_filler(w))).strip()
        if not text:
            return []
        size = _fit(text, SEMI, 46, _mw(1400)); y = OH - (BAR + 70 if bars else (190 if not _vert() else 460))
        return [f"drawbox=x=96:y={y - 6}:w=6:h={size + 14}:color={accent}:t=fill:enable='gte(t\\,0.1)'",
                f"drawtext=fontfile={SEMI}:text='{_esc(text)}':fontsize={size}:fontcolor=white:x=120:y={y}:alpha='{fade(0.1, 0.25)}':{sh}"]
    # keyword (the original look): bold lead + serif + one big accent word, beside the speaker or lower third
    items = []
    col = mode in ("left", "right"); maxw = 780 if col else _mw(1700)
    y = 300 if col else (700 if serif else 760)
    if _vert():                                          # 9:16: the block sits a little below the middle
        y = int(OH * 0.60)
    if bars and not col:
        y -= 40
    if _vert() and b.get("_all") and ws:                 # every word on screen: short groups as they are said, the keyword big in the show color
        from .transcribe import is_filler
        sp = [(a_, e_, w.strip()) for a_, e_, w in ws if not is_filler(w) and w.strip()]
        groups, cur = [], []
        for x in sp:
            cur.append(x)
            if len(cur) >= 6 or x[2][-1:] in ".?!,":
                groups.append(cur); cur = []
        if cur:
            groups.append(cur)
        bw = [_norm(x) for x in big.split() if _norm(x)]
        out = []
        for gi, g in enumerate(groups):
            s0 = max(0.0, g[0][0] - t0 - 0.05); s1 = (groups[gi + 1][0][0] - t0 - 0.05) if gi + 1 < len(groups) else (t1 - t0)
            en = f"enable='between(t\\,{s0:.3f}\\,{s1:.3f})'"
            nz = [_norm(w) for _, _, w in g]
            k = next((i for i in range(len(nz)) if bw and nz[i:i + len(bw)] == bw), None)
            nb = len(bw)
            if k is None:                                # every group gets its own highlighted word: the strongest one in it
                STOP = {"the", "and", "that", "this", "with", "they", "them", "their", "there", "what", "when", "your", "you", "have",
                        "just", "like", "because", "going", "gonna", "about", "were", "been", "from", "then", "than", "it's", "that's"}
                cand = [i for i in range(len(nz)) if len(nz[i]) >= 4 and nz[i] not in STOP]
                if cand:
                    k = max(cand, key=lambda i: len(nz[i])); nb = 1
            y = int(OH * 0.60)
            parts = [(" ".join(w for _, _, w in g).upper(), SANS2, 64, "white")] if k is None else \
                [p_ for p_ in ((" ".join(w for _, _, w in g[:k]).upper(), SANS2, 58, "white"),
                               (" ".join(w for _, _, w in g[k:k + nb]).strip(".,?!").upper(), SANS, 170, accent),
                               (" ".join(w for _, _, w in g[k + nb:]), SERIF, 68, "white")) if p_[0]]
            for txt, font, sz0, colr in parts:
                sz = _fit(txt, font, sz0, _mw(960))
                out.append(f"drawtext=fontfile={font}:text='{_esc(txt)}':fontsize={sz}:fontcolor={colr}:x=(w-tw)/2:y={y}:{sh}:{en}")
                y += int(sz * 1.15)
        return out
    if _vert():                                          # 9:16: the pieces stack in the order they are said, each appearing as it is said
        pcs = [(lead.upper(), SANS2, 58, "white", 1.15, 0, 0.05)] if lead else []
        if big:
            pcs.append((big, SANS, 170, alert if big in ("WRONG", "NO", "NEVER") else accent, 1.1, 0, 0.6))
        if serif:
            pcs.append((serif, SERIF, 68, "white", 1.15, 10, 0.4))
        pcs.sort(key=lambda q: when(q[0], q[6]))
        for txt, font, sz0, colr, lh, dy, frac in pcs:
            sz = _fit(txt, font, sz0, maxw); items.append((txt, font, sz, colr, y + dy, when(txt, frac))); y += int(sz * lh) + dy
        lead = serif = big = ""
    if lead:
        s1 = _fit(lead.upper(), SANS2, 58, maxw); items.append((lead.upper(), SANS2, s1, "white", y, when(lead, 0.05))); y += int(s1 * 1.15)
    if col:                                   # lead / BIG WORD / serif line, like the show's trailers
        if big:
            s3 = _fit(big, SANS, 170, maxw); items.append((big, SANS, s3, alert if big in ("WRONG", "NO", "NEVER") else accent, y, when(big, 0.6))); y += int(s3 * 1.1)
        if serif:
            s2 = _fit(serif, SERIF, 68, maxw); items.append((serif, SERIF, s2, "white", y + 10, when(serif, 0.4)))
    else:
        if serif:
            s2 = _fit(serif, SERIF, 66, maxw); items.append((serif, SERIF, s2, "white", y, when(serif, 0.4))); y += int(s2 * 1.0)
        if big:
            s3 = _fit(big, SANS, 165, maxw); items.append((big, SANS, s3, accent, y, when(big, 0.6)))
    xe = {"left": "110", "right": "w-tw-110"}.get(mode, "(w-tw)/2")
    if big and len(items) > 1 and not _vert():           # the highlighted word lands last, after the rest of the line is up
        others = [it[5] for it in items if it[0] != big]
        last = min(max(others) + 0.45, max(0.3, (t1 - t0) - 0.7))
        items = [(t_, f_, s_, c_, y_, max(ta_, last) if t_ == big else ta_) for (t_, f_, s_, c_, y_, ta_) in items]
    return [f"drawtext=fontfile={font}:text='{_esc(txt)}':fontsize={size}:fontcolor={colr}:x={xe}:y={yy}:alpha='{fade(ta)}':{sh}"
            for (txt, font, size, colr, yy, ta) in items]


def light_leaks(out: Path, dur: float, cuts: list[float], mode: str, seed: int = 7) -> Path:
    """Organic light leaks, generated (no stock footage): soft warm blobs drifting across the frame, flaring at cuts.
    Screen-blended over the trailer, so black = no effect."""
    import subprocess
    W, H = 320, 180; n = int(round(dur * FPS)); rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); xx /= W; yy /= H
    cols = np.array([[255, 138, 61], [255, 61, 127], [255, 210, 122], [255, 96, 48]], np.float32) / 255
    blobs = [(rng.uniform(-0.2, 1.2), rng.uniform(-0.2, 1.2), rng.uniform(0.25, 0.55), rng.uniform(0.05, 0.16), rng.uniform(0, 6.3), cols[i % 4])
             for i in range(4)]
    base, burst, width, flash = {"soft": (0.10, 0.50, 0.40, 0.0), "drift": (0.24, 0.35, 0.70, 0.0), "burst": (0.04, 0.85, 0.22, 0.9)}[mode]
    cuts = np.array(cuts or [], np.float32)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                             "-vf", f"scale={OW}:{OH}:flags=bicubic,gblur=sigma=6", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                             "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        t = k / FPS
        near = float(np.exp(-((t - cuts) ** 2) / (2 * width ** 2)).max()) if len(cuts) else 0.0
        env = base * (0.75 + 0.25 * np.sin(t * 0.9 + 1.3)) + burst * near
        img = np.zeros((H, W, 3), np.float32)
        for (x0, y0, r, sp, ph, c) in blobs:
            cx = x0 + 0.35 * np.sin(t * sp * 2 + ph); cy = y0 + 0.25 * np.cos(t * sp * 1.6 + ph * 0.7)
            g = np.exp(-(((xx - cx) * 1.6) ** 2 + (yy - cy) ** 2) / (2 * r * r))
            img += g[:, :, None] * c[None, None, :]
        img *= env
        if flash and len(cuts):                           # hype: a 2-frame white flash on each cut
            d = np.abs(t - cuts).min()
            if d < 2.5 / FPS:
                img += flash * (1 - d / (2.5 / FPS))
        proc.stdin.write((np.clip(img, 0, 1) * 255).astype(np.uint8).tobytes())
    proc.stdin.close(); proc.wait()
    return out


def _bite(base: Path, out: Path, nfr: int, st: dict, caps: str, b: dict, ws: list, t0: float, t1: float, mode: str,
          accent: str, alert: str, first: bool, tmp: Path, log=print) -> Path:
    """One trailer line in a look: push-in/punch, grade, captions, dips. Falls back to the clean shot on failure."""
    def when(text, frac):
        q = [_norm(t) for t in text.split()][:1]
        for a, _, w in ws:
            if q and _norm(w) == q[0]:
                return max(0.0, a - t0 - 0.05)
        return frac * (t1 - t0)
    z = {"in": f"1+0.07*on/{nfr}", "slow": f"1+0.04*on/{nfr}",
         "punch": f"if(lt(on\\,8)\\,1.12-0.015*on\\,1+0.025*(on-8)/{nfr})"}[st["push"]]
    zs = ZOOM_SRC if not _vert() else f"{OW * 2}:{OH * 2}"
    f = f"scale={zs}:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={OW}x{OH}:fps=30,{st['grade']}"
    dt = _captions(caps, b, ws, t0, t1, mode, accent, alert, st["bars"], when)
    if st.get("wipe") and b.get("_wipe"):              # promo: a show-color panel sweeps across the cut
        dt = [f"drawbox=x='-iw+iw*2*min(1\\,t/0.3)':y=0:w=iw:h=ih:color={accent}:t=fill:enable='lt(t\\,0.3)'"] + dt
    if st.get("whip"):                                   # editorial: a quick horizontal whip into every shot
        dt = ["avgblur=sizeX=110:sizeY=1:enable='lt(t\\,0.07)'", "avgblur=sizeX=45:sizeY=1:enable='between(t\\,0.07\\,0.14)'"] + dt
    if st["dip"]:
        dt += ["fade=t=in:st=0:d=0.3", f"fade=t=out:st={max(0, nfr / FPS - 0.35):.2f}:d=0.35"]
    elif first:
        dt.append("fade=t=in:st=0:d=0.45")
    gmode = mode if caps == "keyword" else ("bottom" if caps == "minimal" else None)
    if gmode:
        grad = tmp / f"grad_{gmode}_{OW}x{OH}.png"; _gradient(grad, gmode)
        fc_ = f"[0:v]{f}null[b0];movie={grad}[g];[b0][g]overlay=0:0:format=auto,{','.join(dt + ['format=yuv420p'])}[v]"
    else:
        fc_ = f"[0:v]{f}{','.join(dt + ['format=yuv420p'])}[v]"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(base), "-filter_complex", fc_, "-map", "[v]", "-frames:v", str(nfr)] + render.ENC + [str(out)]
    for attempt in (cmd, cmd[:4] + ["-threads", "1", "-filter_threads", "1"] + cmd[4:]):
        try:
            run(attempt); return out
        except Exception as e:
            log(f"trailer: a line failed to render ({str(e).splitlines()[0][:80]}), retrying")
    return base                                          # never lose the whole trailer: use the clean shot


def _finish(video: Path, tmp: Path, name: str, tag: str, total: float, cuts: list[float], log=print) -> Path:
    """Light leaks (screen-blended), letterbox and film grain over the whole trailer."""
    st = STYLES[name]; post = []
    if st["bars"] and not _vert():
        post.append(f"drawbox=x=0:y=0:w=iw:h={BAR}:color=black:t=fill,drawbox=x=0:y=ih-{BAR}:w=iw:h={BAR}:color=black:t=fill")
    if st["grain"]:
        post.append(f"noise=alls={st['grain']}:allf=t")
    if st["leaks"] == "none" and not post:
        return video
    fin = tmp / f"final_{tag}.mp4"
    # a whole-file re-encode (not part of a concat), so it can cap the bitrate: film grain would otherwise balloon the file
    enc = [("20" if x == "17" else x) for x in render.ENC] + ["-maxrate", "18M", "-bufsize", "36M"]
    try:
        if st["leaks"] != "none":
            lk = light_leaks(tmp / f"leaks_{name}.mp4", total, cuts, st["leaks"])
            g = f"[0:v]format=gbrp[a];[1:v]format=gbrp[l];[a][l]blend=all_mode=screen:shortest=1[c];[c]{','.join(post + ['format=yuv420p'])}[v]"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(lk), "-filter_complex", g, "-map", "[v]"] + enc + [str(fin)])
        else:
            run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", ",".join(post + ["format=yuv420p"])] + enc + [str(fin)])
        return fin
    except Exception as e:
        log(f"trailer {name}: finishing pass skipped ({str(e).splitlines()[0][:80]})")
        return video


# ---------------------------------------------------------------- footage for one element (overridable for previews)
def _speaker(ctx: dict, k0: int, k1: int) -> int:
    P = len(ctx["proj"].people); lab = ctx["path"][int(k0 / FPS * 10):int(k1 / FPS * 10)]; lab = lab[lab < P]
    return int(np.bincount(lab).argmax()) if len(lab) else 0


def _react_base(ctx: dict, k0: int, k1: int, ra: int) -> tuple[Path, str] | None:
    """The speaker until `ra`, then the other person listening while the voice carries on (a reaction cut)."""
    a = _shot_base(ctx, k0, ra)
    if not a:
        return None
    other = next((i for i in range(len(ctx["proj"].people)) if i != _speaker(ctx, k0, k1)), None)
    b = _shot_base(ctx, ra, k1, pid=ctx["proj"].people[other].id) if other is not None else None
    if not b:
        return _shot_base(ctx, k0, k1)
    out = ctx["tmp"] / f"react_{k0}_{ra}_{k1}.mp4"
    if not out.exists():
        render.concat([a[0], b[0]], out)
    return out, a[1]


def _shot_base(ctx: dict, k0: int, k1: int, pid: str | None = None) -> tuple[Path, str] | None:
    """Clean 1080p footage of the best shot for whoever speaks in [k0, k1) (or for `pid`), and where to put text."""
    key = (k0, k1, pid)
    if key in ctx["shots"]:
        return ctx["shots"][key]
    proj, sync, fc, path = ctx["proj"], ctx["sync"], ctx["fc"], ctx["path"]
    t0, t1 = k0 / FPS, k1 / FPS; P = len(proj.people)
    if pid is None:
        lab = path[int(t0 * 10):int(t1 * 10)]; lab = lab[lab < P]
        pid = proj.people[int(np.bincount(lab).argmax())].id if len(lab) else proj.people[0].id
    opts = multicam._shots_for(proj, pid); shot = crop = None
    cands = opts["primary"] + opts["alts"] + [a for a in proj.edit.angles if a.endswith(":wide")]
    for s in [c for c in cands if c != ctx.get("prev")] + [c for c in cands if c == ctx.get("prev")][:1]:
        # a different angle from the last line when there is one; with a single camera the same angle is fine
        if not file_at(sync, s.split(":")[0], t0, t1):
            continue
        crop = framing.crop(proj, fc, s, t0, t1, out_w=OW, out_h=OH)
        if crop:
            shot = s; break
    if not shot:
        ctx["shots"][key] = None; return None
    ctx["prev"] = shot
    _, kind, ppl = framing.parse(shot); mode = "bottom"
    if kind == "single" and not _vert():
        m, _ = framing.F.median_pos(fc, shot.split(":")[0], ppl[0], t0, t1)
        W = media.probe(proj.cam(shot.split(":")[0]).files[0])["width"]
        fxc = (m[0] * W - crop[0]) / crop[2] if m is not None else 0.6
        mode = "left" if fxc >= 0.5 else "right"
    try:
        base = render.render_segments(proj, sync, ctx["gains"], [{"k0": k0, "k1": k1, "shot": shot, "crop": crop}], ctx["tmp"] / "seg", OW, OH)[0]
    except Exception as e:
        ctx["log"](f"trailer: a line was dropped (footage would not render: {str(e).splitlines()[0][:80]})"); base = None
    ctx["shots"][key] = (base, mode) if base else None
    return ctx["shots"][key]


def _split_base(ctx: dict, k0: int, k1: int) -> Path | None:
    """Speaker on the right, the other person reacting on the left, a thin show-color line between."""
    proj, sync, fc, path, tmp = ctx["proj"], ctx["sync"], ctx["fc"], ctx["path"], ctx["tmp"]
    t0, t1 = k0 / FPS, k1 / FPS; P = len(proj.people)
    if P < 2 or _vert():                                 # side-by-side halves don't fit a 9:16 frame
        return None
    lab = path[int(t0 * 10):int(t1 * 10)]; lab = lab[lab < P]
    spk = int(np.bincount(lab).argmax()) if len(lab) else 0
    halves = []
    for idx in (next(i for i in range(P) if i != spk), spk):
        pid = proj.people[idx].id
        cam = framing.best_camera_for(proj, pid, t0, t1, sync)
        if not cam:
            return None
        x, y, w, h = framing.vertical(proj, fc, cam, pid, t0, t1)
        W = media.probe(proj.cam(cam).files[0])["width"]
        nw = int(round(h * 960 / 1080 / 2)) * 2; cx = x + w / 2
        nx = int(max(0, min(W - nw, cx - nw / 2)))
        halves.append(render.render_segments(proj, sync, ctx["gains"], [{"k0": k0, "k1": k1, "shot": f"{cam}:vertical:{pid}", "crop": [nx, y, nw, h]}],
                                             tmp / "seg", 960, 1080)[0])
    out = tmp / f"split_{k0}_{k1}.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(halves[0]), "-i", str(halves[1]), "-filter_complex",
         f"[0:v][1:v]hstack=inputs=2,drawbox=x=957:y=0:w=6:h=ih:color={ctx['accent']}:t=fill,format=yuv420p[v]", "-map", "[v]"] + render.ENC + [str(out)])
    return out


# ---------------------------------------------------------------- non-footage elements
def _card_bg(tmp: Path, accent: str) -> Path:
    f = tmp / f"cardbg_{accent[2:]}_{OW}x{OH}.png"
    if not f.exists():
        import cv2
        r, g, b = (int(accent[2:][i:i + 2], 16) for i in (0, 2, 4))
        yy, xx = np.mgrid[0:OH, 0:OW].astype(np.float32)
        d = np.sqrt(((xx - OW / 2) / (OW * 0.68)) ** 2 + ((yy - OH * 0.55) / (OH * 0.74)) ** 2)
        glow = np.clip(1 - d, 0, 1) ** 2 * 0.22
        img = np.stack([np.full_like(d, 8) + glow * b, np.full_like(d, 9) + glow * g, np.full_like(d, 13) + glow * r], 2)
        cv2.imwrite(str(f), np.clip(img, 0, 255).astype(np.uint8))
    return f


def _solid_bg(tmp: Path, color: str) -> Path:
    f = tmp / f"solid_{color[2:]}_{OW}x{OH}.png"
    if not f.exists():
        import cv2
        r, g, b = (int(color[2:][i:i + 2], 16) for i in (0, 2, 4))
        cv2.imwrite(str(f), np.full((OH, OW, 3), (b, g, r), np.uint8))
    return f


def _card(el: dict, out: Path, tmp: Path, accent: str, theme: str = "glow") -> Path:
    """Silent text card: question, act, countdown number, topic or closer, in the format's own design:
    glow (dark with a soft color glow), solid (the show color, text sliding in), editorial (black, a color bar, hard type)."""
    n, kind, text, sub = el["n"], el["kind"], el["text"], el["sub"]
    if theme in ("solid", "editorial"):
        bg = _solid_bg(tmp, accent if theme == "solid" else "0x0A0A0C")
        slide = lambda x, d=0.0: f"x='{x}-140*(1-min(1\\,max(0\\,t-{d})/0.28))^2'"
        al = lambda d=0.0: f"alpha='min(1\\,max(0\\,t-{d})/0.18)'"
        dt = []
        if theme == "editorial":
            dt.append(f"drawbox=x=120:y=300:w='min(14\\,t*120)':h=480:color={accent}:t=fill")
        if kind == "number":
            dt.append(f"drawtext=fontfile={SANS}:text='{_esc(text)}':fontsize=360:fontcolor={'white' if theme == 'solid' else accent}:{slide(170)}:y=250:{al()}")
            if sub:
                s2 = _fit(sub, SANS2, 90, _mw(1100))
                dt.append(f"drawtext=fontfile={SANS2}:text='{_esc(sub)}':fontsize={s2}:fontcolor=white:{slide(780, 0.12)}:y=430:{al(0.12)}")
        else:
            font, size = (SANS, 118) if kind in ("question", "topic") else (SANS2, 84)
            lines = _wrap2(text, font, size, _mw(1550)); lh = int(size * 1.08)
            size = min(size, min(_fit(ln, font, size, _mw(1550)) for ln in lines)); y0 = OH // 2 - lh * len(lines) // 2
            for k, ln in enumerate(lines):
                xx = "(w-tw)/2" if theme == "solid" else "190"
                dt.append(f"drawtext=fontfile={font}:text='{_esc(ln)}':fontsize={size}:fontcolor=white:{slide(xx, 0.07 * k)}:y={y0 + k * lh}:{al(0.07 * k)}")
        dt.append(f"fade=t=out:st={max(0, n / FPS - 0.12):.2f}:d=0.12")
        run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(bg), "-vf", ",".join(dt + ["format=yuv420p"]),
             "-frames:v", str(n), "-r", str(FPS)] + render.ENC + [str(out)])
        return out
    rise = lambda y, d=0.0: f"y='{y}+24*(1-min(1\\,max(0\\,t-{d})/0.35))'"
    al = lambda d=0.0: f"alpha='min(1\\,max(0\\,t-{d})/0.25)'"
    dt = []
    if kind == "number":
        dt.append(f"drawtext=fontfile={SANS}:text='{_esc(text)}':fontsize=300:fontcolor={accent}:x=(w-tw)/2:{rise(250)}:{al()}")
        if sub:
            s2 = _fit(sub, SANS2, 76, _mw(1600))
            dt.append(f"drawtext=fontfile={SANS2}:text='{_esc(sub)}':fontsize={s2}:fontcolor=white:x=(w-tw)/2:{rise(620, 0.15)}:{al(0.15)}")
    elif kind == "act":
        spaced = "   ".join(" ".join(wd) for wd in sub.split())
        dt.append(f"drawtext=fontfile={SEMI}:text='{_esc(spaced)}':fontsize=40:fontcolor={accent}:x=(w-tw)/2:{rise(380)}:{al()}")
        s2 = _fit(text.title(), SERIF, 140, _mw(1600))
        dt.append(f"drawtext=fontfile={SERIF}:text='{_esc(text.title())}':fontsize={s2}:fontcolor=white:x=(w-tw)/2:{rise(460, 0.15)}:{al(0.15)}")
    else:
        font, size = (SANS, 120) if kind in ("question", "topic") else (SANS2, 86)
        lines = _wrap2(text, font, size, _mw(1600)); lh = int(size * 1.08)
        size = min(size, min(_fit(ln, font, size, _mw(1600)) for ln in lines))
        y0 = OH // 2 - lh * len(lines) // 2
        for k, ln in enumerate(lines):
            col = accent if (kind == "question" and k == len(lines) - 1) else "white"
            dt.append(f"drawtext=fontfile={font}:text='{_esc(ln)}':fontsize={size}:fontcolor={col}:x=(w-tw)/2:{rise(y0 + k * lh, 0.08 * k)}:{al(0.08 * k)}")
    dt.append(f"fade=t=out:st={max(0, n / FPS - 0.2):.2f}:d=0.2")
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(_card_bg(tmp, accent)), "-vf", ",".join(dt + ["format=yuv420p"]),
         "-frames:v", str(n), "-r", str(FPS)] + render.ENC + [str(out)])
    return out


def _black(el: dict, out: Path) -> Path:
    """A line heard over black, each word appearing as it is said."""
    from .transcribe import is_filler
    t0 = el["k0"] / FPS; n = el["k1"] - el["k0"]
    ws = [(a, w) for a, _, w in el["ws"] if not is_filler(w)]
    lines = _wrap2(" ".join(w for _, w in ws), SERIF, 66, _mw(1500)); f = ImageFont.truetype(SERIF, 66); lh = 80
    dt, i, y = [], 0, OH // 2 - lh * len(lines) // 2
    for ln in lines:
        x = OW / 2 - f.getlength(ln) / 2
        for wd in ln.split():
            ta = max(0.0, ws[i][0] - t0) if i < len(ws) else 0.0; i += 1
            dt.append(f"drawtext=fontfile={SERIF}:text='{_esc(wd)}':fontsize=66:fontcolor=white:x={x:.0f}:y={y + 60}-ascent:alpha='min(1\\,max(0\\,t-{ta:.2f})/0.18)'")
            x += f.getlength(wd + " ")
        y += lh
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={OW}x{OH}:r={FPS}", "-vf", ",".join(dt + ["format=yuv420p"]),
         "-frames:v", str(n)] + render.ENC + [str(out)])
    return out


def _freeze(prev: Path, n: int, out: Path) -> Path:
    """Hold the last frame: white flash, drain the color, slow push."""
    still = out.with_suffix(".png")
    run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.1", "-i", str(prev), "-update", "1", "-frames:v", "1", str(still)])
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(still), "-vf",
         f"scale={OW * 2}:{OH * 2},zoompan=z='1+0.06*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={OW}x{OH}:fps={FPS},"
         f"hue=s=0,eq=contrast=1.15,fade=t=in:st=0:d=0.1:color=white,format=yuv420p", "-frames:v", str(n)] + render.ENC + [str(out)])
    return out


def _gap(n: int, out: Path) -> Path:
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={OW}x{OH}:r={FPS}", "-vf", "format=yuv420p",
         "-frames:v", str(n)] + render.ENC + [str(out)])
    return out


def restore_bites(proj: Project, segs, log=print) -> list[dict] | None:
    """The lines of an approved trailer (outputs.trailer_restore = its job id), found by listening to that trailer and
    matching its words to the episode transcript, in the same order. Captions are written again for those exact lines."""
    jid = (proj.outputs.trailer_restore or "").strip()
    if not jid:
        return None
    src = next(iter(sorted((proj.out_dir.parent / jid).glob("*_Trailer_*.mp4"))), None)
    if src is None:
        log(f"trailer: approved trailer {jid[:8]} not found - picking lines"); return None
    from . import transcribe as T
    norm = lambda w: re.sub(r"[^a-z0-9']", "", w.lower())
    wav = media.extract_audio(str(src), proj.work_dir / "trailer" / f"restore_{jid[:8]}.wav")
    _, x = media.read_wav(wav)
    x = x.astype(np.float32) / (32768.0 if x.dtype == np.int16 else 1.0)
    tw = [norm(w[2]) for s in T.transcribe_array(x, T._model(proj.whisper_model), T.prompt_for(proj)) for w in s["words"]]
    tw = [w for w in tw if w and not T.is_filler(w)]
    ew = [(a, b, norm(w)) for s in segs for a, b, w in s["words"] if norm(w) and not T.is_filler(w)]
    toks = [w for _, _, w in ew]; at = {}
    for k, w in enumerate(toks):
        at.setdefault(w, []).append(k)
    runs, i = [], 0
    while i < len(tw):
        best = (0, -1)
        for k in at.get(tw[i], []):
            n = 0
            while i + n < len(tw) and k + n < len(toks) and tw[i + n] == toks[k + n]:
                n += 1
            if n > best[0]:
                best = (n, k)
        if best[0] >= 3:
            runs.append((best[1], best[1] + best[0] - 1)); i += best[0]
        else:
            i += 1
    bites = []
    for k0, k1 in runs:                                  # pieces of one line split by a misheard word join up again
        if bites and -0.5 <= ew[k0][0] - bites[-1]["end"] < 3.0:    # one approved line heard as two pieces: keep it whole
            bites[-1]["end"] = ew[k1][1] + 0.35; continue
        bites.append({"start": max(0.0, ew[k0][0] - 0.25), "end": ew[k1][1] + 0.35})
    if len(bites) < 2:
        log("trailer: could not match the approved trailer's lines - picking lines"); return None
    said = lambda b: " ".join(w for a, e, w in ((a, e, w) for s in segs for a, e, w in s["words"]) if b["start"] <= a < b["end"])
    lines = "\n".join(f"{j}: {said(b)}" for j, b in enumerate(bites))
    item = {"type": "object", "additionalProperties": False, "required": ["i", "lead", "serif", "big"],
            "properties": {"i": {"type": "integer"}, "lead": llm._str("2-5 words in small caps from the line that set up the keyword"),
                           "serif": llm._str("2-6 words in italics from the line, or empty"), "big": llm._str("the 1-2 word punchline keyword from the line, caps")}}
    r = llm._ask(proj, "On-screen keyword captions for these trailer lines (one per line, words taken from the line):\n" + lines,
                 {"type": "object", "additionalProperties": False, "required": ["caps"], "properties": {"caps": {"type": "array", "items": item}}})
    caps = {int(c["i"]): c for c in (r or {}).get("caps", [])}
    for j, b in enumerate(bites):
        ws = said(b).split(); c = caps.get(j) or {}
        b.update({"lead": c.get("lead") or " ".join(ws[:3]).upper(), "serif": c.get("serif", ""),
                  "big": c.get("big") or (max(ws, key=len).strip(".,?!").upper() if ws else "")})
    log(f"trailer: re-used the {len(bites)} lines of the approved trailer {jid[:8]}")
    return bites


def pick(proj: Project, segs, path, removals) -> list[dict]:
    """The trailer's lines (cached in trailer/bites.json; re-picked when the producer's notes change)."""
    LOG = print
    tmp = proj.work_dir / "trailer"; tmp.mkdir(exist_ok=True)
    meta = tmp / "bites.json"; nf = tmp / "bites_notes.txt"; notes = (proj.outputs.trailer_notes or "") + (f"|restore2:{proj.outputs.trailer_restore}" if proj.outputs.trailer_restore else "")
    if meta.exists() and (nf.read_text() if nf.exists() else "") != notes:
        meta.unlink()
    nf.write_text(notes)
    if meta.exists():
        return json.loads(meta.read_text())
    lines = llm.transcript_lines(proj, segs, path)
    bites = llm.pick_trailer(proj, lines, removals) or _fallback_bites(proj, segs, removals)
    meta.write_text(json.dumps(bites, indent=1))
    return bites


def build(proj: Project, sync, fc, path, segs, gains, final_audio: Path, removals, log=print, looks: list[dict] | None = None) -> list[Path]:
    """One trailer per requested look ({"flow", "style", "captions"}); footage renders are shared between looks."""
    from . import flows
    global OW, OH
    OW, OH = (1080, 1920) if proj.out_size[1] > proj.out_size[0] else (1920, 1080)
    tmp = proj.work_dir / "trailer"; tmp.mkdir(exist_ok=True)
    looks = list(looks or proj.outputs.trailer_styles or [{"flow": "classic"}])
    LOG = log
    meta = tmp / "bites.json"
    lines = None
    nf = tmp / "bites_notes.txt"                         # new producer's notes: pick the lines again
    notes = (proj.outputs.trailer_notes or "") + (f"|restore2:{proj.outputs.trailer_restore}" if proj.outputs.trailer_restore else "")
    if meta.exists() and (nf.read_text() if nf.exists() else "") != notes:
        meta.unlink()
    nf.write_text(notes)
    if meta.exists():
        bites = json.loads(meta.read_text())
    else:
        bites = restore_bites(proj, segs, LOG)
        if not bites:
            lines = llm.transcript_lines(proj, segs, path)
            bites = llm.pick_trailer(proj, lines, removals) or _fallback_bites(proj, segs, removals)
        meta.write_text(json.dumps(bites, indent=1))
    if not bites:
        log("trailer: no usable lines"); return []
    words = [(w[0], w[1], w[2]) for s in segs for w in s["words"]]
    sec = float(proj.outputs.trailer_new_opening or 0)
    mk = tmp / "opening_done.txt"
    if sec > 0 and (mk.read_text() if mk.exists() else "") != str(sec):     # producer: a better opening, the rest stays
        t, n = 0.0, 0
        for b in bites:
            if t >= sec:
                break
            t += float(b["end"]) - float(b["start"]); n += 1
        if 0 < n < len(bites):
            said = lambda b: " ".join(w for a, e, w in words if float(b["start"]) <= a < float(b["end"]))
            item = {"type": "object", "additionalProperties": False, "required": ["start", "end", "lead", "serif", "big"],
                    "properties": {"start": llm._num("start of the line in seconds"), "end": llm._num("end of the line in seconds"),
                                   "lead": llm._str("2-5 words from the line"), "serif": llm._str("2-6 words from the line, or empty"),
                                   "big": llm._str("1-2 word keyword from the line, caps")}}
            r = llm._ask(proj, f"The opening of this vertical trailer for {proj.brand.show_name} feels choppy. Pick {max(1, n - 1)}-{n} new opening "
                         f"lines (about {sec:.0f} s in total) that hook the viewer: each one or two COMPLETE sentences (3.5-7 s), starting at the "
                         f"start of a sentence and ending at the end of one, flowing naturally into the next line of the trailer: "
                         f"\"{said(bites[n])}\". Do not reuse these ranges: {[(round(float(b['start']), 1), round(float(b['end']), 1)) for b in bites]}.\n"
                         f"Transcript:\n{llm.transcript_lines(proj, segs, path)}",
                         {"type": "object", "additionalProperties": False, "required": ["bites"], "properties": {"bites": {"type": "array", "items": item}}})
            new = [b for b in ((r or {}).get("bites") or []) if float(b["end"]) - float(b["start"]) >= 2]
            if new:
                for b in new:
                    b["_new"] = True
                bites = new + bites[n:]
                meta.write_text(json.dumps(bites, indent=1)); mk.write_text(str(sec))
                log(f"trailer: new opening - {len(new)} line(s) in place of the first {n}")
    if not proj.outputs.trailer_restore or any(b.get("_new") for b in bites):    # whole sentences: a line starts where its sentence starts and ends where it ends
        ends = [i for i, w in enumerate(words) if w[2].rstrip()[-1:] in ".?!"]
        for b in bites:
            if b.get("start") is None or (proj.outputs.trailer_restore and not b.get("_new")):
                continue
            st, en = float(b["start"]), float(b["end"])
            prev = [words[i + 1][0] for i in ends if i + 1 < len(words) and st - 2.5 <= words[i + 1][0] <= st + 0.6]
            nxt = [words[i][1] for i in ends if en - 0.6 <= words[i][1] <= en + 3.0]
            if prev:
                b["start"] = max(0.0, min(prev, key=lambda x: abs(x - st)) - 0.1)
            if nxt:
                e_ = min(nxt, key=lambda x: abs(x - en))
                after = [w[0] for w in words if w[0] > e_ - 0.01]
                b["end"] = min(e_ + 0.25, (after[0] - 0.04) if after else e_ + 0.25)    # stop before the next word starts
                b["_hard_end"] = True                    # stop on the sentence: never catch the start of the next word
            first = [a for a, e, w in words if float(b["start"]) <= a < float(b["end"])]
            if first:                                    # no dead air before the first word
                b["start"] = max(float(b["start"]), first[0] - 0.12)
    spoken = lambda b: " ".join(_norm(w) for a, e, w in words if a >= float(b["start"]) - 0.3 and e <= float(b["end"]) + 0.3)
    t_ = 0.0
    for b in bites:                                      # the lines, for the job log (private to the project)
        if b.get("start") is not None:
            log(f"trailer line @{t_:.1f}s [{float(b['start']):.1f}-{float(b['end']):.1f}]: {' '.join(w for a, e, w in words if float(b['start']) - 0.3 <= a and e <= float(b['end']) + 0.3)}")
            t_ += float(b["end"]) - float(b["start"])
    for ex in proj.outputs.trailer_extend or []:        # producer: let this line finish its sentence
        ph = " ".join(_norm(x) for x in str(ex).split())
        for b in bites:
            if b.get("start") is not None and ph and ph in spoken(b):
                en = float(b["end"])
                nxt = [w[1] for w in words if en - 0.3 < w[1] <= en + 12 and w[2].rstrip()[-1:] in ".?!"]
                if nxt:
                    b["end"] = nxt[0] + 0.3; log(f"trailer: line finishes its sentence (+{nxt[0] + 0.3 - en:.1f}s)")
    for tr in proj.outputs.trailer_trim or []:          # producer: end this line just before these words
        ph = [_norm(x) for x in str(tr).split() if _norm(x)]
        for b in bites:
            if b.get("start") is None or not ph:
                continue
            ws_ = [(a, e, _norm(w)) for a, e, w in words if float(b["start"]) - 0.3 <= a < float(b["end"]) + 0.2]
            k = next((i for i in range(len(ws_)) if [w for _, _, w in ws_[i:i + len(ph)]] == ph), None)
            if k is not None and k > 0:
                b["end"] = min(ws_[k][0] - 0.02, ws_[k - 1][1] + 0.35); b["_hard_end"] = True; log(f"trailer: a line ends before \"{tr}\" as asked")
    for cut in proj.outputs.trailer_cut or []:           # producer: {"said": phrase, "near": seconds into the trailer} - drop that one line
        ph = " ".join(_norm(x) for x in str(cut.get("said", "")).split()); near = float(cut.get("near", 0) or 0)
        t, best = 0.0, None
        for k, b in enumerate(bites):
            if b.get("start") is None:
                continue
            if ph and ph in spoken(b) and (best is None or abs(t - near) < best[0]):
                best = (abs(t - near), k)
            t += float(b["end"]) - float(b["start"])
        if best is not None:
            log(f"trailer: took out the line at about {near:.0f}s as asked"); bites = bites[:best[1]] + bites[best[1] + 1:]
    for ad in proj.outputs.trailer_add or []:            # producer: add a moment by its words, as whole sentences
        toks = [_norm(x) for x in str(ad.get("said", "")).split() if _norm(x)]
        nz = [_norm(w) for _, _, w in words]
        hit = None
        for i in range(len(nz)):                         # every word of the phrase within a short stretch, in order
            if toks and nz[i] == toks[0]:
                j, k = i, 1
                while k < len(toks) and j < i + len(toks) * 3:
                    j += 1
                    if j < len(nz) and nz[j] == toks[k]:
                        k += 1
                if k == len(toks):
                    hit = (i, j); break
        if hit is None:                                  # looser: the stretch that holds the most of the phrase's words
            want = set(toks); best = (0, None)
            for i in range(len(nz)):
                if nz[i] in want:
                    sc = len(want & set(nz[max(0, i - 12):i + 12]))
                    if sc > best[0]:
                        best = (sc, i)
            if best[1] is not None and best[0] >= max(2, (len(want) + 1) // 2):
                hit = (best[1], best[1])
            for i in range(len(nz)):                     # (job log, private: where the key words were heard)
                if toks and nz[i] == max(toks, key=len):
                    log(f"trailer: heard near {words[i][0]:.0f}s: {' '.join(w for _, _, w in words[max(0, i - 12):i + 12])}")
        if hit is None:
            log(f"trailer: could not find \"{ad.get('said')}\" to add"); continue
        i, j = hit
        while not ad.get("exact") and i > 0 and words[i - 1][2].rstrip()[-1:] not in ".?!" and words[hit[0]][0] - words[i - 1][0] < 6:
            i -= 1
        while not ad.get("exact") and j < len(words) - 1 and words[j][2].rstrip()[-1:] not in ".?!" and words[j][1] - words[hit[1]][1] < 6:
            j += 1
        after = words[j + 1][0] - 0.04 if j + 1 < len(words) else words[j][1] + 0.25
        nb = {"start": max(0.0, words[i][0] - 0.12), "end": min(words[j][1] + 0.25, after), "_hard_end": True, "big": ""}
        at = int(ad.get("at", -1))
        pos = len([b for b in bites if b.get("start") is not None]) if at < 0 else at
        bites = bites[:pos] + [nb] + bites[pos:]
        log(f"trailer: added the \"{ad.get('said')}\" moment ({nb['end'] - nb['start']:.1f}s) as line {pos + 1}")
    for rw in proj.outputs.trailer_words or []:          # the producer's wording for a caption
        m = str(rw.get("match", "")).strip().upper()
        ph = " ".join(_norm(x) for x in str(rw.get("said", "")).split())    # or by words spoken in the line
        for b in bites:
            sp = " ".join(_norm(w) for a, e, w in words if a >= float(b.get("start") or 0) - 0.3 and e <= float(b.get("end") or 0) + 0.3) if ph else ""
            if (m and str(b.get("big", "")).strip().upper() == m) or (ph and ph in sp):
                b.update({k: rw[k] for k in ("lead", "big", "serif") if k in rw}); b["_fixed"] = True
    if proj.outputs.trailer_all_words:
        for b in bites:
            b["_all"] = True
    if OH > OW:                                          # 9:16: captions are the exact words said, in order, around the highlighted word
        from .transcribe import is_filler
        for b in bites:
            if b.get("start") is None or b.get("_fixed"):
                continue
            sp = [w.strip() for a, e, w in words if float(b["start"]) - 0.05 <= a < float(b["end"]) and not is_filler(w) and w.strip()]
            nz = [_norm(w) for w in sp]
            if not sp:
                continue
            bw = [_norm(x) for x in str(b.get("big", "")).split() if _norm(x)]
            i = next((k for k in range(len(nz)) if bw and nz[k:k + len(bw)] == bw), None)
            if i is None:                                # the keyword isn't said word for word: use the strongest word that is
                i = max(range(len(sp)), key=lambda k: len(nz[k])); bw = [nz[i]]
            j = i + len(bw)
            b["lead"] = " ".join(sp[max(0, i - 5):i]); b["big"] = " ".join(sp[i:j]).strip(".,?!").upper()
            b["serif"] = " ".join(sp[j:j + 6]).rstrip(",")
    drop = [" ".join(_norm(x) for x in str(p).split()) for p in (proj.outputs.trailer_exclude or []) if str(p).strip()]
    if drop:                                             # lines the producer took out
        def said(b):
            return " ".join(_norm(w) for a, e, w in words if a >= float(b["start"]) - 0.3 and e <= float(b["end"]) + 0.3)
        keep_b = [b for b in bites if b.get("start") is None or not any(d in said(b) for d in drop)]
        if len(keep_b) < len(bites):
            log(f"trailer: left out {len(bites) - len(keep_b)} line(s) as asked")
        bites = keep_b
    _, x16 = media.read_wav(proj.work_dir / "audio" / "master16.wav")
    nn = len(x16) // 160; db100 = 10 * np.log10((x16[:nn * 160].reshape(nn, 160) ** 2).mean(1) + 1e-12)
    snap = lambda b: _snap(b, words, db100) if b.get("start") is not None and b.get("end") is not None else None
    accent, alert = _hex(proj.brand.accent), _hex(proj.brand.alert)
    ctx = {"proj": proj, "sync": sync, "fc": fc, "gains": gains, "path": path, "tmp": tmp, "log": log, "accent": accent, "shots": {}}
    outs = []
    for lk in looks:
        flow = lk.get("flow", "classic") if lk.get("flow", "classic") in flows.FLOWS else "classic"
        look, cap0, _, _ = flows.IDENTITY[flow]                  # each format has its own look unless one is chosen
        name = lk.get("style") if lk.get("style") in STYLES else look; st = STYLES[name]
        caps = lk.get("captions") if lk.get("captions") in CAPTIONS else (cap0 if name == look else st["captions"])
        if flow != "classic" and lines is None:
            lines = llm.transcript_lines(proj, segs, path)
        els = flows.elements(flow, flows.plan(proj, flow, lines or "", segs, removals, bites, tmp), snap)
        out = render_flow(ctx, els, flow, name, caps, final_audio, accent, alert, proj.out_dir, f"{proj.name}_Trailer", fc, sync)
        if out:
            outs.append(out)
    return outs


def render_flow(ctx: dict, els: list[dict], flow: str, name: str, caps: str, final_audio: Path, accent: str, alert: str,
                out_dir: Path, stem: str, fc=None, sync=None) -> Path | None:
    """Render one trailer: every element in the look, title card, light leaks/finish, voice + music."""
    from . import flows
    proj, tmp, log = ctx["proj"], ctx["tmp"], ctx["log"]; st = STYLES[name]; tag = f"{flow}_{name}_{caps}"
    clips, voice, starts, t = [], [], [], 0.0               # voice: (k0, k1) for speech, int frames for silence
    for j, el in enumerate(els):
        o = tmp / f"{tag}_{j:02d}.mp4"
        try:
            if el["t"] in ("shot", "split"):
                base, mode = None, "bottom"
                if el["t"] == "split":
                    base = _split_base(ctx, el["k0"], el["k1"])
                if base is None:
                    sb = (_react_base(ctx, el["k0"], el["k1"], el["react_at"]) if el.get("react_at") else None) or _shot_base(ctx, el["k0"], el["k1"])
                    if not sb:
                        continue
                    base, mode = sb
                c = "flash" if el.get("hit") else caps
                br = proj.brand; bb = dict(el["b"])
                if el.get("status") is not None:
                    bb["_status"] = (br.guest_line or "", el["status"] or br.guest_subline or "")
                if el.get("opener"):
                    bb["_opener"] = ("THIS WEEK ON", br.show_name)
                if el.get("guest_super"):
                    bb["_super"] = (br.guest_line or "", br.guest_subline or "")
                if el.get("wipe"):
                    bb["_wipe"] = True
                clip = _bite(base, o, el["k1"] - el["k0"], st, c, bb, el["ws"], el["k0"] / FPS, el["k1"] / FPS, mode, accent, alert,
                             not clips and not st["dip"], tmp, log)
                voice.append((el["k0"], el["k1"], bool(el.get("cliff"))))
            elif el["t"] == "black":
                clip = _black(el, o); voice.append((el["k0"], el["k1"], False))
            elif el["t"] == "card":
                clip = _card(el, o, tmp, accent, flows.IDENTITY[flow][2]); voice.append(el["n"])
            elif el["t"] == "freeze":
                if not clips:
                    continue
                clip = _freeze(clips[-1], el["n"], o); voice.append(el["n"])
            else:
                clip = _gap(el["n"], o); voice.append(el["n"])
        except Exception as e:
            log(f"trailer {flow}: element {j + 1} skipped ({str(e).splitlines()[0][:100]})"); continue
        starts.append(t); clips.append(clip)
        t += ((voice[-1][1] - voice[-1][0]) if isinstance(voice[-1], tuple) else voice[-1]) / FPS
    if not clips:
        log(f"trailer {flow}: nothing could be rendered"); return None
    title_at = t; total = t + 3.0
    card = title_card(proj, fc, sync, tmp, name)
    video = _finish(render.concat(clips + [card], tmp / f"video_{tag}.mp4"), tmp, name, tag, total, starts[1:] + [title_at], log)
    # voice track: speech pieces and silences in order
    parts, labels = [], []
    for i, v in enumerate(voice):
        if isinstance(v, tuple):
            a, b, cliff = v
            fo = 0.012 if cliff else 0.05               # the cliffhanger stops dead
            parts.append(f"[0:a]atrim=start_sample={a*SR//FPS}:end_sample={b*SR//FPS},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,"
                         f"afade=t=out:st={(b-a)/FPS-fo:.3f}:d={fo}[s{i}];")
        else:
            parts.append(f"aevalsrc=0:d={v / FPS:.4f}:s={SR}[s{i}];")
        labels.append(f"[s{i}]")
    vw = tmp / f"voice_{tag}.wav"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(final_audio), "-filter_complex",
         "".join(parts) + "".join(labels) + f"concat=n={len(labels)}:v=0:a=1,aformat=channel_layouts=mono[aout]",
         "-map", "[aout]", "-ar", str(SR), "-c:a", "pcm_s16le", str(vw)])
    mix = tmp / f"mix_{tag}.wav"
    music = None
    lib = getattr(proj, "music_library", None) or {}
    kind = flows.IDENTITY[flow][3]
    mood = {"epic": "trailer", "tension": "trailer", "ambient": "emotional", "upbeat": "promo", "beat": "promo", "pulse": "promo"}.get(kind, "trailer")
    if proj.outputs.trailer_music and (lib.get(mood) or lib.get("trailer")):     # a real song from the studio's library wins
        songs = lib.get(mood) or lib["trailer"]
        import zlib
        song = songs[zlib.crc32(f"{proj.name}:{flow}".encode()) % len(songs)]
        music = tmp / f"music_{tag}.wav"
        cut = (el_at := [starts[i] for i, el in enumerate(els[:len(starts)]) if el["t"] == "freeze"]) and el_at[0]
        silence = f",volume=enable='between(t\\,{cut:.2f}\\,{title_at:.2f})':volume=0" if cut else ""     # dead air on a cliffhanger
        run(["ffmpeg", "-v", "error", "-y", "-i", song, "-af",
             f"atrim=0:{total:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.4,afade=t=out:st={max(0, total - 1.8):.2f}:d=1.8{silence},"
             f"loudnorm=I=-18:TP=-2,aresample={SR}", "-ac", "2", str(music)])
    elif proj.outputs.trailer_music:                     # otherwise each format's own generated music
        mf = tmp / f"music_{tag}.wav"
        el_at = lambda pred: [starts[i] for i, el in enumerate(els[:len(starts)]) if pred(el)]
        if kind == "beat":
            music = Path(score.beat_score(mf, total, flows.BPM, (el_at(lambda e: e.get("hero")) or [title_at])[0], title_at))
        elif kind == "tension":
            pic = (el_at(lambda e: e["t"] != "black") or [0.0])[0]
            cliff = (el_at(lambda e: e["t"] == "freeze") or [title_at])[0]
            music = Path(score.tension_score(mf, total, pic, cliff, title_at))
        elif kind == "upbeat":
            music = Path(score.upbeat_score(mf, total, title_at))
        elif kind == "ambient":
            music = Path(score.ambient_score(mf, total, el_at(lambda e: e["t"] == "card"), title_at))
        elif kind == "pulse":
            music = Path(score.pulse_score(mf, total, el_at(lambda e: e["t"] == "card" and e.get("kind") == "number"), title_at))
        else:
            music = Path(score.trailer_score(starts + [title_at], mf, title_seconds=3.0))
    # sound design: booms on the big cuts and cliffhangers, a riser into the first line, swooshes on wipes
    sfx_ev = []
    for i, el in enumerate(els[:len(starts)]):
        if el.get("boom") and el["t"] == "gap":
            sfx_ev.append(("boom", starts[i]))
        elif el.get("boom") and i + 1 < len(starts):
            sfx_ev.append(("boom", starts[i + 1]))
        if el.get("wipe"):
            sfx_ev.append(("whoosh", starts[i]))
    sfx_ev.append(("boom", title_at))
    sfx = tmp / f"sfx_{tag}.wav"; score.sfx_track(sfx, total, sfx_ev, riser_to=starts[1] if flow == "podcast" and len(starts) > 1 else None)
    drops = [(starts[i] - 0.35, starts[i] + (((voice[i][1] - voice[i][0]) / FPS) if isinstance(voice[i], tuple) else voice[i] / FPS))
             for i, el in enumerate(els[:len(starts)]) if el.get("emotional") or el["t"] == "gap" or el.get("cliff")]
    if music and drops:                                  # the music falls away under the big moments and on cliffhangers
        expr = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in drops)
        dm = tmp / f"music_{tag}_drops.wav"
        run(["ffmpeg", "-v", "error", "-y", "-i", str(music), "-af", f"volume='if({expr},0.12,1)':eval=frame", str(dm)]); music = dm
    if music:
        ml = float(proj.outputs.trailer_music_level or 1.0)     # producer: music quieter (<1) or louder under the voices
        lift = starts[min(len(starts) - 1, max(1, round(len(starts) * 0.78)))]
        run(["ffmpeg", "-v", "error", "-y", "-i", str(vw), "-i", str(music), "-filter_complex",
             f"[0:a]aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},asplit[v1][key];"
             # a cinematic build: the music starts low and rises steadily to the title, always under the voices
             f"[1:a]volume='{ml:.3f}*if(lt(t,{title_at:.2f}),0.32+0.68*pow(t/{max(title_at, 1):.2f},1.6),0.95)':eval=frame[m];"
             f"[m][key]sidechaincompress=threshold=0.03:ratio=3:attack=90:release=350:makeup=1[md];"
             f"[v1][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
             "-map", "[a]", "-ar", str(SR), "-c:a", "pcm_s16le", str(mix)])
    else:
        run(["ffmpeg", "-v", "error", "-y", "-i", str(vw), "-af", f"apad=whole_dur={total:.3f},aformat=channel_layouts=stereo", "-c:a", "pcm_s16le", str(mix)])
    mixed = tmp / f"mix2_{tag}.wav"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(mix), "-i", str(sfx), "-filter_complex",
         "[1:a]aformat=channel_layouts=stereo,volume=0.55[s];[0:a][s]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[a]",
         "-map", "[a]", "-ar", str(SR), "-c:a", "pcm_s16le", str(mixed)]); mix = mixed
    label = f"{flows.FLOWS[flow].replace(' ', '')}_{STYLES[name]['label']}" + ("" if caps == st["captions"] else f"_{caps.title()}")
    out = out_dir / f"{stem}_{label}.mp4"
    render.mux(video, mix, out)
    log(f"trailer {flows.FLOWS[flow]} / {STYLES[name]['label']} ({caps}): {len(clips)} parts, {total:.1f}s -> {out.name}")
    return out


def _gradient(path: Path, mode: str):
    if path.exists():
        return
    import cv2
    g = np.zeros((OH, OW, 4), np.uint8)
    if mode == "bottom":
        top = OH * 0.52
        a = np.clip((np.arange(OH) - top) / (OH - top), 0, 1) ** 1.3 * 200; g[:, :, 3] = a[:, None].astype(np.uint8)
    else:
        a = np.clip((OW * 0.6 - np.arange(OW)) / (OW * 0.6), 0, 1) ** 1.4 * 170
        if mode == "right":
            a = a[::-1]
        g[:, :, 3] = a[None, :].astype(np.uint8)
    cv2.imwrite(str(path), g)


def title_card(proj: Project, fc, sync, tmp: Path, style: str = "cinematic") -> Path:
    b = proj.brand; acc = _hex(b.accent)
    wide = next((a for a in proj.edit.angles if a.endswith(":wide")), f"{proj.master.id}:wide")
    t = (proj.limit[0] + proj.limit[1]) / 2 if proj.limit else sync["master"]["duration"] * 0.5
    fa = file_at(sync, wide.split(":")[0], t, t + 1) or (proj.master.files[0], t)
    bg = media.frame_grab(fa[0], fa[1], tmp / "card_bg.png", 1920)
    dy = (OH - 1080) // 2                                # 9:16: the same layout, centred in the taller frame
    main = b.show_name.upper()
    sub = b.show_subtitle.upper()
    mf = SERIF if style == "documentary" else SEMI if style == "thriller" else SANS
    if style == "thriller":
        main = "  ".join(" ".join(wd) for wd in main.split())
    lines = [f"drawtext=fontfile={mf}:text='{_esc(main if style != 'documentary' else b.show_name)}':fontsize={_fit(main, mf, 128, _mw(1700))}:fontcolor=white:x=(w-tw)/2:y={330 + dy}"]
    if sub:
        spaced = "   ".join(" ".join(word) for word in sub.split())      # "O F   P R O   A T H L E T E S"
        lines.append(f"drawtext=fontfile={SEMI}:text='{_esc(spaced)}':fontsize={_fit(spaced, SEMI, 40, _mw(1600))}:fontcolor={'white' if style in ('network', 'bright') else acc}:x=(w-tw)/2:y={480 + dy}")
    lines.append(f"drawbox=x=(iw-240)/2:y={560 + dy}:w=240:h=4:color=white@0.8:t=fill")
    if b.episode_label:
        el = b.episode_label.strip(); el = f"Episode {el}" if el.isdigit() else el            # "1" -> "EPISODE 1"
        lines.append(f"drawtext=fontfile={SEMI}:text='{_esc(el.upper())}':fontsize=44:fontcolor=white@0.9:x=(w-tw)/2:y={610 + dy}")
    if b.guest_line:
        lines.append(f"drawtext=fontfile={SANS}:text='{_esc(b.guest_line.upper())}':fontsize={_fit(b.guest_line.upper(), SANS, 76, _mw(1600))}:fontcolor=white:x=(w-tw)/2:y={675 + dy}")
    if b.guest_subline:
        lines.append(f"drawtext=fontfile={MED}:text='{_esc(b.guest_subline)}':fontsize=40:fontcolor=white@0.85:x=(w-tw)/2:y={775 + dy}")
    tune = (getattr(proj.outputs, "promo_tagline", "") or "").strip().upper()
    if style == "doac":                                  # podcast trailer: where to watch, quietly
        t_ = "  ".join(" ".join(x) for x in (tune or "FULL EPISODE OUT NOW").split())
        lines.append(f"drawtext=fontfile={SEMI}:text='{_esc(t_)}':fontsize={_fit(t_, SEMI, 34, _mw(1600))}:fontcolor={acc}:x=(w-tw)/2:y={880 + dy}")
    elif style == "network":                             # promo: the tune-in line, big and boxed
        t_ = tune or "WATCH THE FULL EPISODE"
        lines.append(f"drawtext=fontfile={SANS2}:text='{_esc(t_)}':fontsize={_fit(t_, SANS2, 56, _mw(1500))}:fontcolor={acc}:x=(w-tw)/2:y={870 + dy}:box=1:boxcolor=white:boxborderw=18")
    out = tmp / f"card_{style}_{OW}x{OH}.mp4"
    fin = "fade=t=in:st=0:d=0.12" if style == "hype" else "fade=t=in:st=0:d=0.6" if style == "documentary" else "fade=t=in:st=0:d=0.35"
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(bg), "-filter_complex",
         f"[0:v]scale={OW}:{OH}:force_original_aspect_ratio=increase,crop={OW}:{OH},gblur=sigma=28,eq=brightness=-0.22:saturation=0.75,"
         + {"network": f"drawbox=x=0:y=0:w=iw:h=ih:color={acc}@0.9:t=fill,", "doac": "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.86:t=fill,",
            "bright": f"drawbox=x=0:y=0:w=iw:h=ih:color={acc}@0.88:t=fill,", "editorial": f"drawbox=x=0:y=0:w=iw:h=ih:color=0x0A0A0C@0.9:t=fill,drawbox=x=56:y=300:w=14:h=480:color={acc}:t=fill,",
            "thriller": "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.8:t=fill,"}.get(style, "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.35:t=fill,")
         + ",".join(lines) + f",{fin},fade=t=out:st=2.4:d=0.6,format=yuv420p[v]",
         "-map", "[v]", "-frames:v", "90", "-r", str(FPS)] + render.ENC + [str(out)])
    return out


def _cut_from_edit(proj: Project, direct, a: float, e: float, out: Path) -> Path:
    """Render just [a, e) of the episode timeline (seconds) straight from the camera files, with the edit's
    shots, framing, color and timeline sound - no need for the finished episode."""
    from . import render
    sy, gains, edl_r, tl_audio, W, H = direct
    ka, ke = int(round(a * FPS)), int(round(e * FPS))
    sub, c = [], 0
    for sg in edl_r:
        n = sg["k1"] - sg["k0"]
        lo, hi = max(ka, c), min(ke, c + n)
        if hi > lo:
            d = {k: v for k, v in sg.items() if k not in ("tag", "tags")}
            d["k0"] = sg["k0"] + (lo - c); d["k1"] = d["k0"] + (hi - lo)
            sub.append(d)
        c += n
        if c >= ke:
            break
    files = render.render_segments(proj, sy, gains, sub, out.parent / "seg", W, H)
    video = render.concat(files, out.with_name(out.stem + "_v.mp4"))
    aud = out.with_name(out.stem + "_a.wav")
    run(["ffmpeg", "-v", "error", "-y", "-i", str(tl_audio), "-af",
         f"atrim=start_sample={ka * render.SR // FPS}:end_sample={ke * render.SR // FPS},asetpts=PTS-STARTPTS", str(aud)])
    return render.mux(video, aud, out)


def build_vertical(proj: Project, path, segs, removals, episode: Path | None, keep, log=print, direct=None) -> list[Path]:
    """A 9:16 trailer for a show filmed vertically: the same best moments the trailer would use, cut from the
    finished vertical episode (its color, sound and framing), then given the reels editorial treatment (kinetic
    captions, layouts, brand colors) - native vertical instead of a horizontal design squeezed to fit."""
    from . import deliver, reels
    tmp = proj.work_dir / "trailer_v"; tmp.mkdir(exist_ok=True)
    meta = proj.work_dir / "trailer" / "bites.json"; meta.parent.mkdir(exist_ok=True)
    if meta.exists():
        bites = json.loads(meta.read_text())
    else:
        bites = restore_bites(proj, segs, log)
        if not bites:
            lines = llm.transcript_lines(proj, segs, path)
            bites = llm.pick_trailer(proj, lines, removals) or _fallback_bites(proj, segs, removals)
        meta.write_text(json.dumps(bites, indent=1))
    spans = []
    for b in bites:
        if b.get("start") is None or b.get("end") is None:
            continue
        a, e = deliver.map_time(float(b["start"]) - 0.15, keep), deliver.map_time(float(b["end"]) + 0.25, keep)
        if a is not None and e is not None and e - a > 1.0:
            spans.append((a, e))
    if not spans:
        log("trailer: no usable lines"); return []
    parts = []
    for i, (a, e) in enumerate(spans[:9]):
        f = tmp / f"bite_{i:02d}.mp4"
        srcf, ss = (str(episode), a) if episode is not None else (str(_cut_from_edit(proj, direct, a, e, tmp / f"raw_{i:02d}.mp4")), 0.0)
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss:.3f}", "-i", srcf, "-t", f"{e - a:.3f}",
             "-vf", "fps=30,setsar=1,format=yuv420p", "-af", "afade=t=in:d=0.04,afade=t=out:st=" + f"{max(0, e - a - 0.08):.3f}:d=0.08",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(f)])
        parts.append(f)
    lst = tmp / "list.txt"; lst.write_text("".join(f"file '{p}'\n" for p in parts))
    src = tmp / "bites.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(src)])
    B = proj.brand
    kit = {"show_name": B.show_name, "accent": B.accent, "secondary": B.secondary, "ink": B.ink, "paper": B.paper,
           "highlight": B.highlight, "fonts": B.fonts}
    name = f"{proj.name}_Trailer"
    r = reels.run(str(src), tmp / "reel", tmp / "out", name, {"caption_style": "editorial", "settings": {"music": False}}, kit,
                  whisper_model=proj.whisper_model, log=log)
    f = (r.get("outputs") or {}).get("reel")
    if f and proj.outputs.trailer_music:                 # the trailer's own cinematic score (same as the classic trailer)
        starts, t = [], 0.0
        for p in parts:
            starts.append(t); t += float(media.probe(str(p))["duration"])
        total = float(media.probe(f)["duration"])
        mf = Path(score.trailer_score(starts + [max(t, total - 0.5)], tmp / "score.wav", title_seconds=3.0))
        lift = starts[min(len(starts) - 1, max(1, round(len(starts) * 0.78)))]
        out = proj.out_dir / Path(f).name
        run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-i", str(mf), "-filter_complex",
             f"[0:a]aformat=channel_layouts=stereo,asplit[v1][key];"
             f"[1:a]volume='if(gte(t,{lift-0.2:.2f}),0.7,1)':eval=frame[m];"
             f"[m][key]sidechaincompress=threshold=0.03:ratio=3:attack=90:release=350:makeup=1[md];"
             f"[v1][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-movflags", "+faststart", str(out)])
        f = str(out)
    elif f:
        out = proj.out_dir / Path(f).name; shutil.copy(f, out); f = str(out)
    log(f"trailer: vertical 9:16 from {len(parts)} moments")
    return [Path(f)] if f else []
