/** What a client can ask EpisodeOS to make, and how each choice maps onto the engine's output settings
 *  (engine/studio/config.py Outputs). Everything is on by default; the client switches off what they don't want. */

export type MakeId = "episode" | "parts" | "trailer" | "clips" | "captions" | "thumbnails" | "pack" | "reels";

export const MAKES: { id: MakeId; name: string; desc: string; icon: string; needsCameras: boolean }[] = [
  { id: "episode", name: "Full episode", desc: "Multicam edit: cameras and sound synced, best angle on whoever's talking, color, name tags.", icon: "film", needsCameras: true },
  { id: "trailer", name: "Trailer", desc: "A short promo of the best moments, with music and your brand.", icon: "play", needsCameras: true },
  { id: "clips", name: "Clips & shorts", desc: "Vertical clips of the strongest moments, with captions, ready for Reels, TikTok and Shorts.", icon: "scissors", needsCameras: true },
  { id: "parts", name: "TV parts", desc: "The episode split into segments for broadcast or long uploads.", icon: "split", needsCameras: true },
  { id: "captions", name: "Captions & transcript", desc: "Transcript, YouTube captions, title, description and post captions.", icon: "text", needsCameras: true },
  { id: "thumbnails", name: "Thumbnails", desc: "YouTube thumbnails with your guest and a headline.", icon: "camera", needsCameras: true },
  { id: "pack", name: "Content pack", desc: "An Instagram carousel and a newsletter or blog post written from the episode.", icon: "grid", needsCameras: true },
  { id: "reels", name: "Edit my phone reels", desc: "Upload reels you recorded yourself. Get them back edited, with captions in your brand.", icon: "spark", needsCameras: false },
];

export const DEFAULT_MAKE: MakeId[] = ["episode", "trailer", "clips", "parts", "captions", "thumbnails", "pack"];

export function parseMake(q: string | null | undefined): MakeId[] | null {
  if (!q) return null;
  const ids = q.split(",").filter((x): x is MakeId => MAKES.some((m) => m.id === x));
  return ids.length ? ids : null;
}

/** Output settings for a project made from these choices. */
export function outputsFor(make: MakeId[]): Record<string, unknown> {
  const on = (id: MakeId) => make.includes(id);
  return {
    full_episode: on("episode") || on("parts") || on("thumbnails"),
    parts_max_seconds: on("parts") ? 300 : 0,
    trailer: on("trailer"),
    shorts: on("clips") ? 10 : 0,
    viral: on("clips") ? 5 : 0,
    transcript: on("captions"), srt: on("captions"), youtube: on("captions"), post_captions: on("captions") || on("clips"),
    thumbnails: on("thumbnails"),
    content_pack: on("pack"),
  };
}

export const makeSummary = (make: MakeId[]) => MAKES.filter((m) => make.includes(m.id)).map((m) => m.name);

/** The choices a project's current output settings amount to (missing keys = the engine's defaults, all on). */
export function makeFrom(o: Record<string, unknown> | null | undefined): MakeId[] {
  const v = (k: string, d: unknown) => (o && k in o ? o[k] : d);
  const ids: MakeId[] = [];
  if (v("full_episode", true) !== false) ids.push("episode");
  if (v("trailer", true) !== false) ids.push("trailer");
  if (Number(v("shorts", 10)) > 0) ids.push("clips");
  if (Number(v("parts_max_seconds", 300)) > 0 && v("full_episode", true) !== false) ids.push("parts");
  if (v("srt", true) !== false || v("transcript", true) !== false) ids.push("captions");
  if (v("thumbnails", true) !== false) ids.push("thumbnails");
  if (v("content_pack", true) !== false) ids.push("pack");
  return ids;
}
