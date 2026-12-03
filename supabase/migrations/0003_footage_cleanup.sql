-- Raw footage is deleted automatically after delivery (see engine/studio/cleanup.py).
-- footage_delete_at: when the cleaner may delete it (set by the worker after a successful edit, or "now" from the app);
-- footage_deleted_at: when it was deleted (editing is disabled from then on).
alter table public.projects
  add column if not exists footage_delete_at timestamptz,
  add column if not exists footage_deleted_at timestamptz;
