"""Cinematic cold-open trailer: 8-9 lines in a tension -> advice -> emotion arc, animated keyword
typography (bold sans + elegant italic serif + one accent word), slow push-ins, branded title card,
and an original generated score ducked under the voices."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from PIL import ImageFont

from . import framing, llm, media, multicam, render, score
from .config import Project
from .media import FPS, SR, run
from .sync import file_at

FD = Path(__file__).parent / "fonts"
SANS, SANS2, SERIF = str(FD / "Inter-Black.otf"), str(FD / "Inter-ExtraBold.otf"), str(FD / "Caladea-BoldItalic.ttf")
SEMI, MED = str(FD / "Inter-SemiBold.otf"), str(FD / "Inter-Medium.otf")


def _fit(txt, font, size, maxw):
    while size > 30 and ImageFont.truetype(font, size).getlength(txt) > maxw:
        size -= 4
    return size


def _esc(s): return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")
def _hex(c): return "0x" + c.lstrip("#")


def _norm(w): return re.sub(r"[^a-z0-9']", "", w.lower())


def _fallback_bites(proj, segs, removals):
    """Without an LLM: short complete sentences spread through the episode."""
    cand = []
    for s in segs:
        d = s["end"] - s["start"]
        if 2.8 <= d <= 5.5 and len(s["text"].split()) >= 6 and not any(a <= s["start"] <= b for a, b in removals):
            cand.append(s)
    if not cand:
        return []
    pick = [cand[int(i)] for i in np.linspace(0, len(cand) - 1, min(9, len(cand)))]
    out = []
    for s in pick:
        ws = s["text"].split(); big = max(ws, key=len).strip(".,?!").upper()
        out.append({"start": s["start"], "end": s["end"], "lead": " ".join(ws[:3]).upper(), "serif": "", "big": big})
    return out


def _snap(b, words, db100):
    ws = [w for w in words if w[0] >= b["start"] - 0.35 and w[1] <= b["end"] + 0.35]
    if not ws:
        return None
    a, e = ws[0][0], ws[-1][1]
    i0, i1 = int((a - 0.3) * 100), int(a * 100)
    if i1 > i0:
        a = (i0 + int(np.argmin(db100[i0:i1]))) / 100
    j0, j1 = int(e * 100), int((e + 0.4) * 100)
    if j1 > j0:
        e = (j0 + int(np.argmin(db100[j0:j1]))) / 100
    return int(np.floor(a * FPS)), int(np.ceil(e * FPS)), ws


# Trailer looks. Each has a default caption style; any caption style can be paired with any look.
STYLES = {
    "cinematic":   {"label": "Cinematic",   "captions": "keyword",  "leaks": "soft",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": ""},
    "hype":        {"label": "Hype",        "captions": "impact",   "leaks": "burst", "push": "punch", "dip": False, "bars": False, "grain": 0,
                    "grade": "eq=contrast=1.08:saturation=1.18,"},
    "documentary": {"label": "Documentary", "captions": "subtitle", "leaks": "drift", "push": "slow",  "dip": True,  "bars": True,  "grain": 9,
                    "grade": "eq=saturation=0.84:contrast=1.05,colorbalance=rs=0.04:gs=0.01:bs=-0.05,"},
    "clean":       {"label": "Clean",       "captions": "minimal",  "leaks": "none",  "push": "in",    "dip": False, "bars": False, "grain": 0,
                    "grade": ""},
}
CAPTIONS = {"keyword": "Keyword (bold + serif + color word)", "impact": "Impact (one big word at a time)",
            "subtitle": "Subtitle (full line, elegant)", "minimal": "Minimal (small lower line)"}
BAR = 138                                                # 2.39:1 letterbox on 1080p


def _wrap2(txt: str, font: str, size: int, maxw: int) -> list[str]:
    f = ImageFont.truetype(font, size); words = txt.split(); lines, cur = [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur); cur = w
    lines.append(cur)
    if len(lines) > 2:                                   # keep it to two lines: shrink until it fits
        return _wrap2(txt, font, size - 4, maxw) if size > 30 else lines[:2]
    return lines


def _captions(kind: str, b: dict, ws: list, t0: float, t1: float, mode: str, accent: str, alert: str, bars: bool, when) -> list[str]:
    """drawtext filters for one bite in the chosen caption style."""
    from .transcribe import is_filler
    fade = lambda ta, d=0.14: f"if(lt(t\\,{ta:.2f})\\,0\\,min(1\\,(t-{ta:.2f})/{d}))"
    lead, serif, big = b.get("lead", "").strip(), b.get("serif", "").strip(), b.get("big", "").strip().upper()
    sh = "shadowcolor=black@0.55:shadowx=0:shadowy=4"
    if kind == "impact":                                 # one big word at a time, the key word in the show color
        spoken = [(a, e, re.sub(r"[^\w'’-]", "", w).upper()) for a, e, w in ws if not is_filler(w) and re.sub(r"[^\w]", "", w)]
        out = []
        for i, (a, e, w) in enumerate(spoken):
            s0 = max(0.0, a - t0); s1 = (spoken[i + 1][0] - t0) if i + 1 < len(spoken) else (t1 - t0)
            col = (alert if w in ("WRONG", "NO", "NEVER") else accent) if big and _norm(w) == _norm(big) else "white"
            size = _fit(w, SANS, 150 if col == "white" else 176, 1600)
            out.append(f"drawtext=fontfile={SANS}:text='{_esc(w)}':fontsize={size}:fontcolor={col}:x=(w-tw)/2:y=(h-th)/2+230"
                       f":borderw=7:bordercolor=black@0.75:enable='between(t\\,{s0:.3f}\\,{s1:.3f})'")
        return out
    if kind == "subtitle":                               # the whole line, elegant serif, like a film subtitle
        text = " ".join(w for _, _, w in ws if not is_filler(w)).strip()
        if not text:
            return []
        lines = _wrap2(text, SERIF, 50, 1500); lh = 58
        y0 = (1080 - BAR - 40 if bars else 1080 - 120) - lh * len(lines)       # just above the letterbox bar
        return [f"drawtext=fontfile={SERIF}:text='{_esc(ln)}':fontsize=50:fontcolor=white@0.96:x=(w-tw)/2:y={y0 + k * lh}:alpha='{fade(0.05, 0.3)}':{sh}"
                for k, ln in enumerate(lines)]
    if kind == "minimal":                                # one quiet lower line with a color bar
        text = (lead or " ".join(w for _, _, w in ws[:7] if not is_filler(w))).strip()
        if not text:
            return []
        size = _fit(text, SEMI, 46, 1400); y = 1080 - (BAR + 70 if bars else 190)
        return [f"drawbox=x=96:y={y - 6}:w=6:h={size + 14}:color={accent}:t=fill:enable='gte(t\\,0.1)'",
                f"drawtext=fontfile={SEMI}:text='{_esc(text)}':fontsize={size}:fontcolor=white:x=120:y={y}:alpha='{fade(0.1, 0.25)}':{sh}"]
    # keyword (the original look): bold lead + serif + one big accent word, beside the speaker or lower third
    items = []
    col = mode in ("left", "right"); maxw = 780 if col else 1700
    y = 300 if col else (700 if serif else 760)
    if bars and not col:
        y -= 40
    if lead:
        s1 = _fit(lead.upper(), SANS2, 58, maxw); items.append((lead.upper(), SANS2, s1, "white", y, when(lead, 0.05))); y += int(s1 * 1.15)
    if col:
        if big:
            s3 = _fit(big, SANS, 170, maxw); items.append((big, SANS, s3, alert if big in ("WRONG", "NO", "NEVER") else accent, y, when(big, 0.6))); y += int(s3 * 1.1)
        if serif:
            s2 = _fit(serif, SERIF, 68, maxw); items.append((serif, SERIF, s2, "white", y + 10, when(serif, 0.4)))
    else:
        if serif:
            s2 = _fit(serif, SERIF, 66, maxw); items.append((serif, SERIF, s2, "white", y, when(serif, 0.4))); y += int(s2 * 1.0)
        if big:
            s3 = _fit(big, SANS, 165, maxw); items.append((big, SANS, s3, accent, y, when(big, 0.6)))
    xe = {"left": "110", "right": "w-tw-110"}.get(mode, "(w-tw)/2")
    return [f"drawtext=fontfile={font}:text='{_esc(txt)}':fontsize={size}:fontcolor={colr}:x={xe}:y={yy}:alpha='{fade(ta)}':{sh}"
            for (txt, font, size, colr, yy, ta) in items]


def light_leaks(out: Path, dur: float, cuts: list[float], mode: str, seed: int = 7) -> Path:
    """Organic light leaks, generated (no stock footage): soft warm blobs drifting across the frame, flaring at cuts.
    Screen-blended over the trailer, so black = no effect."""
    import subprocess
    W, H = 320, 180; n = int(round(dur * FPS)); rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); xx /= W; yy /= H
    cols = np.array([[255, 138, 61], [255, 61, 127], [255, 210, 122], [255, 96, 48]], np.float32) / 255
    blobs = [(rng.uniform(-0.2, 1.2), rng.uniform(-0.2, 1.2), rng.uniform(0.25, 0.55), rng.uniform(0.05, 0.16), rng.uniform(0, 6.3), cols[i % 4])
             for i in range(4)]
    base, burst, width, flash = {"soft": (0.10, 0.50, 0.40, 0.0), "drift": (0.24, 0.35, 0.70, 0.0), "burst": (0.04, 0.85, 0.22, 0.9)}[mode]
    cuts = np.array(cuts or [], np.float32)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                             "-vf", "scale=1920:1080:flags=bicubic,gblur=sigma=6", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                             "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for k in range(n):
        t = k / FPS
        near = float(np.exp(-((t - cuts) ** 2) / (2 * width ** 2)).max()) if len(cuts) else 0.0
        env = base * (0.75 + 0.25 * np.sin(t * 0.9 + 1.3)) + burst * near
        img = np.zeros((H, W, 3), np.float32)
        for (x0, y0, r, sp, ph, c) in blobs:
            cx = x0 + 0.35 * np.sin(t * sp * 2 + ph); cy = y0 + 0.25 * np.cos(t * sp * 1.6 + ph * 0.7)
            g = np.exp(-(((xx - cx) * 1.6) ** 2 + (yy - cy) ** 2) / (2 * r * r))
            img += g[:, :, None] * c[None, None, :]
        img *= env
        if flash and len(cuts):                           # hype: a 2-frame white flash on each cut
            d = np.abs(t - cuts).min()
            if d < 2.5 / FPS:
                img += flash * (1 - d / (2.5 / FPS))
        proc.stdin.write((np.clip(img, 0, 1) * 255).astype(np.uint8).tobytes())
    proc.stdin.close(); proc.wait()
    return out


def _bite(base: Path, out: Path, nfr: int, st: dict, caps: str, b: dict, ws: list, t0: float, t1: float, mode: str,
          accent: str, alert: str, first: bool, tmp: Path, log=print) -> Path:
    """One trailer line in a look: push-in/punch, grade, captions, dips. Falls back to the clean shot on failure."""
    def when(text, frac):
        q = [_norm(t) for t in text.split()][:1]
        for a, _, w in ws:
            if q and _norm(w) == q[0]:
                return max(0.0, a - t0 - 0.05)
        return frac * (t1 - t0)
    z = {"in": f"1+0.07*on/{nfr}", "slow": f"1+0.04*on/{nfr}",
         "punch": f"if(lt(on\\,8)\\,1.12-0.015*on\\,1+0.025*(on-8)/{nfr})"}[st["push"]]
    f = f"scale=3840:2160:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1920x1080:fps=30,{st['grade']}"
    dt = _captions(caps, b, ws, t0, t1, mode, accent, alert, st["bars"], when)
    if st["dip"]:
        dt += ["fade=t=in:st=0:d=0.3", f"fade=t=out:st={max(0, nfr / FPS - 0.35):.2f}:d=0.35"]
    elif first:
        dt.append("fade=t=in:st=0:d=0.45")
    gmode = mode if caps == "keyword" else ("bottom" if caps == "minimal" else None)
    if gmode:
        grad = tmp / f"grad_{gmode}.png"; _gradient(grad, gmode)
        fc_ = f"[0:v]{f}null[b0];movie={grad}[g];[b0][g]overlay=0:0:format=auto,{','.join(dt + ['format=yuv420p'])}[v]"
    else:
        fc_ = f"[0:v]{f}{','.join(dt + ['format=yuv420p'])}[v]"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(base), "-filter_complex", fc_, "-map", "[v]", "-frames:v", str(nfr)] + render.ENC + [str(out)]
    for attempt in (cmd, cmd[:4] + ["-threads", "1", "-filter_threads", "1"] + cmd[4:]):
        try:
            run(attempt); return out
        except Exception as e:
            log(f"trailer: a line failed to render ({str(e).splitlines()[0][:80]}), retrying")
    return base                                          # never lose the whole trailer: use the clean shot


def _finish(video: Path, tmp: Path, name: str, tag: str, total: float, cuts: list[float], log=print) -> Path:
    """Light leaks (screen-blended), letterbox and film grain over the whole trailer."""
    st = STYLES[name]; post = []
    if st["bars"]:
        post.append(f"drawbox=x=0:y=0:w=iw:h={BAR}:color=black:t=fill,drawbox=x=0:y=ih-{BAR}:w=iw:h={BAR}:color=black:t=fill")
    if st["grain"]:
        post.append(f"noise=alls={st['grain']}:allf=t")
    if st["leaks"] == "none" and not post:
        return video
    fin = tmp / f"final_{tag}.mp4"
    # a whole-file re-encode (not part of a concat), so it can cap the bitrate: film grain would otherwise balloon the file
    enc = [("20" if x == "17" else x) for x in render.ENC] + ["-maxrate", "18M", "-bufsize", "36M"]
    try:
        if st["leaks"] != "none":
            lk = light_leaks(tmp / f"leaks_{name}.mp4", total, cuts, st["leaks"])
            g = f"[0:v]format=gbrp[a];[1:v]format=gbrp[l];[a][l]blend=all_mode=screen:shortest=1[c];[c]{','.join(post + ['format=yuv420p'])}[v]"
            run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(lk), "-filter_complex", g, "-map", "[v]"] + enc + [str(fin)])
        else:
            run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", ",".join(post + ["format=yuv420p"])] + enc + [str(fin)])
        return fin
    except Exception as e:
        log(f"trailer {name}: finishing pass skipped ({str(e).splitlines()[0][:80]})")
        return video


def build(proj: Project, sync, fc, path, segs, gains, final_audio: Path, removals, log=print, looks: list[dict] | None = None) -> list[Path]:
    """One trailer per requested look ({"style", "captions"}); bites, footage and the sound mix are shared."""
    tmp = proj.work_dir / "trailer"; tmp.mkdir(exist_ok=True)
    looks = [x for x in (looks or proj.outputs.trailer_styles or [{"style": "cinematic"}]) if x.get("style") in STYLES] or [{"style": "cinematic"}]
    meta = tmp / "bites.json"
    if meta.exists():
        bites = json.loads(meta.read_text())
    else:
        bites = llm.pick_trailer(proj, llm.transcript_lines(proj, segs, path), removals) or _fallback_bites(proj, segs, removals)
        meta.write_text(json.dumps(bites, indent=1))
    if not bites:
        log("trailer: no usable lines"); return []
    words = [(w[0], w[1], w[2]) for s in segs for w in s["words"]]
    _, x16 = media.read_wav(proj.work_dir / "audio" / "master16.wav")
    n = len(x16) // 160; db100 = 10 * np.log10((x16[:n * 160].reshape(n, 160) ** 2).mean(1) + 1e-12)
    P = len(proj.people); accent, alert = _hex(proj.brand.accent), _hex(proj.brand.alert)
    shots, prev_shot = [], None                          # 1) pick a shot per bite and render its clean footage once
    for i, b in enumerate(bites):
        sn = _snap(b, words, db100)
        if not sn:
            continue
        k0, k1, ws = sn; t0, t1 = k0 / FPS, k1 / FPS
        lab = path[int(t0 * 10):int(t1 * 10)]; lab = lab[lab < P]
        pid = proj.people[int(np.bincount(lab).argmax())].id if len(lab) else proj.people[0].id
        opts = multicam._shots_for(proj, pid)
        shot, crop = None, None
        for s in opts["primary"] + opts["alts"] + [a for a in proj.edit.angles if a.endswith(":wide")]:
            if s == prev_shot or not file_at(sync, s.split(":")[0], t0, t1):
                continue
            crop = framing.crop(proj, fc, s, t0, t1, out_w=1920)
            if crop:
                shot = s; break
        if not shot:
            continue
        prev_shot = shot
        _, kind, ppl = framing.parse(shot)
        mode = "bottom"
        if kind == "single":
            m, _ = framing.F.median_pos(fc, shot.split(":")[0], ppl[0], t0, t1)
            W = media.probe(proj.cam(shot.split(":")[0]).files[0])["width"]
            fxc = (m[0] * W - crop[0]) / crop[2] if m is not None else 0.6
            mode = "left" if fxc >= 0.5 else "right"
        try:
            base = render.render_segments(proj, sync, gains, [{"k0": k0, "k1": k1, "shot": shot, "crop": crop}], tmp / f"seg{i:02d}", 1920, 1080)[0]
        except Exception as e:
            log(f"trailer: bite {i + 1} dropped (footage would not render: {str(e).splitlines()[0][:80]})"); continue
        shots.append({"i": i, "b": b, "k0": k0, "k1": k1, "ws": ws, "mode": mode, "base": base})
    if not shots:
        log("trailer: no lines could be rendered"); return []
    # 2) the voice + score mix, shared by every look
    starts, t_acc = [], 0.0
    for s in shots:
        starts.append(t_acc); t_acc += (s["k1"] - s["k0"]) / FPS
    fcx = "".join(f"[0:a]atrim=start_sample={s['k0']*SR//FPS}:end_sample={s['k1']*SR//FPS},asetpts=PTS-STARTPTS,afade=t=in:d=0.03,"
                  f"afade=t=out:st={(s['k1']-s['k0'])/FPS-0.05:.3f}:d=0.05[a{i}];" for i, s in enumerate(shots))
    fcx += "".join(f"[a{i}]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=0:a=1[aout]"
    voice = tmp / "voice.wav"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(final_audio), "-filter_complex", fcx, "-map", "[aout]", "-ac", "1", "-c:a", "pcm_s16le", str(voice)])
    total = t_acc + 3.0
    mix = tmp / "mix.wav"
    if proj.outputs.trailer_music:
        music = Path(score.trailer_score(starts + [t_acc], tmp / "music.wav", title_seconds=3.0))
        lift = starts[min(len(starts) - 1, max(1, round(len(starts) * 0.78)))]
        run(["ffmpeg", "-v", "error", "-y", "-i", str(voice), "-i", str(music), "-filter_complex",
             f"[0:a]aformat=channel_layouts=stereo,apad=whole_dur={total:.3f},asplit[v1][key];"
             f"[1:a]volume='if(between(t,{lift-0.2:.2f},{t_acc-0.05:.2f}),0.7,if(gte(t,{t_acc-0.05:.2f}),0.75,1))':eval=frame[m];"
             f"[m][key]sidechaincompress=threshold=0.03:ratio=3:attack=90:release=350:makeup=1[md];"
             f"[v1][md]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
             "-map", "[a]", "-ar", str(SR), "-c:a", "pcm_s16le", str(mix)])
    else:
        run(["ffmpeg", "-v", "error", "-y", "-i", str(voice), "-af", f"apad=whole_dur={total:.3f},aformat=channel_layouts=stereo",
             "-c:a", "pcm_s16le", str(mix)])
    # 3) each look: titles, motion and grade per bite, then light leaks / letterbox / grain over the whole thing
    outs = []
    for lk in looks:
        name = lk["style"]; st = STYLES[name]; caps = lk.get("captions") if lk.get("captions") in CAPTIONS else st["captions"]
        tag = f"{name}_{caps}"; clips = []
        for j, s in enumerate(shots):
            k0, k1, ws, mode, b = s["k0"], s["k1"], s["ws"], s["mode"], s["b"]; nfr = k1 - k0; t0, t1 = k0 / FPS, k1 / FPS

            out = _bite(s["base"], tmp / f"b{s['i']:02d}_{tag}.mp4", k1 - k0, st, caps, b, ws, t0, t1, mode, accent, alert, not clips, tmp, log)
            clips.append(out)
        card = title_card(proj, fc, sync, tmp, name)
        video = _finish(render.concat(clips + [card], tmp / f"video_{tag}.mp4"), tmp, name, tag, total, starts[1:] + [t_acc], log)
        label = STYLES[name]["label"] + ("" if caps == st["captions"] else f"_{caps.title()}")
        out = proj.out_dir / f"{proj.name}_Trailer_{label}.mp4"      # H.264 + AAC: plays in the browser and on every phone
        render.mux(video, mix, out); outs.append(out)
        log(f"trailer {name} ({caps} captions): {len(shots)} lines, {total:.1f}s -> {out.name}")
    return outs


def _gradient(path: Path, mode: str):
    if path.exists():
        return
    import cv2
    g = np.zeros((1080, 1920, 4), np.uint8)
    if mode == "bottom":
        a = np.clip((np.arange(1080) - 560) / 520, 0, 1) ** 1.3 * 200; g[:, :, 3] = a[:, None].astype(np.uint8)
    else:
        a = np.clip((1150 - np.arange(1920)) / 1150, 0, 1) ** 1.4 * 170
        if mode == "right":
            a = a[::-1]
        g[:, :, 3] = a[None, :].astype(np.uint8)
    cv2.imwrite(str(path), g)


def title_card(proj: Project, fc, sync, tmp: Path, style: str = "cinematic") -> Path:
    b = proj.brand; acc = _hex(b.accent)
    wide = next((a for a in proj.edit.angles if a.endswith(":wide")), f"{proj.master.id}:wide")
    t = (proj.limit[0] + proj.limit[1]) / 2 if proj.limit else sync["master"]["duration"] * 0.5
    fa = file_at(sync, wide.split(":")[0], t, t + 1) or (proj.master.files[0], t)
    bg = media.frame_grab(fa[0], fa[1], tmp / "card_bg.png", 1920)
    main = b.show_name.upper()
    sub = b.show_subtitle.upper()
    mf = SERIF if style == "documentary" else SANS
    lines = [f"drawtext=fontfile={mf}:text='{_esc(main if style != 'documentary' else b.show_name)}':fontsize={_fit(main, mf, 128, 1700)}:fontcolor=white:x=(w-tw)/2:y=330"]
    if sub:
        spaced = "   ".join(" ".join(word) for word in sub.split())      # "O F   P R O   A T H L E T E S"
        lines.append(f"drawtext=fontfile={SEMI}:text='{_esc(spaced)}':fontsize={_fit(spaced, SEMI, 40, 1600)}:fontcolor={acc}:x=(w-tw)/2:y=480")
    lines.append("drawbox=x=(iw-240)/2:y=560:w=240:h=4:color=white@0.8:t=fill")
    if b.episode_label:
        lines.append(f"drawtext=fontfile={SEMI}:text='{_esc(b.episode_label.upper())}':fontsize=44:fontcolor=white@0.9:x=(w-tw)/2:y=610")
    if b.guest_line:
        lines.append(f"drawtext=fontfile={SANS}:text='{_esc(b.guest_line.upper())}':fontsize={_fit(b.guest_line.upper(), SANS, 76, 1600)}:fontcolor=white:x=(w-tw)/2:y=675")
    if b.guest_subline:
        lines.append(f"drawtext=fontfile={MED}:text='{_esc(b.guest_subline)}':fontsize=40:fontcolor=white@0.85:x=(w-tw)/2:y=775")
    out = tmp / f"card_{style}.mp4"
    fin = "fade=t=in:st=0:d=0.12" if style == "hype" else "fade=t=in:st=0:d=0.6" if style == "documentary" else "fade=t=in:st=0:d=0.35"
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(bg), "-filter_complex",
         "[0:v]scale=1920:1080,gblur=sigma=28,eq=brightness=-0.22:saturation=0.75,drawbox=x=0:y=0:w=iw:h=ih:color=black@0.35:t=fill,"
         + ",".join(lines) + f",{fin},fade=t=out:st=2.4:d=0.6,format=yuv420p[v]",
         "-map", "[v]", "-frames:v", "90", "-r", str(FPS)] + render.ENC + [str(out)])
    return out
