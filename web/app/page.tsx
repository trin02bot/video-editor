"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { projectStatus, gb } from "@/lib/status";
import type { Job, Project } from "@/lib/types";

const INCLUDED = 100e9; // storage included in the Supabase Pro plan

export default function Dashboard() {
  const uid = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [jobs, setJobs] = useState<Record<string, Job>>({});
  const [thumbs, setThumbs] = useState<Record<string, string>>({});
  const [used, setUsed] = useState<number | null>(null);
  const [name, setName] = useState("");

  useEffect(() => {
    if (!uid) return;
    supabase.auth.getUser().then(({ data }) => setName((data.user?.email ?? "").split("@")[0]));
    (async () => {
      const [{ data: ps }, { data: js }, { data: cams }, { data: files }, { data: dels }] = await Promise.all([
        supabase.from("projects").select("*").order("created_at", { ascending: false }),
        supabase.from("jobs").select("id, project_id, kind, status, stage, progress, error, created_at").order("created_at", { ascending: false }).limit(300),   // no logs: they are large
        supabase.from("cameras").select("id, project_id"),
        supabase.from("files").select("camera_id, bytes"),
        supabase.from("deliverables").select("project_id, kind, title, storage_path, bytes, created_at").order("created_at", { ascending: false }),
      ]);
      // projects being deleted disappear right away
      const deleting = new Set(((js ?? []) as Job[]).filter((j) => j.kind === "delete" && j.status !== "failed").map((j) => j.project_id));
      const list = ((ps ?? []) as Project[]).filter((p) => !deleting.has(p.id)); setProjects(list);
      const latest: Record<string, Job> = {};
      for (const j of (js ?? []) as Job[]) {
        if ((j.error ?? "").startsWith("Skipped:")) continue;          // duplicate clicks, not real failures
        const cur = latest[j.project_id];
        if (!cur || (j.status === "running" && cur.status !== "running")) latest[j.project_id] = j;
      }
      setJobs(latest);
      // storage: footage still kept + deliverables
      const camProject = Object.fromEntries((cams ?? []).map((c) => [c.id, c.project_id]));
      const gone = new Set(list.filter((p) => p.footage_deleted_at).map((p) => p.id));
      const footage = (files ?? []).reduce((s, f) => s + (gone.has(camProject[f.camera_id]) ? 0 : f.bytes ?? 0), 0);
      setUsed(footage + (dels ?? []).reduce((s, d) => s + (d.bytes ?? 0), 0));
      // thumbnails: each project's latest camera frame
      const pick: Record<string, string> = {};
      for (const d of dels ?? []) if (d.kind === "inspect" && !pick[d.project_id]) pick[d.project_id] = d.storage_path;
      const paths = Object.values(pick);
      if (paths.length) {
        const { data: signed } = await supabase.storage.from("deliverables").createSignedUrls(paths, 3600);
        const byPath = Object.fromEntries((signed ?? []).map((s) => [s.path, s.signedUrl]));
        setThumbs(Object.fromEntries(Object.entries(pick).map(([pid, p]) => [pid, byPath[p]])));
      }
    })();
  }, [uid]);

  const pct = used === null ? 0 : Math.min(100, (used / INCLUDED) * 100);
  const active = projects.filter((p) => ["queued", "running"].includes(jobs[p.id]?.status ?? "")).length;
  const ready = projects.filter((p) => projectStatus(p.status, jobs[p.id]).cls === "ready").length;
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <div className="eyebrow">Dashboard</div>
          <h1>Welcome back{name ? <>, <em>{name}.</em></> : "."}</h1>
          <p className="muted" style={{ margin: 0 }}>Your shows, from raw footage to finished episodes.</p>
        </div>
        <a className="btn" href="/projects/new"><Icon name="plus" />New project</a>
      </div>

      <div className="grid" style={{ marginTop: 22, gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
        <div className="card" style={{ margin: 0 }}>
          <div className="row" style={{ justifyContent: "space-between" }}><span className="muted">Storage</span><Icon name="database" /></div>
          <div className="mono" style={{ fontSize: 22, margin: "6px 0 10px" }}>{used === null ? "…" : gb(used)} <span className="dim" style={{ fontSize: 14 }}>/ {gb(INCLUDED)}</span></div>
          <div className="bar" role="progressbar" aria-label="Storage used" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}><div style={{ width: `${pct}%` }} /></div>
          <div className="dim" style={{ fontSize: 12, marginTop: 8 }}>Raw footage deletes itself 7 days after delivery.</div>
        </div>
        <div className="card" style={{ margin: 0 }}>
          <div className="muted">Projects</div>
          <div className="stat">{projects.length}</div>
        </div>
        <div className="card" style={{ margin: 0 }}>
          <div className="muted">Processing now</div>
          <div className="row" style={{ marginTop: 4 }}>
            <span className="stat" style={{ margin: 0 }}>{active}</span>
            {active > 0 && <span className="wave" aria-hidden="true">{Array.from({ length: 8 }).map((_, i) => <i key={i} />)}</span>}
          </div>
        </div>
        <div className="card" style={{ margin: 0 }}>
          <div className="muted">Ready to download</div>
          <div className="stat" style={{ color: "var(--ok)" }}>{ready}</div>
        </div>
      </div>

      <h2>Recent <em>projects.</em></h2>
      {projects.length === 0 && (
        <div className="card" style={{ textAlign: "center", padding: 40 }}>
          <p className="muted">No projects yet. Upload your camera files and ShowRunner AI edits the episode for you.</p>
          <a className="btn" href="/projects/new"><Icon name="upload" />Upload your first show</a>
        </div>
      )}
      <div className="grid">
        {projects.map((p) => {
          const st = projectStatus(p.status, jobs[p.id]);
          return (
            <a key={p.id} href={`/projects/${p.id}`} className="card" style={{ margin: 0, padding: 0, overflow: "hidden" }}>
              <div style={{ position: "relative", aspectRatio: "16 / 9", background: "radial-gradient(120% 90% at 50% 0%, rgba(47,139,255,.18), #07090f)", borderBottom: "1px solid var(--line)" }}>
                {thumbs[p.id]
                  ? <img src={thumbs[p.id]} alt="" style={{ width: "100%", height: "100%", objectFit: "cover", opacity: 0.85 }} />
                  : <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", color: "var(--dim)" }}><Icon name="film" size={34} /></div>}
                <span className={`badge ${st.cls}`} style={{ position: "absolute", top: 10, left: 10 }}>{st.label}</span>
              </div>
              <div style={{ padding: "14px 16px 16px" }}>
                <div style={{ fontWeight: 600, fontFamily: "var(--f-head)", fontSize: 17, letterSpacing: "-0.02em" }}>{p.name}</div>
                <div className="muted" style={{ fontSize: 13 }}>{[p.episode_label, p.guest_line].filter(Boolean).join(" · ") || " "}</div>
                {jobs[p.id] && ["queued", "running"].includes(jobs[p.id].status) && (
                  <div className="bar" style={{ marginTop: 10 }}><div style={{ width: `${(jobs[p.id].progress ?? 0) * 100}%` }} /></div>
                )}
              </div>
            </a>
          );
        })}
      </div>
    </>
  );
}
