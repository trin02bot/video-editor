"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import Icon from "@/components/Icon";
import MusicLibrary from "@/components/MusicLibrary";
import LowerThirds, { type LTStyle } from "@/components/LowerThirds";
import type { BrandKit } from "@/lib/types";

type Kit = BrandKit & { lower_thirds?: LTStyle | null };

/** Every show's branding in one place: name, subtitle, colors, and the default name-tag style. */
export default function BrandKits() {
  const uid = useAuth();
  const [kits, setKits] = useState<Kit[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState<Kit | null>(null);
  const [saved, setSaved] = useState("");
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [reelCounts, setReelCounts] = useState<Record<string, number>>({});

  async function load() {
    const [{ data }, { data: ps }] = await Promise.all([
      supabase.from("brand_kits").select("*").order("created_at"),
      supabase.from("projects").select("brand_kit_id, kind"),
    ]);
    setKits((data ?? []) as Kit[]);
    const c: Record<string, number> = {}; const rc: Record<string, number> = {};
    for (const p of ps ?? []) if (p.brand_kit_id) { const m = p.kind === "reel" ? rc : c; m[p.brand_kit_id] = (m[p.brand_kit_id] ?? 0) + 1; }
    setCounts(c); setReelCounts(rc);
  }
  useEffect(() => { if (uid) load(); }, [uid]);

  async function create() {
    const { data: m } = await supabase.from("members").select("org_id").limit(1).single();
    const { data } = await supabase.from("brand_kits").insert({ org_id: m!.org_id, show_name: "New show", accent: "#2F8BFF" }).select().single();
    await load(); if (data) { setOpen(data.id); setDraft(data as Kit); }
  }
  async function save() {
    if (!draft) return;
    const { id, show_name, show_subtitle, accent, alert, lower_thirds, secondary, ink, paper, highlight, fonts } = draft;
    await supabase.from("brand_kits").update({ show_name: show_name.trim() || "Untitled show", show_subtitle, accent, alert, lower_thirds: lower_thirds ?? null,
      secondary: secondary ?? "", ink: ink ?? "", paper: paper ?? "", highlight: highlight ?? "", fonts: fonts ?? {} }).eq("id", id);
    setSaved("Saved"); setTimeout(() => setSaved(""), 1500); load();
  }
  async function remove(k: Kit) {
    if (counts[k.id] || reelCounts[k.id]) return;
    if (!window.confirm(`Delete the brand kit “${k.show_name}”?`)) return;
    await supabase.from("brand_kits").delete().eq("id", k.id); setOpen(null); load();
  }

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end" }}>
        <div>
          <div className="eyebrow">Branding</div>
          <h1>Brand <em>kits.</em></h1>
          <p className="muted" style={{ margin: 0 }}>Each show’s name, colors and name-tag style. New episodes of a show use its kit automatically.</p>
        </div>
        <button onClick={create}><Icon name="plus" size={16} />New brand kit</button>
      </div>
      {kits.length === 0 && <div className="card" style={{ marginTop: 18 }}><p className="muted" style={{ margin: 0 }}>No brand kits yet.</p></div>}
      {kits.map((k) => (
        <div key={k.id} className="card" style={{ marginTop: 14 }}>
          <div className="row" style={{ justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <div className="row" style={{ gap: 12 }}>
              <span aria-hidden className="kit-swatches">{[k.accent, k.secondary, k.ink, k.paper, k.highlight].filter(Boolean).map((c, i) => <i key={i} style={{ background: c }} />)}</span>
              <div><strong>{k.show_name}</strong>{k.show_subtitle && <div className="dim" style={{ fontSize: 13 }}>{k.show_subtitle}</div>}</div>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <span className="dim" style={{ fontSize: 13 }}>{counts[k.id] ?? 0} episode{counts[k.id] === 1 ? "" : "s"}{reelCounts[k.id] ? ` · ${reelCounts[k.id]} reel${reelCounts[k.id] === 1 ? "" : "s"}` : ""}</span>
              <button className="ghost" onClick={() => { setOpen(open === k.id ? null : k.id); setDraft(k); }}>{open === k.id ? "Close" : "Edit"}</button>
            </div>
          </div>
          {open === k.id && draft && (
            <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--line)" }}>
              <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
                <div><label htmlFor={`sn-${k.id}`}>Show name</label><input id={`sn-${k.id}`} value={draft.show_name} onChange={(e) => setDraft({ ...draft, show_name: e.target.value })} /></div>
                <div><label htmlFor={`ss-${k.id}`}>Subtitle / tagline</label><input id={`ss-${k.id}`} value={draft.show_subtitle ?? ""} onChange={(e) => setDraft({ ...draft, show_subtitle: e.target.value })} /></div>
                <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
                  <label style={{ margin: 0 }}>Main color<br /><input type="color" value={draft.accent} onChange={(e) => setDraft({ ...draft, accent: e.target.value })} style={{ width: 48, height: 36, padding: 0, border: "none", background: "none" }} /></label>
                  <label style={{ margin: 0 }}>Highlight color<br /><input type="color" value={draft.alert} onChange={(e) => setDraft({ ...draft, alert: e.target.value })} style={{ width: 48, height: 36, padding: 0, border: "none", background: "none" }} /></label>
                </div>
              </div>
              <div style={{ marginTop: 18 }}>
                <strong style={{ fontSize: 14 }}>Reel colors &amp; font</strong>
                <p className="dim" style={{ fontSize: 13, margin: "4px 0 10px" }}>Reel openings and captions use these. Leave a color empty and it’s worked out from the main color.</p>
                <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
                  {([["secondary", "Second color"], ["ink", "Dark"], ["paper", "Light"], ["highlight", "Marker"]] as const).map(([key, lab]) => (
                    <label key={key} style={{ margin: 0 }}>{lab}<br />
                      <span className="row" style={{ gap: 4 }}>
                        <input type="color" value={draft[key] || "#000000"} onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} style={{ width: 48, height: 36, padding: 0, border: "none", background: "none", opacity: draft[key] ? 1 : 0.35 }} />
                        {draft[key] && <button className="quiet" type="button" aria-label={`Clear ${lab}`} onClick={() => setDraft({ ...draft, [key]: "" })}>×</button>}
                      </span>
                    </label>
                  ))}
                  <div style={{ flex: "1 1 200px" }}>
                    <label htmlFor={`hf-${k.id}`}>Headline font</label>
                    <select id={`hf-${k.id}`} value={draft.fonts?.headline ?? ""} onChange={(e) => setDraft({ ...draft, fonts: { ...draft.fonts, headline: e.target.value } })}>
                      <option value="">Each template’s own</option>
                      {["Anton", "Archivo Black", "Bebas Neue", "DM Serif Display", "Sora", "Inter", "Permanent Marker", "Caveat"].map((f) => <option key={f} value={f}>{f}</option>)}
                    </select>
                  </div>
                </div>
                <div className="kit-preview" style={{ background: draft.ink || "#111", color: draft.paper || "#fff" }}>
                  <span className="kit-pill" style={{ background: draft.accent, color: draft.ink || "#111" }}>LABEL</span>
                  <b>YOUR HEADLINE</b> <b style={{ color: draft.accent }}>IN BRAND COLOR</b>
                  <span style={{ color: draft.highlight || draft.secondary || draft.accent }}>marker</span>
                </div>
              </div>
              <div style={{ marginTop: 18 }}>
                <strong style={{ fontSize: 14 }}>Default name-tag style</strong>
                <div style={{ marginTop: 10 }}>
                  <LowerThirds style={draft.lower_thirds ?? {}} brandAccent={draft.accent} people={[{ id: "x", project_id: "", slug: "x", name: "Guest Name", role: "guest", title: "" }]}
                    showName={draft.show_name} guestSub="" onStyle={(s) => setDraft({ ...draft, lower_thirds: s })} onTitle={() => {}} hidePeople />
                </div>
              </div>
              <div className="row" style={{ justifyContent: "space-between", marginTop: 16 }}>
                <button className="ghost" disabled={!!(counts[k.id] || reelCounts[k.id])} onClick={() => remove(k)} title={counts[k.id] || reelCounts[k.id] ? "Used by episodes or reels, so it can't be deleted" : undefined}>
                  <Icon name="trash" size={16} />{counts[k.id] || reelCounts[k.id] ? "In use" : "Delete kit"}
                </button>
                <span className="row" style={{ gap: 10 }}><span className="ok">{saved}</span><button onClick={save}>Save changes</button></span>
              </div>
            </div>
          )}
        </div>
      ))}
      <h2 id="trailer-music">Trailer <em>music.</em></h2>
      <MusicLibrary />
    </>
  );
}
