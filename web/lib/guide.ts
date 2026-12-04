import type { Camera, Job, Person, Project } from "./types";

/** A job error a client can understand (the raw text stays in the admin-only technical log). */
export function friendlyError(job: Job | null | undefined): string | null {
  const e = (job?.error ?? "").trim();
  if (!e || e.startsWith("Skipped:")) return null;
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

/** Everything that changes the edit, so we can tell when the video is out of date. */
export function settingsSnapshot(p: Project, cams: Camera[], people: Person[]) {
  const o = { ...(p.outputs ?? {}) } as Record<string, unknown>;
  return JSON.stringify({
    o, angles: [...(p.angles ?? [])].sort(), removals: p.removals ?? [],
    cams: cams.map((c) => [c.label, c.person_order, [...c.frontal].sort()]).sort(),
    people: people.map((x) => [x.slug, x.name, x.title ?? ""]).sort(),
  });
}

/** The settings the latest full edit was made with (null if it predates tracking). */
export function lastEditSnapshot(jobs: Job[]): string | null | undefined {
  const j = jobs.find((x) => (x.kind === "full" || x.kind === "redo") && x.status !== "failed" && !(x.params as Record<string, unknown>)?.only);
  if (!j) return undefined;                                   // never edited
  return ((j.params as Record<string, unknown>)?.settings as string | undefined) ?? null;
}
