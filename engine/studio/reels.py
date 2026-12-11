"""Reels Studio: turn a talking-to-camera phone video (or a wide interview shot) into a branded, captioned reel.

Every automatic edit is ON by default and can be switched off per reel (zoom sound effects are the one OFF default):
  trim      cut pauses and filler words ("um", "uh"), cuts land between words
  zoom      punch-in zooms on cuts and new ideas (hide the jump), face-tracked vertical framing
  opening   one of nine template openings over the first seconds, in the brand's colors, with editable wording
  captions  word-by-word captions in the brand color ("pop") or two-line sentences ("clean")
  emphasis  key words pop on their own, bigger
  music     a soft bed under the voice (ducks while they talk); the studio's own library first
  end_card  a short brand card at the end (show name)
  sfx       whooshes on the zooms (off by default)

Inputs come from projects.reel (template, opening wording, settings, caption fixes). Results: the reel MP4, an SRT,
a cover image, and "auto" data for the app (caption lines with words to double-check, the suggested opening wording,
a post caption).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from . import reel_templates as rt
from . import media, score

W, H, FPS, SR = 1080, 1920, 30, 48000
DEFAULTS = {"trim": True, "zoom": True, "opening": True, "captions": True, "emphasis": True, "music": True,
            "end_card": True, "sfx": False}
OPENING_SECONDS = 4.0
MAX_UPSCALE = 2.1                      # framing rule: no more than ~2.1x upscale on vertical output
PRESET = os.environ.get("STUDIO_X264_PRESET", "medium")
STOP = set("a an the and or but so to of in on at for with is are was were be been it its i you we they he she my your our "
           "their this that these those just like really very can will would should could do does did have has had not "
           "going gonna get got me us them him her as if then than when what who how about from up out".split())


def settings(reel: dict) -> dict:
    return {**DEFAULTS, **{k: bool(v) for k, v in (reel.get("settings") or {}).items() if k in DEFAULTS}}


# ------------------------------------------------------------------ media
def probe(src: str) -> dict:
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height:stream_side_data=rotation:stream_tags=rotate:format=duration", "-of", "json", src],
                                  capture_output=True, text=True, check=True).stdout)
    s = d["streams"][0]; w, h = int(s["width"]), int(s["height"])
    rot = 0
    for sd in s.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    rot = rot or int(float((s.get("tags") or {}).get("rotate", 0) or 0))
    if abs(rot) % 180 == 90:
        w, h = h, w
    return {"w": w, "h": h, "dur": float(d["format"]["duration"])}


def audio16(src: str, dst: Path) -> np.ndarray:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src] + media.amap(src) + ["-ac", "1", "-ar", "16000", str(dst)], check=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(dst), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


# ------------------------------------------------------------------ transcript
def transcribe(x: np.ndarray, work: Path, model_name: str, log=print) -> list[dict]:
    """Words [{s, e, w, p}] (p = Whisper's confidence). Cached; a words.json placed in work/ is used as-is."""
    f = work / "words.json"
    if f.exists():
        return json.loads(f.read_text())
    from . import transcribe as tr
    log(f"transcribe: {len(x) / 16000:.0f}s")
    model = tr._model(model_name)
    segs, _ = model.transcribe(x, language="en", beam_size=5, word_timestamps=True, vad_filter=True,
                               initial_prompt="Um, uh, so, hmm. Conversational English.", condition_on_previous_text=False)
    words = [{"s": round(w.start, 3), "e": round(w.end, 3), "w": w.word.strip(), "p": round(float(w.probability), 3)}
             for s in segs for w in s.words if w.word.strip()]
    f.write_text(json.dumps(words))
    return words


def is_filler(w: str) -> bool:
    from .transcribe import is_filler as f
    return f(w)


def lines_from_words(words: list[dict]) -> list[dict]:
    """Caption lines for the app's wording editor (source time), with words Whisper wasn't sure of."""
    out, cur = [], []

    def flush():
        if cur:
            txt = re.sub(r"\s+([,.?!])", r"\1", " ".join(w["w"] for w in cur))
            out.append({"s": cur[0]["s"], "e": cur[-1]["e"], "text": txt,
                        "check": [w["w"].strip(",.?!") for w in cur if w.get("p", 1) < 0.45 and len(w["w"]) > 2]})
            cur.clear()
    for w in words:
        if is_filler(w["w"]):
            continue
        if cur and (w["s"] - cur[-1]["e"] > 0.6 or len(" ".join(c["w"] for c in cur + [w])) > 44):
            flush()
        cur.append(w)
        if w["w"].endswith((".", "?", "!")) and len(cur) > 2:
            flush()
    flush()
    return out


def words_from_lines(lines: list[dict], spoken: list[dict] | None = None) -> list[dict]:
    """Edited lines -> timed words. A line with the same number of words as was spoken keeps each word's real timing
    (fixing a misheard word stays in sync); otherwise its words share the line's span, weighted by length.
    *Starred* words are the client's pick for the big payoff words (editorial styles)."""
    out = []
    for ln in lines:
        toks = str(ln.get("text", "")).split(); s, e = float(ln["s"]), float(ln["e"])
        if not toks or e <= s:
            continue
        star, on = [], False                          # *one* or *several words* in stars
        for t in toks:
            opens = t.startswith("*"); closes = t.rstrip(".,;:!?").endswith("*") and (len(t.strip("*.,;:!?")) > 0)
            star.append(on or opens); on = (on or opens) and not closes
        kept = [(t.replace("*", ""), st) for t, st in zip(toks, star) if t.replace("*", "")]
        toks, star = [t for t, _ in kept], [st for _, st in kept]
        if not toks:
            continue
        orig = [w for w in (spoken or []) if s - 0.02 <= (w["s"] + w["e"]) / 2 <= e + 0.02]
        if len(orig) == len(toks):
            ts = [(w["s"], w["e"]) for w in orig]
        else:
            wts = np.array([len(t) + 2 for t in toks], float); edges = s + (e - s) * np.concatenate([[0], np.cumsum(wts) / wts.sum()])
            ts = [(float(edges[i]), float(edges[i + 1])) for i in range(len(toks))]
        out += [{"s": float(a), "e": float(b), "w": t, "p": 1.0, **({"star": True} if st else {})} for (a, b), t, st in zip(ts, toks, star)]
    return out


# ------------------------------------------------------------------ cuts
def plan_cuts(words: list[dict], dur: float, x16: np.ndarray, trim: bool) -> list[tuple[float, float]]:
    """Keep ranges (source seconds). Removes long pauses and filler words; every edge snaps to the quietest 10 ms nearby."""
    if not trim or not words:
        return [(0.0, dur)]
    hop = 160; e = x16[: len(x16) // hop * hop].reshape(-1, hop); rms = np.sqrt((e ** 2).mean(1) + 1e-12)

    def quiet(t, r=0.06):
        a, b = max(0, int((t - r) * 100)), min(len(rms), int((t + r) * 100))
        return (a + int(np.argmin(rms[a:b]))) / 100 if b > a else t
    cuts = []
    spoken = [w for w in words if not is_filler(w["w"])]
    if not spoken:
        return [(0.0, dur)]
    cuts.append((0.0, max(0.0, spoken[0]["s"] - 0.15)))
    for i, w in enumerate(words):
        if is_filler(w["w"]):
            prev = words[i - 1]["e"] if i else 0.0; nxt = words[i + 1]["s"] if i + 1 < len(words) else dur
            cuts.append((max(prev + 0.02, w["s"] - 0.04), min(nxt - 0.02, w["e"] + 0.04)))
    norm = [re.sub(r"[^a-z']", "", w["w"].lower()) for w in spoken]
    i = 0
    while i < len(spoken):                            # stutters and doubles ("you know you know", "the the"): keep the last
        for n in (3, 2, 1):
            if i + 2 * n <= len(spoken) and norm[i:i + n] == norm[i + n:i + 2 * n] and all(norm[i:i + n]):
                cuts.append((spoken[i]["s"] - 0.02, spoken[i + n]["s"] - 0.03)); i += n - 1; break
        i += 1
    for a, b in zip(spoken, spoken[1:]):
        if b["s"] - a["e"] > 0.45:
            cuts.append((a["e"] + 0.12, b["s"] - 0.08))
    cuts.append((min(dur, spoken[-1]["e"] + 0.45), dur))
    cuts = sorted((quiet(a) if a > 0 else 0.0, quiet(b) if b < dur else dur) for a, b in cuts if b - a > 0.08)
    merged: list[list[float]] = []
    for a, b in cuts:
        if merged and a <= merged[-1][1] + 0.05:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    keep, t0 = [], 0.0
    for a, b in merged:
        if a > t0:
            keep.append((t0, a))
        t0 = max(t0, b)
    if t0 < dur:
        keep.append((t0, dur))
    return [(round(a, 3), round(b, 3)) for a, b in keep if b - a > 0.2] or [(0.0, dur)]


def omap(t: float, keep) -> float | None:
    acc = 0.0
    for a, b in keep:
        if t < a:
            return None
        if t <= b:
            return acc + t - a
        acc += b - a
    return None


# ------------------------------------------------------------------ framing
def faces(src: str, dur: float, info: dict, work: Path, log=print) -> np.ndarray:
    """rows [t, cx, cy, w, h, mouth] (normalized) at 10/s. MediaPipe when available, else OpenCV's face cascade."""
    f = work / "faces.npy"
    if f.exists():
        return np.load(f)
    rows = None
    try:
        from . import faces as fc
        r = fc._detect_file(src, 0.0, dur, 640)
        rows = np.asarray(r)[:, :6] if len(r) else np.zeros((0, 6))
    except Exception as e:
        log(f"faces: mediapipe unavailable ({type(e).__name__}); using OpenCV")
    if rows is None:
        import cv2
        cas = cv2.CascadeClassifier(os.environ.get("STUDIO_HAAR") or cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        aw = 540; ah = int(round(aw * info["h"] / info["w"] / 2)) * 2
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-vf", f"fps=4,scale={aw}:{ah}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                             stdout=subprocess.PIPE)
        out, i = [], 0
        while True:
            b = p.stdout.read(aw * ah)
            if len(b) < aw * ah:
                break
            g = np.frombuffer(b, np.uint8).reshape(ah, aw)
            for (x, y, w, h) in cas.detectMultiScale(g, 1.1, 6, minSize=(aw // 12, aw // 12)):
                out.append([i / 4, (x + w / 2) / aw, (y + h / 2) / ah, w / aw, h / ah, np.nan])
            i += 1
        rows = np.array(out) if out else np.zeros((0, 6))
    np.save(f, rows)
    return rows


def subject(fc: np.ndarray, a: float, b: float) -> tuple[float, float, float]:
    """Who to frame between a and b: the person whose mouth moves most (interviews), else the biggest face."""
    if not len(fc):
        return 0.5, 0.4, 0.2
    m = (fc[:, 0] >= a - 0.5) & (fc[:, 0] <= b + 0.5); sel = fc[m] if m.sum() >= 2 else fc
    bins = np.round(sel[:, 1] * 6)                    # people side by side -> group by horizontal position
    best, score_best = None, -1.0
    for k in np.unique(bins):
        g = sel[bins == k]
        mv = np.nanstd(g[:, 5]) if np.isfinite(g[:, 5]).sum() >= 3 else 0.0
        sc = mv * 50 + np.median(g[:, 3]) + len(g) / max(1, len(sel)) * 0.1
        if sc > score_best:
            best, score_best = g, sc
    return float(np.median(best[:, 1])), float(np.median(best[:, 2])), float(np.median(best[:, 4]))


def plan_pieces(keep, words, zoom: bool) -> list[tuple[float, float, float]]:
    """Split keep ranges at new ideas; alternate framing so every cut changes the shot size."""
    starts = {"because", "but", "if", "that", "we", "so", "and", "now", "here", "the"}
    beats = [w["s"] for i, w in enumerate(words) if i and words[i - 1]["w"].endswith((".", "?", "!", ","))
             and w["w"].lower().strip(",.") in starts]
    pieces = []
    for a, b in keep:
        inner: list[float] = []
        for t in beats:
            if a + 1.4 < t < b - 1.4 and (not inner or t - inner[-1] > 1.8):
                inner.append(t)
        edges = [a] + inner + [b]
        pieces += [[p, q] for p, q in zip(edges, edges[1:])]
    Z = [1.0, 1.18, 1.0, 1.28, 1.08, 1.22]
    return [(p, q, Z[i % len(Z)] if zoom else 1.0) for i, (p, q) in enumerate(pieces)]


def crop_for(info, fc, a, b, z) -> tuple[int, int, int, int]:
    sw, sh = info["w"], info["h"]
    cw = min(sw, sh * 9 / 16); ch = cw * 16 / 9
    z = max(1.0, min(z, MAX_UPSCALE * cw / W)) if cw / W < 1 else min(z, 1.35)
    w, h = cw / z, ch / z
    cx, cy, fh = subject(fc, a, b)
    x0 = min(max(cx * sw - w / 2, 0), sw - w); y0 = min(max(cy * sh - 0.36 * h, 0), sh - h)
    ev = lambda v: int(round(v / 2) * 2)
    return ev(w), ev(h), ev(x0), ev(y0)


# ------------------------------------------------------------------ captions (ASS)
def _ts(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def emphasis(vis: list[dict]) -> set[int]:
    """Key words that pop on their own: long, meaningful words, at most one every ~2.5 s."""
    out, last = set(), -9.0
    for i, w in enumerate(vis):
        k = re.sub(r"[^a-z']", "", w["w"].lower())
        if len(k) >= 7 and k not in STOP and w["s"] - last > 2.5:
            out.add(i); last = w["s"]
    return out


def ass(vis: list[dict], P: rt.Palette, style: str, pops: bool, start_at: float, total: float, path: Path) -> Path:
    hdr = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: {2 if style == 'pop' else 0}\n\n"
           "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
           "Style: Pop,Inter Black,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,7,5,5,60,60,0,1\n"
           f"Style: Key,Inter Black,120,{P.ass()},&H00FFFFFF,&H00000000,&H90000000,0,0,0,0,100,100,0,0,1,8,6,5,60,60,0,1\n"
           "Style: Clean,Inter,66,&H00FFFFFF,&H70FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,0,3,2,110,110,330,1\n\n"
           "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    vis = [w for w in vis if w["s"] >= start_at - 0.01]
    ev: list[str] = []
    if style == "clean":
        lines, cur = [], []
        for w in vis:
            if cur and (len(" ".join(c["w"] for c in cur + [w])) > 34 or w["s"] - cur[-1]["e"] > 0.5):
                lines.append(cur); cur = []
            cur.append(w)
        if cur:
            lines.append(cur)
        for i, l in enumerate(lines):
            end = min(lines[i + 1][0]["s"] if i + 1 < len(lines) else l[-1]["e"] + 0.4, total)
            txt = r"{\fad(80,60)}" + " ".join(r"{\k%d}" % max(1, int(((l[k + 1]["s"] if k + 1 < len(l) else w["e"]) - w["s"]) * 100)) + w["w"]
                                                for k, w in enumerate(l))
            ev.append(f"Dialogue: 0,{_ts(l[0]['s'])},{_ts(end)},Clean,,0,0,0,,{txt}")
    else:
        keys = emphasis(vis) if pops else set()
        groups, cur = [], []
        for i, w in enumerate(vis):
            brk = cur and (len(cur) >= 3 or len(" ".join(c["w"] for c in cur + [w])) > 15 or w["s"] - cur[-1]["e"] > 0.35
                           or cur[-1]["w"].endswith((".", "?", "!")))
            if i in keys or brk:
                if cur:
                    groups.append(cur)
                cur = []
            cur.append({**w, "key": i in keys})
            if i in keys:
                groups.append(cur); cur = []
        if cur:
            groups.append(cur)
        acc = P.ass()
        for gi, g in enumerate(groups):
            nxt = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else None
            g_end = min(nxt if nxt is not None and nxt - g[-1]["e"] < 0.6 else g[-1]["e"] + 0.25, total)
            for k, w in enumerate(g):
                s = w["s"]; e = g[k + 1]["s"] if k + 1 < len(g) else g_end
                if e <= s:
                    continue
                if w["key"]:
                    ev.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Key,,0,0,0,,"
                              + r"{\an5\pos(540,1180)\fscx70\fscy70\t(0,110,\fscx108\fscy108)\t(110,200,\fscx100\fscy100)}" + w["w"].upper())
                    continue
                parts = []
                for j, v in enumerate(g[: k + 1]):
                    t = v["w"].upper().replace("{", "(").replace("}", ")")
                    parts.append(r"{\c" + acc + r"\fscx92\fscy92\t(0,90,\fscx108\fscy108)\t(90,180,\fscx100\fscy100)}" + t
                                 + r"{\c&H00FFFFFF&\fscx100\fscy100}" if j == k else t)
                ev.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Pop,,0,0,0,," + r"{\an5\pos(540,1180)}" + " ".join(parts))
    path.write_text(hdr + "\n".join(ev) + "\n")
    return path


def srt(vis: list[dict], path: Path) -> Path:
    def ts(t):
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d},{int(round(t % 1 * 1000)) % 1000:03d}"
    lines, cur = [], []
    for w in vis:
        if cur and (len(" ".join(c["w"] for c in cur + [w])) > 42 or w["s"] - cur[-1]["e"] > 0.6):
            lines.append(cur); cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    path.write_text("\n".join(f"{i + 1}\n{ts(l[0]['s'])} --> {ts(l[-1]['e'])}\n{' '.join(w['w'] for w in l)}\n" for i, l in enumerate(lines)))
    return path


# ------------------------------------------------------------------ opening wording
def auto_opening(words: list[dict], show: str, llm_model: str) -> dict:
    """Suggested wording for the opening (the client can change all of it). Claude when available, else the first line."""
    text = " ".join(w["w"] for w in words if not is_filler(w["w"]))
    if len(text.split()) < 8:                          # silent or nearly silent video: nothing to write from
        return {"kicker": show if show and len(show) <= 18 else "Watch this", "line1": "Watch", "line2": "this",
                "big_word": "Watch", "sub": "", "post_caption": ""}
    from . import llm
    r = llm.reel_opening(llm_model, text[:6000], show)
    if r:
        return {k: str(r.get(k, "")).strip() for k in ("kicker", "line1", "line2", "big_word", "sub", "post_caption")}
    sents = re.split(r"(?<=[.?!])\s+", text.strip()) if text.strip() else [""]
    first = sents[0]
    toks = [t.strip(",.?!") for t in first.split()][:7]
    half = (len(toks) + 1) // 2
    pool = [t.strip(",.?!") for t in " ".join(sents[:2]).split()][:40]
    cand = [t for t in pool if t.lower() not in STOP and 5 <= len(t) <= 9]
    big = max(cand, key=len, default=(toks[0] if toks else ""))
    return {"kicker": show if show and len(show) <= 18 else "Watch this", "line1": " ".join(toks[:half]), "line2": " ".join(toks[half:]),
            "big_word": big, "sub": first[:60], "post_caption": first[:200]}


# ------------------------------------------------------------------ the edit
def run(src: str, work: Path, out_dir: Path, name: str, reel: dict, kit: dict, music: list[str] | None = None,
        whisper_model: str = "medium.en", llm_model: str = "claude-opus-5-5", log=print, progress=lambda f: None) -> dict:
    """Edit one reel. Returns {"outputs": {...files}, "auto": {...data for the app}}."""
    work.mkdir(parents=True, exist_ok=True); out_dir.mkdir(parents=True, exist_ok=True)
    S = settings(reel); P = rt.Palette.from_kit(kit)
    info = probe(src); dur = info["dur"]
    progress(0.03)
    x16 = audio16(src, work / "a16.wav")
    words = transcribe(x16, work, whisper_model, log)
    progress(0.25)
    auto_lines = lines_from_words(words)
    spoken = [w for w in words if not is_filler(w["w"])]
    cap_words = words_from_lines(reel["captions"], spoken) if reel.get("captions") else spoken
    keep = plan_cuts(words, dur, x16, S["trim"])
    total = sum(b - a for a, b in keep)
    log(f"cut: {dur:.1f}s -> {total:.1f}s ({len(keep)} parts)")
    fc = faces(src, dur, info, work, log)
    progress(0.4)
    pieces = plan_pieces(keep, words, S["zoom"])

    # opening wording: the client's, else a suggestion
    auto = reel.get("auto") or {}
    suggested = auto.get("opening") if auto.get("opening") and auto.get("opening_for") == hashlib.md5(json.dumps(words).encode()).hexdigest() else None
    if not suggested:
        suggested = auto_opening(words, P.show, llm_model)
    template = reel.get("template") or "headline"
    text = {**suggested, **{k: v for k, v in (reel.get("opening") or {}).items() if v is not None}}
    open_s = float(reel.get("opening_seconds") or OPENING_SECONDS) if S["opening"] and template in rt.DRAW else 0.0
    open_s = min(open_s, max(0.0, total - 0.5))

    # 1) the cut: framing per piece, voice
    fcx, vl, al = [], [], []
    for i, (a, b, z) in enumerate(pieces):
        w, h, x0, y0 = crop_for(info, fc, a, b, z)
        fcx.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS,crop={w}:{h}:{x0}:{y0},scale={W}:{H}:flags=lanczos,setsar=1,fps={FPS}[v{i}]")
        fcx.append(f"[0:a:{media.best_audio(src) or 0}]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.012,afade=t=out:st={max(0, b - a - 0.012):.3f}:d=0.012[a{i}]")
        vl.append(f"[v{i}][a{i}]")
    fcx.append("".join(vl) + f"concat=n={len(pieces)}:v=1:a=1[vc][ac]")
    fcx.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=9,aresample=48000,aformat=channel_layouts=stereo[ao]")
    (work / "cut.txt").write_text(";\n".join(fcx))
    base, voice = work / "base.mp4", work / "voice.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex_script", str(work / "cut.txt"), "-map", "[vc]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", str(base),
                    "-map", "[ao]", "-c:a", "pcm_s16le", str(voice)], check=True)
    progress(0.6)

    # 2) captions on the new clock
    vis = []
    for j, w in enumerate(cap_words):
        s, e = omap(w["s"], keep), omap(w["e"], keep)
        m = omap((w["s"] + w["e"]) / 2, keep)
        if m is None:
            continue
        vis.append({"w": w["w"], "s": s if s is not None else m, "e": e if e is not None else m + 0.15, "src": j, **({"star": True} if w.get("star") else {})})
    style = reel.get("caption_style") or "editorial"
    ed = None
    if style in ("editorial", "editorial_bold"):            # designed edit: kinetic two-size type + changing layouts
        from . import editorial, llm
        plan = None
        if S["captions"] and vis and not any(w.get("star") for w in vis):   # the client picked the big words: use theirs
            try:
                plan = llm.reel_phrases(llm_model, [w["w"] for w in vis])
            except Exception as e:
                log(f"phrases: heuristic ({e})")
        track, acc = [], 0.0                                 # where the face is in the cut, piece by piece (for the card framing)
        for a, b, z in pieces:
            cw, chh, cx0, cy0 = crop_for(info, fc, a, b, z); fx, fy, fh = subject(fc, a, b)
            track.append((acc, acc + b - a, (fx * info["w"] - cx0) / cw * W, (fy * info["h"] - cy0) / chh * H)); acc += b - a
        ed = editorial.Editorial(P, vis, total, "bold" if style == "editorial_bold" else "serif", plan, show_text=S["captions"], track=track)
        open_s = 0.0                                        # the design itself is the opening
        if S["captions"] and not reel.get("captions"):    # the editor shows one line per on-screen phrase, big words in *stars*
            auto_lines = [{"s": round(cap_words[p[0]["src"]]["s"], 3), "e": round(cap_words[p[-1]["src"]]["e"], 3),
                           "text": " ".join(w["w"] for w in p if not w["hero"]) + (" " if any(not w["hero"] for w in p) else "")
                                   + "*" + " ".join(w["w"] for w in p if w["hero"]) + "*"} for p in ed.ph if any(w["hero"] for w in p)]
    sub = ass(vis, P, style if style in ("pop", "clean") else "pop", S["emphasis"], open_s if template == "notebook" else 0.0, total, work / "captions.ass")
    srt_f = srt(vis, out_dir / f"{name}_Captions.srt")

    # 3) opening + captions + end card, one encode
    card = None
    if S["end_card"] and P.show:
        card = Image.new("RGB", (W, H), P.ink); from PIL import ImageDraw
        d = ImageDraw.Draw(card); f = rt.fit(P.show.upper(), rt.head(P, "archivo"), 940, 120)
        d.text((W // 2, H // 2 - 40), P.show.upper(), font=f, fill=P.paper, anchor="mb")
        d.rectangle((W // 2 - 90, H // 2 + 10, W // 2 + 90, H // 2 + 18), fill=P.p)
        d.text((W // 2, H // 2 + 60), "FOLLOW FOR MORE", font=rt.font("mono_b", 40), fill=P.p, anchor="mt")
    card_s = 1.6 if card is not None else 0.0
    mattes: dict[int, Image.Image] = {}
    session = None

    def matte_for(img: Image.Image, fi: int):
        nonlocal session
        k = fi // 3                                  # person matte at 10/s
        if k not in mattes:
            if session is None:
                from rembg import new_session
                session = new_session("u2net_human_seg")
            from rembg import remove
            mattes.clear(); mattes[k] = remove(img, session=session, only_mask=True).convert("L")
        return mattes[k]
    video = work / "video.mp4"
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(base), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-vf", f"subtitles={sub}:fontsdir={rt.FONTS},format=yuv420p" if S["captions"] and ed is None else "format=yuv420p",
                            "-c:v", "libx264", "-preset", PRESET, "-crf", "19", "-maxrate", "10M", "-bufsize", "20M", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(video)], stdin=subprocess.PIPE)
    n, fi, cover = W * H * 3, 0, None
    while True:
        b = dec.stdout.read(n)
        if len(b) < n:
            break
        t = fi / FPS
        if ed is not None:
            styled = ed.frame(Image.frombuffer("RGB", (W, H), b, "raw", "RGB", 0, 1), t)
            if cover is None and t >= 1.5:
                cover = styled.copy()
            b = styled.tobytes()
        elif t < open_s:
            fr = Image.frombuffer("RGB", (W, H), b, "raw", "RGB", 0, 1)
            styled = rt.render_frame(template, fr, t, open_s, text, P, lambda fr=fr, fi=fi: matte_for(fr, fi))
            if cover is None and t >= min(1.2, open_s / 2):
                cover = styled.copy()
            b = styled.convert("RGB").tobytes()
        elif cover is None and t >= 1.0:
            cover = Image.frombuffer("RGB", (W, H), b, "raw", "RGB", 0, 1).copy()
        enc.stdin.write(b); fi += 1
        if fi % 60 == 0:
            progress(0.6 + 0.3 * min(1.0, t / max(total, 1)))
    if card is not None:
        black = Image.new("RGB", (W, H), (0, 0, 0))
        for k in range(int(card_s * FPS)):
            a = min(1.0, k / 8, (card_s * FPS - 1 - k) / 8)
            enc.stdin.write(Image.blend(black, card, max(0.0, a)).tobytes())
    enc.stdin.close(); enc.wait(); dec.wait()
    if enc.returncode:
        raise RuntimeError("reel encode failed")

    # 4) sound: voice + music bed (ducked) + optional zoom whooshes
    L = total + card_s
    ins, mix = ["-i", str(video), "-i", str(voice)], ["[1:a]apad[vo]"]
    labels = ["[vo]"]
    if S["music"]:
        mf = work / "music.wav"
        if music:
            pick = music[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(music)]
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", pick, "-t", f"{L + 0.5:.2f}", "-ac", "2", "-ar", str(SR), str(mf)], check=True)
        else:
            score.upbeat_score(str(mf), L + 0.5, L - 0.4, bpm=float(reel.get("music_bpm") or 96))
        ins += ["-i", str(mf)]
        mix += ["[vo]asplit=2[vo2][key]", f"[{len(ins) // 2 - 1}:a]volume={float(reel.get('music_level') or 0.15):.2f},afade=t=out:st={max(0, L - 1.0):.2f}:d=1.0[m]",
                "[m][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=350[md]"]
        labels = ["[vo2]", "[md]"]
    if S["sfx"] and S["zoom"]:
        sf = work / "sfx.wav"; times = [omap(a, keep) for a, b, z in pieces[1:]]
        score.sfx_track(str(sf), L + 0.5, [("whoosh", t) for t in times if t is not None])
        ins += ["-i", str(sf)]; mix.append(f"[{len(ins) // 2 - 1}:a]volume=0.3[sx]"); labels.append("[sx]")
    mix.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=first,atrim=0:{L:.3f},afade=t=out:st={max(0, L - 0.4):.3f}:d=0.4[aout]")
    final = out_dir / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(mix), "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final)], check=True)
    # the client's own reel in every template, for the picker (small stills)
    previews = []
    try:
        t0 = min(1.5, max(0.0, total / 2))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.2f}", "-i", str(base), "-frames:v", "1", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        fr = Image.frombuffer("RGB", (W, H), raw, "raw", "RGB", 0, 1).copy(); m = {}

        def one_matte():
            if "m" not in m:
                from rembg import new_session, remove
                m["m"] = remove(fr, session=session or new_session("u2net_human_seg"), only_mask=True).convert("L")
            return m["m"]
        pdir = out_dir / "templates"; pdir.mkdir(exist_ok=True)
        for tname in rt.TEMPLATES:
            im = rt.DRAW[tname](fr, text, P, one_matte, 1.0).convert("RGB").resize((360, 640), Image.LANCZOS)
            f = pdir / f"{tname}.jpg"; im.save(f, quality=80); previews.append(str(f))
    except Exception as e:
        log(f"template previews skipped: {e}")
    cov = out_dir / f"{name}_Cover.jpg"
    (cover or Image.new("RGB", (W, H), P.ink)).convert("RGB").save(cov, quality=88)
    progress(1.0)
    return {"outputs": {"reel": str(final), "srt": str(srt_f), "thumbnails": [str(cov)], "template_previews": previews},
            "auto": {"lines": auto_lines, "opening": {k: v for k, v in suggested.items() if k != "post_caption"},
                     "fields": rt.FIELDS,
                     "opening_for": hashlib.md5(json.dumps(words).encode()).hexdigest(),
                     "post_caption": suggested.get("post_caption", ""), "seconds": round(L, 2), "cut_seconds": round(dur - total, 1)}}
