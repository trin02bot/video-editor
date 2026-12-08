"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Icon from "./Icon";
import { PLATFORMS, label, loadSocial, startConnect, type Platform, type Post, type SocialAccount } from "@/lib/social";

/** Plan page: connect YouTube / Instagram / TikTok / Facebook. */
export function ConnectedAccounts({ orgId }: { orgId: string }) {
  const [s, setS] = useState<Awaited<ReturnType<typeof loadSocial>> | null>(null);
  const [err, setErr] = useState("");
  const load = () => loadSocial(orgId).then(setS);
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [orgId]);
  const failed = s?.connects.find((c) => c.status === "failed");
  return (
    <div className="card" id="publishing">
      <p className="muted" style={{ marginTop: 0 }}>Connect your accounts to post clips and episodes straight from here, now or on a schedule. View counts come back here and help pick better clips next time.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
        {PLATFORMS.map((p) => {
          const mine = (s?.accounts ?? []).filter((a) => a.platform === p.id);
          return (
            <div key={p.id} className="card" style={{ margin: 0, borderColor: mine.length ? `${p.color}66` : undefined }}>
              <strong style={{ color: p.color }}>{p.label}</strong>
              {mine.map((a) => (
                <div key={a.id} className="row" style={{ justifyContent: "space-between", marginTop: 8 }}>
                  <span>{a.name}</span>
                  <button className="quiet" aria-label={`Disconnect ${a.name}`} onClick={async () => { await supabase.from("social_accounts").delete().eq("id", a.id); load(); }}><Icon name="trash" size={15} /></button>
                </div>
              ))}
              <div style={{ marginTop: 10 }}>
                {p.clientId
                  ? <button className="ghost" onClick={() => startConnect(p.id, orgId).catch((e) => setErr(e.message))}><Icon name="plus" size={15} />{mine.length ? "Add another" : "Connect"}</button>
                  : <span className="dim" style={{ fontSize: 13 }}>Coming soon: being switched on for your studio.</span>}
              </div>
            </div>
          );
        })}
      </div>
      {(err || failed) && <p className="bad" style={{ fontSize: 14 }}>{err || `${label(failed!.platform)} didn't connect: ${failed!.error}`}</p>}
    </div>
  );
}

const local = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

/** Post a clip or the episode to one or more accounts, now or later. */
export function PublishDialog({ orgId, projectId, deliverable, clipTitle, caption, title, onClose }: {
  orgId: string; projectId: string; deliverable: { id: string; kind: string }; clipTitle: string; caption: string; title?: string; onClose: (posted: boolean) => void;
}) {
  const [accounts, setAccounts] = useState<SocialAccount[] | null>(null);
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [cap, setCap] = useState(caption); const [ttl, setTtl] = useState(title ?? clipTitle);
  const [when, setWhen] = useState<"now" | "later">("now"); const [at, setAt] = useState(local(new Date(Date.now() + 3600e3)));
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  useEffect(() => { loadSocial(orgId).then((s) => setAccounts(s.accounts)); }, [orgId]);
  const vertical = deliverable.kind === "short" || deliverable.kind === "viral";
  const usable = (accounts ?? []).filter((a) => vertical || a.platform === "youtube" || a.platform === "facebook");
  async function go() {
    setBusy(true); setErr("");
    const scheduled_at = when === "now" ? new Date().toISOString() : new Date(at).toISOString();
    const rows = usable.filter((a) => pick.has(a.id)).map((a) => ({ org_id: orgId, project_id: projectId, deliverable_id: deliverable.id, account_id: a.id,
      platform: a.platform, title: a.platform === "youtube" ? ttl : "", caption: cap, clip_title: clipTitle, scheduled_at }));
    const { error } = await supabase.from("posts").insert(rows);
    setBusy(false); if (error) setErr("That didn't save. Try again."); else onClose(true);
  }
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label="Publish" onClick={() => onClose(false)}>
      <div className="card" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 560, width: "100%" }}>
        <div className="row" style={{ justifyContent: "space-between" }}><strong>Publish “{clipTitle}”</strong><button className="quiet" onClick={() => onClose(false)} aria-label="Close">✕</button></div>
        {accounts === null ? <p className="muted">Loading…</p> : !usable.length ? (
          <p className="muted">Connect {vertical ? "YouTube, Instagram, TikTok or Facebook" : "YouTube or Facebook"} first on the <a href={here("/account#publishing")}>Plan page</a>.</p>
        ) : (<>
          <div className="row" style={{ flexWrap: "wrap", gap: 8, margin: "12px 0" }}>
            {usable.map((a) => (
              <label key={a.id} className={`chip${pick.has(a.id) ? " on" : ""}`} style={{ margin: 0 }}>
                <input type="checkbox" checked={pick.has(a.id)} onChange={() => { const n = new Set(pick); if (n.has(a.id)) n.delete(a.id); else n.add(a.id); setPick(n); }} />
                {label(a.platform as Platform)} · {a.name}
              </label>
            ))}
          </div>
          {usable.some((a) => pick.has(a.id) && a.platform === "youtube") && (<>
            <label htmlFor="pt">YouTube title</label>
            <input id="pt" maxLength={100} value={ttl} onChange={(e) => setTtl(e.target.value)} />
          </>)}
          <label htmlFor="pc">Caption</label>
          <textarea id="pc" rows={5} value={cap} onChange={(e) => setCap(e.target.value)} />
          <div className="row" style={{ gap: 14, marginTop: 10, flexWrap: "wrap" }}>
            <label className="row" style={{ gap: 6, margin: 0 }}><input type="radio" checked={when === "now"} onChange={() => setWhen("now")} />Post now</label>
            <label className="row" style={{ gap: 6, margin: 0 }}><input type="radio" checked={when === "later"} onChange={() => setWhen("later")} />Schedule</label>
            {when === "later" && <input type="datetime-local" value={at} min={local(new Date())} onChange={(e) => setAt(e.target.value)} style={{ width: "auto" }} />}
          </div>
          {err && <p className="bad">{err}</p>}
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 14 }}>
            <button disabled={busy || !pick.size || !cap.trim()} onClick={go}><Icon name="spark" size={16} />{when === "now" ? `Post to ${pick.size || ""} account${pick.size === 1 ? "" : "s"}` : "Schedule"}</button>
          </div>
        </>)}
      </div>
    </div>
  );
}

const n = (x: number | null) => (x == null ? "–" : x >= 1e6 ? `${(x / 1e6).toFixed(1)}M` : x >= 1e3 ? `${(x / 1e3).toFixed(1)}K` : String(x));

/** Episode page: everything posted or scheduled from this episode, with live view counts. */
export function PostsList({ projectId }: { projectId: string }) {
  const [posts, setPosts] = useState<Post[] | null>(null);
  const load = () => supabase.from("posts").select("*").eq("project_id", projectId).order("scheduled_at", { ascending: false }).then(({ data }) => setPosts((data ?? []) as Post[]));
  useEffect(() => { load(); const id = setInterval(load, 30000); return () => clearInterval(id); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [projectId]);
  if (!posts) return <p className="muted">Loading…</p>;
  if (!posts.length) return <p className="muted">Nothing posted yet. Use <b>Publish</b> on any clip, or on the episode, to post now or schedule it.</p>;
  const total = posts.reduce((s, p) => s + (p.views ?? 0), 0);
  return (
    <div>
      <p className="muted" style={{ marginTop: 0 }}>{posts.filter((p) => p.status === "posted").length} posted · <b>{n(total)}</b> views so far. Counts refresh every few hours.</p>
      <div className="posts">
        {posts.map((p) => (
          <div key={p.id} className="post">
            <span className={`pill-status ${p.status === "posted" ? "done" : p.status === "failed" ? "failed" : "editing"}`}>{p.status === "scheduled" ? `Scheduled ${new Date(p.scheduled_at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}` : p.status[0].toUpperCase() + p.status.slice(1)}</span>
            <span className="t"><b>{label(p.platform)}</b> · {p.clip_title}</span>
            <span className="stats">{p.status === "posted" ? <>{n(p.views)} views · {n(p.likes)} likes · {n(p.comments)} comments</> : p.error ? <span className="bad">{p.error}</span> : null}</span>
            <span className="row" style={{ gap: 6 }}>
              {p.url && <a className="btn ghost" href={p.url} target="_blank" rel="noreferrer">Open</a>}
              {p.status === "scheduled" && <button className="ghost" onClick={async () => { await supabase.from("posts").update({ status: "canceled" }).eq("id", p.id); load(); }}>Cancel</button>}
              {p.status === "failed" && <button className="ghost" onClick={async () => { await supabase.from("posts").update({ status: "scheduled", scheduled_at: new Date().toISOString(), error: null }).eq("id", p.id); load(); }}>Retry</button>}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
