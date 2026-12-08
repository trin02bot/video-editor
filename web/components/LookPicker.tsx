"use client";
import { useEffect, useState } from "react";

/** Color look for the episode. Each tile shows the look on this show's own footage once the camera check has run.
 *  Keep in step with engine/studio/luts.py. */
export const LOOKS: { id: string; name: string; desc: string; swatch: string }[] = [
  { id: "original", name: "Original", desc: "No color changes at all. Exactly as your cameras shot it.", swatch: "linear-gradient(135deg,#8a8f98,#c9ccd2)" },
  { id: "natural", name: "Natural", desc: "Cameras matched to each other and exposure fixed. No look added.", swatch: "linear-gradient(135deg,#9c8b7d,#d9cfc4)" },
  { id: "studio", name: "Daytime Studio", desc: "Bright, clean and flattering. The look of a daytime talk show set.", swatch: "linear-gradient(135deg,#c9a184,#f4ebe2)" },
  { id: "late_night", name: "Late Night", desc: "Deeper blacks, rich color, warm faces. A network late-night show.", swatch: "linear-gradient(135deg,#101a2e,#b5703f)" },
  { id: "cinematic", name: "Cinematic", desc: "Soft film contrast with cool shadows and warm skin.", swatch: "linear-gradient(135deg,#1f3b45,#d39a6a)" },
  { id: "warm", name: "Warm Interview", desc: "Golden and soft, like a sit-down interview special.", swatch: "linear-gradient(135deg,#6b4a2a,#f0c98e)" },
  { id: "clean", name: "Clean & Bright", desc: "Neutral, crisp and true to life. A modern video podcast.", swatch: "linear-gradient(135deg,#7d8794,#f1f3f5)" },
  { id: "documentary", name: "Documentary", desc: "Muted, gentle and serious. A long-form documentary.", swatch: "linear-gradient(135deg,#4c5552,#b9b6a8)" },
  { id: "mono", name: "Black & White", desc: "Rich black and white with real contrast.", swatch: "linear-gradient(135deg,#111,#ddd)" },
];
const OLD: Record<string, string> = { punchy: "late_night", none: "natural" };
export const lookLabel = (id?: string) => LOOKS.find((l) => l.id === (OLD[id ?? ""] ?? id ?? "cinematic"))?.name ?? "Cinematic";

export default function LookPicker({ value, strength, previews, disabled, onChange, onPreview }: {
  value?: string; strength?: number; previews: Record<string, string>; disabled?: boolean;
  onChange: (look: string, strength: number) => void; onPreview?: () => void;
}) {
  const cur = OLD[value ?? ""] ?? value ?? "cinematic";
  const [s, setS] = useState(Math.round((strength ?? 1) * 100));
  useEffect(() => setS(Math.round((strength ?? 1) * 100)), [strength]);
  const hasLook = cur !== "original" && cur !== "natural";
  const has = Object.keys(previews).length > 0;
  const sel = LOOKS.find((l) => l.id === cur);
  return (
    <div className="look-picker">
      <div className="look-grid" role="radiogroup" aria-label="Color look">
        {LOOKS.map((l) => {
          // "natural" is "original" plus camera matching: show the original still for it
          const img = previews[l.id] ?? (l.id === "natural" ? previews.original : undefined);
          return (
            <button key={l.id} type="button" role="radio" aria-checked={cur === l.id} disabled={disabled}
              className={`look-tile${cur === l.id ? " on" : ""}`} onClick={() => onChange(l.id, s / 100)} title={l.desc}>
              <span className="look-img" style={img ? { backgroundImage: `url(${img})` } : { background: l.swatch }}>
                {img && cur === l.id && s < 100 && previews.original && l.id !== "original" && l.id !== "natural" &&
                  <span className="look-under" style={{ backgroundImage: `url(${previews.original})`, opacity: 1 - s / 100 }} />}
              </span>
              <span className="look-name">{l.name}</span>
            </button>
          );
        })}
      </div>
      {sel && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>{sel.desc}</p>}
      {hasLook && (
        <div className="row" style={{ gap: 12, marginTop: 10, alignItems: "center" }}>
          <label htmlFor="look-strength" style={{ margin: 0, whiteSpace: "nowrap" }}>Strength</label>
          <input id="look-strength" type="range" min={20} max={100} step={10} value={s} disabled={disabled}
            onChange={(e) => setS(+e.target.value)} onPointerUp={() => onChange(cur, s / 100)} onKeyUp={() => onChange(cur, s / 100)}
            onBlur={() => s / 100 !== (strength ?? 1) && onChange(cur, s / 100)} style={{ flex: 1, maxWidth: 260 }} />
          <span className="mono-s dim" style={{ width: 40 }}>{s}%</span>
        </div>
      )}
      {!has && onPreview && (
        <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>
          <button type="button" disabled={disabled} onClick={onPreview} style={{ background: "none", border: 0, padding: 0, color: "var(--blue)", cursor: "pointer", font: "inherit", textDecoration: "underline" }}>See each look on your footage</button> (takes about a minute)
        </p>
      )}
    </div>
  );
}
