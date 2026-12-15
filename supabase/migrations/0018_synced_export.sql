alter table public.jobs drop constraint if exists jobs_kind_check;
alter table public.jobs add constraint jobs_kind_check
  check (kind in ('full', 'preview', 'inspect', 'redo', 'audio_check', 'delete', 'excerpt', 'reel', 'synced_export'));
