"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Icon from "@/components/Icon";
import TagMock from "@/components/TagMock";
import type { Person, Removal } from "@/lib/types";
import type { Tag } from "@/components/VideoEditor";

type Keep = [number, number][];
export type Pick = { start: number; end: number; cam: string };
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
export default function CapEditor({ src, keep, fps, shots, removals, onRemovals, tags, onTags, people, tagStyle, onExportPart, disabled, storageKey, seekTo, cameras, picks, onPicks }: {
  cameras?: string[]; picks?: Pick[]; onPicks?: (p: Pick[]) => void;
  seekTo?: { t: number; n: number };                              // master time to jump to (from the transcript)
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
  const [tagPos, setTagPos] = useState<{ i: number; x: number; y: number } | null>(null);      // tag being dragged on the video
  const dragTagPos = useRef<{ dx: number; dy: number; moved: boolean } | null>(null);
  const [tagDrag, setTagDrag] = useState<{ i: number; mode: "move" | "dur"; x0: number; f0: number; d0: number; f: number; d: number } | null>(null);
  const [tool, setTool] = useState<"select" | "blade">("select");        // CapCut-style: Select (drag/trim) or Cut (blade)
  const [bladeAt, setBladeAt] = useState<number | null>(null);
  const [trim, setTrim] = useState<{ side: "L" | "R"; orig: number; cur: number; lo: number; hi: number; x0: number } | null>(null);
  const pan = useRef<{ x0: number; s0: number; moved: boolean } | null>(null);
  const justPanned = useRef(false);
  const userScroll = useRef(false);
  const [touched, setTouched] = useState<Set<number>>(new Set());     // tags changed here: drawn on the preview until the next render

  // splits are only a working aid: remembered in this browser
  useEffect(() => { try { setSplits(JSON.parse(localStorage.getItem(`splits:${storageKey}`) || "[]")); } catch { /* none */ } }, [storageKey]);
  useEffect(() => { try { localStorage.setItem(`splits:${storageKey}`, JSON.stringify(splits)); } catch { /* private mode */ } }, [splits, storageKey]);
  useEffect(() => {
    const ro = new ResizeObserver(() => { setW(scroller.current?.clientWidth ?? 900); setPw(preview.current?.clientWidth ?? 900); });
    if (scroller.current) ro.observe(scroller.current); if (preview.current) ro.observe(preview.current);
    return () => ro.disconnect();
  }, []);

  // removed parts on this video's own clock
  const removed0 = useMemo(() => removals.map((r, i) => ({ i, a: r.start != null ? toFinal(r.start, keep, fps) : null, b: r.end != null ? toFinal(r.end, keep, fps) : null }))
    .filter((x) => x.a != null && x.b != null && x.b! > x.a!) as { i: number; a: number; b: number }[], [removals, keep, fps]);
  const near = (x: number, y: number) => Math.abs(x - y) < 0.02;
  const removed = removed0, splitsEff = splits;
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

  useEffect(() => { if (!seekTo) return; const f = toFinal(seekTo.t, keep, fps); if (f != null) { seek(f); v.current?.play(); preview.current?.scrollIntoView({ behavior: "smooth", block: "center" }); } // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seekTo]);
  const seek = (x: number) => { const el = v.current; if (!el) return; el.currentTime = Math.max(0, Math.min(dur || x, x)); setT(el.currentTime); if (scroller.current) scroller.current.scrollLeft = el.currentTime * pps; };
  const onScroll = () => {
    if (!userScroll.current || !scroller.current || !v.current) return;
    const x = Math.max(0, Math.min(dur, scroller.current.scrollLeft / pps)); v.current.currentTime = x; setT(x);
  };
  const remember = () => setHistory((h) => [...h.slice(-30), { removals, tags, splits }]);
  const undo = () => { const last = history[history.length - 1]; if (!last) return; setHistory(history.slice(0, -1)); if (last.removals !== removals) onRemovals(last.removals); if (last.tags !== tags) onTags(last.tags); setSplits(last.splits); setSel(null); };

  // segments of the video track = between splits (and edges of removed parts)
  const bounds = useMemo(() => [...new Set([0, ...splitsEff, ...removed.flatMap((r) => [r.a, r.b]), dur].map((x) => +x.toFixed(2)))].map((x) => Math.min(x, dur)).filter((x) => x >= 0).sort((a, b) => a - b), [splitsEff, removed, dur]);
  const segs = bounds.slice(0, -1).map((a, i) => ({ a, b: bounds[i + 1] })).filter((s) => s.b - s.a > 0.05);
  const isRemoved = (a: number, b: number) => removed.some((r) => a >= r.a - 0.05 && b <= r.b + 0.05);
  const segAt = segs.find((s) => t >= s.a && t < s.b);

  // trim: drag either end of a part inward to cut that footage, or outward over a deleted stretch to bring it back
  function startTrim(e: React.PointerEvent, s0: { a: number; b: number }, side: "L" | "R") {
    e.stopPropagation(); e.preventDefault(); v.current?.pause(); setSel(null);
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const prev = removed.find((r) => near(r.b, s0.a)), next = removed.find((r) => near(r.a, s0.b));
    if (side === "L") setTrim({ side, orig: s0.a, cur: s0.a, lo: prev ? prev.a : s0.a, hi: s0.b - 0.2, x0: e.clientX });
    else setTrim({ side, orig: s0.b, cur: s0.b, lo: s0.a + 0.2, hi: next ? next.b : s0.b, x0: e.clientX });
  }
  function moveTrim(e: React.PointerEvent) {
    if (!trim) return;
    const raw = trim.orig + (e.clientX - trim.x0) / pps;
    const cur = Math.round(Math.min(trim.hi, Math.max(trim.lo, raw)) * fps) / fps;
    setTrim({ ...trim, cur }); if (v.current) { v.current.currentTime = cur; setT(cur); }
  }
  function endTrim() {
    if (!trim) return; const { side, orig, cur } = trim; setTrim(null);
    if (Math.abs(orig - cur) < 0.5 / fps) return;
    remember(); const M = (x: number) => +toMaster(x, keep, fps).toFixed(3);
    const cutting = side === "R" ? cur < orig : cur > orig;
    const touching = side === "R" ? removed0.find((r) => near(r.a, orig)) : removed0.find((r) => near(r.b, orig));
    let next = [...removals];
    if (touching) {                                   // grow or shrink the deleted stretch next to this edge
      const r = touching, gone = side === "R" ? cur >= r.b - 0.05 : cur <= r.a + 0.05;
      next = gone ? next.filter((_, i) => i !== r.i) : next.map((x, i) => (i !== r.i ? x : side === "R" ? { ...x, start: M(cur) } : { ...x, end: M(cur) }));
    } else if (cutting) {
      const [a, b] = side === "R" ? [cur, orig] : [orig, cur];
      next.push({ start: M(a), end: M(b), note: `Trimmed ${short(a)}–${short(b)}` });
    }
    onRemovals(next); seek(side === "R" ? Math.min(cur, orig) : Math.max(cur, orig));
  }
  function splitAt(x: number) {
    x = Math.round(Math.max(0, Math.min(dur, x)) * fps) / fps;
    if (x < 0.1 || x > dur - 0.1 || bounds.some((b) => Math.abs(b - x) < 0.1)) return;
    remember(); setSplits([...splits, +x.toFixed(3)]); setSel(null);
  }
  // keyboard: V select · B cut · Space play · Delete removes the selected part · Cmd/Ctrl+B split at playhead · Cmd/Ctrl+Z undo
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const tg = e.target as HTMLElement; if (tg && /INPUT|TEXTAREA|SELECT/.test(tg.tagName)) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); return; }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "b") { e.preventDefault(); split(); return; }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "v" || e.key === "V") setTool("select");
      else if (e.key === "b" || e.key === "B" || e.key === "c" || e.key === "C") setTool("blade");
      else if (e.key === " ") { e.preventDefault(); v.current?.paused ? v.current?.play() : v.current?.pause(); }
      else if ((e.key === "Delete" || e.key === "Backspace") && sel?.kind === "seg" && !isRemoved(sel.a, sel.b)) { e.preventDefault(); deleteSeg(sel.a, sel.b); }
    };
    window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k);
  });
  // drag a name tag along the timeline (or stretch its end)
  function startTagDrag(e: React.PointerEvent, i: number, f: number, d: number, mode: "move" | "dur") {
    e.stopPropagation(); v.current?.pause(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setTagDrag({ i, mode, x0: e.clientX, f0: f, d0: d, f, d });
  }
  function moveTagDrag(e: React.PointerEvent) {
    if (!tagDrag) return; const dx = (e.clientX - tagDrag.x0) / pps;
    if (tagDrag.mode === "move") { const f = Math.min(Math.max(0, dur - tagDrag.d0), Math.max(0, tagDrag.f0 + dx)); setTagDrag({ ...tagDrag, f }); seek(f + 0.3); }
    else setTagDrag({ ...tagDrag, d: Math.min(30, Math.max(1.5, tagDrag.d0 + dx)) });
  }
  function endTagDrag(e: React.PointerEvent) {
    if (!tagDrag) return; const g = tagDrag; setTagDrag(null);
    const moved = Math.abs(e.clientX - g.x0) > 4;
    if (!moved) { const x = tagRows.find((r) => r.i === g.i); if (x) { setSel({ kind: "tag", i: g.i }); setEditTag({ name: x.g.name, title: x.g.title, dur: x.g.dur }); seek(x.f + 0.5); } return; }
    if (g.mode === "move") patchTag(g.i, { start: +toMaster(g.f, keep, fps).toFixed(3) });
    else { patchTag(g.i, { dur: +g.d.toFixed(1) }); if (editTag && sel?.kind === "tag" && sel.i === g.i) setEditTag({ ...editTag, dur: +g.d.toFixed(1) }); }
    setSel({ kind: "tag", i: g.i });
  }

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
    onTags(next); setTouched((s) => new Set(s).add(next.length - 1)); setSel({ kind: "tag", i: next.length - 1 }); setEditTag({ name: p?.name ?? "Name", title: p?.title ?? "", dur: 5.5 });
  }
  const patchTag = (i: number, patch: Partial<Tag>) => { remember(); setTouched((s) => new Set(s).add(i)); onTags(tags.map((g, j) => (j === i ? { ...g, ...patch } : g))); };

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
  // where a tag sits on the frame: the user's spot, else where the engine put it, else its usual side
  const order = people.map((p) => p.slug);
  const spot = (g: Tag) => g.x != null && g.y != null ? { x: g.x, y: g.y, custom: true }
    : g.px != null && g.py != null ? { x: g.px, y: g.py, custom: false }
    : { x: order.indexOf(g.who) >= order.length / 2 ? 0.7 : 0.065, y: 0.824, custom: false };
  function startTagPos(e: React.PointerEvent, i: number, x: number, y: number) {
    e.stopPropagation(); v.current?.pause(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const r = e.currentTarget.getBoundingClientRect(); dragTagPos.current = { dx: e.clientX - r.left, dy: e.clientY - r.top, moved: false };
    setTagPos({ i, x, y });
  }
  function moveTagPos(e: React.PointerEvent) {
    if (!dragTagPos.current || !tagPos || !preview.current) return; const r = preview.current.getBoundingClientRect();
    dragTagPos.current.moved = true;
    setTagPos({ ...tagPos, x: Math.min(0.97, Math.max(0, (e.clientX - r.left - dragTagPos.current.dx) / r.width)), y: Math.min(0.95, Math.max(0, (e.clientY - r.top - dragTagPos.current.dy) / r.height)) });
  }
  function endTagPos() {
    const d = dragTagPos.current; dragTagPos.current = null; const p = tagPos; setTagPos(null);
    if (!p) return;
    if (d?.moved) patchTag(p.i, { x: +p.x.toFixed(4), y: +p.y.toFixed(4) });
    const x = tagRows.find((r) => r.i === p.i); if (x) { setSel({ kind: "tag", i: p.i }); setEditTag({ name: x.g.name, title: x.g.title, dur: x.g.dur }); }
  }

  return (
    <div className="cap">
      {/* preview */}
      <div className="cap-preview" onClick={() => (v.current?.paused ? v.current?.play() : v.current?.pause())}>
        <div ref={preview} className="cap-frame">
        <video ref={v} playsInline preload="metadata" src={src} style={{ width: "100%", aspectRatio: "16 / 9", display: "block", background: "#000" }} />
        {tagShown && (() => {
          const live = tagPos && tagPos.i === tagShown.i ? tagPos : null; const p = spot(tagShown.g);
          const fresh = touched.has(tagShown.i);           // changed in this session: not in the video yet, so draw it
          const known = p.custom || fresh || tagShown.g.px != null;     // older renders don't say where the tag landed: grab anywhere along its band
          const x = live ? live.x : p.x, y = live ? live.y : p.y;
          const on = sel?.kind === "tag" && sel.i === tagShown.i;
          const handlers = { onClick: (e: React.MouseEvent) => e.stopPropagation(), onPointerMove: moveTagPos, onPointerUp: endTagPos, onPointerCancel: endTagPos };
          return (<>
            {known ? (
              <div title="Drag to move this name tag" {...handlers} onPointerDown={(e) => startTagPos(e, tagShown.i, x, y)}
                className={`cap-tagpos${on ? " on" : ""}`} style={{ position: "absolute", left: `${x * 100}%`, top: `${y * 100}%`, touchAction: "none", cursor: live ? "grabbing" : "grab" }}>
                <div style={{ opacity: live || p.custom || fresh ? 1 : 0 }}><TagMock name={tagShown.g.name} sub={tagShown.g.title} st={tagStyle ?? {}} frameW={pw} /></div>
              </div>
            ) : (<>
              <div title="Drag the name tag to move it" {...handlers} className="cap-tagband" style={{ touchAction: "none", cursor: live ? "grabbing" : "grab" }}
                onPointerDown={(e) => { if (!preview.current) return; const r = preview.current.getBoundingClientRect();
                  e.stopPropagation(); v.current?.pause(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
                  dragTagPos.current = { dx: 0.06 * r.width, dy: 0.02 * r.height, moved: false };
                  setTagPos({ i: tagShown.i, x: Math.max(0, (e.clientX - r.left) / r.width - 0.06), y: Math.max(0, (e.clientY - r.top) / r.height - 0.02) }); }} />
              {live && <div className="cap-tagpos on" style={{ position: "absolute", left: `${x * 100}%`, top: `${y * 100}%`, pointerEvents: "none" }}>
                <TagMock name={tagShown.g.name} sub={tagShown.g.title} st={tagStyle ?? {}} frameW={pw} /></div>}
            </>)}
          </>);
        })()}
        </div>
        {tagPos && <div className="cap-flag" style={{ background: "rgba(255,209,102,.92)", color: "#111" }}>Let go to drop the name tag here</div>}
        {removed.some((r) => t >= r.a && t < r.b) && <div className="cap-flag">This part is deleted</div>}
      </div>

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
          onPointerDown={(e) => { userScroll.current = true; v.current?.pause();
            if (e.pointerType === "mouse" && tool === "select" && scroller.current) { pan.current = { x0: e.clientX, s0: scroller.current.scrollLeft, moved: false }; } }}
          onPointerMove={(e) => { const p = pan.current; if (!p || !scroller.current) return; const dx = e.clientX - p.x0;
            if (Math.abs(dx) > 4) { p.moved = true; scroller.current.scrollLeft = p.s0 - dx; } }}
          onPointerUp={() => { if (pan.current?.moved) { justPanned.current = true; setTimeout(() => { justPanned.current = false; }, 0); } pan.current = null; userScroll.current = false; }}
          onPointerLeave={() => { pan.current = null; setBladeAt(null); }}
          onWheel={() => { userScroll.current = true; v.current?.pause(); clearTimeout((scroller.current as unknown as { _t?: number })?._t); (scroller.current as unknown as { _t?: number })._t = window.setTimeout(() => { userScroll.current = false; }, 200); }}
          onTouchStart={() => { userScroll.current = true; v.current?.pause(); }} onTouchEnd={() => { setTimeout(() => { userScroll.current = false; }, 300); }}>
          <div className={`cap-content${tool === "blade" ? " blade" : ""}${pan.current?.moved ? " panning" : ""}`} style={{ position: "relative", width: dur * pps + W, height: 150 }}
            onPointerMove={(e) => { if (tool !== "blade") return; const r = e.currentTarget.getBoundingClientRect(); const x = (e.clientX - r.left - half) / pps; setBladeAt(x >= 0 && x <= dur ? x : null); }}
            onClick={(e) => { if (justPanned.current) return; const r = e.currentTarget.getBoundingClientRect(); const x = (e.clientX - r.left - half) / pps;
              if (tool === "blade") { splitAt(x); return; } seek(x); setSel(null); }}>
            {tool === "blade" && bladeAt != null && (
              <div className="cap-blade" style={{ left: half + bladeAt * pps }}><span>{tc(bladeAt)}</span></div>
            )}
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
                    onClick={(e) => { if (tool === "blade") return; e.stopPropagation(); if (justPanned.current) return; setSel(on ? null : { kind: "seg", a: s.a, b: s.b }); }}>
                    {!gone && shotBlocks.filter((q) => q.b > s.a && q.a < s.b).map((q, k) => (
                      <i key={k} style={{ left: (Math.max(q.a, s.a) - s.a) * pps, width: (Math.min(q.b, s.b) - Math.max(q.a, s.a)) * pps, background: camColor[q.c] }} />
                    ))}
                    {(s.b - s.a) * pps > 70 && <b>{gone ? "Deleted" : short(s.b - s.a)}</b>}
                    {!gone && (() => { const ma = toMaster(s.a, keep, fps), mb = toMaster(s.b, keep, fps);
                      const c = (picks ?? []).find((q) => q.start < mb - 0.05 && q.end > ma + 0.05)?.cam;
                      return c ? <span className="cap-cam-badge" title={`Camera ${c} (shows after Export)`}>Cam {c}</span> : null; })()}
                  </div>
                );
              })}
              {tool === "select" && segs.filter((q) => !isRemoved(q.a, q.b) && (q.b - q.a) * pps > 26).map((q) => (
                <span key={`t${q.a}`}>
                  <div className={`cap-trim L${trim?.side === "L" && near(trim.orig, q.a) ? " on" : ""}`} style={{ left: q.a * pps }} title="Drag to trim the start"
                    onClick={(e) => e.stopPropagation()} onPointerDown={(e) => startTrim(e, q, "L")} onPointerMove={moveTrim} onPointerUp={endTrim} onPointerCancel={endTrim}><i /></div>
                  <div className={`cap-trim R${trim?.side === "R" && near(trim.orig, q.b) ? " on" : ""}`} style={{ left: q.b * pps - 14 }} title="Drag to trim the end"
                    onClick={(e) => e.stopPropagation()} onPointerDown={(e) => startTrim(e, q, "R")} onPointerMove={moveTrim} onPointerUp={endTrim} onPointerCancel={endTrim}><i /></div>
                </span>
              ))}
              {trim && Math.abs(trim.cur - trim.orig) > 0.01 && (() => {
                const a = Math.min(trim.cur, trim.orig), b = Math.max(trim.cur, trim.orig);
                const cutting = trim.side === "R" ? trim.cur < trim.orig : trim.cur > trim.orig;
                return <div className={`cap-trimzone${cutting ? " cut" : " back"}`} style={{ left: a * pps, width: (b - a) * pps }}><span>{cutting ? "Cut" : "Bring back"} {short(b - a)}</span></div>;
              })()}
              {trim && <span className="cap-edge-time" style={{ left: trim.cur * pps }}>{tc(trim.cur)}</span>}
            </div>
            {/* name tag track */}
            <div className="cap-track tags" style={{ top: 98, left: half, width: dur * pps }}>
              {tagRows.map((x) => {
                const d = tagDrag && tagDrag.i === x.i ? tagDrag : null; const f = d ? d.f : x.f, len = d ? d.d : x.g.dur;
                return (
                  <div key={x.i} className={`cap-tag${selTag?.i === x.i || d ? " on" : ""}`} style={{ left: f * pps, width: Math.max(18, len * pps), touchAction: "none", cursor: d ? "grabbing" : "grab" }}
                    title="Drag to move · drag the right edge to make it longer"
                    onClick={(e) => e.stopPropagation()}
                    onPointerDown={(e) => startTagDrag(e, x.i, x.f, x.g.dur, "move")} onPointerMove={moveTagDrag} onPointerUp={endTagDrag} onPointerCancel={endTagDrag}>
                    {len * pps > 50 && <span>{x.g.name}</span>}
                    <em className="grip" onPointerDown={(e) => startTagDrag(e, x.i, x.f, x.g.dur, "dur")} onPointerMove={moveTagDrag} onPointerUp={endTagDrag} />
                  </div>
                );
              })}
            </div>
          </div>
        </div>
        <div className="cap-playhead" style={{ left: half }} aria-hidden />
        <div className="cap-labels"><span>Video</span><span style={{ top: 100 }}>Name tags</span></div>
      </div>

      {/* toolbar: what you can do right now */}
      <div className="cap-tools">
        <span className="cap-modes" role="radiogroup" aria-label="Tool">
          <button role="radio" aria-checked={tool === "select"} className={tool === "select" ? "on" : ""} onClick={() => setTool("select")} title="Select & trim (V)"><Icon name="pointer" size={20} /><span>Select</span></button>
          <button role="radio" aria-checked={tool === "blade"} className={tool === "blade" ? "on" : ""} disabled={disabled} onClick={() => { setTool("blade"); setSel(null); }} title="Cut (B)"><Icon name="scissors" size={20} /><span>Cut</span></button>
        </span>
        {!sel && (<>
          <button className="tool" disabled={disabled} onClick={split} title="Cut at the playhead (Ctrl/⌘ B)"><Icon name="split" size={22} /><span>Cut here</span></button>
          <button className="tool" disabled={disabled} onClick={addTag}><Icon name="text" size={22} /><span>Add name tag</span></button>
          <span className="hint">{tool === "blade"
            ? <><b>Cut tool:</b> click anywhere on the footage to cut it there. Switch back to <b>Select</b> (V) to pick a part and delete it.</>
            : <><b>Drag the footage</b> to move through it. <b>Drag either end</b> of a part to trim it. Tap a part, then <b>Delete</b>. Need a cut in the middle? Use the <b>Cut</b> tool (B).</>}</span>
        </>)}
        {selSeg && (<>
          <span className="what">Part {short(selSeg.a)}–{short(selSeg.b)} <span className="dim">({short(selSeg.b - selSeg.a)})</span></span>
          {cameras && cameras.length > 1 && onPicks && !isRemoved(selSeg.a, selSeg.b) && (() => {
            const ma = +toMaster(selSeg.a, keep, fps).toFixed(3), mb = +toMaster(selSeg.b, keep, fps).toFixed(3);
            const cur = (picks ?? []).find((q) => q.start < mb - 0.05 && q.end > ma + 0.05)?.cam ?? "";
            const set = (cam: string) => { remember(); onPicks([...(picks ?? []).filter((q) => !(q.start < mb && q.end > ma)), ...(cam ? [{ start: ma, end: mb, cam }] : [])]); };
            return (
              <span className="cap-cams" role="group" aria-label="Camera for this part">
                <span className="dim">Camera</span>
                {["", ...cameras].map((c) => <button key={c || "auto"} className={cur === c ? "on" : ""} disabled={disabled} onClick={() => set(c)}>{c || "Auto"}</button>)}
              </span>
            );
          })()}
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
          {selTag.g.x != null && <button className="tool" onClick={() => patchTag(selTag.i, { x: undefined, y: undefined })}><Icon name="undo" size={22} /><span>Auto spot</span></button>}
          <button className="tool danger-tool" onClick={() => { remember(); onTags(tags.filter((_, j) => j !== selTag.i)); setSel(null); }}><Icon name="trash" size={22} /><span>Delete</span></button>
          <button className="tool" onClick={() => setSel(null)}><Icon name="check" size={22} /><span>Done</span></button>
        </>)}
      </div>
    </div>
  );
}
