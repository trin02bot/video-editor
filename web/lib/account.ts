import { supabase } from "@/lib/supabase";

export type Plan = { id: string; name: string; episodes_per_month: number | null; price_cents: number | null; max_minutes: number; sort: number; public: boolean };
export type Account = {
  userId: string; email: string; name: string;
  org: { id: string; name: string; plan: string; is_platform_admin: boolean };
  plan: Plan | null; used: number; plans: Plan[];
};

/** The signed-in person, their studio, its plan and this month's episode count. */
export async function loadAccount(): Promise<Account | null> {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) return null;
  const { data: m } = await supabase.from("members").select("org_id").eq("user_id", u.user.id).limit(1).maybeSingle();
  if (!m) return null;
  const [{ data: org }, { data: plans }, { data: used }] = await Promise.all([
    supabase.from("organizations").select("id, name, plan, is_platform_admin").eq("id", m.org_id).single(),
    supabase.from("plans").select("*").order("sort"),
    supabase.rpc("episodes_used", { org: m.org_id }),
  ]);
  const ps = (plans ?? []) as Plan[];
  return {
    userId: u.user.id, email: u.user.email ?? "",
    name: ((u.user.user_metadata?.full_name as string) || "").trim(),
    org: org as Account["org"], plan: ps.find((p) => p.id === org?.plan) ?? null, used: (used as number) ?? 0, plans: ps,
  };
}

export const firstName = (a: Account | null) => (a?.name ? a.name.split(" ")[0] : (a?.email ?? "").split("@")[0]);
export const price = (p: Plan) => (p.price_cents == null ? "Contact us" : p.price_cents === 0 ? "Free" : `$${(p.price_cents / 100).toFixed(0)}/mo`);
