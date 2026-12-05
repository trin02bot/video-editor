"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Logo from "@/components/Logo";
import Icon from "@/components/Icon";
import { APP_NAME, POWERED_BY, SUPPORT_EMAIL } from "@/lib/brand";
import { price, type Plan } from "@/lib/account";

type Show = { headline: string; name: string; before: string[]; episode: string | null; clips: string[]; thumb: string | null };

const FEATURES: [string, string][] = [
  ["Multicam, cut by who's talking", "Every camera synced to your best mic; the edit follows the conversation and never cuts mid-word."],
  ["Broadcast-clean sound", "Room noise pulled down between words, voices leveled, loudness ready for YouTube and podcasts."],
  ["Clips that travel", "Vertical clips framed on the speaker, captions in six styles, and a viral score with the reason each should hit."],
  ["Trailer, thumbnails, YouTube text", "A trailer, thumbnail options with your guest cut out, a title, description and chapters."],
  ["Edit like CapCut, by text like Descript", "Drag to trim, place name tags anywhere, pick the camera, remove every “um” in one click."],
  ["Review, publish, learn", "Send clients a review link, post or schedule to YouTube, Instagram, TikTok and Facebook, and see what lands."],
];

/** Public landing page: what it does, real before/after, plans. */
export default function Welcome() {
  const [show, setShow] = useState<Show | null>(null); const [urls, setUrls] = useState<Record<string, string>>({});
  const [plans, setPlans] = useState<Plan[]>([]);
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => { if (data.user) location.href = "/"; });
    supabase.from("plans").select("*").eq("public", true).order("sort").then(({ data }) => setPlans((data ?? []) as Plan[]));
    supabase.rpc("showcase_files").then(async ({ data }) => {
      const s = data as Show | null; if (!s) return; setShow(s);
      const paths = [...s.before, ...s.clips, s.episode, s.thumb].filter(Boolean) as string[];
      const { data: signed } = await supabase.storage.from("deliverables").createSignedUrls(paths, 6 * 3600);
      setUrls(Object.fromEntries((signed ?? []).map((x, i) => [paths[i], x.signedUrl ?? ""])));
    });
  }, []);
  const ask = `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} invite`)}&body=${encodeURIComponent("Hi! I'd like to try " + APP_NAME + " for my show.\n\nShow name:\nCameras per episode:\n")}`;
  return (
    <div className="land">
      <header className="land-top"><Logo size={30} /><span className="spacer" /><a href="/login">Sign in</a><a className="btn" href={ask}>Get an invite</a></header>

      <section className="land-hero">
        <div className="eyebrow">AI multicam editor for podcasts &amp; talk shows</div>
        <h1>Upload your cameras.<br /><em>Get the whole show back.</em></h1>
        <p className="muted">{APP_NAME} syncs every camera and mic, cuts to whoever is talking, cleans the sound and delivers the full episode, a trailer, vertical clips with captions, thumbnails and YouTube text. Then you tweak anything in a simple editor and post it.</p>
        <div className="row" style={{ gap: 12, justifyContent: "center", flexWrap: "wrap" }}>
          <a className="btn" href={ask}><Icon name="spark" size={18} />Start a free trial</a>
          <a className="btn ghost" href="#before-after">See a real episode</a>
        </div>
      </section>

      <section className="land-steps">
        {[["1", "Upload", "Drop in every camera and audio file, or paste a Drive/Dropbox link."], ["2", "Match faces", "Tap who's who once. That's the only setup."], ["3", "Get the show", "Episode, clips, trailer, captions and thumbnails, usually within the hour."]].map(([n, t, d]) => (
          <div key={n} className="card"><span className="num">{n}</span><strong>{t}</strong><p className="muted">{d}</p></div>
        ))}
      </section>

      {show && (
        <section id="before-after" className="land-ba">
          <h2>Before &amp; <em>after.</em></h2>
          <p className="muted">{show.headline || `A real episode: ${show.name}.`}</p>
          <div className="ba">
            <div>
              <div className="eyebrow">Before: raw camera angles</div>
              <div className="ba-before">{show.before.map((b) => urls[b] ? <img key={b} src={urls[b]} alt="Raw camera angle" /> : <div key={b} className="ph" />)}</div>
            </div>
            <div>
              <div className="eyebrow">After: the finished episode</div>
              {show.episode && urls[show.episode] ? <video controls playsInline preload="metadata" src={`${urls[show.episode]}#t=30`} /> : <div className="ph" style={{ aspectRatio: "16/9" }} />}
            </div>
          </div>
          {show.clips.length > 0 && (<>
            <div className="eyebrow" style={{ marginTop: 26 }}>…plus clips, ready to post</div>
            <div className="ba-clips">{show.clips.map((c) => urls[c] ? <video key={c} controls playsInline preload="metadata" src={`${urls[c]}#t=0.5`} /> : <div key={c} className="ph" />)}
              {show.thumb && urls[show.thumb] && <img src={urls[show.thumb]} alt="Generated YouTube thumbnail" className="ba-thumb" />}</div>
          </>)}
        </section>
      )}

      <section className="land-feat">
        {FEATURES.map(([t, d]) => <div key={t} className="card"><strong>{t}</strong><p className="muted">{d}</p></div>)}
      </section>

      {plans.length > 0 && (
        <section className="land-plans">
          <h2>Plans</h2>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))" }}>
            {plans.map((p) => (
              <div key={p.id} className="card" style={{ margin: 0 }}>
                <strong>{p.name}</strong>
                <div style={{ fontSize: 26, margin: "6px 0" }}>{price(p)}</div>
                <div className="muted" style={{ fontSize: 14 }}>{p.episodes_per_month == null ? "Unlimited episodes" : `${p.episodes_per_month} episode${p.episodes_per_month === 1 ? "" : "s"} a month`}</div>
                <div className="dim" style={{ fontSize: 13 }}>{p.seats == null ? "Unlimited seats" : `${p.seats} seat${p.seats === 1 ? "" : "s"}`}{p.white_label ? " · your own brand" : ""}{p.watermark ? " · watermarked" : ""}</div>
                {p.blurb && <p className="muted" style={{ fontSize: 13 }}>{p.blurb}</p>}
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="land-cta"><h2>Your next episode, <em>edited tonight.</em></h2><a className="btn" href={ask}>Get an invite</a></section>
      <footer className="footer"><div className="powered"><span>Powered by <b>{POWERED_BY}</b></span></div></footer>
    </div>
  );
}
