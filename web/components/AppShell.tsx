"use client";
import { useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { supabase } from "@/lib/supabase";
import Logo from "./Logo";
import Icon from "./Icon";
import { APP_NAME, POWERED_BY } from "@/lib/brand";

export function Powered() {
  return <div className="powered"><span>Powered by <b>{POWERED_BY}</b></span></div>;
}

export default function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [email, setEmail] = useState<string | null>(null);
  const [name, setName] = useState("");
  useEffect(() => {
    supabase.auth.getUser().then(({ data }) => { setEmail(data.user?.email ?? null); setName((data.user?.user_metadata?.full_name as string) ?? ""); });
    const { data: sub } = supabase.auth.onAuthStateChange((_e, s) => { setEmail(s?.user?.email ?? null); setName((s?.user?.user_metadata?.full_name as string) ?? ""); });
    return () => sub.subscription.unsubscribe();
  }, []);
  if (path === "/login" || path === "/reset") return <div className="shell">{children}</div>;
  const nav = [
    { href: "/", label: "Dashboard", icon: "grid", on: path === "/" || path.startsWith("/projects/") && path !== "/projects/new" },
    { href: "/projects/new", label: "New project", icon: "plus", on: path === "/projects/new" },
    { href: "/brand-kits", label: "Brand kits", icon: "palette", on: path.startsWith("/brand-kits") },
    { href: "/account", label: "Account & billing", icon: "users", on: path.startsWith("/account") },
  ];
  return (
    <div className="shell">
      <aside className="sidebar">
        <a href="/" aria-label={`${APP_NAME} home`}><Logo /></a>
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
            <a href="/account" className="muted" style={{ fontSize: 14 }}>{name || email}</a>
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
