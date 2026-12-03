import type { Job } from "@/lib/types";
import Icon from "./Icon";

const STEPS: { label: string; stages: string[] }[] = [
  { label: "Sync cameras & sound", stages: ["sync"] },
  { label: "Transcribe every word", stages: ["transcribe"] },
  { label: "Track faces & speakers", stages: ["faces", "speakers"] },
  { label: "Switch cameras by speaker", stages: ["edit"] },
  { label: "Match color & clean audio", stages: ["color", "audio"] },
  { label: "Render the episode", stages: ["episode", "parts"] },
  { label: "Captions & transcript", stages: ["transcript"] },
  { label: "Build the trailer", stages: ["trailer"] },
  { label: "Cut shorts & write captions", stages: ["shorts", "post_captions"] },
];

/** "ShowRunner AI is working on your show": gradient progress ring + live step checklist. */
export default function Processing({ job }: { job: Job }) {
  const pct = Math.round((job.progress ?? 0) * 100);
  const running = job.status === "running" || job.status === "queued";
  const cur = STEPS.findIndex((s) => s.stages.includes(job.stage ?? ""));
  const R = 52, C = 2 * Math.PI * R;
  const title = job.kind === "inspect" ? "Detecting faces on every camera"
    : job.status === "queued" ? "Starting up the edit bay…"
    : job.status === "done" ? "Your show is ready" : job.status === "failed" ? "Something went wrong" : "ShowRunner AI is editing your show";
  return (
    <div className="card" style={{ display: "flex", flexWrap: "wrap", gap: 28, alignItems: "center", padding: 24 }}>
      <div style={{ position: "relative", width: 132, height: 132, flex: "0 0 auto" }} role="progressbar" aria-label="Processing progress" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <svg width="132" height="132" viewBox="0 0 132 132" aria-hidden="true" style={{ transform: "rotate(-90deg)" }}>
          <defs><linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#1E90FF" /><stop offset=".5" stopColor="#00E5FF" /><stop offset="1" stopColor="#2BFFB0" /></linearGradient></defs>
          <circle cx="66" cy="66" r={R} stroke="rgba(0,229,255,0.12)" strokeWidth="9" fill="none" />
          <circle cx="66" cy="66" r={R} stroke={job.status === "failed" ? "#FF4D6D" : "url(#ring)"} strokeWidth="9" fill="none" strokeLinecap="round"
            strokeDasharray={C} strokeDashoffset={C * (1 - (job.progress ?? 0))} style={{ transition: "stroke-dashoffset .6s", filter: "drop-shadow(0 0 6px rgba(0,229,255,.6))" }} />
        </svg>
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center" }}>
          <span className="mono" style={{ fontSize: 26, fontWeight: 600 }}>{pct}%</span>
        </div>
      </div>
      <div style={{ flex: "1 1 320px", minWidth: 0 }}>
        <div className="row" style={{ gap: 14 }}>
          <div className="eyebrow">{job.kind === "preview" ? "Preview" : job.kind === "inspect" ? "Camera check" : "Full edit"}</div>
          {running && <span className="wave" aria-hidden="true" style={{ height: 18 }}>{Array.from({ length: 10 }).map((_, i) => <i key={i} />)}</span>}
        </div>
        <h3 style={{ fontSize: 20, margin: "6px 0 12px" }}>{title}</h3>
        {job.kind !== "inspect" && (
          <ol style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: "6px 18px" }}>
            {STEPS.map((s, i) => {
              const done = job.status === "done" || (cur >= 0 && i < cur);
              const now = running && i === cur;
              return (
                <li key={s.label} className="row" style={{ gap: 10, fontSize: 14, color: done ? "var(--text)" : now ? "var(--cyan)" : "var(--dim)" }}>
                  <span style={{ width: 20, height: 20, borderRadius: 6, display: "grid", placeItems: "center", flex: "0 0 auto",
                    border: `1px solid ${done ? "rgba(34,255,136,.5)" : now ? "var(--cyan)" : "var(--line)"}`, color: done ? "var(--ok)" : "inherit" }}>
                    {done ? <Icon name="check" size={13} /> : now ? <span style={{ width: 8, height: 8, borderRadius: 4, background: "var(--cyan)", animation: "pulse 1.2s infinite" }} /> : null}
                  </span>
                  {s.label}
                </li>
              );
            })}
          </ol>
        )}
        {job.error && <pre className="log bad" style={{ marginTop: 12 }}>{job.error.split("\n")[0]}</pre>}
        {job.log?.length > 0 && (
          <details style={{ marginTop: 12 }}>
            <summary className="dim" style={{ cursor: "pointer", fontSize: 13 }}>Technical log</summary>
            <pre className="log">{job.log.slice(-14).join("\n")}</pre>
          </details>
        )}
      </div>
    </div>
  );
}
