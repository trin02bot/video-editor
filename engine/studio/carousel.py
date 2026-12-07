"""Content pack extras from an episode's own words: an Instagram carousel (1080x1350 slides in the brand's palette)
and a newsletter / blog post. Quotes are only ever lines the speakers actually said."""
from __future__ import annotations

import re
from dataclasses import asdict
from pathlib import Path

from PIL import Image, ImageDraw

from . import reel_templates as rt

W, H = 1080, 1350


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", s.lower())).strip()


def verified(quotes: list[str], transcript: str) -> list[str]:
    """Keep only quotes that appear word for word in the transcript (ignoring case and punctuation)."""
    t = _norm(transcript)
    return [q.strip().strip('"“”') for q in quotes if q and len(_norm(q)) > 8 and _norm(q) in t]


def fallback_quotes(transcript: str, n: int = 4) -> list[str]:
    """Without Claude: the punchiest short sentences (6-16 words, not starting mid-thought)."""
    sents = [s.strip() for s in re.split(r"(?<=[.?!])\s+", transcript) if 6 <= len(s.split()) <= 16]
    sents = [s for s in sents if not s.lower().startswith(("and ", "but ", "so ", "um", "uh", "like "))]
    sents.sort(key=lambda s: (-sum(len(w) > 6 for w in s.split()), len(s)))
    out = []
    for s in sents:
        if all(_norm(s)[:30] != _norm(o)[:30] for o in out):
            out.append(s)
        if len(out) == n:
            break
    return out


def _wrap(d: ImageDraw.ImageDraw, text: str, key: str, maxw: int, size: int, max_lines: int, low: int = 34):
    """Largest size (from `size` down) where the text wraps into at most max_lines within maxw."""
    while size >= low:
        f = rt.font(key, size); lines, cur = [], ""
        for w in text.split():
            t = f"{cur} {w}".strip()
            if f.getlength(t) <= maxw:
                cur = t
            else:
                lines.append(cur); cur = w
        lines.append(cur)
        if len(lines) <= max_lines and all(f.getlength(l) <= maxw for l in lines):
            return f, lines
        size -= 4
    return rt.font(key, low), lines


def build(brand, title: str, quotes: list[str], out_dir: Path, cta: str = "Watch the full episode") -> list[Path]:
    """Cover, one slide per quote, closing slide. `brand` is config.Brand (or a dict with its fields)."""
    kit = brand if isinstance(brand, dict) else asdict(brand)
    P = rt.Palette.from_kit(kit); show = (kit.get("show_name") or "").upper()
    out_dir.mkdir(parents=True, exist_ok=True); files = []
    head = rt.head(P, "archivo")

    # 1. cover: dark, kicker, big title with the last words in the brand color
    im = Image.new("RGB", (W, H), P.ink); d = ImageDraw.Draw(im)
    if show:
        d.text((90, 110), show, font=rt.fit(show, "mono_b", 900, 34), fill=P.p)
    words = title.upper().split(); split = max(1, len(words) - max(1, len(words) // 3))
    f, lines = _wrap(d, " ".join(words), head, 900, 190, 5)
    y = 330; accent_from = len(" ".join(words[:split]))
    pos = 0
    for line in lines:
        x = 90
        for w in line.split():
            col = P.p if pos >= accent_from else P.paper
            d.text((x, y), w, font=f, fill=col); x += f.getlength(w + " "); pos += len(w) + 1
        y += int(f.size * 1.08)
    d.text((90, H - 130), "Swipe  →", font=rt.font("inter_bold", 36), fill=P.paper)
    files.append(out_dir / "Carousel_01.png"); im.save(files[-1])

    # 2..n. quotes on the light color
    for i, q in enumerate(quotes, start=1):
        q = q[:1].upper() + q[1:]
        im = Image.new("RGB", (W, H), P.paper); d = ImageDraw.Draw(im)
        d.text((90, 90), str(i), font=rt.font(head, 150), fill=P.p)
        f, lines = _wrap(d, f"“{q.strip('.')}.”" if not q.endswith(("?", "!")) else f"“{q}”", "dmserif_i", 900, 96, 7)
        total = len(lines) * int(f.size * 1.18); y = max(320, (H - total) // 2 + 40)
        for line in lines:
            d.text((90, y), line, font=f, fill=P.ink); y += int(f.size * 1.18)
        if show:
            d.text((90, H - 120), f"— {kit.get('show_name')}", font=rt.font("sora6", 32), fill=P.ink)
        files.append(out_dir / f"Carousel_{i + 1:02d}.png"); im.save(files[-1])

    # last: gradient close
    import numpy as np
    yy, xx = np.mgrid[0:H, 0:W]
    g = Image.fromarray(((xx / W * 0.5 + yy / H * 0.5) * 255).astype("uint8"))
    im = Image.merge("RGB", [g.point(lambda v, k=k: P.s[k] + (P.p[k] - P.s[k]) * v / 255) for k in range(3)]); d = ImageDraw.Draw(im)
    f, lines = _wrap(d, cta.upper(), head, 900, 120, 3); y = 420
    for line in lines:
        d.text((90, y), line, font=f, fill=P.ink); y += int(f.size * 1.1)
    if show:
        d.text((90, y + 40), kit.get("show_name"), font=rt.fit(kit.get("show_name"), "sora7", 900, 54), fill=P.ink)
    d.text((90, H - 130), "Link in bio", font=rt.font("mono_b", 34), fill=P.ink)
    files.append(out_dir / f"Carousel_{len(quotes) + 2:02d}.png"); im.save(files[-1])
    return files


def newsletter(title: str, body: str, out: Path) -> Path:
    out.write_text(f"# {title.strip()}\n\n{body.strip()}\n")
    return out
