"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import type { Camera, Deliverable, Job, Person, Project, Removal } from "@/lib/types";
import Icon from "@/components/Icon";
import Processing from "@/components/Processing";
import TranscriptEditor, { type Word } from "@/components/TranscriptEditor";
import { type Tag } from "@/components/VideoEditor";
import CapEditor, { type Pick } from "@/components/CapEditor";
import LowerThirds, { type LTStyle } from "@/components/LowerThirds";
import LookPicker from "@/components/LookPicker";
import { previewLut } from "@/lib/looks";
import { lastEditSnapshot, settingsSnapshot } from "@/lib/guide";

/** Full-screen editing for a finished episode: cuts on the video or the transcript, name tags, tag style. */
export default function EditPage({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<Project | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [seekTo, setSeekTo] = useState<{ t: number; n: number } | undefined>(undefined);
  const [cams, setCams] = useState<Camera[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [episode, setEpisode] = useState<Deliverable | null>(null);
  const [src, setSrc] = useState("");
  const [words, setWords] = useState<Word[] | null>(null);
  const [tl, setTl] = useState<{ keep: [number, number][]; fps: number; job: string; tags: Tag[]; shots: [string, number][] } | null>(null);
  const [kit, setKit] = useState<{ accent: string; show_name: string; lower_thirds?: LTStyle | null } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState("");
  const epId = useRef<string | null>(null);
  const [exportUrl, setExportUrl] = useState("");
  const [lookPrev, setLookPrev] = useState<Record<string, string>>({});
  const [baked, setBaked] = useState<{ look: string; strength: number } | null>(null);   // the look in the video on screen
  const [parts, setParts] = useState<(Deliverable & { url?: string })[]>([]);

  // ---- every edit is one step in a shared history (undo/redo) and is saved the moment it's made
  type Doc = { removals: Removal[]; lt: Record<string, unknown>; picks: Pick[]; splits: number[]; titles: Record<string, string>; look: string; ls: number };
  const pRef = useRef<Project | null>(null); pRef.current = p;
  const peopleRef = useRef<Person[]>([]); peopleRef.current = people;
  const epRef = useRef<Deliverable | null>(null); epRef.current = episode;
  const lsSplits = useRef<number[]>([]);
  const past = useRef<Doc[]>([]); const future = useRef<Doc[]>([]); const lastKey = useRef<{ key: string; t: number } | null>(null);
  const [, bump] = useState(0);
  const [save, setSave] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const chain = useRef<Promise<void>>(Promise.resolve()); const pending = useRef(0);
  const docNow = (): Doc => {
    const pp = pRef.current!, es = pp.outputs?.editor_splits as { job?: string; at?: number[] } | undefined;
    return { removals: pp.removals ?? [], lt: (pp.outputs?.lower_thirds ?? {}) as Record<string, unknown>, picks: (pp.outputs?.camera_overrides ?? []) as Pick[],
      splits: es && es.job === epRef.current?.job_id ? es.at ?? [] : lsSplits.current, titles: Object.fromEntries(peopleRef.current.map((x) => [x.id, x.title ?? ""])),
      look: String(pp.outputs?.look ?? "cinematic"), ls: Number(pp.outputs?.look_strength ?? 1) };
  };
  function persist(patch: Partial<Project>, titles: [string, string][]) {
    pending.current += 1; setSave("saving");
    chain.current = chain.current.then(async () => {
      let ok = false;
      for (let i = 0; i < 4 && !ok; i++) {
        const { error } = await supabase.from("projects").update(patch).eq("id", pRef.current!.id);
        const te = await Promise.all(titles.map(([id, title]) => supabase.from("people").update({ title }).eq("id", id)));
        ok = !error && te.every((r) => !r.error);
        if (!ok) await new Promise((r) => setTimeout(r, 1500 * (i + 1)));
      }
      pending.current -= 1;
      setSave(!ok ? "error" : pending.current ? "saving" : "saved");
    });
  }
  function applyDoc(d: Doc) {
    const pp = pRef.current!;
    const outputs = { ...(pp.outputs ?? {}), lower_thirds: d.lt, camera_overrides: d.picks, look: d.look, look_strength: d.ls, editor_splits: { job: epRef.current?.job_id ?? null, at: d.splits } };
    const next = { ...pp, removals: d.removals, outputs } as Project; pRef.current = next; setP(next);
    const changed = peopleRef.current.filter((x) => d.titles[x.id] !== undefined && (x.title ?? "") !== d.titles[x.id]);
    if (changed.length) { const ppl = peopleRef.current.map((x) => (d.titles[x.id] !== undefined ? { ...x, title: d.titles[x.id] } : x)); peopleRef.current = ppl; setPeople(ppl); }
    setDirty(true);
    persist({ removals: d.removals, outputs } as Partial<Project>, changed.map((x) => [x.id, d.titles[x.id]]));
  }
  /** One edit. Rapid repeats of the same control (dragging a color, typing a title) count as one step. */
  function commit(change: (d: Doc) => Doc, key?: string) {
    if (!pRef.current) return;
    const cur = docNow(), now = Date.now();
    if (!(key && lastKey.current?.key === key && now - lastKey.current.t < 1200)) past.current = [...past.current.slice(-99), cur];
    lastKey.current = key ? { key, t: now } : null;
    future.current = []; applyDoc(change(cur)); bump((x) => x + 1);
  }
  function undo() { const prev = past.current.pop(); if (!prev) return; future.current.push(docNow()); lastKey.current = null; applyDoc(prev); bump((x) => x + 1); }
  function redo() { const nxt = future.current.pop(); if (!nxt) return; past.current.push(docNow()); lastKey.current = null; applyDoc(nxt); bump((x) => x + 1); }
  useEffect(() => {                                  // don't lose an edit that's still saving
    const warn = (e: BeforeUnloadEvent) => { if (pending.current) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, []);

  async function load() {
    const [a, b, c, d, e, t] = await Promise.all([
      supabase.from("projects").select("*").eq("id", params.id).single(),
      supabase.from("people").select("*").eq("project_id", params.id),
      supabase.from("cameras").select("*").eq("project_id", params.id),
      supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }).limit(5),
      supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "episode").order("created_at", { ascending: false }).limit(1),
      supabase.from("transcripts").select("words, keep, keep_fps, keep_job, tags, shots").eq("project_id", params.id).maybeSingle(),
    ]);
    setP(a.data); setPeople(b.data ?? []); setCams(c.data ?? []); setJobs(d.data ?? []);
    const ep = (e.data ?? [])[0] ?? null; setEpisode(ep);
    if (ep) { try { lsSplits.current = JSON.parse(localStorage.getItem(`splits:${params.id}:${ep.job_id}`) || "[]"); } catch { /* none */ } }
    if (ep && ep.id !== epId.current) {                // only reload the player when a new version arrives
      epId.current = ep.id;
      const b = supabase.storage.from("deliverables");
      const [s, x] = await Promise.all([b.createSignedUrl(ep.storage_path, 6 * 3600), b.createSignedUrl(ep.storage_path, 6 * 3600, { download: true })]);
      setSrc(s.data?.signedUrl ?? ""); setExportUrl(x.data?.signedUrl ?? "");
      // which look this version was rendered with, so the live preview can swap it for the one picked now
      const ej = await supabase.from("jobs").select("params").eq("id", ep.job_id).maybeSingle();
      let o: Record<string, unknown> = {};
      try { o = JSON.parse(String((ej.data?.params as Record<string, unknown> | null)?.settings ?? "{}")).o ?? {}; } catch { /* older render */ }
      setBaked({ look: String(o.look ?? "cinematic"), strength: Number(o.look_strength ?? 1) });
    }
    const ex = await supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "excerpt").order("created_at", { ascending: false }).limit(20);
    const exs = (ex.data ?? []) as Deliverable[];
    if (exs.length) {
      const sg = await supabase.storage.from("deliverables").createSignedUrls(exs.map((d) => d.storage_path), 6 * 3600, { download: true });
      setParts(exs.map((d, i) => ({ ...d, url: sg.data?.[i]?.signedUrl ?? undefined })));
    } else setParts([]);
    const lp = await supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "look_preview").order("created_at", { ascending: false }).limit(20);
    const lps = ((lp.data ?? []) as Deliverable[]).filter((d, _, all) => d.job_id === all[0].job_id);
    if (lps.length) {
      const sg = await supabase.storage.from("deliverables").createSignedUrls(lps.map((d) => d.storage_path), 6 * 3600);
      setLookPrev(Object.fromEntries(lps.map((d, i) => [d.title, sg.data?.[i]?.signedUrl ?? ""]).filter(([, u]) => u)));
    }
    setWords((t.data?.words as Word[] | undefined) ?? null);
    setTl(t.data?.keep ? { keep: t.data.keep as [number, number][], fps: t.data.keep_fps ?? 30, job: t.data.keep_job, tags: (t.data.tags as Tag[] | null) ?? [], shots: (t.data.shots as [string, number][] | null) ?? [] } : null);
    if (a.data?.brand_kit_id && !kit) {
      const k = await supabase.from("brand_kits").select("accent, show_name, lower_thirds").eq("id", a.data.brand_kit_id).maybeSingle(); setKit(k.data);
    }
  }
  useEffect(() => {
    if (!uid) return;
    load();
    const ch = supabase.channel(`edit-${params.id}`)
      .on("postgres_changes", { event: "*", schema: "public", table: "jobs", filter: `project_id=eq.${params.id}` }, async () => {
        // progress ticks only refresh the job list; the transcript and video reload when a new episode arrives
        const d = await supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }).limit(5);
        setJobs(d.data ?? []);
        if ((d.data ?? []).some((j) => j.kind === "excerpt" && j.status === "done")) load();
      })
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "deliverables", filter: `project_id=eq.${params.id}` }, load)
      .subscribe();
    return () => { supabase.removeChannel(ch); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uid]);

  const lookNow = String(p?.outputs?.look ?? "cinematic"), lsNow = Number(p?.outputs?.look_strength ?? 1);
  const lut = useMemo(() => (baked ? previewLut(baked, { look: lookNow, strength: lsNow }) : null), [baked, lookNow, lsNow]);
  if (!p) return <p className="muted">Loading…</p>;
  const gone = !!p.footage_deleted_at;
  const working = jobs.some((j) => j.kind !== "excerpt" && (j.status === "queued" || j.status === "running"));   // exporting a part never blocks editing
  const job = jobs.find((j) => j.kind !== "excerpt" && j.status === "running") ?? jobs.find((j) => j.kind !== "excerpt" && j.status === "queued");
  const video = cams.filter((c) => (c.kind ?? "video") === "video");
  const mapped = video.length > 0 && video.every((c) => c.person_order.length > 0);
  const lt = (p.outputs?.lower_thirds ?? {}) as { manual?: boolean; tags?: Tag[] } & Record<string, unknown>;
  const ready = !!(episode && src && tl && tl.job === episode.job_id);

  async function exportPart(start: number, end: number) {
    const fmt = (x: number) => `${Math.floor(x / 60)}m${String(Math.floor(x % 60)).padStart(2, "0")}s`;
    const { error } = await supabase.from("jobs").insert({ project_id: p!.id, kind: "excerpt", params: { start, end, title: `${p!.name} ${fmt(start)}-${fmt(end)}` } });
    setSaved(error ? "That export didn't start. Try again." : "Exporting that part… it shows up below in a minute or two.");
    setTimeout(() => setSaved(""), 6000); load();
  }
  async function apply() {
    if (working) return;
    // fastest path first: only new cuts -> cut the finished file (no re-render); otherwise re-render just the episode
    const now = settingsSnapshot(p!, cams, people), last = lastEditSnapshot(jobs);
    const strip = (x: string) => { try { const o = JSON.parse(x); const r = o.removals ?? []; delete o.removals; return { rest: JSON.stringify(o), r: (r as Removal[]).map((y) => JSON.stringify(y)) }; } catch { return null; } };
    const a = last ? strip(last) : null, b = strip(now);
    const cutsOnly = !!a && !!b && a.rest === b.rest && a.r.every((x) => b.r.includes(x)) && (p!.removals ?? []).every((r) => r.start != null && r.end != null);
    setDirty(false);
    const { error } = await supabase.from("jobs").insert({ project_id: p!.id, kind: cutsOnly ? "redo" : "full",
      params: cutsOnly ? { mode: "cut", reason: "manual edit", settings: now } : { reason: "manual edit", settings: now, only: ["episode", "transcript"] } });
    setSaved(error ? "That didn't start. Please try again." : cutsOnly ? "Exporting your cuts. This usually takes a few minutes." : "Rendering your changes (only the parts that changed). Export downloads the new version when it's done.");
    load();
  }


  // changes not in the rendered video yet: deleted parts still visible in it, or edited name tags
  const pendingCuts = tl ? p.removals.filter((r) => r.start != null && r.end != null && tl.keep.some(([a, b]) => r.end! > a / tl.fps + 0.05 && r.start! < b / tl.fps - 0.05)).length : 0;
  const snap = lastEditSnapshot(jobs);
  const unapplied = !!snap && snap !== settingsSnapshot(p, cams, people);
  const changes = pendingCuts + ((dirty || unapplied) && !pendingCuts ? 1 : 0);
  const canRender = mapped && !gone && !working;

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <Link href={`/projects/${p.id}`} className="muted" style={{ fontSize: 14 }}>← {p.name}</Link>
          <h1 style={{ margin: "4px 0 0", fontSize: 30 }}>Edit video</h1>
        </div>
        <div className="row" style={{ gap: 10 }}>
          {save !== "idle" && <span className={`savestate ${save}`} role="status">{save === "saving" ? "Saving…" : save === "saved" ? "✓ All changes saved" : "Not saved: check your connection"}{save === "error" && <button className="quiet" onClick={() => applyDoc(docNow())}>Retry</button>}</span>}
          <span className="row" style={{ gap: 2 }}>
            <button className="quiet" aria-label="Undo" title="Undo (⌘Z)" disabled={!past.current.length} onClick={undo}><Icon name="undo" size={20} /></button>
            <button className="quiet" aria-label="Redo" title="Redo (⇧⌘Z)" disabled={!future.current.length} onClick={redo}><span style={{ display: "inline-flex", transform: "scaleX(-1)" }}><Icon name="undo" size={20} /></span></button>
          </span>
          {saved && <span className="muted" style={{ fontSize: 13 }}>{saved}</span>}
          {changes > 0 ? (<>
            {exportUrl && <a className="btn ghost" href={exportUrl} title="Downloads the version without your new changes">Download current</a>}
            <button disabled={!canRender} onClick={apply} title={!canRender ? (working ? "Wait for the current edit to finish" : gone ? "The raw footage was deleted" : "") : undefined}>
              <Icon name="spark" size={18} />Export · render {changes} change{changes === 1 ? "" : "s"}
            </button>
          </>) : exportUrl ? <a className="btn dl primary" href={exportUrl}><Icon name="download" size={18} />Export</a> : null}
        </div>
      </div>
      {changes > 0 && !working && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0", textAlign: "right" }}>Rendering only redoes what changed. The new version replaces the old one when it’s done.</p>}

      {job && <div style={{ marginTop: 14 }}><Processing job={job} /></div>}

      <div style={{ marginTop: 18 }}>
        {ready ? (
          <CapEditor lut={lut} src={src} keep={tl!.keep} fps={tl!.fps} shots={tl!.shots} storageKey={`${p.id}:${episode!.job_id}`}
            removals={p.removals} onRemovals={(r) => commit((d) => ({ ...d, removals: r }))} disabled={gone} seekTo={seekTo}
            cameras={video.map((c) => c.label)} picks={(p.outputs?.camera_overrides ?? []) as Pick[]}
            onPicks={(picks) => commit((d) => ({ ...d, picks }))}
            splits={docNow().splits} onSplits={(sp) => commit((d) => ({ ...d, splits: sp }))}
            onUndo={undo} onRedo={redo} canUndo={past.current.length > 0} canRedo={future.current.length > 0}
            onExportPart={exportPart} people={people}
            tagStyle={{ accent: kit?.accent, ...(kit?.lower_thirds ?? {}), ...(lt as LTStyle) }}
            tags={lt.manual ? (lt.tags ?? []) : tl!.tags}
            onTags={(tags) => commit((d) => ({ ...d, lt: { ...d.lt, manual: true, tags } }))} />
        ) : (
          <div className="card"><p className="muted" style={{ margin: 0 }}>
            {!episode ? "The editor opens after the first edit is delivered."
              : working ? "Getting the latest version ready. The editor opens as soon as it's delivered."
                : "This episode was made before the editor existed. Tap “Update edit” on the episode’s Settings tab once, and the editor opens here when it’s done."}
          </p></div>
        )}
      </div>

      {(parts.length > 0 || jobs.some((j) => j.kind === "excerpt" && (j.status === "queued" || j.status === "running"))) && (
        <div className="card" style={{ marginTop: 18 }}>
          <strong>Downloaded parts</strong>
          {jobs.filter((j) => j.kind === "excerpt" && (j.status === "queued" || j.status === "running")).map((j) => (
            <div key={j.id} className="row" style={{ justifyContent: "space-between", padding: "8px 0" }}><span className="muted">{String((j.params as Record<string, unknown>)?.title ?? "Part")}</span><span className="pill-status editing">Preparing</span></div>
          ))}
          {jobs.filter((j) => j.kind === "excerpt" && j.status === "failed").slice(0, 1).map((j) => <p key={j.id} className="bad" style={{ margin: "6px 0" }}>{j.error}</p>)}
          {parts.map((d) => (
            <div key={d.id} className="row" style={{ justifyContent: "space-between", padding: "8px 0", borderTop: "1px solid var(--line)" }}>
              <span>{d.title.replace(/_/g, " ")} <span className="dim mono" style={{ fontSize: 12 }}>{d.bytes ? `${(d.bytes / 1e6).toFixed(0)} MB` : ""}</span></span>
              {d.url && <a className="btn dl" href={d.url}><Icon name="download" size={16} />Download</a>}
            </div>
          ))}
        </div>
      )}

      <details className="card" style={{ marginTop: 18 }} open>
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Edit by text <span className="dim" style={{ fontWeight: 400, fontSize: 13 }}>· select words to cut them, remove “um”s in one click</span></summary>
        <div style={{ marginTop: 14 }}>
          {words && words.length
            ? <TranscriptEditor words={words} people={people} removals={p.removals} disabled={gone} onChange={(r) => commit((d) => ({ ...d, removals: r }))}
                onSeek={ready ? (t) => setSeekTo({ t, n: Date.now() }) : undefined} />
            : <p className="muted" style={{ margin: 0 }}>The transcript appears here after the first edit.</p>}
        </div>
      </details>

      <details className="card" open id="color">
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Color look <span className="dim" style={{ fontWeight: 400, fontSize: 13 }}>· pick Original to remove all color grading</span></summary>
        <div style={{ marginTop: 14 }}>
          <LookPicker value={String(p.outputs?.look ?? "cinematic")} strength={Number(p.outputs?.look_strength ?? 1)} previews={lookPrev} disabled={gone}
            onChange={(look, ls) => commit((d) => ({ ...d, look, ls }), "look")}
            onPreview={working ? undefined : async () => { await supabase.from("jobs").insert({ project_id: p.id, kind: "inspect" }); setSaved("Making the look previews… about a minute."); load(); }} />
          <p className="dim" style={{ fontSize: 13, margin: "10px 0 0" }}>The player shows the new color right away. Export to make it part of your video file.</p>
        </div>
      </details>

      <details className="card">
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Name tag look (colors, placement, titles)</summary>
        <div style={{ marginTop: 14 }}>
          <LowerThirds style={{ ...(kit?.lower_thirds ?? {}), ...((lt as LTStyle) ?? {}) }} brandAccent={kit?.accent ?? "#2F8BFF"} people={people}
            showName={kit?.show_name ?? ""} guestSub={p.guest_subline}
            onStyle={(st) => commit((d) => ({ ...d, lt: { ...d.lt, ...st } }), "style")}
            onTitle={(person, title) => commit((d) => ({ ...d, titles: { ...d.titles, [person.id]: title } }), `title:${person.id}`)} />
        </div>
      </details>
    </>
  );
}
