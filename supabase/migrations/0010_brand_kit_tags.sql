-- Default name-tag style per show (episodes can override it).
alter table public.brand_kits add column if not exists lower_thirds jsonb;
