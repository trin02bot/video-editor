"""Fast export: apply new cuts to the finished episode file instead of re-running the edit.

Frame-accurate "smart render": inside each kept range, whole GOPs are stream-copied and only the few frames
between a cut and the nearest keyframe are re-encoded, with the same x264 settings as the episode
(render.ENC), so the pieces concatenate without re-encoding. Audio is cut by sample. A 40-minute episode
takes about as long as downloading and uploading it.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import render
from .media import FPS, run

SR_FALLBACK = 48000


def subtract(keep: list[list[int]], removals: list[tuple[float, float]]) -> list[list[int]]:
    """Master-frame keep ranges minus removals (master seconds)."""
    out = [list(k) for k in keep]
    for x, y in removals:
        kx, ky = int(round(x * FPS)), int(round(y * FPS))
        nxt = []
        for a, b in out:
            if ky <= a or kx >= b:
                nxt.append([a, b]); continue
            if kx > a:
                nxt.append([a, kx])
            if ky < b:
                nxt.append([ky, b])
        out = nxt
    return [r for r in out if r[1] - r[0] > 0]


def to_final(keep_old: list[list[int]], keep_new: list[list[int]]) -> list[tuple[int, int]]:
    """Where each new kept piece sits in the current video (final frames), merged when adjacent."""
    res, acc = [], 0
    for a, b in keep_old:
        for x, y in keep_new:
            lo, hi = max(a, x), min(b, y)
            if hi > lo:
                f0, f1 = acc + lo - a, acc + hi - a
                if res and res[-1][1] == f0:
                    res[-1] = (res[-1][0], f1)
                else:
                    res.append((f0, f1))
        acc += b - a
    return res


def keyframes(video: Path) -> list[int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries", "frame=pts_time",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True)
    vals = [x.strip(", ") for x in r.stdout.split()]
    return sorted({int(round(float(x) * FPS)) for x in vals if x and x != "N/A"})


def _probe(video: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,height,sample_rate", "-of", "json", str(video)],
                       capture_output=True, text=True, check=True)
    st = json.loads(r.stdout)["streams"]
    h = next((int(s["height"]) for s in st if s.get("codec_type") == "video"), 1080)
    sr = next((int(s["sample_rate"]) for s in st if s.get("codec_type") == "audio"), SR_FALLBACK)
    return h, sr


def cut(video: Path, ranges: list[tuple[int, int]], work: Path, out: Path, title: str = "", log=print) -> Path:
    work.mkdir(parents=True, exist_ok=True)
    h, sr = _probe(video); enc = render.ENC_4K if h >= 2160 else render.ENC
    keys = keyframes(video); pieces = []

    def encode(a: int, b: int):                          # re-encode frames [a, b) with the episode's own settings
        f = work / f"e{len(pieces):04d}.mp4"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a / FPS:.4f}", "-i", str(video), "-frames:v", str(b - a), "-an"] + enc + [str(f)])
        pieces.append(f)

    def copy(a: int, b: int):                            # stream-copy whole GOPs starting at keyframe a
        f = work / f"c{len(pieces):04d}.mp4"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a / FPS:.4f}", "-i", str(video), "-frames:v", str(b - a), "-an", "-c:v", "copy",
             "-avoid_negative_ts", "make_zero", str(f)])
        pieces.append(f)

    copied = 0
    for a, b in ranges:
        k1 = next((k for k in keys if k >= a), None); k2 = next((k for k in reversed(keys) if k <= b), None)
        if k1 is None or k2 is None or k2 - k1 < FPS * 2:
            encode(a, b); continue
        if a < k1:
            encode(a, k1)
        copy(k1, k2); copied += k2 - k1
        if k2 < b:
            encode(k2, b)
    lst = work / "list.txt"; lst.write_text("".join(f"file '{p}'\n" for p in pieces))
    vid = work / "video.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vid)])
    # audio: the same ranges, cut by sample, with 6 ms fades so joins never click
    flt = "".join(f"[0:a]atrim=start_sample={a * sr // FPS}:end_sample={b * sr // FPS},asetpts=PTS-STARTPTS,"
                  f"afade=t=in:d=0.006,afade=t=out:st={max(0, (b - a) / FPS - 0.006):.4f}:d=0.006[a{i}];" for i, (a, b) in enumerate(ranges))
    flt += "".join(f"[a{i}]" for i in range(len(ranges))) + f"concat=n={len(ranges)}:v=0:a=1[out]"
    wav = work / "audio.wav"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-filter_complex", flt, "-map", "[out]", "-c:a", "pcm_s24le", str(wav)])
    total = sum(b - a for a, b in ranges)
    log(f"fast export: {len(ranges)} ranges, {total / FPS / 60:.1f} min, {copied / max(total, 1):.0%} stream-copied")
    return render.mux(vid, wav, out, title=title)


def shots_after(shots: list, ranges: list[tuple[int, int]]) -> list:
    """Camera strip ([cam, frames] runs on the old final clock) for the new video."""
    runs, t = [], 0
    for cam, n in shots or []:
        runs.append((cam, t, t + int(n))); t += int(n)
    out = []
    for a, b in ranges:
        for cam, x, y in runs:
            lo, hi = max(a, x), min(b, y)
            if hi > lo:
                if out and out[-1][0] == cam:
                    out[-1][1] += hi - lo
                else:
                    out.append([cam, hi - lo])
    return out
