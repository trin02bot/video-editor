"use client";
import { here } from "@/lib/base";
import { useCallback, useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { FIELDS, SETTINGS, STYLES, TEMPLATES, choices, isEditorial, setting, type Line, type Reel, type TemplateId } from "@/lib/reels";
import { friendlyError } from "@/lib/guide";
import type { Deliverable, Job } from "@/lib/types";

type P = { id: string; name: string; status: string; reel: Reel; brand_kit_id: string | null; org_id: string; kind: string };
type Kit = { id: string; show_name: string; accent: string };

/** One reel: watch it, pick the opening, fix the wording, switch edits on or off, render, download. */
export default function ReelPage({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<P | null>(null);
  const [kits, setKits] = useState<Kit[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [files, setFiles] = useState<Record<string, string>>({});     // kind or template id -> signed url
  const [save, setSave] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const latest = useRef<Reel>({});

  const load = useCallback(async () => {
    const [{ data: proj }, { data: js }, { data: ds }] = await Promise.all([
      supabase.from("projects").select("id, name, status, reel, brand_kit_id, org_id, kind").eq("id", params.id).single(),
      supabase.from("jobs").select("*").eq("project_id", params.id).eq("kind", "reel").order("created_at", { ascending: false }).limit(5),
      supabase.from("deliverables").select("*").eq("project_id", params.id).order("created_at", { ascending: false }),
    ]);
    if (!proj) return;
    setP((cur) => (cur && save === "saving" ? { ...(proj as P), reel: cur.reel } : (proj as P)));
    latest.current = (proj as P).reel ?? {};
    const jobs = (js ?? []) as Job[]; setJob(jobs[0] ?? null);
    const done = jobs.find((j) => j.status === "done");
    const mine = ((ds ?? []) as Deliverable[]).filter((d) => d.job_id === done?.id);
    const want: Record<string, string> = {};
    for (const d of mine) want[d.kind === "reel_template" ? `t:${d.title}` : d.kind] = d.storage_path;
    if (Object.keys(want).length) {
      const { data } = await supabase.storage.from("deliverables").createSignedUrls(Object.values(want), 3600);
      const by = Object.fromEntries((data ?? []).map((s) => [s.path, s.signedUrl]));
      setFiles(Object.fromEntries(Object.entries(want).map(([k, path]) => [k, by[path]])));
    } else setFiles({});
  }, [params.id, save]);

  useEffect(() => {
    if (!uid) return;
    load();
    supabase.from("brand_kits").select("id, show_name, accent").order("created_at").then(({ data }) => setKits((data ?? []) as Kit[]));
  }, [uid]);
  const working = !!job && ["queued", "running"].includes(job.status);
  useEffect(() => { if (!working) return; const t = setInterval(load, 4000); return () => clearInterval(t); }, [working, load]);
  if (p && p.kind === "episode") location.replace( here(`/projects/${p.id}`));

  function change(fn: (r: Reel) => Reel) {
    if (!p) return;
    const next = fn(p.reel ?? {}); setP({ ...p, reel: next }); setSave("saving");
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      // merge into the stored reel so the worker's latest "auto" data isn't overwritten
      const { data: cur } = await supabase.from("projects").select("reel").eq("id", p.id).single();
      const merged = { ...((cur?.reel as Reel) ?? {}), ...next, auto: (cur?.reel as Reel)?.auto ?? next.auto };
      const { error } = await supabase.from("projects").update({ reel: merged }).eq("id", p.id);
      setSave(error ? "error" : "saved");
    }, 600);
  }
  async function setKit(id: string) {
    if (!p) return;
    setP({ ...p, brand_kit_id: id || null });
    await supabase.from("projects").update({ brand_kit_id: id || null }).eq("id", p.id);
    change((r) => ({ ...r, rendered: "" }));          // a new brand needs a render
  }
  async function render() {
    if (!p) return;
    clearTimeout(timer.current);
    const r = { ...(p.reel ?? {}) }; r.rendered = choices(r);
    const { data: cur } = await supabase.from("projects").select("reel").eq("id", p.id).single();
    await supabase.from("projects").update({ reel: { ...r, auto: (cur?.reel as Reel)?.auto ?? r.auto }, status: "processing" }).eq("id", p.id);
    const { error } = await supabase.from("jobs").insert({ project_id: p.id, kind: "reel", params: {} });
    if (error) { alert(error.message); return; }
    setP({ ...p, reel: r }); setSave("idle"); load();
  }
  async function remove() {
    if (!p || !window.confirm(`Delete “${p.name}”? The video and its edits are removed.`)) return;
    await supabase.from("jobs").insert({ project_id: p.id, kind: "delete", params: {} });
    location.href = here("/reels");
  }

  if (!p) return <p className="muted">Loading…</p>;
  const r = p.reel ?? {};
  const tpl = (r.template ?? "headline") as TemplateId;
  const auto = r.auto ?? {};
  const text = { ...(auto.opening ?? {}), ...(r.opening ?? {}) } as Record<string, string>;
  const lines: Line[] = r.captions ?? auto.lines ?? [];
  const dirty = choices(r) !== r.rendered;
  const flagged = new Set((auto.lines ?? []).flatMap((l) => l.check ?? []).map((w) => w.toLowerCase()));
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  return (
    <>
      <a href={here("/reels")} className="dim" style={{ fontSize: 14 }}>← All reels</a>
      <div className="row" style={{ justifyContent: "space-between", marginTop: 6 }}>
        <h1 style={{ margin: 0 }}>{p.name}</h1>
        <span className="row" style={{ gap: 10 }}>
          {save !== "idle" && <span className={`savestate ${save}`} role="status">{save === "saving" ? "Saving…" : save === "saved" ? "✓ Saved" : "Not saved: check your connection"}</span>}
          <button onClick={render} disabled={working || !dirty} title={!dirty ? "No changes since the last render" : undefined}>
            <Icon name="spark" size={16} />{working ? "Rendering…" : dirty ? "Render changes" : "Up to date"}
          </button>
        </span>
      </div>

      <div className="reel-layout">
        <div className="reel-stage">
          {files.reel && !working ? <video src={files.reel} controls playsInline poster={files.thumbnail} className="reel-video" />
            : <div className="reel-video reel-wait">
                {job?.status === "failed" ? <><strong>The edit didn’t finish.</strong><span className="dim">{friendlyError(job) ?? job.error}</span><button onClick={render}>Try again</button></>
                  : <><div className="bar" style={{ width: "70%" }}><div style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }} /></div>
                     <strong>{job?.status === "queued" ? "Starting the edit…" : job?.stage === "download" ? "Getting your video…" : "Editing your reel…"}</strong>
                     <span className="dim">{Math.round((job?.progress ?? 0) * 100)}% · usually a minute or two</span></>}
              </div>}
          {files.reel && (
            <div className="reel-downloads">
              <a className="btn dl primary" href={files.reel} download><Icon name="download" size={16} />Download reel</a>
              {files.srt && <a className="btn dl" href={files.srt} download>Captions .srt</a>}
              {files.thumbnail && <a className="btn dl" href={files.thumbnail} download>Cover</a>}
            </div>
          )}
          {auto.post_caption && (
            <div className="card" style={{ marginTop: 12 }}>
              <div className="row" style={{ justifyContent: "space-between" }}><strong style={{ fontSize: 14 }}>Post caption</strong>
                <button className="quiet" onClick={() => { navigator.clipboard.writeText(auto.post_caption ?? ""); setCopied(true); setTimeout(() => setCopied(false), 1500); }}>
                  <Icon name="copy" size={14} />{copied ? "Copied" : "Copy"}</button></div>
              <p className="muted" style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: 14 }}>{auto.post_caption}</p>
            </div>
          )}
          {auto.seconds != null && <p className="dim mono-s" style={{ marginTop: 10 }}>{mmss(auto.seconds)} LONG · {auto.cut_seconds ?? 0}S OF PAUSES CUT</p>}
        </div>

        <div className="reel-side">
          <section className="card">
            <h3 style={{ margin: "0 0 10px" }}>Style</h3>
            <div className="style-grid" role="radiogroup" aria-label="Reel style">
              {STYLES.map((st) => (
                <button key={st.id} role="radio" aria-checked={(r.caption_style ?? "editorial") === st.id} className={`style-opt${(r.caption_style ?? "editorial") === st.id ? " on" : ""}`}
                  onClick={() => change((x) => ({ ...x, caption_style: st.id }))}>
                  <strong>{st.name}</strong><span className="dim">{st.blurb}</span>
                </button>
              ))}
            </div>
          </section>
          {isEditorial(r) ? null : <section className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>Opening</h3>
              <label className="row" style={{ gap: 8, margin: 0, fontSize: 14 }}>
                <input type="checkbox" checked={setting(r, "opening")} onChange={(e) => change((x) => ({ ...x, settings: { ...x.settings, opening: e.target.checked } }))} />On
              </label>
            </div>
            <div className="tpl-grid" role="radiogroup" aria-label="Opening template">
              {TEMPLATES.map((t) => (
                <button key={t.id} role="radio" aria-checked={tpl === t.id} className={`tpl${tpl === t.id ? " on" : ""}`}
                  onClick={() => change((x) => ({ ...x, template: t.id, settings: { ...x.settings, opening: true } }))}>
                  {files[`t:${t.id}`] ? <img src={files[`t:${t.id}`]} alt="" /> : <span className="tpl-ph">{t.name}</span>}
                  <span className="tpl-name">{t.name}</span>
                </button>
              ))}
            </div>
            <p className="dim" style={{ fontSize: 12, margin: "6px 0 0" }}>Previews show your reel with the last-rendered wording.</p>
            <div style={{ display: "grid", gap: 10, marginTop: 14 }}>
              {Object.entries(FIELDS[tpl] ?? {}).map(([k, label]) => (
                <div key={k}>
                  <label htmlFor={`f-${k}`}>{label}</label>
                  <input id={`f-${k}`} value={text[k] ?? ""} maxLength={k === "sub" ? 70 : 32}
                    onChange={(e) => change((x) => ({ ...x, opening: { ...x.opening, [k]: e.target.value } }))} />
                </div>
              ))}
            </div>
            <div className="row" style={{ gap: 8, marginTop: 12 }}>
              <span className="muted" style={{ fontSize: 14 }}>Length</span>
              {[3, 4, 5].map((s) => (
                <button key={s} className={`chip${(r.opening_seconds ?? 4) === s ? " on" : ""}`} onClick={() => change((x) => ({ ...x, opening_seconds: s }))}>{s}s</button>
              ))}
            </div>
          </section>}

          <section className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>Words on screen</h3>
            </div>
            <p className="dim" style={{ fontSize: 13, margin: "6px 0 10px" }}>Fix any word or spelling, then press Render changes. Changing words never moves the cuts.
              {isEditorial(r) && <> Words in <strong>*stars*</strong> show up big. Move the stars to pick different big words.</>}</p>
            {lines.length === 0 && <p className="muted" style={{ fontSize: 14 }}>The words appear here after the first edit.</p>}
            <div style={{ display: "grid", gap: 8 }}>
              {lines.map((l, i) => {
                const check = (l.text.match(/[A-Za-z']+/g) ?? []).filter((w) => flagged.has(w.toLowerCase()));
                return (
                  <div key={i} className="cap-line">
                    <span className="mono-s dim">{mmss(l.s)}</span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <input value={l.text} aria-label={`Caption at ${mmss(l.s)}`} className={check.length ? "warn" : ""}
                        onChange={(e) => change((x) => { const base = x.captions ?? auto.lines ?? []; return { ...x, captions: base.map((b, k) => (k === i ? { s: b.s, e: b.e, text: e.target.value } : { s: b.s, e: b.e, text: b.text })) }; })} />
                      {check.length > 0 && <span className="mono-s" style={{ color: "var(--amber)" }}>CHECK: {check.join(", ")}</span>}
                    </div>
                  </div>
                );
              })}
            </div>
            {r.captions && <button className="quiet" style={{ marginTop: 8 }} onClick={() => change((x) => ({ ...x, captions: null }))}>Undo my caption changes</button>}
          </section>

          <section className="card">
            <h3 style={{ margin: "0 0 4px" }}>Edits</h3>
            <p className="dim" style={{ fontSize: 13, margin: "0 0 8px" }}>All on by default. Switch off anything you don’t want.</p>
            {SETTINGS.filter((s) => s.id !== "opening" && !(isEditorial(r) && s.id === "emphasis")).map((s) => (
              <label key={s.id} className="toggle-row">
                <span>{isEditorial(r) && s.id === "captions" ? "Words on screen (kinetic type)" : s.label}</span>
                <input type="checkbox" role="switch" checked={setting(r, s.id)} onChange={(e) => change((x) => ({ ...x, settings: { ...x.settings, [s.id]: e.target.checked } }))} />
              </label>
            ))}
            <div style={{ marginTop: 12 }}>
              <label htmlFor="kit">Brand</label>
              <select id="kit" value={p.brand_kit_id ?? ""} onChange={(e) => setKit(e.target.value)}>
                <option value="">EpisodeOS colors (no brand kit)</option>
                {kits.map((k) => <option key={k.id} value={k.id}>{k.show_name}</option>)}
              </select>
            </div>
          </section>
          <button className="ghost" onClick={remove}><Icon name="trash" size={16} />Delete reel</button>
        </div>
      </div>
    </>
  );
}
