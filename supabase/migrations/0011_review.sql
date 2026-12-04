-- Client review: status, notes at exact moments, approval; camera shots per edit (for the switch strip).
alter table public.projects add column if not exists review_status text not null default 'none'
  check (review_status in ('none', 'ready', 'changes', 'approved'));
alter table public.projects add column if not exists approved_at timestamptz;
alter table public.transcripts add column if not exists shots jsonb;
create table if not exists public.review_notes (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.projects(id) on delete cascade,
  job_id uuid,
  t numeric not null,
  master_t numeric,
  body text not null,
  author_id uuid references auth.users(id) on delete set null,
  author_name text not null default '',
  status text not null default 'draft' check (status in ('draft', 'sent', 'resolved')),
  created_at timestamptz not null default now()
);
alter table public.review_notes enable row level security;
drop policy if exists review_notes_all on public.review_notes;
create policy review_notes_all on public.review_notes for all
  using (exists (select 1 from public.projects p where p.id = project_id and public.is_member(p.org_id)))
  with check (exists (select 1 from public.projects p where p.id = project_id and public.is_member(p.org_id)));
create index if not exists review_notes_project on public.review_notes(project_id, t);
