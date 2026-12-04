import type { Job } from "./types";

/** One visual status per project stage: Uploading, Setup, Syncing, Analyzing, Editing, Rendering, Ready, Error. */
const STAGE_LABEL: Record<string, string> = {
  download: "Downloading footage",
  sync: "Syncing", transcribe: "Transcribing", faces: "Tracking faces", speakers: "Finding speakers", edit: "Editing",
  color: "Color matching", audio: "Mixing audio", episode: "Rendering", parts: "Rendering", transcript: "Captions",
  trailer: "Building trailer", shorts: "Cutting shorts", post_captions: "Writing captions",
};
export function projectStatus(status: string, job?: Job | null): { label: string; cls: string } {
  if (job && (job.status === "queued" || job.status === "running")) {
    if (job.stage === "download") return { label: "Downloading footage", cls: "processing" };
    if (job.kind === "inspect") return { label: "Detecting faces", cls: "processing" };
    if (job.status === "queued") return { label: "Queued", cls: "processing" };
    return { label: STAGE_LABEL[job.stage ?? ""] ?? "Editing", cls: "processing" };
  }
  if (job?.status === "failed" || status === "failed") return { label: "Error", cls: "error" };
  switch (status) {
    case "uploading": return { label: "Uploading", cls: "uploading" };
    case "processing": return { label: "Editing", cls: "processing" };
    case "review": case "done": return { label: "Ready", cls: "ready" };
    default: return { label: "Setup", cls: "idle" };
  }
}
export { STAGE_LABEL };
export const gb = (b: number) => (b / 1e9 >= 10 ? (b / 1e9).toFixed(0) : (b / 1e9).toFixed(1)) + " GB";

/** Shared Google Drive / Dropbox links, one per line. Returns [valid links, invalid lines]. */
export function parseLinks(text: string): [string[], string[]] {
  const ok: string[] = [], bad: string[] = [];
  for (const raw of text.split(/\s+/).map((x) => x.trim()).filter(Boolean)) {
    try {
      const h = new URL(raw).hostname.toLowerCase();
      (/(^|\.)drive\.google\.com$|(^|\.)docs\.google\.com$|(^|\.)dropbox\.com$|(^|\.)dropboxusercontent\.com$/.test(h) ? ok : bad).push(raw);
    } catch { bad.push(raw); }
  }
  return [ok, bad];
}

/** The one status a client sees for an episode (pill: dot + word). */
export function episodeStatus(p: { status: string; review_status?: string | null }, job?: Job | null, hasEpisode = false): { label: string; cls: string } {
  if (job && (job.status === "queued" || job.status === "running")) {
    if (job.stage === "download") return { label: "Uploading", cls: "uploading" };
    if (job.kind === "inspect") return { label: "Checking cameras", cls: "editing" };
    const pct = Math.round((job.progress ?? 0) * 100);
    return { label: job.status === "queued" ? "Editing · starting" : `Editing ${pct}%`, cls: "editing" };
  }
  if (job?.status === "failed" && !(job.error ?? "").startsWith("Skipped:")) return { label: "Error", cls: "error" };
  if (p.review_status === "approved") return { label: "Approved", cls: "approved" };
  if (p.review_status === "changes") return { label: "Changes requested", cls: "changes" };
  if (hasEpisode) return { label: "Ready for review", cls: "review" };
  if (p.status === "uploading") return { label: "Uploading", cls: "uploading" };
  return { label: "Setup needed", cls: "setup" };
}
/** Plain-words name of the step an edit is on. */
export const stepName = (job?: Job | null) => (job ? STAGE_LABEL[job.stage ?? ""] ?? "Starting" : "");
export const clock = (s: number) => { s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`; };
