import { abs } from "@/lib/base";
import { supabase } from "@/lib/supabase";

export type Platform = "youtube" | "instagram" | "facebook" | "tiktok";
export type SocialAccount = { id: string; org_id: string; platform: Platform; name: string; status: string; error: string | null };
export type Post = {
  id: string; project_id: string | null; deliverable_id: string | null; account_id: string | null; platform: Platform; title: string; caption: string;
  clip_title: string; scheduled_at: string; status: "scheduled" | "posting" | "posted" | "failed" | "canceled"; url: string | null; error: string | null;
  views: number | null; likes: number | null; comments: number | null; shares: number | null; stats_at: string | null;
};

export const PLATFORMS: { id: Platform; label: string; color: string; clientId?: string }[] = [
  { id: "youtube", label: "YouTube", color: "#FF3B3B", clientId: process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID },
  { id: "instagram", label: "Instagram", color: "#E1306C", clientId: process.env.NEXT_PUBLIC_META_APP_ID },
  { id: "tiktok", label: "TikTok", color: "#25F4EE", clientId: process.env.NEXT_PUBLIC_TIKTOK_CLIENT_KEY },
  { id: "facebook", label: "Facebook", color: "#3B82F6", clientId: process.env.NEXT_PUBLIC_META_APP_ID },
];
export const label = (p: string) => PLATFORMS.find((x) => x.id === p)?.label ?? p;

const b64url = (b: ArrayBuffer | Uint8Array) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** Send the browser to the platform's sign-in; it comes back to /connect/callback. */
export async function startConnect(p: Platform, orgId: string) {
  const cfg = PLATFORMS.find((x) => x.id === p)!;
  if (!cfg.clientId) throw new Error(`${cfg.label} publishing isn't switched on yet.`);
  const redirect = abs(`/connect/callback`);
  const state = `${p}.${orgId}.${b64url(crypto.getRandomValues(new Uint8Array(12)))}`;
  sessionStorage.setItem("oauth_state", state);
  const q = (o: Record<string, string>) => new URLSearchParams(o).toString();
  if (p === "youtube") {
    location.href = `https://accounts.google.com/o/oauth2/v2/auth?${q({ client_id: cfg.clientId, redirect_uri: redirect, response_type: "code", access_type: "offline", prompt: "consent", state,
      scope: "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly" })}`;
  } else if (p === "instagram" || p === "facebook") {
    const scope = p === "instagram"
      ? "instagram_basic,instagram_content_publish,instagram_manage_insights,pages_show_list,pages_read_engagement,business_management"
      : "pages_show_list,pages_read_engagement,pages_manage_posts,read_insights";
    location.href = `https://www.facebook.com/v21.0/dialog/oauth?${q({ client_id: cfg.clientId, redirect_uri: redirect, response_type: "code", state, scope })}`;
  } else {
    const verifier = b64url(crypto.getRandomValues(new Uint8Array(32)));
    sessionStorage.setItem("oauth_verifier", verifier);
    const challenge = b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
    location.href = `https://www.tiktok.com/v2/auth/authorize/?${q({ client_key: cfg.clientId, redirect_uri: redirect, response_type: "code", state,
      scope: "user.info.basic,video.publish,video.upload,video.list", code_challenge: challenge, code_challenge_method: "S256" })}`;
  }
}

export async function loadSocial(orgId: string) {
  const [{ data: a }, { data: c }] = await Promise.all([
    supabase.from("social_accounts").select("*").eq("org_id", orgId).order("created_at"),
    supabase.from("social_connects").select("id, platform, status, error, created_at").eq("org_id", orgId).order("created_at", { ascending: false }).limit(5),
  ]);
  return { accounts: (a ?? []) as SocialAccount[], connects: (c ?? []) as { id: string; platform: Platform; status: string; error: string | null }[] };
}
