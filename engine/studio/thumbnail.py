"""YouTube thumbnails: the guest's best frame, cut out from the background, with bold headline text in the show's color."""
from __future__ import annotations

import subprocess
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import transcribe
from .config import Project
from .media import FPS

FONT_DIR = Path(__file__).parent / "fonts"
SEG_URL = "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite"
W, H = 1280, 720


def _hex(h: str) -> tuple[int, int, int]:
    h = (h or "#2F8BFF").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) == 6 else (47, 139, 255)


def _frame(video: Path, t: float) -> Image.Image | None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-f", "image2pipe",
                        "-vcodec", "png", "-"], capture_output=True, timeout=120)
    if r.returncode or not r.stdout:
        return None
    import io
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def _sharp(im: Image.Image) -> float:
    import cv2
    from PIL import ImageOps
    g = cv2.cvtColor(np.asarray(ImageOps.fit(im, (640, 360), centering=(0.5, 0.3))), cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var()) * (0.6 + 0.4 * min(1.0, g.mean() / 110))


def _mask(im: Image.Image) -> Image.Image:
    """Person cut-out (white = person). Falls back to a soft centre ellipse if the segmenter isn't available."""
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mpp
        from mediapipe.tasks.python import vision
        d = transcribe.MODELS / "mediapipe"; d.mkdir(parents=True, exist_ok=True); m = d / "selfie_segmenter.tflite"
        if not m.exists():
            urllib.request.urlretrieve(SEG_URL, m)
        seg = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
            base_options=mpp.BaseOptions(model_asset_path=str(m)), output_confidence_masks=True))
        res = seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(np.asarray(im))))
        conf = res.confidence_masks[-1].numpy_view()           # last channel = person
        a = (np.clip((conf - 0.35) / 0.3, 0, 1) * 255).astype(np.uint8)
        return Image.fromarray(a, "L").filter(ImageFilter.GaussianBlur(1.2))
    except Exception as e:
        print(f"thumbnail: cut-out unavailable ({e}); using a soft vignette", flush=True)
        m = Image.new("L", im.size, 0); dr = ImageDraw.Draw(m); w, h = im.size
        dr.ellipse((w * 0.18, h * 0.02, w * 0.82, h * 1.4), fill=255)
        return m.filter(ImageFilter.GaussianBlur(40))


def _wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if font.getlength(t) <= width or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    return lines + ([cur] if cur else [])


def compose(frame: Image.Image, text: str, highlight: str, accent: tuple, show: str, out: Path) -> Path:
    from PIL import ImageOps
    fr = ImageOps.fit(frame, (W, H), Image.LANCZOS, centering=(0.5, 0.3))   # crop to shape, never stretch
    mask = _mask(fr)
    # background: the same frame, blurred and darkened, with an accent wash on the text side
    bg = fr.filter(ImageFilter.GaussianBlur(18)).point(lambda v: int(v * 0.45))
    wash = Image.new("RGB", (W, H), accent); g = Image.linear_gradient("L").rotate(90).resize((W, H))
    bg = Image.composite(bg, Image.blend(bg, wash, 0.55), g)
    # the person, bigger, on the right, with a white outline
    sc = 1.18; pw, ph = int(W * sc), int(H * sc)
    person, pm = fr.resize((pw, ph)), mask.resize((pw, ph))
    bb = pm.point(lambda v: 255 if v > 40 else 0).getbbox() or (0, 0, pw, ph)
    cx = (bb[0] + bb[2]) // 2; ox, oy = int(W * 0.72) - cx, H - ph + int(ph * 0.04)
    glow = pm.filter(ImageFilter.MaxFilter(13)).filter(ImageFilter.GaussianBlur(2))
    canvas = bg.copy()
    canvas.paste(Image.new("RGB", (pw, ph), (255, 255, 255)), (ox, oy), glow)
    canvas.paste(person, (ox, oy), pm)
    # headline: up to 3 lines, left side, the highlighted word in the accent (or yellow on a dark accent)
    dr = ImageDraw.Draw(canvas)
    words = text.upper().split(); hl = (highlight or "").upper().strip(".,!?")
    size = 118
    while size > 56:
        f = ImageFont.truetype(str(FONT_DIR / "Inter-Black.otf"), size)
        lines = _wrap(" ".join(words), f, int(W * 0.52))
        if len(lines) <= 3:
            break
        size -= 8
    hlc = (255, 229, 0)                                   # yellow reads on any show color
    y = (H - len(lines) * size * 1.05) / 2 - 10
    for ln in lines:
        x = 54
        for w in ln.split():
            col = hlc if w.strip(".,!?") == hl else (255, 255, 255)
            dr.text((x, y), w, font=f, fill=col, stroke_width=max(4, size // 18), stroke_fill=(0, 0, 0))
            x += f.getlength(w + " ")
        y += size * 1.05
    if show:
        sf = ImageFont.truetype(str(FONT_DIR / "Inter-Bold.otf"), 30)
        dr.rounded_rectangle((44, H - 78, 44 + sf.getlength(show.upper()) + 32, H - 30), 10, fill=accent)
        dr.text((60, H - 74), show.upper(), font=sf, fill=(255, 255, 255))
    canvas.save(out, "JPEG", quality=92)
    return out


def build(proj: Project, video: Path, edl_tl: list[dict], tags: list[dict], lines: str, out_dir: Path, log=print, n: int = 3) -> list[Path]:
    """Up to n thumbnails from sharp close-ups of the guests (never while a name tag is on screen)."""
    from . import llm
    out_dir.mkdir(parents=True, exist_ok=True)
    guests = [p.id for p in proj.people if p.role != "host"] or [p.id for p in proj.people]
    t, cands = 0.0, []
    for s in edl_tl:
        d = (s["k1"] - s["k0"]) / FPS
        parts = s["shot"].split(":")
        if len(parts) > 2 and parts[1] == "single" and parts[2] in guests and d >= 2.5:
            m = t + d / 2
            if not any(g["a"] - 0.5 <= m <= g["b"] + 0.5 for g in tags):
                cands.append(m)
        t += d
    if not cands:
        cands = [t * f for f in (0.2, 0.35, 0.5, 0.65, 0.8)]
    step = max(1, len(cands) // 14); scored = []
    for m in cands[::step][:14]:
        im = _frame(video, m)
        if im is not None:
            scored.append((_sharp(im), m, im))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    picks, used = [], []
    for sc, m, im in scored:                              # best frames, spread through the episode
        if all(abs(m - u) > 60 for u in used):
            picks.append(im); used.append(m)
        if len(picks) >= n:
            break
    texts = llm.thumb_texts(proj, lines, n) or []
    if len(texts) < len(picks):
        base = (proj.brand.guest_line or proj.people[-1].name).split(",")[0]
        texts += [{"text": t, "highlight": t.split()[-1]} for t in (f"{base} OPENS UP", "THE REAL STORY", "NOBODY SAW THIS COMING")][: len(picks) - len(texts)]
    acc = _hex(proj.brand.accent); out = []
    for i, (im, tx) in enumerate(zip(picks, texts), 1):
        try:
            out.append(compose(im, tx["text"], tx.get("highlight", ""), acc, proj.brand.show_name, out_dir / f"Thumbnail_{i}.jpg"))
        except Exception as e:
            log(f"thumbnail {i}: skipped ({str(e).splitlines()[0][:160]})")
    log(f"thumbnails: {len(out)} made")
    return out
