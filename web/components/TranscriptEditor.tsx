"use client";
import { useMemo, useState } from "react";
import type { Person, Removal } from "@/lib/types";
import Icon from "./Icon";

export type Word = [number, number, string, string];   // [start, end, text, speaker slug or ""]

const tc = (s: number) => {
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = Math.floor(s % 60);
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(x).padStart(2, "0")}`;
};

/** Edit the episode by its transcript: tap the first and last word of anything to cut it; tap a cut to restore it. */
const FILLERS = new Set(["um", "uh", "umm", "uhh", "uhm", "erm", "er", "hmm", "hm", "mm", "mhm", "ah"]);
export const isFiller = (w: string) => FILLERS.has(w.toLowerCase().replace(/[^a-z]/g, ""));

export default function TranscriptEditor({ words, people, removals, onChange, disabled, onSeek }: {
  words: Word[]; people: Person[]; removals: Removal[]; onChange: (r: Removal[]) => void; disabled?: boolean;
  onSeek?: (masterTime: number) => void;
}) {
  const [anchor, setAnchor] = useState<number | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const timed = removals.filter((r) => r.start != null && r.end != null) as Required<Pick<Removal, "start" | "end">>[] & Removal[];
  const cutOf = (i: number) => {
    const mid = (words[i][0] + words[i][1]) / 2;
    return timed.findIndex((r) => mid >= r.start! && mid <= r.end!);
  };
  const name = (slug: string) => people.find((p) => p.slug === slug)?.name ?? "";

  // paragraphs: a new one when the speaker changes or after a long pause
  const paras = useMemo(() => {
    const out: { start: number; speaker: string; idx: number[] }[] = [];
    let spk = "";
    words.forEach((w, i) => {
      const s = w[3] || spk;
      const prev = out[out.length - 1];
      if (!prev || s !== prev.speaker || w[0] - words[i - 1][1] > 2.5) out.push({ start: w[0], speaker: s, idx: [i] });
      else prev.idx.push(i);
      spk = s;
    });
    return out;
  }, [words]);

  const lo = anchor !== null && focus !== null ? Math.min(anchor, focus) : anchor;
  const hi = anchor !== null && focus !== null ? Math.max(anchor, focus) : anchor;
  const selected = (i: number) => lo !== null && hi !== null && i >= lo && i <= hi;

  function tap(i: number) {
    if (disabled) return;
    const c = cutOf(i);
    if (c >= 0 && anchor === null) {                          // tap inside a cut: restore it
      onChange(removals.filter((r) => r !== timed[c])); return;
    }
    if (anchor === null || focus !== null) { setAnchor(i); setFocus(null); } else setFocus(i);
  }
  function cut() {
    if (lo === null || hi === null) return;
    const a = lo > 0 ? (words[lo - 1][1] + words[lo][0]) / 2 : Math.max(0, words[lo][0] - 0.1);   // cut lands in the pauses
    const b = hi + 1 < words.length ? (words[hi][1] + words[hi + 1][0]) / 2 : words[hi][1] + 0.2;
    const text = words.slice(lo, hi + 1).map((w) => w[2]).join(" ");
    onChange([...removals.filter((r) => !(r.start != null && r.start >= a && r.end! <= b)),
      { start: +a.toFixed(3), end: +b.toFixed(3), note: text.length > 80 ? text.slice(0, 77) + "…" : text }]);
    setAnchor(null); setFocus(null);
  }
  // one click: cut every "um"/"uh" (just the word, not the pause around it)
  const fillerCuts = useMemo(() => {
    const out: { start: number; end: number }[] = [];
    words.forEach((w, i) => {
      if (!isFiller(w[2])) return;
      const a = Math.max(i > 0 ? words[i - 1][1] : 0, w[0] - 0.04), b = Math.min(i + 1 < words.length ? words[i + 1][0] : w[1] + 0.1, w[1] + 0.04);
      const last = out[out.length - 1];
      if (last && a - last.end < 0.05) last.end = b; else out.push({ start: a, end: b });
    });
    return out.filter((c) => c.end - c.start >= 0.08);
  }, [words]);
  const fillerOn = removals.some((r) => (r.note ?? "").startsWith("filler"));
  function removeFillers() {
    const busy = (c: { start: number; end: number }) => timed.some((r) => c.start < r.end! && c.end > r.start!);
    onChange([...removals, ...fillerCuts.filter((c) => !busy(c)).map((c) => ({ start: +c.start.toFixed(3), end: +c.end.toFixed(3), note: "filler" }))]);
  }
  const removedSec = timed.reduce((s, r) => s + (r.end! - r.start!), 0);
  const q = query.trim().toLowerCase();
  const hits = q ? new Set(words.map((w, i) => (w[2].toLowerCase().replace(/[^a-z0-9']/g, "").includes(q.replace(/[^a-z0-9']/g, "")) ? i : -1)).filter((i) => i >= 0)) : null;

  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <input aria-label="Find in transcript" placeholder="Find a word or name…" value={query} onChange={(e) => setQuery(e.target.value)} style={{ flex: "1 1 220px", width: "auto" }} />
        {fillerOn
          ? <button className="ghost" disabled={disabled} onClick={() => onChange(removals.filter((r) => !(r.note ?? "").startsWith("filler")))}>Put back “um”s</button>
          : <button className="ghost" disabled={disabled || !fillerCuts.length} onClick={removeFillers} title={fillerCuts.length ? "" : "No “um” or “uh” found in this transcript"}>
              <Icon name="spark" size={16} />Remove {fillerCuts.length || ""} filler word{fillerCuts.length === 1 ? "" : "s"}</button>}
        <span className="muted" style={{ fontSize: 13 }}>
          {timed.length ? <>{timed.length} cut{timed.length > 1 ? "s" : ""} · <span className="mono">{tc(removedSec)}</span> removed</> : "No cuts yet"}
        </span>
      </div>
      <div style={{ maxHeight: 520, overflowY: "auto", padding: "4px 6px", border: "1px solid var(--line)", borderRadius: 14, background: "rgba(5,7,12,.5)", lineHeight: 1.9 }}>
        {paras.map((p, k) => (
          <p key={k} style={{ margin: "10px 0" }}>
            {onSeek
              ? <button className="quiet mono" title="Play from here" onClick={() => onSeek(p.start)} style={{ fontSize: 12, marginRight: 8, padding: "2px 6px", minHeight: 0 }}>▶ {tc(p.start)}</button>
              : <span className="mono dim" style={{ fontSize: 12, marginRight: 10 }}>{tc(p.start)}</span>}
            {p.speaker && <strong style={{ marginRight: 8, color: "#7DB8FF" }}>{name(p.speaker)}</strong>}
            {p.idx.map((i) => {
              const c = cutOf(i) >= 0, s = selected(i), h = hits?.has(i);
              return (
                <span key={i} role="button" tabIndex={0} onClick={() => tap(i)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && tap(i)}
                  title={c ? "Cut — tap to restore" : `${tc(words[i][0])}`}
                  style={{
                    cursor: disabled ? "default" : "pointer", padding: "1px 2px", borderRadius: 4,
                    fontStyle: isFiller(words[i][2]) ? "italic" : undefined,
                    textDecoration: c ? "line-through" : "none", color: c ? "var(--bad)" : undefined, opacity: c ? 0.6 : 1,
                    background: s ? "rgba(47,139,255,.35)" : h ? "rgba(250,204,21,.25)" : "transparent",
                  }}>{words[i][2]} </span>
              );
            })}
          </p>
        ))}
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        {anchor !== null ? (<>
          <span className="muted" style={{ fontSize: 13 }}>{focus === null ? "Now tap the last word to cut" : `${hi! - lo! + 1} words selected`}</span>
          <button className="ghost" disabled={focus === null} onClick={cut} style={{ borderColor: "var(--bad)", color: "var(--bad)" }}><Icon name="scissors" size={16} />Cut selection</button>
          <button className="quiet" onClick={() => { setAnchor(null); setFocus(null); }}>Clear</button>
        </>) : <span className="dim" style={{ fontSize: 13 }}>Tap the first word of a part to remove, then the last word. Tap struck-through text to restore it.</span>}
      </div>
    </div>
  );
}
