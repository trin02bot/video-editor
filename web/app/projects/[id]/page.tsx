"use client";
import { useEffect, useMemo, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import type { Camera, Deliverable, Job, Person, Project, Removal } from "@/lib/types";
import Icon from "@/components/Icon";
import Processing from "@/components/Processing";
import TranscriptEditor, { type Word } from "@/components/TranscriptEditor";
import { projectStatus } from "@/lib/status";
import { CaptionsView, CopyButton, TranscriptView, parsePostCaptions } from "@/components/TextOutputs";
import VideoEditor, { type Tag } from "@/components/VideoEditor";
import LowerThirds, { type LTStyle } from "@/components/LowerThirds";

const KIND_LABEL: Record<string, string> = {
  episode: "Full episode", part: "Full-quality parts", trailer: "Trailer", short: "Shorts",
  transcript: "Transcript", srt: "YouTube captions (.srt)", post_captions: "Post captions", youtube: "YouTube title & description", inspect: "Camera check",
};

export default function ProjectPage({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<Project | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [cams, setCams] = useState<Camera[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [words, setWords] = useState<Word[] | null>(null);
  const [kit, setKit] = useState<{ accent: string; show_name: string } | null>(null);
  const [tl, setTl] = useState<{ keep: [number, number][]; fps: number; job: string; tags: Tag[] } | null>(null);
  const [cutsDirty, setCutsDirty] = useState(false);
  const [dels, setDels] = useState<Deliverable[]>([]);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState({ start: 10, end: 12 });
  const [saved, setSaved] = useState("");

  async function load() {
    const [a, b, c, d, e] = await Promise.all([
      supabase.from("projects").select("*").eq("id", params.id).single(),
      supabase.from("people").select("*").eq("project_id", params.id),
      supabase.from("cameras").select("*").eq("project_id", params.id).order("label"),
      supabase.from("jobs").select("*").eq("project_id", params.id).order("created_at", { ascending: false }),
      supabase.from("deliverables").select("*").eq("project_id", params.id).order("created_at"),
    ]);
    if (a.data?.brand_kit_id) supabase.from("brand_kits").select("accent, show_name").eq("id", a.data.brand_kit_id).maybeSingle().then(({ data }) => setKit(data));
    setP(a.data); setPeople(b.data ?? []); setCams(c.data ?? []); setJobs(d.data ?? []); setDels(e.data ?? []);
    const t = await supabase.from("transcripts").select("words, keep, keep_fps, keep_job, tags").eq("project_id", params.id).maybeSingle();
    setWords((t.data?.words as Word[] | undefined) ?? null);
    setTl(t.data?.keep ? { keep: t.data.keep as [number, number][], fps: t.data.keep_fps ?? 30, job: t.data.keep_job, tags: (t.data.tags as Tag[] | null) ?? [] } : null);
  }
  useEffect(() => {
    if (!uid) return;
    load();
    const ch = supabase.channel(`project-${params.id}`)
      .on("postgres_changes", { event: "*", schema: "public", table: "jobs", filter: `project_id=eq.${params.id}` }, load)
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "deliverables", filter: `project_id=eq.${params.id}` }, load)
      .subscribe();
    return () => { supabase.removeChannel(ch); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uid]);

  // signed download links (1 hour)
  useEffect(() => {
    const missing = dels.filter((d) => !urls[d.id]);
    if (!missing.length) return;
    // two links per file: one to play in the page, one that makes the browser save the file
    const name = (d: Deliverable) => d.storage_path.split("/").pop() || d.title;
    Promise.all(missing.map(async (d) => {
      const b = supabase.storage.from("deliverables");
      const [play, save] = await Promise.all([b.createSignedUrl(d.storage_path, 3600), b.createSignedUrl(d.storage_path, 3600, { download: name(d) })]);
      return [[d.id, play.data?.signedUrl ?? ""], [`dl:${d.id}`, save.data?.signedUrl ?? ""]] as const;
    })).then((pairs) => setUrls((u) => ({ ...u, ...Object.fromEntries(pairs.flat()) })));
  }, [dels, urls]);

  // transcript, captions and post captions are shown on the page, not just offered as files
  const [texts, setTexts] = useState<Record<string, string>>({});
  useEffect(() => {
    const want = dels.filter((d) => ["transcript", "srt", "post_captions", "youtube"].includes(d.kind) && urls[d.id] && texts[d.id] === undefined);
    if (!want.length) return;
    setTexts((t) => ({ ...t, ...Object.fromEntries(want.map((d) => [d.id, ""])) }));
    want.forEach((d) => fetch(urls[d.id]).then((r) => (r.ok ? r.text() : "")).then((s) => setTexts((t) => ({ ...t, [d.id]: s }))).catch(() => {}));
  }, [dels, urls, texts]);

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
  const job = jobs.find((j) => j.status === "running") ?? jobs.find((j) => j.status === "queued")
    ?? jobs.find((j) => !(j.error ?? "").startsWith("Skipped:"));
  const inspect = dels.filter((d) => d.kind === "inspect");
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
  async function deleteFootageNow() {
    if (!confirmDelete) { setConfirmDelete(true); setTimeout(() => setConfirmDelete(false), 6000); return; }
    setConfirmDelete(false);
    await saveProject({ footage_delete_at: new Date().toISOString() } as Partial<Project>);
  }
  const working = jobs.some((j) => j.status === "queued" || j.status === "running");
  async function queue(kind: string, params: Record<string, unknown> = {}) {
    if (working) return;                                  // one job per episode at a time
    setJobs([{ id: "pending", project_id: p!.id, kind, params, status: "queued", stage: null, progress: 0, log: [], error: null, created_at: new Date().toISOString() }, ...jobs]);
    await supabase.from("jobs").insert({ project_id: p!.id, kind, params }); load();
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
  const tDel = latest("transcript"), sDel = latest("srt"), pDel = latest("post_captions"), yDel = latest("youtube"), eDel = latest("episode");
  const yt = yDel && texts[yDel.id] ? (() => {
    const s = texts[yDel.id]; const m = s.match(/^TITLE\n([\s\S]*?)\n\s*\nDESCRIPTION\n([\s\S]*)$/);
    return m ? { title: m[1].trim(), description: m[2].trim() } : { title: "", description: s.trim() };
  })() : null;
  const postCaps = pDel && texts[pDel.id] ? parsePostCaptions(texts[pDel.id]) : {};
  const clipNo = (t: string) => +(t.match(/^Short(\d+)/i)?.[1] ?? 0);
  const size = (b: number | null) => (b ? (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`) : "");
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div style={{ minWidth: 0 }}>
          <div className="eyebrow">{p.episode_label || "Project"}</div>
          <h1>{p.name}</h1>
          {p.guest_line && <div className="muted">{p.guest_line}{p.guest_subline ? ` · ${p.guest_subline}` : ""}</div>}
        </div>
        <span className={`badge ${st.cls}`} style={{ marginTop: 8 }}>{st.label}</span>
      </div>

      {job && <Processing job={job} />}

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

      {outputs.length > 0 && (<>
        <h2>Clips & <em>deliverables.</em></h2>
        {outputs.filter((g) => g.kind === "episode" || g.kind === "trailer").length > 0 && (
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
            {outputs.filter((g) => g.kind === "episode" || g.kind === "trailer").flatMap((g) => g.items.slice(-1).map((d) => (
              <div className="card" key={d.id} style={{ margin: 0 }}>
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
                  <strong>{g.label}</strong><span className="badge ready">16:9</span>
                </div>
                {urls[d.id] && <video className="thumb" controls playsInline preload="metadata" src={`${urls[d.id]}#t=0.1`} />}
                <div className="row" style={{ justifyContent: "space-between", marginTop: 12 }}>
                  <span className="mono dim" style={{ fontSize: 13 }}>{size(d.bytes)}</span>
                  {urls[`dl:${d.id}`] && <a className="btn ghost" href={urls[`dl:${d.id}`]}><Icon name="download" size={16} />Download</a>}
                </div>
              </div>
            )))}
          </div>
        )}
        {outputs.filter((g) => g.kind === "short").map((g) => (
          <div className="card" key={g.kind}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <strong>Vertical clips</strong>
              <span className="badge ready">9:16 · {g.items.length} {g.items.length === 1 ? "clip" : "clips"}{working ? " · more on the way" : ""}</span>
            </div>
            <div style={{ display: "grid", gap: 18, gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", marginTop: 14 }}>
              {g.items.map((d, i) => (
                <div key={d.id} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {urls[d.id]
                    ? <video className="thumb" style={{ aspectRatio: "9 / 16", objectFit: "cover", background: "#000" }} controls playsInline preload="metadata" src={`${urls[d.id]}#t=0.1`} />
                    : <div className="thumb" style={{ aspectRatio: "9 / 16" }} />}
                  <strong style={{ fontSize: 14, lineHeight: 1.3 }}>{clipTitle(d.title, i)}</strong>
                  {postCaps[clipNo(d.title)] && (
                    <div style={{ fontSize: 13, lineHeight: 1.45, whiteSpace: "pre-wrap", background: "var(--panel-2, rgba(127,127,127,.08))", borderRadius: 10, padding: "10px 12px" }}>
                      <div className="dim" style={{ fontSize: 11, letterSpacing: ".06em", textTransform: "uppercase", marginBottom: 4 }}>Post caption</div>
                      {postCaps[clipNo(d.title)].text}
                      <div style={{ marginTop: 8 }}><CopyButton text={postCaps[clipNo(d.title)].text} label="Copy caption" /></div>
                    </div>
                  )}
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="mono dim" style={{ fontSize: 12 }}>{size(d.bytes)}</span>
                    {urls[`dl:${d.id}`] && <a className="btn ghost" href={urls[`dl:${d.id}`]} aria-label={`Download ${clipTitle(d.title, i)}`}><Icon name="download" size={16} />Download</a>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
        {yt && (
          <div className="card">
            <strong>YouTube</strong>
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
        {outputs.some((g) => g.kind === "part") && (
          <div className="card">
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

      {eDel && urls[eDel.id] && (<>
        <h2>Edit the <em>video.</em></h2>
        <div className="card">
          {tl && tl.job === eDel.job_id ? (<>
            <VideoEditor src={urls[eDel.id]} keep={tl.keep} fps={tl.fps} removals={p.removals} disabled={gone}
              onChange={(r) => { saveProject({ removals: r }); setCutsDirty(true); }}
              note="Cuts are made on the original recordings, so the sound and picture stay in sync."
              people={people} manual={!!lt.manual} tags={lt.manual ? (lt.tags ?? []) : tl.tags}
              onTags={(tags) => { saveProject({ outputs: { ...p.outputs, lower_thirds: { ...lt, manual: true, tags } } }); setCutsDirty(true); }}
              onResetTags={() => { const { manual: _m, tags: _t, ...rest } = lt; saveProject({ outputs: { ...p.outputs, lower_thirds: rest } }); setCutsDirty(true); }} />
            <div className="row" style={{ justifyContent: "space-between", marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--line)", gap: 12, flexWrap: "wrap" }}>
              <span className="dim" style={{ fontSize: 13 }}>{working ? "An edit is running: mark your cuts and name tags now, then Apply when it finishes." : "Applying re-renders only what changed. Parts, transcript, captions and clips update too."}</span>
              <button disabled={!mapped || gone || working || !cutsDirty} onClick={() => { setCutsDirty(false); queue("full", { reason: "cuts" }); }}>
                <Icon name="scissors" size={16} />Apply changes
              </button>
            </div>
          </>) : (
            <p className="muted" style={{ margin: 0 }}>{working ? "Video editing opens here when the current edit finishes." : "Re-edit once (“Re-edit with new settings”) to turn on video editing for this episode."}</p>
          )}
        </div>
      </>)}

      <h2><span className="step">01</span>Who is <em>where.</em></h2>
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
        <p className="dim" style={{ marginBottom: 0, fontSize: 13 }}>Leave all unticked to let ShowRunner AI use every angle.</p>
      </div>

      <h2><span className="step">03</span>Edit by <em>transcript.</em></h2>
      <div className="card">
        {words && words.length ? (<>
          <TranscriptEditor words={words} people={people} removals={p.removals} disabled={gone}
            onChange={(r) => { saveProject({ removals: r }); setCutsDirty(true); }} />
          <div className="row" style={{ justifyContent: "space-between", marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
            <span className="dim" style={{ fontSize: 13 }}>Applying cuts re-renders only what changed: unchanged shots are reused, and clips containing cut words are dropped from the trailer and shorts.</span>
            <button disabled={!mapped || gone || working || !cutsDirty} onClick={() => { setCutsDirty(false); queue("full", { reason: "cuts" }); }}>
              <Icon name="scissors" size={16} />Apply cuts
            </button>
          </div>
        </>) : (<>
          <p className="muted" style={{ marginTop: 0 }}>The editable transcript appears here after the first edit. Until then, quote the first and last words of a part to remove.</p>
          {dels.some((d) => d.kind === "episode") && (
            <button className="ghost" style={{ marginBottom: 14 }} disabled={working || gone} onClick={() => queue("full", { only: ["words"] })}>
              <Icon name="spark" size={16} />Prepare transcript (takes a few minutes)
            </button>
          )}
          {p.removals.filter((r) => r.start == null).map((r: Removal, i: number) => (
            <div className="row" key={i} style={{ marginBottom: 10 }}>
              <Icon name="scissors" />
              <input aria-label="Cut starts with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_start ?? ""} placeholder="Starts with…" onChange={(e) => setP({ ...p, removals: p.removals.map((x) => x === r ? { ...x, phrase_start: e.target.value } : x) })} />
              <input aria-label="Cut ends with" style={{ flex: "1 1 200px", width: "auto" }} value={r.phrase_end ?? ""} placeholder="…ends with" onChange={(e) => setP({ ...p, removals: p.removals.map((x) => x === r ? { ...x, phrase_end: e.target.value } : x) })} />
              <button className="ghost" onClick={() => saveProject({ removals: p.removals.filter((x) => x !== r) })}>Remove</button>
            </div>
          ))}
          <div className="row">
            <button className="ghost" onClick={() => setP({ ...p, removals: [...p.removals, { phrase_start: "", phrase_end: "" }] })}><Icon name="plus" size={16} />Add a cut</button>
            <button className="ghost" onClick={() => saveProject({ removals: p.removals.filter((r) => r.start != null || (r.phrase_start && r.phrase_end)) })}>Save cuts</button>
            <span className="ok">{saved}</span>
          </div>
        </>)}
      </div>

      <h2><span className="step">04</span>The AI <em>edit.</em></h2>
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
          <div>
            <label htmlFor="look">Color grade</label>
            <select id="look" value={String(p.outputs?.look ?? "cinematic")}
              onChange={(e) => saveProject({ outputs: { ...p.outputs, look: e.target.value } })}>
              <option value="cinematic">Cinematic (rich contrast, warm skin, cool shadows)</option>
              <option value="natural">Natural (exposure &amp; color fixes only)</option>
              <option value="punchy">Punchy (bold contrast &amp; color)</option>
              <option value="none">None (as shot, white balance matched)</option>
            </select>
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
        <p className="dim" style={{ fontSize: 13 }}>Changed these after an edit? Use “Re-edit with new settings”.</p>
        <div style={{ padding: "16px 0", borderTop: "1px solid var(--line)" }}>
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10, gap: 10, flexWrap: "wrap" }}>
            <strong>Name lower thirds</strong>
            {dels.some((d) => d.kind === "episode") && (
              <button className="ghost" disabled={!mapped || gone || working} onClick={() => queue("full", { reason: "titles" })}>Apply name changes</button>
            )}
          </div>
          <LowerThirds style={(p.outputs?.lower_thirds as LTStyle) ?? {}} brandAccent={kitAccent} people={people}
            showName={kitShow} guestSub={p.guest_subline}
            onStyle={(lt) => saveProject({ outputs: { ...p.outputs, lower_thirds: lt } })}
            onTitle={async (person, title) => {
              setPeople(people.map((x) => (x.id === person.id ? { ...x, title } : x)));
              await supabase.from("people").update({ title }).eq("id", person.id);
              setSaved("Saved"); setTimeout(() => setSaved(""), 1500);
            }} />
        </div>
        <div className="row" style={{ padding: "14px 0", borderTop: "1px solid var(--line)", borderBottom: "1px solid var(--line)" }}>
          <span className="muted">Preview from minute</span>
          <input aria-label="Preview start minute" type="number" className="mono" style={{ width: 90 }} value={preview.start} onChange={(e) => setPreview({ ...preview, start: +e.target.value })} />
          <span className="muted">to</span>
          <input aria-label="Preview end minute" type="number" className="mono" style={{ width: 90 }} value={preview.end} onChange={(e) => setPreview({ ...preview, end: +e.target.value })} />
          <button className="ghost" disabled={!mapped || gone || working} onClick={() => queue("preview", { start: preview.start * 60, end: preview.end * 60, only: ["episode", "trailer"] })}>Make preview</button>
        </div>
        <div className="row" style={{ marginTop: 16 }}>
          <button disabled={!mapped || gone || working} onClick={() => queue("full")}><Icon name="spark" size={16} />{working ? "Working…" : "Edit full episode"}</button>
          <button className="ghost" disabled={!mapped || gone || working} onClick={() => queue("redo", { stage: "edit" })}>Re-edit with new settings</button>
          <button className="quiet" disabled={gone || working} onClick={() => queue("inspect")}>Re-check faces</button>
        </div>
      </div>
    </>
  );
}
