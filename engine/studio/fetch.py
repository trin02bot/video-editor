"""Pull camera footage from shared Google Drive / Dropbox links (single files or whole folders).

The link must be shared as "Anyone with the link". Files are downloaded straight to the worker
(never through the browser or the app's storage) and cached, so later jobs reuse them.
A folder is one camera: its video files are used in natural name order (C0001, C0002, ...), which
is how cameras number the chunks of one long recording.
"""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mxf", ".mts", ".m2ts", ".avi", ".mkv", ".mpg", ".mpeg", ".webm"}
AUDIO_EXT = {".wav", ".bwf", ".mp3", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".ogg", ".opus"}


class LinkError(RuntimeError):
    """A problem the user can fix (link not shared, not a video, unsupported site)."""


def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def parse(url: str) -> tuple[str, str]:
    """-> (kind, ref): ("gdrive_file", id) | ("gdrive_folder", id) | ("dropbox", direct-download url)."""
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    if host.endswith("drive.google.com") or host.endswith("docs.google.com") or host == "drive.usercontent.google.com":
        m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", u.path)
        if m:
            return "gdrive_folder", m.group(1)
        m = re.search(r"/file/d/([A-Za-z0-9_-]{10,})", u.path) or re.search(r"/d/([A-Za-z0-9_-]{10,})", u.path)
        if m:
            return "gdrive_file", m.group(1)
        q = parse_qs(u.query)
        if q.get("id"):
            return "gdrive_file", q["id"][0]
        raise LinkError(f"couldn't find a file or folder in this Google Drive link: {url}")
    if host.endswith("dropbox.com") or host.endswith("dropboxusercontent.com"):
        q = {k: v[-1] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        q["dl"] = "1"                                       # direct download (a folder link downloads as a zip)
        return "dropbox", urlunparse(u._replace(query=urlencode(q)))
    raise LinkError(f"only Google Drive and Dropbox links are supported: {url}")


def remote_file_url(url: str) -> str | None:
    """A direct URL ffmpeg can read (with range requests) for a single shared VIDEO file, else None (folders)."""
    try:
        kind, ref = parse(url)
    except LinkError:
        return None
    if kind == "gdrive_file":
        return f"https://drive.usercontent.google.com/download?id={ref}&export=download&confirm=t"
    if kind == "dropbox" and Path(urlparse(ref).path).suffix.lower() in VIDEO_EXT:
        return ref
    return None


def _progress_copy(r, path: Path, log, name: str) -> None:
    """Stream an HTTP response to a file, logging progress about every 10%."""
    total = int(r.headers.get("content-length") or 0); done = 0; step = 0.1
    with open(path, "wb") as f:
        for chunk in r.iter_bytes(1 << 22):
            f.write(chunk); done += len(chunk)
            if total and done / total >= step:
                log(f"  {name}: {done / 1e9:.1f} of {total / 1e9:.1f} GB ({done * 100 // total}%)"); step += 0.1
                if hasattr(log, "progress"):
                    log.progress(done / total)
            elif not total and done // (1 << 30) > (done - len(chunk)) // (1 << 30):
                log(f"  {name}: {done / 1e9:.1f} GB downloaded")


def _media(root: Path, exts: set[str]) -> list[Path]:
    return sorted((p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts and not p.name.startswith(".")),
                  key=lambda p: natural_key(str(p.relative_to(root))))


def _gdrive_file(fid: str, dest: Path, log, exts) -> None:
    import gdown
    out = gdown.download(id=fid, output=str(dest) + "/", quiet=True, resume=True)
    if not out:
        raise LinkError("Google Drive wouldn't share this file. Set it to \"Anyone with the link\" "
                        "(or Drive's daily download limit for it was reached - try again later or use a copy).")


def _gdrive_folder(fid: str, dest: Path, log, exts) -> None:
    import gdown
    items = gdown.download_folder(id=fid, output=str(dest), quiet=True, remaining_ok=True, skip_download=True)
    if items is None:
        raise LinkError("Google Drive wouldn't open this folder. Set it to \"Anyone with the link\".")
    vids = sorted((i for i in items if Path(i.path).suffix.lower() in exts), key=lambda i: natural_key(i.path))
    if not vids:
        raise LinkError("this Google Drive folder has no " + ("audio" if exts is AUDIO_EXT else "video") + " files")
    if len(items) >= 50:
        log("  note: Google Drive only lists the first 50 files of a shared folder - use one folder per camera")
    for k, it in enumerate(vids, 1):
        log(f"  downloading {k}/{len(vids)}: {Path(it.path).name}")
        Path(it.local_path).parent.mkdir(parents=True, exist_ok=True)
        if not gdown.download(id=it.id, output=it.local_path, quiet=True, resume=True):
            raise LinkError(f"Google Drive wouldn't share {Path(it.path).name}. Check the folder is \"Anyone with the link\".")


def _dropbox(url: str, dest: Path, log, exts) -> None:
    import httpx
    tmp = dest / ".download.part"
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, read=600),
                      headers={"User-Agent": "ShowRunnerAI/1.0"}) as r:
        if r.status_code in (401, 403, 404, 409):
            raise LinkError("Dropbox wouldn't share this link. Use a shared link with \"Anyone with the link\" access.")
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if "text/html" in ctype:
            raise LinkError("Dropbox returned a web page instead of a file - the link may be private or expired.")
        m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', r.headers.get("content-disposition", ""))
        name = Path(m.group(1)).name if m else "download"
        _progress_copy(r, tmp, log, name)
    if name.lower().endswith(".zip") or "zip" in ctype:          # shared folder: Dropbox sends a zip
        log("  unpacking Dropbox folder")
        with zipfile.ZipFile(tmp) as z:
            for info in z.infolist():
                if not info.is_dir() and Path(info.filename).suffix.lower() in exts and not Path(info.filename).name.startswith("."):
                    target = dest / Path(*[p for p in Path(info.filename).parts if p not in ("..", "/")])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(info) as src, open(target, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 22)
        tmp.unlink()
    else:
        tmp.replace(dest / name)


def fetch(url: str, dest: Path, log=print, audio: bool = False) -> list[str]:
    """Download a shared file or folder into dest (cached) and return its video (or audio) files in order."""
    exts = AUDIO_EXT if audio else VIDEO_EXT
    marker = dest / ".fetched.json"
    if marker.exists():
        return json.loads(marker.read_text())["files"]
    kind, ref = parse(url)
    dest.mkdir(parents=True, exist_ok=True)
    log(f"download: {'Google Drive' if kind.startswith('gdrive') else 'Dropbox'} {'folder' if kind == 'gdrive_folder' else 'link'}")
    {"gdrive_file": _gdrive_file, "gdrive_folder": _gdrive_folder, "dropbox": _dropbox}[kind](ref, dest, log, exts)
    files = [str(p) for p in _media(dest, exts)]
    kind_word = "audio" if audio else "video"
    if not files:
        raise LinkError(f"no {kind_word} files found at {url}")
    log(f"  got {len(files)} {kind_word} file(s): " + ", ".join(Path(f).name for f in files[:6]) + (" ..." if len(files) > 6 else ""))
    marker.write_text(json.dumps({"url": url, "files": files}))
    return files
