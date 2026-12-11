import type { Camera, Job, Person, Project } from "./types";

/** A job error a client can understand (the raw text stays in the admin-only technical log). */
export function friendlyError(job: Job | null | undefined): string | null {
  const e = (job?.error ?? "").trim();
  if (!e || e.startsWith("Skipped:")) return null;
  if (/Too many users have viewed or downloaded this file/i.test(e))
    return "Google Drive is blocking downloads of one of your files for now (it limits how often a shared file can be downloaded).";
  if (e.startsWith("Footage link problem:")) return e.replace("Footage link problem:", "We couldn't download the footage from your link:").trim();
  if (/raw footage .* was deleted/i.test(e)) return e;
  if (/PLAN_LIMIT/.test(e)) return "You've used all of this month's episodes. Upgrade your plan on Account & billing to edit more.";
  if (/Preview (start|window)/i.test(e)) return e.split("\n")[0];
  if (/phrase not found/i.test(e)) {
    const q = e.match(/phrase not found[^:]*: ?'?"?([^'"\n]+)/i)?.[1];
    return `A cut you typed couldn't be found in what was said${q ? ` (“${q}”)` : ""}. Check the words in your cuts and try again.`;
  }
  const cam = e.match(/footage\/([A-Za-z0-9]+)\//)?.[1] ?? e.match(/camera ([A-Z][0-9]?)\b/)?.[1];
  if (cam) return `Something went wrong reading ${/^R\d/.test(cam) ? "audio recording" : "Camera"} ${cam}'s file. Check that it plays on your computer, then try again. If it keeps happening, upload that file again.`;
  if (/no such file|invalid data|moov atom|could not find codec/i.test(e)) return "One of the footage files couldn't be read. Check each file plays, then try again.";
  return "Something went wrong while editing this episode. Try again; if it happens twice, we'll take a look.";
}

export type Fix = { text: string; sub?: string; label: string; action: "retry" | "resync" | "mainaudio" | "faces" | "uploads" };
/** A failed job in plain English, with the one action most likely to fix it. */
export function errorFix(job: Job): Fix {
  const e = (job.error ?? "").trim(), stage = job.stage ?? "";
  const plain = friendlyError(job) ?? "Something went wrong while editing this episode.";
  const generic = /^Something went wrong while editing/.test(plain);
  if (/Too many users have viewed or downloaded this file/i.test(e))
    return { text: plain, sub: "Replace it with a Dropbox link, a Drive \"Make a copy\" link, or upload the file. The rest of the project stays as it is.", label: "Replace the file", action: "uploads" };
  if (/Footage link problem|raw footage .* was deleted|PLAN_LIMIT|Preview (start|window)|phrase not found/i.test(e)) return { text: plain, label: "Try again", action: "retry" };
  if (/couldn't be read|reading (audio recording|Camera)/.test(plain)) return { text: plain, label: "Replace the file", action: "uploads" };
  if (!generic) return { text: plain, label: "Try again", action: "retry" };
  if (stage === "sync") return { text: "We couldn't line up the cameras and the sound.", sub: "This usually happens when a recording starts much later than the others or has long silence. Re-syncing tries again from scratch.", label: "Re-sync audio", action: "resync" };
  if (stage === "audio") return { text: "Cleaning up the sound didn't work.", sub: "Picking a different main mic (the one that heard everyone clearly) usually fixes it.", label: "Pick a different main mic", action: "mainaudio" };
  if (stage === "faces" || stage === "speakers") return { text: "We couldn't tell who was talking.", sub: "Check that each face is matched to the right person, then run the edit again.", label: "Check faces", action: "faces" };
  if (/out of memory|killed|timed? ?out|Timeout|SIGKILL|exit code -9/i.test(e)) return { text: "The edit machine stopped before it finished.", sub: "Everything already made is kept, so trying again picks up where it stopped.", label: "Try again", action: "retry" };
  if (["episode", "parts", "trailer", "shorts", "post_captions", "color"].includes(stage)) return { text: "Rendering stopped partway.", sub: "Finished pieces are kept, so trying again continues from where it stopped.", label: "Try again", action: "retry" };
  return { text: plain, sub: "Trying again fixes most hiccups. If it fails twice, we'll take a look.", label: "Try again", action: "retry" };
}

/** Everything that changes the edit, so we can tell when the video is out of date. */
export function settingsSnapshot(p: Project, cams: Camera[], people: Person[]) {
  const o = { ...(p.outputs ?? {}) } as Record<string, unknown>;
  delete o.editor_splits;                                    // cut points are a working aid, not part of the video
  return JSON.stringify({
    o, angles: [...(p.angles ?? [])].sort(), removals: p.removals ?? [],
    cams: cams.map((c) => [c.label, c.person_order, [...c.frontal].sort()]).sort(),
    people: people.map((x) => [x.slug, x.name, x.title ?? ""]).sort(),
  });
}

/** The settings the latest full edit was made with (null if it predates tracking). */
export function lastEditSnapshot(jobs: Job[]): string | null | undefined {
  const j = jobs.find((x) => { const only = (x.params as Record<string, unknown>)?.only as string[] | undefined;
    return (x.kind === "full" || x.kind === "redo") && x.status !== "failed" && (!only || only.includes("episode")); });
  if (!j) return undefined;                                   // never edited
  return ((j.params as Record<string, unknown>)?.settings as string | undefined) ?? null;
}
