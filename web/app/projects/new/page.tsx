"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { uploadResumable } from "@/lib/upload";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import type { BrandKit } from "@/lib/types";

type P = { name: string; role: "host" | "guest" };
type C = { label: string; master: boolean; files: File[] };
const slug = (s: string) => s.toLowerCase().split(/\s+/)[0].replace(/[^a-z0-9]/g, "") || "p";

export default function NewProject() {
  const uid = useAuth();
  const [kits, setKits] = useState<BrandKit[]>([]);
  const [org, setOrg] = useState<string>("");
  const [f, setF] = useState({ name: "", episode_label: "", guest_line: "", guest_subline: "", kit: "", show_name: "", show_subtitle: "", accent: "#6EC1FF" });
  const [people, setPeople] = useState<P[]>([{ name: "Host", role: "host" }, { name: "", role: "guest" }]);
  const [cams, setCams] = useState<C[]>([{ label: "A", master: true, files: [] }, { label: "B", master: false, files: [] }]);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [over, setOver] = useState<string | null>(null);

  useEffect(() => {
    if (!uid) return;
    supabase.from("members").select("org_id").eq("user_id", uid).limit(1).single().then(({ data }) => data && setOrg(data.org_id));
    supabase.from("brand_kits").select("*").then(({ data }) => setKits(data ?? []));
  }, [uid]);

  async function create() {
    setBusy(true); setErr("");
    try {
      let kitId = f.kit;
      if (!kitId) {
        const { data, error } = await supabase.from("brand_kits").insert({ org_id: org, show_name: f.show_name || f.name, show_subtitle: f.show_subtitle, accent: f.accent }).select().single();
        if (error) throw error; kitId = data.id;
      }
      const { data: proj, error } = await supabase.from("projects").insert({
        org_id: org, brand_kit_id: kitId, name: f.name, episode_label: f.episode_label, guest_line: f.guest_line,
        guest_subline: f.guest_subline, status: "uploading", created_by: uid,
      }).select().single();
      if (error) throw error;
      const used = new Set<string>();
      const rows = people.filter((p) => p.name.trim()).map((p) => {
        let s = slug(p.name); while (used.has(s)) s += "2"; used.add(s);
        return { project_id: proj.id, slug: s, name: p.name.trim(), role: p.role };
      });
      const { error: pe } = await supabase.from("people").insert(rows); if (pe) throw pe;
      for (const c of cams) {
        const { data: cam, error: ce } = await supabase.from("cameras").insert({ project_id: proj.id, label: c.label, master_audio: c.master }).select().single();
        if (ce) throw ce;
        for (const [i, file] of c.files.entries()) {
          const path = `${org}/${proj.id}/${c.label}/${i}_${file.name.replace(/[^A-Za-z0-9._-]/g, "_")}`;
          const { data: fr, error: fe } = await supabase.from("files").insert({ camera_id: cam.id, storage_path: path, original_name: file.name, bytes: file.size, position: i }).select().single();
          if (fe) throw fe;
          await uploadResumable("footage", path, file, (pct) => setProgress((p) => ({ ...p, [path]: pct })));
          await supabase.from("files").update({ uploaded: true }).eq("id", fr.id);
        }
      }
      await supabase.from("projects").update({ status: "ready" }).eq("id", proj.id);
      // first job: detect faces so the people can be mapped to each camera
      await supabase.from("jobs").insert({ project_id: proj.id, kind: "inspect" });
      location.href = `/projects/${proj.id}`;
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : String(e)); setBusy(false);
    }
  }

  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const ready = f.name && cams.every((c) => c.files.length) && cams.filter((c) => c.master).length === 1 && people.some((p) => p.role === "host");
  const total = cams.reduce((n, c) => n + c.files.reduce((m, x) => m + x.size, 0), 0);
  return (
    <>
      <div className="eyebrow">New project</div>
      <h1>Upload your <em>show.</em></h1>
      <p className="muted" style={{ marginTop: 0 }}>Add every camera angle. ShowRunner AI syncs the cameras and sound, cuts the episode, and builds your trailer, clips and captions.</p>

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
      <p className="muted" style={{ marginTop: -4 }}>Pick the camera that recorded the main audio. If a camera split a long recording into several files, drop them all in, in order. Files up to 500 GB each.</p>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))" }}>
        {cams.map((c, i) => (
          <div className="card" key={c.label} style={{ margin: 0 }}>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <strong className="row" style={{ gap: 8 }}><Icon name="camera" />Camera {c.label}</strong>
              <label className="row" style={{ margin: 0, gap: 8, color: c.master ? "#7DB8FF" : "var(--muted)" }}>
                <input type="radio" name="master" checked={c.master} onChange={() => setCams(cams.map((x, j) => ({ ...x, master: j === i })))} />
                <Icon name="mic" size={16} />Main audio
              </label>
            </div>
            <div className={`drop${over === c.label ? " over" : ""}`}
              onDragEnter={() => setOver(c.label)} onDragLeave={() => setOver(null)} onDrop={() => setOver(null)}>
              <Icon name="upload" size={26} />
              <span><strong style={{ color: "var(--text)" }}>Drop video files</strong> or click to browse</span>
              <span className="dim" style={{ fontSize: 12 }}>MP4 · MOV · 4K welcome</span>
              <input type="file" multiple accept="video/*,.mov,.mp4" aria-label={`Camera ${c.label} files`}
                onChange={(e) => setCams(cams.map((x, j) => j === i ? { ...x, files: Array.from(e.target.files ?? []) } : x))} />
            </div>
            {c.files.map((file) => {
              const key = Object.keys(progress).find((k) => k.endsWith(file.name.replace(/[^A-Za-z0-9._-]/g, "_")));
              const pc = key ? progress[key] : 0;
              return <div key={file.name} style={{ marginTop: 12 }}>
                <div className="row" style={{ justifyContent: "space-between", fontSize: 13 }}>
                  <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: "70%" }}>{file.name}</span>
                  <span className="mono muted">{key ? `${pc.toFixed(0)}%` : `${(file.size / 1e9).toFixed(2)} GB`}</span>
                </div>
                <div className="bar" style={{ marginTop: 6 }}><div style={{ width: `${pc}%` }} /></div>
              </div>;
            })}
          </div>
        ))}
      </div>
      <button className="ghost" style={{ marginTop: 14 }} onClick={() => setCams([...cams, { label: String.fromCharCode(65 + cams.length), master: false, files: [] }])}><Icon name="plus" size={16} />Add camera angle</button>

      <div className="card row" style={{ marginTop: 28, justifyContent: "space-between" }}>
        <span className="muted">{total ? <>Ready to upload <span className="mono" style={{ color: "var(--text)" }}>{(total / 1e9).toFixed(2)} GB</span></> : "Add your camera files to continue."}</span>
        <div className="row">
          {err && <span className="bad" role="alert">{err}</span>}
          <button disabled={!ready || busy} onClick={create}><Icon name="upload" size={16} />{busy ? "Uploading… keep this tab open" : "Create & upload"}</button>
        </div>
      </div>
    </>
  );
}
