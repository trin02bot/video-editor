"""Vertical 9:16 shorts in the style of network talk-show clips: one continuous take per clip (cuts only
between camera angles on speaker changes), a hook title up top, a name tag as the clip opens, word-by-word
captions lit in the show's accent color, clean broadcast audio at -14 LUFS."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import framing, llm, media, render, speakers
from .config import Project
from .media import FPS, SR, run

FONT_DIR = Path(__file__).parent / "fonts"
F_HEAD = str(FONT_DIR / "Inter-ExtraBold.otf")
F_TITLE = str(FONT_DIR / "Inter-Black.otf")
F_NAME = str(FONT_DIR / "Inter-ExtraBold.otf")
F_SUB = str(FONT_DIR / "Inter-SemiBold.otf")
SMALL = {'a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'by', 'of', 'in', 'so', 'is', 'vs'}


def titlecase(t: str) -> str:
    ws = t.split()
    return " ".join(w.lower() if i and w.lower() in SMALL else (w if any(c.isupper() for c in w[1:]) else w[:1].upper() + w[1:])
                    for i, w in enumerate(ws))


def _wrap(text, font, size, maxw):
    f = ImageFont.truetype(font, size); lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if f.getlength(t) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    return lines


def _hex(h: str) -> tuple[int, int, int]:
    h = (h or "#2F8BFF").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (47, 139, 255)


def _shadowed(W, H, draw_fn, blur=10, alpha=170):
    """Draw text twice: a blurred dark copy (soft drop shadow) under the crisp one."""
    from PIL import ImageFilter
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); draw_fn(ImageDraw.Draw(sh), (0, 0, 0, alpha), 0, 4)
    im = sh.filter(ImageFilter.GaussianBlur(blur)); draw_fn(ImageDraw.Draw(im), None, 0, 0)
    return im


def headline_png(text: str, out: Path, accent=(47, 139, 255)) -> Path:
    """Talk-show hook title for the top of the frame: bold white, soft shadow, accent rule above it."""
    text = titlecase(text); fsz = 74
    while len(_wrap(text, F_TITLE, fsz, 920)) > 3 and fsz > 44:
        fsz -= 4
    lines = _wrap(text, F_TITLE, fsz, 920); f = ImageFont.truetype(F_TITLE, fsz); lh = int(fsz * 1.14)
    W, top = 1080, 40; H = top + 34 + lh * len(lines) + 30

    def draw(d, col, dx, dy):
        if col is None:
            d.rounded_rectangle([W / 2 - 60, top, W / 2 + 60, top + 10], radius=5, fill=accent + (255,))
        for i, l in enumerate(lines):
            d.text(((W - f.getlength(l)) / 2 + dx, top + 34 + i * lh + dy), l, font=f, fill=col or (255, 255, 255, 255))
    _shadowed(W, H, draw).save(out)
    return out


def nametag_png(name: str, sub: str, out: Path, st: dict) -> Path:
    """Lower-third name tag shown as the clip opens: the episode's name-tag style at vertical-video size."""
    from .titles import _rgb
    fn = ImageFont.truetype(F_NAME, 50); fs = ImageFont.truetype(F_SUB, 30)
    sub = sub.strip(); tw = int(max(fn.getlength(name), fs.getlength(sub.upper()) if sub else 0)); px = 34
    W, H = tw + 2 * px + 14, 74 + (46 if sub else 0) + 22
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=18, fill=_rgb(st["box"], (12, 12, 14)) + (int(255 * float(st["box_opacity"])),))
    d.rounded_rectangle([0, 0, 12, H - 1], radius=6, fill=_rgb(st["accent"], (47, 139, 255)) + (255,))
    d.text((px + 12, 16), name, font=fn, fill=_rgb(st["name_color"]) + (255,))
    if sub:
        d.text((px + 12, 80), sub.upper(), font=fs, fill=_rgb(st["sub_color"], (47, 139, 255)) + (255,))
    im.save(out)
    return out


def vignette_png(out: Path) -> Path:
    """Dark fades top and bottom so titles and captions stay legible on any shot."""
    if out.exists():
        return out
    y = np.arange(1920, dtype=np.float32)
    a = np.maximum(np.clip((520 - y) / 520, 0, 1) ** 1.6 * 150, np.clip((y - 1180) / 740, 0, 1) ** 1.5 * 165)
    im = np.zeros((1920, 1080, 4), np.uint8); im[:, :, 3] = a[:, None].astype(np.uint8)
    Image.fromarray(im, "RGBA").save(out)
    return out


def _merge(ws):
    out = []
    for a, b, w in ws:
        if out and (re.match(r"^'(all|s|re|ll|ve|t|d|m)\b", w) or w.startswith("-") or (w.startswith(".") and len(w) <= 3)):
            out[-1][2] += w; out[-1][1] = b
        elif w.lower().strip(",.") in ("uh", "um") or not w.strip(" ."):
            continue
        else:
            out.append([a, b, w])
    return out


def caption_ass(words, out: Path, accent=(47, 139, 255)) -> Path:
    """Talk-show captions: 1-3 word bursts, white with a heavy outline, the word being said lit in the
    show's accent color and popped slightly larger."""
    G, g = [], []
    for a, b, w in words:
        g.append([a, b, w]); L = len(" ".join(x[2] for x in g))
        if re.search(r"[.?!]$", w) or (w.endswith(",") and len(g) >= 2) or len(g) >= 3 or L >= 14:
            G.append(g); g = []
    if g:
        G.append(g)
    ts = lambda t: "%d:%02d:%05.2f" % (t // 3600, (t % 3600) // 60, max(0, t) % 60)
    acc = "&H00%02X%02X%02X&" % (accent[2], accent[1], accent[0])
    clean = lambda w: re.sub(r"[.,]+$", "", w).replace("{", "(").replace("}", ")")
    ev, prev = [], 0.0
    for gi, x in enumerate(G):
        nxt = G[gi + 1][0][0] - 0.05 if gi + 1 < len(G) else None
        g_end = x[-1][1] + 0.3 if nxt is None or nxt - x[-1][1] >= 0.7 else nxt
        if nxt is not None:
            g_end = min(g_end, nxt)
        for wi, (a, b, w) in enumerate(x):
            s = max(prev, a - 0.05) if wi == 0 else max(prev, a)
            e = x[wi + 1][0] if wi + 1 < len(x) else g_end
            e = max(e, s + 0.05); prev = e
            pop = r"{\fscx88\fscy88\t(0,90,\fscx100\fscy100)}" if wi == 0 else ""
            txt = " ".join((r"{\c%s\fscx108\fscy108}%s{\r}" % (acc, clean(t)) if j == wi else clean(t)) for j, (_, _, t) in enumerate(x))
            ev.append(f"Dialogue: 0,{ts(s)},{ts(e)},Cap,,0,0,0,,{pop}{txt}")
    hdr = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 2\n[V4+ Styles]\n"
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
           "Style: Cap,Inter Black,88,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,6,2,2,70,70,610,1\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    out.write_text(hdr + "\n".join(ev) + "\n")
    return out


def _fallback_clips(proj, path, segs, n, max_s, avoid):
    """Without an LLM: longest single-speaker stretches (guests first), sentence-aligned."""
    P = len(proj.people); a0, a1 = proj.limit or (0, segs[-1]["end"] if segs else 0)
    trn = [t for t in speakers.turns(path, P, a0, a1, 3.0) if 30 <= t[1] - t[0]]
    trn.sort(key=lambda t: (proj.people[t[2]].role == "host", -(t[1] - t[0])))
    out = []
    for t0, t1, sp in trn:
        t1 = min(t1, t0 + max_s)
        if any(not (t1 <= x or t0 >= y) for x, y in avoid + [(c["start"], c["end"]) for c in out]):
            continue
        first = next((s["text"] for s in segs if s["start"] >= t0 - 0.5), "")
        out.append({"headline": " ".join(first.split()[:6]), "start": t0, "end": t1, "why": "longest uninterrupted answer"})
        if len(out) >= n:
            break
    return out


def snap_clip(c, words, max_s):
    ws = [w for w in words if w[0] >= c["start"] - 0.4 and w[1] <= c["end"] + 0.4]
    if not ws:
        return None
    a, b = ws[0][0], ws[-1][1]
    while b - a > max_s and len(ws) > 3:
        ws = ws[:-1]; b = ws[-1][1]
    return a, b


def build(proj: Project, sync, fc, path, segs, gains, final_audio: Path, removals, log=print, on_clip=None,
          viral: bool = False, avoid_extra: list | None = None) -> list[dict]:
    """Regular clips, or (viral=True) clips built around proven hook formats, avoiding the regular ones."""
    out_dir = proj.out_dir / ("viral" if viral else "shorts"); out_dir.mkdir(exist_ok=True)
    meta_f = proj.work_dir / ("viral.json" if viral else "shorts.json")
    words = [(w[0], w[1], w[2]) for s in segs for w in s["words"]]
    if meta_f.exists():
        clips = json.loads(meta_f.read_text())
    else:
        lines = llm.transcript_lines(proj, segs, path)
        if viral:
            avoid = list(removals) + list(avoid_extra or [])
            clips = llm.pick_viral(proj, lines, proj.outputs.viral, proj.outputs.shorts_max_seconds, avoid) \
                or [dict(c, format="Nobody Tells You [Hidden Fact]", headline=f"Nobody Tells You This: {c['headline']}")
                    for c in _fallback_clips(proj, path, segs, proj.outputs.viral, proj.outputs.shorts_max_seconds, avoid)]
        else:
            clips = llm.pick_shorts(proj, lines, proj.outputs.shorts, proj.outputs.shorts_max_seconds, removals) \
                or _fallback_clips(proj, path, segs, proj.outputs.shorts, proj.outputs.shorts_max_seconds, removals)
        meta_f.write_text(json.dumps(clips, indent=1))
    P = len(proj.people); results = []
    for n, c in enumerate(clips, 1):
        try:
            r = _one_short(proj, sync, fc, path, gains, final_audio, words, out_dir, P, n, c, log, "Viral" if viral else "Short")
        except Exception as e:                       # one bad clip never costs the whole edit
            log(f"short {n}: skipped ({str(e).splitlines()[0][:160]})"); continue
        if r:
            results.append(r)
            if on_clip:
                on_clip(list(results))
    return results


def _one_short(proj, sync, fc, path, gains, final_audio, words, out_dir, P, n, c, log, prefix="Short"):
    if True:
        sn = snap_clip(c, words, proj.outputs.shorts_max_seconds)
        if not sn:
            return None
        a, b = sn; a = round((a - 0.1) * FPS) / FPS; b = round((b + 0.3) * FPS) / FPS
        tmp = proj.work_dir / f"{prefix.lower()}{n:02d}"; tmp.mkdir(exist_ok=True)
        edl = []
        for t0, t1, sp in speakers.turns(path, P, a, b, 1.5):
            pid = proj.people[sp].id
            cam = framing.best_camera_for(proj, pid, t0, t1, sync) or proj.master.id
            edl.append({"k0": int(round(t0 * FPS)), "k1": int(round(t1 * FPS)), "shot": f"{cam}:vertical:{pid}",
                        "crop": framing.vertical(proj, fc, cam, pid, t0, t1), "who": sp})
        for i in range(1, len(edl)):
            edl[i]["k0"] = edl[i - 1]["k1"]
        files = render.render_segments(proj, sync, gains, edl, tmp / "seg", 1080, 1920, "eq=contrast=1.05:saturation=0.95,")
        v = render.concat(files, tmp / "v.mp4")
        nf = sum(e["k1"] - e["k0"] for e in edl)
        aw = tmp / "a.wav"
        run(["ffmpeg", "-v", "error", "-y", "-i", str(final_audio), "-af",
             f"atrim=start_sample={edl[0]['k0']*SR//FPS}:end_sample={edl[-1]['k1']*SR//FPS},asetpts=PTS-STARTPTS,"
             f"afade=t=in:d=0.03,afade=t=out:st={nf/FPS-0.06:.3f}:d=0.06,loudnorm=I=-14:TP=-1:LRA=9,aresample={SR},apad,atrim=end={nf/FPS:.4f}",
             "-ac", "2", "-c:a", "pcm_s16le", str(aw)])
        cw = _merge([[x - edl[0]["k0"] / FPS, y - edl[0]["k0"] / FPS, w] for x, y, w in words if a <= (x + y) / 2 < b])
        acc = _hex(proj.brand.accent); dur = nf / FPS
        caption_ass(cw, tmp / "caps.ass", acc); headline_png(c["headline"], tmp / "head.png", acc)
        from . import titles
        who = edl[0]["who"]; lt = titles.style(proj)
        nametag_png(proj.people[who].name, titles.subtitle(proj, who), tmp / "tag.png", lt)
        vig = vignette_png(proj.work_dir / "short_vignette.png"); t_out = min(4.6, dur - 0.5)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", c["headline"]).strip("_")[:40]
        f = out_dir / f"{prefix}{n:02d}_{slug}.mp4"
        loop = lambda p: ["-loop", "1", "-t", f"{dur:.3f}", "-framerate", str(FPS), "-i", str(p)]
        run(["ffmpeg", "-v", "error", "-y", "-i", str(v), "-i", str(aw)] + loop(vig) + loop(tmp / "head.png") + loop(tmp / "tag.png") + ["-filter_complex",
             f"[4:v]format=rgba,fade=t=in:st=0.25:d=0.3:alpha=1,fade=t=out:st={t_out:.2f}:d=0.35:alpha=1[tag];"
             f"[3:v]format=rgba,fade=t=in:st=0:d=0.25:alpha=1[hd];"
             f"[0:v][2:v]overlay=0:0[b];[b][hd]overlay=0:150[c];[c][tag]overlay=60:1430:eof_action=pass,"
             f"ass={tmp/'caps.ass'}:fontsdir={FONT_DIR}[v]", "-map", "[v]", "-map", "1:a",
             "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
             "-shortest", "-movflags", "+faststart", str(f)])
        text = " ".join(w[2] for w in cw)
        log(f"{prefix.lower()} {n}: {nf/FPS:.0f}s  {c['headline']}")
        return {"n": n, "file": str(f), "headline": titlecase(c["headline"]), "start": a, "end": b, "seconds": round(nf / FPS, 1), "text": text,
                "format": c.get("format", ""), "why": c.get("why", "")}
