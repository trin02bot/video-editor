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
CARD = (70, 760, 1010, 1820)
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
                 show_text: bool = True, focus: tuple[int, int] = (540, 650)):
        self.P, self.total, self.variant, self.show_text, self.focus = P, total, variant, show_text, focus
        self.ph = phrases(vis, plan)
        for i, p in enumerate(self.ph):
            nxt = self.ph[i + 1][0]["s"] if i + 1 < len(self.ph) else total + 1
            for w in p:
                w["until"] = nxt
        pattern = ["card", "card", "full", "full", "card", "card", "full", "card", "card", "full", "full", "card"]
        self.scene = [pattern[i % len(pattern)] for i in range(len(self.ph))]
        self.paper = P.paper
        self.ink = P.ink if contrast(P.ink, P.paper) >= 4.5 else (20, 20, 22)
        self.hero_paper = readable_on(P.p, P.paper)
        self.hero_video = P.paper if variant == "serif" else (255, 255, 255)
        self.serif = rt.T / "instrument-serif-latin-400-normal.woff"
        self.bold = rt.FONT_FILES[P.head_font] if P.head_font in ("sora8", "sora7", "archivo", "inter_black") else rt.FONT_FILES["sora7"]
        self.sans = rt.FONTS / "Inter-Medium.otf"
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

    def cover(self, fr, w, h):
        aw, ah = fr.size
        if w / h > aw / ah:
            cw, ch = aw, aw * h / w
        else:
            cw, ch = ah * w / h, ah
        x0 = min(max(self.focus[0] - cw / 2, 0), aw - cw); y0 = min(max(self.focus[1] - ch * 0.42, 0), ah - ch)
        return fr.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((max(1, int(w)), max(1, int(h))), Image.BILINEAR)

    @staticmethod
    def sparkle(d, cx, cy, r, col):
        pts = []
        for k in range(8):
            a = math.pi / 4 * k - math.pi / 2; rr = r if k % 2 == 0 else r * 0.28
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, fill=col)

    def _hero_layout(self, i, maxw):
        if (i, maxw) in self._layout:
            return self._layout[(i, maxw)]
        hero = [w for w in self.ph[i] if w["hero"]]
        serif = self.variant == "serif"
        words = [re.sub(r"[.,;:!?]+$", "", w["w"]) for w in hero]
        words = [x.lower() if serif else x.lower() for x in words]
        size = 210 if serif else 150
        path = self.serif if serif else self.bold
        while size > 70:
            f = self.font(path, size); lines, cur = [], []
            for k, wd in enumerate(words):
                trial = " ".join([x for _, x in cur] + [wd])
                if cur and f.getlength(trial) > maxw:
                    lines.append(cur); cur = []
                cur.append((k, wd))
            if cur:
                lines.append(cur)
            if len(lines) <= 2 and all(f.getlength(" ".join(x for _, x in ln)) <= maxw for ln in lines):
                break
            size -= 10
        self._layout[(i, maxw)] = (f, lines, hero)
        return self._layout[(i, maxw)]

    def text(self, img: Image.Image, t: float, i: int, on_paper: bool, area):
        x0, y0, x1, y1 = area; maxw = x1 - x0
        d = ImageDraw.Draw(img)
        lead = [w for w in self.ph[i] if not w["hero"]]
        lf = self.font(self.sans, 46)
        f, lines, hero = self._hero_layout(i, maxw)
        lh = int(f.size * (0.92 if self.variant == "serif" else 1.02))
        nl = 0
        if lead:
            x = 0; nl = 1
            for w in lead:
                wl = lf.getlength(w["w"].lower() + " ")
                if x + wl > maxw - 8:
                    nl += 1; x = 0
                x += wl
        block_h = 56 * nl + lh * (len(lines) - 1) + int(f.size * 1.18)
        y = y1 - block_h if on_paper else y0
        lead_col = self.ink if on_paper else (255, 255, 255)
        hero_col = self.hero_paper if on_paper else self.hero_video
        x = x0 + 8; ly = y
        for k, w in enumerate(lead):
            ww = re.sub(r"[.,;:!?]+$", "", w["w"]).lower(); wl = lf.getlength(ww + " ")
            if x + wl > x1:
                x = x0 + 8; ly += 56
            a = ease((t - w["s"]) / 0.18)
            if a > 0:
                dy = int((1 - a) * 18) + (6 if k % 3 == 1 else 0)
                if on_paper:
                    col = tuple(int(lead_col[c] * a + self.paper[c] * (1 - a)) for c in range(3))
                else:
                    col = lead_col; d.text((x + 2, ly + dy + 2), ww, font=lf, fill=(0, 0, 0))
                d.text((x, ly + dy), ww, font=lf, fill=col)
            x += wl
        yy = (ly + 56) if lead else y
        for ln in lines:
            text = " ".join(wd for _, wd in ln); lw = f.getlength(text); xx = x0 + (maxw - lw) / 2
            layer = Image.new("RGBA", (W, int(f.size * 1.5)), (0, 0, 0, 0)); ld = ImageDraw.Draw(layer); drawn = False
            for k, wd in ln:
                w = hero[min(k, len(hero) - 1)]
                a = ease((t - w["s"]) / 0.25)
                if a > 0:
                    dy = int((1 - a) * 40) + int(f.size * 0.1)
                    if not on_paper:
                        ld.text((xx + 3, dy + 4), wd, font=f, fill=(0, 0, 0, int(90 * a)))
                    ld.text((xx, dy), wd, font=f, fill=hero_col + (int(255 * a),)); drawn = True
                xx += f.getlength(wd + " ")
            if drawn:
                img.alpha_composite(layer, (0, int(yy - f.size * 0.1)))
            yy += lh

    def frame(self, fr: Image.Image, t: float) -> Image.Image:
        i, since = self.at(t)
        sc = self.scene[i]; prev = self.scene[i - 1] if i else sc
        k = ease(since / 0.38) if prev != sc else 1.0
        a, b = (CARD if prev == "card" else FULL), (CARD if sc == "card" else FULL)
        x0, y0, x1, y1 = [int(u + (v - u) * k) for u, v in zip(a, b)]
        rad = int(46 * (1 - k) * (prev == "card") + 46 * k * (sc == "card"))
        img = Image.new("RGBA", (W, H), self.paper + (255,))
        w, h = x1 - x0, y1 - y0
        vid = self.cover(fr, w, h).convert("RGBA")
        m = Image.new("L", (w, h), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), max(0, rad), fill=255)
        if rad > 1:
            sh = Image.new("RGBA", (w + 120, h + 120), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((60, 70, w + 60, h + 70), rad, fill=self.ink + (60,))
            img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)), (x0 - 50, y0 - 50))
        img.paste(vid, (x0, y0), m)
        d = ImageDraw.Draw(img)
        if sc == "card":
            s = ease((since - 0.15) / 0.4)
            if s > 0:
                self.sparkle(d, x1 - 30, y0 + 10, 70 * s, self.P.p)
                d.pieslice((x0 - 120, y1 - 150, x0 + 120, y1 + 90), 270, 360, fill=self.P.s)
                self.sparkle(d, 120, 160, 26 * s, self.P.s)
            if self.show_text:
                self.text(img, t, i, True, (70, 200, 1010, 700))
        else:
            if self.show_text:
                sh = Image.new("RGBA", (W, 760), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
                for yy in range(0, 760, 4):
                    sd.rectangle((0, yy, W, yy + 4), fill=(0, 0, 0, int(130 * k * (1 - yy / 760) ** 1.5)))
                img.alpha_composite(sh)
                self.text(img, t, i, False, (70, 170, 1010, 680))
        return img.convert("RGB")
