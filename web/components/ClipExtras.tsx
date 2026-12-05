"use client";
import Icon from "./Icon";

export type Reasons = { hook?: string; emotion?: string; quote?: string };

/** Virality score badge; the reasons open on tap. */
export function Score({ score, reasons, why }: { score?: number | null; reasons?: Reasons; why?: string }) {
  if (!score) return null;
  const tone = score >= 75 ? "hi" : score >= 55 ? "mid" : "lo";
  return (
    <details className={`vscore ${tone}`}>
      <summary title="How likely this clip is to take off, and why"><b>{score}</b><span>viral score</span></summary>
      <div className="why">
        {reasons?.hook && <p><strong>Hook</strong> {reasons.hook}</p>}
        {reasons?.emotion && <p><strong>Feeling</strong> {reasons.emotion}</p>}
        {reasons?.quote && <p><strong>Quotable</strong> “{reasons.quote}”</p>}
        {!reasons?.hook && why && <p>{why}</p>}
      </div>
    </details>
  );
}

export type PlanItem = { n: number; kind: string; headline: string; start: number; end: number; still: string; score?: number | null; why?: string };

/** Framing check: a still of each vertical clip before (or while) it renders. Skip any whose framing or moment is wrong. */
export function FramingCheck({ items, stillUrl, skipped, onToggle, working }: {
  items: PlanItem[]; stillUrl: (it: PlanItem) => string | undefined; skipped: (it: PlanItem) => boolean; onToggle: (it: PlanItem) => void; working: boolean;
}) {
  if (!items.length) return null;
  const n = items.filter(skipped).length;
  return (
    <details className="card framing" open={working}>
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>Check the framing <span className="dim" style={{ fontWeight: 400, fontSize: 13 }}>· {items.length} clips{n ? ` · ${n} skipped` : ""}</span></summary>
      <p className="dim" style={{ fontSize: 13, margin: "8px 0 12px" }}>How each vertical clip opens. Skip any you don&apos;t want: skipped clips are hidden here and left out of downloads and future edits.</p>
      <div className="framing-row">
        {items.map((it) => {
          const off = skipped(it), u = stillUrl(it);
          return (
            <div key={`${it.kind}${it.n}`} className={`fr${off ? " off" : ""}`}>
              {u ? <img src={u} alt={`Opening frame of ${it.headline}`} /> : <div className="ph" />}
              <div className="t">{it.headline}</div>
              <button className={off ? "" : "ghost"} onClick={() => onToggle(it)}>
                {off ? <><Icon name="undo" size={14} />Keep it</> : <><Icon name="trash" size={14} />Skip</>}
              </button>
            </div>
          );
        })}
      </div>
    </details>
  );
}
