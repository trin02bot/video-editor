"""Editorial reel style: words on screen for the whole reel, designed like a hand-made edit.

  * every phrase is split into a small lead-in (sans, word by word, loose baseline) and a payoff (big serif or bold sans)
    that rises in as it's spoken; text sits in open space above the speaker, never as bottom captions
  * the layout changes through the reel: full-frame video <-> the video in a rounded card on the brand's paper color with
    brand-colored shapes; the card grows into full frame and back
  * all colors come from the client's palette (reel_templates.Palette)

Variants: "serif" (elegant serif payoff) and "bold" (bold sans payoff).
"""
from __future__ import annotations

import colorsys
import math
import re

from PIL import Image, ImageDraw, ImageFilter

from . import reel_templates as rt

W, H = 1080, 1920
CARD = (24, 80, 1056, 960)          # video card sits up top so the words always live in the lower half
TEXT_BOTTOM = 1640                  # captions end here: lower half of the frame, clear of the app buttons
FULL = (0, 0, W, H)
STOP = set("a an the and or but so to of in on at for with is are was were be been it its i you we they he she my your our their "
           "this that these those just like really very can will would should could do does did have has had not me us them him her "
           "as if then than when what who how about from up out".split())


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x)); return 1 - (1 - x) ** 3


def _lum(c):
    f = lambda v: (v / 255) / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4
    r, g, b = c; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True); return (la + 0.05) / (lb + 0.05)


def readable_on(c, bg, need=4.5):
    """The brand color, darkened until it reads on bg."""
    h, l, s = colorsys.rgb_to_hls(*[v / 255 for v in c])
    while contrast(c, bg) < need and l > 0.05:
        l -= 0.04; c = tuple(int(v * 255) for v in colorsys.hls_to_rgb(h, l, s))
    return c


# ------------------------------------------------------------------ phrases
def phrases(vis: list[dict], plan: list[dict] | None = None) -> list[list[dict]]:
    """Group words into phrases and mark each phrase's payoff. `plan` (from Claude): [{start, end, hero_start}] word indexes."""
    out: list[list[dict]] = []
    if any(w.get("star") for w in vis):            # the client starred the big words: each phrase ends on a starred run
        cur: list[dict] = []
        for k, w in enumerate(vis):
            cur.append({**w, "hero": bool(w.get("star"))})
            nxt_star = k + 1 < len(vis) and vis[k + 1].get("star")
            if (w.get("star") and not nxt_star) or (not any(x["hero"] for x in cur) and len(cur) >= 9):
                if not any(x["hero"] for x in cur):
                    cur[-1]["hero"] = True
                out.append(cur); cur = []
        if cur:
            if not any(x["hero"] for x in cur):
                cur[-1]["hero"] = True
            out.append(cur)
        return out
    if plan:
        try:
            i = 0
            for p in plan:
                a, b, h = int(p["start"]), int(p["end"]), int(p["hero_start"])
                if a != i or b < a or not (a <= h <= b) or b >= len(vis):
                    raise ValueError("plan out of order")
                out.append([{**vis[k], "hero": k >= h} for k in range(a, b + 1)]); i = b + 1
            if i != len(vis):
                raise ValueError("plan misses words")
            return out
        except (ValueError, KeyError, TypeError):
            out = []
    cur: list[dict] = []
    word = lambda w: re.sub(r"[^a-z']", "", w["w"].lower())
    for w in vis:
        if cur:
            end = cur[-1]["w"]
            if w["s"] - cur[-1]["e"] > 0.35 or end.endswith((".", "?", "!")) or (end.endswith((",", ";", ":")) and len(cur) >= 3):
                out.append(cur); cur = []
            elif len(cur) >= 8:                      # too long: break after the last meaningful word, carry the small ones over
                j = max((k for k, x in enumerate(cur) if word(x) not in STOP), default=len(cur) - 1)
                j = j if j >= 2 else len(cur) - 1
                out.append(cur[:j + 1]); cur = cur[j + 1:]
        cur.append(dict(w))
    if cur:
        out.append(cur)
    for ph in out:                                  # payoff: the meaningful words at the end (up to 3)
        n = len(ph); k = 0
        while k < min(3, n - 1 if n > 1 else 1) and word(ph[n - 1 - k]) not in STOP:
            k += 1
        k = max(1, k)
        for j, w in enumerate(ph):
            w["hero"] = j >= n - k
    return out


# ------------------------------------------------------------------ rendering
class Editorial:
    def __init__(self, P: rt.Palette, vis: list[dict], total: float, variant: str = "serif", plan: list[dict] | None = None,
                 show_text: bool = True, focus: tuple[int, int] = (540, 650), track: list[tuple[float, float, float, float]] | None = None):
        self.P, self.total, self.variant, self.show_text, self.focus = P, total, variant, show_text, focus
        self.track = track or []          # (start, end, face_x, face_y) on the cut's clock, in output pixels
        self.ph = phrases(vis, plan)
        for i, p in enumerate(self.ph):
            nxt = self.ph[i + 1][0]["s"] if i + 1 < len(self.ph) else total + 1
            for w in p:
                w["until"] = nxt
        pattern = ["full", "full", "card", "card", "card", "full", "card", "card", "card", "full", "full", "card", "card"]
        self.scene = [pattern[i % len(pattern)] for i in range(len(self.ph))]
        self.paper = P.paper
        self.ink = P.ink if contrast(P.ink, P.paper) >= 4.5 else (20, 20, 22)
        # soft, premium tones (like hand-made editorial edits): the brand color melted toward the paper
        mix = lambda a, b, k: tuple(int(x + (y - x) * k) for x, y in zip(a, b))
        gray = lambda c, k: mix(c, (sum(c) // 3,) * 3, k)
        tone = gray(mix(P.p, P.ink, 0.18), 0.35)
        self.hero_paper = tone if variant == "serif" else readable_on(P.p, P.paper)
        while contrast(self.hero_paper, P.paper) < 2.2:
            self.hero_paper = mix(self.hero_paper, P.ink, 0.12)
        self.hero_video = P.paper if variant == "serif" else (255, 255, 255)
        self.shape = gray(mix(P.s, P.ink, 0.25), 0.4)
        self.serif = rt.T / "instrument-serif-latin-400-normal.woff"
        self.bold = rt.FONT_FILES[P.head_font] if P.head_font in ("sora8", "sora7", "archivo", "inter_black") else rt.FONT_FILES["sora7"]
        self.sans = rt.FONTS / "Inter-Regular.otf"
        self._fonts: dict = {}
        self._layout: dict = {}

    def font(self, path, size):
        k = (str(path), size)
        if k not in self._fonts:
            from PIL import ImageFont
            self._fonts[k] = ImageFont.truetype(str(path), size)
        return self._fonts[k]

    def at(self, t):
        for i, p in enumerate(self.ph):
            nxt = self.ph[i + 1][0]["s"] if i + 1 < len(self.ph) else self.total + 1
            if t < nxt:
                return i, (t - p[0]["s"]) if i else t + 1
        return len(self.ph) - 1, 9.0

    def focus_at(self, t):
        for a, b, x, y in self.track:
            if a <= t < b:
                return x, y
        return self.focus

    def cover(self, fr, w, h, t=0.0):
        aw, ah = fr.size
        fx, fy = self.focus_at(t)
        if w / h > aw / ah:
            cw, ch = aw, aw * h / w
        else:
            cw, ch = ah * w / h, ah
        if w < aw * 0.99:                                 # inside the card: come in a little closer on the face
            cw, ch = cw / 1.18, ch / 1.18
        x0 = min(max(fx - cw / 2, 0), aw - cw); y0 = min(max(fy - ch * 0.24, 0), ah - ch)
        return fr.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((max(1, int(w)), max(1, int(h))), Image.BILINEAR)

    @staticmethod
    def sparkle(d, cx, cy, r, col):
        pts = []
        for k in range(8):
            a = math.pi / 4 * k - math.pi / 2; rr = r if k % 2 == 0 else r * 0.28
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=col)

    def _hero_layout(self, i):
        """Payoff words sized to fill the frame width (one line, or two when that's much bigger)."""
        if i in self._layout:
            return self._layout[i]
        hero = [w for w in self.ph[i] if w["hero"]]
        words = [re.sub(r"[.,;:!?]+$", "", w["w"]).lower() for w in hero]
        path = self.serif if self.variant == "serif" else self.bold
        target, top = 1040, (330 if self.variant == "serif" else 220)
        ref = self.font(path, 100)
        width = lambda ws: ref.getlength(" ".join(ws))
        one = min(top, int(100 * target / max(1, width(words))))
        best = (one, [list(enumerate(words))])
        if len(words) > 1:
            for cut in range(1, len(words)):
                a, b = words[:cut], words[cut:]
                sz = min(top, int(100 * target / max(width(a), width(b))))
                if sz > best[0] * 1.3 and one < 190:
                    best = (sz, [list(enumerate(words))[:cut], list(enumerate(words))[cut:]])
        size = max(110, best[0])
        self._layout[i] = (self.font(path, size), best[1], hero)
        return self._layout[i]

    def text(self, img: Image.Image, t: float, i: int, on_paper: bool, bottom: int | None = None, top: int | None = None):
        f, lines, hero = self._hero_layout(i)
        lead = [w for w in self.ph[i] if not w["hero"]]
        serif = self.variant == "serif"
        lh = int(f.size * (0.8 if serif else 0.95))
        asc = int(f.size * 0.22)                                  # space above the glyphs inside the line box
        hero_h = lh * (len(lines) - 1) + int(f.size * 1.02)
        lf = self.font(self.sans, 38)
        lead_h = 70 if lead else 0
        y = (bottom - hero_h - lead_h) if bottom is not None else top
        floor = CARD[3] + 40 if on_paper else H // 2 - 120          # middle of the frame at the highest
        if y < floor:
            y = floor
        # where the payoff lines sit (second line nudged right, like a hand-set layout)
        pos = []
        for n, ln in enumerate(lines):
            text = " ".join(wd for _, wd in ln); lw = f.getlength(text)
            x = (W - lw) / 2 + (60 if n == 1 and len(lines) == 2 else 0) - (30 if n == 0 and len(lines) == 2 else 0)
            pos.append((x, y + lead_h + n * lh - asc))
        first_hero = hero[0]["s"] if hero else 9e9
        settle = ease((t - first_hero) / 0.35)                     # lead cascade settles into a line when the payoff lands
        # lead-in: tiny, word by word, cascading down a step at a time
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
        lead_col = self.ink if on_paper else (255, 255, 255)
        x = max(60, min(pos[0][0] + 40, W - 60 - sum(lf.getlength(re.sub(r"[.,;:!?]+$", "", w["w"]).lower() + " ") for w in lead)))
        base_y = y + 6
        for k, w in enumerate(lead):
            ww = re.sub(r"[.,;:!?]+$", "", w["w"]).lower(); wl = lf.getlength(ww + " ")
            a = ease((t - w["s"]) / 0.2)
            if a > 0:
                step = [0, -6, 8, 18, 28, 36, 44][min(k, 6)] if k else 0
                dy = int(step * (1 - settle)) + int((1 - a) * 14)
                d.text((x, base_y + dy), ww, font=lf, fill=lead_col + (int(255 * a),))
            x += wl
            if x > W - 80:
                x = 80; base_y += 46
        # payoff words: fade up as each is spoken
        hero_col = self.hero_paper if on_paper else self.hero_video
        for (lx, ly), ln in zip(pos, lines):
            xx = lx
            for k, wd in ln:
                w = hero[min(k, len(hero) - 1)]
                a = ease((t - w["s"]) / 0.3)
                if a > 0:
                    d.text((xx, ly + int((1 - a) * 34)), wd, font=f, fill=hero_col + (int(255 * a),))
                xx += f.getlength(wd + " ")
        if not on_paper:                                           # soft shadow so cream text reads on any footage
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sh.putalpha(layer.getchannel("A").point(lambda v: int(v * 0.45)).filter(ImageFilter.GaussianBlur(10)))
            img.alpha_composite(sh)
        img.alpha_composite(layer)

    def frame(self, fr: Image.Image, t: float) -> Image.Image:
        i, since = self.at(t)
        sc = self.scene[i]; prev = self.scene[i - 1] if i else sc
        k = ease(since / 0.45) if prev != sc else 1.0
        a, b = (CARD if prev == "card" else FULL), (CARD if sc == "card" else FULL)
        x0, y0, x1, y1 = [int(u + (v - u) * k) for u, v in zip(a, b)]
        rad = int(60 * ((1 - k) * (prev == "card") + k * (sc == "card")))
        img = Image.new("RGBA", (W, H), self.paper + (255,))
        w, h = x1 - x0, y1 - y0
        vid = self.cover(fr, w, h, t).convert("RGBA")
        m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), max(0, rad), fill=255)
        img.paste(vid, (x0, y0), m)
        d = ImageDraw.Draw(img)
        if sc == "card":
            s = ease((since - 0.2) / 0.5)
            if s > 0:                                              # soft brand shapes on the card's corners
                self.sparkle(d, W - 120, H - 230, 26 * s, self.shape)
                self.sparkle(d, x1 - 46, y1 - 34, 92 * s, self.shape)
                self.sparkle(d, x0 + 20, y0 + 20, 150 * s, self.shape)
            if self.show_text:
                self.text(img, t, i, True, bottom=TEXT_BOTTOM)
        elif self.show_text:
            self.text(img, t, i, False, bottom=TEXT_BOTTOM)
        return img.convert("RGB")
