"use client";
import { here } from "@/lib/base";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { supabase } from "@/lib/supabase";
import Logo from "./Logo";
import Icon from "./Icon";
import { APP_NAME, POWERED_BY, SUPPORT_EMAIL, PRICING_URL, BILLING_PORTAL_URL } from "@/lib/brand";

export function Powered() {
  return <div className="powered"><span>Powered by <b>{POWERED_BY}</b></span></div>;
}

/** Top bar (logo · Shows · Brand kits · Plan · Help · Upload episode · avatar); collapses on phones. */
export default function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [email, setEmail] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [open, setOpen] = useState(false);
  const [inactive, setInactive] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  // Studios whose subscription has ended (plan 'inactive') see a block screen instead of the app.
  useEffect(() => {
    if (!email) { setInactive(false); return; }
    (async () => {
      const { data: u } = await supabase.auth.getUser();
      if (!u.user) return;
      const { data: m } = await supabase.from("members").select("org_id").eq("user_id", u.user.id).limit(1).maybeSingle();
      if (!m) return;
      const { data: o } = await supabase.from("organizations").select("plan, is_platform_admin").eq("id", m.org_id).single();
      setInactive(!!o && o.plan === "inactive" && !o.is_platform_admin);
    })();
  }, [email]);
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => { setEmail(data.user?.email ?? null); setName((data.user?.user_metadata?.full_name as string) ?? ""); });
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => { setEmail(s?.user?.email ?? null); setName((s?.user?.user_metadata?.full_name as string) ?? ""); });
    return () => sub.subscription.unsubscribe();
  }, []);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("click", close); return () => document.removeEventListener("click", close);
  }, []);
  useEffect(() => setOpen(false), [path]);
  if (path === "/login" || path === "/reset" || path.startsWith("/r/")) return <div className="shell">{children}</div>;
  if (inactive) return (
    <div className="shell" style={{ display: "grid", placeItems: "center", minHeight: "100vh", padding: 24 }}>
      <div className="card" style={{ maxWidth: 480, padding: 32, borderRadius: 28 }}>
        <Logo size={36} />
        <h1 style={{ fontSize: 30, marginTop: 18 }}>Your subscription isn&rsquo;t active</h1>
        <p className="muted">Your {APP_NAME} plan has ended, so the studio is paused. Your shows and files are kept. Choose a plan to pick up where you left off.</p>
        <div className="row" style={{ gap: 10, flexWrap: "wrap", marginTop: 18 }}>
          <a className="btn" href={BILLING_PORTAL_URL || PRICING_URL}>{BILLING_PORTAL_URL ? "Manage billing" : "See plans"}</a>
          <a className="btn ghost" href={`mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} subscription`)}`}>Contact us</a>
          <button className="quiet" onClick={async () => { await supabase.auth.signOut(); location.href = here("/login"); }}>Sign out</button>
        </div>
      </div>
    </div>
  );
  const initials = (name || email || "?").split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");
  const nav = [
    { href: "/", label: "Studio", on: path === "/" },
    { href: "/shows", label: "Shows", on: path.startsWith("/shows") || (path.startsWith("/projects/") && path !== "/projects/new") },
    { href: "/reels", label: "Reels", on: path.startsWith("/reels") },
    { href: "/brand-kits", label: "Brand kits", on: path.startsWith("/brand-kits") },
    { href: "/account", label: "Plan", on: path.startsWith("/account") },
    { href: `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} help`)}`, label: "Help", on: false },
  ];
  return (
    <div className="shell with-rail">
      <aside className="rail" aria-label="Studio navigation">
        <a href={here("/")} aria-label={`${APP_NAME} home`} className="rail-logo"><Logo /></a>
        <a className="btn rail-upload" href={here("/upload")}><Icon name="upload" size={16} />Upload</a>
        <nav aria-label="Main" className="rail-nav">
          {nav.map((n) => <a key={n.label} href={n.href} className={n.on ? "active" : ""} aria-current={n.on ? "page" : undefined}>{n.label}</a>)}
        </nav>
        <div className="rail-foot">
          <div className="rail-who">{name || email}</div>
          <a href={here("/account")}>Account &amp; plan</a>
          <button className="quiet" onClick={async () => { await supabase.auth.signOut(); location.href = here("/login"); }}><Icon name="logout" size={16} />Sign out</button>
          <Powered />
        </div>
      </aside>
      <header className="topnav">
        <div className="in">
          <a href={here("/")} aria-label={`${APP_NAME} home`}><Logo /></a>
          <nav className="links" aria-label="Main">
            {nav.map((n) => <a key={n.label} href={n.href} className={n.on ? "active" : ""} aria-current={n.on ? "page" : undefined}>{n.label}</a>)}
          </nav>
          <span className="spacer" />
          <a className="btn" href={here("/upload")} aria-label="Upload"><Icon name="plus" size={18} /><span className="only-desktop" style={{ display: "inline" }}>Upload</span></a>
          <div ref={box} style={{ position: "relative", marginLeft: 12 }}>
            <button className="avatar" aria-label="Account menu" aria-expanded={open} onClick={() => setOpen(!open)}>{initials}</button>
            {open && (
              <div className="menu" role="menu">
                <div className="who">{name || email}</div>
                {nav.map((n) => <a key={n.label} href={n.href} role="menuitem" className="only-phone">{n.label}</a>)}
                <a href={here("/account")} role="menuitem">Account &amp; plan</a>
                <button role="menuitem" onClick={async () => { await supabase.auth.signOut(); location.href = here("/login"); }}><Icon name="logout" size={16} />Sign out</button>
              </div>
            )}
          </div>
        </div>
      </header>
      <main>{children}</main>
      <footer className="footer rail-hide"><Powered /></footer>
    </div>
  );
}
