"use client";
import { useEffect, useState } from "react";
import Icon from "@/components/Icon";
import { here } from "@/lib/base";

/** After an episode upload where the client also asked for edited phone reels: the next step, one tap away. */
export default function NextReels({ kit }: { kit?: string | null }) {
  const [on, setOn] = useState(false);
  useEffect(() => setOn(new URLSearchParams(location.search).get("then") === "reels"), []);
  if (!on) return null;
  return (
    <div className="card row" style={{ justifyContent: "space-between", gap: 14, marginBottom: 18, borderColor: "rgba(43,214,138,0.35)" }}>
      <span><strong>Your episode is uploaded.</strong> <span className="muted">Next, upload the phone reels you want edited.</span></span>
      <a className="btn" href={here(`/reels${kit ? `?kit=${kit}` : ""}`)}><Icon name="film" size={16} />Upload phone reels</a>
    </div>
  );
}
