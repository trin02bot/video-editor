"""Show looks: professional color grades built as real 3D LUTs (.cube), applied with ffmpeg's lut3d.

Each look is a function on display RGB (0..1). The same function writes the .cube the renderer uses and
grades the preview stills, so what a client picks in the app is what the episode gets. Skin tones are
protected in every look (saturation and tint changes are eased off around skin hues), because these are
people-on-camera shows: a look must never make a face orange, grey or green.

  original  no color changes at all (not even matching the cameras to each other)
  natural   cameras matched and exposure corrected, no look on top
  the rest  matched + corrected + one of the looks below, at `strength` (0..1)
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

SIZE = 33                                   # 33-point cube: the broadcast standard, smooth on gradients

LOOKS = {   # id: (name, one-line description)
    "studio":      ("Daytime Studio", "Bright, clean and flattering. The look of a daytime talk show set."),
    "late_night":  ("Late Night", "Deeper blacks, rich color, warm faces. A network late-night show."),
    "cinematic":   ("Cinematic", "Soft film contrast with cool shadows and warm skin."),
    "warm":        ("Warm Interview", "Golden and soft, like a sit-down interview special."),
    "clean":       ("Clean & Bright", "Neutral, crisp and true to life. A modern video podcast."),
    "documentary": ("Documentary", "Muted, gentle and serious. A long-form documentary."),
    "mono":        ("Black & White", "Rich black and white with real contrast."),
}
NO_LOOK = ("original", "natural", "none")   # "none" is the old name for natural
ALIASES = {"punchy": "late_night"}          # looks from earlier versions


def resolve(look: str) -> str:
    look = (look or "").strip()
    return ALIASES.get(look, look)


# --- building blocks ---------------------------------------------------------------------------------------
def _luma(x):
    return x @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def _scurve(x, amount, pivot=0.45):
    """Film-style contrast around a mid pivot, with soft shoulders (no clipped highlights or crushed blacks)."""
    if amount == 0:
        return x
    k = 1 + 3 * amount
    lo = np.tanh(k * (0 - pivot)); hi = np.tanh(k * (1 - pivot))
    y = (np.tanh(k * (x - pivot)) - lo) / (hi - lo)
    return x + (y - x) * min(1.0, amount * 1.6)


def _skin(x):
    """0..1 weight for skin hues (any complexion: it's about hue, not lightness)."""
    mx = x.max(-1); mn = x.min(-1); c = mx - mn + 1e-6
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    h = np.where(mx == r, ((g - b) / c) % 6, np.where(mx == g, (b - r) / c + 2, (r - g) / c + 4)) * 60
    sat = c / (mx + 1e-6)
    w = np.exp(-((((h + 180) % 360) - 180 - 25) / 22) ** 2)      # centred on ~25 deg (warm orange-red)
    return (w * np.clip((sat - 0.08) / 0.15, 0, 1) * np.clip((mx - 0.08) / 0.15, 0, 1))[..., None]


def _sat(x, s, skin_keep=0.6):
    """Saturation by s, eased toward 1.0 on skin by skin_keep."""
    y = _luma(x)[..., None]
    s_eff = s + (1 - s) * skin_keep * _skin(x)
    return y + (x - y) * s_eff


def _split(x, shadow=(0, 0, 0), high=(0, 0, 0), skin_keep=0.7):
    """Tint shadows and highlights separately (RGB offsets), eased off on skin."""
    y = _luma(x)[..., None]
    ws = np.clip(1 - y / 0.5, 0, 1) ** 1.5; wh = np.clip((y - 0.5) / 0.5, 0, 1) ** 1.5
    keep = 1 - skin_keep * _skin(x)
    return x + keep * (ws * np.array(shadow, np.float32) + wh * np.array(high, np.float32))


def _levels(x, lift=0.0, gain=1.0, gamma=1.0):
    x = lift + x * (gain - lift)
    return np.clip(x, 0, 1) ** (1 / gamma)


def _rolloff(x, knee=0.85):
    """Gentle highlight shoulder: bright shirts and windows keep their detail."""
    over = np.clip(x - knee, 0, None)
    return np.where(x > knee, knee + (1 - knee) * (1 - np.exp(-over / (1 - knee) * 1.6)) / (1 - np.exp(-1.6)), x)


# --- the looks -------------------------------------------------------------------------------------------
def transform(look: str, x: np.ndarray) -> np.ndarray:
    """Apply a look to RGB values in 0..1 (any shape ending in 3)."""
    look = resolve(look)
    x = x.astype(np.float32)
    if look == "studio":
        x = _levels(x, lift=0.012, gain=1.03, gamma=1.04)
        x = _scurve(x, 0.12, 0.42)
        x = _split(x, shadow=(-0.004, 0, 0.008), high=(0.014, 0.004, -0.012))
        x = _sat(x, 1.08, 0.7)
    elif look == "late_night":
        x = _levels(x, lift=-0.012, gain=1.01)
        x = _scurve(x, 0.32, 0.45)
        x = _split(x, shadow=(-0.012, -0.002, 0.02), high=(0.018, 0.006, -0.016))
        x = _sat(x, 1.12, 0.65)
    elif look == "cinematic":
        x = _scurve(x, 0.24, 0.46)
        x = _split(x, shadow=(-0.022, 0.006, 0.03), high=(0.022, 0.006, -0.02), skin_keep=0.8)
        x = _sat(x, 1.02, 0.6)
        x = _levels(x, lift=0.014, gain=0.985)
    elif look == "warm":
        x = x * np.array([1.035, 1.005, 0.955], np.float32)
        x = _scurve(x, 0.1, 0.42)
        x = _levels(x, lift=0.028, gain=0.99, gamma=1.03)
        x = _sat(x, 1.04, 0.6)
    elif look == "clean":
        x = _levels(x, lift=0.0, gain=1.02, gamma=1.02)
        x = _scurve(x, 0.18, 0.45)
        x = _sat(x, 1.05, 0.7)
    elif look == "documentary":
        x = _scurve(x, 0.16, 0.46)
        x = _split(x, shadow=(-0.008, 0.006, 0.006), high=(0.008, 0.004, -0.004))
        x = _sat(x, 0.84, 0.5)
        x = _levels(x, lift=0.03, gain=0.975)
    elif look == "mono":
        y = (x @ np.array([0.30, 0.59, 0.11], np.float32))[..., None]   # warm-weighted: faces keep their shape
        x = _scurve(np.repeat(y, 3, -1), 0.3, 0.45)
        x = _levels(x, lift=0.01, gain=0.99)
    return np.clip(_rolloff(np.clip(x, 0, 1.2)), 0, 1)


def apply(look: str, rgb: np.ndarray, strength: float = 1.0) -> np.ndarray:
    """Grade an image (H x W x 3, uint8 or float 0..1); returns the same dtype."""
    look = resolve(look)
    if look in NO_LOOK or look not in LOOKS or strength <= 0:
        return rgb
    u8 = rgb.dtype == np.uint8
    x = rgb.astype(np.float32) / 255 if u8 else rgb.astype(np.float32)
    y = x + (transform(look, x) - x) * min(strength, 1.0)
    return (np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8) if u8 else y


def cube(look: str, dest_dir: Path, strength: float = 1.0) -> Path | None:
    """Write (once) the .cube for a look at a strength; None for no look. Deterministic, so caches agree."""
    look = resolve(look)
    if look in NO_LOOK or look not in LOOKS or strength <= 0:
        return None
    s = round(min(strength, 1.0), 2)
    f = Path(dest_dir) / f"{look}_{int(s * 100):03d}.cube"
    if f.exists() and f.stat().st_size > 0:
        return f
    f.parent.mkdir(parents=True, exist_ok=True)
    g = np.linspace(0, 1, SIZE, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # .cube order: red changes fastest
    ident = np.stack([r, gg, b], -1).reshape(-1, 3)
    out = ident + (transform(look, ident) - ident) * s
    tmp = f.with_suffix(".tmp")
    with open(tmp, "w") as fh:
        fh.write(f'TITLE "{LOOKS[look][0]}"\nLUT_3D_SIZE {SIZE}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
        np.savetxt(fh, np.clip(out, 0, 1), fmt="%.6f")
    tmp.replace(f)
    return f


def vf(look: str, dest_dir: Path, strength: float = 1.0) -> str:
    """ffmpeg filter (ending in ',') for a look, or '' for none. Works on RGB frames."""
    f = cube(look, dest_dir, strength)
    if f is None:
        return ""
    p = str(f).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    return f"format=gbrp,lut3d=file='{p}':interp=tetrahedral,"


def previews(still: Path, out_dir: Path, strength: float = 1.0) -> list[Path]:
    """One graded copy of a frame per look (plus the untouched original), for the look picker."""
    from PIL import Image
    im = Image.open(still).convert("RGB")
    im.thumbnail((720, 720))
    arr = np.asarray(im)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for look in ("original",) + tuple(LOOKS):
        f = out_dir / f"look_{look}.jpg"
        Image.fromarray(apply(look, arr, strength)).save(f, quality=86)
        files.append(f)
    return files
