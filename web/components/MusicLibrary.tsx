"use client";
import { useEffect, useRef, useState } from "react";
import { supabase } from "@/lib/supabase";
import Icon from "./Icon";

/** Trailer music: real tracks by mood, stored with the studio's uploads. Trailers use these instead of generated music. */
export const MOODS: { id: string; label: string; use: string; picks: [string, string][] }[] = [
  { id: "trailer", label: "Podcast trailer", use: "Tension that builds, for Diary of a CEO-style trailers.", picks: [
    ["Tension Trailer · AtlasAudio", "https://pixabay.com/music/orchestral-tension-trailer-613532/"],
    ["Cinematic Tension · Sub_Clair", "https://pixabay.com/music/suspense-cinematic-tension-623319/"],
    ["Cinematic Trailer · AtlasAudio", "https://pixabay.com/music/orchestral-cinematic-trailer-635579/"],
    ["Emotional Cinematic · AtlasAudio", "https://pixabay.com/music/orchestral-emotional-cinematic-631194/"],
  ] },
  { id: "emotional", label: "Emotional", use: "Piano for the heartfelt moments and the ending.", picks: [
    ["Ever (Piano Documentary) · leberch", "https://pixabay.com/music/solo-piano-ever-piano-documentary-614345/"],
    ["Emotional Piano · AtlasAudio", "https://pixabay.com/music/modern-classical-emotional-piano-636087/"],
    ["Inspiring Emotional · The_Mountain", "https://pixabay.com/music/modern-classical-inspiring-emotional-590331/"],
    ["Gospel · leberch", "https://pixabay.com/music/religious-theme-gospel-590160/"],
  ] },
  { id: "promo", label: "Network promo", use: "Bright and upbeat, for TV-style promos.", picks: [
    ["Funk Happy · BLESKSOUND", "https://pixabay.com/music/funk-funk-happy-634258/"],
    ["Funk And Soul Music · echoes_of_lumen", "https://pixabay.com/music/funk-funk-and-soul-music-584902/"],
    ["Pop Upbeat · The_Mountain", "https://pixabay.com/music/dance-pop-upbeat-upbeat-pop-576584/"],
    ["Gospel Blues Sunrise · alex-morgan", "https://pixabay.com/music/religious-theme-gospel-blues-sunrise-537485/"],
  ] },
];

type Track = { name: string; path: string; url?: string };

export default function MusicLibrary() {
  const [org, setOrg] = useState<string | null>(null);
  const [tracks, setTracks] = useState<Record<string, Track[]>>({});
  const [busy, setBusy] = useState<string>(""); const [err, setErr] = useState("");
  const input = useRef<Record<string, HTMLInputElement | null>>({});
  async function load(o: string) {
    const all: Record<string, Track[]> = {};
    for (const m of MOODS) {
      const { data } = await supabase.storage.from("footage").list(`${o}/music/${m.id}`, { limit: 50 });
      const files = (data ?? []).filter((f) => f.name && !f.name.startsWith("."));
      const paths = files.map((f) => `${o}/music/${m.id}/${f.name}`);
      const signed = paths.length ? (await supabase.storage.from("footage").createSignedUrls(paths, 3600)).data ?? [] : [];
      all[m.id] = files.map((f, i) => ({ name: f.name.replace(/^\d+_/, "").replace(/\.[^.]+$/, "").replace(/[-_]+/g, " "), path: paths[i], url: signed[i]?.signedUrl ?? undefined }));
    }
    setTracks(all);
  }
  useEffect(() => { supabase.from("members").select("org_id").limit(1).single().then(({ data }) => { if (data) { setOrg(data.org_id); load(data.org_id); } }); }, []);
  async function upload(mood: string, files: FileList | null) {
    if (!org || !files?.length) return; setErr("");
    for (const f of Array.from(files)) {
      if (!/\.(mp3|wav|m4a|aac|flac|ogg)$/i.test(f.name)) { setErr(`${f.name} isn't an audio file.`); continue; }
      if (f.size > 45e6) { setErr(`${f.name} is over 45 MB.`); continue; }
      setBusy(`Uploading ${f.name}…`);
      const safe = `${Date.now()}_${f.name.replace(/[^A-Za-z0-9._-]+/g, "-")}`;
      const { error } = await supabase.storage.from("footage").upload(`${org}/music/${mood}/${safe}`, f, { contentType: f.type || "audio/mpeg" });
      if (error) setErr(`${f.name} didn't upload. Try again.`);
    }
    setBusy(""); load(org);
  }
  async function remove(t: Track) { if (!org) return; await supabase.storage.from("footage").remove([t.path]); load(org); }
  return (
    <div className="card" id="music">
      <p className="muted" style={{ marginTop: 0 }}>Trailers use these songs instead of generated music. Upload a few per mood; each trailer picks one that fits.
        The suggestions are free on Pixabay (open one, press Download, then upload it here). Keep the license Pixabay offers: if YouTube ever flags the music, that license clears it.</p>
      {MOODS.map((m) => (
        <div key={m.id} className="music-mood">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
            <div><strong>{m.label}</strong> <span className="dim" style={{ fontSize: 13 }}>· {m.use}</span></div>
            <button className="ghost" disabled={!!busy} onClick={() => input.current[m.id]?.click()}><Icon name="upload" size={16} />Upload songs</button>
            <input ref={(el) => { input.current[m.id] = el; }} type="file" accept="audio/*" multiple hidden onChange={(e) => { upload(m.id, e.target.files); e.target.value = ""; }} />
          </div>
          {(tracks[m.id] ?? []).map((t) => (
            <div key={t.path} className="row music-track">
              <span>{t.name}</span>
              {t.url && <audio controls preload="none" src={t.url} />}
              <button className="quiet" aria-label={`Remove ${t.name}`} onClick={() => remove(t)}><Icon name="trash" size={15} /></button>
            </div>
          ))}
          {!(tracks[m.id] ?? []).length && (
            <div className="dim" style={{ fontSize: 13, marginTop: 6 }}>Suggestions: {m.picks.map(([n, u], i) => <span key={u}>{i ? " · " : ""}<a href={u} target="_blank" rel="noreferrer">{n}</a></span>)}</div>
          )}
        </div>
      ))}
      {busy && <p className="muted">{busy}</p>}
      {err && <p className="bad">{err}</p>}
    </div>
  );
}
