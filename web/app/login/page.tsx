"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Logo from "@/components/Logo";
import { Powered } from "@/components/AppShell";
import { APP_NAME, SUPPORT_EMAIL } from "@/lib/brand";

type Mode = "in" | "up" | "forgot";

export default function Login() {
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [name, setName] = useState(""); const [invite, setInvite] = useState("");
  const [mode, setMode] = useState<Mode>("in"); const [msg, setMsg] = useState(""); const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);
  const [team, setTeam] = useState<{ code: string; org: string } | null>(null);   // /login?team=CODE: join someone's studio

  // invite links: /login?invite=CODE opens the sign-up form with the code filled in
  useEffect(() => {
    const c = new URLSearchParams(location.search).get("invite");
    if (c) { setInvite(c.toUpperCase()); setMode("up"); }
    const t = new URLSearchParams(location.search).get("team");
    if (t) supabase.rpc("team_invite_info", { c: t }).then(async ({ data }) => {
      if (!data) { setMsg("That team invite is used up or wrong. Ask for a new one."); return; }
      const { data: u } = await supabase.auth.getUser();
      if (u.user) {                                       // already have an account: join right away
        const { error } = await supabase.rpc("join_team", { c: t });
        if (error) setMsg(error.message.replace(/^(SEATS|TEAM_INVITE): /, "")); else location.href = "/";
        return;
      }
      setTeam({ code: t.toUpperCase(), org: data as string }); setMode("up");
    });
  }, []);

  const say = (m: string, good = false) => { setMsg(m); setOk(good); };
  async function go(e: React.FormEvent) {
    e.preventDefault(); say(""); setBusy(true);
    try {
      if (mode === "forgot") {
        const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: `${location.origin}/reset` });
        return error ? say(error.message) : say("If that email has an account, a link to set a new password is on its way.", true);
      }
      if (mode === "up" && team) {
        const res = await supabase.auth.signUp({ email, password, options: { emailRedirectTo: `${location.origin}/`, data: { full_name: name.trim(), team: team.code } } });
        if (res.error) return say(/SEATS/.test(res.error.message) ? "That studio has no free seats. Ask its owner to upgrade." : /Database error|TEAM_INVITE/.test(res.error.message) ? "That team invite is used up or wrong." : res.error.message);
        if (!res.data.session) return say("Check your email to confirm your account.", true);
        location.href = "/"; return;
      }
      if (mode === "up") {
        const code = invite.trim().toUpperCase();
        const { data: valid } = await supabase.rpc("invite_valid", { c: code });
        if (!valid) return say("That invite code isn't valid or has already been used.");
        const res = await supabase.auth.signUp({ email, password,
          options: { emailRedirectTo: `${location.origin}/`, data: { full_name: name.trim(), invite: code } } });
        if (res.error) return say(/INVITE_REQUIRED|Database error/.test(res.error.message) ? "That invite code isn't valid or has already been used." : res.error.message);
        if (!res.data.session) return say("Check your email to confirm your account.", true);
        location.href = "/"; return;
      }
      const res = await supabase.auth.signInWithPassword({ email, password });
      if (res.error) return say(res.error.message === "Invalid login credentials" ? "Wrong email or password." : res.error.message);
      location.href = "/";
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
            : mode === "up" && team ? `You're invited to join ${team.org}. Create your account to start working together.`
            : mode === "up" ? `${APP_NAME} is invite-only for now. Enter the invite code you were given.`
              : `Video editing, engineered. Upload your cameras; ${APP_NAME} syncs, cuts and delivers the show.`}
        </p>
        {mode === "up" && (<>
          <label htmlFor="name">Your name</label>
          <input id="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required />
          {!team && (<>
            <label htmlFor="invite">Invite code</label>
            <input id="invite" className="mono" value={invite} onChange={(e) => setInvite(e.target.value.toUpperCase())} required autoCapitalize="characters" />
          </>)}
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
