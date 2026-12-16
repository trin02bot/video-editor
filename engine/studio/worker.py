"""Queue worker: claims jobs from Supabase, runs the engine, streams progress, uploads deliverables.

Environment:
  SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY   (service role: bypasses RLS - keep it on the worker only)
  ANTHROPIC_API_KEY                         (optional: AI editorial steps)
  STUDIO_DATA=/data                         (footage + per-project caches; keep it on a persistent volume)
Run:  python -m studio.worker
"""
from __future__ import annotations

import base64
import json
import os
import socket
import threading
import time
import traceback
from pathlib import Path

import httpx
import yaml

from . import cleanup, cli, config, fetch, pipeline

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
DATA = Path(os.environ.get("STUDIO_DATA", "/data"))
NAME = os.environ.get("STUDIO_WORKER_NAME", socket.gethostname())
H = {"apikey": KEY, "Authorization": f"Bearer {KEY}"}
http = httpx.Client(timeout=httpx.Timeout(60, read=600), headers=H)


# ------------------------------------------------------------------ PostgREST helpers
def rpc(fn, **args):
    r = http.post(f"{URL}/rest/v1/rpc/{fn}", json=args); r.raise_for_status(); return r.json()


def select(table, **eq):
    q = "&".join(f"{k}=eq.{v}" for k, v in eq.items())
    r = http.get(f"{URL}/rest/v1/{table}?select=*&{q}"); r.raise_for_status(); return r.json()


def update(table, row_id, **vals):
    r = http.patch(f"{URL}/rest/v1/{table}?id=eq.{row_id}", json=vals, headers={"Prefer": "return=minimal"}); r.raise_for_status()


def insert(table, **vals):
    r = http.post(f"{URL}/rest/v1/{table}", json=vals, headers={"Prefer": "return=minimal"}); r.raise_for_status()


# ------------------------------------------------------------------ storage helpers
def download(bucket: str, path: str, dst: Path, log=None) -> Path:
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True); tmp = dst.with_suffix(dst.suffix + ".part")
    with http.stream("GET", f"{URL}/storage/v1/object/authenticated/{bucket}/{path}") as r:
        r.raise_for_status()
        if log:
            log(f"download: {dst.name}"); fetch._progress_copy(r, tmp, log, dst.name)
        else:
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 22):
                    f.write(chunk)
    tmp.rename(dst)
    return dst


def signed_url(bucket: str, path: str, seconds: int = 7200) -> str:
    r = http.post(f"{URL}/storage/v1/object/sign/{bucket}/{path}", json={"expiresIn": seconds}); r.raise_for_status()
    return f"{URL}/storage/v1{r.json()['signedURL']}"


def upload(bucket: str, path: str, src: Path, content_type: str) -> None:
    """TUS resumable upload (handles multi-GB files); 6 MB chunks as Supabase requires."""
    size = src.stat().st_size
    b64 = lambda s: base64.b64encode(s.encode()).decode()
    meta = f"bucketName {b64(bucket)},objectName {b64(path)},contentType {b64(content_type)},cacheControl {b64('3600')}"
    r = http.post(f"{URL}/storage/v1/upload/resumable", headers={"Tus-Resumable": "1.0.0", "Upload-Length": str(size),
                                                                "Upload-Metadata": meta, "x-upsert": "true"})
    r.raise_for_status(); loc = r.headers["Location"]
    off, CH = 0, 6 * 1024 * 1024
    with open(src, "rb") as f:
        while off < size:
            f.seek(off); buf = f.read(CH)
            for attempt in range(5):
                try:
                    rr = http.patch(loc, content=buf, headers={"Tus-Resumable": "1.0.0", "Upload-Offset": str(off),
                                                               "Content-Type": "application/offset+octet-stream"})
                    rr.raise_for_status(); off = int(rr.headers["Upload-Offset"]); break
                except httpx.HTTPError:
                    if attempt == 4:
                        raise
                    time.sleep(2 ** attempt)
                    off = int(http.head(loc, headers={"Tus-Resumable": "1.0.0"}).headers["Upload-Offset"])


# ------------------------------------------------------------------ job handling
def job_logger(job_id: str):
    """Log lines to the job (shown live in the app) before the engine's own status reporting starts."""
    lines: list[str] = []

    last = [0.0]

    def log(msg: str):
        print(msg, flush=True); lines.append(msg)
        try:
            update("jobs", job_id, stage="download", log=lines[-50:])
        except httpx.HTTPError:
            pass

    def progress(frac: float):
        if abs(frac - last[0]) >= 0.02 or frac >= 1:
            last[0] = frac
            try:
                update("jobs", job_id, progress=round(min(frac, 1.0), 3))
            except httpx.HTTPError:
                pass
    log.progress = progress
    return log


def project_yaml(job, pdir: Path, quick: bool = False) -> Path:
    """Build the engine's project file. quick (camera check): only each camera's first file, read straight
    from its upload or shared link when possible (one frame over HTTP, no full download)."""
    p = select("projects", id=job["project_id"])[0]
    bk = (select("brand_kits", id=p["brand_kit_id"]) or [{}])[0] if p.get("brand_kit_id") else {}
    people = select("people", project_id=p["id"])
    cams = sorted(select("cameras", project_id=p["id"]), key=lambda c: c["label"])
    log = job_logger(job["id"])
    cfg_cams, cfg_tracks = [], []
    for c in cams:
        files = sorted(select("files", camera_id=c["id"]), key=lambda f: f["position"])
        local: list[str] = []
        if quick:
            if c.get("kind") == "audio" or not files:
                continue
            f = files[0]
            remote = signed_url("footage", f["storage_path"]) if f.get("storage_path") else fetch.remote_file_url(f["source_url"])
            if remote:
                cfg_cams.append({"id": c["label"], "files": [remote], "master_audio": c["master_audio"],
                                 "order": c["person_order"], "frontal": c["frontal"]}); continue
            files = files[:1]                          # a folder link: fetch it (the edit reuses the download)
        for f in files:
            if f.get("source_url"):                    # shared Google Drive / Dropbox file or folder
                local += fetch.fetch(f["source_url"], pdir / "footage" / c["label"] / f"link{f['position']:02d}", log,
                                     audio=c.get("kind") == "audio")
            else:
                local.append(str(download("footage", f["storage_path"], pdir / "footage" / c["label"] / Path(f["storage_path"]).name, log)))
        if c.get("kind") == "audio":
            cfg_tracks.append({"id": c["label"], "files": local, "person": None if c.get("mic_for") in (None, "", "mix") else c["mic_for"]})
        else:
            cfg_cams.append({"id": c["label"], "files": local, "master_audio": c["master_audio"],
                             "order": c["person_order"], "frontal": c["frontal"]})
    out = p.get("outputs") or {}
    cfg = {
        "name": "".join(ch if ch.isalnum() else "_" for ch in p["name"]).strip("_") or "episode",
        "work_dir": str(pdir / "work"), "out_dir": str(pdir / "out" / job["id"]),
        "people": [{"id": x["slug"], "name": x["name"], "role": x["role"], "title": x.get("title") or ""} for x in people],
        "cameras": cfg_cams, "audio_tracks": cfg_tracks,
        "brand": {"show_name": bk.get("show_name", ""), "show_subtitle": bk.get("show_subtitle", ""),
                  "accent": bk.get("accent", "#6EC1FF"), "alert": bk.get("alert", "#FF4D4D"),
                  "secondary": bk.get("secondary") or "", "ink": bk.get("ink") or "", "paper": bk.get("paper") or "",
                  "highlight": bk.get("highlight") or "", "fonts": bk.get("fonts") or {},
                  "episode_label": p.get("episode_label", ""), "guest_line": p.get("guest_line", ""),
                  "guest_subline": p.get("guest_subline", "")},
        "edit": {"angles": p.get("angles") or [], "removals": p.get("removals") or [], "cameras": out.get("camera_overrides") or []},
        "audio": {"mix": out.get("audio_mix", "auto"), "main": out.get("audio_main", "") or ""},
        "outputs": {**{k: v for k, v in out.items() if k in config.Outputs.__dataclass_fields__},
                    # the show's default name-tag style, with this episode's own choices on top
                    "lower_thirds": {**(bk.get("lower_thirds") or {}), **(out.get("lower_thirds") or {})}},
    }
    f = pdir / ("inspect.yaml" if quick else "project.yaml"); f.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return f


def stopped(job_id: str) -> bool:
    """The job was stopped from outside (marked failed with an error starting 'stopped'): this worker must quit,
    or it keeps a worker slot busy for hours and new runs can't start."""
    try:
        r = select("jobs", id=job_id)
        return bool(r) and r[0].get("status") == "failed" and str(r[0].get("error") or "").lower().startswith("stopped")
    except Exception:
        return False


def sync_status(job_id: str, status_file: Path, stop: threading.Event):
    last = None; n = 0
    while not stop.wait(5):
        n += 1
        if n % 6 == 0 and stopped(job_id):
            print(f"job {job_id} was stopped - quitting this worker", flush=True)
            os._exit(0)
        try:
            d = json.loads(status_file.read_text())
            cur = (d.get("stage"), round(d.get("progress", 0), 3), len(d.get("log", [])))
            if cur != last:
                update("jobs", job_id, stage=d.get("stage"), progress=d.get("progress", 0), log=d.get("log", [])[-50:]); last = cur
        except (FileNotFoundError, json.JSONDecodeError, httpx.HTTPError):
            pass


KIND_OF = {"reel": "reel", "episode": "episode", "trailer": "trailer", "transcript": "transcript", "srt": "srt", "post_captions": "post_captions",
           "youtube": "youtube", "clips_zip": "clips_zip", "viral_meta": "viral_meta", "rough": "rough", "shorts_meta": "shorts_meta", "clip_plan": "clip_plan"}
CTYPE = {".json": "application/json", ".zip": "application/zip", ".mp4": "video/mp4", ".mov": "video/quicktime", ".txt": "text/plain", ".srt": "application/x-subrip", ".jpg": "image/jpeg", ".png": "image/png", ".md": "text/markdown"}


def publish(job, proj, outputs: dict, done: set | None = None):
    """Upload outputs and list them as deliverables (skipping files in `done`, which it then extends)."""
    org = select("projects", id=job["project_id"])[0]["org_id"]
    done = set() if done is None else done
    items = []
    for k, v in outputs.items():
        if isinstance(v, list):
            items += [({"parts": "part", "viral": "viral", "thumbnails": "thumbnail", "stills": "clip_still", "trailers": "trailer", "trailer_previews": "trailer_preview", "template_previews": "reel_template", "carousel": "carousel"}.get(k, "short"), f) for f in v]
        elif v:
            items.append((KIND_OF.get(k, k), v))
    for kind, f in items:
        if str(f) in done:
            continue
        p = Path(f); dest = f"{org}/{job['project_id']}/{job['id']}/{p.name}"
        upload("deliverables", dest, p, CTYPE.get(p.suffix.lower(), "application/octet-stream"))
        insert("deliverables", project_id=job["project_id"], job_id=job["id"], kind=kind, title=p.stem,
               storage_path=dest, bytes=p.stat().st_size)
        done.add(str(f))


def save_timeline(job, path: str) -> None:
    """Final-time -> master-time map of this edit, so the app can cut the finished video by its own clock."""
    t = json.loads(Path(path).read_text())
    r = http.post(f"{URL}/rest/v1/transcripts", json={"project_id": job["project_id"], "keep": t["keep"], "keep_fps": t["fps"],
                                                       "keep_job": job["id"], "tags": t.get("tags") or [], "shots": t.get("shots") or [], "updated_at": "now()"},
                  headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    r.raise_for_status()


def on_output(job, proj, key, val, delivered):
    if key == "words":
        save_words(job, val)
    elif key == "timeline":
        save_timeline(job, val)
    else:
        publish(job, proj, {key: val}, delivered)


def save_words(job, path: str) -> None:
    """Word-level transcript for the app's transcript editor (one row per project, replaced each edit)."""
    words = json.loads(Path(path).read_text())
    r = http.post(f"{URL}/rest/v1/transcripts", json={"project_id": job["project_id"], "words": words, "updated_at": "now()"},
                  headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    r.raise_for_status()


def export_excerpt(job):
    """Cut [start, end] (seconds on the finished episode) out of the latest episode file, frame-exact, and deliver it.
    Reads the episode over HTTP (range requests), so nothing big is downloaded and raw footage isn't needed."""
    import re, subprocess, tempfile
    params = job.get("params") or {}
    a, b = float(params.get("start", 0)), float(params.get("end", 0))
    try:
        if b - a < 0.5:
            raise ValueError("Pick a part that's at least half a second long.")
        r = http.get(f"{URL}/rest/v1/deliverables", params={"project_id": f"eq.{job['project_id']}", "kind": "eq.episode",
                                                          "order": "created_at.desc", "limit": "1", "select": "storage_path"})
        r.raise_for_status(); rows = r.json()
        if not rows:
            raise ValueError("There's no finished episode to export from yet.")
        update("jobs", job["id"], stage="exporting", progress=0.1)
        name = re.sub(r"[^A-Za-z0-9]+", "_", params.get("title") or f"Part_{int(a // 60)}m{int(a % 60):02d}s").strip("_")[:60] or "Part"
        out = Path(tempfile.mkdtemp()) / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-i", signed_url("deliverables", rows[0]["storage_path"]),
                        "-t", f"{b - a:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out)], check=True, capture_output=True, timeout=3600)
        org = select("projects", id=job["project_id"])[0]["org_id"]
        dest = f"{org}/{job['project_id']}/{job['id']}/{out.name}"
        upload("deliverables", dest, out, "video/mp4")
        insert("deliverables", project_id=job["project_id"], job_id=job["id"], kind="excerpt", title=out.stem, storage_path=dest, bytes=out.stat().st_size)
        update("jobs", job["id"], status="done", stage="done", progress=1.0, finished_at="now()")
    except Exception as e:
        msg = str(e) if isinstance(e, ValueError) else "The export didn't work. Try again."
        print("excerpt failed:", e, flush=True)
        update("jobs", job["id"], status="failed", finished_at="now()", error=msg)


def music_library(org: str, dst: Path) -> dict[str, list[str]]:
    """Songs the studio uploaded, by mood (footage/<org>/music/<mood>/...), downloaded once."""
    out: dict[str, list[str]] = {}
    for mood in ("trailer", "emotional", "promo"):
        r = http.post(f"{URL}/storage/v1/object/list/footage", json={"prefix": f"{org}/music/{mood}/", "limit": 100})
        if r.status_code >= 400:
            continue
        names = [o["name"] for o in r.json() if o.get("name") and not o["name"].startswith(".")]
        out[mood] = [str(download("footage", f"{org}/music/{mood}/{n}", dst / mood / n)) for n in sorted(names)]
    return {k: v for k, v in out.items() if v}


def fast_export(job):
    """Export only new cuts: cut the finished episode file itself (frame-accurate, mostly stream copy) instead of
    re-running the edit. Doesn't need the raw footage."""
    import re, shutil, tempfile
    from . import deliver, fastcut, transcribe
    from .media import FPS
    jid, pid = job["id"], job["project_id"]
    try:
        p = select("projects", id=pid)[0]
        tr = (select("transcripts", project_id=pid) or [None])[0]
        eps = http.get(f"{URL}/rest/v1/deliverables", params={"project_id": f"eq.{pid}", "kind": "eq.episode", "order": "created_at.desc", "limit": "1"}).json()
        if not tr or not tr.get("keep") or not eps:
            raise ValueError("There's no finished episode to cut yet.")
        ep = eps[0]
        if tr.get("keep_job") != ep["job_id"]:
            raise ValueError("The editor's timeline is out of date. Use Export · render instead.")
        keep_old = tr["keep"]
        rem = [(float(r["start"]), float(r["end"])) for r in (p.get("removals") or []) if r.get("start") is not None and r.get("end") is not None]
        keep_new = fastcut.subtract(keep_old, rem)
        ranges = fastcut.to_final(keep_old, keep_new)
        total = sum(b - a for a, b in keep_old)
        if ranges == [(0, total)]:
            update("jobs", jid, status="done", progress=1.0, finished_at="now()", log=["Nothing new to cut."]); return
        work = Path(tempfile.mkdtemp(dir=str(DATA) if DATA.exists() else None))
        log = lambda m: (print(m, flush=True), update("jobs", jid, log=[m]))
        update("jobs", jid, stage="exporting", progress=0.05)
        src = download("deliverables", ep["storage_path"], work / "episode.mp4")
        update("jobs", jid, progress=0.3)
        name = Path(ep["storage_path"]).name
        out = fastcut.cut(src, ranges, work / "w", work / name, title=p.get("name", ""), log=log)
        update("jobs", jid, progress=0.75)
        org = p["org_id"]; dest = f"{org}/{pid}/{jid}/{name}"
        upload("deliverables", dest, out, "video/mp4")
        insert("deliverables", project_id=pid, job_id=jid, kind="episode", title=out.stem, storage_path=dest, bytes=out.stat().st_size)
        # the editor's clock now matches the new file
        r = http.post(f"{URL}/rest/v1/transcripts", json={"project_id": pid, "keep": keep_new, "keep_fps": FPS, "keep_job": jid,
                                                         "shots": fastcut.shots_after(tr.get("shots") or [], ranges), "updated_at": "now()"},
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"}); r.raise_for_status()
        words = tr.get("words") or []                   # captions follow the new cut
        if words:
            tw = []
            for a, b, w, *_ in words:
                if transcribe.is_filler(w):
                    continue
                m = deliver.map_time((a + b) / 2, keep_new)
                if m is not None:
                    ta, tb = deliver.map_time(a, keep_new), deliver.map_time(b, keep_new)
                    tw.append((ta if ta is not None else m, tb if tb is not None else m, w, 0))
            stem = re.sub(r"[^A-Za-z0-9]+", "_", p.get("name", "episode")).strip("_") or "episode"
            sf = deliver.srt(tw, work / f"{stem}_Captions.srt")
            sdest = f"{org}/{pid}/{jid}/{sf.name}"; upload("deliverables", sdest, sf, "application/x-subrip")
            insert("deliverables", project_id=pid, job_id=jid, kind="srt", title=sf.stem, storage_path=sdest, bytes=sf.stat().st_size)
        shutil.rmtree(work, ignore_errors=True)
        update("jobs", jid, status="done", progress=1.0, finished_at="now()")
        update("projects", pid, status="review", review_status="ready", approved_at=None)
    except Exception as e:
        msg = str(e) if isinstance(e, ValueError) else "The quick export didn't work. Try Export · render instead."
        print("fast export failed:", e, traceback.format_exc()[-1500:], flush=True)
        update("jobs", jid, status="failed", finished_at="now()", error=msg)


def reel_job(job):
    """Edit one reel (projects.kind = 'reel'): one video in, the branded reel + captions + cover out."""
    import re
    from . import reels
    jid, pid = job["id"], job["project_id"]
    last = [0.0]

    def log(msg):
        print(msg, flush=True)
        try:
            update("jobs", jid, stage="editing", log=[str(msg)])
        except httpx.HTTPError:
            pass

    def progress(f):
        if f - last[0] >= 0.03 or f >= 1:
            last[0] = f
            try:
                update("jobs", jid, stage="editing", progress=round(min(f, 1.0) * 0.95, 3))
            except httpx.HTTPError:
                pass
    try:
        p = select("projects", id=pid)[0]
        kit = (select("brand_kits", id=p["brand_kit_id"]) or [{}])[0] if p.get("brand_kit_id") else {}
        files = sorted([f for c in select("cameras", project_id=pid) for f in select("files", camera_id=c["id"]) if f.get("uploaded")],
                       key=lambda f: f["position"])
        if not files:
            raise ValueError("This reel's video hasn't finished uploading.")
        f = files[0]; pdir = DATA / pid
        update("jobs", jid, stage="download", progress=0.01)
        if f.get("source_url"):
            src = fetch.fetch(f["source_url"], pdir / "footage" / "link", log)[0]
        else:
            src = str(download("footage", f["storage_path"], pdir / "footage" / Path(f["storage_path"]).name, log))
        try:
            music = [x for mood in ("promo", "emotional") for x in music_library(p["org_id"], pdir / "music").get(mood, [])]
        except Exception as e:
            print("music library skipped:", e, flush=True); music = []
        name = re.sub(r"[^A-Za-z0-9]+", "_", p.get("name") or "Reel").strip("_")[:60] or "Reel"
        res = reels.run(src, pdir / "reel", pdir / "out" / jid, name, p.get("reel") or {}, kit, music,
                        whisper_model=os.environ.get("STUDIO_REEL_WHISPER", "medium.en"), log=log, progress=progress)
        cur = select("projects", id=pid)[0].get("reel") or {}          # the client may have edited while it rendered
        update("projects", pid, reel={**cur, "auto": res["auto"]})
        publish(job, None, res["outputs"])
        update("jobs", jid, status="done", stage="done", progress=1.0, finished_at="now()")
        update("projects", pid, status="review")
    except Exception as e:
        msg = str(e) if isinstance(e, (ValueError, fetch.LinkError)) else "The reel didn't finish. Try again, or send us the video."
        print("reel failed:", e, traceback.format_exc()[-2000:], flush=True)
        update("jobs", jid, status="failed", finished_at="now()", error=msg)
        update("projects", pid, status="failed")


def synced_export(job, proj):
    """Every camera as its own full-length file on the master clock (all start at 0:00, same length) plus the clean
    soundtrack, for hand editing in any editor: drop them on tracks at 0:00 and they are in sync."""
    import re, subprocess
    from . import media
    jid, pid = job["id"], job["project_id"]
    params = job.get("params") or {}
    log = lambda m: (print(m, flush=True), update("jobs", jid, log=[m]))
    sync = json.loads((proj.work_dir / "sync.json").read_text())
    master = proj.work_dir / "audio" / "master48.wav"
    clean = proj.work_dir / "audio" / "master_final.wav"
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(master)],
                               capture_output=True, text=True).stdout.strip())
    out = proj.work_dir / "synced_export"; out.mkdir(exist_ok=True)
    org = select("projects", id=pid)[0]["org_id"]
    show = re.sub(r"[^A-Za-z0-9]+", "_", proj.name).strip("_")
    manual = {**(proj.outputs.camera_offsets or {}), **(params.get("offsets") or {})}
    cams = [c for c in proj.cameras if not params.get("cameras") or c.id in params["cameras"]]
    vert = bool(params.get("vertical")); W, H = (1080, 1920) if vert else (1920, 1080)     # 9:16, the camera's own framing (no crop)
    done = 0
    def deliver(path: Path, title: str, ctype: str):
        dest = f"{org}/{pid}/{jid}/{path.name}"
        upload("deliverables", dest, path, ctype)
        insert("deliverables", project_id=pid, job_id=jid, kind="trailer_preview", title=title, storage_path=dest, bytes=path.stat().st_size)
    if clean.exists() and not params.get("audio"):
        a = out / f"{show}_Clean_Audio.m4a"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clean), "-c:a", "aac", "-b:a", "256k", str(a)], check=True)
        deliver(a, f"SYNCED - Clean audio (full show, starts 0:00)", "audio/mp4"); log("synced export: clean audio ready")
    for c in cams:
        ins, chains = [], []
        for f in c.files:
            s = sync["files"].get(f)
            off, slope = (float(s["offset"]), float(s.get("slope", 0.0))) if s else (None, 0.0)
            if c.id in manual:
                off, slope = float(manual[c.id]) if len(c.files) == 1 or s is None else off, slope if s else 0.0
            if off is None:
                log(f"synced export: camera {c.id} file not lined up - skipped"); continue
            k = len(ins); ins += ["-i", f]
            cut = max(0.0, -off / (1 + slope))
            chains.append(f"[{k + 1}:v]trim=start={cut:.3f},setpts=(PTS-STARTPTS)*{1 + slope:.8f}+{max(off, 0.0):.3f}/TB,"
                          f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps=30[v{k}]")
        if not chains:
            continue
        fc = f"color=black:s={W}x{H}:r=30:d={dur:.3f}[bg0];" + ";".join(chains) + ";"
        for k in range(len(chains)):
            fc += f"[bg{k}][v{k}]overlay=eof_action=pass[bg{k + 1}];"
        fc = fc.rstrip(";")
        o = out / f"{show}_Camera_{c.id}_synced{'_9x16' if vert else ''}.mp4"
        snd = clean if (params.get("audio") and clean.exists()) else master          # the show's sound, on the same clock
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(snd)] + ins + ["-filter_complex", fc, "-map", f"[bg{len(chains)}]"]
        cmd += (["-map", "0:a", "-c:a", "aac", "-b:a", "192k"] if (c.master_audio or params.get("audio")) else [])
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-t", f"{dur:.3f}", "-movflags", "+faststart", str(o)]
        log(f"synced export: camera {c.id} ({len(chains)} file(s))")
        subprocess.run(cmd, check=True, capture_output=True, timeout=4 * 3600)
        deliver(o, f"SYNCED - Camera {c.id}" + (" with sound" if params.get("audio") else "") + " (full show" + (", 9x16" if vert else "") + ")", "video/mp4")
        done += 1; update("jobs", jid, progress=done / max(1, len(cams)))
    update("jobs", jid, status="done", stage="done", progress=1.0, finished_at="now()")
    update("projects", pid, status="review")          # claiming the job marked the episode as editing


def handle(job):
    busy = [j for j in select("jobs", project_id=job["project_id"], status="running") if j["id"] != job["id"]]
    if job["kind"] == "delete":                       # delete the whole project (rows cascade, this job included)
        if busy:
            update("jobs", job["id"], status="failed", finished_at="now()", error="Skipped: an edit is running. Delete again when it finishes.")
            return
        cleanup.delete_project(cleanup._http(), job["project_id"], DATA)
        return
    if job["kind"] == "excerpt":                      # export one part of the finished episode as its own video
        export_excerpt(job); return
    if job["kind"] == "reel":                         # Reels Studio: one phone video -> branded reel
        if busy:
            update("jobs", job["id"], status="failed", finished_at="now()", error="Skipped: this reel is already rendering.")
            return
        reel_job(job); return
    # same episode already being edited on another machine (a preview works in its own folder, so it can run alongside)
    trailer_only = job["kind"] == "redo" and (job.get("params") or {}).get("only") == ["trailer"]
    if busy and job["kind"] not in ("inspect", "audio_check", "preview", "synced_export") and not trailer_only:   # a trailer redo has its own folder
        update("jobs", job["id"], status="failed", finished_at="now()",
               error="Skipped: this episode is already being edited. Wait for that edit to finish.")
        return
    if job["kind"] == "redo" and (job.get("params") or {}).get("mode") == "cut":    # cuts only: no raw footage needed
        fast_export(job); return
    if (select("projects", id=job["project_id"]) or [{}])[0].get("footage_deleted_at"):
        update("jobs", job["id"], status="failed", finished_at="now()",
               error="The raw footage for this episode was deleted after delivery, so it can't be edited again. "
                     "Create a new episode and upload the footage to re-edit.")
        return
    pdir = DATA / job["project_id"]; pdir.mkdir(parents=True, exist_ok=True)
    params = job.get("params") or {}
    if job["kind"] == "inspect":
        try:
            proj = config.load(project_yaml(job, pdir, quick=True))
        except fetch.LinkError as e:
            update("jobs", job["id"], status="failed", error=f"Footage link problem: {e}", finished_at="now()")
            update("projects", job["project_id"], status="failed"); return
    else:
        try:
            proj = config.load(project_yaml(job, pdir))
        except fetch.LinkError as e:
            update("jobs", job["id"], status="failed", error=f"Footage link problem: {e}", finished_at="now()")
            update("projects", job["project_id"], status="failed"); return
    if job["kind"] in ("full", "redo"):               # the studio's own music library (uploaded on the Brand kits page)
        try:
            proj.music_library = music_library(select("projects", id=job["project_id"])[0]["org_id"], pdir / "music")
        except Exception as e:
            print("music library skipped:", e, flush=True)
    if job["kind"] in ("full", "redo"):               # what worked before for this show steers the clip picker
        try:
            from . import social
            proj.performance = social.performance(select("projects", id=job["project_id"])[0]["org_id"])
        except Exception as e:
            print("performance history skipped:", e, flush=True)
    if job["kind"] == "synced_export":                 # every camera lined up on the master clock, for hand editing
        try:
            synced_export(job, proj)
        except Exception as e:
            print("synced export failed:", e, flush=True)
            update("jobs", job["id"], status="failed", finished_at="now()", error=f"Synced export failed: {str(e)[:300]}")
        return
    if job["kind"] == "preview":                       # previews work in their own folder: report from there
        proj.limit = (float(params["start"]), float(params["end"]))
        proj.work_dir = proj.work_dir / f"preview_{int(proj.limit[0])}_{int(proj.limit[1])}"; proj.work_dir.mkdir(parents=True, exist_ok=True)
        proj.outputs.parts_max_seconds = 0; proj.name += "_preview"
        if params.get("angles"):                       # e.g. only the camera being checked
            proj.edit.angles = list(params["angles"])
        if params.get("camera_offsets"):               # try a timing without saving it to the project
            proj.outputs.camera_offsets = {**(proj.outputs.camera_offsets or {}), **params["camera_offsets"]}
    stop = threading.Event()
    t = threading.Thread(target=sync_status, args=(job["id"], proj.work_dir / "status.json", stop), daemon=True); t.start()
    try:
        if job["kind"] == "audio_check":                # diagnostics only: results go to the job log
            from . import audiocheck
            lines: list[str] = []
            audiocheck.run(proj, lambda m: (lines.append(m), update("jobs", job["id"], stage="audio_check", log=lines[-80:])))
            update("jobs", job["id"], status="done", progress=1.0, finished_at="now()")
            return
        if job["kind"] == "inspect":
            try:
                res = cli.inspect(proj, params.get("at"))
            except Exception as e:                   # reading over HTTP failed: download and retry locally
                print("quick camera check failed, downloading:", e, flush=True)
                proj = config.load(project_yaml(job, pdir)); res = cli.inspect(proj, params.get("at"))
            outputs = {"inspect": [v["image"] for v in res.values()]}
            for img in outputs["inspect"]:
                f = Path(img); dest = f"{select('projects', id=job['project_id'])[0]['org_id']}/{job['project_id']}/{job['id']}/{f.name}"
                upload("deliverables", dest, f, "image/jpeg")
                insert("deliverables", project_id=job["project_id"], job_id=job["id"], kind="inspect", title=f.stem, storage_path=dest)
            try:                                      # the color-look picker shows each look on this show's own footage
                from . import luts, media
                src = proj.master.files[0]; d = media.probe(src)["duration"]
                still = proj.work_dir / "look_still.png"
                media.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * 0.4:.1f}", "-i", str(src), "-frames:v", "1",
                           "-vf", "scale=1280:-2,format=rgb24", str(still)])
                org = select("projects", id=job["project_id"])[0]["org_id"]
                for f in luts.previews(still, proj.work_dir / "looks"):
                    dest = f"{org}/{job['project_id']}/{job['id']}/{f.name}"
                    upload("deliverables", dest, f, "image/jpeg")
                    insert("deliverables", project_id=job["project_id"], job_id=job["id"], kind="look_preview",
                           title=f.stem.removeprefix("look_"), storage_path=dest)
            except Exception as e:
                print("look previews skipped:", e, flush=True)
            outputs = {}
        else:
            if job["kind"] == "redo":
                if params.get("clips"):                 # hand-picked title-card clips: nothing already made is redone
                    from . import cardclips
                    cardclips.check(params["clips"]); proj.card_clips = params["clips"]; proj.card_sample = bool(params.get("sample")); params = {**params, "only": ["shorts"]}
                elif params.get("stage") == "resync":     # re-line-up only the recordings whose sync failed, then remix + re-render
                    proj.resync = True                  # done at the start of pipeline.run, so it shows in the job log
                else:
                    pipeline.invalidate(proj, params.get("stage", "edit"))
            delivered: set = set()
            if params.get("trailer_styles"):          # e.g. previews of new trailer looks
                proj.outputs.trailer_styles = params["trailer_styles"]
            rename = (lambda k: "trailer_previews" if k == "trailers" else k) if params.get("preview") else (lambda k: k)
            outputs = pipeline.run(proj, params.get("only"),
                                   on_output=lambda k, v: on_output(job, proj, rename(k), v, delivered))
            outputs = {rename(k): v for k, v in outputs.items()}
            publish(job, proj, outputs, delivered)
            outputs = {}
        publish(job, proj, outputs)
        update("jobs", job["id"], status="done", progress=1.0, finished_at="now()")
        update("projects", job["project_id"], status="review")
        if job["kind"] == "inspect" and not proj.outputs.full_episode:
            # just a trailer / clips: no episode to review camera-by-camera, so start straight after the camera check
            prev = [j for j in select("jobs", project_id=job["project_id"])
                    if j["kind"] in ("full", "redo", "preview") and j["status"] in ("done", "queued", "running")]
            if not prev:                                # nothing made yet (earlier tries failed, e.g. a blocked link)
                insert("jobs", project_id=job["project_id"], kind="full", params={"auto": True})
                print("inspect: trailer/clips only - edit started automatically", flush=True)
        if job["kind"] in ("full", "redo"):            # delivered: start the raw-footage deletion countdown
            cleanup.schedule(job["project_id"], http)
            if not params.get("only") or "episode" in params["only"]:   # a new version is waiting for the client's review
                update("projects", job["project_id"], review_status="ready", approved_at=None)
    except fetch.LinkError as e:
        update("jobs", job["id"], status="failed", error=f"Footage link problem: {e}", finished_at="now()")
        update("projects", job["project_id"], status="failed")
    except Exception as e:
        update("jobs", job["id"], status="failed", error=f"{e}\n{traceback.format_exc()[-3000:]}", finished_at="now()")
        update("projects", job["project_id"], status="failed")
    finally:
        stop.set()


def queued_count() -> int:
    r = http.get(f"{URL}/rest/v1/jobs?select=id&status=eq.queued&limit=20"); r.raise_for_status()
    return len(r.json())


def run(exit_when_idle: bool = False, after_job=None) -> int:
    """Claim and process jobs. With exit_when_idle (serverless workers), return once the queue is empty."""
    if not URL or not KEY:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    print(f"worker {NAME} polling {URL}", flush=True)
    done = 0
    while True:
        try:
            job = rpc("claim_job", worker_name=NAME)
        except httpx.HTTPError as e:
            print("poll failed:", e, flush=True); time.sleep(15); continue
        if job and job.get("id"):
            print(f"job {job['id']} ({job['kind']})", flush=True); handle(job); done += 1
            if after_job:
                after_job()
        elif exit_when_idle:
            return done
        else:
            time.sleep(10)


def main():
    run(exit_when_idle=os.environ.get("STUDIO_EXIT_WHEN_IDLE") == "1")


if __name__ == "__main__":
    main()
