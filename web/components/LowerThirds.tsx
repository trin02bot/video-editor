"use client";
import { useEffect, useRef, useState } from "react";
import TagMock from "@/components/TagMock";
import type { Person } from "@/lib/types";

export type LTStyle = { on?: boolean; name_color?: string; accent?: string; sub_color?: string; box?: string; box_opacity?: number; position?: string; x?: number; y?: number };

const PRESETS: { label: string; s: LTStyle }[] = [
  { label: "Classic", s: { name_color: "#FFFFFF", accent: "", sub_color: "", box: "#0C0C0E", box_opacity: 0.78 } },
  { label: "Gold", s: { name_color: "#FFFFFF", accent: "#D4AF37", sub_color: "#D4AF37", box: "#111111", box_opacity: 0.8 } },
  { label: "Light", s: { name_color: "#111111", accent: "#7A4DFF", sub_color: "#7A4DFF", box: "#FFFFFF", box_opacity: 0.92 } },
  { label: "Purple", s: { name_color: "#FFFFFF", accent: "#C8A2FF", sub_color: "#E5D4FF", box: "#2A0F4A", box_opacity: 0.85 } },
];

export default function LowerThirds({ style, brandAccent, people, showName, guestSub, onStyle, onTitle, hidePeople }: {
  style: LTStyle; brandAccent: string; people: Person[]; showName: string; guestSub: string;
  onStyle: (s: LTStyle) => void; onTitle: (p: Person, title: string) => void; hidePeople?: boolean;
}) {
  const s = { on: true, name_color: "#FFFFFF", box: "#0C0C0E", box_opacity: 0.78, position: "auto", ...style };
  const accent = s.accent || brandAccent || "#2F8BFF"; const sub = s.sub_color || accent;
  const [titles, setTitles] = useState<Record<string, string>>({});
  const box = useRef<HTMLDivElement>(null); const drag = useRef<{ dx: number; dy: number } | null>(null);
  const [spot, setSpot] = useState<{ x: number; y: number } | null>(null);
  const [pw, setPw] = useState(560);
  useEffect(() => { const el = box.current; if (!el) return; const ro = new ResizeObserver(() => setPw(el.clientWidth)); ro.observe(el); return () => ro.disconnect(); }, []);
  const set = (patch: LTStyle) => onStyle({ ...style, ...patch });
  const subFor = (p: Person) => (titles[p.id] ?? p.title) || (p.role === "host" ? `Host · ${showName}` : guestSub || showName);
  const hex = (h: string, a: number) => { const n = parseInt(h.replace("#", ""), 16); return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`; };
  const color = (label: string, key: keyof LTStyle, val: string) => (
    <label style={{ display: "flex", alignItems: "center", gap: 8, margin: 0 }}>
      <input type="color" value={val} onChange={(e) => set({ [key]: e.target.value })} aria-label={label}
        style={{ width: 36, height: 30, padding: 0, border: "none", background: "none" }} />
      <span style={{ fontSize: 14 }}>{label}</span>
    </label>
  );
  const sample = people[0];
  return (
    <div>
      <label className="row" style={{ gap: 8, margin: "0 0 12px" }}>
        <input type="checkbox" checked={s.on !== false} onChange={(e) => set({ on: e.target.checked })} style={{ width: "auto" }} />
        Show name lower thirds in the full episode (when each person first speaks, and again after 15 minutes)
      </label>
      {/* live preview at true proportions; in "My own spot" mode the tag can be dragged */}
      <div ref={box} style={{ position: "relative", aspectRatio: "16 / 9", maxWidth: 560, borderRadius: 12, overflow: "hidden", touchAction: "none",
        background: "linear-gradient(135deg,#3a3f4a,#1b1d22)", opacity: s.on === false ? 0.4 : 1 }}
        onPointerMove={(e) => {
          if (!drag.current || !box.current) return;
          const r = box.current.getBoundingClientRect();
          setSpot({ x: Math.min(0.97, Math.max(0, (e.clientX - r.left - drag.current.dx) / r.width)), y: Math.min(0.95, Math.max(0, (e.clientY - r.top - drag.current.dy) / r.height)) });
        }}
        onPointerUp={() => { if (drag.current && spot) set({ x: +spot.x.toFixed(4), y: +spot.y.toFixed(4) }); drag.current = null; }}>
        {sample && (
          <div style={s.position === "custom"
            ? { position: "absolute", left: `${(spot?.x ?? s.x ?? 0.047) * 100}%`, top: `${(spot?.y ?? s.y ?? 0.75) * 100}%`, cursor: "move", outline: "1px dashed rgba(255,209,102,.8)", outlineOffset: 2 }
            : { position: "absolute", top: `${(1 - 190 / 1080) * 100}%`, [s.position === "right" ? "right" : "left"]: s.position === "auto" ? "22%" : "3.6%" }}
            onPointerDown={(e) => {
              if (s.position !== "custom") return;
              box.current!.setPointerCapture(e.pointerId);
              const r = e.currentTarget.getBoundingClientRect(); drag.current = { dx: e.clientX - r.left, dy: e.clientY - r.top };
            }}>
            <TagMock name={sample.name} sub={subFor(sample)} st={{ ...s, accent, sub_color: sub }} frameW={pw} />
          </div>
        )}
      </div>
      {s.position === "custom" && <p className="dim" style={{ fontSize: 13, margin: "6px 0 0" }}>Drag the tag in the preview. Every name tag goes there, unless you place one yourself on the Edit video page.</p>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 12 }}>
        {PRESETS.map((pr) => <button key={pr.label} className="ghost" onClick={() => set(pr.s)}>{pr.label}</button>)}
      </div>
      <div className="row" style={{ gap: 18, flexWrap: "wrap", marginTop: 12 }}>
        {color("Name", "name_color", s.name_color)}
        {color("Accent bar", "accent", accent)}
        {color("Title line", "sub_color", sub)}
        {color("Background", "box", s.box)}
        <label style={{ display: "flex", alignItems: "center", gap: 8, margin: 0 }}>
          <span style={{ fontSize: 14 }}>Opacity</span>
          <input type="range" min={0.3} max={1} step={0.05} value={Number(s.box_opacity)} onChange={(e) => set({ box_opacity: +e.target.value })} style={{ width: 110 }} />
        </label>
        <label style={{ display: "flex", alignItems: "center", gap: 8, margin: 0 }}>
          <span style={{ fontSize: 14 }}>Placement</span>
          <select value={s.position} onChange={(e) => set({ position: e.target.value })} style={{ width: "auto" }}>
            <option value="auto">Under the person (like TV)</option><option value="left">Always left</option><option value="right">Always right</option>
            <option value="custom">My own spot (drag it)</option>
          </select>
        </label>
      </div>
      {!hidePeople && <div style={{ marginTop: 16 }}>
        <strong style={{ fontSize: 14 }}>Names and titles</strong>
        {people.map((p) => (
          <div key={p.id} className="row" style={{ gap: 10, marginTop: 8, flexWrap: "wrap" }}>
            <span style={{ minWidth: 150 }}>{p.name}</span>
            <input aria-label={`Title under ${p.name}`} style={{ flex: "1 1 240px", width: "auto" }} value={titles[p.id] ?? p.title ?? ""}
              placeholder={p.role === "host" ? `Host · ${showName}` : guestSub || showName}
              onChange={(e) => setTitles({ ...titles, [p.id]: e.target.value })} onBlur={(e) => onTitle(p, e.target.value)} />
          </div>
        ))}
        <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>The same names and colors are used on the vertical clips. Changes show after “Update edit” (only the shots with a name tag are re-rendered).</p>
      </div>}
    </div>
  );
}