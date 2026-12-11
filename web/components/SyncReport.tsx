"use client";
import type { Job } from "@/lib/types";

type Row = { file: string; ok: boolean; note: string };

/** Reads the sync lines of the latest edit's log: each recording lined up or left out, plus the final checks. */
export function syncReport(jobs: Job[]) {
  // newest first in `jobs`: the latest run decides the final checks; every run's sync lines, oldest first, build the file list
  const runs = jobs.filter((x) => (x.kind === "full" || x.kind === "redo") && x.status === "done" && (x.log ?? []).some((l) => String(l).startsWith("sync")));
  const j = runs[0];
  if (!j) return null;
  const log = runs.slice().reverse().flatMap((x) => (x.log ?? []).map(String));
  const rows: Row[] = [];
  let cur: Row | null = null;
  for (const l of log) {
    const pic = l.match(/^sync: lining up (.+) by its picture/);
    if (pic) { cur = { file: pic[1], ok: false, note: "Couldn't be lined up by sound or picture" }; rows.push(cur); continue; }
    if (cur && /lined up by picture/.test(l)) { cur.ok = true; cur.note = "Lined up by picture (this camera has no usable sound)"; continue; }
    const m = l.match(/^sync: (?:re-checking )?(.+)$/);
    if (m && !l.startsWith("sync: master") && !l.startsWith("sync check") && !l.startsWith("sync: every")) {
      cur = { file: m[1], ok: true, note: "Lined up" }; rows.push(cur); continue;
    }
    if (!cur) continue;
    const r = l.match(/worst residual ([\d.]+|nan) ms/);
    if (r) {
      const ms = parseFloat(r[1]);
      if (!isFinite(ms) || ms > 60) { cur.ok = false; cur.note = "Couldn't be lined up"; }
      else cur.note = `Lined up (within ${ms < 1 ? "1" : Math.round(ms)} ms)`;
      const u = l.match(/usable ([\d.]+)-([\d.]+) min/);
      if (u && cur.ok) cur.note += `, used from ${u[1]} to ${u[2]} min of the recording`;
    }
    if (/left out of the edit|could not be lined up|could not find/.test(l)) { cur.ok = false; cur.note = "Left out: it couldn't be lined up with the cameras"; }
  }
  // a file re-checked later replaces its first result
  const byFile = new Map<string, Row>(); rows.forEach((r) => byFile.set(r.file, r));
  const checks = (j.log ?? []).map(String).filter((l) => l.startsWith("sync check:")).map((l) => ({ ok: !/FAILED/.test(l), text: l.replace(/^sync check: /, "") }));
  const fallback = (j.log ?? []).map(String).some((l) => l.includes("failed the sync check"));
  return { rows: [...byFile.values()], checks, fallback, jobId: j.id };
}

export default function SyncReport({ jobs, disabled, onFix }: { jobs: Job[]; disabled?: boolean; onFix: () => void }) {
  const r = syncReport(jobs);
  if (!r || (!r.rows.length && !r.checks.length)) return null;
  const bad = r.rows.some((x) => !x.ok) || r.fallback || r.checks.some((c) => !c.ok);
  return (
    <div>
      <label>Sound sync</label>
      <ul style={{ listStyle: "none", padding: 0, margin: "4px 0 0", display: "grid", gap: 6 }}>
        {r.rows.map((x) => (
          <li key={x.file} style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 14 }}>
            <span aria-hidden style={{ color: x.ok ? "var(--green)" : "#f0a040", fontWeight: 700 }}>{x.ok ? "✓" : "!"}</span>
            <span><strong style={{ fontWeight: 600 }}>{x.file}</strong> <span className="dim">· {x.note}</span></span>
          </li>
        ))}
        {r.checks.map((c, i) => (
          <li key={i} style={{ display: "flex", gap: 8, alignItems: "baseline", fontSize: 14 }}>
            <span aria-hidden style={{ color: c.ok ? "var(--green)" : "#f0a040", fontWeight: 700 }}>{c.ok ? "✓" : "!"}</span>
            <span className="dim">Final check: {c.text.replace(/ - /, ": ")}</span>
          </li>
        ))}
      </ul>
      {r.fallback && <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>The mixed sound didn't pass the final check, so this version uses the main camera's sound. It's always in sync.</p>}
      <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>
        {bad ? "Something didn't line up. " : "Sound out of sync anywhere? "}
        <button type="button" disabled={disabled} onClick={onFix}
          style={{ background: "none", border: 0, padding: 0, color: "var(--blue)", cursor: "pointer", font: "inherit", textDecoration: "underline" }}>
          Re-check sound sync</button> re-lines up the recordings and re-renders. Your edit stays the same.
      </p>
    </div>
  );
}
