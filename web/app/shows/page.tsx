"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import { APP_NAME } from "@/lib/brand";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { episodeStatus, stepName, clock } from "@/lib/status";
import type { Job, Project } from "@/lib/types";
import { loadAccount, type Account } from "@/lib/account";

type Kit = { id: string; show_name: string };
type Ep = { p: Project; job?: Job; thumb?: string; hasEpisode: boolean; clips: number; seconds?: number; editedAt?: string };

/** Shows home: one row per show, episodes newest first, like a streaming app. */
export default function Shows() {
  const uid = useAuth();
  const [acct, setAcct] = useState<Account | null>(null);
  const [kits, setKits] = useState<Kit[]>([]);
  const [eps, setEps] = useState<Ep[] | null>(null);

  useEffect(() => {
    if (!uid) return;
    loadAccount().then(setAcct);
    (async () => {
      const [{ data: ps }, { data: js }, { data: dels }, { data: ks }, { data: trs }] = await Promise.all([
        supabase.from("projects").select("*").neq("kind", "reel").order("created_at", { ascending: false }),
        supabase.from("jobs").select("id, project_id, kind, status, stage, progress, error, created_at, params").order("created_at", { ascending: false }).limit(300),
        supabase.from("deliverables").select("project_id, job_id, kind, title, storage_path, created_at").order("created_at", { ascending: false }),
        supabase.from("brand_kits").select("id, show_name").order("created_at"),
        supabase.from("transcripts").select("project_id, keep, keep_fps"),
      ]);
      const jobs = (js ?? []) as Job[];
      const deleting = new Set(jobs.filter((j) => j.kind === "delete" && j.status !== "failed").map((j) => j.project_id));
      const list = ((ps ?? []) as Project[]).filter((p) => !deleting.has(p.id));
      const length: Record<string, number> = {};
      for (const t of trs ?? []) if (t.keep) length[t.project_id] = (t.keep as [number, number][]).reduce((n, [a, b]) => n + b - a, 0) / (t.keep_fps ?? 30);
      // thumbnail: the latest camera-check frame of each episode
      const pick: Record<string, string> = {};
      for (const d of dels ?? []) if (d.kind === "inspect" && !pick[d.project_id]) pick[d.project_id] = d.storage_path;
      const paths = Object.values(pick); let byPath: Record<string, string> = {};
      if (paths.length) {
        const { data: signed } = await supabase.storage.from("deliverables").createSignedUrls(paths, 3600);
        byPath = Object.fromEntries((signed ?? []).map((s) => [s.path, s.signedUrl]));
      }
      setKits((ks ?? []) as Kit[]);
      setEps(list.map((p) => {
        const mine = jobs.filter((j) => j.project_id === p.id && !(j.error ?? "").startsWith("Skipped:") && j.kind !== "audio_check" && j.kind !== "excerpt");
        const job = mine.find((j) => j.status === "running") ?? mine.find((j) => j.status === "queued") ?? mine[0];
        const pd = (dels ?? []).filter((d) => d.project_id === p.id);
        const lastEp = pd.find((d) => d.kind === "episode");
        const clips = lastEp ? pd.filter((d) => d.kind === "short" && d.job_id === pd.find((x) => x.kind === "short")?.job_id).length : 0;
        return { p, job, thumb: pick[p.id] ? byPath[pick[p.id]] : undefined, hasEpisode: !!lastEp, clips, seconds: length[p.id], editedAt: lastEp?.created_at };
      }));
    })();
  }, [uid]);

  const lim = acct?.plan?.episodes_per_month ?? null; const used = acct?.used ?? 0;
  const now = new Date(); const reset = new Date(now.getFullYear(), now.getMonth() + 1, 1).toLocaleDateString(undefined, { month: "long", day: "numeric" });
  const waiting = (eps ?? []).filter((e) => e.hasEpisode && (e.p.review_status === "ready" || e.p.review_status === "none") && !(e.job && ["queued", "running"].includes(e.job.status)));
  const shows = [...kits.map((k) => ({ id: k.id, name: k.show_name })), { id: "", name: "Other episodes" }]
    .map((s) => ({ ...s, eps: (eps ?? []).filter((e) => (e.p.brand_kit_id ?? "") === s.id || (s.id === "" && e.p.brand_kit_id && !kits.some((k) => k.id === e.p.brand_kit_id))) }))
    .filter((s) => s.eps.length || (s.id && kits.length <= 6));
  const ago = (d?: string) => { if (!d) return ""; const m = Math.round((Date.now() - +new Date(d)) / 60000);
    return m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} hr ago` : `${Math.round(m / 1440)} days ago`; };

  return (
    <>
      <h1>Your shows</h1>
      <p className="muted" style={{ margin: "0 0 8px", fontSize: 17 }}>
        {!acct ? " " : lim == null ? `${used} episode${used === 1 ? "" : "s"} this month · ${acct.plan?.name ?? ""} plan`
          : <>{used} of {lim} episodes used this month · resets {reset}{used >= lim && <> · <a href={here("/account")}>Upgrade</a></>}</>}
      </p>

      {waiting.slice(0, 1).map((e) => (
        <div key={e.p.id} className="banner" style={{ marginTop: 26, padding: 16 }}>
          <div className="row" style={{ gap: 20, flexWrap: "nowrap", minWidth: 0 }}>
            <div className="ep-thumb only-desktop" style={{ width: 190, flex: "none" }}>{e.thumb && <img src={e.thumb} alt="" />}</div>
            <div style={{ minWidth: 0 }}>
              <div className="kicker">Ready for your review</div>
              <div className="t">{e.p.episode_label ? `${e.p.episode_label} · ` : ""}{e.p.name}</div>
              <div className="muted">{kits.find((k) => k.id === e.p.brand_kit_id)?.show_name}{e.editedAt ? ` · edited ${ago(e.editedAt)}` : ""}</div>
            </div>
          </div>
          <a className="btn" href={here(`/projects/${e.p.id}/review`)}>Review episode</a>
        </div>
      ))}

      {eps && eps.length === 0 && (
        <div className="card" style={{ textAlign: "center", padding: 48, marginTop: 28 }}>
          <h2 style={{ marginTop: 0 }}>Upload your first episode</h2>
          <p className="muted">Add your camera files (or Drive / Dropbox links). {APP_NAME} syncs them, edits the episode and makes your trailer, clips and captions.</p>
          <a className="btn" href={here("/projects/new")}><Icon name="upload" />Upload episode</a>
        </div>
      )}
      {!eps && <p className="muted" style={{ marginTop: 28 }}>Loading your shows…</p>}

      {shows.map((s) => (
        <section key={s.id || "other"} style={{ marginTop: 40 }}>
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
            <h2 style={{ margin: 0, fontSize: 26 }}>{s.name}</h2>
            {s.id && <a href={here("/brand-kits")}>Show settings</a>}
          </div>
          <div className="shelf">
            {s.eps.map(({ p, job, thumb, hasEpisode, clips, seconds }) => {
              const st = episodeStatus(p, job, hasEpisode);
              const editing = job && ["queued", "running"].includes(job.status) && job.kind !== "inspect";
              return (
                <a key={p.id} href={here(`/projects/${p.id}`)} style={{ color: "inherit" }}>
                  <div className="ep-thumb">
                    {thumb && <img src={thumb} alt="" style={{ opacity: editing ? 0.5 : 0.9 }} />}
                    {editing ? (
                      <div className="prog">{`Editing · ${stepName(job)}`}<div className="bar" style={{ marginTop: 10 }}><div style={{ width: `${Math.round((job!.progress ?? 0) * 100)}%` }} /></div></div>
                    ) : <span className={`pill-status ${st.cls}`}>{st.label}</span>}
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 17, marginTop: 14 }}>{p.episode_label ? `${p.episode_label} · ` : ""}{p.name}</div>
                  <div className="muted">
                    {editing ? "Ready in under an hour" : hasEpisode ? [seconds ? clock(seconds) : "", clips ? `${clips} clips` : ""].filter(Boolean).join(" · ") : st.label === "Setup needed" ? "Match faces to start the edit" : ""}
                  </div>
                </a>
              );
            })}
            <a href={s.id ? `/projects/new?kit=${s.id}` : "/projects/new"} className="ep-new"><span><Icon name="plus" size={26} /><br />New episode</span></a>
          </div>
        </section>
      ))}
    </>
  );
}
