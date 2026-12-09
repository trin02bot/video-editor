"use client";
import { here } from "@/lib/base";
import { useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { STYLES, TEMPLATES, createReel, type CaptionStyle, type Reel, type TemplateId } from "@/lib/reels";
import type { Job } from "@/lib/types";

type Kit = { id: string; show_name: string; accent: string };
type Row = { id: string; name: string; created_at: string; status: string; reel: Reel; brand_kit_id: string | null; job?: Job; cover?: string };
type Up = { name: string; pct: number; err?: string; id?: string };

/** Reels Studio home: drop phone videos, get branded, captioned reels back. */
export default function Reels() {
  const uid = useAuth();
  const [org, setOrg] = useState("");
  const [kits, setKits] = useState<Kit[]>([]);
  const [kit, setKit] = useState<string>("");
  const [tpl, setTpl] = useState<TemplateId>("headline");
  const [style, setStyle] = useState<CaptionStyle>("editorial");
  const [rows, setRows] = useState<Row[] | null>(null);
  const [ups, setUps] = useState<Up[]>([]);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function load() {
    const [{ data: ps }, { data: js }, { data: ds }] = await Promise.all([
      supabase.from("projects").select("id, name, created_at, status, reel, brand_kit_id").eq("kind", "reel").order("created_at", { ascending: false }),
      supabase.from("jobs").select("id, project_id, kind, status, stage, progress, error, created_at, params").in("kind", ["reel", "delete"]).order("created_at", { ascending: false }).limit(300),
      supabase.from("deliverables").select("project_id, kind, storage_path, created_at").eq("kind", "thumbnail").order("created_at", { ascending: false }).limit(300),
    ]);
    const jobs = (js ?? []) as Job[];
    const gone = new Set(jobs.filter((j) => j.kind === "delete" && j.status !== "failed").map((j) => j.project_id));
    const list = ((ps ?? []) as Row[]).filter((p) => !gone.has(p.id));
    const cov: Record<string, string> = {};
    for (const d of ds ?? []) if (!cov[d.project_id] && list.some((p) => p.id === d.project_id)) cov[d.project_id] = d.storage_path;
    let signed: Record<string, string> = {};
    if (Object.keys(cov).length) {
      const { data } = await supabase.storage.from("deliverables").createSignedUrls(Object.values(cov), 3600);
      signed = Object.fromEntries((data ?? []).map((s) => [s.path, s.signedUrl]));
    }
    setRows(list.map((p) => ({ ...p, job: jobs.find((j) => j.project_id === p.id && j.kind === "reel"), cover: cov[p.id] ? signed[cov[p.id]] : undefined })));
  }

  useEffect(() => {
    if (!uid) return;
    supabase.from("members").select("org_id").limit(1).single().then(({ data }) => setOrg(data?.org_id ?? ""));
    supabase.from("brand_kits").select("id, show_name, accent").order("created_at").then(({ data }) => {
      const ks = (data ?? []) as Kit[]; setKits(ks);
      let saved: string | null = new URLSearchParams(location.search).get("kit");    // coming from an episode upload: same show
      if (!saved) { try { saved = localStorage.getItem("reels.kit"); } catch { /* storage blocked */ } }
      if (saved && ks.some((k) => k.id === saved)) setKit(saved);
    });
    load();
  }, [uid]);
  useEffect(() => {                                    // live progress while anything is editing
    const busy = rows?.some((r) => r.job && ["queued", "running"].includes(r.job.status)) || ups.some((u) => u.pct < 100 && !u.err);
    if (!busy) return;
    const t = setInterval(load, 5000); return () => clearInterval(t);
  }, [rows, ups]);

  async function add(files: FileList | File[]) {
    const vids = Array.from(files).filter((f) => f.type.startsWith("video/") || /\.(mp4|mov|m4v|webm)$/i.test(f.name)).slice(0, 20);
    if (!vids.length || !uid || !org) return;
    const start = ups.length;
    setUps((u) => [...u, ...vids.map((f) => ({ name: f.name, pct: 0 }))]);
    await Promise.all(vids.map(async (f, i) => {
      try {
        const id = await createReel(org, uid, f, kit || null, style, tpl, (pct) => setUps((u) => u.map((x, k) => (k === start + i ? { ...x, pct } : x))));
        setUps((u) => u.map((x, k) => (k === start + i ? { ...x, pct: 100, id } : x)));
      } catch (e) {
        const m = e instanceof Error ? e.message : String(e);
        setUps((u) => u.map((x, k) => (k === start + i ? { ...x, err: m } : x)));
      }
    }));
    load();
  }

  const status = (r: Row) => {
    const j = r.job;
    if (r.status === "uploading") return { cls: "editing", label: "Uploading" };
    if (j && j.status === "running") return { cls: "editing", label: `Editing ${Math.round((j.progress ?? 0) * 100)}%` };
    if (j && j.status === "queued") return { cls: "editing", label: "Starting" };
    if (j && j.status === "failed") return { cls: "changes", label: "Needs a retry" };
    return { cls: "done", label: "Ready" };
  };

  return (
    <>
      <div className="eyebrow">Reels Studio</div>
      <h1>Your reels, <em>edited.</em></h1>
      <p className="muted" style={{ marginTop: 0, maxWidth: 640 }}>Drop the videos you filmed. We cut the pauses, add captions, zooms, music and an opening in your brand, ready for Reels, TikTok and Shorts.</p>

      <div className="card reel-drop-card">
        <div className="row" style={{ gap: 14, alignItems: "flex-end" }}>
          <div style={{ flex: "1 1 220px" }}>
            <label htmlFor="rk">Brand</label>
            <select id="rk" value={kit} onChange={(e) => { setKit(e.target.value); localStorage.setItem("reels.kit", e.target.value); }}>
              <option value="">EpisodeOS colors (no brand kit)</option>
              {kits.map((k) => <option key={k.id} value={k.id}>{k.show_name}</option>)}
            </select>
          </div>
          <div style={{ flex: "1 1 220px" }}>
            <label htmlFor="rs">Style</label>
            <select id="rs" value={style} onChange={(e) => setStyle(e.target.value as CaptionStyle)}>
              {STYLES.map((t) => <option key={t.id} value={t.id}>{t.name}: {t.blurb}</option>)}
            </select>
          </div>
          {!style.startsWith("editorial") && (
            <div style={{ flex: "1 1 220px" }}>
              <label htmlFor="rt">Opening template</label>
              <select id="rt" value={tpl} onChange={(e) => setTpl(e.target.value as TemplateId)}>
                {TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.name}: {t.blurb}</option>)}
              </select>
            </div>
          )}
        </div>
        <button type="button" className={`reel-drop${drag ? " on" : ""}`} onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}>
          <span className="reel-drop-icon"><Icon name="upload" size={24} /></span>
          <strong>Upload reels</strong>
          <span className="dim">Up to 20 at once · MP4 or MOV · filmed on a phone is perfect</span>
        </button>
        <input ref={input} type="file" accept="video/*" multiple hidden onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
        {ups.length > 0 && (
          <div style={{ marginTop: 12, display: "grid", gap: 8 }}>
            {ups.map((u, i) => (
              <div key={i} className="row" style={{ gap: 10 }}>
                <span style={{ flex: "1 1 200px", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{u.name}</span>
                {u.err ? <span className="bad">{u.err}</span> : u.pct >= 100 ? <span className="pill-status done">Uploaded · editing</span>
                  : <div className="bar" style={{ flex: "0 0 160px" }}><div style={{ width: `${u.pct}%` }} /></div>}
              </div>
            ))}
          </div>
        )}
      </div>

      {rows && rows.length === 0 && <p className="muted" style={{ marginTop: 24 }}>No reels yet. Upload one to see it edited.</p>}
      <div className="reel-grid">
        {(rows ?? []).map((r) => {
          const st = status(r);
          return (
            <a key={r.id} href={here(`/reels/${r.id}`)} className="reel-tile">
              <div className="reel-thumb">
                {r.cover ? <img src={r.cover} alt="" /> : <span className="dim"><Icon name="film" size={28} /></span>}
                <span className={`pill-status ${st.cls}`}>{st.label}</span>
              </div>
              <strong>{r.name}</strong>
              <span className="dim mono-s">{(STYLES.find((t) => t.id === (r.reel?.caption_style ?? "editorial"))?.name ?? "").toUpperCase()} · {new Date(r.created_at).toLocaleDateString()}</span>
            </a>
          );
        })}
      </div>
    </>
  );
}
