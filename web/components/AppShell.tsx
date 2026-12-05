"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { supabase } from "@/lib/supabase";
import Logo from "./Logo";
import Icon from "./Icon";
import { APP_NAME, POWERED_BY, SUPPORT_EMAIL } from "@/lib/brand";
import { brandOf, loadAccount, type WhiteLabel } from "@/lib/account";

export function Powered() {
  return <div className="powered"><span>Powered by <b>{POWERED_BY}</b></span></div>;
}

/** Top bar (logo · Shows · Brand kits · Plan · Help · Upload episode · avatar); collapses on phones. */
export default function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [email, setEmail] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const [wl, setWl] = useState<WhiteLabel | null>(null);       // agencies on a white-label plan see their own brand
  useEffect(() => { if (email) loadAccount().then((a) => setWl(brandOf(a))).catch(() => {}); }, [email]);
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
  if (path === "/login" || path === "/reset" || path.startsWith("/r/") || path === "/welcome") return <div className="shell">{children}</div>;
  const initials = (name || email || "?").split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");
  const nav = [
    { href: "/", label: "Shows", on: path === "/" || (path.startsWith("/projects/") && path !== "/projects/new") },
    { href: "/brand-kits", label: "Brand kits", on: path.startsWith("/brand-kits") },
    { href: "/account", label: "Plan", on: path.startsWith("/account") },
    { href: `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} help`)}`, label: "Help", on: false },
  ];
  return (
    <div className="shell">
      <header className="topnav">
        <div className="in">
          <a href="/" aria-label={`${wl?.name ?? APP_NAME} home`}>
            {wl ? <span className="wl-brand" style={{ color: wl.accent }}>{wl.logo_url ? <img src={wl.logo_url} alt="" /> : null}<b>{wl.name}</b></span> : <Logo />}
          </a>
          <nav className="links" aria-label="Main">
            {nav.map((n) => <a key={n.label} href={n.href} className={n.on ? "active" : ""} aria-current={n.on ? "page" : undefined}>{n.label}</a>)}
          </nav>
          <span className="spacer" />
          <a className="btn" href="/projects/new" aria-label="Upload episode"><Icon name="plus" size={18} /><span className="only-desktop" style={{ display: "inline" }}>Upload episode</span></a>
          <div ref={box} style={{ position: "relative", marginLeft: 12 }}>
            <button className="avatar" aria-label="Account menu" aria-expanded={open} onClick={() => setOpen(!open)}>{initials}</button>
            {open && (
              <div className="menu" role="menu">
                <div className="who">{name || email}</div>
                {nav.map((n) => <a key={n.label} href={n.href} role="menuitem" className="only-phone">{n.label}</a>)}
                <a href="/account" role="menuitem">Account &amp; plan</a>
                <button role="menuitem" onClick={async () => { await supabase.auth.signOut(); location.href = "/login"; }}><Icon name="logout" size={16} />Sign out</button>
              </div>
            )}
          </div>
        </div>
      </header>
      <main>{children}</main>
      {!wl && <footer className="footer"><Powered /></footer>}
    </div>
  );
}
