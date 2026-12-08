"use client";
import { here, abs } from "@/lib/base";
import { useEffect, useState } from "react";
import Link from "next/link";
import { supabase } from "@/lib/supabase";
import { label } from "@/lib/social";

/** Back from the platform's sign-in: hand the one-time code to the server, then wait for the account to appear. */
export default function ConnectCallback() {
  const [msg, setMsg] = useState("Connecting…"); const [done, setDone] = useState(false);
  useEffect(() => {
    (async () => {
      const u = new URLSearchParams(location.search);
      const code = u.get("code"), state = u.get("state") ?? "", err = u.get("error_description") || u.get("error");
      const [platform, orgId] = state.split(".");
      if (err) { setMsg(`${label(platform)} didn't connect: ${err}`); setDone(true); return; }
      if (!code || state !== sessionStorage.getItem("oauth_state")) { setMsg("That sign-in link is out of date. Start again from the Plan page."); setDone(true); return; }
      const { data, error } = await supabase.from("social_connects").insert({
        org_id: orgId, platform, code, redirect_uri: abs(`/connect/callback`), verifier: sessionStorage.getItem("oauth_verifier"),
      }).select("id").single();
      sessionStorage.removeItem("oauth_state"); sessionStorage.removeItem("oauth_verifier");
      if (error || !data) { setMsg("We couldn't save the connection. Try again."); setDone(true); return; }
      setMsg(`Finishing the ${label(platform)} connection. This takes up to five minutes; you can leave this page.`);
      for (let i = 0; i < 80; i++) {
        await new Promise((r) => setTimeout(r, 5000));
        const { data: c } = await supabase.from("social_connects").select("status, error").eq("id", data.id).single();
        if (c?.status === "done") { location.href = here("/account#publishing"); return; }
        if (c?.status === "failed") { setMsg(`${label(platform)} didn't connect: ${c.error}`); setDone(true); return; }
      }
      setDone(true);
    })();
  }, []);
  return (
    <div className="card" style={{ maxWidth: 560, margin: "60px auto" }}>
      <h2 style={{ marginTop: 0 }}>Connect account</h2>
      <p className="muted">{msg}</p>
      {done && <Link className="btn" href="/account#publishing">Back to Plan</Link>}
    </div>
  );
}
