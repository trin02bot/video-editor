"use client";
import { useState } from "react";
import Icon from "@/components/Icon";
import { supabase } from "@/lib/supabase";
import { uploadResumable } from "@/lib/upload";
import { parseLinks } from "@/lib/status";

type Cam = { id: string; label: string; kind: string };
type FileRow = { id: string; camera_id: string; storage_path: string | null; original_name: string; bytes: number | null; uploaded: boolean; source_url: string | null };
const safe = (s: string) => s.replace(/[^A-Za-z0-9._-]+/g, "_").slice(-80);
const shortName = (f: FileRow) => {
  if (!f.source_url) return f.original_name;
  try { const u = new URL(f.source_url); return `${u.hostname.replace(/^www\./, "")} link`; } catch { return "Link"; }
};

/** The project's footage, editable in place: swap any camera or audio file for a new link or a new upload,
 *  without starting a new project. The camera check runs again afterwards. */
export default function FootageEditor({ org, projectId, cams, files, disabled, onChanged }: {
  org: string; projectId: string; cams: Cam[]; files: FileRow[]; disabled?: boolean; onChanged: () => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [link, setLink] = useState("");
  const [pct, setPct] = useState<number | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const done = async () => {
    await supabase.from("projects").update({ status: "ready" }).eq("id", projectId);
    await supabase.from("jobs").insert({ project_id: projectId, kind: "inspect" });
    setOpen(null); setLink(""); setPct(null); setBusy(false); onChanged();
  };
  const useLink = async (f: FileRow) => {
    const [ok, bad] = parseLinks(link);
    if (!ok.length || bad.length) { setErr("Paste one Google Drive, Dropbox or direct video link."); return; }
    setBusy(true); setErr("");
    const { error } = await supabase.from("files").update({ source_url: ok[0], original_name: ok[0], storage_path: null, bytes: null, uploaded: true }).eq("id", f.id);
    if (error) { setErr(error.message); setBusy(false); return; }
    await done();
  };
  const useFile = async (f: FileRow, cam: Cam, file: File) => {
    setBusy(true); setErr(""); setPct(0);
    const path = `${org}/${projectId}/${cam.label}/${Date.now().toString(36)}_${safe(file.name)}`;   // new name: nothing cached for the old file is reused
    const onLeave = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", onLeave);
    try {
      const { error } = await supabase.from("files").update({ storage_path: path, source_url: null, original_name: file.name, bytes: file.size, uploaded: false }).eq("id", f.id);
      if (error) throw error;
      await uploadResumable("footage", path, file, (p) => setPct(p));
      await supabase.from("files").update({ uploaded: true }).eq("id", f.id);
      await done();
    } catch (e) {
      setErr(`The upload stopped (${e instanceof Error ? e.message : e}). Choose the file again to continue.`); setBusy(false);
    } finally { window.removeEventListener("beforeunload", onLeave); }
  };

  // a new camera angle on an existing episode: only the new footage is lined up; the edit and everything else stay
  const [addLink, setAddLink] = useState(""); const [adding, setAdding] = useState(false);
  const nextLabel = () => "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").find((l) => !cams.some((c) => c.label === l)) ?? `C${cams.length + 1}`;
  const newCam = async () => {
    const { data, error } = await supabase.from("cameras").insert({ project_id: projectId, label: nextLabel(), master_audio: false, kind: "video" }).select().single();
    if (error) throw error; return data as Cam;
  };
  const addByLink = async () => {
    const [ok, bad] = parseLinks(addLink);
    if (!ok.length || bad.length) { setErr("Paste one Google Drive, Dropbox or direct video link."); return; }
    setBusy(true); setErr("");
    try {
      const cam = await newCam();
      const { error } = await supabase.from("files").insert({ camera_id: cam.id, source_url: ok[0], original_name: ok[0], position: 0, uploaded: true });
      if (error) throw error;
      setAddLink(""); setAdding(false); await done();
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); setBusy(false); }
  };
  const addByFile = async (file: File) => {
    setBusy(true); setErr(""); setPct(0);
    const onLeave = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", onLeave);
    try {
      const cam = await newCam();
      const path = `${org}/${projectId}/${cam.label}/${Date.now().toString(36)}_${safe(file.name)}`;
      const { data: fr, error } = await supabase.from("files").insert({ camera_id: cam.id, storage_path: path, original_name: file.name, bytes: file.size, position: 0, uploaded: false }).select().single();
      if (error) throw error;
      await uploadResumable("footage", path, file, (p) => setPct(p));
      await supabase.from("files").update({ uploaded: true }).eq("id", fr.id);
      setAdding(false); await done();
    } catch (e) {
      setErr(`The upload stopped (${e instanceof Error ? e.message : e}). Choose the file again to continue.`); setBusy(false);
    } finally { window.removeEventListener("beforeunload", onLeave); }
  };

  return (
    <div className="card">
      <p className="muted" style={{ marginTop: 0 }}>Swap any video or audio file for a new link or upload. Everything else in this project stays as it is, and the camera check runs again.</p>
      {cams.map((cam) => files.filter((f) => f.camera_id === cam.id).map((f) => (
        <div key={f.id} style={{ padding: "10px 0", borderTop: "1px solid var(--line)" }}>
          <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
            <span>{cam.kind === "audio" ? "Audio" : "Camera"} {cam.label}: <strong>{shortName(f)}</strong>
              {f.source_url ? <span className="dim mono-s" style={{ marginLeft: 6 }}>{f.source_url.slice(0, 48)}…</span> : f.bytes ? <span className="dim" style={{ marginLeft: 6 }}>{(f.bytes / 1e9).toFixed(2)} GB</span> : null}</span>
            <button className="ghost" disabled={disabled || busy} onClick={() => { setOpen(open === f.id ? null : f.id); setErr(""); setLink(""); }}>
              <Icon name="upload" size={16} />Replace</button>
          </div>
          {open === f.id && (
            <div style={{ marginTop: 10, display: "grid", gap: 10 }}>
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <input placeholder="Paste a new Dropbox or Google Drive link" value={link} onChange={(e) => setLink(e.target.value)} style={{ flex: 1, minWidth: 240 }} disabled={busy} />
                <button disabled={busy || !link.trim()} onClick={() => useLink(f)}>Use this link</button>
              </div>
              <div className="row" style={{ gap: 10, alignItems: "center" }}>
                <span className="dim" style={{ fontSize: 13 }}>or</span>
                <label className="btn ghost" style={{ margin: 0 }}>
                  <Icon name="upload" size={16} />{pct != null ? `${pct.toFixed(0)}%` : "Upload a file instead"}
                  <input type="file" hidden disabled={busy} accept={cam.kind === "audio" ? "audio/*" : "video/*,.mov,.mp4,.mxf"}
                    onChange={(e) => { const x = e.target.files?.[0]; if (x) useFile(f, cam, x); }} />
                </label>
              </div>
              {pct != null && <div className="bar"><div style={{ width: `${pct}%` }} /></div>}
              {err && <p style={{ color: "var(--bad)", margin: 0, fontSize: 14 }}>{err}</p>}
            </div>
          )}
        </div>
      )))}
      <div style={{ padding: "12px 0 0", borderTop: "1px solid var(--line)" }}>
        {!adding ? (
          <button className="ghost" disabled={disabled || busy} onClick={() => { setAdding(true); setErr(""); }}>
            <Icon name="plus" size={16} />Add another camera angle</button>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            <p className="dim" style={{ margin: 0, fontSize: 14 }}>Camera {nextLabel()}: it's lined up with the rest by its sound (or by lips and movement if it has none). Your edit stays exactly as it is.</p>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <input placeholder="Paste a Dropbox or Google Drive link" value={addLink} onChange={(e) => setAddLink(e.target.value)} style={{ flex: 1, minWidth: 240 }} disabled={busy} />
              <button disabled={busy || !addLink.trim()} onClick={addByLink}>Add this angle</button>
            </div>
            <div className="row" style={{ gap: 10, alignItems: "center" }}>
              <span className="dim" style={{ fontSize: 13 }}>or</span>
              <label className="btn ghost" style={{ margin: 0 }}>
                <Icon name="upload" size={16} />{pct != null ? `${pct.toFixed(0)}%` : "Upload the file"}
                <input type="file" hidden disabled={busy} accept="video/*,.mov,.mp4,.mxf" onChange={(e) => { const x = e.target.files?.[0]; if (x) addByFile(x); }} />
              </label>
            </div>
            {pct != null && <div className="bar"><div style={{ width: `${pct}%` }} /></div>}
          </div>
        )}
        {err && !open && <p style={{ color: "var(--bad)", margin: "8px 0 0", fontSize: 14 }}>{err}</p>}
      </div>
    </div>
  );
}
