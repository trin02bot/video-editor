"use client";
import { here, abs } from "@/lib/base";
import Link from "next/link";
import { APP_NAME } from "@/lib/brand";
import { useEffect, useMemo, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import type { Camera, Deliverable, Job, Person, Project, Removal } from "@/lib/types";
import Icon from "@/components/Icon";
import LazyVideo from "@/components/LazyVideo";
import DownloadAll from "@/components/DownloadAll";
import Processing from "@/components/Processing";
import CaptionStyles from "@/components/CaptionStyles";
import { PostsList, PublishDialog } from "@/components/Publishing";
import { FramingCheck, Score, type PlanItem, type Reasons } from "@/components/ClipExtras";
import { projectStatus, episodeStatus, clock } from "@/lib/status";
import { errorFix, friendlyError, lastEditSnapshot, settingsSnapshot } from "@/lib/guide";
import { loadAccount, type Account } from "@/lib/account";
import { uploadResumable } from "@/lib/upload";

type FileRow = { id: string; camera_id: string; storage_path: string | null; original_name: string; bytes: number | null; uploaded: boolean; source_url: string | null };
import { CaptionsView, CopyButton, TranscriptView, parsePostCaptions } from "@/components/TextOutputs";
import type { Tag } from "@/components/VideoEditor";
import LowerThirds, { type LTStyle } from "@/components/LowerThirds";
import LookPicker, { lookLabel } from "@/components/LookPicker";
import SyncReport from "@/components/SyncReport";
import MakePicker from "@/components/MakePicker";
import NextReels from "@/components/NextReels";
import FootageEditor from "@/components/FootageEditor";

const KIND_LABEL: Record<string, string> = {
  episode: "Full episode", part: "Full-quality parts", trailer: "Trailer", short: "Shorts",
  transcript: "Transcript", srt: "YouTube captions (.srt)", post_captions: "Post captions", youtube: "YouTube title & description", clips_zip: "All clips (.zip)", rough: "First look (rough cut)", thumbnail: "Thumbnails", clip_still: "Clip framing", clip_plan: "Clip plan", shorts_meta: "Clip details", viral: "Viral clips", viral_meta: "Viral clip details", inspect: "Camera check",
};

export default function ProjectPage({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<Project | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [cams, setCams] = useState<Camera[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmProject, setConfirmProject] = useState(false);
  const [hasWords, setHasWords] = useState(false);
  const [kit, setKit] = useState<{ accent: string; show_name: string; lower_thirds?: LTStyle | null } | null>(null);
  const [cutsDirty, setCutsDirty] = useState(false);
  const [dels, setDels] = useState<Deliverable[]>([]);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState({ start: 10, end: 12 });
  const [saved, setSaved] = useState("");
  const [tab, setTab] = useState<"results" | "setup" | null>(null);
  const [tab2, setTab2] = useState<"clips" | "viral" | "trailer" | "youtube" | "posts" | "settings" | null>(null);
  const [pub, setPub] = useState<{ d: Deliverable; clipTitle: string; caption: string; title?: string } | null>(null);
  const [tl, setTl] = useState<{ keep: [number, number][]; fps: number; shots: [string, number][] } | null>(null);
  const [acct, setAcct] = useState<Account | null>(null);
  const [notice, setNotice] = useState("");
  const [files, setFiles] = useState<FileRow[]>([]);
  const [resumePct, setResumePct] = useState<Record<string, number>>({});
  const cutTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadJobs = async () => {
    const d = await supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }).limit(10);
    setJobs((prev) => {
      const next = d.data ?? [];
      // a job just finished: refresh the rest of the page once (new files, settings the worker wrote)
      if (prev.some((j) => (j.status === "running" || j.status === "queued") && next.find((n) => n.id === j.id && (n.status === "done" || n.status === "failed")))) load();
      return next;
    });
  };
  const loadDels = async () => {
    const e = await supabase.from("deliverables").select("*").eq("project_id", params.id).order("created_at"); setDels(e.data ?? []);
  };
  async function load() {
    const [a, b, c, d, e] = await Promise.all([
      supabase.from("projects").select("*").eq("id", params.id).single(),
      supabase.from("people").select("*").eq("project_id", params.id),
      supabase.from("cameras").select("*").eq("project_id", params.id).order("label"),
      supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }).limit(10),
      supabase.from("deliverables").select("*").eq("project_id", params.id).order("created_at"),
    ]);
    if (a.data?.brand_kit_id) supabase.from("brand_kits").select("accent, show_name, lower_thirds").eq("id", a.data.brand_kit_id).maybeSingle().then(({ data }) => setKit(data));
    const camIds = (c.data ?? []).map((x: Camera) => x.id);
    if (camIds.length) supabase.from("files").select("id, camera_id, storage_path, original_name, bytes, uploaded, source_url").in("camera_id", camIds).then(({ data }) => setFiles((data ?? []) as FileRow[]));
    if (a.data?.kind === "reel") { location.replace( here(`/reels/${a.data.id}`)); return; }      // reels have their own page
    setP(a.data); setPeople(b.data ?? []); setCams(c.data ?? []); setJobs(d.data ?? []); setDels(e.data ?? []);
    const t = await supabase.from("transcripts").select("updated_at, keep, keep_fps, shots").eq("project_id", params.id).maybeSingle();   // no words: they're big
    setHasWords(!!t.data);
    setTl(t.data?.keep ? { keep: t.data.keep as [number, number][], fps: t.data.keep_fps ?? 30, shots: (t.data.shots as [string, number][] | null) ?? [] } : null);
  }
  useEffect(() => {
    if (!uid) return;
    load(); loadAccount().then(setAcct);
    const ch = supabase.channel(`project-${params.id}`)
      .on("postgres_changes", { event: "*", schema: "public", table: "jobs", filter: `project_id=eq.${params.id}` }, loadJobs)
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "deliverables", filter: `project_id=eq.${params.id}` }, loadDels)
      .subscribe();
    return () => { supabase.removeChannel(ch); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uid]);

  // signed links only for the files on screen (newest version of each kind + latest camera check), in 2 requests
  const shown = useMemo(() => {
    const byKind: Record<string, Deliverable[]> = {};
    for (const d of dels) (byKind[d.kind] ||= []).push(d);
    const out: Deliverable[] = [];
    for (const [k, all] of Object.entries(byKind)) {
      if (k === "inspect") {
        const last: Record<string, Deliverable> = {}; for (const d of all) last[d.title] = d; out.push(...Object.values(last));
      } else {
        const job = all[all.length - 1].job_id; out.push(...all.filter((d) => d.job_id === job));
      }
    }
    return out;
  }, [dels]);
  useEffect(() => {
    const missing = shown.filter((d) => urls[d.id] === undefined);
    if (!missing.length) return;
    const b = supabase.storage.from("deliverables"); const paths = missing.map((d) => d.storage_path);
    setUrls((u) => ({ ...u, ...Object.fromEntries(missing.map((d) => [d.id, ""])) }));      // don't sign twice
    Promise.all([b.createSignedUrls(paths, 6 * 3600), b.createSignedUrls(paths, 6 * 3600, { download: true })]).then(([play, save]) => {
      const m: Record<string, string> = {};
      missing.forEach((d, i) => { m[d.id] = play.data?.[i]?.signedUrl ?? ""; m[`dl:${d.id}`] = save.data?.[i]?.signedUrl ?? ""; });
      setUrls((u) => ({ ...u, ...m }));
    });
  }, [shown, urls]);

  // transcript, captions and post captions are shown on the page, not just offered as files
  const [texts, setTexts] = useState<Record<string, string>>({});
  useEffect(() => {
    const want = shown.filter((d) => ["transcript", "srt", "post_captions", "youtube", "viral_meta", "shorts_meta", "clip_plan"].includes(d.kind) && urls[d.id] && texts[d.id] === undefined);
    if (!want.length) return;
    setTexts((t) => ({ ...t, ...Object.fromEntries(want.map((d) => [d.id, ""])) }));
    want.forEach((d) => fetch(urls[d.id]).then((r) => (r.ok ? r.text() : "")).then((s) => setTexts((t) => ({ ...t, [d.id]: s }))).catch(() => {}));
  }, [shown, urls, texts]);

  const angleOptions = useMemo(() => {
    const out: { id: string; label: string }[] = [];
    const nm = (s: string) => people.find((x) => x.slug === s)?.name ?? s;
    for (const c of cams.filter((x) => (x.kind ?? "video") === "video")) {
      out.push({ id: `${c.label}:wide`, label: `Camera ${c.label} – wide (everyone in frame)` });
      for (const s of c.frontal) out.push({ id: `${c.label}:single:${s}`, label: `Camera ${c.label} – close-up of ${nm(s)}` });
      const fr = c.person_order.filter((s) => c.frontal.includes(s));
      for (let i = 0; i + 1 < fr.length; i++) out.push({ id: `${c.label}:two:${fr[i]}+${fr[i + 1]}`, label: `Camera ${c.label} – two-shot of ${nm(fr[i])} & ${nm(fr[i + 1])}` });
    }
    return out;
  }, [cams, people]);

  if (!p) return <p className="muted">Loading…</p>;
  // the job to show: the one actually working, else the latest that wasn't a skipped duplicate click
  const job = jobs.find((j) => j.kind !== "excerpt" && j.status === "running") ?? jobs.find((j) => j.kind !== "excerpt" && j.status === "queued")
    ?? jobs.find((j) => j.kind !== "excerpt" && !(j.error ?? "").startsWith("Skipped:"));
  const inspect = dels.filter((d) => d.kind === "inspect");
  const lookPreviews: Record<string, string> = Object.fromEntries(shown.filter((d) => d.kind === "look_preview" && urls[d.id])
    .map((d) => [d.title, urls[d.id]]));
  const video = cams.filter((c) => (c.kind ?? "video") === "video");
  const audioTracks = cams.filter((c) => c.kind === "audio");
  const mapped = video.length > 0 && video.every((c) => c.person_order.length > 0);

  async function saveCam(c: Camera, patch: Partial<Camera>) {
    const next = { ...c, ...patch };
    setCams(cams.map((x) => (x.id === c.id ? next : x)));
    await supabase.from("cameras").update({ person_order: next.person_order, frontal: next.frontal }).eq("id", c.id);
  }
  async function saveProject(patch: Partial<Project>) {
    setP({ ...p!, ...patch }); await supabase.from("projects").update(patch).eq("id", p!.id);
    setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
  }
  const gone = !!p.footage_deleted_at;
  const fmt = (d: string) => new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  async function deleteProject() {
    if (!confirmProject) { setConfirmProject(true); setTimeout(() => setConfirmProject(false), 6000); return; }
    await supabase.from("jobs").insert({ project_id: p!.id, kind: "delete", params: {} });
    window.location.href = here("/shows");
  }
  async function deleteFootageNow() {
    if (!confirmDelete) { setConfirmDelete(true); setTimeout(() => setConfirmDelete(false), 6000); return; }
    setConfirmDelete(false);
    await saveProject({ footage_delete_at: new Date().toISOString() } as Partial<Project>);
  }
  const working = jobs.some((j) => j.kind !== "excerpt" && (j.status === "queued" || j.status === "running"));   // exporting a part never blocks editing
  async function queue(kind: string, params: Record<string, unknown> = {}) {
    if (working) return;                                  // one job per episode at a time
    if ((kind === "full" || kind === "redo") && !params.only) params = { ...params, settings: settingsSnapshot(p!, cams, people) };
    setNotice("");
    setJobs([{ id: "pending", project_id: p!.id, kind, params, status: "queued", stage: null, progress: 0, log: [], error: null, created_at: new Date().toISOString() }, ...jobs]);
    const { error } = await supabase.from("jobs").insert({ project_id: p!.id, kind, params });
    if (error) setNotice(/PLAN_LIMIT/.test(error.message) ? "You've used all of this month's episodes. Upgrade on Account & billing to start a new one." : "That didn't start. Please try again.");
    load();
    if (kind !== "inspect") { setTab("results"); setTab2(null); }
  }

  const st = projectStatus(p.status, job);
  const lt = (p.outputs?.lower_thirds ?? {}) as { manual?: boolean; tags?: Tag[] } & Record<string, unknown>;
  const kitAccent = kit?.accent ?? "#2F8BFF", kitShow = kit?.show_name ?? "";
  const outputs = Object.entries(KIND_LABEL).filter(([k]) => k !== "inspect").map(([kind, label]) => {
    const all = dels.filter((d) => d.kind === kind);
    const last = all[all.length - 1]?.job_id;                    // newest version only
    return { kind, label, items: all.filter((d) => d.job_id === last) };
  }).filter((g) => g.items.length);
  // "Short03_Why_You_Have_to_Bet" -> "Why You Have to Bet"
  const clipTitle = (t: string, i: number) => t.replace(/^Short\d+_?/i, "").replace(/_/g, " ").trim() || `Clip ${i + 1}`;
  const latest = (k: string) => outputs.find((g) => g.kind === k)?.items.slice(-1)[0];
  const rough = latest("rough"); const tDel = latest("transcript"), sDel = latest("srt"), pDel = latest("post_captions"), yDel = latest("youtube"), eDel = latest("episode");
  const yt = yDel && texts[yDel.id] ? (() => {
    const s = texts[yDel.id]; const m = s.match(/^TITLE\n([\s\S]*?)\n\s*\nDESCRIPTION\n([\s\S]*)$/);
    return m ? { title: m[1].trim(), description: m[2].trim() } : { title: "", description: s.trim() };
  })() : null;
  const postCaps = pDel && texts[pDel.id] ? parsePostCaptions(texts[pDel.id]) : {};
  const clipNo = (t: string) => +(t.match(/^Short(\d+)/i)?.[1] ?? 0);
  // ---- where the client is, and the one thing to do next
  const admin = !!acct?.org.is_platform_admin;
  const hasEdit = dels.some((d) => d.kind === "episode") || jobs.some((j) => j.kind === "full" && j.status !== "failed" && !(j.error ?? "").startsWith("Skipped:"));
  const snap = lastEditSnapshot(jobs);
  const unapplied = hasEdit && !!snap && snap !== settingsSnapshot(p, cams, people);
  const latestJob = jobs.find((j) => j.kind !== "excerpt" && !(j.error ?? "").startsWith("Skipped:"));
  const failed = !working && latestJob?.status === "failed" ? latestJob : null;
  const inspected = inspect.length > 0;
  const unfinished = files.filter((f) => !f.uploaded && f.storage_path);
  const lim = acct?.plan?.episodes_per_month ?? null;
  const outOfEpisodes = !hasEdit && lim != null && (acct?.used ?? 0) >= lim;
  const blockReason = gone ? "The raw footage was deleted after delivery, so this episode can't be re-edited."
    : working ? "An edit is running. You can start another when it finishes."
      : !video.length ? "Add at least one camera to this episode."
        : !inspected ? "Wait for the camera check to finish. It finds the faces in each camera."
          : !mapped ? "Match the faces in each camera first (Setup, step 01)."
            : outOfEpisodes ? "You've used this month's episodes. Upgrade on Account & billing." : "";
  const retry = failed ? () => queue(failed.kind, { ...(failed.params ?? {}) }) : undefined;
  const goSetup = (id: string) => { setTab("setup"); setTab2("settings"); setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); };
  const curTab = tab ?? (outputs.length || (working && job?.kind !== "inspect") ? "results" : "setup");
  type Banner = { tone: "info" | "next" | "ok" | "bad"; text: string; sub?: string; label?: string; on?: () => void; href?: string };
  const banner: Banner | null = gone ? null
    : working && job?.kind === "inspect" ? { tone: "info", text: "Checking your cameras", sub: "Finding the faces in each camera. This takes about a minute." }
      : working ? { tone: "info", text: job?.kind === "preview" ? "Making your preview" : "Your episode is being edited", sub: "You can close this page. The edit keeps going and the files appear here as they finish." }
        : failed ? (() => { const f = errorFix(failed);
            const on = f.action === "resync" ? () => queue("redo", { stage: "sync" }) : f.action === "mainaudio" ? () => goSetup("mainaudio")
              : f.action === "faces" ? () => goSetup("faces") : f.action === "uploads" ? () => goSetup(unfinished.length ? "uploads" : "footage") : retry;
            return { tone: "bad" as const, text: f.text, sub: f.sub, label: f.label, on }; })()
          : unfinished.length ? { tone: "next", text: `Next: finish uploading ${unfinished.length} file${unfinished.length > 1 ? "s" : ""}`, sub: "The upload stopped before it finished. Pick the same files again and it continues where it left off.", label: "Resume upload", on: () => goSetup("uploads") }
          : !video.length ? { tone: "next", text: "Next: add your camera footage", sub: "This episode has no cameras yet." }
            : !inspected ? { tone: "info", text: "Waiting for the camera check", sub: "It starts automatically after upload.", label: "Run camera check", on: () => queue("inspect") }
              : !mapped ? { tone: "next", text: "Next: match the faces in each camera", sub: "Tell us who is who, so the edit can cut to whoever is talking.", label: "Match faces", on: () => goSetup("faces") }
                : !hasEdit ? (outOfEpisodes
                  ? { tone: "bad", text: "You've used this month's episodes", sub: "Upgrade your plan to edit this one now, or wait for next month.", label: "See plans", href: "/account" }
                  : { tone: "next", text: "Ready: start the edit", sub: "About an hour for a 45-minute episode. You can close the page meanwhile.", label: "Start edit", on: () => queue("full") })
                  : unapplied ? { tone: "next", text: "You have changes that aren't in the video yet", sub: "Only the parts that changed are re-rendered.", label: "Update edit", on: () => queue("full") }
                    : { tone: "ok", text: "Your episode is ready", sub: "Watch and download below, or make changes on the Edit video page.", label: "Edit video", href: `/projects/${p.id}/edit` };
  async function resume(f: FileRow, file: File) {
    if (f.bytes && file.size !== f.bytes && !window.confirm(`“${file.name}” isn't the same size as the original “${f.original_name}”. Use it anyway?`)) return;
    const onLeave = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", onLeave);
    try {
      await uploadResumable("footage", f.storage_path!, file, (pct) => setResumePct((r) => ({ ...r, [f.id]: pct })));
      await supabase.from("files").update({ uploaded: true, bytes: file.size }).eq("id", f.id);
      const left = unfinished.filter((x) => x.id !== f.id);
      setFiles(files.map((x) => (x.id === f.id ? { ...x, uploaded: true } : x)));
      if (!left.length) {                                   // everything is up: continue as a normal new project
        await supabase.from("projects").update({ status: "ready" }).eq("id", p!.id);
        if (!inspected) await queue("inspect");
      }
    } catch (e) {
      setNotice(`That upload stopped (${e instanceof Error ? e.message : e}). Choose the file again to pick up where it left off.`);
    } finally { window.removeEventListener("beforeunload", onLeave); }
  }
  const savePhraseCuts = (removals: Removal[]) => {
    setP({ ...p, removals });
    if (cutTimer.current) clearTimeout(cutTimer.current);
    cutTimer.current = setTimeout(() => saveProject({ removals: removals.filter((r) => r.start != null || (r.phrase_start && r.phrase_end)) }), 700);
  };
  const previewErr = !(preview.start >= 0) ? "Start must be 0 or more."
    : !(preview.end > preview.start) ? "End must be after the start."
      : preview.end - preview.start > 15 ? "Keep previews to 15 minutes or less." : "";
  const size = (b: number | null) => (b ? (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`) : "");
  const showName = kit?.show_name ?? "";
  const status = episodeStatus(p, job, !!eDel);
  const lengthS = tl ? tl.keep.reduce((n, [a, b]) => n + b - a, 0) / tl.fps : null;
  const camColors: Record<string, string> = {};
  const palette = ["#19E3A1", "#1F6FFF", "#C084FC", "#F472B6", "#22D3EE"];
  (tl?.shots ?? []).forEach(([c]) => { if (!camColors[c]) camColors[c] = c === "wide" ? "#5B6475" : palette[Object.keys(camColors).filter((k) => k !== "wide").length % palette.length]; });
  const totalFrames = (tl?.shots ?? []).reduce((n, [, f]) => n + f, 0);
  const clipsG = outputs.find((g) => g.kind === "short");
  const viralG = outputs.find((g) => g.kind === "viral");
  const vmDel = latest("viral_meta");
  const viralMeta: { file: string; format: string; hook: string; why: string; caption: string; seconds: number }[] =
    (() => { try { return vmDel && texts[vmDel.id] ? JSON.parse(texts[vmDel.id]) : []; } catch { return []; } })();
  const smDel = latest("shorts_meta");
  type Meta = { file: string; score?: number | null; reasons?: Reasons; why?: string };
  const shortsMeta: Meta[] = (() => { try { return smDel && texts[smDel.id] ? JSON.parse(texts[smDel.id]) : []; } catch { return []; } })();
  const planItems: PlanItem[] = (outputs.find((g) => g.kind === "clip_plan")?.items ?? []).flatMap((d) => { try { return texts[d.id] ? JSON.parse(texts[d.id]) as PlanItem[] : []; } catch { return []; } });
  const stills = outputs.find((g) => g.kind === "clip_still")?.items ?? [];
  const skips = ((p.outputs?.skip_clips ?? []) as { start: number; end: number }[]);
  const isSkipped = (it: { start: number; end: number }) => skips.some((x) => Math.abs(x.start - it.start) < 1.5 && Math.abs(x.end - it.end) < 1.5);
  const toggleSkip = (it: PlanItem) => saveProject({ outputs: { ...p.outputs, skip_clips: isSkipped(it) ? skips.filter((x) => !(Math.abs(x.start - it.start) < 1.5 && Math.abs(x.end - it.end) < 1.5)) : [...skips, { start: it.start, end: it.end }] } });
  const skippedFile = (kind: string, title: string) => { const n = +(title.match(/^(?:Short|Viral)(\d+)/i)?.[1] ?? 0); const it = planItems.find((x) => x.kind === kind && x.n === n); return !!it && isSkipped(it); };
  const thumbs = outputs.find((g) => g.kind === "thumbnail")?.items ?? [];
  const trailer = latest("trailer");
  const trailers = outputs.find((g) => g.kind === "trailer")?.items ?? [];
  const previews = shown.filter((d) => d.kind === "trailer_preview");
  const zip = latest("clips_zip");
  const curT = (tab2 ?? "clips");
  const flowStep = !files.length && !video.length ? 0 : unfinished.length ? 0 : !mapped ? 1 : !eDel ? 2 : 3;
  const bannerShown = banner && (banner.tone !== "ok");

  return (
    <>
      <NextReels kit={p.brand_kit_id} />
      {/* header */}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", gap: 18 }}>
        <div style={{ minWidth: 0 }}>
          <Link href="/shows" className="muted" style={{ fontSize: 15 }}>{showName || "Your shows"}</Link>
          <h1 style={{ marginTop: 6 }}>{p.episode_label ? `${p.episode_label} · ` : ""}{p.name}</h1>
          <div className="row" style={{ gap: 14 }}>
            <span className={`pill-status ${status.cls}`}>{status.label}</span>
            {p.guest_line && <span className="muted">with {p.guest_line}</span>}
            {lengthS ? <span className="muted mono" style={{ fontSize: 14 }}>{clock(lengthS)}</span> : null}
          </div>
        </div>
        {eDel && (
          <div className="row" style={{ gap: 10 }}>
            <details className="dl-menu" style={{ position: "relative" }}>
              <summary className="btn dl" style={{ listStyle: "none" }}><Icon name="download" size={18} />Export</summary>
              <div className="menu" style={{ top: 52 }}>
                {urls[`dl:${eDel.id}`] && <a href={urls[`dl:${eDel.id}`]}>Full episode (.mp4) <span className="dim mono" style={{ marginLeft: "auto", fontSize: 12 }}>{size(eDel.bytes)}</span></a>}
                {zip && urls[`dl:${zip.id}`] && <a href={urls[`dl:${zip.id}`]}>All clips + viral clips (.zip)</a>}
                {trailer && urls[`dl:${trailer.id}`] && <a href={urls[`dl:${trailer.id}`]}>Trailer</a>}
                {sDel && urls[`dl:${sDel.id}`] && <a href={urls[`dl:${sDel.id}`]}>Captions (.srt)</a>}
                {tDel && urls[`dl:${tDel.id}`] && <a href={urls[`dl:${tDel.id}`]}>Transcript</a>}
                {outputs.some((g) => g.kind === "part") && <a href="#" onClick={(e) => { e.preventDefault(); setTab2("settings"); setTimeout(() => document.getElementById("parts")?.scrollIntoView({ behavior: "smooth" }), 50); }}>Full-quality parts (for your editor)</a>}
              </div>
            </details>
            <Link className="btn dl" href={`/projects/${p.id}/pack`}><Icon name="grid" size={18} />Content pack</Link>
            <Link className="btn ghost" href={`/projects/${p.id}/edit`}><Icon name="scissors" size={18} />Edit video</Link>
            <Link className="btn" href={`/projects/${p.id}/review`}>{p.review_status === "approved" ? "Review notes" : "Review & approve"}</Link>
          </div>
        )}
      </div>

      {bannerShown && (
        <div className={`banner ${banner!.tone === "bad" ? "bad" : banner!.tone === "info" ? "info" : ""}`} style={{ marginTop: 24 }}>
          <div style={{ minWidth: 0 }}>
            <div className="t" style={{ color: banner!.tone === "bad" ? "var(--red)" : undefined }}>{banner!.text}</div>
            {banner!.sub && <div className="muted" style={{ fontSize: 14, marginTop: 2 }}>{banner!.sub}</div>}
          </div>
          {banner!.label && (banner!.href ? <Link className="btn" href={banner!.href}>{banner!.label}</Link> : <button onClick={banner!.on}>{banner!.label}</button>)}
        </div>
      )}
      {p.review_status === "changes" && !working && (
        <div className="banner" style={{ borderColor: "rgba(245,184,75,.45)" }}>
          <div><div className="t" style={{ color: "var(--amber)" }}>Changes requested</div><div className="muted" style={{ fontSize: 14 }}>Your notes were sent. The updated episode will be ready for review here.</div></div>
          <Link className="btn ghost" href={`/projects/${p.id}/review`}>See notes</Link>
        </div>
      )}
      {notice && <p className="bad" role="alert">{notice}</p>}
      {pub && acct && <PublishDialog orgId={acct.org.id} projectId={p.id} deliverable={pub.d} clipTitle={pub.clipTitle} caption={pub.caption} title={pub.title}
        onClose={(ok) => { setPub(null); if (ok) setTab2("posts"); }} />}
      {working && job && <Processing job={job} admin={admin} />}
      {rough && urls[rough.id] && (working || !eDel || rough.job_id !== eDel.job_id) && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="eyebrow">First look</div>
          <h3 style={{ margin: "4px 0 6px" }}>Your rough cut is ready to watch</h3>
          <p className="muted" style={{ marginTop: 0 }}>Low resolution, with the camera switching and cuts. The full-quality episode (color, clean audio, name tags) is still being made and replaces this when it&apos;s done.</p>
          <video className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 14, width: "100%" }} controls playsInline preload="metadata" src={`${urls[rough.id]}#t=0.1`} />
          {tDel && texts[tDel.id] && !eDel && (
            <details style={{ marginTop: 12 }}><summary style={{ cursor: "pointer" }}>Read the transcript</summary>
              <pre className="log" style={{ whiteSpace: "pre-wrap", maxHeight: 360, overflow: "auto" }}>{texts[tDel.id]}</pre></details>
          )}
        </div>
      )}
      {admin && failed && <Processing job={failed} admin onRetry={retry} />}

      {!eDel ? (<>
        {/* before the first edit: the setup flow */}
        <div className="steps" aria-label="Progress">
          {["Footage uploaded", "Match faces", "Start the edit", "Review & download"].map((x, i) => (
            <div key={x} className={i < flowStep || (i === 2 && working) ? "done" : i === flowStep ? "now" : ""}>{i + 1}. {x}</div>
          ))}
        </div>
        {trailers.length > 0 && (
          <div className="card" style={{ marginBottom: 20 }}>
            <strong>Your trailer</strong> <span className="dim" style={{ fontSize: 13 }}>· ready to watch and download</span>
            <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 360px))", marginTop: 12 }}>
              {[...trailers].reverse().slice(0, 1).map((d) => (
                <div key={d.id}>
                  {urls[d.id] ? <video className="thumb" style={{ maxHeight: "70vh", width: "100%", borderRadius: 18, background: "#000" }} controls playsInline preload="metadata" src={`${urls[d.id]}#t=0.1`} /> : <div className="ph" style={{ aspectRatio: "9/16" }} />}
                  <div className="row" style={{ marginTop: 12 }}>{urls[`dl:${d.id}`] && <a className="btn dl" href={urls[`dl:${d.id}`]}><Icon name="download" size={16} />Download</a>}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      {unfinished.length > 0 && (<>
        <h2 id="uploads">Finish <em>uploading.</em></h2>
        <div className="card">
          <p className="muted" style={{ marginTop: 0 }}>These files didn't finish. Choose the same file from your computer and the upload continues where it stopped. Keep this page open until it's done.</p>
          {unfinished.map((f) => {
            const cam = cams.find((c) => c.id === f.camera_id);
            return (
              <div key={f.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
                <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <span>{cam?.kind === "audio" ? "Audio" : "Camera"} {cam?.label}: <strong>{f.original_name}</strong> <span className="dim">{f.bytes ? `${(f.bytes / 1e9).toFixed(2)} GB` : ""}</span></span>
                  <label className="btn ghost" style={{ margin: 0 }}>
                    <Icon name="upload" size={16} />{resumePct[f.id] != null ? `${resumePct[f.id].toFixed(0)}%` : "Choose file"}
                    <input type="file" hidden accept={cam?.kind === "audio" ? "audio/*" : "video/*,.mov,.mp4,.mxf"} onChange={(e) => { const x = e.target.files?.[0]; if (x) resume(f, x); }} />
                  </label>
                </div>
                {resumePct[f.id] != null && <div className="bar" style={{ marginTop: 8 }}><div style={{ width: `${resumePct[f.id]}%` }} /></div>}
              </div>
            );
          })}
        </div>
      </>)}
      <h2 id="footage">Your <em>footage.</em></h2>
      <FootageEditor org={p.org_id} projectId={p.id} cams={cams.map((c) => ({ id: c.id, label: c.label, kind: c.kind ?? "video" }))}
        files={files} disabled={working || gone} onChanged={() => { setNotice("Footage replaced. The camera check is running again."); load(); }} />
      <h2 id="faces"><span className="step">01</span>Who is <em>where.</em></h2>
      <p className="muted" style={{ marginTop: -4 }}>For each camera, match the numbered faces (left to right) to people, and tick who is facing that camera.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {video.map((c) => {
          const img = inspect.filter((d) => d.title === `inspect_${c.label}`).slice(-1)[0];
          const slots = Math.max(c.person_order.length, people.length);
          return (
            <div className="card" key={c.id} style={{ margin: 0 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong className="row" style={{ gap: 8 }}><Icon name="camera" />Camera {c.label}</strong>
                {c.master_audio && <span className="badge uploading"><Icon name="mic" size={13} />Main audio</span>}
              </div>
              {img && urls[img.id] ? <img className="thumb" src={urls[img.id]} alt={`Camera ${c.label} with numbered faces`} style={{ marginTop: 12 }} />
                : <div className="thumb" style={{ marginTop: 12, aspectRatio: "16 / 9", display: "grid", placeItems: "center", color: "var(--dim)", fontSize: 13 }}>Face check image appears when processing finishes.</div>}
              <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))" }}>
                {Array.from({ length: slots }).map((_, i) => (
                  <div key={i}>
                    <label htmlFor={`f-${c.id}-${i}`}>Face {i + 1}</label>
                    <select id={`f-${c.id}-${i}`} value={c.person_order[i] ?? ""} onChange={(e) => {
                      const order = [...c.person_order]; order[i] = e.target.value;
                      const picked = e.target.value && !c.frontal.includes(e.target.value) ? [...c.frontal, e.target.value] : c.frontal;
                      saveCam(c, { person_order: order.filter(Boolean), frontal: picked.filter((s) => order.includes(s)) });
                    }}>
                      <option value="">—</option>
                      {people.map((x) => <option key={x.slug} value={x.slug}>{x.name}</option>)}
                    </select>
                  </div>
                ))}
              </div>
              <label>Facing this camera <span className="dim">(untick anyone shown only from the side or back)</span></label>
              <div className="row">
                {people.map((x) => (
                  <label key={x.slug} className="row" style={{ margin: 0, gap: 8, color: "var(--text)" }}>
                    <input type="checkbox" checked={c.frontal.includes(x.slug)}
                      onChange={(e) => saveCam(c, { frontal: e.target.checked ? [...c.frontal, x.slug] : c.frontal.filter((s) => s !== x.slug) })} />
                    {x.name}
                  </label>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      {audioTracks.length > 0 && (
        <div className="card">
          <strong className="row" style={{ gap: 8 }}><Icon name="mic" />Audio recordings</strong>
          <p className="dim" style={{ fontSize: 13, margin: "4px 0 8px" }}>Synced to the cameras automatically by sound. Each is used for the person it belongs to; a full mix replaces the camera sound.</p>
          <table><tbody>
            {audioTracks.map((t, i) => (
              <tr key={t.id}><td>Audio {i + 1}</td>
                <td className="muted">{!t.mic_for || t.mic_for === "mix" ? "Full mix / room" : `${people.find((x) => x.slug === t.mic_for)?.name ?? t.mic_for}’s mic`}</td></tr>
            ))}
          </tbody></table>
        </div>
      )}

      <h2><span className="step">02</span>Camera <em>angles.</em></h2>
      <div className="card">
        {angleOptions.length === 0 && <p className="muted">Map the cameras first.</p>}
        <div style={{ display: "grid", gap: 4, gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
          {angleOptions.map((a) => (
            <label key={a.id} className="row" style={{ margin: "6px 0", gap: 10, color: "var(--text)" }}>
              <input type="checkbox" checked={p.angles.includes(a.id)}
                onChange={(e) => saveProject({ angles: e.target.checked ? [...p.angles, a.id] : p.angles.filter((x) => x !== a.id) })} />
              {a.label}
            </label>
          ))}
        </div>
        <p className="dim" style={{ marginBottom: 0, fontSize: 13 }}>Leave all unticked to let {APP_NAME} use every angle.</p>
      </div>

      <h2><span className="step">03</span>Edit by <em>transcript.</em></h2>
      <div className="card">
        {hasWords ? (
          <div className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <span className="muted">Cut by tapping words in the transcript, or on the video, on the Edit video page.</span>
            <Link className="btn" href={`/projects/${p.id}/edit`}><Icon name="scissors" size={16} />Edit video</Link>
          </div>
        ) : (<>
          <p className="muted" style={{ marginTop: 0 }}>The editable transcript appears here after the first edit. Until then, quote the first and last words of a part to remove.</p>
          {dels.some((d) => d.kind === "episode") && (
            <button className="ghost" style={{ marginBottom: 14 }} disabled={working || gone} onClick={() => queue("full", { only: ["words"] })}>
              <Icon name="spark" size={16} />Prepare transcript (takes a few minutes)
            </button>
          )}
          {p.removals.filter((r) => r.start == null).map((r: Removal, i: number) => (
            <div className="row" key={i} style={{ marginBottom: 10 }}>
              <Icon name="scissors" />
              <input aria-label="Cut starts with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_start ?? ""} placeholder="Starts with…" onChange={(e) => savePhraseCuts(p.removals.map((x) => x === r ? { ...x, phrase_start: e.target.value } : x))} />
              <input aria-label="Cut ends with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_end ?? ""} placeholder="…ends with" onChange={(e) => savePhraseCuts(p.removals.map((x) => x === r ? { ...x, phrase_end: e.target.value } : x))} />
              <button className="ghost" onClick={() => saveProject({ removals: p.removals.filter((x) => x !== r) })}>Remove</button>
            </div>
          ))}
          <div className="row">
            <button className="ghost" onClick={() => setP({ ...p, removals: [...p.removals, { phrase_start: "", phrase_end: "" }] })}><Icon name="plus" size={16} />Add a cut</button>
            <span className="dim" style={{ fontSize: 13 }}>Saved automatically{saved ? " ✓" : ""}</span>
          </div>
        </>)}
      </div>

      <h2 id="settings"><span className="step">04</span>Edit <em>settings.</em></h2>
      <div className="card">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
          <div>
            <label htmlFor="quality">Episode quality</label>
            <select id="quality" value={String(p.outputs?.resolution ?? 1080)}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, resolution: +e.target.value } })}>
              <option value="1080">1080p (faster, smaller files)</option>
              <option value="2160">4K (needs 4K cameras)</option>
            </select>
          </div>
          <div style={{ gridColumn: "1 / -1" }}>
            <label>Color look</label>
            <LookPicker value={String(p.outputs?.look ?? "cinematic")} strength={Number(p.outputs?.look_strength ?? 1)} previews={lookPreviews}
              disabled={gone} onChange={(look, look_strength) => saveProject({ outputs: { ...p.outputs, look, look_strength } })}
              onPreview={working ? undefined : () => queue("inspect")} />
          </div>
          <div>
            <label htmlFor="mainaudio">Main audio</label>
            <select id="mainaudio" value={String(p.outputs?.audio_main ?? "")}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, audio_main: e.target.value } })}>
              <option value="">Automatic (best mic for whoever is talking)</option>
              {audioTracks.map((t) => (
                <option key={t.id} value={t.label}>Recording {t.label}{!t.mic_for || t.mic_for === "mix" ? " (full mix)" : ` (${people.find((x) => x.slug === t.mic_for)?.name ?? t.mic_for}’s mic)`} only, episode starts &amp; ends with it</option>
              ))}
              {video.map((c) => <option key={c.id} value={c.label}>Camera {c.label} sound only</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mics">Microphones</label>
            <select id="mics" disabled={!!p.outputs?.audio_main} value={String(p.outputs?.audio_mix ?? "auto")}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, audio_mix: e.target.value } })}>
              <option value="auto">{audioTracks.length ? "Audio recordings + closest camera mic" : "Combine camera mics (closest mic per speaker)"}</option>
              <option value="master">{audioTracks.length ? "Audio recordings, else main camera" : "Main-sound camera only"}</option>
            </select>
          </div>
        </div>
        <div style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <strong style={{ display: "block", marginBottom: 4 }}>Clip captions</strong>
          <p className="dim" style={{ margin: "0 0 10px", fontSize: 13 }}>How the words look on your clips and viral clips. Uses your show color.</p>
          <CaptionStyles value={p.outputs?.caption_style as string | undefined} accent={kitAccent}
            onChange={(v) => saveProject({ outputs: { ...p.outputs, caption_style: v } })} />
        </div>
        <div style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <strong style={{ display: "block", marginBottom: 10 }}>Name lower thirds</strong>
          <LowerThirds style={{ ...(kit?.lower_thirds ?? {}), ...((p.outputs?.lower_thirds as LTStyle) ?? {}) }} brandAccent={kitAccent} people={people}
            showName={kitShow} guestSub={p.guest_subline}
            onStyle={(lt) => saveProject({ outputs: { ...p.outputs, lower_thirds: lt } })}
            onTitle={async (person, title) => {
              setPeople(people.map((x) => (x.id === person.id ? { ...x, title } : x)));
              await supabase.from("people").update({ title }).eq("id", person.id);
              setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
            }} />
        </div>
        {/* one main action; the rest under More options */}
        <div style={{ paddingTop: 16, borderTop: "1px solid var(--line)" }}>
          <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
            <button disabled={!!blockReason} onClick={() => queue("full")}>
              <Icon name="spark" size={16} />{working ? "Working…" : hasEdit ? "Update edit" : "Start edit"}
            </button>
            {unapplied && !working && <span className="badge processing">Changes not applied yet</span>}
          </div>
          {blockReason && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>{blockReason}</p>}
          {!blockReason && hasEdit && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>Re-renders only what changed. Updating an episode doesn’t use another episode from your plan.</p>}
          <details style={{ marginTop: 16 }}>
            <summary className="muted" style={{ cursor: "pointer" }}>More options</summary>
            <div style={{ padding: "12px 0 4px", display: "grid", gap: 16 }}>
              <div>
                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  <span className="muted">Preview minutes</span>
                  <input aria-label="Preview start minute" type="number" min={0} step={0.5} className="mono" style={{ width: 90 }} value={preview.start} onChange={(e) => setPreview({ ...preview, start: +e.target.value })} />
                  <span className="muted">to</span>
                  <input aria-label="Preview end minute" type="number" min={0} step={0.5} className="mono" style={{ width: 90 }} value={preview.end} onChange={(e) => setPreview({ ...preview, end: +e.target.value })} />
                  <button className="ghost" disabled={!!blockReason || !!previewErr} onClick={() => queue("preview", { start: preview.start * 60, end: preview.end * 60, only: ["episode", "trailer"] })}>Make preview</button>
                </div>
                <p className={previewErr ? "bad" : "dim"} style={{ fontSize: 13, margin: "6px 0 0" }}>{previewErr || "A quick test render of a few minutes, to check the look and sound before the full edit."}</p>
              </div>
              <div>
                <button className="ghost" disabled={gone || working} onClick={() => queue("inspect")}>Re-check faces</button>
                <p className="dim" style={{ fontSize: 13, margin: "6px 0 0" }}>{gone || working ? blockReason : "Run the camera check again, for example after replacing a camera file."}</p>
              </div>
              <div style={{ gridColumn: "1 / -1" }}>
                <MakePicker outputs={(p.outputs ?? {}) as Record<string, unknown>} disabled={gone}
                  onChange={(o) => saveProject({ outputs: o })} />
              </div>
              <div style={{ gridColumn: "1 / -1" }}>
                <SyncReport jobs={jobs} disabled={working || gone} onFix={() => queue("redo", { stage: "resync" })} />
              </div>
              <div>
                <button className="ghost" disabled={!!blockReason || !hasEdit} onClick={() => queue("redo", { stage: "edit" })}>Rebuild the edit from scratch</button>
                <p className="dim" style={{ fontSize: 13, margin: "6px 0 0" }}>{!hasEdit ? "Available after the first edit." : "Re-plans every camera switch and re-renders everything. Slower; use Update edit for normal changes."}</p>
              </div>
            </div>
          </details>
        </div>
      </div>

      <div className="card row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginTop: 32 }}>
        <span className="muted" style={{ fontSize: 14 }}>Delete this project: its footage, every finished file and its settings. This can’t be undone.</span>
        <button className="ghost" disabled={working} onClick={deleteProject}
          style={confirmProject ? { borderColor: "var(--bad)", color: "var(--bad)" } : undefined}>
          <Icon name="trash" size={16} />{confirmProject ? "Click again to delete the whole project" : "Delete project"}
        </button>
      </div>
      </>) : (<>
        {/* results */}
        <div style={{ marginTop: 26 }}>
          {urls[eDel.id]
            ? <video className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 18 }} controls playsInline preload="metadata" src={`${urls[eDel.id]}#t=0.1`} />
            : <div className="ep-thumb" style={{ borderRadius: 18 }} />}
          {tl?.shots?.length ? (
            <div style={{ marginTop: 14 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="muted" style={{ fontSize: 14 }}>Camera switches, picked by who is talking</span>
                <span className="legend">{Object.entries(camColors).map(([c, col]) => <span key={c} style={{ ["--c" as string]: col } as React.CSSProperties}>{c === "wide" ? "Wide" : `Cam ${c}`}</span>)}</span>
              </div>
              <div className="camstrip" role="img" aria-label={`${tl.shots.length} shots across ${Object.keys(camColors).length} angles`}>
                {tl.shots.map(([c, f], i) => <i key={i} style={{ flex: f / Math.max(1, totalFrames), background: camColors[c] }} title={c === "wide" ? "Wide" : `Cam ${c}`} />)}
              </div>
            </div>
          ) : null}
          <div className="tiles">
            <div><div className="k">Cameras</div><div className="v">{video.length} synced to the sound{tl?.shots?.length ? ` · ${tl.shots.length} cuts` : ""}</div></div>
            <div><div className="k">Audio</div><div className="v">Cleaned and leveled to broadcast (−16 LUFS)</div></div>
            <div><div className="k">Color</div><div className="v">{lookLabel(String(p.outputs?.look ?? "cinematic"))}</div></div>
            <div><div className="k">Captions</div><div className="v">{sDel ? "Every word, speakers labeled" : "Not made for this edit"}</div></div>
          </div>
        </div>

        <div className="tabs" role="tablist" aria-label="Episode sections">
          {([["clips", "Clips", clipsG?.items.length], ["viral", "Viral clips", viralG?.items.length], ["trailer", "Trailer", undefined], ["youtube", "YouTube & captions", undefined], ["posts", "Posts", undefined], ["settings", "Settings", undefined]] as const).map(([k, label, n]) => (
            <button key={k} role="tab" aria-selected={curT === k} onClick={() => setTab2(k)}>{label}{n ? <span className="n">{n}</span> : null}{k === "settings" && unapplied ? <span className="n" style={{ color: "var(--amber)" }}>· changed</span> : null}</button>
          ))}
        </div>

        {(curT === "clips" || curT === "viral") && (
          <FramingCheck items={planItems.filter((x) => x.kind === (curT === "clips" ? "short" : "viral"))} working={working}
            stillUrl={(it) => { const d = stills.find((x) => x.title === `${it.kind === "short" ? "Short" : "Viral"}${String(it.n).padStart(2, "0")}_frame`); return d ? urls[d.id] : undefined; }}
            skipped={isSkipped} onToggle={toggleSkip} />
        )}
        {curT === "clips" && (clipsG ? (<>
          <div className="row" style={{ justifyContent: "flex-end", marginBottom: 14 }}>
            {!working && <DownloadAll zipUrl={zip && zip.job_id === clipsG.items[0]?.job_id ? urls[`dl:${zip.id}`] : undefined} name={p.name.replace(/\W+/g, "_")}
              files={clipsG.items.filter((d) => urls[d.id]).map((d) => ({ url: urls[d.id], name: d.storage_path.split("/").pop() || `${d.title}.mp4` }))} />}
          </div>
          <div className="clips">
            {clipsG.items.filter((d) => !skippedFile("short", d.title)).map((d, i) => {
              const cap = postCaps[clipNo(d.title)]?.text;
              const sm = shortsMeta.find((x) => x.file === d.storage_path.split("/").pop());
              return (
                <div className="clip" key={d.id}>
                  {urls[d.id] ? <LazyVideo src={urls[d.id]} /> : <div className="ph" />}
                  <div style={{ fontWeight: 600, marginTop: 12 }}>{clipTitle(d.title, i)}</div>
                  <Score score={sm?.score} reasons={sm?.reasons} why={sm?.why} />
                  <div className="acts">
                    {cap ? <CopyButton text={cap} label="Copy caption" /> : <span />}
                    <span className="row" style={{ gap: 6 }}>
                      <button className="ghost" onClick={() => setPub({ d, clipTitle: clipTitle(d.title, i), caption: cap ?? clipTitle(d.title, i) })}>Publish</button>
                      {urls[`dl:${d.id}`] && <a className="btn dl" href={urls[`dl:${d.id}`]} aria-label={`Download ${clipTitle(d.title, i)}`}><Icon name="download" size={18} /></a>}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </>) : <p className="muted">{working ? "Clips appear here one by one as they're made." : "No clips in this edit."}</p>)}

        {curT === "viral" && (viralG ? (<>
          <p className="muted" style={{ marginTop: 0 }}>Extra clips built around hook formats that are breaking out on TikTok and Instagram right now. Each one opens on a moment that pays off its hook.</p>
          <div className="clips">
            {viralG.items.filter((d) => !skippedFile("viral", d.title)).map((d, i) => {
              const m = viralMeta.find((x) => x.file === d.storage_path.split("/").pop());
              return (
                <div className="clip" key={d.id}>
                  {urls[d.id] ? <LazyVideo src={urls[d.id]} /> : <div className="ph" />}
                  {m?.format && <div style={{ marginTop: 12 }}><span className="pill" style={{ color: "var(--green)", borderColor: "rgba(52,211,153,.35)" }}>{m.format}</span></div>}
                  <div style={{ fontWeight: 600, marginTop: 8 }}>{m?.hook ?? clipTitle(d.title.replace(/^Viral\d+_?/i, ""), i)}</div>
                  {m?.why && <div className="muted" style={{ fontSize: 13, marginTop: 4 }}>{m.why}</div>}
                  <Score score={(m as Meta | undefined)?.score} reasons={(m as Meta | undefined)?.reasons} />
                  <div className="acts">
                    {m?.caption ? <CopyButton text={m.caption} label="Copy caption" /> : <span />}
                    <span className="row" style={{ gap: 6 }}>
                      <button className="ghost" onClick={() => setPub({ d, clipTitle: m?.hook ?? clipTitle(d.title.replace(/^Viral\d+_?/i, ""), i), caption: m?.caption ?? m?.hook ?? "" })}>Publish</button>
                      {urls[`dl:${d.id}`] && <a className="btn dl" href={urls[`dl:${d.id}`]} aria-label={`Download viral clip ${i + 1}`}><Icon name="download" size={18} /></a>}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </>) : <p className="muted">{working ? "Viral clips are made after the regular clips." : "No viral clips in this edit yet. They're made with every new edit (Settings › Update edit)."}</p>)}

        {curT === "trailer" && (<>
          {admin && previews.length > 0 && (
            <div className="card" style={{ marginBottom: 18, borderColor: "rgba(245,184,75,.5)" }}>
              <strong>Trailer previews</strong> <span className="dim" style={{ fontSize: 13 }}>· only you can see these. Clients get them once you approve.</span>
              <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", marginTop: 12 }}>
                {previews.map((d) => (
                  <div key={d.id}>
                    <div style={{ fontWeight: 600, marginBottom: 6 }}>{d.title.replace(/^.*?_Trailer_/, "").replace(/_/g, " · ")}</div>
                    {urls[d.id] ? <video className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 14 }} controls playsInline preload="metadata" src={`${urls[d.id]}#t=0.1`} /> : <div className="ph" style={{ aspectRatio: "16/9" }} />}
                  </div>
                ))}
              </div>
            </div>
          )}
          {trailers.length ? (
            <div className="grid" style={{ gridTemplateColumns: trailers.length > 1 ? "repeat(auto-fit, minmax(320px, 1fr))" : "1fr", maxWidth: trailers.length > 1 ? undefined : 900 }}>
              {trailers.map((d) => (
                <div key={d.id}>
                  {trailers.length > 1 && <div style={{ fontWeight: 600, marginBottom: 6 }}>{d.title.replace(/^.*?_Trailer_?/i, "").replace(/_/g, " · ") || "Trailer"}</div>}
                  {urls[d.id] ? <video className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 18 }} controls playsInline preload="metadata" src={`${urls[d.id]}#t=0.1`} /> : <div className="ph" style={{ aspectRatio: "16/9" }} />}
                  <div className="row" style={{ marginTop: 12 }}>{urls[`dl:${d.id}`] && <a className="btn dl" href={urls[`dl:${d.id}`]}><Icon name="download" size={16} />Download</a>}</div>
                </div>
              ))}
            </div>
          ) : <p className="muted">{working ? "The trailer is made after the episode." : "No trailer in this edit."}</p>}
        </>)}

        {curT === "posts" && <PostsList projectId={p.id} />}
        {curT === "youtube" && (<>
        {thumbs.length > 0 && (
          <div className="card" style={{ marginBottom: 16 }}>
            <strong>Thumbnails</strong> <span className="dim" style={{ fontSize: 13 }}>· 1280×720, ready to upload</span>
            <div className="thumbs">
              {thumbs.map((d) => (
                <div key={d.id}>
                  {urls[d.id] ? <img src={urls[d.id]} alt={d.title.replace(/_/g, " ")} /> : <div className="ph" style={{ aspectRatio: "16/9" }} />}
                  {urls[`dl:${d.id}`] && <a className="btn dl" style={{ marginTop: 8 }} href={urls[`dl:${d.id}`]}><Icon name="download" size={16} />Download</a>}
                </div>
              ))}
            </div>
          </div>
        )}
        {yt && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong>YouTube</strong>
              {eDel && acct && <button className="ghost" onClick={() => setPub({ d: eDel, clipTitle: yt.title, caption: yt.description, title: yt.title })}><Icon name="spark" size={16} />Publish episode</button>}
            </div>
            <div style={{ marginTop: 12 }}>
              <div className="row" style={{ justifyContent: "space-between", gap: 10 }}>
                <span className="dim" style={{ fontSize: 12, letterSpacing: ".06em", textTransform: "uppercase" }}>Title · {yt.title.length}/100</span>
                <CopyButton text={yt.title} label="Copy title" />
              </div>
              <div style={{ fontSize: 18, fontWeight: 700, margin: "6px 0 16px" }}>{yt.title}</div>
              <div className="row" style={{ justifyContent: "space-between", gap: 10 }}>
                <span className="dim" style={{ fontSize: 12, letterSpacing: ".06em", textTransform: "uppercase" }}>Description (with chapters)</span>
                <CopyButton text={yt.description} label="Copy description" />
              </div>
              <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.55, marginTop: 6, maxHeight: 360, overflowY: "auto" }}>{yt.description}</div>
            </div>
          </div>
        )}
        {tDel && texts[tDel.id] && <TranscriptView text={texts[tDel.id]} download={urls[`dl:${tDel.id}`]} />}
        {sDel && texts[sDel.id] && <CaptionsView text={texts[sDel.id]} download={urls[`dl:${sDel.id}`]} />}
        {pDel && texts[pDel.id] && !outputs.some((g) => g.kind === "short") && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between" }}><strong>Post captions</strong><CopyButton text={texts[pDel.id]} /></div>
            <pre style={{ whiteSpace: "pre-wrap", marginTop: 12, fontFamily: "inherit" }}>{texts[pDel.id]}</pre>
          </div>
        )}
        </>)}

        {curT === "settings" && (<>
          <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
            <Link className="btn ghost" href={`/projects/${p.id}/edit`}><Icon name="scissors" size={16} />Make changes to the video</Link>
          </div>
      <div className="card row" style={{ justifyContent: "space-between", padding: "12px 18px" }}>
        <span className="row muted" style={{ gap: 10, fontSize: 14 }}>
          <Icon name="database" size={16} />
          {gone ? <>Raw footage deleted on {fmt(p.footage_deleted_at!)} to save storage. Finished files below are kept. To re-edit, create a new project and upload the footage again.</>
            : p.footage_delete_at
              ? (new Date(p.footage_delete_at) <= new Date() ? "Raw footage will be deleted within the hour."
                : `Raw footage will be deleted automatically on ${fmt(p.footage_delete_at)}. Re-edit before then if you need changes.`)
              : "Raw footage is kept until 7 days after your last full edit, then deleted automatically."}
        </span>
        {!gone && p.footage_delete_at && (
          <button className="ghost" onClick={deleteFootageNow} style={confirmDelete ? { borderColor: "var(--bad)", color: "var(--bad)" } : undefined}>
            <Icon name="trash" size={16} />{confirmDelete ? "Click again to delete permanently" : "Delete raw footage now"}
          </button>
        )}
      </div>
      {unfinished.length > 0 && (<>
        <h2 id="uploads">Finish <em>uploading.</em></h2>
        <div className="card">
          <p className="muted" style={{ marginTop: 0 }}>These files didn't finish. Choose the same file from your computer and the upload continues where it stopped. Keep this page open until it's done.</p>
          {unfinished.map((f) => {
            const cam = cams.find((c) => c.id === f.camera_id);
            return (
              <div key={f.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
                <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <span>{cam?.kind === "audio" ? "Audio" : "Camera"} {cam?.label}: <strong>{f.original_name}</strong> <span className="dim">{f.bytes ? `${(f.bytes / 1e9).toFixed(2)} GB` : ""}</span></span>
                  <label className="btn ghost" style={{ margin: 0 }}>
                    <Icon name="upload" size={16} />{resumePct[f.id] != null ? `${resumePct[f.id].toFixed(0)}%` : "Choose file"}
                    <input type="file" hidden accept={cam?.kind === "audio" ? "audio/*" : "video/*,.mov,.mp4,.mxf"} onChange={(e) => { const x = e.target.files?.[0]; if (x) resume(f, x); }} />
                  </label>
                </div>
                {resumePct[f.id] != null && <div className="bar" style={{ marginTop: 8 }}><div style={{ width: `${resumePct[f.id]}%` }} /></div>}
              </div>
            );
          })}
        </div>
      </>)}
      <h2 id="footage2">Your <em>footage.</em></h2>
      <FootageEditor org={p.org_id} projectId={p.id} cams={cams.map((c) => ({ id: c.id, label: c.label, kind: c.kind ?? "video" }))}
        files={files} disabled={working || gone} onChanged={() => { setNotice("Footage replaced. The camera check is running again."); load(); }} />
      <h2 id="faces"><span className="step">01</span>Who is <em>where.</em></h2>
      <p className="muted" style={{ marginTop: -4 }}>For each camera, match the numbered faces (left to right) to people, and tick who is facing that camera.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {video.map((c) => {
          const img = inspect.filter((d) => d.title === `inspect_${c.label}`).slice(-1)[0];
          const slots = Math.max(c.person_order.length, people.length);
          return (
            <div className="card" key={c.id} style={{ margin: 0 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong className="row" style={{ gap: 8 }}><Icon name="camera" />Camera {c.label}</strong>
                {c.master_audio && <span className="badge uploading"><Icon name="mic" size={13} />Main audio</span>}
              </div>
              {img && urls[img.id] ? <img className="thumb" src={urls[img.id]} alt={`Camera ${c.label} with numbered faces`} style={{ marginTop: 12 }} />
                : <div className="thumb" style={{ marginTop: 12, aspectRatio: "16 / 9", display: "grid", placeItems: "center", color: "var(--dim)", fontSize: 13 }}>Face check image appears when processing finishes.</div>}
              <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))" }}>
                {Array.from({ length: slots }).map((_, i) => (
                  <div key={i}>
                    <label htmlFor={`f-${c.id}-${i}`}>Face {i + 1}</label>
                    <select id={`f-${c.id}-${i}`} value={c.person_order[i] ?? ""} onChange={(e) => {
                      const order = [...c.person_order]; order[i] = e.target.value;
                      const picked = e.target.value && !c.frontal.includes(e.target.value) ? [...c.frontal, e.target.value] : c.frontal;
                      saveCam(c, { person_order: order.filter(Boolean), frontal: picked.filter((s) => order.includes(s)) });
                    }}>
                      <option value="">—</option>
                      {people.map((x) => <option key={x.slug} value={x.slug}>{x.name}</option>)}
                    </select>
                  </div>
                ))}
              </div>
              <label>Facing this camera <span className="dim">(untick anyone shown only from the side or back)</span></label>
              <div className="row">
                {people.map((x) => (
                  <label key={x.slug} className="row" style={{ margin: 0, gap: 8, color: "var(--text)" }}>
                    <input type="checkbox" checked={c.frontal.includes(x.slug)}
                      onChange={(e) => saveCam(c, { frontal: e.target.checked ? [...c.frontal, x.slug] : c.frontal.filter((s) => s !== x.slug) })} />
                    {x.name}
                  </label>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      {audioTracks.length > 0 && (
        <div className="card">
          <strong className="row" style={{ gap: 8 }}><Icon name="mic" />Audio recordings</strong>
          <p className="dim" style={{ fontSize: 13, margin: "4px 0 8px" }}>Synced to the cameras automatically by sound. Each is used for the person it belongs to; a full mix replaces the camera sound.</p>
          <table><tbody>
            {audioTracks.map((t, i) => (
              <tr key={t.id}><td>Audio {i + 1}</td>
                <td className="muted">{!t.mic_for || t.mic_for === "mix" ? "Full mix / room" : `${people.find((x) => x.slug === t.mic_for)?.name ?? t.mic_for}’s mic`}</td></tr>
            ))}
          </tbody></table>
        </div>
      )}

      <h2><span className="step">02</span>Camera <em>angles.</em></h2>
      <div className="card">
        {angleOptions.length === 0 && <p className="muted">Map the cameras first.</p>}
        <div style={{ display: "grid", gap: 4, gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
          {angleOptions.map((a) => (
            <label key={a.id} className="row" style={{ margin: "6px 0", gap: 10, color: "var(--text)" }}>
              <input type="checkbox" checked={p.angles.includes(a.id)}
                onChange={(e) => saveProject({ angles: e.target.checked ? [...p.angles, a.id] : p.angles.filter((x) => x !== a.id) })} />
              {a.label}
            </label>
          ))}
        </div>
        <p className="dim" style={{ marginBottom: 0, fontSize: 13 }}>Leave all unticked to let {APP_NAME} use every angle.</p>
      </div>

      <h2><span className="step">03</span>Edit by <em>transcript.</em></h2>
      <div className="card">
        {hasWords ? (
          <div className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <span className="muted">Cut by tapping words in the transcript, or on the video, on the Edit video page.</span>
            <Link className="btn" href={`/projects/${p.id}/edit`}><Icon name="scissors" size={16} />Edit video</Link>
          </div>
        ) : (<>
          <p className="muted" style={{ marginTop: 0 }}>The editable transcript appears here after the first edit. Until then, quote the first and last words of a part to remove.</p>
          {dels.some((d) => d.kind === "episode") && (
            <button className="ghost" style={{ marginBottom: 14 }} disabled={working || gone} onClick={() => queue("full", { only: ["words"] })}>
              <Icon name="spark" size={16} />Prepare transcript (takes a few minutes)
            </button>
          )}
          {p.removals.filter((r) => r.start == null).map((r: Removal, i: number) => (
            <div className="row" key={i} style={{ marginBottom: 10 }}>
              <Icon name="scissors" />
              <input aria-label="Cut starts with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_start ?? ""} placeholder="Starts with…" onChange={(e) => savePhraseCuts(p.removals.map((x) => x === r ? { ...x, phrase_start: e.target.value } : x))} />
              <input aria-label="Cut ends with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_end ?? ""} placeholder="…ends with" onChange={(e) => savePhraseCuts(p.removals.map((x) => x === r ? { ...x, phrase_end: e.target.value } : x))} />
              <button className="ghost" onClick={() => saveProject({ removals: p.removals.filter((x) => x !== r) })}>Remove</button>
            </div>
          ))}
          <div className="row">
            <button className="ghost" onClick={() => setP({ ...p, removals: [...p.removals, { phrase_start: "", phrase_end: "" }] })}><Icon name="plus" size={16} />Add a cut</button>
            <span className="dim" style={{ fontSize: 13 }}>Saved automatically{saved ? " ✓" : ""}</span>
          </div>
        </>)}
      </div>

      <h2 id="settings"><span className="step">04</span>Edit <em>settings.</em></h2>
      <div className="card">
        <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))" }}>
          <div>
            <label htmlFor="quality">Episode quality</label>
            <select id="quality" value={String(p.outputs?.resolution ?? 1080)}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, resolution: +e.target.value } })}>
              <option value="1080">1080p (faster, smaller files)</option>
              <option value="2160">4K (needs 4K cameras)</option>
            </select>
          </div>
          <div style={{ gridColumn: "1 / -1" }}>
            <label>Color look</label>
            <LookPicker value={String(p.outputs?.look ?? "cinematic")} strength={Number(p.outputs?.look_strength ?? 1)} previews={lookPreviews}
              disabled={gone} onChange={(look, look_strength) => saveProject({ outputs: { ...p.outputs, look, look_strength } })}
              onPreview={working ? undefined : () => queue("inspect")} />
          </div>
          <div>
            <label htmlFor="mainaudio">Main audio</label>
            <select id="mainaudio" value={String(p.outputs?.audio_main ?? "")}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, audio_main: e.target.value } })}>
              <option value="">Automatic (best mic for whoever is talking)</option>
              {audioTracks.map((t) => (
                <option key={t.id} value={t.label}>Recording {t.label}{!t.mic_for || t.mic_for === "mix" ? " (full mix)" : ` (${people.find((x) => x.slug === t.mic_for)?.name ?? t.mic_for}’s mic)`} only, episode starts &amp; ends with it</option>
              ))}
              {video.map((c) => <option key={c.id} value={c.label}>Camera {c.label} sound only</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="mics">Microphones</label>
            <select id="mics" disabled={!!p.outputs?.audio_main} value={String(p.outputs?.audio_mix ?? "auto")}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, audio_mix: e.target.value } })}>
              <option value="auto">{audioTracks.length ? "Audio recordings + closest camera mic" : "Combine camera mics (closest mic per speaker)"}</option>
              <option value="master">{audioTracks.length ? "Audio recordings, else main camera" : "Main-sound camera only"}</option>
            </select>
          </div>
        </div>
        <div style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <strong style={{ display: "block", marginBottom: 4 }}>Clip captions</strong>
          <p className="dim" style={{ margin: "0 0 10px", fontSize: 13 }}>How the words look on your clips and viral clips. Uses your show color.</p>
          <CaptionStyles value={p.outputs?.caption_style as string | undefined} accent={kitAccent}
            onChange={(v) => saveProject({ outputs: { ...p.outputs, caption_style: v } })} />
        </div>
        <div style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <strong style={{ display: "block", marginBottom: 10 }}>Name lower thirds</strong>
          <LowerThirds style={{ ...(kit?.lower_thirds ?? {}), ...((p.outputs?.lower_thirds as LTStyle) ?? {}) }} brandAccent={kitAccent} people={people}
            showName={kitShow} guestSub={p.guest_subline}
            onStyle={(lt) => saveProject({ outputs: { ...p.outputs, lower_thirds: lt } })}
            onTitle={async (person, title) => {
              setPeople(people.map((x) => (x.id === person.id ? { ...x, title } : x)));
              await supabase.from("people").update({ title }).eq("id", person.id);
              setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
            }} />
        </div>
        {/* one main action; the rest under More options */}
        <div style={{ paddingTop: 16, borderTop: "1px solid var(--line)" }}>
          <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
            <button disabled={!!blockReason} onClick={() => queue("full")}>
              <Icon name="spark" size={16} />{working ? "Working…" : hasEdit ? "Update edit" : "Start edit"}
            </button>
            {unapplied && !working && <span className="badge processing">Changes not applied yet</span>}
          </div>
          {blockReason && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>{blockReason}</p>}
          {!blockReason && hasEdit && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>Re-renders only what changed. Updating an episode doesn’t use another episode from your plan.</p>}
          <details style={{ marginTop: 16 }}>
            <summary className="muted" style={{ cursor: "pointer" }}>More options</summary>
            <div style={{ padding: "12px 0 4px", display: "grid", gap: 16 }}>
              <div>
                <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                  <span className="muted">Preview minutes</span>
                  <input aria-label="Preview start minute" type="number" min={0} step={0.5} className="mono" style={{ width: 90 }} value={preview.start} onChange={(e) => setPreview({ ...preview, start: +e.target.value })} />
                  <span className="muted">to</span>
                  <input aria-label="Preview end minute" type="number" min={0} step={0.5} className="mono" style={{ width: 90 }} value={preview.end} onChange={(e) => setPreview({ ...preview, end: +e.target.value })} />
                  <button className="ghost" disabled={!!blockReason || !!previewErr} onClick={() => queue("preview", { start: preview.start * 60, end: preview.end * 60, only: ["episode", "trailer"] })}>Make preview</button>
                </div>
                <p className={previewErr ? "bad" : "dim"} style={{ fontSize: 13, margin: "6px 0 0" }}>{previewErr || "A quick test render of a few minutes, to check the look and sound before the full edit."}</p>
              </div>
              <div>
                <button className="ghost" disabled={gone || working} onClick={() => queue("inspect")}>Re-check faces</button>
                <p className="dim" style={{ fontSize: 13, margin: "6px 0 0" }}>{gone || working ? blockReason : "Run the camera check again, for example after replacing a camera file."}</p>
              </div>
              <div style={{ gridColumn: "1 / -1" }}>
                <MakePicker outputs={(p.outputs ?? {}) as Record<string, unknown>} disabled={gone}
                  onChange={(o) => saveProject({ outputs: o })} />
              </div>
              <div style={{ gridColumn: "1 / -1" }}>
                <SyncReport jobs={jobs} disabled={working || gone} onFix={() => queue("redo", { stage: "resync" })} />
              </div>
              <div>
                <button className="ghost" disabled={!!blockReason || !hasEdit} onClick={() => queue("redo", { stage: "edit" })}>Rebuild the edit from scratch</button>
                <p className="dim" style={{ fontSize: 13, margin: "6px 0 0" }}>{!hasEdit ? "Available after the first edit." : "Re-plans every camera switch and re-renders everything. Slower; use Update edit for normal changes."}</p>
              </div>
            </div>
          </details>
        </div>
      </div>

      <div className="card row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginTop: 32 }}>
        <span className="muted" style={{ fontSize: 14 }}>Delete this project: its footage, every finished file and its settings. This can’t be undone.</span>
        <button className="ghost" disabled={working} onClick={deleteProject}
          style={confirmProject ? { borderColor: "var(--bad)", color: "var(--bad)" } : undefined}>
          <Icon name="trash" size={16} />{confirmProject ? "Click again to delete the whole project" : "Delete project"}
        </button>
      </div>
        {outputs.some((g) => g.kind === "part") && (
          <div className="card" id="parts">
            <strong>Full-quality parts</strong>
            <span className="dim" style={{ fontSize: 13, marginLeft: 8 }}>the episode in ~5-minute pieces with uncompressed sound, for your own editor</span>
            <table><tbody>
              {outputs.filter((g) => g.kind === "part").flatMap((g) => g.items.map((d) => (
                <tr key={d.id}><td className="muted">{d.title.replace(/_/g, " ")}</td><td className="mono dim">{size(d.bytes)}</td>
                  <td style={{ textAlign: "right" }}>{urls[`dl:${d.id}`] && <a href={urls[`dl:${d.id}`]}>Download</a>}</td></tr>
              )))}
            </tbody></table>
          </div>
        )}
        </>)}
      </>)}
    </>
  );
}
