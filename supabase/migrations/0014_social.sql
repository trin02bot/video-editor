-- Publishing: connected social accounts (tokens are server-only), scheduled posts, and their performance.
create table if not exists public.social_accounts (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references public.organizations(id) on delete cascade,
  platform text not null check (platform in ('youtube', 'instagram', 'facebook', 'tiktok')),
  name text not null default '',
  external_id text not null,
  status text not null default 'connected' check (status in ('connected', 'error')),
  error text,
  created_at timestamptz not null default now(),
  unique (org_id, platform, external_id)
);
alter table public.social_accounts enable row level security;
drop policy if exists social_accounts_read on public.social_accounts;
create policy social_accounts_read on public.social_accounts for select using (public.is_member(org_id));
drop policy if exists social_accounts_delete on public.social_accounts;
create policy social_accounts_delete on public.social_accounts for delete using (public.is_member(org_id));

create table if not exists public.social_tokens (            -- no policies: only the worker (service role) reads these
  account_id uuid primary key references public.social_accounts(id) on delete cascade,
  access_token text not null,
  refresh_token text,
  expires_at timestamptz,
  extra jsonb not null default '{}'::jsonb
);
alter table public.social_tokens enable row level security;

create table if not exists public.social_connects (           -- OAuth codes handed from the browser to the worker
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references public.organizations(id) on delete cascade,
  platform text not null check (platform in ('youtube', 'instagram', 'facebook', 'tiktok')),
  code text not null,
  redirect_uri text not null,
  verifier text,
  status text not null default 'pending' check (status in ('pending', 'done', 'failed')),
  error text,
  created_by uuid default auth.uid() references auth.users(id) on delete set null,
  created_at timestamptz not null default now()
);
alter table public.social_connects enable row level security;
drop policy if exists social_connects_members on public.social_connects;
create policy social_connects_members on public.social_connects for all using (public.is_member(org_id)) with check (public.is_member(org_id));

create table if not exists public.posts (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references public.organizations(id) on delete cascade,
  project_id uuid references public.projects(id) on delete set null,
  deliverable_id uuid references public.deliverables(id) on delete set null,
  account_id uuid references public.social_accounts(id) on delete set null,
  platform text not null,
  title text not null default '',
  caption text not null default '',
  clip_title text not null default '',
  scheduled_at timestamptz not null default now(),
  status text not null default 'scheduled' check (status in ('scheduled', 'posting', 'posted', 'failed', 'canceled')),
  external_id text, url text, error text,
  views bigint, likes bigint, comments bigint, shares bigint, stats_at timestamptz,
  created_by uuid default auth.uid() references auth.users(id) on delete set null,
  created_at timestamptz not null default now()
);
alter table public.posts enable row level security;
drop policy if exists posts_members on public.posts;
create policy posts_members on public.posts for all using (public.is_member(org_id)) with check (public.is_member(org_id));
create index if not exists posts_due on public.posts(status, scheduled_at);
create index if not exists posts_project on public.posts(project_id);
