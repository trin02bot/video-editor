"use client";
import { here } from "@/lib/base";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { supabase } from "@/lib/supabase";
import Logo from "./Logo";
import Icon from "./Icon";
import { APP_NAME, POWERED_BY, SUPPORT_EMAIL } from "@/lib/brand";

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
        <a className="btn rail-upload" href={here("/projects/new")}><Icon name="upload" size={16} />Upload episode</a>
        <a className="btn ghost rail-upload" href={here("/reels")}><Icon name="film" size={16} />Upload reels</a>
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
          <a className="btn" href={here("/projects/new")} aria-label="Upload episode"><Icon name="plus" size={18} /><span className="only-desktop" style={{ display: "inline" }}>Upload episode</span></a>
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
