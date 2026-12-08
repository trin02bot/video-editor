"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import Link from "next/link";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import DownloadAll from "@/components/DownloadAll";
import type { Deliverable, Project } from "@/lib/types";

type Kit = { show_name: string; accent: string };
const INTERNAL = new Set(["inspect", "clip_still", "clip_plan", "trailer_preview", "reel_template", "shorts_meta", "viral_meta", "rough"]);
const LABEL: Record<string, string> = {
  episode: "Full episode", part: "Episode part", trailer: "Trailer", short: "Clip", viral: "Viral clip", excerpt: "Exported part",
  transcript: "Transcript", srt: "Captions (.srt)", post_captions: "Post captions", youtube: "YouTube title, description & chapters",
  clips_zip: "All clips (.zip)", thumbnail: "Thumbnail", carousel: "Carousel slide", newsletter: "Newsletter / blog post",
};
const size = (b: number | null) => (b == null ? "" : b > 1e9 ? `${(b / 1e9).toFixed(2)} GB` : b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);

/** Simple markdown for the newsletter: ### / ## / # headings and paragraphs. */
function Md({ text }: { text: string }) {
  const clean = (s: string) => s.replace(/\*\*(.+?)\*\*/g, "$1").replace(/\*(.+?)\*/g, "$1");
  return <div className="md">{text.split(/\n{2,}/).flatMap((b, i) => {
    const [first, ...rest] = b.split("\n");
    const m = first.match(/^(#{1,3})\s+(.*)/);
    if (!m) return [<p key={i}>{clean(b)}</p>];
    const h = m[1].length === 1 ? <h3 key={`${i}h`}>{clean(m[2])}</h3> : <h4 key={`${i}h`}>{clean(m[2])}</h4>;
    return rest.join(" ").trim() ? [h, <p key={`${i}p`}>{clean(rest.join(" "))}</p>] : [h];
  })}</div>;
}

/** Content pack: everything one upload produced, every file downloadable. */
export default function Pack({ params }: { params: { id: string } }) {
  const uid = useAuth();
  const [p, setP] = useState<Project | null>(null);
  const [kit, setKit] = useState<Kit | null>(null);
  const [dels, setDels] = useState<Deliverable[]>([]);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [copied, setCopied] = useState("");

  useEffect(() => {
    if (!uid) return;
    (async () => {
      const [{ data: proj }, { data: ds }] = await Promise.all([
        supabase.from("projects").select("*").eq("id", params.id).single(),
        supabase.from("deliverables").select("*").eq("project_id", params.id).order("created_at", { ascending: true }),
      ]);
      if (!proj) return;
      if (proj.kind === "reel") { location.replace( here(`/reels/${proj.id}`)); return; }
      setP(proj as Project);
      if (proj.brand_kit_id) supabase.from("brand_kits").select("show_name, accent").eq("id", proj.brand_kit_id).single().then(({ data }) => setKit(data as Kit));
      // for each kind, the files of the most recent job that made that kind
      const all = ((ds ?? []) as Deliverable[]).filter((d) => !INTERNAL.has(d.kind));
      const lastJob: Record<string, string> = {};
      for (const d of all) lastJob[d.kind] = d.job_id;
      const shown = all.filter((d) => d.kind === "excerpt" || d.job_id === lastJob[d.kind]);
      setDels(shown);
      if (!shown.length) return;
      const { data: signed } = await supabase.storage.from("deliverables").createSignedUrls(shown.map((d) => d.storage_path), 6 * 3600);
      const byPath = Object.fromEntries((signed ?? []).map((s) => [s.path, s.signedUrl]));
      const u = Object.fromEntries(shown.map((d) => [d.id, byPath[d.storage_path]]));
      setUrls(u);
      const t: Record<string, string> = {};
      await Promise.all(shown.filter((d) => ["youtube", "newsletter", "post_captions"].includes(d.kind) && u[d.id]).map(async (d) => {
        try { const r = await fetch(u[d.id]); if (r.ok) t[d.id] = await r.text(); } catch { /* shown as a download only */ }
      }));
      setTexts(t);
    })();
  }, [uid, params.id]);

  if (!p) return <p className="muted">Loading…</p>;
  const of = (k: string) => dels.filter((d) => d.kind === k);
  const episode = of("episode").slice(-1)[0];
  const thumb = of("thumbnail")[0];
  const clips = [...of("short"), ...of("viral")];
  const rest = dels.filter((d) => !["episode", "part", "clips_zip"].includes(d.kind) && urls[d.id]);
  const heavy = rest.reduce((n, d) => n + (d.bytes ?? 0), 0) > 1.5e9;            // too big to zip in a browser: leave the videos out
  const small = heavy ? rest.filter((d) => !["short", "viral", "trailer", "excerpt"].includes(d.kind)) : rest;
  const copy = (id: string, s: string) => { navigator.clipboard.writeText(s); setCopied(id); setTimeout(() => setCopied(""), 1500); };
  const dl = (d: Deliverable, text = "Download") => urls[d.id] ? <a className="btn dl" href={urls[d.id]} download><Icon name="download" size={16} />{text}</a> : null;
  const yt = of("youtube")[0]; const nl = of("newsletter")[0]; const pc = of("post_captions")[0];

  return (
    <div className="pack">
      <Link href={`/projects/${p.id}`} className="muted" style={{ fontSize: 15 }}>← {p.name}</Link>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", gap: 16, marginTop: 8 }}>
        <div style={{ minWidth: 0 }}>
          {kit && <span className="brand-chip"><i className="kit-dot" style={{ background: kit.accent }} />{kit.show_name.toUpperCase()}{p.episode_label ? ` · ${p.episode_label.toUpperCase()}` : ""}</span>}
          <h1 style={{ margin: "10px 0 4px" }}>Content <em>pack.</em></h1>
          <p className="muted" style={{ margin: 0 }}>Everything this upload produced. Download any file, or all the small ones at once.</p>
        </div>
        <div className="row" style={{ gap: 10 }}>
          {episode && dl(episode, `Full episode · ${size(episode.bytes)}`)}
          <DownloadAll files={small.map((d) => ({ url: urls[d.id], name: urls[d.id].split("?")[0].split("/").pop() ?? d.title }))} name={p.name.replace(/[^A-Za-z0-9]+/g, "_")} label={heavy ? "Download captions, text & images (.zip)" : "Download everything else (.zip)"} suffix="Content_Pack" />
        </div>
      </div>

      {dels.length === 0 && <div className="card" style={{ marginTop: 18 }}><p className="muted" style={{ margin: 0 }}>Nothing finished yet. Files appear here as the edit makes them.</p></div>}

      {(episode || of("trailer").length > 0) && (
        <section className="pack-row">
          {episode && urls[episode.id] && (
            <div className="card pack-ep">
              <video src={urls[episode.id]} poster={thumb ? urls[thumb.id] : undefined} controls preload="none" playsInline />
              <div className="row" style={{ justifyContent: "space-between" }}><div><strong>Full episode</strong><div className="dim" style={{ fontSize: 13 }}>{size(episode.bytes)}</div></div>{dl(episode)}</div>
            </div>
          )}
          {of("trailer").map((t) => (
            <div key={t.id} className="card pack-tr">
              {urls[t.id] && <video src={`${urls[t.id]}#t=1`} controls preload="metadata" playsInline />}
              <div className="row" style={{ justifyContent: "space-between" }}><strong>Trailer</strong>{dl(t)}</div>
            </div>
          ))}
        </section>
      )}

      {clips.length > 0 && (
        <section>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
            <h2>{clips.length} clips, <em>ready to post.</em></h2>
            {of("clips_zip")[0] && dl(of("clips_zip")[0], "All clips (.zip)")}
          </div>
          <div className="reel-grid">
            {clips.map((c) => (
              <div key={c.id} className="reel-tile">
                <div className="reel-thumb">{urls[c.id] && <video src={`${urls[c.id]}#t=1`} preload="metadata" controls playsInline />}</div>
                <strong>{c.title.replace(/_/g, " ")}</strong>
                {dl(c, "Download MP4")}
              </div>
            ))}
          </div>
        </section>
      )}

      {of("carousel").length > 0 && (
        <section>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
            <h2>Instagram <em>carousel.</em></h2>
            <DownloadAll files={of("carousel").filter((d) => urls[d.id]).map((d) => ({ url: urls[d.id], name: `${d.title}.png` }))} name={p.name.replace(/[^A-Za-z0-9]+/g, "_")} label="Download slides (.zip)" suffix="Carousel" />
          </div>
          <div className="carousel-row">
            {of("carousel").map((d) => urls[d.id] && <a key={d.id} href={urls[d.id]} download className="carousel-slide"><img src={urls[d.id]} alt={d.title.replace(/_/g, " ")} /></a>)}
          </div>
          <p className="dim" style={{ fontSize: 13 }}>Quotes are exact lines from the episode. Tap a slide to download it.</p>
        </section>
      )}

      <section className="pack-row">
        {nl && (
          <div className="card pack-text">
            <div className="row" style={{ justifyContent: "space-between" }}><strong>Newsletter &amp; blog post</strong>
              <span className="row" style={{ gap: 8 }}>{texts[nl.id] && <button className="quiet" onClick={() => copy(nl.id, texts[nl.id])}><Icon name="copy" size={14} />{copied === nl.id ? "Copied" : "Copy"}</button>}{dl(nl, ".md")}</span></div>
            {texts[nl.id] ? <div className="paper"><Md text={texts[nl.id]} /></div> : <p className="dim">Download to read it.</p>}
          </div>
        )}
        {(yt || pc) && (
          <div className="card pack-text">
            {yt && <>
              <div className="row" style={{ justifyContent: "space-between" }}><strong>YouTube</strong>
                <span className="row" style={{ gap: 8 }}>{texts[yt.id] && <button className="quiet" onClick={() => copy(yt.id, texts[yt.id])}><Icon name="copy" size={14} />{copied === yt.id ? "Copied" : "Copy"}</button>}{dl(yt, ".txt")}</span></div>
              {texts[yt.id] && <pre className="pack-pre">{texts[yt.id]}</pre>}
            </>}
            {pc && <>
              <div className="row" style={{ justifyContent: "space-between", marginTop: yt ? 16 : 0 }}><strong>Post captions</strong>
                <span className="row" style={{ gap: 8 }}>{texts[pc.id] && <button className="quiet" onClick={() => copy(pc.id, texts[pc.id])}><Icon name="copy" size={14} />{copied === pc.id ? "Copied" : "Copy"}</button>}{dl(pc, "Download")}</span></div>
              {texts[pc.id] && <pre className="pack-pre">{texts[pc.id]}</pre>}
            </>}
          </div>
        )}
      </section>

      {of("thumbnail").length > 0 && (
        <section>
          <h2>Thumbnails.</h2>
          <div className="ready-eps">{of("thumbnail").map((d) => urls[d.id] && <a key={d.id} className="ready-ep" href={urls[d.id]} download><span className="ready-ep-img"><img src={urls[d.id]} alt="" /></span><span className="ok" style={{ fontSize: 13 }}>Download</span></a>)}</div>
        </section>
      )}

      {dels.length > 0 && (
        <section id="files" className="card files-list">
          <div className="row" style={{ justifyContent: "space-between" }}><h2 style={{ margin: 0 }}>All files</h2><span className="dim mono-s">{dels.length} FILES</span></div>
          {dels.map((d) => (
            <div key={d.id} className="file-row">
              <span className="file-name">{LABEL[d.kind] ?? d.kind}<span className="dim"> · {d.title.replace(/_/g, " ")}</span></span>
              <span className="mono-s dim">{size(d.bytes)}</span>
              {dl(d)}
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
