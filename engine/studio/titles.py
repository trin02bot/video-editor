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
          "box": "#0C0C0E", "box_opacity": 0.78, "position": "auto"}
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
    """Broadcast-size name super (sized for a 1080-high frame x scale): slim plate, thin accent bar,
    name over a small caps title line."""
    fn = ImageFont.truetype(F_NAME, int(34 * scale)); fs = ImageFont.truetype(F_SUB, int(19 * scale))
    sub = sub.strip()
    px, bar = int(18 * scale), int(5 * scale)
    tw = int(max(fn.getlength(name), fs.getlength(sub.upper()) + len(sub) * 0.6 * scale if sub else 0))
    W = tw + 2 * px + bar; H = int((52 + (30 if sub else 0) + 8) * scale)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W - 1, H - 1], radius=int(6 * scale),
                        fill=_rgb(st["box"], (12, 12, 14)) + (int(255 * float(st["box_opacity"])),))
    d.rectangle([0, 0, bar - 1, H - 1], fill=_rgb(st["accent"], (47, 139, 255)) + (255,))
    d.text((px + bar, int(9 * scale)), name, font=fn, fill=_rgb(st["name_color"]) + (255,))
    if sub:
        d.text((px + bar, int(59 * scale)), sub.upper(), font=fs, fill=_rgb(st["sub_color"], (47, 139, 255)) + (255,))
    im.save(out)
    return out


def windows(proj: Project, tw: list, total: float) -> list[dict]:
    """Automatic tags on the final timeline: each person's first real turn (>= 3 s), and again at their
    next turn after 15 minutes without a tag."""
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
        if e - s < 2.5 or any(not (e <= x["a"] or s >= x["b"]) for x in out):   # never two tags at once
            continue
        p = proj.people[who]
        out.append({"a": s, "b": e, "who": p.id, "name": p.name, "sub": subtitle(proj, who)}); last[who] = s
    return out


def to_master(t: float, keep) -> float:
    acc = 0.0
    for a, b in keep:
        d = (b - a) / FPS
        if t < acc + d:
            return a / FPS + t - acc
        acc += d
    return keep[-1][1] / FPS if keep else t


def plan(proj: Project, tw: list, keep, total: float) -> list[dict]:
    """The tags to draw: the user's own list when they edited it in the app (master-time starts, so they
    follow later cuts), otherwise the automatic ones."""
    from .deliver import map_time
    lt = proj.outputs.lower_thirds or {}
    if not lt.get("manual"):
        return windows(proj, tw, total)
    idx = {p.id: i for i, p in enumerate(proj.people)}; out = []
    for t in sorted(lt.get("tags") or [], key=lambda t: float(t.get("start", 0))):
        a = map_time(float(t.get("start", 0)), keep)
        if a is None:                                     # that moment was cut from the episode
            continue
        who = t.get("who") or ""; i = idx.get(who)
        name = (t.get("name") or "").strip() or (proj.people[i].name if i is not None else "")
        if not name:
            continue
        sub = t.get("title") if t.get("title") is not None and str(t.get("title")).strip() else (subtitle(proj, i) if i is not None else "")
        b = min(a + max(1.5, float(t.get("dur") or SHOW_S)), total - 0.2)
        if out and a < out[-1]["b"]:                      # overlapping tags: the later one waits its turn
            a = out[-1]["b"] + 0.2
        if b - a >= 1.0:
            w = {"a": a, "b": b, "who": who, "name": name, "sub": str(sub or "").strip()}
            if t.get("x") is not None and t.get("y") is not None:      # placed by hand: top-left corner, as fractions of the frame
                w["fx"], w["fy"] = float(t["x"]), float(t["y"])
            out.append(w)
    return out


def describe(tags: list[dict], keep) -> list[dict]:
    """Tags as the app edits them: master-time start, duration, person, name, title."""
    return [{"start": round(to_master(t["a"], keep), 3), "dur": round(t["b"] - t["a"], 2), "who": t["who"],
             "name": t["name"], "title": t["sub"], **({"x": t["fx"], "y": t["fy"]} if "fx" in t else {}),
             **({"px": round(t["x"] / t["W"], 4), "py": round(t["y"] / t["H"], 4)} if "W" in t else {})} for t in tags]


def _anchor(proj: Project, fc, seg: dict, who: str) -> float | None:
    """Where (0..1 across the output frame) the tagged person's face is in this shot, if known."""
    if not fc or not who:
        return None
    from . import faces, media
    cam = seg["shot"].split(":")[0]
    try:
        m, _ = faces.median_pos(fc, cam, who, seg["k0"] / FPS, seg["k1"] / FPS)
        if m is None:
            return None
        W = media.probe(proj.cam(cam).files[0])["width"]; x, _, w, _ = seg["crop"]
        f = (m[0] * W - x) / w
        return f if 0.03 < f < 0.97 else None
    except Exception:
        return None


def attach(proj: Project, edl_tl: list[dict], wins: list[dict], out_w: int, out_h: int, log=print, fc=None) -> list[dict]:
    """Copy of the timeline EDL where segments under a tag window carry a "tag" overlay (local times).
    Like a TV talk show, each tag sits under the person it names (their side of the frame)."""
    import hashlib
    st = style(proj)
    if not st["on"] or not wins:
        return edl_tl
    tdir = proj.work_dir / "titles"; tdir.mkdir(exist_ok=True)
    scale = out_h / 1080; pngs = {}
    for w in wins:
        k = (w["name"], w["sub"])
        if k not in pngs:
            h = hashlib.sha1(repr((k, sorted(st.items()), out_h, 2)).encode()).hexdigest()[:12]
            pngs[k] = str(tag_png(w["name"], w["sub"], st, tdir / f"tag_{h}.png", scale))
    margin, y = int(70 * scale), int(out_h - 190 * scale)
    starts, t = [], 0.0
    for s in edl_tl:
        starts.append(t); t += (s["k1"] - s["k0"]) / FPS
    order = proj.master.order or [p.id for p in proj.people]
    for w in wins:                                       # one position per tag, from the shot where it appears
        pw, ph = Image.open(pngs[(w["name"], w["sub"])]).size
        w["W"], w["H"] = out_w, out_h                    # so describe() can tell the app where it landed
        fx, fy = (w["fx"], w["fy"]) if "fx" in w else (st.get("x"), st.get("y")) if st["position"] == "custom" else (None, None)
        if fx is not None and fy is not None:            # wherever the user put it
            w["x"] = int(min(max(0, float(fx) * out_w), out_w - pw)); w["y"] = int(min(max(0, float(fy) * out_h), out_h - ph))
            continue
        w["y"] = y
        i = max(0, next((j for j, s0 in enumerate(starts) if s0 > w["a"]), len(starts)) - 1)
        f = _anchor(proj, fc, edl_tl[i], w["who"]) if st["position"] == "auto" else None
        if f is not None:
            x = f * out_w - pw / 2                       # centred under the person
        else:
            side = st["position"] if st["position"] in ("left", "right") else \
                ("right" if w["who"] in order and order.index(w["who"]) >= len(order) / 2 else "left")
            x = margin if side == "left" else out_w - margin - pw
        w["x"] = int(min(max(margin, x), out_w - margin - pw))
    out, t = [], 0.0
    for s in edl_tl:
        d = dict(s); n = (s["k1"] - s["k0"]) / FPS
        for w in wins:
            if w["a"] < t + n and w["b"] > t:
                d["tag"] = {"png": pngs[(w["name"], w["sub"])], "a": round(w["a"] - t, 3), "b": round(w["b"] - t, 3), "x": w["x"], "y": w["y"]}
                break
        out.append(d); t += n
    log(f"titles: {len(wins)} name tags ({', '.join(w['name'] for w in wins)})")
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
