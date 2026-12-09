-- Paid access through Stripe.
-- Checkout happens on tubbsmarketing.com. Its Stripe webhook (service role) creates a one-use sign-up code
-- for each paid checkout and keeps each studio's plan in step with its subscription. A studio whose
-- subscription ends moves to the 'inactive' plan: the app shows a "subscription inactive" screen and the
-- database refuses new episode edits (0 episodes a month).

-- Prices (cents a month) and the plan for studios without an active subscription.
insert into public.plans (id, name, episodes_per_month, price_cents, sort, public)
values ('inactive', 'No active subscription', 0, null, -1, false)
on conflict (id) do nothing;
update public.plans set price_cents = 14900 where id = 'starter';
update public.plans set price_cents = 29900 where id = 'pro';
update public.plans set price_cents = 59900 where id = 'studio';
update public.plans set public = false where id = 'trial';   -- paid only; admins can still issue trial codes

-- Billing details on each studio (written only by the webhook, with the service role).
alter table public.organizations add column if not exists stripe_customer_id text;
alter table public.organizations add column if not exists stripe_subscription_id text;
alter table public.organizations add column if not exists subscription_status text;
create index if not exists organizations_stripe_sub on public.organizations (stripe_subscription_id);

-- Sign-up codes made by a paid checkout carry the subscription they belong to.
alter table public.invites add column if not exists email text;
alter table public.invites add column if not exists stripe_customer_id text;
alter table public.invites add column if not exists stripe_subscription_id text;
alter table public.invites add column if not exists stripe_session_id text;
create unique index if not exists invites_stripe_session on public.invites (stripe_session_id);

-- New accounts still need a valid code; a paid code also links the new studio to its subscription.
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
declare o uuid; inv public.invites%rowtype;
begin
  select * into inv from public.invites where code = upper(trim(coalesce(new.raw_user_meta_data->>'invite', ''))) and uses_left > 0 for update;
  if not found then
    raise exception 'INVITE_REQUIRED: a valid invite code is needed to create an account';
  end if;
  update public.invites set uses_left = uses_left - 1 where code = inv.code;
  insert into public.organizations (name, plan, stripe_customer_id, stripe_subscription_id, subscription_status)
  values (coalesce(nullif(new.raw_user_meta_data->>'org_name', ''), nullif(new.raw_user_meta_data->>'full_name', ''),
                   split_part(new.email, '@', 1)) || '''s studio', inv.plan,
          inv.stripe_customer_id, inv.stripe_subscription_id, case when inv.stripe_subscription_id is null then null else 'active' end)
  returning id into o;
  insert into public.members (org_id, user_id, role) values (o, new.id, 'owner');
  return new;
end $$;
