"use client";
import { here } from "@/lib/base";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import Logo from "@/components/Logo";

/** Where the "reset your password" email lands: set a new password. */
export default function Reset() {
  const [ready, setReady] = useState(false); const [password, setPassword] = useState("");
  const [msg, setMsg] = useState(""); const [ok, setOk] = useState(false); const [busy, setBusy] = useState(false);
  useEffect(() => {
    (async () => {
      const code = new URLSearchParams(location.search).get("code");
      if (code) {
        const { error } = await supabase.auth.exchangeCodeForSession(code);
        if (error) { setMsg("This reset link has expired or was already used. Ask for a new one from the sign-in page."); return; }
      }
      const { data } = await supabase.auth.getSession();
      if (data.session) setReady(true);
      else setMsg("This reset link has expired or was already used. Ask for a new one from the sign-in page.");
    })();
  }, []);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setBusy(true);
    const { error } = await supabase.auth.updateUser({ password });
    setBusy(false);
    if (error) { setMsg(error.message); setOk(false); return; }
    setOk(true); setMsg("Password updated. Taking you to your dashboard…"); setTimeout(() => { location.href = here("/"); }, 1200);
  }
  return (
    <div style={{ width: "100%", minHeight: "100vh", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "40px 16px", gap: 28 }}>
      <Logo size={40} />
      <form className="card" onSubmit={save} style={{ width: "100%", maxWidth: 440, padding: 32, borderRadius: 28 }}>
        <div className="eyebrow">New password</div>
        <h1 style={{ fontSize: 34 }}>Set a new <em>password.</em></h1>
        {ready && (<>
          <label htmlFor="password">New password</label>
          <input id="password" type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} />
          <button type="submit" disabled={busy} style={{ width: "100%", marginTop: 22 }}>{busy ? "Saving…" : "Save password"}</button>
        </>)}
        {msg && <p className={ok ? "ok" : "bad"} role="alert">{msg}</p>}
        {!ready && !ok && <p><a href={here("/login")}>Back to sign in</a></p>}
      </form>
    </div>
  );
}
