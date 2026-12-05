"use client";
/** Pick how captions look on the clips. Each tile is a live mock of the style in the show's color. */
export const CAPTION_STYLES: { id: string; label: string }[] = [
  { id: "pop", label: "Pop" }, { id: "karaoke", label: "Karaoke" }, { id: "bold", label: "Bold block" },
  { id: "boxed", label: "Boxed" }, { id: "minimal", label: "Minimal" }, { id: "word", label: "One word" },
];

function Mock({ id, accent }: { id: string; accent: string }) {
  const out = "0 0 2px #000, 0 0 4px #000, 2px 2px 0 #000";
  const base: React.CSSProperties = { fontFamily: "var(--f-head, Inter), Inter, sans-serif", fontWeight: 900, color: "#fff", fontSize: 15, lineHeight: 1.1 };
  switch (id) {
    case "karaoke": return <span style={{ ...base, fontWeight: 800, textShadow: out }}><span style={{ color: accent }}>Nobody tells</span> you this</span>;
    case "bold": return <span style={{ ...base, background: accent, padding: "3px 6px", textTransform: "uppercase" }}>NOBODY <span style={{ color: "#FFE500" }}>TELLS</span></span>;
    case "boxed": return <span style={{ ...base, fontWeight: 700, background: "rgba(0,0,0,.78)", padding: "3px 7px", fontSize: 14 }}>Nobody <span style={{ color: accent }}>tells</span> you</span>;
    case "minimal": return <span style={{ ...base, fontWeight: 600, fontSize: 12, textShadow: "0 1px 3px rgba(0,0,0,.8)" }}>Nobody tells you this</span>;
    case "word": return <span style={{ ...base, fontSize: 22, textShadow: out }}>TELLS</span>;
    default: return <span style={{ ...base, textShadow: out }}>Nobody <span style={{ color: accent, fontSize: 17 }}>tells</span> you</span>;
  }
}

export default function CaptionStyles({ value, accent, onChange }: { value?: string; accent: string; onChange: (v: string) => void }) {
  const cur = value || "pop";
  return (
    <div className="capstyles" role="radiogroup" aria-label="Caption style for clips">
      {CAPTION_STYLES.map((s) => (
        <button key={s.id} type="button" role="radio" aria-checked={cur === s.id} className={cur === s.id ? "on" : ""} onClick={() => onChange(s.id)}>
          <span className="phone"><Mock id={s.id} accent={accent} /></span>
          <span className="lbl">{s.label}</span>
        </button>
      ))}
    </div>
  );
}
