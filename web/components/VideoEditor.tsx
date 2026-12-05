"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "@/components/Icon";
import type { Person, Removal } from "@/lib/types";

export type Tag = { start: number; dur: number; who: string; name: string; title: string; x?: number; y?: number; px?: number; py?: number };
import TagMock from "@/components/TagMock";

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

export default function VideoEditor({ src, keep, fps, removals, onChange, disabled, note, tags, people, onTags, manual, onResetTags, tagStyle, onExportPart }: {
  src: string; keep: Keep; fps: number; removals: Removal[]; onChange: (r: Removal[]) => void; disabled?: boolean; note?: string;
  tags: Tag[]; people: Person[]; onTags: (t: Tag[]) => void; manual: boolean; onResetTags: () => void;
  tagStyle?: { name_color?: string; accent?: string; sub_color?: string; box?: string; box_opacity?: number };
  onExportPart?: (start: number, end: number) => void;
}) {
  // placing a name tag by dragging it on the video
  const [placing, setPlacing] = useState<number | null>(null);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const frameBox = useRef<HTMLDivElement>(null);
  const [fw, setFw] = useState(960);
  useEffect(() => {
    const el = frameBox.current; if (!el) return;
    const ro = new ResizeObserver(() => setFw(el.clientWidth)); ro.observe(el); return () => ro.disconnect();
  }, []);
  const dragTag = useRef<{ dx: number; dy: number } | null>(null);
  const [addWho, setAddWho] = useState(people[0]?.slug ?? "");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const tagRows = useMemo(() => tags.map((g, i) => ({ g, i, f: toFinal(g.start, keep, fps) }))
    .filter((x) => x.f != null).sort((a, b) => a.f! - b.f!), [tags, keep, fps]);
  const editTag = (i: number, patch: Partial<Tag>) => onTags(tags.map((g, j) => (j === i ? { ...g, ...patch } : g)));
  const v = useRef<HTMLVideoElement>(null);
  const [t, setT] = useState(0); const [dur, setDur] = useState(0);
  const [inn, setIn] = useState<number | null>(null); const [out, setOut] = useState<number | null>(null);
  const [playSel, setPlaySel] = useState(false);
  const [zc, setZc] = useState(0);                     // zoom strip start; follows the playhead only when it leaves the strip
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

  useEffect(() => {
    if (t < zc + 2 || t > zc + 58) setZc(Math.max(0, t - 30));
  }, [t, zc]);
  const ZOOM = 60;
  const z0 = Math.min(Math.max(0, zc), Math.max(0, (dur || ZOOM) - ZOOM));
  const marks: Mark[] = [
    ...pending.map((x) => ({ a: x.a!, b: x.b!, color: "repeating-linear-gradient(45deg, rgba(255,77,77,.55) 0 6px, rgba(255,77,77,.25) 6px 12px)", title: x.note })),
    ...tagRows.map((x) => ({ a: x.f!, b: x.f! + x.g.dur, color: "#FFD166", title: `Name tag: ${x.g.name}`, low: true })),
  ];

  function cut() {
    if (!valid) return;
    const r: Removal = { start: +toMaster(a!, keep, fps).toFixed(3), end: +toMaster(b!, keep, fps).toFixed(3), note: `Video cut ${fmt(a!)}–${fmt(b!)}` };
    onChange([...removals, r]); setIn(null); setOut(null);
  }
  const pct = (x: number) => `${dur ? (100 * x) / dur : 0}%`;

  return (
    <div ref={box} tabIndex={0} onKeyDown={onKey} style={{ outline: "none" }}>
      <div ref={frameBox} style={{ position: "relative" }}>
        <video ref={v} className="thumb" controls={placing == null} playsInline preload="metadata" src={src} style={{ background: "#000", aspectRatio: "16 / 9" }} />
        {placing != null && pos && tags[placing] && (
          <div style={{ position: "absolute", inset: 0, cursor: "move", touchAction: "none" }}
            onPointerMove={(e) => {
              if (!dragTag.current) return;
              const r = frameBox.current!.getBoundingClientRect();
              setPos({ x: Math.min(0.97, Math.max(0, (e.clientX - r.left - dragTag.current.dx) / r.width)), y: Math.min(0.95, Math.max(0, (e.clientY - r.top - dragTag.current.dy) / r.height)) });
            }}
            onPointerUp={() => { dragTag.current = null; }}>
            <div style={{ position: "absolute", left: `${pos.x * 100}%`, top: `${pos.y * 100}%`, outline: "2px dashed #FFD166", outlineOffset: 3, borderRadius: 4 }}
              onPointerDown={(e) => {
                (e.currentTarget.parentElement as HTMLDivElement).setPointerCapture(e.pointerId);
                const r = e.currentTarget.getBoundingClientRect(); dragTag.current = { dx: e.clientX - r.left, dy: e.clientY - r.top };
              }}>
              <TagMock name={tags[placing].name} sub={tags[placing].title} st={tagStyle ?? {}} frameW={fw} />
            </div>
          </div>
        )}
      </div>
      {placing != null && (
        <div className="banner" style={{ borderColor: "rgba(255,209,102,.5)" }}>
          <div><div className="t">Drag the name tag to where you want it</div><div className="muted" style={{ fontSize: 14 }}>It appears at exactly this spot in the episode.</div></div>
          <span className="row" style={{ gap: 8 }}>
            <button className="ghost" onClick={() => { setPlacing(null); setPos(null); }}>Cancel</button>
            <button onClick={() => { editTag(placing, { x: +pos!.x.toFixed(4), y: +pos!.y.toFixed(4) }); setPlacing(null); setPos(null); }}>Save position</button>
          </span>
        </div>
      )}
      {/* the whole episode, and a zoomed strip (1 minute) around the playhead or the selection for exact cuts */}
      <div style={{ marginTop: 12 }}>
        <Track label="Whole episode" v0={0} v1={dur || 1} t={t} inn={inn} out={out} marks={marks}
          onSeek={seek} onSel={(x, y) => { setIn(x); setOut(y); }} />
      </div>
      <div className="row" style={{ justifyContent: "space-between", marginTop: 10 }}>
        <span className="dim" style={{ fontSize: 12 }}>Zoomed in · {fmt(z0)} – {fmt(z0 + ZOOM)}</span>
        <span className="dim" style={{ fontSize: 12 }}>Drag across a strip to pick the part to cut · drag the blue ends to adjust</span>
      </div>
      <div style={{ marginTop: 6 }}>
        <Track label="Zoomed timeline" v0={z0} v1={z0 + ZOOM} t={t} inn={inn} out={out} marks={marks} height={56}
          onSeek={seek} onSel={(x, y) => { setIn(x); setOut(y); }} />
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
        {onExportPart && <button className="ghost" disabled={!valid} onClick={() => onExportPart(+a!.toFixed(3), +b!.toFixed(3))}
          title="Download just the selected part as its own video"><Icon name="download" size={16} />Export this part</button>}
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
            <button className="ghost" disabled={disabled} onClick={() => {
              seek(f! + 1); v.current?.pause(); setPlacing(i); setPos({ x: g.x ?? 0.047, y: g.y ?? 0.75 });
              frameBox.current?.scrollIntoView({ behavior: "smooth", block: "center" });
            }}>{g.x != null ? "Change position" : "Place on video"}</button>
            {g.x != null && <button className="quiet" disabled={disabled} onClick={() => editTag(i, { x: undefined, y: undefined })} title="Back to automatic placement">Auto spot</button>}
            <button className="ghost" disabled={disabled} onClick={() => onTags(tags.filter((_, j) => j !== i))} aria-label="Delete name tag"><Icon name="trash" size={16} /></button>
          </div>
        ))}
        {!tagRows.length && <p className="dim" style={{ fontSize: 13 }}>No name tags yet. Play to a spot and add one.</p>}
        <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>Tags stay with the moment they belong to, even after cuts. Colors and style are in the settings below.</p>
      </div>
    </div>
  );
}


type Mark = { a: number; b: number; color: string; title?: string; low?: boolean };

/** A draggable timeline: drag across it to select, drag a handle to adjust, tap to move the playhead. */
function Track({ v0, v1, t, inn, out, marks, onSeek, onSel, height = 44, label }: {
  v0: number; v1: number; t: number; inn: number | null; out: number | null; marks: Mark[];
  onSeek: (x: number) => void; onSel: (a: number | null, b: number | null) => void; height?: number; label: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const drag = useRef<{ mode: "in" | "out" | "new" | "seek"; x0: number; prev: [number | null, number | null] } | null>(null);
  const span = Math.max(0.001, v1 - v0);
  const toT = (clientX: number) => { const r = ref.current!.getBoundingClientRect(); return v0 + Math.min(1, Math.max(0, (clientX - r.left) / r.width)) * span; };
  const px = (x: number) => { const r = ref.current?.getBoundingClientRect(); return r ? ((x - v0) / span) * r.width : 0; };
  const pct = (x: number) => `${((x - v0) / span) * 100}%`;
  const vis = (a: number, b: number) => b > v0 && a < v1;

  function down(e: React.PointerEvent) {
    ref.current!.setPointerCapture(e.pointerId);
    const x = toT(e.clientX), r = ref.current!.getBoundingClientRect(), cx = e.clientX - r.left;
    const near = (m: number | null) => m != null && Math.abs(px(m) - cx) < 14;
    const mode = near(out) ? "out" : near(inn) ? "in" : "new";
    drag.current = { mode, x0: e.clientX, prev: [inn, out] };
    if (mode === "new") onSeek(x);
  }
  function move(e: React.PointerEvent) {
    const d = drag.current; if (!d) return;
    const x = toT(e.clientX);
    if (d.mode === "new") {
      if (Math.abs(e.clientX - d.x0) < 5) return;            // still a tap
      const start = toT(d.x0); onSel(Math.min(start, x), Math.max(start, x)); onSeek(x);
    } else if (d.mode === "in") { onSel(x, out); onSeek(x); }
    else if (d.mode === "out") { onSel(inn, x); onSeek(x); }
  }
  function up(e: React.PointerEvent) {
    const d = drag.current; drag.current = null; if (!d) return;
    if (d.mode === "new" && Math.abs(e.clientX - d.x0) < 5) onSeek(toT(e.clientX));   // a tap just moves the playhead
  }
  const handle = (x: number, which: string) => vis(x, x) && (
    <div aria-hidden style={{ position: "absolute", top: -4, bottom: -4, left: pct(x), width: 14, marginLeft: -7, display: "flex", justifyContent: "center", cursor: "ew-resize" }}>
      <div style={{ width: 4, borderRadius: 2, background: "var(--accent, #2F8BFF)", boxShadow: "0 0 0 2px rgba(0,0,0,.35)" }} title={which} />
    </div>
  );
  return (
    <div ref={ref} role="slider" aria-label={label} aria-valuemin={v0} aria-valuemax={v1} aria-valuenow={t}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null; }}
      style={{ position: "relative", height, borderRadius: 8, background: "rgba(127,127,127,.15)", cursor: "crosshair", touchAction: "none", userSelect: "none" }}>
      {marks.filter((m) => vis(m.a, m.b)).map((m, i) => (
        <div key={i} title={m.title} style={{ position: "absolute", left: pct(Math.max(v0, m.a)), width: `${((Math.min(v1, m.b) - Math.max(v0, m.a)) / span) * 100}%`, minWidth: 2,
          ...(m.low ? { bottom: 0, height: 8, borderRadius: 2 } : { top: 0, bottom: 0 }), background: m.color }} />
      ))}
      {inn != null && out != null && vis(Math.min(inn, out), Math.max(inn, out)) && (
        <div style={{ position: "absolute", top: 0, bottom: 0, left: pct(Math.max(v0, Math.min(inn, out))),
          width: `${((Math.min(v1, Math.max(inn, out)) - Math.max(v0, Math.min(inn, out))) / span) * 100}%`, background: "rgba(255,77,77,.35)", borderTop: "2px solid #ff4d4d", borderBottom: "2px solid #ff4d4d" }} />
      )}
      {inn != null && handle(inn, "start")}
      {out != null && handle(out, "end")}
      {vis(t, t) && <div style={{ position: "absolute", top: -2, bottom: -2, left: pct(t), width: 2, background: "#fff", pointerEvents: "none" }} />}
    </div>
  );
}
