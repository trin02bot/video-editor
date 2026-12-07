"""Delete raw footage once an episode is delivered, to keep storage (and its bill) small.

* After a successful full edit the worker calls `schedule(project_id)`: the footage may be deleted
  FOOTAGE_KEEP_DAYS later (default 7), which leaves time to review and re-cut. Every new successful edit
  restarts the countdown. The app's "Delete raw footage now" button sets the time to now.
* `run()` (on a schedule, see modal_app.py) deletes footage that is due: the uploaded camera files in the
  `footage` bucket and the worker's local copy and caches. Finished deliverables are kept.
  Projects with a queued or running job are skipped and retried next time.

Only needs httpx, so it can run on a small CPU machine without the video stack.
"""
from __future__ import annotations

import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
KEEP_DAYS = float(os.environ.get("FOOTAGE_KEEP_DAYS", "7"))


def _http() -> httpx.Client:
    return httpx.Client(timeout=60, headers={"apikey": KEY, "Authorization": f"Bearer {KEY}"})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def schedule(project_id: str, http: httpx.Client | None = None) -> None:
    """Footage of this project may be deleted KEEP_DAYS from now (unless it is already gone)."""
    h = http or _http()
    when = (_now() + timedelta(days=KEEP_DAYS)).isoformat()
    r = h.patch(f"{URL}/rest/v1/projects?id=eq.{project_id}&footage_deleted_at=is.null",
                json={"footage_delete_at": when}, headers={"Prefer": "return=minimal"})
    r.raise_for_status()


def _get(h: httpx.Client, path: str) -> list[dict]:
    r = h.get(f"{URL}/rest/v1/{path}"); r.raise_for_status(); return r.json()


def delete_project_footage(h: httpx.Client, project_id: str, data_dir: Path | None, log=print) -> int:
    cams = [c["id"] for c in _get(h, f"cameras?select=id&project_id=eq.{project_id}")]
    paths = [f["storage_path"] for f in _get(h, f"files?select=storage_path&camera_id=in.({','.join(cams)})") if f.get("storage_path")] if cams else []
    paths = [x for x in paths if f"/{project_id}/" in f"/{x}"]       # never another project's files
    for i in range(0, len(paths), 500):                       # storage API: delete objects in batches
        r = h.request("DELETE", f"{URL}/storage/v1/object/footage", json={"prefixes": paths[i:i + 500]})
        r.raise_for_status()
    if data_dir is not None and (data_dir / project_id).exists():
        shutil.rmtree(data_dir / project_id, ignore_errors=True)  # worker's downloaded copy + stage caches
    r = h.patch(f"{URL}/rest/v1/projects?id=eq.{project_id}", json={"footage_deleted_at": _now().isoformat()},
                headers={"Prefer": "return=minimal"})
    r.raise_for_status()
    log(f"cleanup: project {project_id}: deleted {len(paths)} footage file(s)")
    return len(paths)


def delete_project(h: httpx.Client, project_id: str, data_dir: Path | None, log=print) -> None:
    """Delete a whole project: uploaded footage, every delivered file, the worker's local copy, and its rows."""
    cams = [c["id"] for c in _get(h, f"cameras?select=id&project_id=eq.{project_id}")]
    footage = [f["storage_path"] for f in _get(h, f"files?select=storage_path&camera_id=in.({','.join(cams)})") if f.get("storage_path")] if cams else []
    dels = [d["storage_path"] for d in _get(h, f"deliverables?select=storage_path&project_id=eq.{project_id}") if d.get("storage_path")]
    # only ever delete objects stored in this project's own folder (<org>/<project>/...): never another project's files
    footage = [x for x in footage if f"/{project_id}/" in f"/{x}"]
    dels = [x for x in dels if f"/{project_id}/" in f"/{x}"]
    for bucket, paths in (("footage", footage), ("deliverables", dels)):
        for i in range(0, len(paths), 500):
            r = h.request("DELETE", f"{URL}/storage/v1/object/{bucket}", json={"prefixes": paths[i:i + 500]}); r.raise_for_status()
    if data_dir is not None and (data_dir / project_id).exists():
        shutil.rmtree(data_dir / project_id, ignore_errors=True)
    r = h.delete(f"{URL}/rest/v1/projects?id=eq.{project_id}", headers={"Prefer": "return=minimal"}); r.raise_for_status()
    log(f"cleanup: project {project_id} deleted ({len(footage)} footage, {len(dels)} delivered files)")


def run(data_dir: Path | None = None, log=print) -> int:
    """Delete all footage that is due. Returns the number of projects cleaned."""
    if not URL or not KEY:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    h = _http(); now = _now().isoformat().replace("+00:00", "Z")
    due = _get(h, f"projects?select=id,name&footage_deleted_at=is.null&footage_delete_at=lte.{now}")
    done = 0
    for p in due:
        if _get(h, f"jobs?select=id&project_id=eq.{p['id']}&status=in.(queued,running)"):
            log(f"cleanup: {p['name']}: a job is queued or running - will retry later"); continue
        delete_project_footage(h, p["id"], data_dir, log); done += 1
    return done


if __name__ == "__main__":
    run(Path(os.environ.get("STUDIO_DATA", "/data")))
