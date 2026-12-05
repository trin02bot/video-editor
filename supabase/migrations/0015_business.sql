-- Business: plan features (seats, white label, watermark), Stripe payment links, trials, teams, white-label branding, landing showcase.
alter table public.plans add column if not exists seats integer default 1;            -- null = unlimited
alter table public.plans add column if not exists white_label boolean not null default false;
alter table public.plans add column if not exists watermark boolean not null default false;
alter table public.plans add column if not exists stripe_link text;                   -- Stripe Payment Link URL
alter table public.plans add column if not exists stripe_price text;                  -- its price id (price_...), to recognise payments
alter table public.plans add column if not exists blurb text not null default '';
update public.plans set watermark = true, seats = 1 where id = 'trial';
update public.plans set seats = 1 where id = 'starter';
update public.plans set seats = 3 where id = 'pro';
update public.plans set seats = 10, white_label = true where id = 'studio';
update public.plans set seats = null, white_label = true where id = 'unlimited';
drop policy if exists plans_admin on public.plans;
create policy plans_admin on public.plans for update using (public.is_platform_admin()) with check (public.is_platform_admin());

alter table public.organizations add column if not exists trial_ends_at timestamptz;
alter table public.organizations add column if not exists white_label jsonb not null default '{}'::jsonb;   -- {name, logo_url, accent}
alter table public.organizations add column if not exists stripe_customer text;
alter table public.organizations add column if not exists stripe_subscription text;
update public.organizations set trial_ends_at = created_at + interval '14 days' where plan = 'trial' and trial_ends_at is null;

alter table public.members add column if not exists email text;
update public.members m set email = u.email from auth.users u where u.id = m.user_id and m.email is null;

-- Owners/admins set the white-label branding (only used when their plan includes it).
create or replace function public.set_white_label(v jsonb) returns void
language sql security definer set search_path = public as $$
  update public.organizations set white_label = jsonb_strip_nulls(jsonb_build_object(
      'name', left(nullif(trim(v->>'name'), ''), 60), 'logo_url', left(nullif(trim(v->>'logo_url'), ''), 500), 'accent', left(nullif(trim(v->>'accent'), ''), 9)))
  where id in (select org_id from public.members where user_id = auth.uid() and role in ('owner', 'admin'))
$$;
grant execute on function public.set_white_label(jsonb) to authenticated;

-- Team invites: join an existing studio (seat limits apply).
create table if not exists public.team_invites (
  code text primary key default upper(encode(extensions.gen_random_bytes(5), 'hex')),
  org_id uuid not null references public.organizations(id) on delete cascade,
  role text not null default 'member' check (role in ('member', 'admin')),
  uses_left integer not null default 1,
  created_by uuid default auth.uid() references auth.users(id) on delete set null,
  created_at timestamptz not null default now()
);
alter table public.team_invites enable row level security;
drop policy if exists team_invites_admins on public.team_invites;
create policy team_invites_admins on public.team_invites for all
  using (exists (select 1 from public.members m where m.org_id = team_invites.org_id and m.user_id = auth.uid() and m.role in ('owner', 'admin')))
  with check (exists (select 1 from public.members m where m.org_id = team_invites.org_id and m.user_id = auth.uid() and m.role in ('owner', 'admin')));

create or replace function public.team_invite_info(c text) returns text
language sql stable security definer set search_path = public as $$
  select o.name from public.team_invites t join public.organizations o on o.id = t.org_id where t.code = upper(trim(c)) and t.uses_left > 0
$$;
grant execute on function public.team_invite_info(text) to anon, authenticated;

create or replace function public._join_team(c text, uid uuid, mail text) returns uuid
language plpgsql security definer set search_path = public as $$
declare t public.team_invites%rowtype; cap integer; n integer;
begin
  select * into t from public.team_invites where code = upper(trim(c)) and uses_left > 0 for update;
  if not found then raise exception 'TEAM_INVITE: this team invite is used up or wrong'; end if;
  select pl.seats into cap from public.organizations o join public.plans pl on pl.id = o.plan where o.id = t.org_id;
  select count(*) into n from public.members where org_id = t.org_id;
  if cap is not null and n >= cap then raise exception 'SEATS: this studio has no free seats - its owner can upgrade the plan'; end if;
  update public.team_invites set uses_left = uses_left - 1 where code = t.code;
  insert into public.members (org_id, user_id, role, email) values (t.org_id, uid, t.role, mail) on conflict do nothing;
  return t.org_id;
end $$;
revoke all on function public._join_team(text, uuid, text) from public, anon, authenticated;

-- signed-in people accept a team invite (they move to that studio)
create or replace function public.join_team(c text) returns uuid
language plpgsql security definer set search_path = public as $$
declare o uuid; mail text;
begin
  select email into mail from auth.users where id = auth.uid();
  o := public._join_team(c, auth.uid(), mail);
  delete from public.members where user_id = auth.uid() and org_id <> o
    and org_id in (select id from public.organizations x where not exists (select 1 from public.projects p where p.org_id = x.id));
  return o;
end $$;
grant execute on function public.join_team(text) to authenticated;

create or replace function public.remove_member(uid uuid) returns void
language sql security definer set search_path = public as $$
  delete from public.members m where m.user_id = uid and m.role <> 'owner'
    and m.org_id in (select org_id from public.members where user_id = auth.uid() and role in ('owner', 'admin'))
$$;
grant execute on function public.remove_member(uuid) to authenticated;

-- New accounts: a team invite joins that studio; otherwise an invite code makes a new studio (trials run 14 days).
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
declare o uuid; inv public.invites%rowtype; team text := coalesce(new.raw_user_meta_data->>'team', '');
begin
  if team <> '' then
    perform public._join_team(team, new.id, new.email);
    return new;
  end if;
  select * into inv from public.invites where code = upper(trim(coalesce(new.raw_user_meta_data->>'invite', ''))) and uses_left > 0 for update;
  if not found then
    raise exception 'INVITE_REQUIRED: a valid invite code is needed to create an account';
  end if;
  update public.invites set uses_left = uses_left - 1 where code = inv.code;
  insert into public.organizations (name, plan, trial_ends_at)
  values (coalesce(nullif(new.raw_user_meta_data->>'org_name', ''), nullif(new.raw_user_meta_data->>'full_name', ''),
                   split_part(new.email, '@', 1)) || '''s studio', inv.plan,
          case when inv.plan = 'trial' then now() + interval '14 days' end)
  returning id into o;
  insert into public.members (org_id, user_id, role, email) values (o, new.id, 'owner', new.email);
  return new;
end $$;

-- Trials end after 14 days (re-edits of existing episodes stay free).
create or replace function public.check_episode_allowance() returns trigger
language plpgsql security definer set search_path = public as $$
declare org uuid; lim integer; pl text; ends timestamptz;
begin
  if new.kind <> 'full' then return new; end if;
  if exists (select 1 from public.jobs where project_id = new.project_id and kind = 'full') then return new; end if;
  select p.org_id into org from public.projects p where p.id = new.project_id;
  select x.episodes_per_month, o.plan, o.trial_ends_at into lim, pl, ends from public.organizations o join public.plans x on x.id = o.plan where o.id = org;
  if pl = 'trial' and ends is not null and ends < now() then
    raise exception 'PLAN_LIMIT: the free trial has ended';
  end if;
  if lim is not null and public.episodes_used(org) >= lim then
    raise exception 'PLAN_LIMIT: this month''s episodes are used up';
  end if;
  return new;
end $$;

-- Review links show the agency's own brand when their plan includes white label.
create or replace function public.org_brand(o uuid) returns jsonb
language sql stable security definer set search_path = public as $$
  select case when pl.white_label then x.white_label else '{}'::jsonb end
  from public.organizations x join public.plans pl on pl.id = x.plan where x.id = o
$$;
grant execute on function public.org_brand(uuid) to anon, authenticated;

-- Landing-page showcase: one project the platform admin picks; its stills, episode and first clips are public.
create table if not exists public.showcase (
  id integer primary key default 1 check (id = 1),
  project_id uuid references public.projects(id) on delete set null,
  headline text not null default '',
  updated_at timestamptz not null default now()
);
alter table public.showcase enable row level security;
drop policy if exists showcase_admin on public.showcase;
create policy showcase_admin on public.showcase for all using (public.is_platform_admin()) with check (public.is_platform_admin());

create or replace function public.showcase_files() returns jsonb
language sql stable security definer set search_path = public as $$
  with s as (select project_id, headline from public.showcase where id = 1),
  latest as (select d.* from public.deliverables d join s on d.project_id = s.project_id)
  select case when (select project_id from s) is null then null else jsonb_build_object(
    'headline', (select headline from s),
    'name', (select name from public.projects where id = (select project_id from s)),
    'before', coalesce((select jsonb_agg(storage_path) from (select distinct on (title) storage_path, title from latest where kind = 'inspect' order by title, created_at desc limit 4) x), '[]'::jsonb),
    'episode', (select storage_path from latest where kind = 'episode' order by created_at desc limit 1),
    'clips', coalesce((select jsonb_agg(storage_path) from (select storage_path from latest where kind in ('short', 'viral')
                         and job_id = (select job_id from latest where kind = 'short' order by created_at desc limit 1) order by title limit 3) x), '[]'::jsonb),
    'thumb', (select storage_path from latest where kind = 'thumbnail' order by created_at desc limit 1)) end
$$;
grant execute on function public.showcase_files() to anon, authenticated;

create or replace function public._showcase_file(path text) returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from jsonb_array_elements_text(
    coalesce(public.showcase_files()->'before', '[]') || coalesce(public.showcase_files()->'clips', '[]')
    || jsonb_build_array(public.showcase_files()->>'episode', public.showcase_files()->>'thumb')) f where f = path)
$$;
grant execute on function public._showcase_file(text) to anon, authenticated;
drop policy if exists deliverables_showcase on storage.objects;
create policy deliverables_showcase on storage.objects for select to anon, authenticated
  using (bucket_id = 'deliverables' and public._showcase_file(name));

-- review links carry the agency's brand
create or replace function public.review_link_info(tok text) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare pid uuid := public._review_link(tok); r jsonb;
begin
  if pid is null then return null; end if;
  select jsonb_build_object(
    'project', jsonb_build_object('id', p.id, 'name', p.name, 'review_status', p.review_status, 'approved_at', p.approved_at),
    'show', coalesce(b.show_name, ''), 'accent', coalesce(b.accent, '#2F8BFF'), 'org', coalesce(o.name, ''),
    'brand', public.org_brand(p.org_id),
    'episode', (select jsonb_build_object('path', d.storage_path, 'job_id', d.job_id) from public.deliverables d
                where d.project_id = p.id and d.kind = 'episode' order by d.created_at desc limit 1),
    'timeline', (select jsonb_build_object('keep', t.keep, 'fps', t.keep_fps) from public.transcripts t where t.project_id = p.id),
    'notes', coalesce((select jsonb_agg(jsonb_build_object('id', n.id, 't', n.t, 'body', n.body, 'author_name', n.author_name, 'status', n.status) order by n.t)
                       from public.review_notes n where n.project_id = p.id and n.status <> 'resolved'), '[]'::jsonb))
  into r
  from public.projects p left join public.brand_kits b on b.id = p.brand_kit_id left join public.organizations o on o.id = p.org_id
  where p.id = pid;
  return r;
end $$;
