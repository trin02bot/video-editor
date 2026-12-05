"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import type { Camera, Deliverable, Job, Person, Project } from "@/lib/types";
import Icon from "@/components/Icon";
import Processing from "@/components/Processing";
import TranscriptEditor, { type Word } from "@/components/TranscriptEditor";
import VideoEditor, { type Tag } from "@/components/VideoEditor";
import LowerThirds, { type LTStyle } from "@/components/LowerThirds";
import { settingsSnapshot } from "@/lib/guide";

/** Full-screen editing for a finished episode: cuts on the video or the transcript, name tags, tag style. */
export default function EditPage({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<Project | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [cams, setCams] = useState<Camera[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [episode, setEpisode] = useState<Deliverable | null>(null);
  const [src, setSrc] = useState("");
  const [words, setWords] = useState<Word[] | null>(null);
  const [tl, setTl] = useState<{ keep: [number, number][]; fps: number; job: string; tags: Tag[] } | null>(null);
  const [kit, setKit] = useState<{ accent: string; show_name: string; lower_thirds?: LTStyle | null } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState("");
  const epId = useRef<string | null>(null);
  const [exportUrl, setExportUrl] = useState("");
  const [parts, setParts] = useState<(Deliverable & { url?: string })[]>([]);

  async function load() {
    const [a, b, c, d, e, t] = await Promise.all([
      supabase.from("projects").select("*").eq("id", params.id).single(),
      supabase.from("people").select("*").eq("project_id", params.id),
      supabase.from("cameras").select("*").eq("project_id", params.id),
      supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }).limit(5),
      supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "episode").order("created_at", { ascending: false }).limit(1),
      supabase.from("transcripts").select("words, keep, keep_fps, keep_job, tags").eq("project_id", params.id).maybeSingle(),
    ]);
    setP(a.data); setPeople(b.data ?? []); setCams(c.data ?? []); setJobs(d.data ?? []);
    const ep = (e.data ?? [])[0] ?? null; setEpisode(ep);
    if (ep && ep.id !== epId.current) {                // only reload the player when a new version arrives
      epId.current = ep.id;
      const b = supabase.storage.from("deliverables");
      const [s, x] = await Promise.all([b.createSignedUrl(ep.storage_path, 6 * 3600), b.createSignedUrl(ep.storage_path, 6 * 3600, { download: true })]);
      setSrc(s.data?.signedUrl ?? ""); setExportUrl(x.data?.signedUrl ?? "");
    }
    const ex = await supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "excerpt").order("created_at", { ascending: false }).limit(20);
    const exs = (ex.data ?? []) as Deliverable[];
    if (exs.length) {
      const sg = await supabase.storage.from("deliverables").createSignedUrls(exs.map((d) => d.storage_path), 6 * 3600, { download: true });
      setParts(exs.map((d, i) => ({ ...d, url: sg.data?.[i]?.signedUrl ?? undefined })));
    } else setParts([]);
    setWords((t.data?.words as Word[] | undefined) ?? null);
    setTl(t.data?.keep ? { keep: t.data.keep as [number, number][], fps: t.data.keep_fps ?? 30, job: t.data.keep_job, tags: (t.data.tags as Tag[] | null) ?? [] } : null);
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

  if (!p) return <p className="muted">Loading…</p>;
  const gone = !!p.footage_deleted_at;
  const working = jobs.some((j) => j.kind !== "excerpt" && (j.status === "queued" || j.status === "running"));   // exporting a part never blocks editing
  const job = jobs.find((j) => j.kind !== "excerpt" && j.status === "running") ?? jobs.find((j) => j.kind !== "excerpt" && j.status === "queued");
  const video = cams.filter((c) => (c.kind ?? "video") === "video");
  const mapped = video.length > 0 && video.every((c) => c.person_order.length > 0);
  const lt = (p.outputs?.lower_thirds ?? {}) as { manual?: boolean; tags?: Tag[] } & Record<string, unknown>;
  const ready = !!(episode && src && tl && tl.job === episode.job_id);

  async function saveProject(patch: Partial<Project>) {
    setP({ ...p!, ...patch }); setDirty(true);
    await supabase.from("projects").update(patch).eq("id", p!.id);
    setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
  }
  async function exportPart(start: number, end: number) {
    const fmt = (x: number) => `${Math.floor(x / 60)}m${String(Math.floor(x % 60)).padStart(2, "0")}s`;
    const { error } = await supabase.from("jobs").insert({ project_id: p!.id, kind: "excerpt", params: { start, end, title: `${p!.name} ${fmt(start)}-${fmt(end)}` } });
    setSaved(error ? "That export didn't start. Try again." : "Exporting that part… it shows up below in a minute or two.");
    setTimeout(() => setSaved(""), 6000); load();
  }
  async function apply() {
    if (working) return;
    setDirty(false);
    const { error } = await supabase.from("jobs").insert({ project_id: p!.id, kind: "full", params: { reason: "manual edit", settings: settingsSnapshot(p!, cams, people) } });
    if (error) setSaved("That didn't start. Please try again.");
    load();
  }

  const applyBar = (
    <div className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
      <span className="dim" style={{ fontSize: 13 }}>
        {gone ? "The raw footage was deleted, so this episode can't be re-rendered." : working
          ? "An edit is running. Keep marking changes; Apply when it finishes."
          : dirty ? "You have changes that aren't in the video yet." : "Changes are saved as you go. Apply renders them (only what changed)."}
        {saved && <span style={{ marginLeft: 8, color: "var(--good, #3ecf8e)" }}>{saved}</span>}
      </span>
      <span className="row" style={{ gap: 10 }}>
        {exportUrl && <a className="btn ghost" href={exportUrl} title={dirty ? "Exports the current version; apply your changes first to include them" : undefined}><Icon name="download" size={16} />Export episode</a>}
        <button disabled={!mapped || gone || working || !dirty} onClick={apply}><Icon name="scissors" size={16} />Apply changes</button>
      </span>
    </div>
  );

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
        <div style={{ minWidth: 0 }}>
          <Link href={`/projects/${p.id}`} className="muted" style={{ fontSize: 14 }}>← Back to {p.name}</Link>
          <h1 style={{ marginTop: 6 }}>Edit <em>video.</em></h1>
        </div>
      </div>

      {job && <Processing job={job} />}

      <div className="card" style={{ position: "sticky", top: 8, zIndex: 5 }}>{applyBar}</div>

      <div className="card">
        {ready ? (
          <VideoEditor src={src} keep={tl!.keep} fps={tl!.fps} removals={p.removals} disabled={gone}
            onChange={(r) => saveProject({ removals: r })}
            note="Cuts are made on the original recordings, so the sound and picture stay in sync."
            onExportPart={exportPart}
            tagStyle={{ accent: kit?.accent, ...(kit?.lower_thirds ?? {}), ...(lt as LTStyle) }}
            people={people} manual={!!lt.manual} tags={lt.manual ? (lt.tags ?? []) : tl!.tags}
            onTags={(tags) => saveProject({ outputs: { ...p.outputs, lower_thirds: { ...lt, manual: true, tags } } })}
            onResetTags={() => { const { manual: _m, tags: _t, ...rest } = lt; saveProject({ outputs: { ...p.outputs, lower_thirds: rest } }); }} />
        ) : (
          <p className="muted" style={{ margin: 0 }}>
            {!episode ? "The video editor opens after the first full edit is delivered."
              : working ? "Getting the latest version ready… this opens as soon as the current edit delivers its episode."
                : "This episode was made before video editing existed. Tap “Update edit” on the episode’s Settings tab once, and the editor opens here when it’s done."}
          </p>
        )}
      </div>

      {(parts.length > 0 || jobs.some((j) => j.kind === "excerpt" && (j.status === "queued" || j.status === "running"))) && (<>
        <h2>Exported <em>parts.</em></h2>
        <div className="card">
          {jobs.filter((j) => j.kind === "excerpt" && (j.status === "queued" || j.status === "running")).map((j) => (
            <div key={j.id} className="row" style={{ justifyContent: "space-between", padding: "8px 0" }}><span className="muted">{String((j.params as Record<string, unknown>)?.title ?? "Part")}</span><span className="pill-status editing">Exporting</span></div>
          ))}
          {jobs.filter((j) => j.kind === "excerpt" && j.status === "failed").slice(0, 1).map((j) => <p key={j.id} className="bad" style={{ margin: "6px 0" }}>{j.error}</p>)}
          {parts.map((d) => (
            <div key={d.id} className="row" style={{ justifyContent: "space-between", padding: "8px 0", borderTop: "1px solid var(--line)" }}>
              <span>{d.title.replace(/_/g, " ")} <span className="dim mono" style={{ fontSize: 12 }}>{d.bytes ? `${(d.bytes / 1e6).toFixed(0)} MB` : ""}</span></span>
              {d.url && <a className="btn ghost" href={d.url}><Icon name="download" size={16} />Download</a>}
            </div>
          ))}
        </div>
      </>)}

      <h2>Name tag <em>style.</em></h2>
      <div className="card">
        <LowerThirds style={(lt as LTStyle) ?? {}} brandAccent={kit?.accent ?? "#2F8BFF"} people={people}
          showName={kit?.show_name ?? ""} guestSub={p.guest_subline}
          onStyle={(s) => saveProject({ outputs: { ...p.outputs, lower_thirds: { ...lt, ...s } } })}
          onTitle={async (person, title) => {
            setPeople(people.map((x) => (x.id === person.id ? { ...x, title } : x)));
            await supabase.from("people").update({ title }).eq("id", person.id); setDirty(true);
          }} />
      </div>

      <h2>Cut by <em>transcript.</em></h2>
      <div className="card">
        {words && words.length
          ? <TranscriptEditor words={words} people={people} removals={p.removals} disabled={gone} onChange={(r) => saveProject({ removals: r })} />
          : <p className="muted" style={{ margin: 0 }}>The transcript appears here after the first full edit.</p>}
      </div>

      <div className="card">{applyBar}</div>
    </>
  );
}
