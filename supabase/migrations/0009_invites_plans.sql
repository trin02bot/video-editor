-- Invite-only sign-up, plans with a monthly episode allowance, and a platform-admin flag.

-- Plans (prices/limits edited here or in the table; episodes null = unlimited)
create table if not exists public.plans (
  id text primary key,
  name text not null,
  episodes_per_month integer,              -- null = unlimited
  price_cents integer,                     -- null = "contact us" until Stripe is connected
  max_minutes integer not null default 180,
  sort integer not null default 0,
  public boolean not null default true
);
alter table public.plans enable row level security;
drop policy if exists plans_read on public.plans;
create policy plans_read on public.plans for select using (true);
insert into public.plans (id, name, episodes_per_month, price_cents, sort, public) values
  ('trial', 'Trial', 1, 0, 0, true),
  ('starter', 'Starter', 4, null, 1, true),
  ('pro', 'Pro', 10, null, 2, true),
  ('studio', 'Studio', 25, null, 3, true),
  ('unlimited', 'Unlimited (internal)', null, null, 9, false)
on conflict (id) do nothing;

alter table public.organizations add column if not exists is_platform_admin boolean not null default false;
alter table public.organizations alter column plan set default 'trial';

-- Invite codes
create table if not exists public.invites (
  code text primary key,
  plan text not null default 'trial' references public.plans(id),
  uses_left integer not null default 1,
  note text not null default '',
  created_at timestamptz not null default now(),
  created_by uuid references auth.users(id) on delete set null
);
alter table public.invites enable row level security;
create or replace function public.is_platform_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.members m join public.organizations o on o.id = m.org_id
                 where m.user_id = auth.uid() and o.is_platform_admin)
$$;
drop policy if exists invites_admin on public.invites;
create policy invites_admin on public.invites for all using (public.is_platform_admin()) with check (public.is_platform_admin());

-- Anyone can ask whether a code is valid (to show a friendly message), nothing else.
create or replace function public.invite_valid(c text) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.invites where code = upper(trim(c)) and uses_left > 0)
$$;
grant execute on function public.invite_valid(text) to anon, authenticated;

-- New accounts need a valid invite code; it sets their plan and is used up.
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
declare o uuid; inv public.invites%rowtype;
begin
  select * into inv from public.invites where code = upper(trim(coalesce(new.raw_user_meta_data->>'invite', ''))) and uses_left > 0 for update;
  if not found then
    raise exception 'INVITE_REQUIRED: a valid invite code is needed to create an account';
  end if;
  update public.invites set uses_left = uses_left - 1 where code = inv.code;
  insert into public.organizations (name, plan)
  values (coalesce(nullif(new.raw_user_meta_data->>'org_name', ''), nullif(new.raw_user_meta_data->>'full_name', ''),
                   split_part(new.email, '@', 1)) || '''s studio', inv.plan)
  returning id into o;
  insert into public.members (org_id, user_id, role) values (o, new.id, 'owner');
  return new;
end $$;

-- Episodes used this month: projects whose first full edit started this calendar month (UTC).
create or replace function public.episodes_used(org uuid) returns integer
language sql stable security definer set search_path = public as $$
  select count(*)::int from (
    select p.id, min(j.created_at) first_edit from public.projects p join public.jobs j on j.project_id = p.id
    where p.org_id = org and (public.is_member(org) or auth.uid() is null) and j.kind = 'full' and coalesce(j.error, '') not like 'Skipped:%'
    group by p.id) x
  where x.first_edit >= date_trunc('month', now())
$$;
grant execute on function public.episodes_used(uuid) to authenticated;

-- Starting the first full edit of a new episode counts against the plan.
create or replace function public.check_episode_allowance() returns trigger
language plpgsql security definer set search_path = public as $$
declare org uuid; lim integer;
begin
  if new.kind <> 'full' then return new; end if;
  if exists (select 1 from public.jobs where project_id = new.project_id and kind = 'full') then return new; end if;   -- re-edits are free
  select p.org_id into org from public.projects p where p.id = new.project_id;
  select pl.episodes_per_month into lim from public.organizations o join public.plans pl on pl.id = o.plan where o.id = org;
  if lim is not null and public.episodes_used(org) >= lim then
    raise exception 'PLAN_LIMIT: this month''s episodes are used up';
  end if;
  return new;
end $$;
drop trigger if exists jobs_episode_allowance on public.jobs;
create trigger jobs_episode_allowance before insert on public.jobs for each row execute function public.check_episode_allowance();

-- Members can rename their own studio (nothing else on the organization row).
create or replace function public.set_org_name(n text) returns void
language sql security definer set search_path = public as $$
  update public.organizations set name = left(trim(n), 80)
  where id in (select org_id from public.members where user_id = auth.uid() and role in ('owner', 'admin')) and trim(n) <> ''
$$;
grant execute on function public.set_org_name(text) to authenticated;

-- The platform owner's studios: admin, unlimited.
update public.organizations set is_platform_admin = true, plan = 'unlimited'
where id in (select m.org_id from public.members m join auth.users u on u.id = m.user_id
             where u.email in ('trinitytubbs1@gmail.com', 'trinitytubbs2@gmail.com'));
