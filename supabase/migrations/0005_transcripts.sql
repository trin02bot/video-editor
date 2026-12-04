-- Word-level transcript per project (master-timeline seconds + speaker index), written by the worker,
-- read by the app's transcript editor. words: [[start, end, text, speaker slug or ''], ...]
create table if not exists public.transcripts (
  project_id uuid primary key references public.projects(id) on delete cascade,
  words jsonb not null default '[]',
  updated_at timestamptz not null default now()
);
alter table public.transcripts enable row level security;
drop policy if exists transcripts_read on public.transcripts;
create policy transcripts_read on public.transcripts for select
  using (exists (select 1 from public.projects p where p.id = project_id and public.is_member(p.org_id)));
