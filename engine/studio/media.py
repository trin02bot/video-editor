"""ffmpeg / ffprobe helpers."""
from __future__ import annotations

import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
import scipy.io.wavfile as wavfile

FPS = 30            # output frame rate (timeline is frame-accurate at 30 fps)
SR = 48000          # audio sample rate


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"command failed ({r.returncode}): {' '.join(cmd[:8])} ...\n{r.stderr[-2000:]}")


@lru_cache(maxsize=None)
def _rate(r) -> float:
    try:
        a, b = str(r).split("/"); return float(a) / float(b) if float(b) else 0.0
    except Exception:
        return 0.0


@lru_cache(maxsize=512)
def audio_streams(path: str) -> list[dict]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index,codec_name,channels",
                        "-of", "json", path], capture_output=True, text=True)
    try:
        return json.loads(r.stdout).get("streams", [])
    except Exception:
        return []


def _level(path: str, k: int | None, at: float) -> float | None:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{at:.1f}", "-t", "20", "-i", path]
    cmd += (["-map", f"0:a:{k}"] if k is not None else ["-vn"]) + ["-af", "volumedetect", "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", r.stderr)
    return float(m.group(1)) if m else None


@lru_cache(maxsize=512)
def best_audio(path: str) -> int | None:
    """Which audio track to use. Phones can carry two (e.g. a normal track plus an iPhone Spatial Audio track that
    decodes to silence): every track is measured and the loudest one that really decodes wins. None = the only one."""
    st = audio_streams(path)
    if len(st) <= 1:
        return None
    d = probe(path).get("a_duration") or probe(path)["duration"]
    best, bl = 0, float("-inf")
    for k in range(len(st)):
        vals = [v for v in (_level(path, k, d * f) for f in (0.25, 0.5, 0.75)) if v is not None]
        lvl = max(vals) if vals else float("-inf")
        print(f"audio tracks: {Path(path).name} track {k} ({st[k].get('codec_name')}, {st[k].get('channels')} ch): {lvl:.0f} dB", flush=True)
        if lvl > bl:
            best, bl = k, lvl
    return best


def amap(path: str) -> list[str]:
    """ffmpeg args that select the right audio track (see best_audio)."""
    k = best_audio(path)
    return ["-map", f"0:a:{k}"] if k is not None else ["-vn"]


@lru_cache(maxsize=512)
def sound_level(path: str) -> float:
    """Average loudness (dBFS) of a file's sound, sampled at a few points; -inf with no sound track or silence."""
    try:
        i = probe(path)
    except Exception:
        return float("-inf")
    if not i.get("has_audio"):
        return float("-inf")
    d = i.get("a_duration") or i["duration"]; k = best_audio(path)
    vals = [v for v in (_level(path, k, d * f) for f in (0.2, 0.5, 0.8)) if v is not None]
    return max(vals) if vals else float("-inf")


@lru_cache(maxsize=4096)
def picture_end(path: str) -> float | None:
    """Seconds of picture in a file, measured on its sound's clock (what sync uses); None for sound-only files.
    Cameras often keep recording sound a little after the picture stops (or the reverse)."""
    try:
        i = probe(path)
    except Exception:
        return None
    if not i.get("width"):
        return None
    return max(0.0, i["v_start"] + i["v_duration"] - i["a_start"]) if i.get("has_audio") else i["v_duration"]


@lru_cache(maxsize=4096)
def av_offset(path: str) -> float:
    """Seconds from the file's start to its first sound sample. Sync (and so the master timeline) is measured on
    the sound, which starts at sample 0 of the extracted audio; picture is sought from the file's start. When a
    camera writes sound a little after (or before) its first frame, the picture must be shifted by this much."""
    i = probe(path)
    return round(i["a_start"] - i["f_start"], 4) if i.get("has_audio") else 0.0


def probe(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,start_time:stream=index,codec_type,width,height,r_frame_rate,avg_frame_rate,pix_fmt,color_range,sample_rate,channels,start_time,duration,nb_frames:stream_side_data=rotation:stream_tags=rotate",
         "-of", "json", path], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), {})
    f = lambda s, k: float(s[k]) if s.get(k) not in (None, "N/A") else None
    fps = eval(v.get("r_frame_rate", "30/1")) if v else 0
    # phones store video sideways with a rotate flag; ffmpeg turns frames upright when decoding, so report the
    # upright size (a crop computed on the stored size doesn't fit the decoded frames)
    rot = 0
    for sd in v.get("side_data_list") or []:
        if sd.get("rotation") not in (None, ""):
            rot = int(float(sd["rotation"]))
    rot = rot or int(float((v.get("tags") or {}).get("rotate", 0) or 0))
    if abs(rot) % 180 == 90:
        v = {**v, "width": v.get("height", 0), "height": v.get("width", 0)}
    vdur = (int(v["nb_frames"]) / fps) if v.get("nb_frames", "N/A") not in ("N/A", "0") and fps else f(v, "duration")
    return {
        "v_start": f(v, "start_time") or 0.0, "a_start": f(a, "start_time") or 0.0,
        "f_start": float(d["format"].get("start_time") or 0.0) if d["format"].get("start_time") not in (None, "N/A") else 0.0,
        "a_duration": f(a, "duration"), "has_audio": bool(a),
        # phones and screen recorders often write variable frame rate: nominal and average rates disagree
        "vfr": bool(v) and _rate(v.get("avg_frame_rate")) > 0 and abs(_rate(v.get("avg_frame_rate")) - fps) / max(fps, 1) > 0.002,
        "v_duration": vdur or float(d["format"]["duration"]),
        "duration": float(d["format"]["duration"]),
        "width": int(v.get("width", 0)), "height": int(v.get("height", 0)),
        "fps": eval(v.get("r_frame_rate", "30/1")) if v else 0,
        "full_range": v.get("pix_fmt", "").startswith("yuvj") or v.get("color_range") == "pc",
    }


@lru_cache(maxsize=None)
def downmix(src: str) -> str:
    """ffmpeg filter that turns a file's channels into one clean mono channel.
    A plain average fails on real recorders: a channel with flipped polarity cancels the other (near
    silence that later gets boosted into pure room noise), and a dead or near-silent channel adds hiss.
    So: measure ~10 minutes, drop channels 20+ dB below the loudest, flip any that run opposite to it,
    then average what's left."""
    k = best_audio(src) or 0
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", f"a:{k}", "-show_entries", "stream=channels",
                        "-of", "csv=p=0", src], capture_output=True, text=True)
    try:
        ch = int(r.stdout.strip().split(",")[0])
    except ValueError:
        ch = 1
    if ch <= 1:
        return "pan=mono|c0=c0"
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", src] + amap(src) + ["-t", "600", "-ar", "8000", "-f", "f32le", "-"],
                       capture_output=True)
    x = np.frombuffer(p.stdout, np.float32)
    if len(x) < ch * 8000:
        return f"pan=mono|c0={'+'.join(f'{1/ch:.4f}*c{i}' for i in range(ch))}"
    x = x[: len(x) // ch * ch].reshape(-1, ch)
    rms = np.sqrt((x ** 2).mean(0)) + 1e-12
    ref = int(np.argmax(rms)); keep = [i for i in range(ch) if 20 * np.log10(rms[i] / rms[ref]) > -20]
    w = {}
    for i in keep:
        c = float(np.dot(x[:, i], x[:, ref]) / (np.linalg.norm(x[:, i]) * np.linalg.norm(x[:, ref]) + 1e-12))
        w[i] = -1.0 if c < -0.3 else 1.0                          # opposite polarity: flip it back
    terms = "+".join(f"{w[i] / len(keep):.4f}*c{i}" for i in keep)
    return f"pan=mono|c0={terms}"


def extract_audio(src: str, dst: Path, sr: int = 16000, mono: bool = True, fmt: str = "pcm_s16le") -> Path:
    if not dst.exists():
        tmp = dst.with_name(dst.stem + ".part" + dst.suffix)      # never leave a half-written file under the real name
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", src] + amap(src)
        if mono:
            cmd += ["-af", downmix(src)]
        run(cmd + ["-ar", str(sr), "-c:a", fmt, str(tmp)])
        tmp.replace(dst)
    return dst


def split_starts(srcs: list[str]) -> list[float]:
    """Where each file of a camera that split one long recording begins, on that recording's clock,
    measured at each file's first audio sample. Cameras split their video frame-exactly, but audio packets
    straddle the split, so audio lengths drift by up to one audio frame per file; the video timeline doesn't."""
    out, t = [], 0.0
    for k, src in enumerate(srcs):
        i = probe(src)
        out.append(0.0 if k == 0 else t + i["a_start"] - i["v_start"])
        t += i["v_duration"]
    return out


def extract_audio_joined(srcs: list[str], dst: Path, sr: int = 16000, fmt: str = "pcm_s16le") -> tuple[Path, list[float], list[int]]:
    """One continuous track from a camera's split files, each placed at its split_starts() position
    (sample-accurate, no drift build-up). Returns (wav, start seconds per file, samples per file)."""
    meta = dst.with_suffix(".json")
    if dst.exists() and meta.exists():                # already built: don't decode every file again
        d = json.loads(meta.read_text()); return dst, d["starts"], d["lens"]
    starts = split_starts(srcs)
    parts = [extract_audio(f, dst.with_name(f"{dst.stem}_{k:02d}{dst.suffix}"), sr=sr, fmt=fmt) for k, f in enumerate(srcs)]
    lens = [wav_frames(q) for q in parts]
    if len(parts) == 1:
        parts[0].replace(dst)
        meta.write_text(json.dumps({"starts": starts, "lens": lens}))
        return dst, starts, lens
    n = max(int(round(st * sr)) + ln for st, ln in zip(starts, lens))
    _, first = wavfile.read(str(parts[0]), mmap=True)
    y = np.zeros(n, first.dtype)
    for st, q in zip(starts, parts):                 # later files overwrite the (sub-frame) overlap at each split
        _, x = wavfile.read(str(q), mmap=True)
        a = int(round(st * sr)); y[a:a + len(x)] = x
    tmp = dst.with_name(dst.stem + ".part" + dst.suffix)
    wavfile.write(str(tmp), sr, y); tmp.replace(dst)
    for q in parts:
        q.unlink(missing_ok=True)
    meta.write_text(json.dumps({"starts": starts, "lens": lens}))
    return dst, starts, lens


def wav_frames(path: Path) -> int:
    """Number of samples in a (mono or multichannel) wav without loading it."""
    _, x = wavfile.read(str(path), mmap=True)
    return int(x.shape[0])


def read_wav(path: Path) -> tuple[int, np.ndarray]:
    sr, x = wavfile.read(str(path))
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768
    elif x.dtype == np.int32:
        x = x.astype(np.float32) / 2147483648
    return sr, x.astype(np.float32)


def write_wav(path: Path, sr: int, x: np.ndarray) -> None:
    wavfile.write(str(path), sr, x.astype(np.float32))


def frame_grab(src: str, t: float, out: Path, width: int = 960) -> Path:
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", src, "-frames:v", "1", "-vf", f"scale={width}:-2", str(out)])
    return out
