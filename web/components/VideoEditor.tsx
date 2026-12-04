"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "@/components/Icon";
import type { Person, Removal } from "@/lib/types";

export type Tag = { start: number; dur: number; who: string; name: string; title: string };

type Keep = [number, number][];

const fmt = (t: number) => {
  t = Math.max(0, t); const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${s.toFixed(1).padStart(4, "0")}`;
};

/** Finished-video time -> recording (master) time, through the kept ranges of that edit. */
function toMaster(t: number, keep: Keep, fps: number) {
  let cum = 0;
  for (const [a, b] of keep) {
    const d = (b - a) / fps;
    if (t <= cum + d) return a / fps + (t - cum);
    cum += d;
  }
  const [, b] = keep[keep.length - 1]; return b / fps;
}
/** Recording time -> finished-video time (null when that moment isn't in this edit). */
function toFinal(m: number, keep: Keep, fps: number) {
  let cum = 0;
  for (const [a, b] of keep) {
    if (m >= a / fps && m <= b / fps) return cum + (m - a / fps);
    cum += (b - a) / fps;
  }
  return null;
}

export default function VideoEditor({ src, keep, fps, removals, onChange, disabled, note, tags, people, onTags, manual, onResetTags }: {
  src: string; keep: Keep; fps: number; removals: Removal[]; onChange: (r: Removal[]) => void; disabled?: boolean; note?: string;
  tags: Tag[]; people: Person[]; onTags: (t: Tag[]) => void; manual: boolean; onResetTags: () => void;
}) {
  const [addWho, setAddWho] = useState(people[0]?.slug ?? "");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const tagRows = useMemo(() => tags.map((g, i) => ({ g, i, f: toFinal(g.start, keep, fps) }))
    .filter((x) => x.f != null).sort((a, b) => a.f! - b.f!), [tags, keep, fps]);
  const editTag = (i: number, patch: Partial<Tag>) => onTags(tags.map((g, j) => (j === i ? { ...g, ...patch } : g)));
  const v = useRef<HTMLVideoElement>(null);
  const [t, setT] = useState(0); const [dur, setDur] = useState(0);
  const [inn, setIn] = useState<number | null>(null); const [out, setOut] = useState<number | null>(null);
  const [playSel, setPlaySel] = useState(false);
  const frame = 1 / fps;

  useEffect(() => {
    const el = v.current; if (!el) return;
    const tick = () => { setT(el.currentTime); if (playSel && out != null && el.currentTime >= out) { el.pause(); setPlaySel(false); } };
    el.addEventListener("timeupdate", tick); el.addEventListener("seeked", tick);
    const md = () => setDur(el.duration || 0); el.addEventListener("loadedmetadata", md);
    return () => { el.removeEventListener("timeupdate", tick); el.removeEventListener("seeked", tick); el.removeEventListener("loadedmetadata", md); };
  }, [playSel, out]);

  // keyboard: I / O to mark, space to play, arrows to step (only when the editor has focus)
  const box = useRef<HTMLDivElement>(null);
  function onKey(e: React.KeyboardEvent) {
    const el = v.current; if (!el || (e.target as HTMLElement).tagName === "INPUT") return;
    if (e.key === "i") { setIn(el.currentTime); e.preventDefault(); }
    else if (e.key === "o") { setOut(el.currentTime); e.preventDefault(); }
    else if (e.key === " ") { el.paused ? el.play() : el.pause(); e.preventDefault(); }
    else if (e.key === "ArrowLeft") { seek(el.currentTime - (e.shiftKey ? frame : 1)); e.preventDefault(); }
    else if (e.key === "ArrowRight") { seek(el.currentTime + (e.shiftKey ? frame : 1)); e.preventDefault(); }
  }
  const seek = (x: number) => { if (v.current) v.current.currentTime = Math.min(Math.max(0, x), dur || x); };

  const a = inn != null && out != null ? Math.min(inn, out) : null;
  const b = inn != null && out != null ? Math.max(inn, out) : null;
  const valid = a != null && b != null && b - a >= 0.1;

  // cuts made here and not yet applied (still visible in this video) are drawn on the bar
  const pending = useMemo(() => removals.map((r, i) => ({ r, i }))
    .filter(({ r }) => r.start != null && r.end != null)
    .map(({ r, i }) => ({ i, note: r.note, a: toFinal(r.start!, keep, fps), b: toFinal(r.end!, keep, fps) }))
    .filter((x) => x.a != null && x.b != null && x.b! > x.a!), [removals, keep, fps]);

  function cut() {
    if (!valid) return;
    const r: Removal = { start: +toMaster(a!, keep, fps).toFixed(3), end: +toMaster(b!, keep, fps).toFixed(3), note: `Video cut ${fmt(a!)}–${fmt(b!)}` };
    onChange([...removals, r]); setIn(null); setOut(null);
  }
  const pct = (x: number) => `${dur ? (100 * x) / dur : 0}%`;

  return (
    <div ref={box} tabIndex={0} onKeyDown={onKey} style={{ outline: "none" }}>
      <video ref={v} className="thumb" controls playsInline preload="metadata" src={src} style={{ background: "#000" }} />
      {/* timeline: playhead, selection, pending cuts */}
      <div role="slider" aria-label="Timeline" aria-valuemin={0} aria-valuemax={dur} aria-valuenow={t}
        onClick={(e) => { const r = (e.currentTarget as HTMLDivElement).getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * dur); }}
        style={{ position: "relative", height: 34, marginTop: 12, borderRadius: 8, background: "rgba(127,127,127,.15)", cursor: "pointer", overflow: "hidden" }}>
        {pending.map((x) => (
          <div key={x.i} title={x.note} style={{ position: "absolute", top: 0, bottom: 0, left: pct(x.a!), width: pct(x.b! - x.a!), minWidth: 2,
            background: "repeating-linear-gradient(45deg, rgba(255,77,77,.55) 0 6px, rgba(255,77,77,.25) 6px 12px)" }} />
        ))}
        {tagRows.map((x) => (
          <div key={`t${x.i}`} title={`Name tag: ${x.g.name}`} style={{ position: "absolute", bottom: 0, height: 8, left: pct(x.f!),
            width: pct(x.g.dur), minWidth: 3, background: "#FFD166", borderRadius: 2 }} />
        ))}
        {valid && <div style={{ position: "absolute", top: 0, bottom: 0, left: pct(a!), width: pct(b! - a!), minWidth: 2, background: "var(--accent, #2F8BFF)", opacity: 0.45 }} />}
        {inn != null && <div style={{ position: "absolute", top: 0, bottom: 0, left: pct(inn), width: 2, background: "var(--accent, #2F8BFF)" }} />}
        {out != null && <div style={{ position: "absolute", top: 0, bottom: 0, left: pct(out), width: 2, background: "var(--accent, #2F8BFF)" }} />}
        <div style={{ position: "absolute", top: 0, bottom: 0, left: pct(t), width: 2, background: "#fff" }} />
      </div>
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10, marginTop: 10 }}>
        <span className="mono" style={{ fontSize: 14 }}>{fmt(t)} <span className="dim">/ {fmt(dur)}</span></span>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <button className="ghost" onClick={() => seek(t - 1)} aria-label="Back 1 second">−1s</button>
          <button className="ghost" onClick={() => seek(t - frame)} aria-label="Back 1 frame">−1f</button>
          <button className="ghost" onClick={() => seek(t + frame)} aria-label="Forward 1 frame">+1f</button>
          <button className="ghost" onClick={() => seek(t + 1)} aria-label="Forward 1 second">+1s</button>
        </div>
      </div>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 12 }}>
        <button className="ghost" disabled={disabled} onClick={() => setIn(t)}>Set start{inn != null ? ` · ${fmt(inn)}` : ""}</button>
        <button className="ghost" disabled={disabled} onClick={() => setOut(t)}>Set end{out != null ? ` · ${fmt(out)}` : ""}</button>
        <button className="ghost" disabled={!valid} onClick={() => { seek(Math.max(0, a! - 2)); setPlaySel(true); v.current?.play(); }}>
          Play around it</button>
        <button disabled={disabled || !valid} onClick={() => {
          if (valid && b! - a! > 120 && !window.confirm(`This removes ${fmt(b! - a!)} of the episode (${fmt(a!)} to ${fmt(b!)}). Cut it?`)) return;
          cut();
        }} style={valid && b! - a! > 120 ? { background: "var(--bad, #ff4d4d)" } : undefined}>
          <Icon name="scissors" size={16} />{valid ? `Cut ${fmt(b! - a!)}${b! - a! > 120 ? " (long!)" : ""}` : "Cut selection"}</button>
        {(inn != null || out != null) && <button className="ghost" onClick={() => { setIn(null); setOut(null); }}>Clear</button>}
      </div>
      <p className="dim" style={{ fontSize: 13, margin: "10px 0 0" }}>
        Play to the spot, then Set start and Set end (keys <span className="mono">I</span> / <span className="mono">O</span>, space plays, arrows step 1 s, Shift+arrows 1 frame). {note}
      </p>
      {pending.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <strong style={{ fontSize: 14 }}>Cuts waiting to be applied</strong>
          {pending.map((x) => (
            <div key={x.i} className="row" style={{ justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
              <button className="ghost" style={{ padding: "4px 8px" }} onClick={() => seek(Math.max(0, x.a! - 2))}>{fmt(x.a!)} – {fmt(x.b!)} <span className="dim">({fmt(x.b! - x.a!)} removed)</span></button>
              <button className="ghost" disabled={disabled} onClick={() => onChange(removals.filter((_, j) => j !== x.i))}>Restore</button>
            </div>
          ))}
        </div>
      )}
      <div style={{ marginTop: 20, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <strong style={{ fontSize: 14 }}>Name tags <span className="dim" style={{ fontWeight: 400 }}>· yellow on the timeline · {manual ? "edited by you" : "placed automatically"}</span></strong>
          {manual && <button className="ghost" disabled={disabled} onClick={onResetTags}>Back to automatic</button>}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 10 }}>
          <select aria-label="Who the new name tag is for" value={addWho} onChange={(e) => setAddWho(e.target.value)} style={{ width: "auto" }}>
            {people.map((p) => <option key={p.id} value={p.slug}>{p.name}</option>)}
            <option value="">Someone else…</option>
          </select>
          <button className="ghost" disabled={disabled} onClick={() => {
            const p = people.find((x) => x.slug === addWho);
            onTags([...tags, { start: +toMaster(t, keep, fps).toFixed(3), dur: 5.5, who: addWho, name: p?.name ?? "Name", title: p?.title ?? "" }]);
          }}>Add name tag at {fmt(t)}</button>
        </div>
        {tagRows.map(({ g, i, f }) => (
          <div key={i} className="row" style={{ gap: 8, flexWrap: "wrap", padding: "8px 0", borderBottom: "1px solid var(--line)" }}>
            <button className="ghost mono" style={{ padding: "4px 8px" }} onClick={() => seek(Math.max(0, f! - 1))} aria-label="Jump to this name tag">{fmt(f!)}</button>
            <input aria-label="Name" style={{ flex: "1 1 150px", width: "auto" }} value={draft[`n${i}`] ?? g.name}
              onChange={(e) => setDraft({ ...draft, [`n${i}`]: e.target.value })}
              onBlur={(e) => { editTag(i, { name: e.target.value }); setDraft((d) => { const c = { ...d }; delete c[`n${i}`]; return c; }); }} disabled={disabled} />
            <input aria-label="Title line" placeholder="Title line (optional)" style={{ flex: "1 1 200px", width: "auto" }} value={draft[`t${i}`] ?? g.title}
              onChange={(e) => setDraft({ ...draft, [`t${i}`]: e.target.value })}
              onBlur={(e) => { editTag(i, { title: e.target.value }); setDraft((d) => { const c = { ...d }; delete c[`t${i}`]; return c; }); }} disabled={disabled} />
            <label className="row" style={{ gap: 4, margin: 0 }}>
              <input aria-label="Seconds on screen" type="number" min={1.5} max={30} step={0.5} value={g.dur} style={{ width: 64 }}
                onChange={(e) => editTag(i, { dur: Math.max(1.5, +e.target.value || 5.5) })} disabled={disabled} /><span className="dim" style={{ fontSize: 13 }}>s</span>
            </label>
            <button className="ghost" disabled={disabled} onClick={() => editTag(i, { start: +toMaster(t, keep, fps).toFixed(3) })}>Move to {fmt(t)}</button>
            <button className="ghost" disabled={disabled} onClick={() => onTags(tags.filter((_, j) => j !== i))} aria-label="Delete name tag"><Icon name="trash" size={16} /></button>
          </div>
        ))}
        {!tagRows.length && <p className="dim" style={{ fontSize: 13 }}>No name tags yet. Play to a spot and add one.</p>}
        <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>Tags stay with the moment they belong to, even after cuts. Colors and style are in the settings below.</p>
      </div>
    </div>
  );
}
