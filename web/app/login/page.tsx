"use client";
import { useState } from "react";
import { supabase } from "@/lib/supabase";
import Logo from "@/components/Logo";
import { Powered } from "@/components/AppShell";

export default function Login() {
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [mode, setMode] = useState<"in" | "up">("in"); const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setMsg(""); setBusy(true);
    const res = mode === "in"
      ? await supabase.auth.signInWithPassword({ email, password })
      : await supabase.auth.signUp({ email, password, options: { emailRedirectTo: `${location.origin}/` } });
    setBusy(false);
    if (res.error) return setMsg(res.error.message);
    if (mode === "up" && !res.data.session) return setMsg("Check your email to confirm your account.");
    location.href = "/";
  }
  return (
    <div style={{ width: "100%", minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "40px 16px", gap: 28 }}>
      <Logo size={40} />
      <div className="wave" aria-hidden="true" style={{ height: 34 }}>
        {Array.from({ length: 24 }).map((_, i) => <i key={i} style={{ height: `${30 + ((i * 37) % 70)}%` }} />)}
      </div>
      <form className="card" onSubmit={go} style={{ width: "100%", maxWidth: 440, padding: 32, borderRadius: 28 }}>
        <div className="eyebrow">{mode === "in" ? "Sign in" : "New account"}</div>
        <h1 style={{ fontSize: 34 }}>{mode === "in" ? <>Welcome <em>back.</em></> : <>Create your <em>studio.</em></>}</h1>
        <p className="muted" style={{ marginTop: 0 }}>Video editing, engineered. Upload your cameras; ShowRunner AI syncs, cuts and delivers the show.</p>
        <label htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
        <button type="submit" disabled={busy} style={{ width: "100%", marginTop: 22 }}>{busy ? "One moment…" : mode === "in" ? "Sign in" : "Create account"}</button>
        <div style={{ marginTop: 16, textAlign: "center" }}>
          <a href="#" onClick={(e) => { e.preventDefault(); setMode(mode === "in" ? "up" : "in"); setMsg(""); }}>
            {mode === "in" ? "New here? Create an account" : "Have an account? Sign in"}
          </a>
        </div>
        {msg && <p className={msg.startsWith("Check") ? "ok" : "bad"} role="alert">{msg}</p>}
      </form>
      <Powered />
    </div>
  );
}
