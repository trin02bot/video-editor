"use client";
import { here, abs } from "@/lib/base";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Logo from "@/components/Logo";
import { Powered } from "@/components/AppShell";
import { APP_NAME, SUPPORT_EMAIL, PRICING_URL } from "@/lib/brand";

type Mode = "in" | "up" | "forgot";

export default function Login() {
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [name, setName] = useState(""); const [invite, setInvite] = useState("");
  const [mode, setMode] = useState<Mode>("in"); const [msg, setMsg] = useState(""); const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  // invite links: /login?invite=CODE opens the sign-up form with the code filled in
  useEffect(() => {
    const c = new URLSearchParams(location.search).get("invite");
    if (c) { setInvite(c.toUpperCase()); setMode("up"); }
  }, []);

  const say = (m: string, good = false) => { setMsg(m); setOk(good); };
  async function go(e: React.FormEvent) {
    e.preventDefault(); say(""); setBusy(true);
    try {
      if (mode === "forgot") {
        const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: abs(`/reset`) });
        return error ? say(error.message) : say("If that email has an account, a link to set a new password is on its way.", true);
      }
      if (mode === "up") {
        const code = invite.trim().toUpperCase();
        const { data: valid } = await supabase.rpc("invite_valid", { c: code });
        if (!valid) return say("That sign-up code isn't valid or has already been used.");
        const res = await supabase.auth.signUp({ email, password,
          options: { emailRedirectTo: abs(`/`), data: { full_name: name.trim(), invite: code } } });
        if (res.error) return say(/INVITE_REQUIRED|Database error/.test(res.error.message) ? "That sign-up code isn't valid or has already been used." : res.error.message);
        if (!res.data.session) return say("Check your email to confirm your account.", true);
        location.href = here("/"); return;
      }
      const res = await supabase.auth.signInWithPassword({ email, password });
      if (res.error) return say(res.error.message === "Invalid login credentials" ? "Wrong email or password." : res.error.message);
      location.href = here("/");
    } finally { setBusy(false); }
  }
  const title = mode === "in" ? <>Welcome <em>back.</em></> : mode === "up" ? <>Create your <em>studio.</em></> : <>Reset your <em>password.</em></>;
  const swap = (m: Mode) => (e: React.MouseEvent) => { e.preventDefault(); setMode(m); say(""); };
  return (
    <div style={{ width: "100%", minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "40px 16px", gap: 28 }}>
      <Logo size={40} />
      <div className="wave" aria-hidden="true" style={{ height: 34 }}>
        {Array.from({ length: 24 }).map((_, i) => <i key={i} style={{ height: `${30 + ((i * 37) % 70)}%` }} />)}
      </div>
      <form className="card" onSubmit={go} style={{ width: "100%", maxWidth: 440, padding: 32, borderRadius: 28 }}>
        <div className="eyebrow">{mode === "in" ? "Sign in" : mode === "up" ? "New account" : "Forgot password"}</div>
        <h1 style={{ fontSize: 34 }}>{title}</h1>
        <p className="muted" style={{ marginTop: 0 }}>
          {mode === "forgot" ? "Enter your email and we'll send you a link to set a new password."
            : mode === "up" ? <>Enter the sign-up code you received after choosing a plan. No code yet? <a href={PRICING_URL}>See plans</a>.</>
              : `Video editing, engineered. Upload your cameras; ${APP_NAME} syncs, cuts and delivers the show.`}
        </p>
        {mode === "up" && (<>
          <label htmlFor="name">Your name</label>
          <input id="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required />
          <label htmlFor="invite">Sign-up code</label>
          <input id="invite" className="mono" value={invite} onChange={(e) => setInvite(e.target.value.toUpperCase())} required autoCapitalize="characters" />
        </>)}
        <label htmlFor="email">Email</label>
        <input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        {mode !== "forgot" && (<>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
            <label htmlFor="password">Password</label>
            {mode === "in" && <a href="#" onClick={swap("forgot")} style={{ fontSize: 13 }}>Forgot password?</a>}
          </div>
          <input id="password" type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} value={password}
            onChange={(e) => setPassword(e.target.value)} required minLength={8} />
          {mode === "up" && <p className="dim" style={{ fontSize: 12, margin: "6px 0 0" }}>At least 8 characters.</p>}
        </>)}
        <button type="submit" disabled={busy} style={{ width: "100%", marginTop: 22 }}>
          {busy ? "One moment…" : mode === "in" ? "Sign in" : mode === "up" ? "Create account" : "Send reset link"}
        </button>
        <div style={{ marginTop: 16, textAlign: "center", display: "grid", gap: 8 }}>
          {mode !== "in" && <a href="#" onClick={swap("in")}>Back to sign in</a>}
          {mode === "in" && <a href="#" onClick={swap("up")}>Have an invite code? Create an account</a>}
          {mode === "in" && <span className="dim" style={{ fontSize: 13 }}>Need access? <a href={`mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} access`)}`}>Request an invite</a></span>}
        </div>
        {msg && <p className={ok ? "ok" : "bad"} role="alert">{msg}</p>}
      </form>
      <Powered />
    </div>
  );
}
