"use client";
import { abs } from "@/lib/base";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAuth } from "@/components/useAuth";
import { ConnectedAccounts } from "@/components/Publishing";
import Icon from "@/components/Icon";
import { loadAccount, price, type Account } from "@/lib/account";
import { APP_NAME, SUPPORT_EMAIL, BILLING_PORTAL_URL } from "@/lib/brand";

type Invite = { code: string; plan: string; uses_left: number; note: string; created_at: string };

export default function AccountPage() {
  const uid = useAuth();
  const [a, setA] = useState<Account | null>(null);
  const [name, setName] = useState(""); const [studio, setStudio] = useState("");
  const [saved, setSaved] = useState("");
  const [invites, setInvites] = useState<Invite[]>([]);
  const [inv, setInv] = useState({ plan: "trial", uses: 1, note: "" });
  const [copied, setCopied] = useState("");

  async function refresh() {
    const acc = await loadAccount(); setA(acc);
    if (acc) { setName(acc.name); setStudio(acc.org.name); }
    if (acc?.org.is_platform_admin) {
      const { data } = await supabase.from("invites").select("*").order("created_at", { ascending: false }); setInvites((data ?? []) as Invite[]);
    }
  }
  useEffect(() => { if (uid) refresh(); }, [uid]);
  if (!a) return <p className="muted">Loading…</p>;

  const lim = a.plan?.episodes_per_month ?? null;
  const left = lim == null ? null : Math.max(0, lim - a.used);
  const now = new Date(); const reset = new Date(now.getFullYear(), now.getMonth() + 1, 1);
  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    await supabase.auth.updateUser({ data: { full_name: name.trim() } });
    if (studio.trim() && studio !== a!.org.name) await supabase.rpc("set_org_name", { n: studio });
    setSaved("Saved"); setTimeout(() => setSaved(""), 1500); refresh();
  }
  const upgradeHref = (planName: string) => BILLING_PORTAL_URL ||
    `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME}: upgrade to ${planName}`)}&body=${encodeURIComponent(`Hi, I'd like to move ${a!.org.name} to the ${planName} plan.\n\nAccount: ${a!.email}`)}`;
  async function makeInvite() {
    const code = Array.from(crypto.getRandomValues(new Uint8Array(6))).map((b) => "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[b % 32]).join("");
    await supabase.from("invites").insert({ code, plan: inv.plan, uses_left: inv.uses, note: inv.note.trim(), created_by: a!.userId });
    setInv({ ...inv, note: "" }); refresh();
  }
  const link = (c: string) => abs(`/login?invite=${c}`);

  return (
    <>
      <div className="eyebrow">Account</div>
      <h1>Account &amp; <em>billing.</em></h1>

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", marginTop: 18 }}>
        <div className="card" style={{ margin: 0 }}>
          <div className="muted">Your plan</div>
          <div style={{ fontSize: 26, fontWeight: 700, margin: "6px 0" }}>{a.plan?.name ?? a.org.plan}</div>
          <div style={{ fontSize: 18 }}>
            {lim == null ? <>{a.used} episodes this month · unlimited</> : <>{a.used} of {lim} episodes used this month</>}
          </div>
          {lim != null && <div className="bar" style={{ marginTop: 10 }}><div style={{ width: `${Math.min(100, (a.used / lim) * 100)}%` }} /></div>}
          <p className="dim" style={{ fontSize: 13, marginBottom: 0 }}>
            {left != null && <>{left} left · </>}Resets {reset.toLocaleDateString(undefined, { month: "long", day: "numeric" })}. An episode counts when its first edit starts; re-edits and changes are free.
          </p>
        </div>
        <form className="card" style={{ margin: 0 }} onSubmit={saveProfile}>
          <div className="muted">Profile</div>
          <label htmlFor="nm">Your name</label>
          <input id="nm" value={name} onChange={(e) => setName(e.target.value)} placeholder="First and last name" />
          <label htmlFor="st">Studio / company name</label>
          <input id="st" value={studio} onChange={(e) => setStudio(e.target.value)} />
          <div className="row" style={{ justifyContent: "space-between", marginTop: 14 }}>
            <span className="dim" style={{ fontSize: 13 }}>{a.email}</span>
            <span className="row" style={{ gap: 10 }}><span className="ok">{saved}</span><button type="submit">Save</button></span>
          </div>
        </form>
      </div>

      <h2>Publishing</h2>
      <ConnectedAccounts orgId={a.org.id} />

      <h2>Plans</h2>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))" }}>
        {a.plans.filter((p) => p.public).map((p) => {
          const mine = p.id === a.org.plan;
          return (
            <div key={p.id} className="card" style={{ margin: 0, borderColor: mine ? "var(--accent, #2F8BFF)" : undefined }}>
              <strong>{p.name}</strong>
              <div style={{ fontSize: 22, margin: "6px 0" }}>{price(p)}</div>
              <div className="muted" style={{ fontSize: 14 }}>{p.episodes_per_month == null ? "Unlimited episodes" : `${p.episodes_per_month} episode${p.episodes_per_month === 1 ? "" : "s"} a month`}</div>
              <div className="dim" style={{ fontSize: 13 }}>Up to {Math.round(p.max_minutes / 60)} hours each · trailer, clips, captions</div>
              <div style={{ marginTop: 12 }}>
                {mine ? <span className="badge ready">Your plan</span>
                  : <a className="btn ghost" href={upgradeHref(p.name)}><Icon name="spark" size={16} />{p.sort > (a.plan?.sort ?? 0) ? "Upgrade" : "Switch"}</a>}
              </div>
            </div>
          );
        })}
      </div>
      <p className="dim" style={{ fontSize: 13 }}>
        {BILLING_PORTAL_URL ? <>Change plans, update your card or cancel in <a href={BILLING_PORTAL_URL}>billing</a>. Sign in there with the email you paid with.</>
          : <>To change plans, Upgrade sends us an email and we&rsquo;ll switch your plan the same day.</>}
      </p>

      {a.org.is_platform_admin && (<>
        <h2>Invite <em>clients.</em></h2>
        <div className="card">
          <p className="muted" style={{ marginTop: 0 }}>Only people with an invite code can create an account. Share the link; the code sets their plan.</p>
          <div className="row" style={{ gap: 10, flexWrap: "wrap" }}>
            <select aria-label="Plan for this invite" value={inv.plan} onChange={(e) => setInv({ ...inv, plan: e.target.value })} style={{ width: "auto" }}>
              {a.plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <label className="row" style={{ gap: 6, margin: 0 }}>Uses
              <input type="number" min={1} max={100} value={inv.uses} onChange={(e) => setInv({ ...inv, uses: Math.max(1, +e.target.value || 1) })} style={{ width: 70 }} />
            </label>
            <input aria-label="Who it's for" placeholder="Who it's for (optional)" value={inv.note} onChange={(e) => setInv({ ...inv, note: e.target.value })} style={{ flex: "1 1 200px", width: "auto" }} />
            <button onClick={makeInvite}><Icon name="plus" size={16} />Create invite</button>
          </div>
          {invites.length > 0 && (
            <table style={{ marginTop: 14 }}><tbody>
              {invites.map((i) => (
                <tr key={i.code}>
                  <td className="mono">{i.code}</td><td className="muted">{a.plans.find((p) => p.id === i.plan)?.name ?? i.plan}</td>
                  <td className="dim">{i.uses_left} use{i.uses_left === 1 ? "" : "s"} left</td><td className="muted">{i.note}</td>
                  <td style={{ textAlign: "right" }}>
                    <button className="ghost" onClick={async () => { await navigator.clipboard.writeText(link(i.code)); setCopied(i.code); setTimeout(() => setCopied(""), 1500); }}>
                      <Icon name={copied === i.code ? "check" : "copy"} size={16} />{copied === i.code ? "Copied" : "Copy link"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody></table>
          )}
        </div>
      </>)}
    </>
  );
}
