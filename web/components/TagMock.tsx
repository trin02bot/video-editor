"use client";
/** Lower-third drawn at the real proportions of the rendered one (sized from the frame width). */
export default function TagMock({ name, sub, st, frameW, style }: {
  name: string; sub: string; frameW: number; style?: React.CSSProperties;
  st: { name_color?: string; accent?: string; sub_color?: string; box?: string; box_opacity?: number };
}) {
  const k = frameW / 1920;
  const hex = (h: string, a: number) => { const n = parseInt((h || "#0C0C0E").replace("#", ""), 16); return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`; };
  return (
    <div style={{ display: "flex", borderRadius: 6 * k, overflow: "hidden", background: hex(st.box ?? "#0C0C0E", Number(st.box_opacity ?? 0.78)), ...style }}>
      <div style={{ width: Math.max(2, 5 * k), background: st.accent || "#3B8BFF" }} />
      <div style={{ padding: `${9 * k}px ${18 * k}px ${8 * k}px` }}>
        <div style={{ color: st.name_color || "#fff", fontWeight: 800, fontSize: 34 * k, lineHeight: `${44 * k}px`, whiteSpace: "nowrap" }}>{name}</div>
        {sub && <div style={{ color: st.sub_color || st.accent || "#3B8BFF", fontWeight: 600, fontSize: 19 * k, lineHeight: `${24 * k}px`, marginTop: 6 * k, letterSpacing: ".02em", textTransform: "uppercase", whiteSpace: "nowrap" }}>{sub}</div>}
      </div>
    </div>
  );
}
