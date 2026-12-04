"use client";
import { useMemo, useState } from "react";
import Icon from "@/components/Icon";

/** Copy button that confirms for a moment. */
export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button className="ghost" type="button" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* clipboard blocked */ }
    }}>
      <Icon name={done ? "check" : "copy"} size={16} />{done ? "Copied" : label}
    </button>
  );
}

/** "--- SHORT 3: Headline ---\ncaption..." -> {3: caption} */
export function parsePostCaptions(t: string): Record<number, { headline: string; text: string }> {
  const out: Record<number, { headline: string; text: string }> = {};
  const re = /---\s*SHORT\s+(\d+):\s*(.*?)\s*---\n([\s\S]*?)(?=\n---\s*SHORT\s+\d+:|$)/g;
  for (const m of t.matchAll(re)) out[+m[1]] = { headline: m[2], text: m[3].trim() };
  return out;
}

const box: React.CSSProperties = { maxHeight: 460, overflowY: "auto", marginTop: 12, paddingRight: 6 };

/** Transcript: "[mm:ss] Name: words" paragraphs, searchable. */
export function TranscriptView({ text, download }: { text: string; download?: string }) {
  const [q, setQ] = useState("");
  const { head, paras } = useMemo(() => {
    const lines = text.split("\n");
    const paras: { t: string; who: string; say: string }[] = []; const head: string[] = [];
    for (const l of lines) {
      const m = l.match(/^\[([\d:]+)\]\s*([^:]+):\s*(.*)$/);
      if (m) paras.push({ t: m[1], who: m[2], say: m[3] });
      else if (!paras.length && l.trim()) head.push(l.trim());
    }
    return { head, paras };
  }, [text]);
  const shown = q ? paras.filter((p) => (p.say + " " + p.who).toLowerCase().includes(q.toLowerCase())) : paras;
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        <strong>Transcript</strong>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <input aria-label="Search the transcript" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 160 }} />
          <CopyButton text={text} />
          {download && <a className="btn ghost" href={download}><Icon name="download" size={16} />Download</a>}
        </div>
      </div>
      {head.length > 0 && <div className="dim" style={{ fontSize: 13, marginTop: 6 }}>{head.join(" · ")}</div>}
      <div style={box}>
        {shown.map((p, i) => (
          <p key={i} style={{ margin: "0 0 14px", lineHeight: 1.55 }}>
            <span className="mono dim" style={{ fontSize: 12, marginRight: 8 }}>{p.t}</span>
            <strong>{p.who}</strong><br />{p.say}
          </p>
        ))}
        {!shown.length && <p className="muted">No matches.</p>}
      </div>
    </div>
  );
}

/** SRT captions as a readable list of timed lines. */
export function CaptionsView({ text, download }: { text: string; download?: string }) {
  const cues = useMemo(() => text.replace(/\r/g, "").split(/\n\s*\n/).map((b) => {
    const l = b.trim().split("\n"); const tm = l.find((x) => x.includes("-->")) ?? "";
    return { start: tm.split("-->")[0]?.trim().replace(/,\d+$/, "").replace(/^00:/, ""), text: l.slice(l.indexOf(tm) + 1).join(" ") };
  }).filter((c) => c.text), [text]);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        <strong>Captions <span className="dim" style={{ fontWeight: 400, fontSize: 13 }}>· {cues.length} lines, upload to YouTube as .srt</span></strong>
        <div className="row" style={{ gap: 8 }}>
          <CopyButton text={text} label="Copy .srt" />
          {download && <a className="btn ghost" href={download}><Icon name="download" size={16} />Download .srt</a>}
        </div>
      </div>
      <div style={box}>
        {cues.map((c, i) => (
          <div key={i} className="row" style={{ gap: 12, alignItems: "baseline", padding: "4px 0" }}>
            <span className="mono dim" style={{ fontSize: 12, minWidth: 64 }}>{c.start}</span><span>{c.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
