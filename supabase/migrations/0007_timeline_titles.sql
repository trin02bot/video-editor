-- Final-time -> master-time map of the latest full edit (lets the app cut the finished video by its own clock),
-- and a per-person lower-third line under the name.
alter table public.transcripts add column if not exists keep jsonb;
alter table public.transcripts add column if not exists keep_fps integer;
alter table public.transcripts add column if not exists keep_job uuid;
alter table public.people add column if not exists title text not null default '';
