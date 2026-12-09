"use client";
import { useEffect, useState } from "react";
import Icon from "@/components/Icon";
import { here } from "@/lib/base";
import { DEFAULT_MAKE, MAKES, parseMake, type MakeId } from "@/lib/make";

/** Step one of every upload: what should EpisodeOS make? The answer decides the next step:
 *  anything from a recorded show -> the cameras-and-sound upload; only phone reels -> the reels upload. */
export default function Upload() {
  const [make, setMake] = useState<MakeId[]>(DEFAULT_MAKE);
  useEffect(() => { const m = parseMake(new URLSearchParams(location.search).get("make")); if (m) setMake(m); }, []);
  const toggle = (id: MakeId) => setMake((m) => (m.includes(id) ? m.filter((x) => x !== id) : [...m, id]));
  const show = make.filter((id) => MAKES.find((m) => m.id === id)?.needsCameras);
  const reels = make.includes("reels");
  const go = () => {
    const kit = new URLSearchParams(location.search).get("kit");
    if (show.length) location.href = here(`/projects/new?make=${show.join(",")}${reels ? "&then=reels" : ""}${kit ? `&kit=${kit}` : ""}`);
    else if (reels) location.href = here("/reels");
  };
  const showMakes = MAKES.filter((m) => m.needsCameras), reelMake = MAKES.find((m) => m.id === "reels")!;
  const Tile = ({ m }: { m: (typeof MAKES)[number] }) => {
    const on = make.includes(m.id);
    return (
      <button type="button" role="checkbox" aria-checked={on} className={`make-tile${on ? " on" : ""}`} onClick={() => toggle(m.id)}>
        <span className="make-ic"><Icon name={m.icon} size={20} /></span>
        <span className="make-txt"><span className="make-name">{m.name}</span><span className="make-desc">{m.desc}</span></span>
        <span className="make-check" aria-hidden>{on ? <Icon name="check" size={16} /> : null}</span>
      </button>
    );
  };
  return (
    <>
      <div className="eyebrow">New project</div>
      <h1>What do you want <em>made?</em></h1>
      <p className="muted" style={{ marginTop: 0 }}>Pick everything you want back. We'll ask for the right footage next. You can change these later.</p>

      <h2 style={{ marginTop: 28 }}>From a recorded <em>show.</em> <span className="dim" style={{ fontSize: 14, fontFamily: "var(--f-ui)", fontWeight: 400 }}>Podcast, TV show or interview, one or more cameras</span></h2>
      <div className="make-grid">{showMakes.map((m) => <Tile key={m.id} m={m} />)}</div>
      <div className="row" style={{ gap: 14, marginTop: 10 }}>
        <button type="button" className="ghost" style={{ padding: "6px 12px", fontSize: 13 }} onClick={() => setMake((m) => [...new Set([...m.filter((x) => x === "reels"), ...DEFAULT_MAKE])])}>Select all</button>
        <button type="button" className="ghost" style={{ padding: "6px 12px", fontSize: 13 }} onClick={() => setMake((m) => m.filter((x) => x === "reels"))}>Clear</button>
      </div>

      <h2 style={{ marginTop: 28 }}>From your <em>phone.</em></h2>
      <div className="make-grid"><Tile m={reelMake} /></div>

      <div className="card row" style={{ marginTop: 28, justifyContent: "space-between", gap: 16 }}>
        <span className="muted">
          {!make.length ? "Pick at least one thing to make."
            : show.length ? <>Next: add your <strong style={{ color: "var(--text)" }}>camera angles and audio</strong>{reels ? ", then your phone reels" : ""}.</>
            : <>Next: upload your <strong style={{ color: "var(--text)" }}>phone reels</strong>.</>}
        </span>
        <button disabled={!make.length} onClick={go}>Continue<Icon name="play" size={14} /></button>
      </div>
    </>
  );
}
