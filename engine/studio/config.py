"""Project configuration (YAML) for one episode.

A project describes the people on camera, the cameras (which one carries the
master audio, who appears left-to-right in each, who faces each camera), the
edit rules (allowed angles, removals) and which deliverables to produce.
See examples/episode.yaml for a complete, commented example.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Person:
    id: str
    name: str
    role: str = "guest"          # "host" or "guest"
    title: str = ""              # lower-third line under the name (e.g. "Captain, The Salvation Army")


@dataclass
class Camera:
    id: str
    files: list[str]                       # one recording, possibly split into chunks (in order)
    master_audio: bool = False             # this camera's audio is the episode soundtrack
    order: list[str] = field(default_factory=list)    # person ids as they appear left -> right
    frontal: list[str] = field(default_factory=list)  # person ids facing this camera (usable for singles / lip activity)


@dataclass
class AudioTrack:
    """An audio-only recording (recorder, mixer, lav mic). Synced to the master camera by its sound."""
    id: str
    files: list[str]                       # one recording, possibly split into chunks (in order)
    person: str | None = None              # whose mic it is (person id), or None for a full mix / room recording


@dataclass
class Brand:
    show_name: str = "My Show"
    show_subtitle: str = ""
    episode_label: str = ""
    guest_line: str = ""                   # e.g. "Al & Shay Finley"
    guest_subline: str = ""                # e.g. "Parents of AJ Finley"
    accent: str = "#6EC1FF"
    alert: str = "#FF4D4D"
    secondary: str = ""                    # reel / carousel palette (empty = derived from accent)
    ink: str = ""
    paper: str = ""
    highlight: str = ""
    fonts: dict = field(default_factory=dict)


@dataclass
class Removal:
    start: float | None = None             # master-audio seconds
    end: float | None = None
    phrase_start: str | None = None        # or: cut from the first word of this phrase...
    phrase_end: str | None = None          # ...through the last word of this phrase
    note: str = ""


@dataclass
class EditRules:
    # Allowed shot types. Grammar:
    #   "<cam>:wide"                 full frame of a camera
    #   "<cam>:single:<person>"      tight shot of one person (only other heads fully excluded)
    #   "<cam>:two:<p1>+<p2>"        two adjacent people, both heads fully in frame
    angles: list[str] = field(default_factory=list)
    min_shot: float = 2.2
    max_shot: float = 12.0
    removals: list[Removal] = field(default_factory=list)
    cameras: list[dict] = field(default_factory=list)   # [{start, end (master s), cam}]: the user picked which camera to show


@dataclass
class AudioRules:
    mix: str = "auto"                      # "auto": use each camera's mic for the person it sits closest to; "master": master camera only
    main: str = ""                         # id of the one recording/camera to use as THE soundtrack ("" = automatic).
                                           # A separate recording also sets the episode's span: it starts and ends with it.
    level_guests: bool = True              # raise quieter speakers to match the host
    loudness_lufs: float = -16.0           # podcast standard (-14 for social)
    true_peak: float = -1.5


@dataclass
class Outputs:
    full_episode: bool = True
    look: str = "cinematic"                # color: original (untouched) | natural (cameras matched) | a look in luts.LOOKS
    look_strength: float = 1.0             # how strongly the look is applied, 0..1
    resolution: int = 1080                 # full episode + parts: 1080 or 2160 (4K, only when every camera shot 4K)
    parts_max_seconds: float = 300.0       # 0 disables; parts cut on camera changes, PCM audio, sample exact
    camera_offsets: dict = field(default_factory=dict)
    trailer_exclude: list = field(default_factory=list)   # phrases: trailer lines containing them are left out
    trailer_words: list = field(default_factory=list)    # caption rewrites: {"match": "HARD", "lead": ..., "big": ..., "serif": ...}
    away_cam: str = ""                     # camera to show while the host is out of every other shot
    trailer_new_opening: float = 0           # seconds: re-pick the trailer's opening lines (the rest stays)
    trailer_extend: list = field(default_factory=list)   # phrases: those lines run on to the end of their sentence
    trailer_cut: list = field(default_factory=list)      # [{"said", "near"}]: drop the one line with those words near that second
    trailer_trim: list = field(default_factory=list)     # phrases: a line ends just before them
    trailer_all_words: bool = False         # every spoken word on screen in the trailer (9:16)
    trailer_music_level: float = 1.0       # trailer music loudness under the voices (0.6 = quieter)
    trailer_add: list = field(default_factory=list)      # [{"said": words, "at": line index or -1 for last}]: add a moment
    trailer_restore: str = ""              # job id of an approved trailer: re-use its exact lines (when the picks were lost)
    trailer_notes: str = ""                # producer's notes for picking the trailer lines (e.g. who to include, length)   # {camera: sync offset in seconds} set by hand (silent cameras)
    trailer: bool = True
    trailer_music: bool = True
    shorts: int = 10
    shorts_max_seconds: float = 85.0
    transcript: bool = True
    srt: bool = True
    post_captions: bool = True
    youtube: bool = True
    content_pack: bool = True              # Instagram carousel + newsletter / blog post from the episode
    thumbnails: bool = True                # YouTube thumbnails (guest cut-out + headline)
    skip_clips: list = field(default_factory=list)   # [{start, end}] clips the user turned down at the framing check
    trailer_styles: list = field(default_factory=lambda: [{"style": "cinematic"}])   # [{style, captions}] see trailer.STYLES
    promo_tagline: str = ""                # trailer end card, e.g. "NEW EPISODES SUNDAYS 7PM"
    caption_style: str = "pop"             # clip captions: pop | karaoke | bold | boxed | minimal | word
    viral: int = 5                         # extra clips built around proven viral hook formats (0 = none)                   # YouTube title + description with chapters
    lower_thirds: dict = field(default_factory=dict)   # {on, name_color, accent, sub_color, box, box_opacity, position}


@dataclass
class Project:
    name: str
    work_dir: Path
    out_dir: Path
    people: list[Person]
    cameras: list[Camera]
    audio_tracks: list[AudioTrack] = field(default_factory=list)
    brand: Brand = field(default_factory=Brand)
    edit: EditRules = field(default_factory=EditRules)
    audio: AudioRules = field(default_factory=AudioRules)
    outputs: Outputs = field(default_factory=Outputs)
    limit: tuple[float, float] | None = None   # process only this master-time window (previews)
    whisper_model: str = "medium.en"
    llm_model: str = "claude-opus-5-5"

    # ---- helpers
    @property
    def out_size(self) -> tuple[int, int]:
        """Full-episode frame size. 4K only if every camera recorded at least 4K; never upscale a whole frame.
        Vertical (9:16) when every camera filmed vertically, so a phone show keeps the shape it was filmed in."""
        from . import media
        info = [media.probe(c.files[0]) for c in self.cameras if c.files]
        tall = bool(info) and all(i["height"] > i["width"] for i in info)
        big = int(self.outputs.resolution) >= 2160 and all(min(i["width"], i["height"]) >= 2160 for i in info)
        if tall:
            return (2160, 3840) if big else (1080, 1920)
        return (3840, 2160) if big else (1920, 1080)

    @property
    def master(self) -> Camera:
        return next(c for c in self.cameras if c.master_audio)

    def person(self, pid: str) -> Person:
        return next(p for p in self.people if p.id == pid)

    @property
    def host_ids(self) -> list[str]:
        return [p.id for p in self.people if p.role == "host"]

    def cam(self, cid: str) -> Camera:
        return next(c for c in self.cameras if c.id == cid)

    def default_angles(self) -> list[str]:
        """Every camera's wide + a single of each frontal person + adjacent two-shots."""
        out = []
        for c in self.cameras:
            out.append(f"{c.id}:wide")
            for p in c.frontal:
                out.append(f"{c.id}:single:{p}")
            fr = [p for p in c.order if p in c.frontal]
            for a, b in zip(fr, fr[1:]):
                out.append(f"{c.id}:two:{a}+{b}")
        return out


def _resolve(base: Path, p: str) -> str:
    if "://" in p:                                   # remote source (camera check reads one frame over HTTP)
        return p
    q = Path(os.path.expanduser(p))
    return str(q if q.is_absolute() else (base / q).resolve())


def load(path: str | Path) -> Project:
    path = Path(path)
    d = yaml.safe_load(path.read_text())
    base = path.parent
    people = [Person(**p) for p in d["people"]]
    cams = []
    for c in d["cameras"]:
        c = dict(c)
        c["files"] = [_resolve(base, f) for f in c["files"]]
        cams.append(Camera(**c))
    for c in cams:                                   # nobody marked as facing this camera: assume everyone it sees
        if not c.frontal and c.order:
            c.frontal = list(c.order)
    if sum(c.master_audio for c in cams) != 1:
        raise ValueError("exactly one camera must have master_audio: true")
    ids = {p.id for p in people}
    for c in cams:
        bad = (set(c.order) | set(c.frontal)) - ids
        if bad:
            raise ValueError(f"camera {c.id} references unknown people: {sorted(bad)}")
    tracks = []
    for t in d.get("audio_tracks") or []:
        t = dict(t); t["files"] = [_resolve(base, f) for f in t["files"]]
        if t.get("person") and t["person"] not in ids:
            raise ValueError(f"audio track {t['id']} is for unknown person {t['person']}")
        tracks.append(AudioTrack(**t))
    edit = d.get("edit", {}) or {}
    rem = [Removal(**r) for r in edit.pop("removals", []) or []]
    proj = Project(
        name=d.get("name", path.stem),
        work_dir=Path(_resolve(base, d.get("work_dir", f"work/{path.stem}"))),
        out_dir=Path(_resolve(base, d.get("out_dir", f"out/{path.stem}"))),
        people=people,
        cameras=cams,
        audio_tracks=tracks,
        brand=Brand(**(d.get("brand") or {})),
        edit=EditRules(removals=rem, **edit),
        audio=AudioRules(**(d.get("audio") or {})),
        outputs=Outputs(**(d.get("outputs") or {})),
        limit=tuple(d["limit"]) if d.get("limit") else None,
        whisper_model=d.get("whisper_model", "medium.en"),
        llm_model=d.get("llm_model", "claude-opus-5-5"),
    )
    if not proj.edit.angles:
        proj.edit.angles = proj.default_angles()
    proj.work_dir.mkdir(parents=True, exist_ok=True)
    proj.out_dir.mkdir(parents=True, exist_ok=True)
    return proj
