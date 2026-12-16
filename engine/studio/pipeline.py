"""End-to-end pipeline. Each stage caches its output in work_dir, so re-runs (e.g. after adding a
removal or changing allowed angles) only redo what changed. Progress is written to status.json."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from . import audit, audio, media, deliver, faces, llm, multicam, render, shorts, speakers, sync, titles, trailer, transcribe, thumbnail
from .config import Project
from .media import FPS

STAGES = ["sync", "transcribe", "faces", "speakers", "edit", "color", "audio", "episode", "parts",
          "transcript", "trailer", "shorts", "post_captions"]


class Status:
    def __init__(self, proj: Project, on_output=None):
        self.f = proj.work_dir / "status.json"; self.d = {"stage": None, "progress": 0.0, "log": [], "outputs": {}, "started": time.time()}
        self.on_output = on_output

    def stage(self, name):
        self.d["stage"] = name; self.d["progress"] = STAGES.index(name) / len(STAGES); self.save()

    def log(self, msg):
        print(msg, flush=True); self.d["log"] = (self.d["log"] + [msg])[-200:]; self.save()

    def output(self, key, val):
        self.d["outputs"][key] = val; self.save()
        if self.on_output and val:
            # deliver right away, in the background: a 4 GB episode upload takes ~30 min and the trailer
            # shouldn't wait behind it (one upload at a time, in order)
            if not hasattr(self, "_up"):
                from concurrent.futures import ThreadPoolExecutor
                self._up = ThreadPoolExecutor(1)
            val = list(val) if isinstance(val, (list, tuple)) else val
            self._up.submit(self._deliver, key, val)

    def _deliver(self, key, val):
        try:
            self.on_output(key, val)
        except Exception as e:
            self.log(f"delivery of {key} failed, will retry at the end: {e}")

    def drain(self):
        if hasattr(self, "_up"):
            self._up.shutdown(wait=True)

    def save(self):
        self.f.write_text(json.dumps(self.d, indent=1, default=str))


def invalidate(proj: Project, stage: str) -> None:
    """Drop cached results from `stage` onward."""
    names = {"edit": ["edl.json"], "audio": ["audio/master_final.wav", "audio/master_leveled_pre.wav", "audio/mixed48.wav"],
             "episode": ["episode"], "trailer": ["trailer", "trailer_v"], "shorts": ["shorts.json", "viral.json"] + [f"short{i:02d}" for i in range(1, 51)] + [f"viral{i:02d}" for i in range(1, 51)],
             "speakers": ["speakers.npy"], "faces": [f"faces_{c.id}.npz" for c in proj.cameras],
             "transcribe": ["transcript.json"], "sync": ["sync.json"], "color": ["color.json", "grade.json"]}
    bites = proj.work_dir / "trailer" / "bites.json"     # the trailer's chosen moments depend only on what was said
    keep = bites.read_text() if bites.exists() and STAGES.index(stage) > STAGES.index("transcribe") else None
    notes = bites.with_name("bites_notes.txt"); keep_n = notes.read_text() if keep and notes.exists() else None
    for st in STAGES[STAGES.index(stage):]:
        for n in names.get(st, []):
            p = proj.work_dir / n
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
    if keep and not bites.exists():
        bites.parent.mkdir(parents=True, exist_ok=True); bites.write_text(keep)
        if keep_n is not None:                        # same notes: the same picks stay
            notes.write_text(keep_n)


def _recut(proj: Project) -> None:
    """A camera's timing changed: redo everything from speakers on (segment caches don't know about sync), keeping
    the trailer's chosen moments, which depend only on what was said."""
    bites = proj.work_dir / "trailer" / "bites.json"
    keep = bites.read_text() if bites.exists() else None
    invalidate(proj, "speakers")
    if keep:
        bites.parent.mkdir(parents=True, exist_ok=True); bites.write_text(keep)


def _settings_changed(proj: Project, log) -> None:  # noqa: C901
    """Drop caches whose inputs changed since the last run (output size changes every crop; mic mode the audio)."""
    f = proj.work_dir / "settings.json"
    now = {"size": list(proj.out_size), "mix": proj.audio.mix, "look": proj.outputs.look, "look_strength": round(float(proj.outputs.look_strength), 2),
           "tracks": [[t.id, t.person] for t in proj.audio_tracks], "main": proj.audio.main or "",
           "who": [[c.id, c.order, c.frontal] for c in proj.cameras], "audio_v": 3, "clean": 1}
    tracks = {Path(x).name: k for c in list(proj.cameras) + list(proj.audio_tracks) for x in c.files
              if (k := media.best_audio(str(x))) is not None}     # files with more than one sound track
    if tracks:
        now["atrack"] = tracks
    now["angles"] = sorted(proj.edit.angles)
    now["footage"] = [[c.id, [Path(x).name for x in c.files]] for c in list(proj.cameras) + list(proj.audio_tracks)]
    old = json.loads(f.read_text()) if f.exists() else now
    if "footage" in old and old["footage"] != now["footage"]:
        prev = {c: fs for c, fs in old["footage"]}; cur = {c: fs for c, fs in now["footage"]}
        added = [c for c in cur if c not in prev]
        if added and all(cur.get(c) == fs for c, fs in prev.items()):
            # only new angles were added: line up just them; the edit and everything already made stay exactly as they are
            log(f"settings: new camera {', '.join(added)} added - lining up just the new footage, the edit stays as it is")
            same_who = [w for w in old.get("who") or [] if w[0] not in added] == [w for w in now["who"] if w[0] not in added]
            old = {**old, "footage": now["footage"], "atrack": {**(old.get("atrack") or {}), **(now.get("atrack") or {})},
                   **({"who": now["who"]} if same_who else {})}
    if "footage" in old and old["footage"] != now["footage"]:
        # a file was replaced in the project: everything built from the old one is redone
        log("settings: footage was replaced - lining everything up again")
        shutil.rmtree(proj.work_dir / "audio", ignore_errors=True); invalidate(proj, "sync")
        old = {**old, "footage": now["footage"], "atrack": now.get("atrack")}
    if (old.get("atrack") or {}) != (now.get("atrack") or {}):
        log("settings: using each file's real sound track (some files carry more than one) - re-extracting sound and re-syncing")
        shutil.rmtree(proj.work_dir / "audio", ignore_errors=True); invalidate(proj, "sync")
        old = {**old, "audio_v": now["audio_v"]}
    if f.exists() and old.get("audio_v") != now["audio_v"]:   # channel handling changed: re-extract audio + re-sync
        log("settings: improved audio channel handling - re-extracting sound and re-syncing")
        shutil.rmtree(proj.work_dir / "audio", ignore_errors=True); invalidate(proj, "sync")
    elif f.exists() and old.get("who") != now["who"]:       # older runs didn't record it: re-detect to be safe
        log("settings: who-is-where changed, re-detecting speakers"); invalidate(proj, "speakers")
    elif old.get("size") != now["size"]:
        log(f"settings: output size {old.get('size')} -> {now['size']}, re-editing"); invalidate(proj, "edit")
    elif old and old.get("angles", sorted(proj.default_angles())) != now["angles"]:   # older runs: every default angle
        log("settings: allowed angles changed, re-editing"); invalidate(proj, "edit")
    elif old.get("look", now["look"]) != now["look"] or old.get("look_strength", now["look_strength"]) != now["look_strength"]:
        log(f"settings: color look {old.get('look')} -> {now['look']} at {int(now['look_strength'] * 100)}%, re-rendering"); invalidate(proj, "episode"); invalidate(proj, "trailer")
    if f.exists() and old.get("clean") != now["clean"]:        # voice cleanup chain improved: redo the audio master
        log("settings: improved voice cleanup - redoing audio"); invalidate(proj, "audio")
    if old.get("mix") != now["mix"] or old.get("tracks", now["tracks"]) != now["tracks"] or old.get("main", "") != now["main"]:
        log("settings: microphones changed, redoing audio"); invalidate(proj, "audio")
    f.write_text(json.dumps(now))


def _drop_cut_clips(proj: Project, removals, log) -> None:
    """Content cut from the episode must not survive in the trailer or shorts: forget trailer bites and
    shorts that overlap a removal (they are re-picked / dropped on this run)."""
    if not removals:
        return
    hit = lambda a, b: any(a < y and b > x for x, y in removals)
    tb = proj.work_dir / "trailer" / "bites.json"
    if tb.exists():
        bites = json.loads(tb.read_text())
        spans = [(float(b.get("start", b.get("t0", 0))), float(b.get("end", b.get("t1", 0)))) for b in bites if isinstance(b, dict)]
        if any(hit(a, b) for a, b in spans):
            shutil.rmtree(proj.work_dir / "trailer", ignore_errors=True); log("trailer: a bite was cut from the episode - re-picking")
    for name, pre in (("shorts.json", "short"), ("viral.json", "viral")):
        sj = proj.work_dir / name
        if not sj.exists():
            continue
        clips = json.loads(sj.read_text())
        keep = [c for c in clips if not hit(float(c.get("start", 0)), float(c.get("end", 0)))]
        if len(keep) < len(clips):
            sj.write_text(json.dumps(keep, indent=1))
            for i in range(1, 51):
                shutil.rmtree(proj.work_dir / f"{pre}{i:02d}", ignore_errors=True)
            log(f"{pre} clips: {len(clips) - len(keep)} contained cut content - dropped")


def _quick(proj: Project) -> bool:
    """No full episode wanted (e.g. just a trailer or clips): run the light version of the edit."""
    return not proj.outputs.full_episode


def _away_picks(proj: Project, fc: dict, sy: dict, log) -> list[dict]:
    """outputs.away_cam: while the host is out of every other camera's shot (got up and left) for 20 s or more,
    show that camera instead."""
    import numpy as np
    cam = getattr(proj.outputs, "away_cam", "") or ""
    host = next((p for p in proj.people if getattr(p, "role", "") == "host"), None)
    if not cam or not host or not any(c.id == cam for c in proj.cameras):
        return []
    arrs = [fc[c.id][f"pos_{host.id}"][:, 0] for c in proj.cameras
            if c.id != cam and c.id in fc and f"pos_{host.id}" in fc[c.id] and host.id in c.order]
    if not arrs:
        return []
    away = np.all([np.isnan(a) for a in arrs], axis=0)
    picks, i, n = [], 0, len(away)
    while i < n:
        if away[i]:
            j = i
            while j < n and away[j]:
                j += 1
            if j - i >= 200:                              # 20 s at 10 Hz
                a, b = (i + 10) / 10, (j - 10) / 10       # a second inside each end
                if sync.file_at(sy, cam, a, b, margin=0.0):
                    picks.append({"cam": cam, "start": a, "end": b})
                    log(f"edit: {host.name} is off camera {a/60:.1f}-{b/60:.1f} min - showing camera {cam}")
            i = j
        else:
            i += 1
    return picks


def _trailer_only(proj: Project, want) -> bool:
    o = proj.outputs
    return (proj.limit is None and not o.full_episode and o.trailer and want("trailer")
            and not o.shorts and not o.viral and not (proj.work_dir / "edl.json").exists())


def _fast_trailer(proj: Project, sy: dict, segs, S) -> dict:
    """Trailer only (about 10 minutes from new footage): pick the lines from the transcript, track faces only
    around them, level the sound, render the trailer. The whole-show face tracking a full edit needs is skipped;
    its by-products are removed afterwards so a later full edit starts clean."""
    import numpy as np
    removals = multicam.removal_ranges(proj, segs)
    bites = trailer.pick(proj, segs, np.zeros(0, int), removals)
    dur = sy["master"]["duration"]
    wins = sorted((max(0.0, float(b["start"]) - 4), min(dur, float(b["end"]) + 4)) for b in bites if b.get("start") is not None)
    mid = dur * 0.5; wins.append((max(0.0, mid - 2), min(dur, mid + 3)))           # the title card's background
    merged = []
    for a, b in sorted(wins):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    S.stage("faces"); fc = faces.run(proj, sy, S.log, windows=merged)
    S.stage("speakers"); path = speakers.run(proj, fc, segs, sy, S.log)
    S.stage("color"); gains = render.color_match(proj, sy, S.log); render.grade(proj, sy, gains, S.log)
    S.stage("audio"); final_master = audio.level(proj, path, segs, S.log, src=audio.mix_cameras(proj, sy, path, segs, S.log))
    S.stage("trailer"); out = {}
    t = trailer.build(proj, sy, fc, path, segs, gains, final_master, removals, S.log)
    if t:
        out["trailers"] = [str(x) for x in t]; S.output("trailers", out["trailers"])
    invalidate(proj, "speakers")                      # built from partial face tracks: a later full edit redoes them
    S.d.update(stage="done", progress=1.0); S.save()
    return out


def _pick_sound(proj: Project, log) -> None:
    """The camera marked as the main sound recorded silence (mic off, wrong input, no sound track): use the
    camera that did record sound, instead of syncing everything against silence and failing later."""
    m = proj.master
    lvl = max((media.sound_level(str(f)) for f in m.files), default=float("-inf"))
    if lvl > -55:
        return
    best, bl = None, lvl
    for c in proj.cameras:
        if c is m:
            continue
        l = max((media.sound_level(str(f)) for f in c.files), default=float("-inf"))
        if l > bl + 6:
            best, bl = c, l
    if best is None:
        log(f"audio: camera {m.id}'s sound is very quiet ({lvl:.0f} dB) and no other camera is louder - using it anyway"); return
    log(f"audio: camera {m.id} has no usable sound ({lvl:.0f} dB) - using camera {best.id}'s sound ({bl:.0f} dB) as the main sound")
    m.master_audio = False; best.master_audio = True
    sj = proj.work_dir / "sync.json"
    try:
        stale = sj.exists() and json.loads(sj.read_text())["master"]["file"] != best.files[0]
    except Exception:
        stale = True
    if stale:                                          # everything built on the silent track is redone on the real one
        for n in ("master16.wav", "master16.json", "master48.wav", "master48.json"):
            (proj.work_dir / "audio" / n).unlink(missing_ok=True)
        invalidate(proj, "sync")


def run(proj: Project, only: list[str] | None = None, on_output=None) -> dict:
    S = Status(proj, on_output)
    try:
        return _run(proj, only, S)
    finally:
        S.drain()                                     # every upload finished before the job reports done


def _run(proj: Project, only: list[str] | None, S: "Status") -> dict:
    want = lambda s: only is None or s in only
    sf0 = proj.work_dir / "sync.json"
    if (only == ["trailer"] or getattr(proj, "card_clips", None)) and sf0.exists():   # trailer redo / picked clips: leave a newly added, not yet placed angle for the next full run
        placed = set(json.loads(sf0.read_text()).get("files") or {})
        keep = [c for c in proj.cameras if c.master_audio or any(f in placed for f in c.files)]
        if len(keep) < len(proj.cameras):
            proj.all_cameras = list(proj.cameras)       # a picked clip may still use one, with a start time of its own
            S.log(f"{only[0]}: skipping new camera {', '.join(c.id for c in proj.cameras if c not in keep)} - it joins on the next episode update")
            proj.cameras = keep
            proj.skip_settings = True                   # the camera list is only trimmed for this run: nothing really changed
    if getattr(proj, "resync", False):                  # "fix the sound sync": re-line-up failed recordings, remix, re-render
        from . import sync as _sync
        moved = _sync.recheck(proj, S.log)
        if moved:                                       # a camera moved in time: its faces and everything cut from it
            for cid in moved:
                (proj.work_dir / f"faces_{cid}.npz").unlink(missing_ok=True)
            _recut(proj)
        invalidate(proj, "audio")                       # remix either way: the mix leaves out anything untrusted
    if not getattr(proj, "skip_settings", False):
        _settings_changed(proj, S.log)
    W, Hh = proj.out_size
    if int(proj.outputs.resolution) >= 2160 and W < 3840:
        S.log("episode: 4K requested but not every camera recorded 4K - delivering 1080p")
    _pick_sound(proj, S.log)
    if _quick(proj) and proj.whisper_model == "medium.en":
        proj.whisper_model = "small.en"               # trailer/clips only: the words just pick moments - faster model
    sf = proj.work_dir / "sync.json"
    if sf.exists() and proj.outputs.camera_offsets:   # a camera's timing set by hand since the last run
        d = json.loads(sf.read_text()); moved = sync.apply_manual(proj, d, S.log)
        if moved:
            sf.write_text(json.dumps(d, indent=1))
            for cid in moved:
                (proj.work_dir / f"faces_{cid}.npz").unlink(missing_ok=True)
            _recut(proj)
    if sf.exists():                                   # an angle added to a finished episode: place only its files
        sync.add_files(proj, S.log)
    S.stage("sync"); sy = sync.run(proj, S.log)
    if proj.limit:                                    # preview window: must lie inside the recording
        dur = sy["master"]["duration"]
        if proj.limit[0] >= dur - 5:
            raise ValueError(f"Preview start ({proj.limit[0]/60:.1f} min) is past the end of the recording ({dur/60:.1f} min). Pick earlier minutes.")
        if proj.limit[1] > dur:
            proj.limit = (proj.limit[0], dur); S.log(f"preview: end moved to the end of the recording ({dur/60:.1f} min)")
    if _trailer_only(proj, want) and not (proj.work_dir / "words.json").exists():
        proj.fast_words = True                        # (a finished episode keeps its own transcript, so the same lines get picked)                        # the words only pick the trailer's moments: batched, greedy
    S.stage("transcribe"); segs = transcribe.run(proj, S.log)
    if _trailer_only(proj, want):                     # just a trailer: faces only around its lines, then straight to it
        return _fast_trailer(proj, sy, segs, S)
    S.stage("faces"); fc = faces.run(proj, sy, S.log)
    if proj.limit is None:                            # silent cameras: confirm (or correct) their timing by lips
        from . import lipsync
        if lipsync.check(proj, sy, fc, S.log):
            _recut(proj)                              # a camera moved: speakers, edit and every render are redone
    S.stage("speakers"); path = speakers.run(proj, fc, segs, sy, S.log)
    if proj.limit is None:                            # word-level transcript for the app's transcript editor
        P = len(proj.people)
        lab = lambda a, b: int(path[min(int((a + b) / 2 * 10), len(path) - 1)]) if len(path) else -1
        ids = [p.id for p in proj.people]
        words = [[round(a, 3), round(b, 3), t, (lambda k: ids[k] if 0 <= k < P else "")(lab(a, b))] for sg in segs for a, b, t in sg["words"]]
        wf = proj.work_dir / "words.json"; wf.write_text(json.dumps(words)); S.output("words", str(wf))
    S.stage("edit")
    removals = multicam.removal_ranges(proj, segs)
    span = audio.main_span(proj, sy) if proj.limit is None else None
    if span:                                          # cameras rolled before/after the chosen audio: start and end with it
        dur = sy["master"]["duration"]; a, b = max(0.0, span[0] + 0.05), min(dur, span[1] - 0.05)
        if a > 0.5:
            removals = sorted(removals + [(0.0, a)]); S.log(f"edit: episode starts when the main audio starts ({a:.1f}s into the cameras)")
        if dur - b > 0.5:
            removals = sorted(removals + [(b, dur)]); S.log(f"edit: episode ends when the main audio ends ({dur - b:.1f}s of camera footage after it)")
    pic = sync.picture_span(proj, sy) if proj.limit is None else None
    if pic:                                           # never run past the picture: sound-only tails are trimmed
        dur = sy["master"]["duration"]
        if pic[0] > 0.5:
            removals = sorted(removals + [(0.0, pic[0])]); S.log(f"edit: no camera has picture for the first {pic[0]:.1f}s - starting where the picture starts")
        if dur - pic[1] > 0.5:
            removals = sorted(removals + [(pic[1], dur)]); S.log(f"edit: no camera has picture for the last {dur - pic[1]:.1f}s - ending where the picture ends")
    _drop_cut_clips(proj, removals, S.log)
    for a, b in removals:
        S.log(f"edit: removing {a:.2f}-{b:.2f}s ({b-a:.1f}s)")
    edl = multicam.build(proj, fc, path, segs, sy, S.log)
    edl = multicam.override(proj, fc, edl, list(proj.edit.cameras) + _away_picks(proj, fc, sy, S.log), sy, S.log)
    edl_tl, keep = multicam.apply_removals(proj, fc, edl, removals, sy)
    (proj.work_dir / "edl_timeline.json").write_text(json.dumps({"edl": edl_tl, "keep": keep}))
    tw = deliver.timeline_words(segs, keep, path, len(proj.people))
    total = sum(s["k1"] - s["k0"] for s in edl_tl) / FPS
    tags = titles.plan(proj, tw, keep, total)
    if proj.limit is None and want("episode"):       # final->master map + name tags, only when this run makes the episode it describes
        tf = proj.work_dir / "timeline.json"
        shots = []                                    # camera per shot on the final timeline, for the app's switch strip
        for s in edl_tl:
            parts = s["shot"].split(":"); n = s["k1"] - s["k0"]
            cam = "wide" if len(parts) > 1 and parts[1] == "wide" else parts[0]
            if shots and shots[-1][0] == cam:
                shots[-1][1] += n
            else:
                shots.append([cam, n])
        tf.write_text(json.dumps({"fps": FPS, "keep": keep, "tags": titles.describe(tags, keep), "shots": shots})); S.output("timeline", str(tf))
    out = {}
    # a re-render already has an episode to watch (each job writes to its own out/<job> folder: look in all of them)
    first_run = not any(proj.out_dir.glob(f"{proj.name}*.mp4")) and not any(proj.out_dir.parent.glob(f"*/{proj.name}*.mp4"))
    if proj.limit is None and want("episode") and proj.outputs.full_episode and first_run and not (proj.out_dir / f"{proj.name}.mp4").exists():
        try:                                          # first look: a quick low-res cut, minutes after the edit is decided
            S.log("first look: making a quick low-res rough cut while the full-quality episode renders")
            rd = proj.work_dir / "rough"; rd.mkdir(exist_ok=True)
            files = render.render_segments(proj, sy, {}, edl_tl, rd / "seg", 640, 360)
            rf = render.mux(render.concat(files, rd / "video.mp4"), audio.timeline(audio.master48(proj), keep, rd / "audio.wav"),
                            proj.out_dir / f"{proj.name}_FirstLook.mp4")
            out["rough"] = str(rf); S.output("rough", str(rf))
        except Exception as e:
            S.log(f"first look: skipped ({str(e).splitlines()[0][:160]})")
    if want("transcript") and (proj.outputs.transcript or proj.outputs.srt):     # words are final once the edit is: deliver them now
        if proj.outputs.transcript:
            out["transcript"] = str(deliver.transcript(proj, tw, proj.out_dir / f"{proj.name}_Transcript.txt"))
        if proj.outputs.srt:
            out["srt"] = str(deliver.srt(tw, proj.out_dir / f"{proj.name}_Captions.srt"))
        S.output("transcript", out.get("transcript")); S.output("srt", out.get("srt"))
        if proj.outputs.youtube:
            try:
                out["youtube"] = str(deliver.youtube(proj, tw, proj.out_dir / f"{proj.name}_YouTube.txt")); S.output("youtube", out["youtube"])
            except Exception as e:
                S.log(f"youtube: skipped ({str(e).splitlines()[0][:160]})")
        if proj.limit is None and proj.outputs.content_pack:      # carousel + newsletter from the episode's own words
            try:
                from . import carousel
                text = " ".join(w[2] for w in tw if not transcribe.is_filler(w[2]))
                r = llm.content_pack(proj, text) or {}
                quotes = carousel.verified(r.get("quotes") or [], text)[:4] or carousel.fallback_quotes(text)
                if quotes:
                    title = r.get("carousel_title") or proj.brand.episode_label or proj.brand.show_name or "New episode"
                    out["carousel"] = [str(x) for x in carousel.build(proj.brand, title, quotes, proj.out_dir / "carousel")]
                    S.output("carousel", out["carousel"])
                if r.get("newsletter_body"):
                    out["newsletter"] = str(carousel.newsletter(r.get("newsletter_title") or title, r["newsletter_body"],
                                                                proj.out_dir / f"{proj.name}_Newsletter.md"))
                    S.output("newsletter", out["newsletter"])
            except Exception as e:
                S.log(f"content pack: skipped ({str(e).splitlines()[0][:160]})")
    S.stage("color"); gains = render.color_match(proj, sy, S.log); render.grade(proj, sy, gains, S.log)
    S.stage("audio"); final_master = audio.level(proj, path, segs, S.log, src=audio.mix_cameras(proj, sy, path, segs, S.log))
    ref16 = proj.work_dir / "audio" / "master16.wav"
    if ref16.exists() and not audit.mix(final_master, ref16, S.log):
        # never deliver out-of-sync sound: rebuild the soundtrack from the main camera's own (always in sync) audio
        S.log("audio: the mixed soundtrack failed the sync check - using the main camera's sound instead")
        invalidate(proj, "audio")
        final_master = audio.level(proj, path, segs, S.log, src=audio.master48(proj))
    ep_dir = proj.work_dir / "episode"; ep_dir.mkdir(exist_ok=True)
    tl_audio = audio.timeline(final_master, keep, ep_dir / "audio.wav")
    trailer_done = False
    if (want("trailer") and proj.outputs.trailer and proj.limit is None and proj.out_size[1] > proj.out_size[0]
            and want("episode") and proj.outputs.full_episode):
        # vertical shows: the trailer first, rendered straight from the edit (a few minutes), before the long episode
        S.stage("trailer")
        try:
            t = trailer.build(proj, sy, fc, path, segs, gains, final_master, removals, S.log)   # the classic look, in 9:16
            if t:
                out["trailers"] = [str(x) for x in t]; S.output("trailers", out["trailers"]); trailer_done = True
        except Exception as e:
            S.log(f"trailer: will be cut from the episode instead ({str(e).splitlines()[0][:160]})")
    if want("episode") and proj.outputs.full_episode:
        S.stage("episode")
        edl_r = titles.attach(proj, edl_tl, tags, W, Hh, S.log, fc)
        if proj.limit is None and tags:               # republish with where each tag landed, so the app can drag it from there
            tf = proj.work_dir / "timeline.json"
            if tf.exists():
                d = json.loads(tf.read_text()); d["tags"] = titles.describe(tags, keep)
                tf.write_text(json.dumps(d)); S.output("timeline", str(tf))
        files = render.render_segments(proj, sy, gains, edl_r, ep_dir / "seg", W, Hh,
                                       progress=lambda p: (S.d.update(progress=(STAGES.index("episode") + p) / len(STAGES)), S.save()))
        video = render.concat(files, ep_dir / "video.mp4")
        f = render.mux(video, tl_audio, proj.out_dir / f"{proj.name}.mp4", title=f"{proj.brand.show_name} {proj.brand.episode_label}".strip())
        if not audit.episode(f, tl_audio, FPS, S.log):
            raise RuntimeError("The finished episode failed its sound-sync check, so it wasn't delivered. "
                               "Nothing was lost - re-run the edit, and if it happens again contact support.")
        out["episode"] = str(f); S.output("episode", str(f))
        S.log(f"episode: {sum(s['k1']-s['k0'] for s in edl_tl)/FPS/60:.1f} min -> {f.name}")
        if proj.limit is None and proj.outputs.thumbnails:
            try:
                th = thumbnail.build(proj, f, edl_tl, tags, llm.transcript_lines(proj, segs, path), proj.out_dir / "thumbnails", S.log)
                if th:
                    out["thumbnails"] = [str(x) for x in th]; S.output("thumbnails", out["thumbnails"])
            except Exception as e:
                S.log(f"thumbnails: skipped ({str(e).splitlines()[0][:160]})")
        if want("parts") and proj.outputs.parts_max_seconds:
            S.stage("parts")
            pdir = proj.out_dir / "parts"; pdir.mkdir(exist_ok=True)
            out["parts"] = [str(p) for p in render.parts(proj, edl_tl, video, tl_audio, pdir, proj.outputs.parts_max_seconds)]
            S.output("parts", out["parts"])
    if want("trailer") and proj.outputs.trailer and not trailer_done:
        S.stage("trailer")
        try:
            ep = proj.out_dir / f"{proj.name}.mp4"
            if not ep.exists():                       # a trailer-only redo: the episode is in an earlier job's folder
                eps = sorted(proj.out_dir.parent.glob(f"*/{proj.name}.mp4"), key=lambda p: p.stat().st_mtime)
                ep = eps[-1] if eps else ep
            t = trailer.build(proj, sy, fc, path, segs, gains, final_master, removals, S.log)   # 9:16 for vertical shows
        except Exception as e:                        # the episode is already delivered; don't lose it to the trailer
            S.log(f"trailer: skipped ({str(e).splitlines()[0][:160]})"); t = []
        if t:
            out["trailers"] = [str(x) for x in t]; S.output("trailers", out["trailers"])
    clips = []; picked = getattr(proj, "card_clips", None)     # moments chosen by hand (title-card style): only those
    if want("shorts") and picked:
        from . import cardclips
        S.stage("shorts")
        sample = getattr(proj, "card_sample", False)           # a test look: listed with the previews, the finished set stays in place
        key = "trailer_previews" if sample else "shorts"
        clips = cardclips.build(proj, sy, fc, segs, gains, final_master, picked, S.log,
                                on_clip=lambda done: S.output(key, [c["file"] for c in done]))
        if not clips:
            raise RuntimeError("none of the picked clips could be made")
        out[key] = [c["file"] for c in clips]; S.output(key, out[key])
        if sample:
            clips = []
    elif want("shorts") and proj.outputs.shorts:
        S.stage("shorts")
        try:
            clips = shorts.build(proj, sy, fc, path, segs, gains, final_master, removals, S.log,
                                 on_clip=lambda done: S.output("shorts", [c["file"] for c in done]),
                                 on_plan=lambda pl: (S.output("stills", pl[1]), S.output("clip_plan", str(pl[0]))))   # each clip delivered as it's made
        except Exception as e:
            S.log(f"shorts: skipped ({str(e).splitlines()[0][:160]})"); clips = []
        out["shorts"] = [c["file"] for c in clips]; S.output("shorts", out["shorts"])
    viral = []
    if want("shorts") and proj.outputs.viral and not picked:           # extra clips built around proven viral hook formats
        try:
            viral = shorts.build(proj, sy, fc, path, segs, gains, final_master, removals, S.log, viral=True,
                                 avoid_extra=[(c["start"], c["end"]) for c in clips],
                                 on_clip=lambda done: S.output("viral", [c["file"] for c in done]),
                                 on_plan=lambda pl: (S.output("stills", pl[1]), S.output("clip_plan", str(pl[0]))))
        except Exception as e:
            S.log(f"viral clips: skipped ({str(e).splitlines()[0][:160]})"); viral = []
        if viral:
            out["viral"] = [c["file"] for c in viral]; S.output("viral", out["viral"])
            caps = (llm.post_captions(proj, viral) if proj.outputs.post_captions else None) or [f"{c['headline']}\n\nWatch the full conversation: [link]" for c in viral]
            mf = proj.out_dir / "viral" / "Viral_Clips.json"          # hook format, hook, why and caption per clip, for the app
            mf.write_text(json.dumps([{"n": c["n"], "file": Path(c["file"]).name, "format": c["format"], "hook": c["headline"],
                                       "why": c["why"], "seconds": c["seconds"], "caption": cap, "score": c.get("score"),
                                       "reasons": {"hook": c.get("hook", ""), "emotion": c.get("emotion", ""), "quote": c.get("quote", "")}}
                                      for c, cap in zip(viral, caps)], indent=1))
            out["viral_meta"] = str(mf); S.output("viral_meta", str(mf))
    if want("post_captions") and proj.outputs.post_captions and clips:
        S.stage("post_captions")
        caps = llm.post_captions(proj, clips) or [f"{c['headline']}\n\nWatch the full conversation: [link]" for c in clips]
        f = proj.out_dir / "shorts" / "Post_Captions.txt"
        f.write_text("\n\n".join(f"--- SHORT {c['n']}: {c['headline']} ---\n{cap}" for c, cap in zip(clips, caps)))
        out["post_captions"] = str(f); S.output("post_captions", str(f))
    if clips:                                         # score + reasons per clip, for the app
        sf = proj.out_dir / "shorts" / "Clips.json"
        sf.write_text(json.dumps([{"n": c["n"], "file": Path(c["file"]).name, "headline": c["headline"], "why": c["why"], "seconds": c["seconds"],
                                   "score": c.get("score"), "reasons": {"hook": c.get("hook", ""), "emotion": c.get("emotion", ""), "quote": c.get("quote", "")}}
                                  for c in clips], indent=1))
        out["shorts_meta"] = str(sf); S.output("shorts_meta", str(sf))
    if clips or viral:                                # every clip (and its post captions) in one download
        import zipfile
        z = proj.out_dir / f"{proj.name}_Clips.zip"
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:      # videos don't compress further
            for c in clips:
                zf.write(c["file"], Path(c["file"]).name)
            for c in viral:
                zf.write(c["file"], f"Viral/{Path(c['file']).name}")
            if out.get("viral_meta"):
                zf.write(out["viral_meta"], "Viral/Viral_Clips.json")
            if out.get("post_captions"):
                zf.write(out["post_captions"], Path(out["post_captions"]).name)
        out["clips_zip"] = str(z); S.output("clips_zip", str(z))
    S.d.update(stage="done", progress=1.0); S.save()
    (proj.out_dir / "manifest.json").write_text(json.dumps(out, indent=1))
    return out
