"""Trailer structures ("flows"). A flow turns a plan (from llm.trailer_plan, or a heuristic fallback) into a sequence of
elements that trailer.py renders in any look:
  shot   - a line on camera                       black  - a line heard over black, its words appearing
  card   - a silent text card (question/act/...)   split  - host and guest side by side while one of them talks
  freeze - the last frame held, flashed and drained of color (cliffhanger)    gap - silence on black
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import llm
from .media import FPS

FLOWS = {
    "podcast": "Podcast trailer",
    "promo": "Network promo",
    "classic": "Classic arc",
    "cold_open": "Cold open",
    "questions": "Questions",
    "montage": "Beat montage",
    "three_act": "Three acts",
    "countdown": "Countdown",
}
# each format has its own identity: (look, caption style, card design, music)
IDENTITY = {
    "podcast":   ("doac",        "doac",     "glow",      "trailer"),
    "promo":     ("network",     "promo",    "solid",     "promo"),
    "classic":   ("cinematic",   "keyword",  "glow",      "epic"),
    "cold_open": ("thriller",    "spaced",   "glow",      "tension"),
    "questions": ("bright",      "boxed",    "solid",     "upbeat"),
    "montage":   ("hype",        "impact",   "glow",      "beat"),
    "three_act": ("documentary", "subtitle", "glow",      "ambient"),
    "countdown": ("editorial",   "keyword",  "editorial", "pulse"),
}
BPM = 120                                               # montage cuts land on this beat grid
BEAT_F = int(round(60 / BPM * FPS))


def plan(proj, flow: str, lines: str, segs, removals, classic: list[dict], cache: Path) -> dict:
    f = cache / f"plan_{flow}.json"
    if f.exists():
        return json.loads(f.read_text())
    p = None
    if flow == "classic":
        p = {"bites": classic}
    else:
        try:
            p = llm.trailer_plan(proj, lines, flow, removals)
        except Exception:
            p = None
        p = p or fallback(flow, classic)
    f.write_text(json.dumps(p, indent=1))
    return p


def fallback(flow: str, bites: list[dict]) -> dict:
    """Without an LLM: rearrange the classic lines into the flow's shape."""
    b = list(bites)
    if not b:
        return {}
    if flow == "podcast":
        return {"hook": b[:1], "context": "", "beats": [{"start": x["start"], "end": x["end"], "keyword": x.get("big", ""),
                                                          "react": x["end"] - x["start"] > 4, "emotional": i == len(b) - 3}
                                                         for i, x in enumerate(b[1:-2])],
                "cliffhangers": [{"start": x["start"], "cut_at": x["start"] + (x["end"] - x["start"]) * 0.55} for x in b[-2:-1]], "ending": b[-1]}
    if flow == "promo":
        return {"opener_start": -1, "opener_end": -1, "moments": [{"start": x["start"], "end": min(x["end"], x["start"] + 5), "keyword": x.get("big", "")}
                                                                  for x in b[:4]], "tag": "WATCH THE FULL EPISODE"}
    if flow == "cold_open":
        last = b[-1]
        return {"open": b[0], "build": b[1:-1][:5], "cliff": {**last, "cut_at": last["start"] + (last["end"] - last["start"]) * 0.55}}
    if flow == "questions":
        groups = [b[i::3] for i in range(3)]
        return {"rounds": [{"question": f"{(g[0].get('lead') or 'WHAT HAPPENED NEXT').upper()}?", "ask_start": -1, "ask_end": -1, "answers": g[:2]}
                           for g in groups if g], "closer": "THE ANSWERS MIGHT SURPRISE YOU"}
    if flow == "montage":
        hits = []
        for x in b[:-1]:
            d = min(1.4, x["end"] - x["start"])
            hits.append({"start": x["start"], "end": x["start"] + d, "word": x.get("big") or (x.get("lead") or "").split(" ")[0]})
        return {"hits": hits, "hero": b[-1]}
    if flow == "three_act":
        k = max(1, len(b) // 3)
        return {"acts": [{"title": t, "bites": b[i * k:(i + 1) * k][:2]} for i, t in enumerate(["THE BEGINNING", "THE TURN", "THE TRUTH"])]}
    if flow == "countdown":
        pick = b[-3:]
        return {"topic": "3 THINGS YOU NEED TO HEAR", "items": [{"label": (x.get("lead") or x.get("big") or "").upper(), "bite": x} for x in pick]}
    return {"bites": b}


def _sec(n_frames: float) -> int:
    return int(round(n_frames))


def elements(flow: str, p: dict, snap) -> list[dict]:
    """snap(bite) -> (k0, k1, words) | None, bite times snapped to the silences around the line."""
    out: list[dict] = []

    def shot(b, **kw):
        s = snap(b)
        if s:
            out.append({"t": "shot", "k0": s[0], "k1": s[1], "ws": s[2], "b": b, **kw})
        return s

    def card(kind, text, sub="", secs=2.0):
        if (text or "").strip():
            out.append({"t": "card", "kind": kind, "text": text.strip(), "sub": (sub or "").strip(), "n": _sec(secs * FPS)})

    if flow == "podcast":
        guest_status = True
        for b in (p.get("hook") or [])[:2]:
            if shot({**b, "big": ""}, boom=True, who="guest"):
                pass
        if out:
            out[-1]["status"] = p.get("context") or ""          # who they are, over the first shot

        def cliff(c):
            s = snap({"start": c["start"], "end": float(c["cut_at"]) + 2})
            if s and float(c["cut_at"]) * FPS - s[0] >= FPS * 1.2:
                k1 = int(round(float(c["cut_at"]) * FPS))
                out.append({"t": "shot", "k0": s[0], "k1": k1, "ws": [w for w in s[2] if w[0] < float(c["cut_at"])], "b": {"big": ""}, "cliff": True})
                out.append({"t": "gap", "n": _sec(0.45 * FPS), "boom": True})
        beats = (p.get("beats") or [])[:8]; cl = (p.get("cliffhangers") or [])[:2]
        for i, b in enumerate(beats):
            st = shot({"start": b["start"], "end": b["end"], "big": (b.get("keyword") or "").upper(), "lead": "", "serif": ""},
                      emotional=bool(b.get("emotional")), boom=bool(b.get("keyword")))
            if st and b.get("react") and (st[1] - st[0]) > 4 * FPS:
                out[-1]["react_at"] = st[0] + int((st[1] - st[0]) * 0.55)
            if i == 2 and cl:
                cliff(cl[0])
        if p.get("ending"):
            shot({**p["ending"], "big": ""}, emotional=True)
        if len(cl) > 1:
            cliff(cl[1])
        out.append({"t": "gap", "n": _sec(0.6 * FPS)})
    elif flow == "promo":
        a0, a1 = float(p.get("opener_start", -1)), float(p.get("opener_end", -1))
        if a0 >= 0 and a1 > a0 + 1:
            shot({"start": a0, "end": a1, "big": ""}, opener=True)
        for i, m in enumerate((p.get("moments") or [])[:4]):
            s = shot({"start": m["start"], "end": m["end"], "big": (m.get("keyword") or "").upper()}, wipe=bool(out), guest_super=(i == 0))
        if out and not out[0].get("opener"):
            out[0]["opener"] = True
        out.append({"t": "card", "kind": "promo_tag", "text": (p.get("tag") or "").upper(), "sub": "", "n": _sec(1.8 * FPS)})
    elif flow == "cold_open":
        s = snap(p.get("open") or {})
        if s:
            out.append({"t": "black", "k0": s[0], "k1": s[1], "ws": s[2], "b": p["open"]})
        for b in (p.get("build") or [])[:6]:
            shot(b)
        c = p.get("cliff") or {}
        s = snap({**c, "end": c.get("cut_at", 0) + 1.5}) if c else None
        if s and c.get("cut_at"):
            k1 = int(round(float(c["cut_at"]) * FPS))
            if k1 - s[0] >= FPS:                         # cut the voice off mid-thought
                out.append({"t": "shot", "k0": s[0], "k1": k1, "ws": [w for w in s[2] if w[0] < c["cut_at"]], "b": c, "cliff": True})
                out.append({"t": "freeze", "n": _sec(0.7 * FPS)})
                out.append({"t": "gap", "n": _sec(0.5 * FPS)})
    elif flow == "questions":
        for r in (p.get("rounds") or [])[:3]:
            card("question", r.get("question", "").upper(), secs=2.2)
            a0, a1 = float(r.get("ask_start", -1)), float(r.get("ask_end", -1))
            if a0 >= 0 and a1 > a0 + 0.8:
                s = snap({"start": a0, "end": a1})
                if s:
                    out.append({"t": "split", "k0": s[0], "k1": s[1], "ws": s[2], "b": {"lead": "", "serif": "", "big": ""}})
            for b in (r.get("answers") or [])[:2]:
                shot(b)
        card("closer", (p.get("closer") or "").upper(), secs=1.8)
    elif flow == "montage":
        for h in (p.get("hits") or [])[:14]:
            k0 = int(round(float(h["start"]) * FPS))
            beats = max(1, min(4, math.ceil((float(h["end"]) - float(h["start"])) * FPS / BEAT_F)))
            out.append({"t": "shot", "k0": k0, "k1": k0 + beats * BEAT_F, "ws": [], "b": {"big": h.get("word", "")}, "hit": True})
        if p.get("hero"):
            shot(p["hero"], hero=True)
    elif flow == "three_act":
        for i, a in enumerate((p.get("acts") or [])[:3]):
            card("act", a.get("title", "").upper(), f"ACT {'I' * (i + 1) if i < 3 else i + 1}", secs=1.8)
            for b in (a.get("bites") or [])[:2]:
                shot(b)
    elif flow == "countdown":
        items = (p.get("items") or [])[:3]
        card("topic", (p.get("topic") or "").upper(), secs=2.4)
        for i, it in enumerate(items):
            card("number", f"#{len(items) - i}", (it.get("label") or "").upper(), secs=1.3)
            shot(it.get("bite") or {})
    else:
        for b in p.get("bites") or []:
            shot(b)
    return out
