import type { Job } from "@/lib/types";
import Icon from "./Icon";
import { friendlyError } from "@/lib/guide";

const STEPS: { label: string; stages: string[] }[] = [
  { label: "Download linked footage", stages: ["download"] },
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

/** "Working on your show": gradient progress ring + live step checklist. */
export default function Processing({ job, admin, onRetry }: { job: Job; admin?: boolean; onRetry?: () => void }) {
  const pct = Math.round((job.progress ?? 0) * 100);
  const running = job.status === "running" || job.status === "queued";
  const cur = STEPS.findIndex((s) => s.stages.includes(job.stage ?? ""));
  const R = 52, C = 2 * Math.PI * R;
  const title = job.stage === "download" && running ? <>Pulling your footage <em>from the cloud.</em></>
    : job.kind === "inspect" ? <>Detecting faces, <em>camera by camera.</em></>
    : job.status === "queued" ? <>Starting up <em>the edit bay.</em></>
    : job.status === "done" ? <>Your show, <em>ready.</em></> : job.status === "failed" ? <>Something <em>went wrong.</em></> : <>Your show, <em>in the edit.</em></>;
  return (
    <div className="card" style={{ display: "flex", flexWrap: "wrap", gap: 28, alignItems: "center", padding: 24 }}>
      <div style={{ position: "relative", width: 132, height: 132, flex: "0 0 auto" }} role="progressbar" aria-label="Processing progress" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <svg width="132" height="132" viewBox="0 0 132 132" aria-hidden="true" style={{ transform: "rotate(-90deg)" }}>
          <circle cx="66" cy="66" r={R} stroke="rgba(255,255,255,0.08)" strokeWidth="8" fill="none" />
          <circle cx="66" cy="66" r={R} stroke={job.status === "failed" ? "#FF5A6E" : "#19E3A1"} strokeWidth="8" fill="none" strokeLinecap="round"
            strokeDasharray={C} strokeDashoffset={C * (1 - (job.progress ?? 0))} style={{ transition: "stroke-dashoffset .6s", filter: "drop-shadow(0 0 8px rgba(47,139,255,.6))" }} />
        </svg>
        <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center" }}>
          <span style={{ fontFamily: "var(--f-head)", fontSize: 30, fontWeight: 600, letterSpacing: "-0.03em" }}>{pct}%</span>
        </div>
      </div>
      <div style={{ flex: "1 1 320px", minWidth: 0 }}>
        <div className="row" style={{ gap: 14 }}>
          <div className="eyebrow">{job.kind === "preview" ? "Preview" : job.kind === "inspect" ? "Camera check" : "Full edit"}</div>
          {running && <span className="wave" aria-hidden="true" style={{ height: 18 }}>{Array.from({ length: 10 }).map((_, i) => <i key={i} />)}</span>}
        </div>
        <h3 style={{ fontSize: 26, margin: "6px 0 14px" }}>{title}</h3>
        {job.kind !== "inspect" && job.stage !== "download" && (
          <ol style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: "6px 18px" }}>
            {STEPS.map((s, i) => {
              const done = job.status === "done" || (cur >= 0 && i < cur);
              const now = running && i === cur;
              return (
                <li key={s.label} className="row" style={{ gap: 10, fontSize: 14, color: done ? "var(--text)" : now ? "var(--cyan)" : "var(--dim)" }}>
                  <span style={{ width: 20, height: 20, borderRadius: 6, display: "grid", placeItems: "center", flex: "0 0 auto",
                    border: `1px solid ${done ? "rgba(74,222,128,.5)" : now ? "var(--cyan)" : "var(--line)"}`, color: done ? "var(--ok)" : "inherit" }}>
                    {done ? <Icon name="check" size={13} /> : now ? <span style={{ width: 8, height: 8, borderRadius: 4, background: "var(--cyan)", animation: "pulse 1.2s infinite" }} /> : null}
                  </span>
                  {s.label}
                </li>
              );
            })}
          </ol>
        )}
        {job.status === "failed" && friendlyError(job) && (
          <div style={{ marginTop: 12 }}>
            <p className="bad" style={{ margin: "0 0 10px" }}>{friendlyError(job)}</p>
            {onRetry && <button onClick={onRetry}><Icon name="spark" size={16} />Try again</button>}
          </div>
        )}
        {admin && job.error && <pre className="log bad" style={{ marginTop: 12 }}>{job.error.split("\n")[0]}</pre>}
        {admin && job.log?.length > 0 && (
          <details style={{ marginTop: 12 }} open={job.stage === "download" && running}>
            <summary className="dim" style={{ cursor: "pointer", fontSize: 13 }}>Technical log</summary>
            <pre className="log">{job.log.slice(-14).join("\n")}</pre>
          </details>
        )}
      </div>
    </div>
  );
}
