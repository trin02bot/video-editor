"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Icon from "./Icon";
import type { Account, Plan, WhiteLabel } from "@/lib/account";

type Member = { user_id: string; role: string; email: string | null };

/** Team: who's in the studio, seats, and invite links. */
export function Team({ a }: { a: Account }) {
  const [members, setMembers] = useState<Member[]>([]); const [link, setLink] = useState(""); const [err, setErr] = useState("");
  const load = () => supabase.from("members").select("user_id, role, email").eq("org_id", a.org.id).order("created_at").then(({ data }) => setMembers((data ?? []) as Member[]));
  useEffect(() => { load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [a.org.id]);
  const seats = a.plan?.seats ?? null; const full = seats != null && members.length >= seats;
  const canManage = a.role === "owner" || a.role === "admin";
  async function invite() {
    setErr("");
    const { data, error } = await supabase.from("team_invites").insert({ org_id: a.org.id }).select("code").single();
    if (error || !data) { setErr("Couldn't make an invite."); return; }
    const url = `${location.origin}/login?team=${data.code}`; setLink(url);
    try { await navigator.clipboard.writeText(url); } catch { /* shown below */ }
  }
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        <span className="muted">{members.length} of {seats ?? "unlimited"} seat{seats === 1 ? "" : "s"} used</span>
        {canManage && <button className="ghost" disabled={full} onClick={invite} title={full ? "Upgrade for more seats" : ""}><Icon name="plus" size={16} />Invite a teammate</button>}
      </div>
      {full && canManage && <p className="dim" style={{ fontSize: 13 }}>All seats are in use. Upgrade your plan to add more people.</p>}
      {link && <p style={{ fontSize: 14 }}>Invite link copied: <span className="mono" style={{ wordBreak: "break-all" }}>{link}</span> <span className="dim">(one use)</span></p>}
      {err && <p className="bad">{err}</p>}
      <table style={{ marginTop: 10 }}><tbody>
        {members.map((m) => (
          <tr key={m.user_id}>
            <td>{m.email ?? "Teammate"}{m.user_id === a.userId ? <span className="dim"> (you)</span> : null}</td>
            <td className="muted" style={{ textTransform: "capitalize" }}>{m.role}</td>
            <td style={{ textAlign: "right" }}>{canManage && m.role !== "owner" && m.user_id !== a.userId &&
              <button className="quiet" onClick={async () => { await supabase.rpc("remove_member", { uid: m.user_id }); load(); }} aria-label={`Remove ${m.email}`}><Icon name="trash" size={15} /></button>}</td>
          </tr>
        ))}
      </tbody></table>
    </div>
  );
}

/** White label: agencies show their own name, logo and color to their clients (app header, review links). */
export function WhiteLabelForm({ a, onSaved }: { a: Account; onSaved: () => void }) {
  const [v, setV] = useState<WhiteLabel>(a.org.white_label ?? {}); const [ok, setOk] = useState("");
  if (!a.plan?.white_label) return (
    <div className="card"><p className="muted" style={{ margin: 0 }}>Show your own agency name, logo and color to clients instead of ours. Included on the {a.plans.filter((p) => p.white_label && p.public).map((p) => p.name).join(" / ") || "Studio"} plan.</p></div>
  );
  return (
    <div className="card">
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}>
        <div><label htmlFor="wn">Brand name</label><input id="wn" value={v.name ?? ""} onChange={(e) => setV({ ...v, name: e.target.value })} placeholder="Your agency" /></div>
        <div><label htmlFor="wl">Logo URL (PNG or SVG)</label><input id="wl" value={v.logo_url ?? ""} onChange={(e) => setV({ ...v, logo_url: e.target.value })} placeholder="https://…" /></div>
        <div><label htmlFor="wc">Brand color</label><input id="wc" type="color" value={v.accent ?? "#3B8BFF"} onChange={(e) => setV({ ...v, accent: e.target.value })} style={{ height: 44 }} /></div>
      </div>
      <div className="row" style={{ justifyContent: "flex-end", gap: 10, marginTop: 12 }}>
        <span className="ok">{ok}</span>
        <button onClick={async () => { await supabase.rpc("set_white_label", { v }); setOk("Saved"); setTimeout(() => setOk(""), 1500); onSaved(); }}>Save brand</button>
      </div>
    </div>
  );
}

/** Platform admin: edit plan prices, limits and the Stripe payment link for each plan. */
export function PlanEditor({ plans, onSaved }: { plans: Plan[]; onSaved: () => void }) {
  const [rows, setRows] = useState(plans); const [ok, setOk] = useState("");
  const up = (i: number, k: keyof Plan, val: unknown) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: val } : r)));
  async function save() {
    for (const r of rows) {
      await supabase.from("plans").update({ name: r.name, price_cents: r.price_cents, episodes_per_month: r.episodes_per_month, seats: r.seats, max_minutes: r.max_minutes,
        white_label: r.white_label, watermark: r.watermark, stripe_link: r.stripe_link || null, stripe_price: r.stripe_price || null, blurb: r.blurb, public: r.public }).eq("id", r.id);
    }
    setOk("Saved"); setTimeout(() => setOk(""), 1500); onSaved();
  }
  const num = (x: string) => (x.trim() === "" ? null : Math.max(0, Math.round(+x)));
  return (
    <div className="card" style={{ overflowX: "auto" }}>
      <p className="muted" style={{ marginTop: 0 }}>Blank episodes or seats = unlimited. Make a Stripe Payment Link for each paid plan (recurring price), paste the link and its price ID (price_…); payments switch the client&apos;s plan automatically within ~5 minutes.</p>
      <table className="plan-edit"><thead><tr><th>Plan</th><th>$/mo</th><th>Episodes</th><th>Seats</th><th>Max hrs</th><th>White label</th><th>Watermark</th><th>Shown</th><th>Stripe link</th><th>Price ID</th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={r.id}>
            <td><input value={r.name} onChange={(e) => up(i, "name", e.target.value)} /></td>
            <td><input type="number" value={r.price_cents == null ? "" : r.price_cents / 100} onChange={(e) => up(i, "price_cents", e.target.value === "" ? null : Math.round(+e.target.value * 100))} /></td>
            <td><input type="number" value={r.episodes_per_month ?? ""} onChange={(e) => up(i, "episodes_per_month", num(e.target.value))} /></td>
            <td><input type="number" value={r.seats ?? ""} onChange={(e) => up(i, "seats", num(e.target.value))} /></td>
            <td><input type="number" value={Math.round(r.max_minutes / 60)} onChange={(e) => up(i, "max_minutes", (num(e.target.value) ?? 3) * 60)} /></td>
            <td><input type="checkbox" checked={r.white_label} onChange={(e) => up(i, "white_label", e.target.checked)} /></td>
            <td><input type="checkbox" checked={r.watermark} onChange={(e) => up(i, "watermark", e.target.checked)} /></td>
            <td><input type="checkbox" checked={r.public} onChange={(e) => up(i, "public", e.target.checked)} /></td>
            <td><input value={r.stripe_link ?? ""} placeholder="https://buy.stripe.com/…" onChange={(e) => up(i, "stripe_link", e.target.value)} /></td>
            <td><input value={r.stripe_price ?? ""} placeholder="price_…" onChange={(e) => up(i, "stripe_price", e.target.value)} /></td>
          </tr>
        ))}</tbody></table>
      <div className="row" style={{ justifyContent: "flex-end", gap: 10, marginTop: 12 }}><span className="ok">{ok}</span><button onClick={save}>Save plans</button></div>
    </div>
  );
}
