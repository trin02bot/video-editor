"use client";
import Icon from "@/components/Icon";
import { MAKES, makeFrom, outputsFor, type MakeId } from "@/lib/make";

/** What this episode makes: the same choices as the upload page, saved into the project's output settings. */
export default function MakePicker({ outputs, disabled, onChange }: {
  outputs: Record<string, unknown>; disabled?: boolean; onChange: (o: Record<string, unknown>) => void;
}) {
  const make = makeFrom(outputs);
  const toggle = (id: MakeId) => {
    const next = make.includes(id) ? make.filter((x) => x !== id) : [...make, id];
    if (!next.length) return;
    onChange({ ...outputs, ...outputsFor(next) });
  };
  return (
    <div>
      <label>What to make</label>
      <div className="make-grid">
        {MAKES.filter((m) => m.needsCameras).map((m) => {
          const on = make.includes(m.id);
          return (
            <button key={m.id} type="button" role="checkbox" aria-checked={on} disabled={disabled} className={`make-tile${on ? " on" : ""}`} onClick={() => toggle(m.id)}>
              <span className="make-ic"><Icon name={m.icon} size={20} /></span>
              <span className="make-txt"><span className="make-name">{m.name}</span><span className="make-desc">{m.desc}</span></span>
              <span className="make-check" aria-hidden>{on ? <Icon name="check" size={16} /> : null}</span>
            </button>
          );
        })}
      </div>
      {make.includes("trailer") && (
        <div className="row" style={{ gap: 10, marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontWeight: 600, fontSize: 14 }}>Trailer music</span>
          {[["With music", true], ["No music", false]].map(([label, on]) => {
            const cur = outputs.trailer_music !== false;
            return (
              <button key={String(label)} type="button" disabled={disabled} className={cur === on ? "" : "ghost"}
                style={{ padding: "6px 14px", fontSize: 13 }} onClick={() => onChange({ ...outputs, trailer_music: on })}>{label as string}</button>
            );
          })}
        </div>
      )}
      <p className="dim" style={{ fontSize: 13, margin: "8px 0 0" }}>Turning something on after the edit is done makes just that, the next time you update the edit.</p>
    </div>
  );
}
