"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { loadAccount, firstName, type Account } from "@/lib/account";
import type { Job } from "@/lib/types";

type P = { id: string; name: string; kind: string; status: string; review_status?: string; brand_kit_id: string | null; created_at: string; episode_label?: string };
type Kit = { id: string; show_name: string; accent: string };
type D = { project_id: string; job_id: string; kind: string; storage_path: string; created_at: string };
type Item = { p: P; job?: Job; stage: "upload" | "edit" | "ready" | "done"; thumb?: string; pct: number };

const HIDDEN = new Set(["inspect", "reel_template", "clip_still", "clip_plan", "trailer_preview"]);

/** Studio home: upload, see everything moving through the studio, and pick up what's ready. */
export default function Studio() {
  const uid = useAuth();
  const [acct, setAcct] = useState<Account | null>(null);
  const [items, setItems] = useState<Item[] | null>(null);
  const [kits, setKits] = useState<Record<string, Kit>>({});
  const [files, setFiles] = useState(0);

  async function load() {
    const [{ data: ps }, { data: js }, { data: ds }, { data: ks }] = await Promise.all([
      supabase.from("projects").select("id, name, kind, status, review_status, brand_kit_id, created_at, episode_label").order("created_at", { ascending: false }).limit(200),
      supabase.from("jobs").select("id, project_id, kind, status, stage, progress, error, created_at, params").order("created_at", { ascending: false }).limit(400),
      supabase.from("deliverables").select("project_id, job_id, kind, storage_path, created_at").order("created_at", { ascending: false }).limit(2000),
      supabase.from("brand_kits").select("id, show_name, accent"),
    ]);
    const jobs = (js ?? []) as Job[]; const dels = (ds ?? []) as D[];
    const gone = new Set(jobs.filter((j) => j.kind === "delete" && j.status !== "failed").map((j) => j.project_id));
    const month = new Date(); month.setDate(1); month.setHours(0, 0, 0, 0);
    setFiles(dels.filter((d) => !HIDDEN.has(d.kind) && new Date(d.created_at) >= month).length);
    const thumbFor: Record<string, string> = {};
    for (const d of dels) {
      if (thumbFor[d.project_id]) continue;
      if (d.kind === "thumbnail" || d.kind === "inspect") thumbFor[d.project_id] = d.storage_path;
    }
    const list = ((ps ?? []) as P[]).filter((p) => !gone.has(p.id)).map((p) => {
      const mine = jobs.filter((j) => j.project_id === p.id && !["delete", "excerpt", "audio_check"].includes(j.kind) && !(j.error ?? "").startsWith("Skipped:"));
      const job = mine.find((j) => j.status === "running") ?? mine.find((j) => j.status === "queued") ?? mine[0];
      const hasMain = dels.some((d) => d.project_id === p.id && (d.kind === "episode" || d.kind === "reel"));
      const stage: Item["stage"] = job && ["queued", "running"].includes(job.status) && job.kind !== "inspect" ? "edit"
        : !hasMain ? "upload" : p.kind === "episode" && p.review_status === "approved" ? "done" : "ready";
      return { p, job, stage, pct: Math.round((job?.progress ?? 0) * 100), thumb: thumbFor[p.id] };
    });
    const paths = list.map((i) => i.thumb).filter(Boolean) as string[];
    if (paths.length) {
      const { data } = await supabase.storage.from("deliverables").createSignedUrls(paths, 3600);
      const by = Object.fromEntries((data ?? []).map((s) => [s.path, s.signedUrl]));
      list.forEach((i) => { if (i.thumb) i.thumb = by[i.thumb]; });
    }
    setKits(Object.fromEntries(((ks ?? []) as Kit[]).map((k) => [k.id, k])));
    setItems(list);
  }
  useEffect(() => { if (!uid) return; loadAccount().then(setAcct); load(); }, [uid]);
  useEffect(() => {
    if (!items?.some((i) => i.stage === "edit")) return;
    const t = setInterval(load, 8000); return () => clearInterval(t);
  }, [items]);

  const by = (s: Item["stage"]) => (items ?? []).filter((i) => i.stage === s);
  const href = (i: Item) => (i.p.kind === "reel" ? `/reels/${i.p.id}` : i.stage === "ready" || i.stage === "done" ? `/projects/${i.p.id}/pack` : `/projects/${i.p.id}`);
  const brand = (i: Item) => (i.p.brand_kit_id ? kits[i.p.brand_kit_id] : undefined);
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const readyEps = by("ready").filter((i) => i.p.kind === "episode");
  const readyReels = by("ready").filter((i) => i.p.kind === "reel").slice(0, 12);
  const cols: { key: Item["stage"]; name: string; color: string }[] = [
    { key: "upload", name: "Uploaded", color: "var(--dim)" }, { key: "edit", name: "In the edit", color: "var(--cyan)" },
    { key: "ready", name: "Ready", color: "var(--green)" }, { key: "done", name: "Approved", color: "var(--muted)" },
  ];

  return (
    <div className="studio">
      <div className="mono-s" style={{ color: "var(--green)", letterSpacing: "0.12em" }}>
        {new Date().toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" }).toUpperCase()}
      </div>
      <h1 style={{ margin: "8px 0 4px" }}>{acct ? `${hello}, ${firstName(acct)}.` : "Your studio."}</h1>
      <p className="muted" style={{ marginTop: 0 }}>Upload footage, get every file back. Everything in the studio is below.</p>

      <section className="upload-hero" aria-label="Upload">
        <a href={here("/projects/new")} className="up-tile">
          <span className="up-icon"><Icon name="upload" size={26} /></span>
          <span><strong>Upload an episode</strong><span className="dim">Multicam podcast or show, 4K OK, or a Google Drive / Dropbox link. You get the episode, trailer, clips, captions, transcript, carousel, newsletter and post copy.</span></span>
        </a>
        <a href={here("/reels")} className="up-tile">
          <span className="up-icon"><Icon name="film" size={26} /></span>
          <span><strong>Upload reels</strong><span className="dim">Phone videos, up to 20 at once. Each comes back cut, captioned and branded with an opening.</span></span>
        </a>
      </section>

      <section className="stat-row" aria-label="At a glance">
        <div className="stat"><span className="mono-s dim">READY TO DOWNLOAD</span><b style={{ color: "var(--green)" }}>{items ? by("ready").length : "–"}</b><span className="dim">episodes &amp; reels</span></div>
        <div className="stat"><span className="mono-s dim">IN THE EDIT</span><b>{items ? by("edit").length : "–"}</b><span className="dim">working now</span></div>
        <div className="stat"><span className="mono-s dim">FILES THIS MONTH</span><b>{items ? files : "–"}</b><span className="dim">delivered</span></div>
        <div className="stat"><span className="mono-s dim">CLIENTS</span><b>{Object.keys(kits).length}</b><span className="dim"><a href={here("/brand-kits")}>brand kits</a></span></div>
      </section>

      <section className="pipe" aria-label="Pipeline">
        {cols.map((c) => (
          <div key={c.key} className="pipe-col">
            <div className="pipe-head"><strong>{c.name}</strong><span className="mono-s" style={{ color: c.color }}>{by(c.key).length}</span></div>
            {by(c.key).slice(0, 4).map((i) => (
              <a key={i.p.id} href={href(i)} className="pipe-card">
                <span className="mono-s dim row" style={{ gap: 6 }}><i className="kit-dot" style={{ background: brand(i)?.accent ?? "var(--line-strong)" }} />{(brand(i)?.show_name ?? (i.p.kind === "reel" ? "Reel" : "Episode")).toUpperCase()}</span>
                <span className="pipe-title">{i.p.name}</span>
                <span className="dim" style={{ fontSize: 13 }}>{i.p.kind === "reel" ? "Reel" : "Episode"}{i.stage === "edit" ? ` · ${i.pct}%` : ""}</span>
                {i.stage === "edit" && <div className="bar"><div style={{ width: `${i.pct}%` }} /></div>}
              </a>
            ))}
            {by(c.key).length > 4 && <a className="dim" style={{ fontSize: 13, padding: "2px 6px" }} href={c.key === "ready" ? "#ready" : "/shows"}>+{by(c.key).length - 4} more</a>}
            {items && by(c.key).length === 0 && <span className="dim" style={{ fontSize: 13, padding: "4px 6px" }}>Nothing here</span>}
          </div>
        ))}
      </section>

      {(readyEps.length > 0 || readyReels.length > 0) && <h2 id="ready">Ready to <em>download.</em></h2>}
      {readyEps.length > 0 && (
        <div className="ready-eps">
          {readyEps.map((i) => (
            <a key={i.p.id} href={href(i)} className="ready-ep">
              <span className="ready-ep-img">{i.thumb ? <img src={i.thumb} alt="" /> : <Icon name="film" size={28} />}</span>
              <span className="mono-s dim">{(brand(i)?.show_name ?? "Episode").toUpperCase()}</span>
              <strong>{i.p.name}</strong>
              <span className="ok" style={{ fontSize: 13 }}>Content pack ready · every file to download →</span>
            </a>
          ))}
        </div>
      )}
      {readyReels.length > 0 && (
        <div className="reel-grid" style={{ marginTop: 18 }}>
          {readyReels.map((i) => (
            <a key={i.p.id} href={href(i)} className="reel-tile">
              <div className="reel-thumb">{i.thumb ? <img src={i.thumb} alt="" /> : <span className="dim"><Icon name="film" size={28} /></span>}<span className="pill-status done">Ready</span></div>
              <strong>{i.p.name}</strong>
              <span className="dim mono-s">{(brand(i)?.show_name ?? "REEL").toUpperCase()}</span>
            </a>
          ))}
        </div>
      )}
      {items && items.length === 0 && <div className="card" style={{ marginTop: 18 }}><p className="muted" style={{ margin: 0 }}>Nothing in the studio yet. Upload an episode or a few reels to start.</p></div>}
    </div>
  );
}
