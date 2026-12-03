"""ffmpeg / ffprobe helpers."""
from __future__ import annotations

import json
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
def probe(path: str) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=index,codec_type,width,height,r_frame_rate,pix_fmt,color_range,sample_rate,channels,start_time,duration,nb_frames",
         "-of", "json", path], capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), {})
    f = lambda s, k: float(s[k]) if s.get(k) not in (None, "N/A") else None
    fps = eval(v.get("r_frame_rate", "30/1")) if v else 0
    vdur = (int(v["nb_frames"]) / fps) if v.get("nb_frames", "N/A") not in ("N/A", "0") and fps else f(v, "duration")
    return {
        "v_start": f(v, "start_time") or 0.0, "a_start": f(a, "start_time") or 0.0,
        "v_duration": vdur or float(d["format"]["duration"]),
        "duration": float(d["format"]["duration"]),
        "width": int(v.get("width", 0)), "height": int(v.get("height", 0)),
        "fps": eval(v.get("r_frame_rate", "30/1")) if v else 0,
        "full_range": v.get("pix_fmt", "").startswith("yuvj") or v.get("color_range") == "pc",
    }


def extract_audio(src: str, dst: Path, sr: int = 16000, mono: bool = True, fmt: str = "pcm_s16le") -> Path:
    if not dst.exists():
        tmp = dst.with_name(dst.stem + ".part" + dst.suffix)      # never leave a half-written file under the real name
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-vn"]
        if mono:
            cmd += ["-ac", "1"]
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
