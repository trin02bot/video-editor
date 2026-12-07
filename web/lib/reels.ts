"use client";
import { supabase } from "./supabase";
import { uploadResumable } from "./upload";

/** Reels Studio: what a reel can be set to. Mirrors engine/studio/reels.py + reel_templates.py. */
export const TEMPLATES = [
  { id: "headline", name: "Headline", blurb: "Brand band, two-line headline" },
  { id: "billboard", name: "Billboard", blurb: "One giant word behind them" },
  { id: "notebook", name: "Notebook", blurb: "Polaroid on grid paper" },
  { id: "studio", name: "Studio", blurb: "Glass lower third, gradient tag" },
  { id: "editorial", name: "Editorial", blurb: "Magazine cover, pull quote" },
  { id: "mono", name: "Mono", blurb: "Black & white, one word in color" },
  { id: "marker", name: "Marker", blurb: "Marker words, scribbles, arrow" },
  { id: "broadcast", name: "Broadcast", blurb: "TV bug, name bar, ticker" },
  { id: "spotlight", name: "Spotlight", blurb: "Sticker cut-out, word behind" },
] as const;
export type TemplateId = (typeof TEMPLATES)[number]["id"];

/** The wording fields each opening shows, and their labels. */
export const FIELDS: Record<string, Record<string, string>> = {
  headline: { kicker: "Label", line1: "Line 1", line2: "Line 2 (brand color)" },
  billboard: { big_word: "Big word", sub: "Line under it" },
  notebook: { line1: "Small title", line2: "Big title", kicker: "Note on the photo", sub: "Bottom note" },
  studio: { kicker: "Tag", line1: "Title", line2: "Title (cont.)" },
  editorial: { kicker: "Issue line", line1: "Title", line2: "Title (cont.)", sub: "Pull quote" },
  mono: { line1: "Top word", line2: "Bottom word (brand color)" },
  marker: { line1: "Small words", line2: "Big words" },
  broadcast: { kicker: "Show bug", line1: "Name", line2: "Title / role", sub: "Ticker" },
  spotlight: { line1: "Outline word", line2: "Filled word" },
};

/** Every automatic edit: on by default, each can be switched off. Zoom sounds are the one thing off by default. */
export const SETTINGS = [
  { id: "trim", label: "Cut pauses, “um”s and repeated words", on: true },
  { id: "zoom", label: "Punch-in zooms", on: true },
  { id: "opening", label: "Template opening", on: true },
  { id: "captions", label: "Word-by-word captions", on: true },
  { id: "emphasis", label: "Key words pop", on: true },
  { id: "music", label: "Music, quieter while they talk", on: true },
  { id: "end_card", label: "Brand end card", on: true },
  { id: "sfx", label: "Zoom sound effects", on: false },
] as const;

export type Line = { s: number; e: number; text: string; check?: string[] };
export type Opening = Partial<Record<"kicker" | "line1" | "line2" | "big_word" | "sub", string>>;
export type CaptionStyle = "editorial" | "editorial_bold" | "pop" | "clean";
/** Reel looks. Editorial (the default) designs the whole reel: two-size kinetic type and changing layouts. */
export const STYLES: { id: CaptionStyle; name: string; blurb: string }[] = [
  { id: "editorial", name: "Editorial", blurb: "Small lead-in words, big serif payoff, card and full-screen layouts" },
  { id: "editorial_bold", name: "Editorial bold", blurb: "Same design with a bold sans payoff" },
  { id: "pop", name: "Bold pop", blurb: "Word-by-word captions plus a template opening" },
  { id: "clean", name: "Clean", blurb: "Two-line captions plus a template opening" },
];
export const isEditorial = (r: { caption_style?: string }) => !r.caption_style || r.caption_style.startsWith("editorial");
export type Reel = {
  template?: TemplateId; opening?: Opening; opening_seconds?: number; caption_style?: CaptionStyle;
  settings?: Record<string, boolean>; captions?: Line[] | null;
  auto?: { lines?: Line[]; opening?: Opening; post_caption?: string; seconds?: number; cut_seconds?: number };
  rendered?: string;   // snapshot of the choices last sent to render (to show "changes not rendered yet")
};

export const setting = (r: Reel, id: string) => r.settings?.[id] ?? SETTINGS.find((s) => s.id === id)?.on ?? true;

/** The part of a reel that changes the video (what a render is made from). */
export function choices(r: Reel): string {
  return JSON.stringify({ t: r.template ?? "headline", o: r.opening ?? {}, os: r.opening_seconds ?? 4, cs: r.caption_style ?? "editorial",
    s: r.settings ?? {}, c: r.captions ?? null });
}

const safe = (s: string) => s.replace(/[^A-Za-z0-9._-]+/g, "_").slice(-80);

/** One phone video -> a reel project, uploaded and queued for its first edit. */
export async function createReel(org: string, uid: string, file: File, kitId: string | null, style: CaptionStyle, template: TemplateId,
  onProgress: (pct: number) => void): Promise<string> {
  const name = file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim() || "Reel";
  const reel: Reel = { caption_style: style, template };
  const { data: p, error } = await supabase.from("projects").insert({
    org_id: org, brand_kit_id: kitId, name, kind: "reel", reel, status: "uploading", created_by: uid, outputs: {},
  }).select().single();
  if (error) throw error;
  const { data: cam, error: ce } = await supabase.from("cameras").insert({ project_id: p.id, label: "A", master_audio: true, kind: "video" }).select().single();
  if (ce) throw ce;
  const path = `${org}/${p.id}/A/0_${safe(file.name)}`;
  const { data: fr, error: fe } = await supabase.from("files").insert({ camera_id: cam.id, storage_path: path, original_name: file.name, bytes: file.size, position: 0 }).select().single();
  if (fe) throw fe;
  await uploadResumable("footage", path, file, onProgress);
  await supabase.from("files").update({ uploaded: true }).eq("id", fr.id);
  await supabase.from("projects").update({ status: "processing", reel: { ...reel, rendered: choices(reel) } }).eq("id", p.id);
  const { error: je } = await supabase.from("jobs").insert({ project_id: p.id, kind: "reel", params: {} });
  if (je) throw je;
  return p.id;
}
