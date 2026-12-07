import { ImageResponse } from "next/og";
import { APP_TAGLINE, POWERED_BY } from "@/lib/brand";

export const runtime = "edge";
export const alt = "EpisodeOS";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const sq = (bg: string) => ({ width: 64, height: 64, borderRadius: 16, background: bg });

export default function OG() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", padding: 96, color: "#F5F5F7",
        backgroundColor: "#050505", backgroundImage: "radial-gradient(circle at 0% 0%, rgba(31,111,255,0.30), transparent 55%), radial-gradient(circle at 100% 100%, rgba(25,227,161,0.20), transparent 55%)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 36 }}>
          <div style={{ display: "flex", flexWrap: "wrap", width: 140, gap: 12 }}>
            <div style={sq("#19E3A1")} /><div style={sq("#1E1E24")} /><div style={sq("#1E1E24")} /><div style={sq("#1F6FFF")} />
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 18, fontSize: 104, fontWeight: 700, letterSpacing: -4 }}>
            Episode
            <div style={{ display: "flex", padding: "6px 22px", borderRadius: 999, fontSize: 48, color: "#050505", background: "linear-gradient(90deg, #1F6FFF, #19E3A1)" }}>OS</div>
          </div>
        </div>
        <div style={{ display: "flex", marginTop: 48, fontSize: 40, color: "#B8B8C0" }}>{APP_TAGLINE}</div>
        <div style={{ display: "flex", marginTop: 72, fontSize: 22, letterSpacing: 5, color: "#9A9AA5" }}>{`POWERED BY ${POWERED_BY.toUpperCase()}`}</div>
      </div>
    ),
    size,
  );
}
