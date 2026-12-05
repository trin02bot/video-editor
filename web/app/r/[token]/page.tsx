"use client";
import { useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import Icon from "@/components/Icon";
import { clock } from "@/lib/status";
import { APP_NAME } from "@/lib/brand";

type Info = {
  project: { id: string; name: string; review_status: string; approved_at: string | null };
  show: string; accent: string; org: string; brand?: { name?: string; logo_url?: string; accent?: string };
  episode: { path: string; job_id: string } | null;
  timeline: { keep: [number, number][]; fps: number } | null;
  notes: { id: string; t: number; body: string; author_name: string; status: string }[];
};
function toMaster(t: number, keep: [number, number][] | undefined, fps: number) {
  if (!keep?.length) return null;
  let cum = 0;
  for (const [a, b] of keep) { const d = (b - a) / fps; if (t <= cum + d) return a / fps + (t - cum); cum += d; }
  return keep[keep.length - 1][1] / fps;
}

/** Client review without an account: watch, leave notes at exact moments, approve. */
export default function ShareReview({ params }: { params: { token: string } }) {
  const v = useRef<HTMLVideoElement>(null);
  const [info, setInfo] = useState<Info | null | undefined>(undefined);
  const [src, setSrc] = useState("");
  const [t, setT] = useState(0); const [dur, setDur] = useState(0); const [noteAt, setNoteAt] = useState(0);
  const [text, setText] = useState(""); const [who, setWho] = useState(""); const [busy, setBusy] = useState(false); const [msg, setMsg] = useState("");
  async function load() {
    const { data } = await supabase.rpc("review_link_info", { tok: params.token });
    const d = (data ?? null) as Info | null; setInfo(d);
    if (d?.episode && !src) {
      const s = await supabase.storage.from("deliverables").createSignedUrl(d.episode.path, 6 * 3600);
      setSrc(s.data?.signedUrl ?? "");
    }
  }
  useEffect(() => { try { setWho(localStorage.getItem("review_name") ?? ""); } catch { /* private mode */ } load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);
  useEffect(() => {
    const el = v.current; if (!el) return;
    const tick = () => setT(el.currentTime), md = () => setDur(el.duration || 0), pa = () => setNoteAt(el.currentTime);
    el.addEventListener("timeupdate", tick); el.addEventListener("loadedmetadata", md); el.addEventListener("pause", pa);
    return () => { el.removeEventListener("timeupdate", tick); el.removeEventListener("loadedmetadata", md); el.removeEventListener("pause", pa); };
  }, [src]);
  const seek = (x: number) => { if (v.current) { v.current.currentTime = x; setNoteAt(x); } };
  const pct = (x: number) => `${dur ? Math.min(100, (x / dur) * 100) : 0}%`;
  const remember = () => { try { localStorage.setItem("review_name", who); } catch { /* private mode */ } };

  async function addNote() {
    if (!text.trim()) return; setBusy(true); remember();
    const { error } = await supabase.rpc("review_link_note", { tok: params.token, at: +noteAt.toFixed(2), master_at: toMaster(noteAt, info?.timeline?.keep, info?.timeline?.fps ?? 30), body: text, who });
    setBusy(false); if (error) { setMsg(error.message); return; }
    setText(""); setMsg("Note sent. The editor sees it right away."); load();
  }
  async function approve() {
    setBusy(true); remember();
    const { error } = await supabase.rpc("review_link_approve", { tok: params.token, who });
    setBusy(false); setMsg(error ? error.message : ""); load();
  }

  if (info === undefined) return <p className="muted" style={{ padding: 40 }}>Loading…</p>;
  if (info === null) return (
    <div className="card" style={{ maxWidth: 520, margin: "60px auto" }}>
      <h2 style={{ marginTop: 0 }}>This review link isn&apos;t active</h2>
      <p className="muted">It may have expired or been turned off. Ask whoever sent it for a new link.</p>
    </div>
  );
  const approved = info.project.review_status === "approved";
  return (
    <div className="share-review">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", margin: "8px 0 18px", gap: 12, flexWrap: "wrap" }}>
        <div>
          {info.brand?.name && <div className="wl-brand" style={{ color: info.brand.accent, marginBottom: 10 }}>{info.brand.logo_url ? <img src={info.brand.logo_url} alt="" /> : null}<b>{info.brand.name}</b></div>}
          <div className="eyebrow" style={{ color: info.accent }}>{info.show || info.org}</div>
          <h1 style={{ margin: "4px 0 0" }}>{info.project.name}</h1>
        </div>
        <span className={`pill-status ${approved ? "done" : "review"}`}>{approved ? "Approved" : "Ready for your review"}</span>
      </div>
      {approved && <div className="banner ok"><div><div className="t" style={{ color: "var(--green)" }}>Approved</div>
        <div className="muted" style={{ fontSize: 14 }}>{info.project.approved_at ? `Approved ${new Date(info.project.approved_at).toLocaleString()}.` : ""} Thank you!</div></div></div>}
      <div className="review">
        <div>
          {info.episode ? <video ref={v} className="thumb" style={{ aspectRatio: "16 / 9", borderRadius: 18 }} controls playsInline preload="metadata" src={src ? `${src}#t=0.1` : undefined} />
            : <div className="card"><p className="muted" style={{ margin: 0 }}>The episode isn&apos;t ready yet. Check back soon.</p></div>}
          <div className="rtrack" onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * dur); }}>
            <div className="played" style={{ width: pct(t) }} />
            {info.notes.map((n) => <div key={n.id} className="mk" style={{ left: pct(n.t) }} title={`${clock(n.t)}: ${n.body}`} />)}
            <div className="ph" style={{ left: pct(t) }} />
          </div>
          <p className="muted" style={{ fontSize: 13, marginTop: 8 }}>Pause where something should change, write a note, and send it. Notes show in amber on the timeline.</p>
        </div>
        <aside className="card" style={{ margin: 0 }}>
          <label htmlFor="who" style={{ marginTop: 0 }}>Your name</label>
          <input id="who" value={who} onChange={(e) => setWho(e.target.value)} placeholder="So the editor knows who wrote it" />
          <label htmlFor="note">Note at <span className="mono" style={{ color: "var(--amber)" }}>{clock(noteAt)}</span></label>
          <textarea id="note" rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="What should change here?" />
          <div className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
            <button className="quiet" style={{ padding: 0 }} onClick={() => setNoteAt(t)}>Use current time</button>
            <button className="raised" disabled={busy || !text.trim()} onClick={addNote}><Icon name="plus" size={16} />Send note</button>
          </div>
          {msg && <p className="muted" style={{ fontSize: 13 }}>{msg}</p>}
          <div style={{ marginTop: 12, maxHeight: 360, overflowY: "auto" }}>
            {info.notes.map((n) => (
              <div className="note" key={n.id}>
                <button className="quiet" style={{ padding: 0, minHeight: 0 }} onClick={() => seek(n.t)}><span className="tc">{clock(n.t)}</span></button>
                <span className="muted" style={{ fontSize: 13, marginLeft: 8 }}>{n.author_name}</span>
                <div style={{ marginTop: 6, whiteSpace: "pre-wrap" }}>{n.body}</div>
              </div>
            ))}
          </div>
          <button className="approve" style={{ marginTop: 16, width: "100%" }} disabled={busy || approved} onClick={approve}><Icon name="check" size={18} />{approved ? "Approved" : "Approve episode"}</button>
        </aside>
      </div>
      {!info.brand?.name && <p className="dim" style={{ fontSize: 12, textAlign: "center", marginTop: 30 }}>Shared with {APP_NAME}</p>}
    </div>
  );
}
