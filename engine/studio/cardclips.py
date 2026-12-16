"""Hand-picked vertical clips in the "title card" style: the speaker close up, a white card with a two-line title
in the middle of the frame for the whole clip, and quiet white captions (three words at a time) under it.

Unlike shorts.build, the moments aren't chosen by the model: the job says exactly what to cut.
  redo job params: {"only": ["shorts"], "clips": [{
      "title": "Have This Talk\\nBefore Draft Night",
      "parts": [[start, end], ...],            # master-timeline seconds, joined in order
      "shots": [[start, "person"], ...],       # who is on screen from that second on
      "cam": "B",                              # preferred camera (falls back to one that has the shot)
      "fix": {"heard": "correct"}              # caption spellings
  }]}
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import framing, render
from .media import FPS, SR, run
from .shorts import FONT_DIR, _merge

CARD_Y, CARD_H2 = 1074, 242          # top of the card; its height with two lines
F_CARD = str(FONT_DIR / "Inter-ExtraBold.otf")
TRACK = -0.022                        # letter spacing of the card title, in ems
PUNCH = 1.12                         # every other part sits a little closer, so a join reads as a camera change


def card_png(title: str, out: Path) -> Path:
    """Full-frame transparent PNG with the white title card."""
    lines = [x.strip() for x in title.split("\n") if x.strip()]; size = 80
    width = lambda x, z: ImageFont.truetype(F_CARD, z).getlength(x) + TRACK * z * (len(x) - 1)
    while max(width(x, size) for x in lines) > 860 and size > 48:
        size -= 2
    f = ImageFont.truetype(F_CARD, size); lh = round(size * 1.15)
    w = round(max(width(x, size) for x in lines)) + 94; h = lh * len(lines) + 58
    x0, y0 = (1080 - w) // 2, CARD_Y + (CARD_H2 - h) // 2
    im = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([x0, y0, x0 + w - 1, y0 + h - 1], radius=24, fill=(255, 255, 255, 255))
    for i, x in enumerate(lines):
        left = 540 - width(x, size) / 2
        for j, ch in enumerate(x):                    # letter by letter (kerning kept) for the tighter spacing
            d.text((left + f.getlength(x[:j + 1]) - f.getlength(ch) + TRACK * size * j, y0 + 29 + lh * i + lh / 2), ch, font=f, fill=(0, 0, 0, 255), anchor="lm")
    im.save(out)
    return out


def captions(words, out: Path) -> Path:
    """Up to three words at a time, white with a soft shadow, centred under the card."""
    groups, g = [], []
    for a, b, w in words:
        if g and a - g[-1][1] > 0.8:
            groups.append(g); g = []
        g.append((a, b, w))
        if len(g) >= 3 or re.search(r"[.?!,]$", w) or len(" ".join(x[2] for x in g)) >= 18:
            groups.append(g); g = []
    if g:
        groups.append(g)
    ts = lambda t: "%d:%02d:%05.2f" % (t // 3600, (t % 3600) // 60, max(0, t) % 60)
    ev = []
    for i, x in enumerate(groups):
        end = x[-1][1] + 0.35
        if i + 1 < len(groups):
            end = groups[i + 1][0][0] if groups[i + 1][0][0] - x[-1][1] < 0.5 else min(end, groups[i + 1][0][0])
        text = re.sub(r"[.,]+$", "", " ".join(w for _, _, w in x)).replace("{", "(").replace("}", ")")
        ev.append(f"Dialogue: 0,{ts(x[0][0])},{ts(max(end, x[0][0] + 0.1))},Cap,,0,0,0,,{{\\pos(540,1480)\\blur2}}{text}")
    out.write_text("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n[V4+ Styles]\n"
                   "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                   "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
                   "Style: Cap,Inter SemiBold,84,&H00FFFFFF&,&H00FFFFFF&,&H90000000&,&H60000000&,0,0,0,0,100,100,0,0,1,1,4,5,60,60,0,1\n"
                   "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n" + "\n".join(ev) + "\n")
    return out


def check(clips) -> list[dict]:
    """Validate what the job asked for before anything is rendered."""
    out = []
    for i, c in enumerate(clips, 1):
        parts = [(round(float(a) * FPS), round(float(b) * FPS)) for a, b in c["parts"]]
        if not parts or any(b - a < FPS // 2 for a, b in parts) or any(y[0] < x[1] for x, y in zip(parts, parts[1:])):
            raise ValueError(f"clip {i}: parts must be in order and at least half a second long")
        out.append({**c, "frames": parts})
    return out


def edit_list(c: dict) -> list[dict]:
    """Parts split where the person on screen changes, in master frames."""
    shots = sorted((round(float(t) * FPS), p) for t, p in c["shots"]); segs = []
    for n, (a, b) in enumerate(c["frames"]):
        marks = [a] + [t for t, _ in shots if a < t < b] + [b]
        for x, y in zip(marks, marks[1:]):
            segs.append({"k0": x, "k1": y, "who": next((p for t, p in reversed(shots) if t <= x), shots[0][1]), "part": n})
    return segs


def clip_words(c: dict, words) -> list[list]:
    """The clip's words on the clip's own clock, with caption fixes applied."""
    out, at = [], 0.0; fix = {k.lower(): v for k, v in (c.get("fix") or {}).items()}
    for a, b in c["frames"]:
        t0, t1 = a / FPS, b / FPS
        for x, y, w in words:
            if t0 <= (x + y) / 2 < t1:
                out.append([at + max(x, t0) - t0, at + min(y, t1) - t0, fix.get(w.lower(), w)])
        at += (b - a) / FPS
    return _merge([w for w in out if w[2]])


def build(proj, sync, fc, segs, gains, final_audio: Path, clips, log=print, on_clip=None) -> list[dict]:
    from .sync import file_at
    words = [(w[0], w[1], w[2]) for s in segs for w in s["words"]]
    out_dir = proj.out_dir / "shorts"; out_dir.mkdir(parents=True, exist_ok=True); done = []
    for n, c in enumerate(check(clips), 1):
        title = " ".join(c["title"].split())
        try:
            tmp = proj.work_dir / f"card{n:02d}"; shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
            edl = []
            for s in edit_list(c):
                t0, t1, pid = s["k0"] / FPS, s["k1"] / FPS, s["who"]; cam = c.get("cam")
                if not cam or not file_at(sync, cam, t0, t1, margin=0.0):
                    cam = framing.best_camera_for(proj, pid, t0, t1, sync) or proj.master.id
                edl.append({**s, "shot": f"{cam}:vertical:{pid}",
                            "crop": framing.vertical(proj, fc, cam, pid, t0, t1, PUNCH if s["part"] % 2 else 1.0)})
            v = render.concat(render.render_segments(proj, sync, gains, edl, tmp / "seg", 1080, 1920), tmp / "v.mp4")
            dur = sum(b - a for a, b in c["frames"]) / FPS; N = len(c["frames"])
            cut = "".join(f"[s{i}]atrim=start_sample={a * SR // FPS}:end_sample={b * SR // FPS},asetpts=PTS-STARTPTS,"
                          f"afade=t=in:d=0.02,afade=t=out:st={(b - a) / FPS - 0.02:.3f}:d=0.02[p{i}];" for i, (a, b) in enumerate(c["frames"]))
            aw = tmp / "a.wav"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(final_audio), "-filter_complex",
                 f"[0:a]asplit={N}" + "".join(f"[s{i}]" for i in range(N)) + ";" + cut + "".join(f"[p{i}]" for i in range(N)) +
                 f"concat=n={N}:v=0:a=1,loudnorm=I=-14:TP=-1:LRA=9,aresample={SR},apad,atrim=end={dur:.4f}[a]",
                 "-map", "[a]", "-ac", "2", "-c:a", "pcm_s16le", str(aw)])
            cw = clip_words(c, words); captions(cw, tmp / "caps.ass"); card_png(c["title"], tmp / "card.png")
            f = out_dir / f"Clip{n:02d}_{re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_')[:48]}.mp4"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(v), "-i", str(aw), "-i", str(tmp / "card.png"), "-filter_complex",
                 f"[0:v][2:v]overlay=0:0,ass={tmp / 'caps.ass'}:fontsdir={FONT_DIR}[v]", "-map", "[v]", "-map", "1:a",
                 "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
                 "-c:a", "aac", "-b:a", "256k", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(f)])
        except Exception as e:                        # one bad clip never costs the others
            log(f"clip {n}: skipped ({str(e).splitlines()[0][:160]})"); continue
        log(f"clip {n}: {dur:.0f}s  {title}")
        done.append({"n": n, "file": str(f), "headline": title, "start": c["frames"][0][0] / FPS, "end": c["frames"][-1][1] / FPS,
                     "seconds": round(dur, 1), "text": " ".join(w[2] for w in cw), "format": "Title card", "why": c.get("why", "")})
        if on_clip:
            on_clip(list(done))
    return done
