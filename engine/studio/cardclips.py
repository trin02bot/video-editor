"""Hand-picked vertical clips in the "title card" style: the speaker close up, a white card with a two-line title
in the middle of the frame for the whole clip, and quiet white captions (three words at a time) under it.

Unlike shorts.build, the moments aren't chosen by the model: the job says exactly what to cut.
  redo job params: {"only": ["shorts"], "clips": [{
      "title": "Have This Talk\\nBefore Draft Night",
      "parts": [[start, end], ...],            # master-timeline seconds, joined in order
      "shots": [[start, "person"], ...],       # who is on screen from that second on, or "auto": whoever is talking,
                                               # opening on two people, one above the other ("split" seconds, default 2.5)
                                               # a pair ([start, ["a", "b"]]) shows both: a on top, b below
      "wear": {"a": "#335577", ...},           # optional: find the people in "shots" by the color of their top
      "who": {"a": {"C": "seat1"}, "host": {"A": "j"}, ...},  # or say who sits where: seats left to right on a close
                                               # camera, the project's own names on the main one. A shot can then be
                                               # [start, [["a", "b"], "host"]]: a and b together on top, host below
      "frame": {"host": {"A": [x, y, w, h]}},  # optional: a fixed 9:16 shot of someone who stays seated (source pixels)
      "mute": [[start, end], ...],             # optional: silence these moments (drop the word with "fix": {"word": ""})
      "place": {"C": 3122.0},                  # optional, with "wear": a camera not in the edit yet, and when it starts
      "n": 7, "suffix": "Speaker view",        # optional: clip number and file name ending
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
SPLIT_CAP = 1136                     # captions while two people are on screen: just under the card on the seam
PUNCH = 1.12                         # every other part sits a little closer, so a join reads as a camera change


def card_png(title: str, out: Path, mid: int = CARD_Y + CARD_H2 // 2) -> Path:
    """Full-frame transparent PNG with the white title card."""
    lines = [x.strip() for x in title.split("\n") if x.strip()]; size = 80
    width = lambda x, z: ImageFont.truetype(F_CARD, z).getlength(x) + TRACK * z * (len(x) - 1)
    while max(width(x, size) for x in lines) > 860 and size > 48:
        size -= 2
    f = ImageFont.truetype(F_CARD, size); lh = round(size * 1.15)
    w = round(max(width(x, size) for x in lines)) + 94; h = lh * len(lines) + 58
    x0, y0 = (1080 - w) // 2, mid - h // 2
    im = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([x0, y0, x0 + w - 1, y0 + h - 1], radius=24, fill=(255, 255, 255, 255))
    for i, x in enumerate(lines):
        left = 540 - width(x, size) / 2
        for j, ch in enumerate(x):                    # letter by letter (kerning kept) for the tighter spacing
            d.text((left + f.getlength(x[:j + 1]) - f.getlength(ch) + TRACK * size * j, y0 + 29 + lh * i + lh / 2), ch, font=f, fill=(0, 0, 0, 255), anchor="lm")
    im.save(out)
    return out


def captions(words, out: Path, split: list | None = None) -> Path:
    """Up to three words at a time, white with a soft shadow, centred under the card (which sits on the seam while
    two people are on screen: split = those stretches, in clip seconds)."""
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
        t0 = x[0][0]; end = max(end, t0 + 0.1)
        cuts = [t0] + sorted(t for r in split or [] for t in r if t0 + 0.02 < t < end - 0.02) + [end]
        for u, v in zip(cuts, cuts[1:]):
            y = SPLIT_CAP if any(p <= (u + v) / 2 < q for p, q in split or []) else 1480
            ev.append(f"Dialogue: 0,{ts(u)},{ts(v)},Cap,,0,0,0,,{{\\pos(540,{y})\\blur2}}{text}")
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
        if c["shots"] == "auto" and not c.get("cam"):
            raise ValueError(f"clip {i}: following the speaker needs a close camera (cam)")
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


def follow(c: dict, path, P: int, min_turn: float = 1.3) -> list[dict]:
    """Parts split into shots of whoever is talking: opens on two people, then one at a time; quick back-and-forth
    (several changes within a few seconds) goes back to two people. `who` is a person number, or a pair."""
    from . import speakers
    segs = []
    for n, (a, b) in enumerate(c["frames"]):
        raw = [[round(x * FPS), round(y * FPS), w] for x, y, w in speakers.turns(path, P, a / FPS, b / FPS, 0.5)] or [[a, b, 0]]
        raw[0][0], raw[-1][1] = a, b
        out, i = [], 0
        while i < len(raw):
            j = i
            while j < len(raw) and raw[j][1] - raw[j][0] < min_turn * FPS:
                j += 1
            two = list(dict.fromkeys(r[2] for r in raw[i:j]))
            if j - i >= 2 and len(two) == 2 and raw[j - 1][1] - raw[i][0] >= min_turn * FPS:      # quick exchange: both
                out.append([raw[i][0], raw[j - 1][1], tuple(sorted(two))]); i = j
            elif j > i:                                                                        # a short blip: stay put
                if out:
                    out[-1][1] = raw[j - 1][1]
                elif j < len(raw):
                    raw[j][0] = raw[i][0]
                else:
                    out.append([raw[i][0], raw[j - 1][1], raw[i][2]])
                i = j
            else:
                if out and out[-1][2] == raw[i][2]:
                    out[-1][1] = raw[i][1]
                else:
                    out.append(list(raw[i]))
                i += 1
        segs += [{"k0": x, "k1": y, "who": w, "part": n} for x, y, w in out]
    k = round(float(c.get("split", 2.5)) * FPS)                       # the opening: two people side by side
    if k and not isinstance(segs[0]["who"], tuple) and P > 1:
        s = segs[0]; nxt = next((x["who"] for x in segs[1:] if not isinstance(x["who"], tuple) and x["who"] != s["who"]), None)
        pair = tuple(sorted((s["who"], 1 - s["who"] if s["who"] < 2 else (nxt if nxt is not None else 0))))
        if s["k1"] - s["k0"] > k + FPS:
            segs = [{**s, "k1": s["k0"] + k, "who": pair}, {**s, "k0": s["k0"] + k}] + segs[1:]
        else:
            segs[0] = {**s, "who": pair}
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


def panel(crop: list[int], top: bool, H: int, face_y: float) -> list[int]:
    """One half (1080x960) of a two-person frame, at the same size as that person's full-screen shot. The face sits
    above the title card in the top half and below the captions in the bottom half. face_y: source pixels."""
    x, y, w, _ = crop; h = round(w * 8 / 9) // 2 * 2
    return [x, int(min(max(face_y - h * (0.42 if top else 0.56), 0), H - h)), w, h]


def together(proj, fc, cam: str, pids: list[str], t0: float, t1: float) -> list[int]:
    """Top half (9:8) with several people in one shot."""
    W, H = framing._src(proj, cam); ms = [framing.F.median_pos(fc, cam, p, t0, t1)[0] for p in pids]
    if any(m is None for m in ms):
        raise ValueError(f"camera {cam} doesn't show {' and '.join(pids)} here")
    xs = [m[0] * W for m in ms]; face = max(m[2] for m in ms) * W
    w = int(min(max(max(xs) - min(xs) + 4.4 * face, 1080 / 2.1), W, H * 9 / 8)) // 2 * 2; h = round(w * 8 / 9) // 2 * 2
    x = (max(xs) + min(xs)) / 2 - w / 2; y = sum(m[1] for m in ms) / len(ms) * H - h * 0.4
    return [int(min(max(x, 0), W - w)), int(min(max(y, 0), H - h)), w, h]


def stacked(top: Path, bottom: Path, out: Path) -> Path:
    run(["ffmpeg", "-v", "error", "-y", "-i", str(top), "-i", str(bottom), "-filter_complex",
         "[0:v][1:v]vstack=2,drawbox=x=0:y=957:w=1080:h=6:color=white:t=fill,setsar=1[v]", "-map", "[v]"] + render.ENC + [str(out)])
    return out


def clip_view(proj, sync, tracks, c: dict, cams: list[str], t0: float, t1: float, log=print):
    """The project as this clip sees it: faces tracked afresh on each camera around the clip, named left to right
    (seat1, seat2, ...), so nothing depends on how the cameras were described. Nothing is saved to the project."""
    import copy
    from dataclasses import replace

    import numpy as np
    from . import faces, media
    from .sync import file_at
    sync = copy.deepcopy(sync); pool = {x.id: x for x in list(getattr(proj, "all_cameras", [])) + list(proj.cameras)}
    for cid, off in (c.get("place") or {}).items():
        f = pool[cid].files[0]; dur = float(media.probe(f)["duration"])
        sync["files"][f] = {"camera": cid, "duration": dur, "offset": float(off), "slope": 0.0, "residual_ms": 0.0, "ok": True, "by": "manual", "valid": [0.0, dur]}
    fc, use, N = {}, [], int(sync["master"]["duration"] * faces.RATE) + 1
    for cid in cams:
        if cid == proj.master.id and c.get("who"):            # the whole show is already tracked here
            fc[cid] = tracks[cid]; use.append(pool[cid]); continue
        a, b = max(0.0, t0 - 1), t1 + 1; fa = file_at(sync, cid, a, b, margin=0.0) or file_at(sync, cid, t0, t1, margin=0.0)
        if not fa:
            log(f"who: camera {cid} has no picture here"); continue
        a = a if file_at(sync, cid, a, b, margin=0.0) else t0
        rows = faces._detect_file(fa[0], fa[1], (b if a < t0 else t1) - a, 1280 if faces._is_4k(fa[0]) else 960)
        if len(rows):
            rows = rows[rows[:, 2] < 0.85]
        if not len(rows):
            log(f"who: camera {cid} shows no faces here"); continue
        xs = np.sort(rows[:, 1]); groups = [g for g in np.split(xs, np.where(np.diff(xs) > 0.06)[0] + 1) if len(g) >= 0.1 * (t1 - t0) * faces.RATE]
        named = sum(cid in v for v in (c.get("who") or {}).values())         # someone leaning over isn't an extra person
        if named and len(groups) > named:
            groups = sorted(sorted(groups, key=len)[-named:], key=np.median)
        mid = [float(np.median(g)) for g in groups]; k = len(mid); names = [f"seat{i + 1}" for i in range(k)]   # people stay seated
        if not k:
            log(f"who: camera {cid} shows no faces here"); continue
        fc[cid] = {**{f"pos_{n}": np.full((N, 4), np.nan, np.float32) for n in names}, **{f"mouth_{n}": np.full(N, np.nan, np.float32) for n in names}}
        for r in rows:
            i = int(np.argmin([abs(r[1] - m) for m in mid])); j = int(round((r[0] + a - fa[1]) * faces.RATE))
            if abs(r[1] - mid[i]) < 0.12 and 0 <= j < N:
                fc[cid][f"pos_{names[i]}"][j] = r[1:5]; fc[cid][f"mouth_{names[i]}"][j] = r[5]
        use.append(replace(pool[cid], order=names, frontal=names, master_audio=cid == proj.master.id))
        log(f"who: camera {cid} shows {k} people, at " + ", ".join(f"{m:.2f}" for m in mid))
    rest = [x for x in proj.cameras if x.id not in {u.id for u in use}]
    return replace(proj, cameras=use + rest), sync, fc


def clear(proj, fc, cam: str, pid: str, t0: float, t1: float, crop: list[int]) -> list[int]:
    """Narrow or move a 9:16 crop so no part of another head is in it (down to a 2.1x enlargement)."""
    x, y, w, h = crop; W, H = framing._src(proj, cam)
    m, _ = framing.F.median_pos(fc, cam, pid, t0, t1)
    if m is None:
        return crop
    # people stay in their seats: a short stretch where the tracking mixes two of them up is put right by the minutes around it
    seat = lambda p: framing.F.median_pos(fc, cam, p, max(0.0, t0 - 90), t1 + 90)[0]
    own = seat(pid)
    if own is not None and abs(own[0] - m[0]) > 0.1:
        x = int(min(max(x + (own[0] - m[0]) * W, 0), W - w)); y = int(min(max(y + (own[1] - m[1]) * H, 0), H - h)); m = own
    L, R = 0.0, float(W)
    for p in proj.cam(cam).order:
        o = seat(p) if p != pid else None
        if o is None or abs(o[0] - m[0]) < 0.08:
            continue
        half = o[2] * W * framing.HEAD
        if o[0] > m[0]:
            R = min(R, o[0] * W - half)
        else:
            L = max(L, o[0] * W + half)
    crop = [x, y, w, h]
    if x >= L and x + w <= R:
        return crop
    w2 = int(min(w, max(R - L, 1080 / 2.1))) // 2 * 2; h2 = round(w2 * 16 / 9) // 2 * 2
    x2 = int(min(max(m[0] * W - w2 / 2, min(L, R - w2)), max(R - w2, L))); x2 = max(0, min(x2, W - w2))
    return [x2, int(min(max(m[1] * H - h2 * 0.32, 0), H - h2)), w2, h2]


def wearing(proj, sync, fc, wear: dict, cams: list[str], t0: float, t1: float, log=print) -> dict[str, dict[str, str]]:
    """{person: {camera: that camera's name for them}}, matched by the color of what they wear under each face.
    A person in the clip with no color given is whoever is left over on the main camera."""
    import subprocess
    from itertools import permutations

    import cv2
    import numpy as np
    from . import media
    from .sync import file_at
    lab = lambda rgb: cv2.cvtColor(np.float32([[rgb]]) / 255, cv2.COLOR_RGB2LAB)[0, 0]
    want = {p: lab([int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]) for p, h in wear.items() if h}
    out = {p: {} for p in wear}
    for cam in cams:
        seen = {p: [] for p in proj.cam(cam).order}; f0 = proj.cam(cam).files[0]; info = media.probe(f0); W, H = info["width"], info["height"]
        for t in np.linspace(t0 + 0.5, t1 - 0.5, 9):
            fa = file_at(sync, cam, t, t + 0.1, margin=0.0)
            if not fa:
                continue
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{fa[1]:.2f}", "-i", fa[0], "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True).stdout
            if len(raw) != W * H * 3:
                continue
            im = np.frombuffer(raw, np.uint8).reshape(H, W, 3)
            for p in seen:
                m, _ = framing.F.median_pos(fc, cam, p, t - 0.5, t + 0.5)
                if m is None:
                    continue
                cx, cy, w, h = m[0] * W, m[1] * H, m[2] * W, m[3] * H
                q = im[int(min(cy + 1.1 * h, H - 2)):int(min(cy + 2.0 * h, H)), int(max(cx - 0.6 * w, 0)):int(min(cx + 0.6 * w, W))]
                if q.size:
                    seen[p].append((np.median(q.reshape(-1, 3), 0), cx / W))
        col = {p: np.median([c for c, _ in v], 0) for p, v in seen.items() if v}
        log(f"who: camera {cam} " + ", ".join(f"{p} wears #{''.join(f'{int(c):02x}' for c in v)} at {np.median([x for _, x in seen[p]]):.2f}" for p, v in col.items()))
        d = {(a, p): float(np.linalg.norm((want[a] - lab(v))[1:]) + 0.3 * abs((want[a] - lab(v))[0])) for a in want for p, v in col.items()}
        k = min(len(want), len(col))
        best = min(((sum(d[a, p] for a, p in zip(names, slots)), names, slots) for names in permutations(want, k) for slots in permutations(col, k)),
                   key=lambda r: r[0], default=(0, (), ()))
        for a, p in zip(best[1], best[2]):
            log(f"who: camera {cam} {a} = {p} (color distance {d[a, p]:.0f})")
            if d[a, p] < 30 or (len(col) == len(want) == len(wear) and any(d[x, y] < 20 for x, y in zip(best[1], best[2]))):
                # (same number of people as names, and one of them is certain: the rest follows)
                out[a][cam] = p
        rest = [p for p in col if p not in best[2]]; open_ = [a for a in wear if not wear[a]]
        if cam == proj.master.id and len(rest) == 1 and len(open_) == 1:
            out[open_[0]][cam] = rest[0]
    missing = [p for p, v in out.items() if not v]
    if missing:
        raise ValueError(f"couldn't find {', '.join(missing)} on any camera")
    return out


def build(proj, sync, fc, segs, gains, final_audio: Path, clips, log=print, on_clip=None) -> list[dict]:
    from .sync import file_at
    words = [(w[0], w[1], w[2]) for s in segs for w in s["words"]]
    out_dir = proj.out_dir / "shorts"; out_dir.mkdir(parents=True, exist_ok=True); done = []; talk = None
    for n, c in enumerate(check(clips), 1):
        n = int(c.get("n") or n)
        title = " ".join(c["title"].split())
        try:
            tmp = proj.work_dir / f"card{n:02d}"; shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
            edl, files = [], []
            split, at = [], 0.0
            if c["shots"] == "auto" or c.get("wear") or c.get("who"):
                P, Y, C = proj, sync, fc                # (per clip: the project, timing and faces as this clip sees them)
                if c.get("wear") or c.get("who"):
                    a0, a1 = c["frames"][0][0] / FPS, c["frames"][-1][1] / FPS; cams = list(dict.fromkeys([c["cam"], proj.master.id]))
                    P, Y, C = clip_view(proj, sync, fc, c, cams, a0, a1, log)
                    who = c.get("who") or wearing(P, Y, C, c["wear"], [x for x in cams if x in C], a0, a1, log)
                    plan = [{**s, "who": tuple(tuple(x) if isinstance(x, list) else x for x in s["who"]) if isinstance(s["who"], list) else s["who"]} for s in edit_list(c)]
                else:
                    if talk is None or talk[2] != c["cam"]:
                        from . import talking
                        talk = (*talking.run(proj, fc, segs, sync, c["cam"], log), c["cam"])
                    path, who = talk[:2]; plan = follow(c, path, len(who))
                last = None
                for s in plan:
                    t0, t1 = s["k0"] / FPS, s["k1"] / FPS; pair = s["who"] if isinstance(s["who"], tuple) else (s["who"],); f2 = []
                    punch = PUNCH if len(pair) == 1 and last and last[0] == pair and not last[2] and s["part"] != last[1] else 1.0
                    for i, w in enumerate(pair):
                        if isinstance(w, tuple):               # several people in one half
                            cams = [k for k in dict.fromkeys([c["cam"], proj.master.id]) if all(k in who[p] for p in w) and file_at(Y, k, t0, t1, margin=0.0)
                                    and k in C and all(framing.F.median_pos(C, k, who[p][k], t0, t1)[0] is not None for p in w)]
                            if not cams:
                                raise ValueError(f"no camera shows {' and '.join(w)} together at {t0:.0f}s")
                            cam = cams[0]; crop = together(P, C, cam, [who[p][cam] for p in w], t0, t1)
                            e = {"k0": s["k0"], "k1": s["k1"], "shot": f"{cam}:together", "crop": crop}
                            f2 += render.render_segments(P, Y, gains, [e], tmp / "seg", 1080, 960)
                            log(f"  {t0:.1f}-{t1:.1f} {' and '.join(w)} on camera {cam}, crop {crop}"); continue
                        cam = c["cam"] if c["cam"] in who[w] and c["cam"] in C and f"pos_{who[w][c['cam']]}" in C[c["cam"]] and file_at(Y, c["cam"], t0, t1, margin=0.0) else \
                            proj.master.id if proj.master.id in who[w] else next(iter(who[w]))
                        fixed = ((c.get("frame") or {}).get(w) or {}).get(cam)
                        crop = list(fixed) if fixed else framing.vertical(P, C, cam, who[w][cam], t0, t1, punch)
                        if not fixed and (c.get("wear") or c.get("who")):
                            crop = clear(P, C, cam, who[w][cam], t0, t1, crop)
                        if len(pair) == 2:
                            H = framing._src(P, cam)[1]; m, _ = framing.F.median_pos(C, cam, who[w][cam], t0, t1)
                            crop = panel(crop, i == 0, H, crop[1] + crop[3] * 0.32 if fixed else (m[1] if m is not None else 0.35) * H)
                        e = {"k0": s["k0"], "k1": s["k1"], "shot": f"{cam}:vertical:{who[w][cam]}", "crop": crop}
                        f2 += render.render_segments(P, Y, gains, [e], tmp / "seg", 1080, 960 if len(pair) == 2 else 1920)
                        log(f"  {t0:.1f}-{t1:.1f} {w} on camera {cam} ({who[w][cam]}), crop {crop}")
                    files.append(f2[0] if len(f2) == 1 else stacked(f2[0], f2[1], tmp / f"two_{s['k0']}.mp4"))
                    if len(pair) == 2:
                        split.append((at, at + t1 - t0))
                    at += t1 - t0; last = (pair, s["part"], punch > 1)
            else:
                for s in edit_list(c):
                    t0, t1, pid = s["k0"] / FPS, s["k1"] / FPS, s["who"]; cam = c.get("cam")
                    if not cam or not file_at(sync, cam, t0, t1, margin=0.0):
                        cam = framing.best_camera_for(proj, pid, t0, t1, sync) or proj.master.id
                    edl.append({**s, "shot": f"{cam}:vertical:{pid}",
                                "crop": framing.vertical(proj, fc, cam, pid, t0, t1, PUNCH if s["part"] % 2 else 1.0)})
                files = render.render_segments(proj, sync, gains, edl, tmp / "seg", 1080, 1920)
            v = render.concat(files, tmp / "v.mp4")
            dur = sum(b - a for a, b in c["frames"]) / FPS; N = len(c["frames"])
            cut = "".join(f"[s{i}]atrim=start_sample={a * SR // FPS}:end_sample={b * SR // FPS},asetpts=PTS-STARTPTS,"
                          + "".join(f"volume=0:enable='between(t,{float(u) - a / FPS:.3f},{float(w) - a / FPS:.3f})'," for u, w in c.get("mute") or []) +
                          f"afade=t=in:d=0.02,afade=t=out:st={(b - a) / FPS - 0.02:.3f}:d=0.02[p{i}];" for i, (a, b) in enumerate(c["frames"]))
            aw = tmp / "a.wav"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(final_audio), "-filter_complex",
                 f"[0:a]asplit={N}" + "".join(f"[s{i}]" for i in range(N)) + ";" + cut + "".join(f"[p{i}]" for i in range(N)) +
                 f"concat=n={N}:v=0:a=1,loudnorm=I=-14:TP=-1:LRA=9,aresample={SR},apad,atrim=end={dur:.4f}[a]",
                 "-map", "[a]", "-ac", "2", "-c:a", "pcm_s16le", str(aw)])
            cw = clip_words(c, words); captions(cw, tmp / "caps.ass", split); card_png(c["title"], tmp / "card.png"); card_png(c["title"], tmp / "seam.png", 960)
            two = "+".join(f"between(t,{x:.3f},{y - 0.5 / FPS:.3f})" for x, y in split) or "0"
            f = out_dir / f"Clip{n:02d}_{re.sub(r'[^A-Za-z0-9]+', '_', title).strip('_')[:48]}{'_' + re.sub(r'[^A-Za-z0-9]+', '_', c['suffix']) if c.get('suffix') else ''}.mp4"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(v), "-i", str(aw), "-i", str(tmp / "card.png"), "-i", str(tmp / "seam.png"), "-filter_complex",
                 f"[0:v][2:v]overlay=0:0:enable='not({two})'[o];[o][3:v]overlay=0:0:enable='{two}',ass={tmp / 'caps.ass'}:fontsdir={FONT_DIR}[v]", "-map", "[v]", "-map", "1:a",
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
