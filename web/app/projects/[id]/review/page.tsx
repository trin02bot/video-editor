"use client";
import { abs } from "@/lib/base";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { clock, episodeStatus } from "@/lib/status";
import { loadAccount, type Account } from "@/lib/account";
import type { Deliverable, Job, Project, ReviewNote } from "@/lib/types";

/** Finished-video time -> recording time, so notes stay attached to the moment after later edits. */
function toMaster(t: number, keep: [number, number][] | null, fps: number) {
  if (!keep?.length) return null;
  let cum = 0;
  for (const [a, b] of keep) { const d = (b - a) / fps; if (t <= cum + d) return a / fps + (t - cum); cum += d; }
  return keep[keep.length - 1][1] / fps;
}

/** Review mode: watch, leave notes at exact moments, then send changes or approve. */
export default function Review({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const v = useRef<HTMLVideoElement>(null);
  const [p, setP] = useState<Project | null>(null);
  const [ep, setEp] = useState<Deliverable | null>(null);
  const [src, setSrc] = useState("");
  const [keep, setKeep] = useState<{ keep: [number, number][]; fps: number; job: string } | null>(null);
  const [notes, setNotes] = useState<ReviewNote[]>([]);
  const [acct, setAcct] = useState<Account | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [t, setT] = useState(0); const [dur, setDur] = useState(0);
  const [noteAt, setNoteAt] = useState(0); const [text, setText] = useState("");
  const [done, setDone] = useState<"" | "sent" | "approved">("");
  const [busy, setBusy] = useState(false);
  const [kitName, setKitName] = useState("");
  const [exportUrl, setExportUrl] = useState("");
  const [shared, setShared] = useState("");

  async function load() {
    const [a, d, tr, n, j] = await Promise.all([
      supabase.from("projects").select("*").eq("id", params.id).single(),
      supabase.from("deliverables").select("*").eq("project_id", params.id).eq("kind", "episode").order("created_at", { ascending: false }).limit(1),
      supabase.from("transcripts").select("keep, keep_fps, keep_job").eq("project_id", params.id).maybeSingle(),
      supabase.from("review_notes").select("*").eq("project_id", params.id).neq("status", "resolved").order("t"),
      supabase.from("jobs").select("id, kind, status, stage, progress, error, created_at, params, project_id, log").eq("project_id", params.id).order("created_at", { ascending: false }).limit(3),
    ]);
    setP(a.data); setNotes((n.data ?? []) as ReviewNote[]); setJobs((j.data ?? []) as Job[]);
    const e = (d.data ?? [])[0] as Deliverable | undefined;
    if (e && e.id !== ep?.id) {
      setEp(e);
      const b = supabase.storage.from("deliverables");
      const [s, x] = await Promise.all([b.createSignedUrl(e.storage_path, 6 * 3600), b.createSignedUrl(e.storage_path, 6 * 3600, { download: true })]);
      setSrc(s.data?.signedUrl ?? ""); setExportUrl(x.data?.signedUrl ?? "");
    }
    if (tr.data?.keep) setKeep({ keep: tr.data.keep as [number, number][], fps: tr.data.keep_fps ?? 30, job: tr.data.keep_job });
    if (a.data?.brand_kit_id) supabase.from("brand_kits").select("show_name").eq("id", a.data.brand_kit_id).maybeSingle().then(({ data }) => setKitName(data?.show_name ?? ""));
  }
  useEffect(() => { if (uid) { load(); loadAccount().then(setAcct); } /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [uid]);
  useEffect(() => {
    const el = v.current; if (!el) return;
    const tick = () => setT(el.currentTime);
    const pause = () => setNoteAt(el.currentTime);              // pausing sets the note time
    const md = () => setDur(el.duration || 0);
    el.addEventListener("timeupdate", tick); el.addEventListener("pause", pause); el.addEventListener("loadedmetadata", md);
    return () => { el.removeEventListener("timeupdate", tick); el.removeEventListener("pause", pause); el.removeEventListener("loadedmetadata", md); };
  }, [src]);

  if (!p) return <p className="muted">Loading…</p>;
  if (!ep) return (<><Link href={`/projects/${p.id}`} className="muted">← {p.name}</Link><p className="muted">The episode isn't ready for review yet.</p></>);

  const fps = keep?.fps ?? 30;
  const mapOk = keep && keep.job === ep.job_id;
  const drafts = notes.filter((n) => n.status === "draft");
  const sent = notes.filter((n) => n.status === "sent");
  const admin = !!acct?.org.is_platform_admin;
  const me = acct?.name || acct?.email?.split("@")[0] || "You";
  const seek = (x: number) => { if (v.current) { v.current.currentTime = Math.max(0, Math.min(dur || x, x)); setNoteAt(v.current.currentTime); } };
  const pct = (x: number) => `${dur ? (100 * x) / dur : 0}%`;
  const job = jobs.find((j) => j.status === "running" || j.status === "queued");
  const st = episodeStatus(p, job, true);

  async function addNote() {
    const body = text.trim(); if (!body) return;
    setBusy(true);
    const row = { project_id: p!.id, job_id: ep!.job_id, t: +noteAt.toFixed(2), master_t: mapOk ? toMaster(noteAt, keep!.keep, fps) : null,
      body, author_id: acct?.userId ?? null, author_name: me, status: "draft" };
    const { data } = await supabase.from("review_notes").insert(row).select().single();
    if (data) setNotes([...notes, data as ReviewNote].sort((a, b) => a.t - b.t));
    setText(""); setBusy(false);
  }
  async function removeNote(n: ReviewNote) {
    await supabase.from("review_notes").delete().eq("id", n.id); setNotes(notes.filter((x) => x.id !== n.id));
  }
  async function resolve(n: ReviewNote) {
    await supabase.from("review_notes").update({ status: "resolved" }).eq("id", n.id); setNotes(notes.filter((x) => x.id !== n.id));
  }
  async function sendChanges() {
    setBusy(true);
    await supabase.from("review_notes").update({ status: "sent" }).in("id", drafts.map((n) => n.id));
    await supabase.from("projects").update({ review_status: "changes" }).eq("id", p!.id);
    setDone("sent"); setBusy(false); load();
  }
  async function shareLink() {
    const { data: ex } = await supabase.from("review_links").select("token").eq("project_id", p!.id).is("revoked_at", null).gt("expires_at", new Date().toISOString()).order("created_at", { ascending: false }).limit(1);
    let tok = ex?.[0]?.token as string | undefined;
    if (!tok) { const { data } = await supabase.from("review_links").insert({ project_id: p!.id, created_by: acct?.userId ?? null }).select("token").single(); tok = data?.token; }
    if (!tok) { setShared("Couldn't make a link"); return; }
    const url = abs(`/r/${tok}`);
    try { await navigator.clipboard.writeText(url); setShared("Link copied"); } catch { window.prompt("Copy this review link:", url); setShared("Link ready"); }
    setTimeout(() => setShared(""), 4000);
  }
  async function approve() {
    setBusy(true);
    await supabase.from("projects").update({ review_status: "approved", approved_at: new Date().toISOString() }).eq("id", p!.id);
    setDone("approved"); setBusy(false); load();
  }

  const noteRow = (n: ReviewNote) => (
    <div className="note" key={n.id}>
      <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
        <span className="row" style={{ gap: 8 }}>
          <button className="quiet" style={{ padding: 0, minHeight: 0 }} onClick={() => seek(n.t)} aria-label={`Jump to ${clock(n.t)}`}><span className="tc">{clock(n.t)}</span></button>
          <span className="muted" style={{ fontSize: 13 }}>{n.author_name || "Note"}{n.status === "sent" ? " · sent" : ""}</span>
        </span>
        {n.status === "draft" && n.author_id === acct?.userId && <button className="quiet" style={{ minHeight: 32, padding: "0 6px" }} onClick={() => removeNote(n)} aria-label="Delete note"><Icon name="trash" size={16} /></button>}
        {n.status === "sent" && admin && <button className="quiet" style={{ minHeight: 32, padding: "0 6px" }} onClick={() => resolve(n)}><Icon name="check" size={16} />Done</button>}
      </div>
      <div style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>{n.body}</div>
    </div>
  );

  return (
    <>
      <Link href={`/projects/${p.id}`} className="muted" style={{ fontSize: 15 }}>← {kitName ? `${kitName} · ` : ""}{p.episode_label ? `${p.episode_label} · ` : ""}{p.name}</Link>
      <div className="row" style={{ justifyContent: "space-between", margin: "6px 0 20px" }}>
        <span className="row" style={{ gap: 14 }}><h1 style={{ margin: 0 }}>Review</h1><span className={`pill-status ${st.cls}`}>{st.label}</span></span>
        <span className="row" style={{ gap: 10 }}>
          <Link className="btn ghost" href={`/projects/${p.id}/edit`}><Icon name="scissors" size={18} />Edit video</Link>
          {exportUrl && <a className="btn dl" href={exportUrl}><Icon name="download" size={18} />Export episode</a>}
          <button className="ghost" onClick={shareLink}><Icon name="copy" size={18} />{shared || "Share review link"}</button>
        </span>
      </div>

      {done === "approved" || (p.review_status === "approved" && !drafts.length) ? (
        <div className="banner ok"><div><div className="t" style={{ color: "var(--green)" }}>Episode approved</div>
          <div className="muted" style={{ fontSize: 14 }}>{p.approved_at ? `Approved ${new Date(p.approved_at).toLocaleString()}. ` : ""}Everything is ready to download and post.</div></div>
          <Link className="btn ghost" href={`/projects/${p.id}`}>Back to the episode</Link></div>
      ) : done === "sent" ? (
        <div className="banner" style={{ borderColor: "rgba(245,184,75,.45)" }}><div><div className="t" style={{ color: "var(--amber)" }}>Notes sent</div>
          <div className="muted" style={{ fontSize: 14 }}>We'll make the changes. The new version will show up here for review.</div></div>
          <Link className="btn ghost" href={`/projects/${p.id}`}>Back to the episode</Link></div>
      ) : null}

      <div className="review">
        <div>
          <video ref={v} className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 18 }} controls playsInline preload="metadata" src={src ? `${src}#t=0.1` : undefined} />
          <div className="rtrack" role="slider" aria-label="Timeline with notes" aria-valuemin={0} aria-valuemax={dur} aria-valuenow={t}
            onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * dur); }}>
            <div className="played" style={{ width: pct(t) }} />
            {notes.map((n) => <div key={n.id} className="mk" style={{ left: pct(n.t) }} title={`${clock(n.t)}: ${n.body}`} />)}
            <div className="ph" style={{ left: pct(t) }} />
          </div>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
            <span className="mono muted" style={{ fontSize: 13 }}>{clock(t)} / {clock(dur)}</span>
            <span className="muted" style={{ fontSize: 13 }}>Pause or tap the timeline to place a note. Notes show in amber.</span>
          </div>
        </div>

        <aside className="card" style={{ margin: 0 }}>
          <strong>Notes</strong>
          <div style={{ marginTop: 10 }}>
            <label htmlFor="note" style={{ marginTop: 0 }}>Note at <span className="mono" style={{ color: "var(--amber)" }}>{clock(noteAt)}</span></label>
            <textarea id="note" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="What should change here?" style={{ resize: "vertical" }} />
            <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
              <button className="quiet" style={{ padding: 0 }} onClick={() => setNoteAt(t)}>Use current time</button>
              <button className="raised" disabled={busy || !text.trim()} onClick={addNote}><Icon name="plus" size={16} />Add</button>
            </div>
          </div>
          <div style={{ marginTop: 10, maxHeight: 420, overflowY: "auto" }}>
            {drafts.map(noteRow)}
            {sent.length > 0 && <div className="muted" style={{ fontSize: 13, marginTop: 14 }}>Sent earlier</div>}
            {sent.map(noteRow)}
            {!notes.length && <p className="muted" style={{ fontSize: 14 }}>No notes yet. If everything looks right, approve the episode.</p>}
          </div>
          <div style={{ display: "grid", gap: 10, marginTop: 16 }}>
            <button className="approve" disabled={busy || !!drafts.length || p.review_status === "approved"} onClick={approve}><Icon name="check" size={18} />Approve episode</button>
            {drafts.length > 0 && <p className="dim" style={{ fontSize: 13, margin: "-4px 0 0" }}>You have notes that aren't sent. Send them, or delete them to approve.</p>}
            <button className="ghost" disabled={busy || !drafts.length} onClick={sendChanges}>Send {drafts.length || ""} note{drafts.length === 1 ? "" : "s"} for changes</button>
          </div>
        </aside>
      </div>
    </>
  );
}
