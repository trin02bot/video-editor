-- Reels Studio: short phone videos edited into branded, captioned reels.
-- A reel is a project with kind = 'reel' (one camera, one file), so it reuses uploads, jobs, deliverables,
-- permissions and deletion. Its choices (template, opening wording, settings, caption fixes) live in projects.reel.
alter table public.projects add column if not exists kind text not null default 'episode';
alter table public.projects drop constraint if exists projects_kind_check;
alter table public.projects add constraint projects_kind_check check (kind in ('episode', 'reel'));
alter table public.projects add column if not exists reel jsonb not null default '{}'::jsonb;
create index if not exists projects_org_kind on public.projects (org_id, kind, created_at desc);

-- Reel jobs (edit or re-render one reel). They don't count against the plan's monthly episodes.
alter table public.jobs drop constraint if exists jobs_kind_check;
alter table public.jobs add constraint jobs_kind_check
  check (kind in ('full', 'preview', 'inspect', 'redo', 'audio_check', 'delete', 'excerpt', 'reel'));

-- Brand kits: a full palette and fonts, so reel templates match each client's brand.
-- Empty values are derived from the main color by the engine.
alter table public.brand_kits add column if not exists secondary text not null default '';
alter table public.brand_kits add column if not exists ink text not null default '';        -- dark color (bands, text on light)
alter table public.brand_kits add column if not exists paper text not null default '';      -- light color (paper, text on dark)
alter table public.brand_kits add column if not exists highlight text not null default '';  -- marker / emphasis color
alter table public.brand_kits add column if not exists fonts jsonb not null default '{}'::jsonb;   -- {"headline": "Anton", "body": "Inter"}
