"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import { DEFAULT_MAKE, makeSummary, outputsFor, parseMake, type MakeId } from "@/lib/make";
import { APP_NAME } from "@/lib/brand";
import { supabase } from "@/lib/supabase";
import { uploadResumable } from "@/lib/upload";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import { parseLinks } from "@/lib/status";
import type { BrandKit } from "@/lib/types";

type P = { name: string; role: "host" | "guest" };
/** A camera (video) or an audio-only recording; its media comes from uploads or shared links. */
type Src = { label: string; mode: "upload" | "link"; files: File[]; links: string };
type C = Src & { master: boolean };
type A = Src & { mic: string };            // "mix" or a person's index
const slug = (s: string) => s.toLowerCase().split(/\s+/)[0].replace(/[^a-z0-9]/g, "") || "p";
const safe = (n: string) => n.replace(/[^A-Za-z0-9._-]/g, "_");
const newSrc = (label: string): Src => ({ label, mode: "upload", files: [], links: "" });

function SourcePicker<T extends Src>({ s, onChange, audio, progress, over, setOver }: {
  s: T; onChange: (s: T) => void; audio?: boolean; progress: Record<string, number>; over: string | null; setOver: (v: string | null) => void;
}) {
  const [, bad] = parseLinks(s.links);
  return (
    <>
      <div role="tablist" aria-label="Footage source" className="row" style={{ gap: 6, marginBottom: 12 }}>
        {(["upload", "link"] as const).map((m) => (
          <button key={m} role="tab" aria-selected={s.mode === m} className={s.mode === m ? "" : "ghost"}
            style={{ minHeight: 36, padding: "6px 14px", fontSize: 13 }} onClick={() => onChange({ ...s, mode: m })}>
            <Icon name={m === "upload" ? "upload" : "link"} size={15} />{m === "upload" ? "Upload files" : "Drive / Dropbox link"}
          </button>
        ))}
      </div>
      {s.mode === "upload" ? (
        <>
          <div className={`drop${over === s.label ? " over" : ""}`}
            onDragEnter={() => setOver(s.label)} onDragLeave={() => setOver(null)} onDrop={() => setOver(null)}>
            <Icon name="upload" size={26} />
            <span><strong style={{ color: "var(--text)" }}>Drop {audio ? "audio" : "video"} files</strong> or click to browse</span>
            <span className="dim" style={{ fontSize: 12 }}>{audio ? "WAV · MP3 · M4A · AIFF · FLAC" : "MP4 · MOV · MXF · 4K welcome"}</span>
            <input type="file" multiple accept={audio ? "audio/*,.wav,.bwf,.aif,.aiff,.flac" : "video/*,.mov,.mp4,.mxf"} aria-label={`${s.label} files`}
              onChange={(e) => onChange({ ...s, files: Array.from(e.target.files ?? []) })} />
          </div>
          {s.files.map((file) => {
            const key = Object.keys(progress).find((k) => k.includes(`/${s.label}/`) && k.endsWith(`_${safe(file.name)}`));
            const pc = key ? progress[key] : 0;
            return <div key={file.name} style={{ marginTop: 12 }}>
              <div className="row" style={{ justifyContent: "space-between", fontSize: 13 }}>
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: "70%" }}>{file.name}</span>
                <span className="mono muted">{key ? `${pc.toFixed(0)}%` : `${(file.size / 1e9).toFixed(2)} GB`}</span>
              </div>
              <div className="bar" style={{ marginTop: 6 }}><div style={{ width: `${pc}%` }} /></div>
            </div>;
          })}
        </>
      ) : (
        <>
          <label htmlFor={`links-${s.label}`} style={{ marginTop: 0 }}>Shared links, one per line: a file or a whole folder</label>
          <textarea id={`links-${s.label}`} rows={3} value={s.links} onChange={(e) => onChange({ ...s, links: e.target.value })}
            placeholder={"https://drive.google.com/drive/folders/…\nhttps://www.dropbox.com/scl/fo/…"} style={{ fontFamily: "var(--f-mono)", fontSize: 13, resize: "vertical" }} />
          {bad.length > 0
            ? <p className="bad" style={{ fontSize: 13, margin: "8px 0 0" }}>Only Google Drive and Dropbox links work here: {bad[0]}</p>
            : <p className="dim" style={{ fontSize: 12, margin: "8px 0 0" }}>Set sharing to “Anyone with the link”. Link this {audio ? "recording" : "camera"}’s own file, or a folder holding only its files (used in name order: C0001, C0002…). {APP_NAME} downloads them directly, with no upload wait.</p>}
        </>
      )}
    </>
  );
}

export default function NewProject() {
  const uid = useAuth();
  const [kits, setKits] = useState<BrandKit[]>([]);
  const [org, setOrg] = useState<string>("");
  const [f, setF] = useState({ name: "", episode_label: "", guest_line: "", guest_subline: "", kit: "", show_name: "", show_subtitle: "", accent: "#2F8BFF" });
  const [people, setPeople] = useState<P[]>([{ name: "Host", role: "host" }, { name: "", role: "guest" }]);
  const [cams, setCams] = useState<C[]>([{ ...newSrc("A"), master: true }, { ...newSrc("B"), master: false }]);
  const [audio, setAudio] = useState<A[]>([]);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [over, setOver] = useState<string | null>(null);
  const [created, setCreated] = useState<string | null>(null);
  const [make, setMake] = useState<MakeId[]>(DEFAULT_MAKE);           // chosen on /upload: what to make from this footage
  const [then, setThen] = useState("");
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const m = parseMake(q.get("make")); if (m) setMake(m.filter((x) => x !== "reels"));
    setThen(q.get("then") ?? "");
  }, []);

  // closing the tab mid-upload stops it: warn first
  useEffect(() => {
    if (!busy) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [busy]);

  useEffect(() => {
    if (!uid) return;
    supabase.from("members").select("org_id").eq("user_id", uid).limit(1).single().then(({ data }) => data && setOrg(data.org_id));
    supabase.from("brand_kits").select("*").then(({ data }) => {
      setKits(data ?? []);
      const k = new URLSearchParams(location.search).get("kit");          // "New episode" on a show's row
      if (k && (data ?? []).some((x) => x.id === k)) setF((f) => ({ ...f, kit: k }));
    });
  }, [uid]);

  async function addSource(projectId: string, camId: string, s: Src) {
    if (s.mode === "link") {
      const [links] = parseLinks(s.links);
      const { error } = await supabase.from("files").insert(links.map((url, i) => ({ camera_id: camId, source_url: url, original_name: url, position: i, uploaded: true })));
      if (error) throw error;
      return;
    }
    for (const [i, file] of s.files.entries()) {
      const path = `${org}/${projectId}/${s.label}/${i}_${safe(file.name)}`;
      const { data: fr, error: fe } = await supabase.from("files").insert({ camera_id: camId, storage_path: path, original_name: file.name, bytes: file.size, position: i }).select().single();
      if (fe) throw fe;
      await uploadResumable("footage", path, file, (pct) => setProgress((p) => ({ ...p, [path]: pct })));
      await supabase.from("files").update({ uploaded: true }).eq("id", fr.id);
    }
  }

  async function create() {
    setBusy(true); setErr(""); let pid: string | null = null;
    try {
      let kitId = f.kit;
      if (!kitId) {
        const { data, error } = await supabase.from("brand_kits").insert({ org_id: org, show_name: f.show_name || f.name, show_subtitle: f.show_subtitle, accent: f.accent }).select().single();
        if (error) throw error; kitId = data.id;
      }
      // the show's house style: the last episode's look, name tags, trailer and angle choices carry over
      const { data: last } = await supabase.from("projects").select("outputs, angles").eq("brand_kit_id", kitId)
        .or("kind.is.null,kind.neq.reel").order("created_at", { ascending: false }).limit(1).maybeSingle();
      const prev = (last?.outputs ?? {}) as Record<string, unknown>;
      const CARRY = ["look", "look_strength", "lower_thirds", "trailer_music", "trailer_styles", "resolution"];
      const house = Object.fromEntries(CARRY.filter((k) => prev[k] !== undefined).map((k) => [k, prev[k]]));
      const wideOnly = Array.isArray(last?.angles) && last.angles.length > 0 && (last.angles as string[]).every((a) => a.endsWith(":wide"));
      const { data: proj, error } = await supabase.from("projects").insert({
        org_id: org, brand_kit_id: kitId, name: f.name, episode_label: f.episode_label, guest_line: f.guest_line,
        guest_subline: f.guest_subline, status: "uploading", created_by: uid, outputs: { ...outputsFor(make), ...house },
        ...(wideOnly ? { angles: cams.map((c) => `${c.label}:wide`) } : {}),
      }).select().single();
      if (error) throw error;
      setCreated(proj.id); pid = proj.id;
      const used = new Set<string>(); const slugOf: Record<number, string> = {};
      const rows = people.map((p, i) => ({ p, i })).filter(({ p }) => p.name.trim()).map(({ p, i }) => {
        let s = slug(p.name); while (used.has(s)) s += "2"; used.add(s); slugOf[i] = s;
        return { project_id: proj.id, slug: s, name: p.name.trim(), role: p.role };
      });
      const { error: pe } = await supabase.from("people").insert(rows); if (pe) throw pe;
      for (const c of cams) {
        const { data: cam, error: ce } = await supabase.from("cameras").insert({ project_id: proj.id, label: c.label, master_audio: c.master, kind: "video" }).select().single();
        if (ce) throw ce;
        await addSource(proj.id, cam.id, c);
      }
      for (const a of audio) {
        const { data: cam, error: ce } = await supabase.from("cameras").insert({
          project_id: proj.id, label: a.label, master_audio: false, kind: "audio", mic_for: a.mic === "mix" ? "mix" : slugOf[+a.mic] ?? "mix",
        }).select().single();
        if (ce) throw ce;
        await addSource(proj.id, cam.id, a);
      }
      await supabase.from("projects").update({ status: "ready" }).eq("id", proj.id);
      // first job: fetch any linked footage and detect faces so the people can be mapped to each camera
      await supabase.from("jobs").insert({ project_id: proj.id, kind: "inspect" });
      location.href = here(`/projects/${proj.id}${then === "reels" ? "?then=reels" : ""}`);
    } catch (e: unknown) {
      setBusy(false);
      const m = e instanceof Error ? e.message : String(e);
      // the project exists: send them to it, where the unfinished files can be resumed
      setErr(pid ? `The upload stopped (${m}). Your project is saved: open it to resume the files that didn't finish.` : m);
      if (pid) setCreated(pid);
    }
  }

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const has = (s: Src) => s.mode === "upload" ? s.files.length > 0 : parseLinks(s.links)[0].length > 0 && parseLinks(s.links)[1].length === 0;
  const allLinks = [...cams, ...audio].filter((c) => c.mode === "link").flatMap((c) => parseLinks(c.links)[0]);
  const dupLink = allLinks.find((l, i) => allLinks.indexOf(l) !== i);
  // what's still needed, in plain words
  const missing: string[] = [];
  if (!f.name.trim()) missing.push("an episode name");
  if (!f.kit && !(f.show_name.trim() || f.name.trim())) missing.push("a show name");
  if (!people.some((p) => p.role === "host" && p.name.trim())) missing.push("a host (in People on camera)");
  if (people.filter((p) => p.name.trim()).length < 1) missing.push("at least one person on camera");
  if (cams.filter((c) => c.master).length !== 1) missing.push("which camera has the main sound");
  for (const c of cams) if (!has(c)) missing.push(c.mode === "link" && c.links.trim() ? `a working link for Camera ${c.label}` : `footage for Camera ${c.label}`);
  audio.forEach((a, i) => { if (!has(a)) missing.push(`a file or link for Audio ${i + 1} (or remove it)`); });
  const ready = missing.length === 0 && !dupLink;
  const total = [...cams, ...audio].reduce((n, c) => n + (c.mode === "upload" ? c.files.reduce((m, x) => m + x.size, 0) : 0), 0);
  const linked = [...cams, ...audio].filter((c) => c.mode === "link" && has(c)).length;
  const named = people.map((p, i) => ({ p, i })).filter(({ p }) => p.name.trim());
  return (
    <>
      <div className="eyebrow">New project</div>
      <h1>Upload your <em>show.</em></h1>
      <p className="muted" style={{ marginTop: 0 }}>Add every camera angle and any separate audio. Upload files, or paste Google Drive / Dropbox links. {APP_NAME} syncs the cameras and sound, then makes what you picked.</p>
      <div className="make-sum" aria-label="What you're making">
        <span className="dim" style={{ fontSize: 13 }}>Making:</span>
        {makeSummary(make).map((n) => <span key={n} className="chip">{n}</span>)}
        {then === "reels" && <span className="chip">Edited phone reels (next)</span>}
        <a href={here(`/upload?make=${[...make, ...(then === "reels" ? ["reels"] : [])].join(",")}${f.kit ? `&kit=${f.kit}` : ""}`)} style={{ fontSize: 13, marginLeft: 4 }}>Change</a>
      </div>

      <h2><span className="step">01</span>Episode <em>details.</em></h2>
      <div className="card">
        <label htmlFor="ep-name">Episode name</label>
        <input id="ep-name" value={f.name} onChange={set("name")} placeholder="Episode 4 – Jane & John Doe" />
        <div className="grid">
          <div><label htmlFor="ep-label">Episode number / label</label><input id="ep-label" value={f.episode_label} onChange={set("episode_label")} placeholder="Episode 4" /></div>
          <div><label htmlFor="ep-guest">Guest line (title card)</label><input id="ep-guest" value={f.guest_line} onChange={set("guest_line")} placeholder="Jane & John Doe" /></div>
          <div><label htmlFor="ep-sub">Guest subline</label><input id="ep-sub" value={f.guest_subline} onChange={set("guest_subline")} placeholder="Parents of …" /></div>
        </div>
      </div>

      <h2><span className="step">02</span>Brand <em>kit.</em></h2>
      <div className="card">
        <label htmlFor="kit">Show branding</label>
        <select id="kit" value={f.kit} onChange={set("kit")}>
          <option value="">Create a new brand kit…</option>
          {kits.map((k) => <option key={k.id} value={k.id}>{k.show_name}</option>)}
        </select>
        {!f.kit && <div className="grid">
          <div><label htmlFor="show">Show name</label><input id="show" value={f.show_name} onChange={set("show_name")} placeholder="The True Village" /></div>
          <div><label htmlFor="showsub">Show subtitle</label><input id="showsub" value={f.show_subtitle} onChange={set("show_subtitle")} placeholder="of Pro Athletes" /></div>
          <div><label htmlFor="accent">Accent color</label>
            <div className="row" style={{ gap: 10 }}>
              <input id="accent" type="color" value={f.accent} onChange={set("accent")} style={{ width: 56, height: 44, padding: 4 }} />
              <span className="mono muted">{f.accent.toUpperCase()}</span>
            </div>
          </div>
        </div>}
      </div>

      <h2><span className="step">03</span>People on <em>camera.</em></h2>
      <div className="card">
        {people.map((p, i) => (
          <div className="row" key={i} style={{ marginBottom: 10 }}>
            <input aria-label={`Person ${i + 1} name`} style={{ flex: "2 1 200px", width: "auto" }} value={p.name} placeholder="Name" onChange={(e) => setPeople(people.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />
            <select aria-label={`Person ${i + 1} role`} style={{ flex: "1 1 120px", width: "auto" }} value={p.role} onChange={(e) => setPeople(people.map((x, j) => j === i ? { ...x, role: e.target.value as P["role"] } : x))}>
              <option value="host">Host</option><option value="guest">Guest</option>
            </select>
            <button className="ghost" onClick={() => setPeople(people.filter((_, j) => j !== i))}>Remove</button>
          </div>
        ))}
        <button className="ghost" onClick={() => setPeople([...people, { name: "", role: "guest" }])}><Icon name="plus" size={16} />Add person</button>
      </div>

      <h2><span className="step">04</span>Camera <em>angles.</em></h2>
      <p className="muted" style={{ marginTop: -4 }}>Pick the camera that recorded the main sound (it keeps everything in sync). If a camera split a long recording into several files, add them all, in order. Uploads up to 500 GB per file.</p>
      <div className="row" style={{ gap: 8, margin: "0 0 12px", flexWrap: "wrap" }}>
        <span className="dim" style={{ fontSize: 14 }}>How many angles?</span>
        <button type="button" className={cams.length === 1 ? "" : "ghost"} style={{ padding: "6px 14px", fontSize: 13 }}
          onClick={() => setCams([{ ...(cams.find((c) => c.master) ?? cams[0]), master: true }])}>One camera</button>
        <button type="button" className={cams.length > 1 ? "" : "ghost"} style={{ padding: "6px 14px", fontSize: 13 }}
          onClick={() => { if (cams.length === 1) { const next = cams[0].label === "A" ? "B" : "A"; setCams([...cams, { ...newSrc(next), master: false }]); } }}>Two or more</button>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {cams.map((c, i) => (
          <div className="card" key={c.label} style={{ margin: 0 }}>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <strong className="row" style={{ gap: 8 }}><Icon name="camera" />Camera {c.label}</strong>
              <div className="row" style={{ gap: 6 }}>
                <label className="row" style={{ margin: 0, gap: 8, color: c.master ? "#7DB8FF" : "var(--muted)" }}>
                  <input type="radio" name="master" checked={c.master} onChange={() => setCams(cams.map((x, j) => ({ ...x, master: j === i })))} />
                  <Icon name="mic" size={16} />Main sound
                </label>
                {cams.length > 1 && !c.master && <button className="quiet" aria-label={`Remove camera ${c.label}`} onClick={() => setCams(cams.filter((_, j) => j !== i))}><Icon name="trash" size={16} /></button>}
              </div>
            </div>
            <SourcePicker s={c} onChange={(n) => setCams(cams.map((x, j) => j === i ? n : x))} progress={progress} over={over} setOver={setOver} />
          </div>
        ))}
      </div>
      <button className="ghost" style={{ marginTop: 14 }} onClick={() => {
        const next = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").find((l) => !cams.some((c) => c.label === l)) ?? `C${cams.length + 1}`;
        setCams([...cams, { ...newSrc(next), master: false }]);
      }}><Icon name="plus" size={16} />Add camera angle</button>

      <h2><span className="step">05</span>Audio <em>recordings.</em> <span className="dim" style={{ fontSize: 14, fontFamily: "var(--f-ui)", fontWeight: 400 }}>Optional</span></h2>
      <p className="muted" style={{ marginTop: -4 }}>Recorded sound separately on a recorder, mixer or lav mics? Add each recording and say whose mic it is. {APP_NAME} syncs it to the cameras by sound and uses it instead of the camera mics.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(340px, 1fr))" }}>
        {audio.map((a, i) => (
          <div className="card" key={a.label} style={{ margin: 0 }}>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
              <strong className="row" style={{ gap: 8 }}><Icon name="mic" />Audio {i + 1}</strong>
              <button className="quiet" aria-label={`Remove audio ${i + 1}`} onClick={() => setAudio(audio.filter((_, j) => j !== i))}><Icon name="trash" size={16} /></button>
            </div>
            <label htmlFor={`mic-${a.label}`}>Whose mic is this?</label>
            <select id={`mic-${a.label}`} value={a.mic} onChange={(e) => setAudio(audio.map((x, j) => j === i ? { ...x, mic: e.target.value } : x))} style={{ marginBottom: 14 }}>
              <option value="mix">Everyone: full mix / room recording</option>
              {named.map(({ p, i: pi }) => <option key={pi} value={String(pi)}>{p.name}’s mic</option>)}
            </select>
            <SourcePicker s={a} audio onChange={(n) => setAudio(audio.map((x, j) => j === i ? n : x))} progress={progress} over={over} setOver={setOver} />
          </div>
        ))}
      </div>
      <button className="ghost" style={{ marginTop: 14 }} onClick={() => {
        let k = audio.length + 1; while (audio.some((a) => a.label === `R${k}`)) k++;
        setAudio([...audio, { ...newSrc(`R${k}`), mic: "mix" }]);
      }}><Icon name="plus" size={16} />Add audio recording</button>

      <div className="card row" style={{ marginTop: 28, justifyContent: "space-between" }}>
        <span className="muted">
          {total || linked
            ? <>{total > 0 && <>Upload <span className="mono" style={{ color: "var(--text)" }}>{(total / 1e9).toFixed(2)} GB</span></>}{total > 0 && linked > 0 && " · "}{linked > 0 && <><span style={{ color: "var(--text)" }}>{linked}</span> linked source{linked > 1 ? "s" : ""} (fetched by {APP_NAME})</>}</>
            : missing.length ? <>Still needed: {missing.join(", ")}.</> : "Ready."}
          {(total || linked) && missing.length > 0 ? <><br /><span className="bad" style={{ fontSize: 13 }}>Still needed: {missing.join(", ")}.</span></> : null}
        </span>
        <div className="row">
          {err && <span className="bad" role="alert">{err} {created && <a href={here(`/projects/${created}`)}>Open the project</a>}</span>}
          {dupLink && <span className="bad" role="alert">The same link is pasted for two sources. Each camera and recording needs the link to its own file or folder.</span>}
          <button disabled={!ready || busy} onClick={create}><Icon name="upload" size={16} />{busy ? (total ? "Uploading… keep this tab open" : "Creating…") : "Create project"}</button>
        </div>
      </div>
    </>
  );
}
