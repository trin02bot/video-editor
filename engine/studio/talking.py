"""Who is really talking, for clips that follow the speaker.

The speaker names depend on each camera's left-to-right order being entered correctly. Here nobody has to be named:
every face on the close camera is followed by its own lips, matched to the same face on the main camera (their mouths
move together), and whoever is left over on the main camera is the person the close camera doesn't see. Voices are
then learned from those lips, so the right face is picked even when someone turns away.
"""
from __future__ import annotations

from itertools import permutations

import numpy as np

from . import speakers
from .faces import RATE, activity


def _z(x):
    ok = ~np.isnan(x)
    return np.nan_to_num((x - np.nanmean(x)) / (np.nanstd(x) + 1e-9)) if ok.sum() > 50 else np.zeros_like(x)


def seats(proj, fc, cam: str, log=print) -> list[dict[str, str]]:
    """One entry per real person: {camera id: that camera's name for them}. People on `cam` first, left to right."""
    near, far = proj.cam(cam).order, proj.master.order
    if cam == proj.master.id:
        return [{cam: p} for p in near]
    A = {p: _z(activity(fc[proj.master.id][f"mouth_{p}"])) for p in far}; B = {p: _z(activity(fc[cam][f"mouth_{p}"])) for p in near}
    r = {(p, q): float(np.mean(B[p] * A[q])) for p in near for q in far}
    for p in near:
        log(f"talking: {cam}/{p} lips vs main camera: " + ", ".join(f"{q} {r[p, q]:+.2f}" for q in far))
    best = max(permutations(far, len(near)), key=lambda c: sum(r[p, q] for p, q in zip(near, c))) if len(far) >= len(near) else ()
    out = [{cam: p, **({proj.master.id: best[i]} if best else {})} for i, p in enumerate(near)]
    return out + [{proj.master.id: q} for q in far if q not in best]


def run(proj, fc, segs, sync, cam: str, log=print) -> tuple[np.ndarray, list[dict[str, str]]]:
    """(10 Hz path of person numbers, the people)."""
    who = seats(proj, fc, cam, log)[:len(proj.people)]
    N = int(sync["master"]["duration"] * RATE) + 1; V = np.full((N, len(proj.people)), np.nan)
    for i, s in enumerate(who):
        acts = []
        for c, p in s.items():
            a = np.full(N, np.nan); x = activity(fc[c][f"mouth_{p}"])[:N]; a[:len(x)] = x; acts.append(a)
        m = np.vstack(acts); ok = ~np.isnan(m)
        V[:, i] = np.where(ok.any(0), np.where(ok, m, 0).sum(0) / np.maximum(ok.sum(0), 1), np.nan)
    f = proj.work_dir / f"talking_{cam}.npy"; f.unlink(missing_ok=True)
    return speakers.run(proj, fc, segs, sync, log, lips=V, name=f.name), who
