"use client";
import { useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { supabase } from "@/lib/supabase";
import Logo from "./Logo";
import Icon from "./Icon";

export function Powered() {
  return <div className="powered"><span>Powered by <b>Tubbs Marketing</b></span></div>;
}

export default function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [email, setEmail] = useState<string | null>(null);
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => setEmail(data.user?.email ?? null));
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => setEmail(s?.user?.email ?? null));
    return () => sub.subscription.unsubscribe();
  }, []);
  if (path === "/login") return <div className="shell">{children}</div>;
  const nav = [
    { href: "/", label: "Dashboard", icon: "grid", on: path === "/" || path.startsWith("/projects/") && path !== "/projects/new" },
    { href: "/projects/new", label: "New project", icon: "plus", on: path === "/projects/new" },
  ];
  return (
    <div className="shell">
      <aside className="sidebar">
        <a href="/" aria-label="ShowRunner AI home"><Logo /></a>
        <nav className="nav" aria-label="Main">
          {nav.map((n) => (
            <a key={n.href} href={n.href} className={n.on ? "active" : ""}><Icon name={n.icon} />{n.label}</a>
          ))}
        </nav>
        <div className="spacer" />
        <Powered />
      </aside>
      <div className="content">
        <header className="topbar">
          {email ? (<>
            <span className="muted" style={{ fontSize: 14 }}>{email}</span>
            <button className="ghost" onClick={async () => { await supabase.auth.signOut(); location.href = "/login"; }}>
              <Icon name="logout" size={16} />Sign out
            </button>
          </>) : <a href="/login">Sign in</a>}
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
