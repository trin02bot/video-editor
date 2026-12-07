"use client";
import { useState } from "react";
import Icon from "@/components/Icon";

/** "Download all clips": the zip the editor made, or (older episodes) one built here in the browser. */
export default function DownloadAll({ zipUrl, files, name, label = "Download all clips (.zip)", suffix = "Clips" }: { zipUrl?: string; files: { url: string; name: string }[]; name: string; label?: string; suffix?: string }) {
  const [pct, setPct] = useState<number | null>(null); const [err, setErr] = useState("");
  if (zipUrl) return <a className="btn dl primary" href={zipUrl}><Icon name="download" size={16} />{label}</a>;
  async function build() {
    setErr(""); setPct(0);
    try {
      const { zipSync } = await import("fflate");
      const out: Record<string, [Uint8Array, { level: 0 }]> = {};
      for (const [i, f] of files.entries()) {
        const r = await fetch(f.url); if (!r.ok) throw new Error(`couldn't fetch ${f.name}`);
        out[f.name] = [new Uint8Array(await r.arrayBuffer()), { level: 0 }];
        setPct(((i + 1) / files.length) * 100);
      }
      const blob = new Blob([zipSync(out)], { type: "application/zip" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${name}_${suffix}.zip`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    setPct(null);
  }
  return (
    <span className="row" style={{ gap: 8 }}>
      <button className="dl primary" onClick={build} disabled={pct != null || !files.length}><Icon name="download" size={16} />{pct != null ? `Zipping… ${pct.toFixed(0)}%` : label}</button>
      {err && <span className="bad" style={{ fontSize: 13 }}>{err}</span>}
    </span>
  );
}
