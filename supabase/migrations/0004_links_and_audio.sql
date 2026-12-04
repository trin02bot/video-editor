-- Footage can come from shared Google Drive / Dropbox links (fetched by the worker), not only uploads,
-- and a project can include audio-only recordings (recorder / mixer / lav mics).
alter table public.files alter column storage_path drop not null;
alter table public.files add column if not exists source_url text;
alter table public.files drop constraint if exists files_has_source;
alter table public.files add constraint files_has_source check (storage_path is not null or source_url is not null);

-- cameras.kind: 'video' (a camera) or 'audio' (an audio-only recording);
-- cameras.mic_for: for audio, the person slug whose mic it is, or 'mix' for a full mix / room recording.
alter table public.cameras add column if not exists kind text not null default 'video' check (kind in ('video', 'audio'));
alter table public.cameras add column if not exists mic_for text;
