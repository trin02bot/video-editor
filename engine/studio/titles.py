"""Name lower thirds for the full episode: a name tag when each person first speaks (and again after a long
absence), in the same style as the shorts' tag, with colors/position the user picks."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import Project
from .media import FPS

FONT_DIR = Path(__file__).parent / "fonts"
F_NAME = str(FONT_DIR / "Inter-ExtraBold.otf")
F_SUB = str(FONT_DIR / "Inter-SemiBold.otf")
SHOW_S, MIN_TURN, REPEAT_S = 5.5, 3.0, 15 * 60


def _rgb(h: str, default=(255, 255, 255)) -> tuple[int, int, int]:
    h = (h or "").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return default


def style(proj: Project) -> dict:
    """User settings (outputs.lower_thirds) over defaults taken from the show's brand."""
    st = {"on": True, "name_color": "#FFFFFF", "accent": proj.brand.accent or "#2F8BFF", "sub_color": "",
          "box": "#0C0C0E", "box_opacity": 0.78, "position": "left"}
    st.update({k: v for k, v in (proj.outputs.lower_thirds or {}).items() if v not in (None, "")})
    st["sub_color"] = st["sub_color"] or st["accent"]
    return st


def subtitle(proj: Project, i: int) -> str:
    p = proj.people[i]
    if p.title:
        return p.title
    if p.role == "host":
        return f"Host · {proj.brand.show_name}" if proj.brand.show_name else "Host"
    return proj.brand.guest_subline or proj.brand.show_name or ""


def tag_png(name: str, sub: str, st: dict, out: Path, scale: float = 1.0) -> Path:
    """Rounded dark plate, accent bar, name over a small caps subtitle (sized for a 1080-high frame x scale)."""
    fn = ImageFont.truetype(F_NAME, int(46 * scale)); fs = ImageFont.truetype(F_SUB, int(27 * scale))
    sub = sub.strip()
    px, bar = int(30 * scale), int(10 * scale)
    tw = int(max(fn.getlength(name), fs.getlength(sub.upper()) if sub else 0))
    W = tw + 2 * px + bar; H = int((70 + (40 if sub else 0) + 14) * scale)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(14 * scale),
                        fill=_rgb(st["box"], (12, 12, 14)) + (int(255 * float(st["box_opacity"])),))
    d.rounded_rectangle([0, 0, bar, H - 1], radius=int(5 * scale), fill=_rgb(st["accent"], (47, 139, 255)) + (255,))
    d.text((px + bar, int(12 * scale)), name, font=fn, fill=_rgb(st["name_color"]) + (255,))
    if sub:
        d.text((px + bar, int(74 * scale)), sub.upper(), font=fs, fill=_rgb(st["sub_color"], (47, 139, 255)) + (255,))
    im.save(out)
    return out


def windows(proj: Project, tw: list, total: float) -> list[tuple[float, float, int]]:
    """(start, end, person) on the final timeline: each person's first real turn (>= 3 s), and again at
    their next turn after 15 minutes without a tag."""
    runs, cur = [], None
    for a, b, _, who in tw:
        if cur and who == cur[2] and a - cur[1] < 1.0:
            cur[1] = b
        else:
            if cur:
                runs.append(tuple(cur))
            cur = [a, b, who]
    if cur:
        runs.append(tuple(cur))
    last: dict[int, float] = {}; out = []
    for a, b, who in runs:
        if who is None or who < 0 or who >= len(proj.people) or b - a < MIN_TURN:
            continue
        if who in last and a - last[who] < REPEAT_S:
            continue
        s = max(a, 0.6) + 0.4; e = min(s + SHOW_S, total - 0.5)
        if e - s < 2.5 or any(not (e <= x or s >= y) for x, y, _ in out):   # never two tags at once
            continue
        out.append((s, e, who)); last[who] = s
    return out


def attach(proj: Project, edl_tl: list[dict], wins, out_w: int, out_h: int, log=print) -> list[dict]:
    """Copy of the timeline EDL where segments under a tag window carry a "tag" overlay (local times)."""
    st = style(proj)
    if not st["on"] or not wins:
        return edl_tl
    tdir = proj.work_dir / "titles"; tdir.mkdir(exist_ok=True)
    scale = out_h / 1080; pngs = {}
    for _, _, who in wins:
        if who not in pngs:
            p = proj.people[who]
            pngs[who] = str(tag_png(p.name, subtitle(proj, who), st, tdir / f"tag_{p.id}_{out_h}.png", scale))
    margin_x, y = int(90 * scale), int(out_h - 250 * scale)
    out, t = [], 0.0
    for s in edl_tl:
        d = dict(s); n = (s["k1"] - s["k0"]) / FPS
        for a, b, who in wins:
            if a < t + n and b > t:
                w = Image.open(pngs[who]).width
                x = margin_x if st["position"] != "right" else out_w - margin_x - w
                d["tag"] = {"png": pngs[who], "a": round(a - t, 3), "b": round(b - t, 3), "x": x, "y": y,
                            "style": [st[k] for k in sorted(st)]}
                break
        out.append(d); t += n
    log(f"titles: {len(wins)} name tags ({', '.join(proj.people[w].name for _, _, w in wins)})")
    return out


def overlay_vf(tag: dict, n_frames: int) -> str:
    """Filter tail that overlays a tag on the segment's frames ([m] in), fading in/out inside the window."""
    dur = n_frames / FPS; a, b = tag["a"], tag["b"]
    fades = []
    if a > 0:
        fades.append(f"fade=t=in:st={a:.3f}:d=0.3:alpha=1")
    if b < dur:
        fades.append(f"fade=t=out:st={max(0.0, b - 0.3):.3f}:d=0.3:alpha=1")
    f = ",".join(["format=rgba"] + fades)
    return (f"[m];movie={tag['png']},loop=loop=-1:size=1:start=0,setpts=N/{FPS}/TB,{f}[t];"
            f"[m][t]overlay={tag['x']}:{tag['y']}:shortest=1:enable='between(t,{max(0, a):.3f},{b:.3f})',")
