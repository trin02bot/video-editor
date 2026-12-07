"""Reel openings: nine looks drawn over the first seconds of a reel, in the client's brand colors.

Each template takes the current video frame (1080x1920), the editable wording and the brand palette, and returns the
styled frame. Templates that put a word behind the speaker ask for a person matte through `matte()`.
Wording fields (all optional, edited in the app): kicker, line1, line2, big_word, sub.
"""
from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
FONTS = Path(__file__).parent / "fonts"
T = FONTS / "templates"
FONT_FILES = {
    "anton": T / "anton-latin-400-normal.woff", "archivo": T / "archivo-black-latin-400-normal.woff",
    "bebas": T / "bebas-neue-latin-400-normal.woff", "caveat": T / "caveat-latin-700-normal.woff",
    "dmserif": T / "dm-serif-display-latin-400-normal.woff", "dmserif_i": T / "dm-serif-display-latin-400-italic.woff",
    "instrument_i": T / "instrument-serif-latin-400-italic.woff", "marker": T / "permanent-marker-latin-400-normal.woff",
    "sora8": T / "sora-latin-800-normal.woff", "sora7": T / "sora-latin-700-normal.woff", "sora6": T / "sora-latin-600-normal.woff",
    "mono": T / "space-mono-latin-400-normal.woff", "mono_b": T / "space-mono-latin-700-normal.woff",
    "inter_black": FONTS / "Inter-Black.otf", "inter_bold": FONTS / "Inter-Bold.otf",
}
# brand kit font names the client can pick -> bundled files (used for the big headline text)
BRAND_FONTS = {"anton": "anton", "archivo black": "archivo", "bebas neue": "bebas", "dm serif display": "dmserif",
               "sora": "sora8", "inter": "inter_black", "permanent marker": "marker", "caveat": "caveat"}

TEMPLATES = ["headline", "billboard", "notebook", "studio", "editorial", "mono", "marker", "broadcast", "spotlight"]
NEEDS_MATTE = {"billboard", "mono", "spotlight"}
LABELS = {"headline": "Headline", "billboard": "Billboard", "notebook": "Notebook", "studio": "Studio", "editorial": "Editorial",
          "mono": "Mono", "marker": "Marker", "broadcast": "Broadcast", "spotlight": "Spotlight"}


def hx(c: str | None) -> tuple[int, int, int] | None:
    c = (c or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    try:
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) if len(c) == 6 else None
    except ValueError:
        return None


@dataclass
class Palette:
    p: tuple       # primary: big words, highlights, caption accent
    s: tuple       # secondary: gradients, second accent
    ink: tuple     # dark: bands, text on light
    paper: tuple   # light: paper, text on dark
    hi: tuple      # marker / emphasis
    head_font: str = ""   # bundled font key for headlines ("" = the template's own)
    show: str = ""

    @staticmethod
    def from_kit(kit: dict) -> "Palette":
        """Brand kit -> full palette. Missing colors are derived from the main color."""
        p = hx(kit.get("accent")) or (25, 227, 161)
        h, l, sa = colorsys.rgb_to_hls(*[v / 255 for v in p])

        def mk(h2, l2, s2):
            return tuple(int(round(v * 255)) for v in colorsys.hls_to_rgb(h2 % 1, min(1, max(0, l2)), min(1, max(0, s2))))
        head = BRAND_FONTS.get(str((kit.get("fonts") or {}).get("headline", "")).strip().lower(), "")
        return Palette(p=p, s=hx(kit.get("secondary")) or mk(h + 0.07, l + 0.12, sa), ink=hx(kit.get("ink")) or mk(h, 0.05, 0.35),
                       paper=hx(kit.get("paper")) or mk(h, 0.94, 0.45), hi=hx(kit.get("highlight")) or mk(h - 0.05, 0.72, 1.0),
                       head_font=head, show=kit.get("show_name") or "")

    def ass(self, c: tuple | None = None) -> str:
        r, g, b = c or self.p
        return f"&H00{b:02X}{g:02X}{r:02X}&"


_cache: dict = {}


def font(key: str, size: int) -> ImageFont.FreeTypeFont:
    k = (key, size)
    if k not in _cache:
        _cache[k] = ImageFont.truetype(str(FONT_FILES[key]), size)
    return _cache[k]


def fit(text: str, key: str, maxw: int, start: int, low: int = 28) -> ImageFont.FreeTypeFont:
    size = start
    while size > low and font(key, size).getlength(text) > maxw:
        size -= 4
    return font(key, size)


def head(P: Palette, default: str) -> str:
    return P.head_font or default


def grade(im, sat=1.0, con=1.0, bri=1.0):
    im = ImageEnhance.Color(im).enhance(sat); im = ImageEnhance.Contrast(im).enhance(con)
    return ImageEnhance.Brightness(im).enhance(bri)


def shade(im: Image.Image, top: float | None = None, bottom: float | None = None, alpha: float = 0.85) -> Image.Image:
    """Darken toward the top and/or bottom edge so text reads on any footage."""
    ys = np.arange(H, dtype=np.float32) / H; a = np.zeros(H, np.float32)
    if bottom is not None:
        a = np.maximum(a, np.clip((ys - bottom) / (1 - bottom), 0, 1) ** 1.4 * alpha)
    if top is not None:
        a = np.maximum(a, np.clip((top - ys) / top, 0, 1) ** 1.2 * alpha)
    m = Image.fromarray((a[:, None] * np.ones((1, W), np.float32) * 255).astype("uint8"))
    return Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im.convert("RGB"), m)


def vignette(im, k=0.6):
    y, x = np.ogrid[:H, :W]; r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H * 0.42) / (H / 2)) ** 2)
    v = np.clip(1 - k * np.clip(r - 0.35, 0, None) ** 1.3, 0, 1)[..., None]
    return Image.fromarray((np.asarray(im.convert("RGB")).astype(np.float32) * v).astype("uint8"))


def ctext(d, y, s, f, fill, x=W // 2, anchor="mt", **kw):
    if s:
        d.text((x, y), s, font=f, fill=fill, anchor=anchor, **kw)


def _w(text: dict, k: str, default: str = "") -> str:
    return (str(text.get(k) or default)).strip()


# ------------------------------------------------------------------ the nine looks
def headline(fr, text, P, matte, t, slide=1.0):
    """Brand-dark band with a label pill and a two-line headline (second line in the brand color)."""
    out = fr.convert("RGB").copy(); band = 600
    layer = Image.new("RGB", (W, band), P.ink); d = ImageDraw.Draw(layer)
    k = _w(text, "kicker").upper()
    if k:
        km = font("mono_b", 30); kw = km.getlength(k)
        d.rounded_rectangle((70, 130, 70 + kw + 48, 188), 29, fill=P.p); d.text((94, 141), k, font=km, fill=P.ink)
    l1, l2 = _w(text, "line1").upper(), _w(text, "line2").upper()
    f = fit(max(l1, l2, key=len) or " ", head(P, "archivo"), 940, 132)
    d.text((70, 232), l1, font=f, fill=P.paper); d.text((70, 232 + int(f.size * 1.14)), l2, font=f, fill=P.p)
    out.paste(layer, (0, int(-band + band * slide)))
    return out


def billboard(fr, text, P, matte, t, slide=1.0):
    """One giant word behind the speaker, a soft serif line under it."""
    im = grade(fr.convert("RGB"), 1.05, 1.08); bg = grade(im, 0.8, 1.0, 0.72); d = ImageDraw.Draw(bg)
    word = (_w(text, "big_word") or (_w(text, "line1").split(" ")[0] if _w(text, "line1") else "")).upper()
    ctext(d, 170, word, fit(word or " ", head(P, "anton"), 1040, 700, 120), P.p)
    out = shade(Image.composite(im, bg, matte()), bottom=0.6)
    d = ImageDraw.Draw(out); sub = _w(text, "sub") or " ".join([_w(text, "line1"), _w(text, "line2")]).strip()
    if sub:
        words = sub.split(); half = max(1, (len(words) + 1) // 2) if len(sub) > 26 else len(words)
        a, b = " ".join(words[:half]), " ".join(words[half:])
        f = fit(max(a, b, key=len), "instrument_i", 940, 76)
        ctext(d, 1495, a, f, (255, 255, 255)); ctext(d, 1495 + int(f.size * 1.12), b, f, P.p)
    return out


def notebook(fr, text, P, matte, t, slide=1.0):
    """The clip on a tilted polaroid on grid paper, handwritten title and note, brand-colored tape."""
    out = Image.new("RGB", (W, H), P.paper); d = ImageDraw.Draw(out)
    grid = tuple(int(v * 0.9) for v in P.paper)
    for x in range(0, W, 48):
        d.line((x, 0, x, H), fill=grid, width=2)
    for y in range(0, H, 48):
        d.line((0, y, W, y), fill=grid, width=2)
    l1, l2 = _w(text, "line1").lower(), _w(text, "line2").lower()
    ctext(d, 110, l1, fit(l1 or " ", "caveat", 940, 150), P.ink)
    ctext(d, 250, l2, fit(l2 or " ", "caveat", 940, 190), P.p)
    ph = fr.convert("RGB").crop((60, 140, 1020, 1340)).resize((780, 975))
    card = Image.new("RGB", (840, 1110), (255, 255, 255)); card.paste(ph, (30, 30))
    note = _w(text, "kicker").lower()
    if note:
        ImageDraw.Draw(card).text((60, 1022), note, font=fit(note, "caveat", 720, 64), fill=(40, 40, 40))
    card = card.convert("RGBA").rotate(-3.2, expand=True, resample=Image.BICUBIC)
    sh = Image.new("RGBA", card.size, (0, 0, 0, 0)); sh.paste((0, 0, 0, 90), mask=card.split()[3])
    sh = sh.filter(ImageFilter.GaussianBlur(18)); out.paste(sh, (138, 548), sh); out.paste(card, (110, 520), card)
    for (x, y, a) in ((300, 500, -8), (760, 520, 10)):
        tape = Image.new("RGBA", (220, 64), P.p + (150,)).rotate(a, expand=True); out.paste(tape, (x - 110, y - 20), tape)
    sub = _w(text, "sub").lower()
    ctext(ImageDraw.Draw(out), 1700, sub, fit(sub or " ", "caveat", 960, 72), P.ink)
    return out


def studio(fr, text, P, matte, t, slide=1.0):
    """Dark grade, frosted lower third, gradient tag (secondary -> primary)."""
    out = shade(vignette(grade(fr.convert("RGB"), 0.95, 1.1, 0.95), 0.7), bottom=0.5, alpha=0.9).convert("RGBA")
    box = (60, 1430, 1020, 1640)
    out.paste(out.crop(box).filter(ImageFilter.GaussianBlur(22)), box[:2])
    glass = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glass).rounded_rectangle(box, 28, fill=(255, 255, 255, 40), outline=(255, 255, 255, 70), width=2)
    out = Image.alpha_composite(out, glass); d = ImageDraw.Draw(out)
    k = _w(text, "kicker").upper() or "NEW"
    km = font("mono_b", 26); pw = int(km.getlength(k)) + 56
    g = Image.linear_gradient("L").rotate(90).resize((pw, 54))
    pg = Image.merge("RGB", [g.point(lambda v, i=i: P.s[i] + (P.p[i] - P.s[i]) * v / 255) for i in range(3)])
    pm = Image.new("L", (pw, 54), 0); ImageDraw.Draw(pm).rounded_rectangle((0, 0, pw - 1, 53), 27, fill=255)
    out.paste(pg, (100, 1465), pm); d.text((100 + pw / 2, 1492), k, font=km, fill=P.ink, anchor="mm")
    title = " ".join([_w(text, "line1"), _w(text, "line2")]).strip()
    d.text((100, 1540), title, font=fit(title or " ", head(P, "sora8"), 880, 62), fill=(245, 245, 247))
    if P.show:
        d.text((100, 130), P.show.upper(), font=fit(P.show.upper(), "mono_b", 880, 30), fill=P.p)
    return out.convert("RGB")


def editorial(fr, text, P, matte, t, slide=1.0):
    """Magazine cover: issue line, serif title, rules, pull quote."""
    arr = np.asarray(grade(fr.convert("RGB"), 0.9, 1.06, 1.02)).astype(np.float32); arr[..., 0] *= 1.04; arr[..., 2] *= 0.94
    out = shade(Image.fromarray(np.clip(arr, 0, 255).astype("uint8")), top=0.26, bottom=0.66, alpha=0.8); d = ImageDraw.Draw(out)
    issue = "  ·  ".join(x for x in [P.show.upper(), _w(text, "kicker").upper()] if x)
    ctext(d, 70, issue, fit(issue or " ", "mono", 960, 26), (255, 255, 255))
    d.line((60, 120, W - 60, 120), fill=(255, 255, 255), width=2)
    title = " ".join([_w(text, "line1"), _w(text, "line2")]).strip()
    ctext(d, 140, title, fit(title or " ", "dmserif", 940, 190), (255, 255, 255))
    d.line((60, 1610, W - 60, 1610), fill=(255, 255, 255), width=2)
    q = _w(text, "sub")
    if q:
        q = "“" + q.strip('“”"') + "”"; d.text((60, 1640), q, font=fit(q, "dmserif_i", 960, 80), fill=(255, 255, 255))
    return out


def mono(fr, text, P, matte, t, slide=1.0):
    """Black and white, two stacked words, the second in the brand color, behind the speaker."""
    im = grade(ImageOps.grayscale(fr.convert("RGB")).convert("RGB"), 1, 1.25, 0.95)
    bg = im.copy(); d = ImageDraw.Draw(bg)
    l1, l2 = _w(text, "line1").upper(), _w(text, "line2").upper()
    ctext(d, 10, l1, fit(l1 or " ", head(P, "bebas"), 1000, 300), (245, 245, 247))
    ctext(d, 250, l2, fit(l2 or " ", head(P, "bebas"), 1000, 330), P.p)
    return Image.composite(im, bg, matte())


def marker(fr, text, P, matte, t, slide=1.0):
    """Marker words with a scribbled underline and a hand-drawn arrow."""
    out = grade(fr.convert("RGB"), 1.1, 1.05).convert("RGBA")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); l = ImageDraw.Draw(lay)
    l1, l2 = _w(text, "line1").lower(), _w(text, "line2").lower()
    l.text((90, 170), l1, font=fit(l1 or " ", "marker", 880, 120), fill=(255, 255, 255))
    f2 = fit(l2 or " ", "marker", 880, 170); l.text((90, 290), l2, font=f2, fill=P.hi)
    wl = min(880, int(f2.getlength(l2))); pts = [(100 + i * 18, 505 + 10 * math.sin(i / 1.6)) for i in range(max(4, wl // 18))]
    l.line(pts, fill=P.hi, width=12, joint="curve")
    arrow = [(860 + 60 * math.sin(i / 9), 330 + i * 9) for i in range(40)]
    l.line(arrow, fill=(255, 255, 255), width=10, joint="curve")
    ex, ey = arrow[-1]; l.line((ex, ey, ex - 40, ey - 45), fill=(255, 255, 255), width=10); l.line((ex, ey, ex + 42, ey - 40), fill=(255, 255, 255), width=10)
    return Image.alpha_composite(out, lay.rotate(-4, resample=Image.BICUBIC, center=(400, 400))).convert("RGB")


def broadcast(fr, text, P, matte, t, slide=1.0):
    """TV look: show bug, name bar, role bar, ticker."""
    out = grade(fr.convert("RGB"), 1.05, 1.05); d = ImageDraw.Draw(out)
    bug = _w(text, "kicker").upper()
    if bug:
        bf = fit(bug, "mono_b", 400, 32); bw = int(bf.getlength(bug))
        d.rectangle((60, 80, 60 + bw + 64, 150), fill=P.ink); d.rectangle((60, 80, 72, 150), fill=P.p); d.text((92, 98), bug, font=bf, fill=(255, 255, 255))
    name, role = _w(text, "line1").upper(), _w(text, "line2").upper()
    d.rectangle((0, 1440, 900, 1560), fill=(255, 255, 255)); d.rectangle((0, 1440, 22, 1560), fill=P.s)
    d.text((60, 1462), name, font=fit(name or " ", head(P, "archivo"), 800, 56), fill=P.ink)
    if role:
        d.rectangle((0, 1560, 760, 1626), fill=P.ink); d.text((60, 1574), role, font=fit(role, "mono_b", 680, 30), fill=P.p)
    tick = (_w(text, "sub") or P.show).upper()
    if tick:
        d.rectangle((0, 1760, W, 1840), fill=P.p)
        f = font("mono_b", 32); x = 40 - int((t * 160) % max(1, f.getlength(tick + "  ·  ")))
        while x < W:
            d.text((x, 1780), tick + "  ·  ", font=f, fill=P.ink); x += int(f.getlength(tick + "  ·  "))
    return out


def spotlight(fr, text, P, matte, t, slide=1.0):
    """The speaker as a sticker cut-out over a blurred set, outline word and filled word behind."""
    im = grade(fr.convert("RGB"), 1.08, 1.08); m = matte().point(lambda v: 255 if v > 128 else 0)
    bg = grade(im.filter(ImageFilter.GaussianBlur(26)), 0.6, 1.0, 0.45); d = ImageDraw.Draw(bg)
    l1, l2 = _w(text, "line1").upper(), _w(text, "line2").upper()
    ctext(d, 60, l1, fit(l1 or " ", head(P, "anton"), 1000, 340), None, stroke_width=6, stroke_fill=P.p)
    ctext(d, 420, l2, fit(l2 or " ", head(P, "anton"), 1000, 380), P.p)
    bg.paste((255, 255, 255), mask=m.filter(ImageFilter.MaxFilter(25)))
    return Image.composite(im, bg, m)


DRAW = {"headline": headline, "billboard": billboard, "notebook": notebook, "studio": studio, "editorial": editorial,
        "mono": mono, "marker": marker, "broadcast": broadcast, "spotlight": spotlight}

# which wording fields each template shows in the app, and what they're called there
FIELDS = {
    "headline": {"kicker": "Label", "line1": "Line 1", "line2": "Line 2 (brand color)"},
    "billboard": {"big_word": "Big word", "sub": "Line under it"},
    "notebook": {"line1": "Small title", "line2": "Big title", "kicker": "Note on the photo", "sub": "Bottom note"},
    "studio": {"kicker": "Tag", "line1": "Title", "line2": "Title (cont.)"},
    "editorial": {"kicker": "Issue line", "line1": "Title", "line2": "Title (cont.)", "sub": "Pull quote"},
    "mono": {"line1": "Top word", "line2": "Bottom word (brand color)"},
    "marker": {"line1": "Small words", "line2": "Big words"},
    "broadcast": {"kicker": "Show bug", "line1": "Name", "line2": "Title / role", "sub": "Ticker"},
    "spotlight": {"line1": "Outline word", "line2": "Filled word"},
}


def render_frame(name: str, fr: Image.Image, raw_t: float, dur: float, text: dict, P: Palette, matte) -> Image.Image:
    """Styled frame at time raw_t of an opening lasting `dur` seconds: eases in, holds, eases out to the plain video."""
    ease = lambda x: 1 - (1 - max(0.0, min(1.0, x))) ** 3
    a = ease(raw_t / 0.35) if raw_t < dur - 0.35 else 1 - ease((raw_t - (dur - 0.35)) / 0.35)
    if name == "headline":                       # the band slides down, then back up
        return headline(fr, text, P, matte, raw_t, slide=a)
    styled = DRAW[name](fr, text, P, matte, raw_t)
    return styled if a >= 1 else Image.blend(fr.convert("RGB"), styled.convert("RGB"), a)
