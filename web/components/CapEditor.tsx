"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "@/components/Icon";
import TagMock from "@/components/TagMock";
import type { Person, Removal } from "@/lib/types";
import type { Tag } from "@/components/VideoEditor";

type Keep = [number, number][];
type Sel = { kind: "seg"; a: number; b: number } | { kind: "tag"; i: number } | null;

const tc = (t: number) => {
  t = Math.max(0, t); const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = Math.floor(t % 60), f = Math.floor((t % 1) * 10);
  return `${h ? `${h}:${String(m).padStart(2, "0")}` : m}:${String(s).padStart(2, "0")}.${f}`;
};
const short = (t: number) => { t = Math.max(0, Math.round(t)); const m = Math.floor(t / 60), s = t % 60; return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`; };
function toMaster(t: number, keep: Keep, fps: number) {
  let cum = 0;
  for (const [a, b] of keep) { const d = (b - a) / fps; if (t <= cum + d) return a / fps + (t - cum); cum += d; }
  return keep[keep.length - 1][1] / fps;
}
function toFinal(m: number, keep: Keep, fps: number) {
  let cum = 0;
  for (const [a, b] of keep) { if (m >= a / fps - 1e-3 && m <= b / fps + 1e-3) return cum + (m - a / fps); cum += (b - a) / fps; }
  return null;
}

/** CapCut-style editor: preview, a scrolling timeline under a fixed playhead (video + name-tag tracks),
 *  and a toolbar: Split, Delete, Add name tag, Undo. Deleted parts are skipped in the preview right away. */
export default function CapEditor({ src, keep, fps, shots, removals, onRemovals, tags, onTags, people, tagStyle, onExportPart, disabled, storageKey }: {
  src: string; keep: Keep; fps: number; shots: [string, number][]; removals: Removal[]; onRemovals: (r: Removal[]) => void;
  tags: Tag[]; onTags: (t: Tag[]) => void; people: Person[]; disabled?: boolean; storageKey: string;
  tagStyle?: { name_color?: string; accent?: string; sub_color?: string; box?: string; box_opacity?: number };
  onExportPart?: (start: number, end: number) => void;
}) {
  const v = useRef<HTMLVideoElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const preview = useRef<HTMLDivElement>(null);
  const [t, setT] = useState(0); const [dur, setDur] = useState(0); const [playing, setPlaying] = useState(false);
  const [W, setW] = useState(900); const [pw, setPw] = useState(900);
  const [zoom, setZoom] = useState(0.35);                       // 0..1 slider -> pixels per second
  const pps = useMemo(() => { const fit = dur ? (W - 40) / dur : 1; return fit * Math.pow(400, zoom); }, [zoom, dur, W]);
  const [splits, setSplits] = useState<number[]>([]);
  const [sel, setSel] = useState<Sel>(null);
  const [history, setHistory] = useState<{ removals: Removal[]; tags: Tag[]; splits: number[] }[]>([]);
  const [editTag, setEditTag] = useState<{ name: string; title: string; dur: number } | null>(null);
  const [placing, setPlacing] = useState<{ x: number; y: number } | null>(null);
  const dragTagPos = useRef<{ dx: number; dy: number } | null>(null);
  const userScroll = useRef(false);

  // splits are only a working aid: remembered in this browser
  useEffect(() => { try { setSplits(JSON.parse(localStorage.getItem(`splits:${storageKey}`) || "[]")); } catch { /* none */ } }, [storageKey]);
  useEffect(() => { try { localStorage.setItem(`splits:${storageKey}`, JSON.stringify(splits)); } catch { /* private mode */ } }, [splits, storageKey]);
  useEffect(() => {
    const ro = new ResizeObserver(() => { setW(scroller.current?.clientWidth ?? 900); setPw(preview.current?.clientWidth ?? 900); });
    if (scroller.current) ro.observe(scroller.current); if (preview.current) ro.observe(preview.current);
    return () => ro.disconnect();
  }, []);

  // removed parts on this video's own clock
  const removed = useMemo(() => removals.map((r, i) => ({ i, a: r.start != null ? toFinal(r.start, keep, fps) : null, b: r.end != null ? toFinal(r.end, keep, fps) : null }))
    .filter((x) => x.a != null && x.b != null && x.b! > x.a!) as { i: number; a: number; b: number }[], [removals, keep, fps]);
  const tagRows = useMemo(() => tags.map((g, i) => ({ g, i, f: toFinal(g.start, keep, fps) })).filter((x) => x.f != null) as { g: Tag; i: number; f: number }[], [tags, keep, fps]);

  // playback: follow the playhead, skip removed parts
  useEffect(() => {
    const el = v.current; if (!el) return;
    const tick = () => {
      const x = el.currentTime;
      const r = removed.find((q) => x >= q.a && x < q.b - 0.05);
      if (r && !el.paused) { el.currentTime = r.b; return; }
      setT(x);
      if (!userScroll.current && scroller.current) scroller.current.scrollLeft = x * pps;
    };
    const md = () => setDur(el.duration || 0);
    const pl = () => setPlaying(true), pa = () => setPlaying(false);
    el.addEventListener("timeupdate", tick); el.addEventListener("seeked", tick); el.addEventListener("loadedmetadata", md);
    el.addEventListener("play", pl); el.addEventListener("pause", pa);
    return () => { el.removeEventListener("timeupdate", tick); el.removeEventListener("seeked", tick); el.removeEventListener("loadedmetadata", md); el.removeEventListener("play", pl); el.removeEventListener("pause", pa); };
  }, [removed, pps]);
  useEffect(() => { if (scroller.current) scroller.current.scrollLeft = t * pps; /* keep the playhead put while zooming */ // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pps]);
  // smooth playhead while playing
  useEffect(() => {
    if (!playing) return; let id = 0;
    const loop = () => { const el = v.current; if (el && scroller.current && !userScroll.current) { scroller.current.scrollLeft = el.currentTime * pps; setT(el.currentTime); } id = requestAnimationFrame(loop); };
    id = requestAnimationFrame(loop); return () => cancelAnimationFrame(id);
  }, [playing, pps]);

  const seek = (x: number) => { const el = v.current; if (!el) return; el.currentTime = Math.max(0, Math.min(dur || x, x)); setT(el.currentTime); if (scroller.current) scroller.current.scrollLeft = el.currentTime * pps; };
  const onScroll = () => {
    if (!userScroll.current || !scroller.current || !v.current) return;
    const x = Math.max(0, Math.min(dur, scroller.current.scrollLeft / pps)); v.current.currentTime = x; setT(x);
  };
  const remember = () => setHistory((h) => [...h.slice(-30), { removals, tags, splits }]);
  const undo = () => { const last = history[history.length - 1]; if (!last) return; setHistory(history.slice(0, -1)); onRemovals(last.removals); onTags(last.tags); setSplits(last.splits); setSel(null); };

  // segments of the video track = between splits (and edges of removed parts)
  const bounds = useMemo(() => [...new Set([0, ...splits, ...removed.flatMap((r) => [r.a, r.b]), dur].map((x) => +x.toFixed(2)))].map((x) => Math.min(x, dur)).filter((x) => x >= 0).sort((a, b) => a - b), [splits, removed, dur]);
  const segs = bounds.slice(0, -1).map((a, i) => ({ a, b: bounds[i + 1] })).filter((s) => s.b - s.a > 0.05);
  const isRemoved = (a: number, b: number) => removed.some((r) => a >= r.a - 0.05 && b <= r.b + 0.05);
  const segAt = segs.find((s) => t >= s.a && t < s.b);

  function split() {
    if (bounds.some((x) => Math.abs(x - t) < 0.1)) return;
    remember(); setSplits([...splits, +t.toFixed(2)]); setSel(null);
  }
  function deleteSeg(a: number, b: number) {
    if (b - a > 120 && !window.confirm(`Delete ${short(b - a)} of the episode (${short(a)} to ${short(b)})?`)) return;
    remember(); onRemovals([...removals, { start: +toMaster(a, keep, fps).toFixed(3), end: +toMaster(b, keep, fps).toFixed(3), note: `Deleted ${short(a)}–${short(b)}` }]);
    setSel(null); seek(b);
  }
  function restoreSeg(a: number, b: number) {
    remember(); const hit = new Set(removed.filter((r) => !(r.b <= a || r.a >= b)).map((r) => r.i));
    onRemovals(removals.filter((_, i) => !hit.has(i))); setSel(null);
  }
  function addTag() {
    const p = people[0]; remember();
    const next = [...tags, { start: +toMaster(t, keep, fps).toFixed(3), dur: 5.5, who: p?.slug ?? "", name: p?.name ?? "Name", title: p?.title ?? "" }];
    onTags(next); setSel({ kind: "tag", i: next.length - 1 }); setEditTag({ name: p?.name ?? "Name", title: p?.title ?? "", dur: 5.5 });
  }
  const patchTag = (i: number, patch: Partial<Tag>) => { remember(); onTags(tags.map((g, j) => (j === i ? { ...g, ...patch } : g))); };

  // camera colors under the video track
  const camColor: Record<string, string> = {}; const pal = ["#2E5FA8", "#2A8F6E", "#7A55B0", "#A8467A", "#2690A3"];
  shots.forEach(([c]) => { if (!camColor[c]) camColor[c] = c === "wide" ? "#3D4555" : pal[Object.keys(camColor).filter((k) => k !== "wide").length % pal.length]; });
  const shotBlocks = useMemo(() => { let acc = 0; return shots.map(([c, f]) => { const a = acc / fps; acc += f; return { c, a, b: acc / fps }; }); }, [shots, fps]);

  // ruler ticks: pick a step that keeps labels ~90px apart
  const step = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800].find((s) => s * pps >= 90) ?? 3600;
  const ticks = dur ? Array.from({ length: Math.floor(dur / step) + 1 }, (_, i) => i * step) : [];
  const half = W / 2;
  const selSeg = sel?.kind === "seg" ? sel : null;
  const selTag = sel?.kind === "tag" ? tagRows.find((x) => x.i === sel.i) : null;
  const tagShown = tagRows.find((x) => t >= x.f && t < x.f + x.g.dur);

  return (
    <div className="cap">
      {/* preview */}
      <div ref={preview} className="cap-preview" onClick={() => { if (placing == null) (v.current?.paused ? v.current?.play() : v.current?.pause()); }}>
        <video ref={v} playsInline preload="metadata" src={src} style={{ width: "100%", aspectRatio: "16 / 9", display: "block", background: "#000" }} />
        {placing && selTag && (
          <div style={{ position: "absolute", inset: 0, cursor: "move", touchAction: "none" }} onClick={(e) => e.stopPropagation()}
            onPointerMove={(e) => { if (!dragTagPos.current || !preview.current) return; const r = preview.current.getBoundingClientRect();
              setPlacing({ x: Math.min(0.97, Math.max(0, (e.clientX - r.left - dragTagPos.current.dx) / r.width)), y: Math.min(0.95, Math.max(0, (e.clientY - r.top - dragTagPos.current.dy) / r.height)) }); }}
            onPointerUp={() => { dragTagPos.current = null; }}>
            <div style={{ position: "absolute", left: `${placing.x * 100}%`, top: `${placing.y * 100}%`, outline: "2px dashed #FFD166", outlineOffset: 3, borderRadius: 4 }}
              onPointerDown={(e) => { (e.currentTarget.parentElement as HTMLDivElement).setPointerCapture(e.pointerId); const r = e.currentTarget.getBoundingClientRect(); dragTagPos.current = { dx: e.clientX - r.left, dy: e.clientY - r.top }; }}>
              <TagMock name={selTag.g.name} sub={selTag.g.title} st={tagStyle ?? {}} frameW={pw} />
            </div>
          </div>
        )}
        {!placing && tagShown && tagShown.g.x != null && (
          <div style={{ position: "absolute", left: `${tagShown.g.x * 100}%`, top: `${(tagShown.g.y ?? 0.75) * 100}%`, pointerEvents: "none", opacity: .9 }}>
            <TagMock name={tagShown.g.name} sub={tagShown.g.title} st={tagStyle ?? {}} frameW={pw} />
          </div>
        )}
        {removed.some((r) => t >= r.a && t < r.b) && <div className="cap-flag">This part is deleted</div>}
      </div>

      {placing && (
        <div className="cap-bar" style={{ justifyContent: "space-between", borderColor: "rgba(255,209,102,.5)" }}>
          <span>Drag the name tag on the video to where you want it.</span>
          <span className="row" style={{ gap: 8 }}>
            <button className="ghost" onClick={() => setPlacing(null)}>Cancel</button>
            <button onClick={() => { if (selTag) patchTag(selTag.i, { x: +placing.x.toFixed(4), y: +placing.y.toFixed(4) }); setPlacing(null); }}>Done</button>
          </span>
        </div>
      )}

      {/* transport */}
      <div className="cap-transport">
        <span className="mono">{tc(t)} <span className="dim">/ {tc(dur)}</span></span>
        <span className="row" style={{ gap: 4 }}>
          <button className="quiet" aria-label="Back 1 frame" onClick={() => seek(t - 1 / fps)}>‹</button>
          <button className="cap-play" aria-label={playing ? "Pause" : "Play"} onClick={() => (playing ? v.current?.pause() : v.current?.play())}><Icon name={playing ? "pause" : "play"} size={22} /></button>
          <button className="quiet" aria-label="Forward 1 frame" onClick={() => seek(t + 1 / fps)}>›</button>
        </span>
        <span className="row" style={{ gap: 6 }}>
          <button className="quiet" aria-label="Undo" disabled={!history.length} onClick={undo}><Icon name="undo" size={20} /></button>
          <Icon name="zoomout" size={18} />
          <input aria-label="Zoom timeline" type="range" min={0} max={1} step={0.01} value={zoom} onChange={(e) => setZoom(+e.target.value)} style={{ width: 110, minHeight: 0, padding: 0 }} />
          <Icon name="zoomin" size={18} />
        </span>
      </div>

      {/* timeline under a fixed playhead */}
      <div className="cap-tl">
        <div ref={scroller} className="cap-scroll" onScroll={onScroll}
          onPointerDown={() => { userScroll.current = true; v.current?.pause(); }} onPointerUp={() => { userScroll.current = false; }}
          onWheel={() => { userScroll.current = true; v.current?.pause(); clearTimeout((scroller.current as unknown as { _t?: number })?._t); (scroller.current as unknown as { _t?: number })._t = window.setTimeout(() => { userScroll.current = false; }, 200); }}
          onTouchStart={() => { userScroll.current = true; v.current?.pause(); }} onTouchEnd={() => { setTimeout(() => { userScroll.current = false; }, 300); }}>
          <div style={{ position: "relative", width: dur * pps + W, height: 150 }}
            onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seek((e.clientX - r.left - half) / pps); setSel(null); }}>
            <div className="cap-ruler" style={{ left: half }}>
              {ticks.map((x) => <span key={x} style={{ left: x * pps }}>{short(x)}</span>)}
            </div>
            {/* video track */}
            <div className="cap-track" style={{ top: 30, left: half, width: dur * pps }}>
              {segs.map((s) => {
                const gone = isRemoved(s.a, s.b);
                const on = selSeg && Math.abs(selSeg.a - s.a) < 0.01 && Math.abs(selSeg.b - s.b) < 0.01;
                return (
                  <div key={`${s.a}`} className={`cap-seg${gone ? " gone" : ""}${on ? " on" : ""}`} style={{ left: s.a * pps, width: Math.max(2, (s.b - s.a) * pps) }}
                    onClick={(e) => { e.stopPropagation(); if (!userScroll.current) setSel(on ? null : { kind: "seg", a: s.a, b: s.b }); }}>
                    {!gone && shotBlocks.filter((q) => q.b > s.a && q.a < s.b).map((q, k) => (
                      <i key={k} style={{ left: (Math.max(q.a, s.a) - s.a) * pps, width: (Math.min(q.b, s.b) - Math.max(q.a, s.a)) * pps, background: camColor[q.c] }} />
                    ))}
                    {(s.b - s.a) * pps > 70 && <b>{gone ? "Deleted" : short(s.b - s.a)}</b>}
                  </div>
                );
              })}
            </div>
            {/* name tag track */}
            <div className="cap-track tags" style={{ top: 98, left: half, width: dur * pps }}>
              {tagRows.map((x) => (
                <div key={x.i} className={`cap-tag${selTag?.i === x.i ? " on" : ""}`} style={{ left: x.f * pps, width: Math.max(18, x.g.dur * pps) }}
                  onClick={(e) => { e.stopPropagation(); setSel({ kind: "tag", i: x.i }); setEditTag({ name: x.g.name, title: x.g.title, dur: x.g.dur }); seek(x.f + 0.5); }}>
                  {x.g.dur * pps > 50 && <span>{x.g.name}</span>}
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="cap-playhead" style={{ left: half }} aria-hidden />
        <div className="cap-labels"><span>Video</span><span style={{ top: 100 }}>Name tags</span></div>
      </div>

      {/* toolbar: what you can do right now */}
      <div className="cap-tools">
        {!sel && (<>
          <button className="tool" disabled={disabled} onClick={split}><Icon name="split" size={22} /><span>Split</span></button>
          <button className="tool" disabled={disabled || !segAt} onClick={() => segAt && setSel({ kind: "seg", a: segAt.a, b: segAt.b })}><Icon name="scissors" size={22} /><span>Select part</span></button>
          <button className="tool" disabled={disabled} onClick={addTag}><Icon name="text" size={22} /><span>Add name tag</span></button>
          <span className="hint">Scroll the timeline to move. <b>Split</b> where a part starts and ends, tap the part, then <b>Delete</b>.</span>
        </>)}
        {selSeg && (<>
          <span className="what">Part {short(selSeg.a)}–{short(selSeg.b)} <span className="dim">({short(selSeg.b - selSeg.a)})</span></span>
          {isRemoved(selSeg.a, selSeg.b)
            ? <button className="tool" disabled={disabled} onClick={() => restoreSeg(selSeg.a, selSeg.b)}><Icon name="undo" size={22} /><span>Restore</span></button>
            : <button className="tool danger-tool" disabled={disabled} onClick={() => deleteSeg(selSeg.a, selSeg.b)}><Icon name="trash" size={22} /><span>Delete</span></button>}
          <button className="tool" onClick={() => { seek(Math.max(0, selSeg.a - 1)); v.current?.play(); }}><Icon name="play" size={22} /><span>Play</span></button>
          {onExportPart && !isRemoved(selSeg.a, selSeg.b) && <button className="tool" onClick={() => onExportPart(+selSeg.a.toFixed(3), +selSeg.b.toFixed(3))}><Icon name="download" size={22} /><span>Download part</span></button>}
          <button className="tool" onClick={() => setSel(null)}><Icon name="check" size={22} /><span>Done</span></button>
        </>)}
        {selTag && editTag && (<>
          <input aria-label="Name" value={editTag.name} onChange={(e) => setEditTag({ ...editTag, name: e.target.value })} onBlur={() => patchTag(selTag.i, { name: editTag.name })} style={{ width: 170 }} />
          <input aria-label="Title line" placeholder="Title (optional)" value={editTag.title} onChange={(e) => setEditTag({ ...editTag, title: e.target.value })} onBlur={() => patchTag(selTag.i, { title: editTag.title })} style={{ width: 210 }} />
          <label className="row" style={{ gap: 4, margin: 0 }}><input aria-label="Seconds on screen" type="number" min={1.5} max={30} step={0.5} value={editTag.dur} style={{ width: 70 }}
            onChange={(e) => setEditTag({ ...editTag, dur: +e.target.value })} onBlur={() => patchTag(selTag.i, { dur: Math.max(1.5, editTag.dur || 5.5) })} />s</label>
          <button className="tool" onClick={() => { patchTag(selTag.i, { start: +toMaster(t, keep, fps).toFixed(3) }); }}><Icon name="move" size={22} /><span>Move here</span></button>
          <button className="tool" onClick={() => { v.current?.pause(); setPlacing({ x: selTag.g.x ?? 0.047, y: selTag.g.y ?? 0.75 }); }}><Icon name="move" size={22} /><span>Position</span></button>
          <button className="tool danger-tool" onClick={() => { remember(); onTags(tags.filter((_, j) => j !== selTag.i)); setSel(null); }}><Icon name="trash" size={22} /><span>Delete</span></button>
          <button className="tool" onClick={() => setSel(null)}><Icon name="check" size={22} /><span>Done</span></button>
        </>)}
      </div>
    </div>
  );
}
