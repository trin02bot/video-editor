"""Serverless GPU worker on Modal (https://modal.com). Pay only while an episode is processing.

How it works:
  * `dispatch` runs every minute on a tiny CPU container and asks Supabase whether any jobs are queued.
  * If there are, it starts `process` on a worker machine (GPU if STUDIO_GPU is set), which claims and runs jobs until the queue is
    empty and then shuts down. Nothing runs (or bills) while the queue is empty.
  * Footage, stage caches and downloaded models live on Modal Volumes, so a "redo" after changing
    angles or removals reuses earlier work instead of re-downloading 4K files.

One-time setup (from this `engine/` folder):
  pip install modal
  modal setup                                   # signs this computer in to your Modal account
  modal secret create studio-secrets \
      SUPABASE_URL=https://<project>.supabase.co \
      SUPABASE_SERVICE_ROLE_KEY=<service role key> \
      ANTHROPIC_API_KEY=<optional>
  modal deploy modal_app.py

(The secret can also be created in the Modal dashboard: Secrets -> Create -> Custom, name `studio-secrets`.)
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import modal

HERE = Path(__file__).parent

# GPU needs a payment method on Modal. Until then the worker runs on CPU (slower, no card needed).
# To switch: set the GitHub Actions variable STUDIO_GPU=L4 (or any Modal GPU type) and re-deploy.
GPU = os.environ.get("STUDIO_GPU") or None
app = modal.App("video-editor-studio")

DEPS = [
    "numpy>=1.26", "scipy>=1.11", "scikit-learn>=1.3", "librosa>=0.10", "opencv-python-headless>=4.8",
    "mediapipe>=0.10.14", "faster-whisper>=1.0", "pillow>=10", "pyyaml>=6", "anthropic>=0.70", "httpx>=0.27", "gdown>=5.2",
    "rembg>=2.0.50", "onnxruntime>=1.17",          # person matte for reel openings (text behind the speaker)
]

# CUDA 12 + cuDNN 9 (what faster-whisper / CTranslate2 need on the GPU); Ubuntu 24.04 ships ffmpeg 6.
gpu_image = (
    modal.Image.from_registry("nvidia/cuda:12.6.3-cudnn-runtime-ubuntu24.04", add_python="3.11")
    .apt_install("ffmpeg", "libgl1", "libegl1", "libgles2", "libglib2.0-0")
    .pip_install(*DEPS)
    .env({"STUDIO_CUDA": "1" if GPU else "0", "STUDIO_HWDEC": "1" if GPU else "0",   # NVDEC decode (falls back to CPU)
          "STUDIO_X264_PRESET": "fast",            # ~2x faster than medium; same CRF quality target
          "STUDIO_MODELS": "/models", "STUDIO_DATA": "/data", "U2NET_HOME": "/models/u2net", "STUDIO_WORKER_NAME": "modal-gpu"})
    # add_local_dir (not add_local_python_source) so the bundled fonts ship with the code
    .add_local_dir(HERE / "studio", "/root/studio")
)
light_image = (modal.Image.debian_slim(python_version="3.11").pip_install("httpx>=0.27")
               .env({"STUDIO_DATA": "/data"}).add_local_dir(HERE / "studio", "/root/studio"))

secrets = [modal.Secret.from_name("studio-secrets")]
data = modal.Volume.from_name("studio-data", create_if_missing=True)
models = modal.Volume.from_name("studio-models", create_if_missing=True)
state = modal.Dict.from_name("studio-dispatch", create_if_missing=True)

MAX_PARALLEL = 4          # projects processed at the same time (one GPU worker each)
BOOT = 3 * 60             # a GPU container needs a minute or two to boot and claim its job


@app.function(
    image=gpu_image,
    gpu=GPU,                  # transcription runs on the GPU when set; tracking and x264 encoding use the CPUs
    cpu=32.0,                 # 4K decode/encode and face tracking run in parallel across cores
    memory=65536,
    timeout=23 * 60 * 60,      # a 3-hour, multi-camera 4K episode on CPU can take many hours (Modal max is 24 h)
    volumes={"/data": data, "/models": models},
    secrets=secrets,
    max_containers=MAX_PARALLEL,
)
def process():
    from studio import worker

    def persist():
        data.commit(); models.commit()

    n = worker.run(exit_when_idle=True, after_job=persist)
    print(f"processed {n} job(s); queue empty, shutting down")


@app.function(
    image=gpu_image,
    cpu=32.0,
    memory=65536,
    timeout=23 * 60 * 60,
    volumes={"/data": data, "/models": models},
    secrets=secrets,
    max_containers=MAX_PARALLEL,
)
def process_cpu():
    """Same worker without a GPU: used when no GPU is free (Modal sometimes has none for hours), so a run
    never waits in the queue. Transcription and decode run on the CPUs."""
    os.environ["STUDIO_CUDA"] = "0"; os.environ["STUDIO_HWDEC"] = "0"
    from studio import worker

    def persist():
        data.commit(); models.commit()

    n = worker.run(exit_when_idle=True, after_job=persist)
    print(f"processed {n} job(s) on CPU; queue empty, shutting down")


CPU_AFTER = 4 * 60        # a job still queued this long means no GPU came: start a CPU worker for it


@app.function(image=light_image, secrets=secrets, schedule=modal.Period(minutes=1), timeout=60)
def dispatch():
    import httpx

    url = os.environ["SUPABASE_URL"].rstrip("/"); key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    r = httpx.get(f"{url}/rest/v1/jobs?select=id,created_at&status=eq.queued&limit=20",
                  headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=20)
    r.raise_for_status()
    rows = r.json(); queued = len(rows)
    now = time.time()
    from datetime import datetime
    old = [j for j in rows if now - datetime.fromisoformat(j["created_at"].replace("Z", "+00:00")).timestamp() > CPU_AFTER]
    cpu_boot = [t for t in state.get("cpu_spawns", []) if now - t < BOOT]
    want_cpu = min(len(old), MAX_PARALLEL) - len(cpu_boot)
    if want_cpu > 0:                                   # no GPU showed up for these: run them on CPU workers
        for _ in range(want_cpu):
            process_cpu.spawn(); cpu_boot.append(now)
        print(f"{len(old)} job(s) waited over {CPU_AFTER // 60} min for a GPU: started {want_cpu} CPU worker(s)")
    state["cpu_spawns"] = cpu_boot
    booting = [t for t in state.get("spawns", []) if now - t < BOOT]   # started but maybe not claiming yet
    want = min(queued, MAX_PARALLEL) - len(booting)
    if want <= 0:
        return
    for _ in range(want):
        process.spawn(); booting.append(now)
    state["spawns"] = booting
    print(f"{queued} queued job(s): started {want} GPU worker(s)")


@app.function(image=light_image, secrets=secrets, volumes={"/data": data}, schedule=modal.Cron("17 * * * *"), timeout=30 * 60)   # fixed time each hour: redeploys do not reset it
def cleanup():
    """Delete raw footage that is due (FOOTAGE_KEEP_DAYS after delivery, or 'now' from the app)."""
    from pathlib import Path

    from studio import cleanup as c
    if c.run(Path("/data")):
        data.commit()


@app.function(image=light_image, secrets=secrets, schedule=modal.Period(minutes=5), timeout=55 * 60)
def social():
    """Connect accounts, post what's due, refresh view counts (see studio/social.py)."""
    from studio import social as s
    s.tick()


@app.local_entrypoint()
def main():
    """`modal run modal_app.py` processes whatever is queued right now, without waiting for the schedule."""
    process.remote()
