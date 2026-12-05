-- Client review links: anyone with the link can watch the latest episode, leave notes and approve, no account needed.
create table if not exists public.review_links (
  id uuid primary key default gen_random_uuid(),
  token text not null unique default encode(extensions.gen_random_bytes(18), 'hex'),
  project_id uuid not null references public.projects(id) on delete cascade,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  expires_at timestamptz default now() + interval '60 days',
  revoked_at timestamptz
);
alter table public.review_links enable row level security;
drop policy if exists review_links_members on public.review_links;
create policy review_links_members on public.review_links for all
  using (exists (select 1 from public.projects p where p.id = project_id and public.is_member(p.org_id)))
  with check (exists (select 1 from public.projects p where p.id = project_id and public.is_member(p.org_id)));

create or replace function public._review_link(tok text) returns uuid language sql stable security definer set search_path = public as $$
  select project_id from public.review_links where token = tok and revoked_at is null and (expires_at is null or expires_at > now())
$$;
revoke all on function public._review_link(text) from public, anon, authenticated;

-- what the review page needs, by token
create or replace function public.review_link_info(tok text) returns jsonb language plpgsql stable security definer set search_path = public as $$
declare pid uuid := public._review_link(tok); r jsonb;
begin
  if pid is null then return null; end if;
  select jsonb_build_object(
    'project', jsonb_build_object('id', p.id, 'name', p.name, 'review_status', p.review_status, 'approved_at', p.approved_at),
    'show', coalesce(b.show_name, ''), 'accent', coalesce(b.accent, '#2F8BFF'), 'org', coalesce(o.name, ''),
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

create or replace function public.review_link_note(tok text, at numeric, master_at numeric, body text, who text) returns uuid
language plpgsql security definer set search_path = public as $$
declare pid uuid := public._review_link(tok); nid uuid;
begin
  if pid is null then raise exception 'This review link has expired.'; end if;
  if length(trim(body)) = 0 or length(body) > 4000 then raise exception 'Write a note first.'; end if;
  insert into public.review_notes(project_id, t, master_t, body, author_name, status)
  values (pid, at, master_at, trim(body), left(coalesce(nullif(trim(who), ''), 'Client'), 80), 'sent') returning id into nid;
  update public.projects set review_status = 'changes' where id = pid and review_status <> 'approved';
  return nid;
end $$;

create or replace function public.review_link_approve(tok text, who text) returns void
language plpgsql security definer set search_path = public as $$
declare pid uuid := public._review_link(tok);
begin
  if pid is null then raise exception 'This review link has expired.'; end if;
  update public.projects set review_status = 'approved', approved_at = now() where id = pid;
  insert into public.review_notes(project_id, t, body, author_name, status)
  values (pid, 0, 'Approved the episode.', left(coalesce(nullif(trim(who), ''), 'Client'), 80), 'resolved');
end $$;

grant execute on function public.review_link_info(text), public.review_link_note(text, numeric, numeric, text, text), public.review_link_approve(text, text) to anon, authenticated;

-- link holders can stream the shared episode file (only episodes of projects with a live link)
create or replace function public._review_link_file(path text) returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.deliverables d join public.review_links r on r.project_id = d.project_id
                 where d.storage_path = path and d.kind = 'episode' and r.revoked_at is null and (r.expires_at is null or r.expires_at > now()))
$$;
grant execute on function public._review_link_file(text) to anon, authenticated;
drop policy if exists deliverables_review_link on storage.objects;
create policy deliverables_review_link on storage.objects for select to anon, authenticated
  using (bucket_id = 'deliverables' and public._review_link_file(name));
