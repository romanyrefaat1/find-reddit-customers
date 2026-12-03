-- Run this in your Supabase SQL Editor to create the tables and enable Realtime.

create table if not exists public.research_runs (
  id text primary key,
  website_url text not null,
  target_audience text not null,
  pricing_tier text not null default 'private',
  showcase_consent_granted boolean not null default false,
  status text not null default 'queued',
  current_stage_index integer not null default 0,
  stages jsonb not null default '[]'::jsonb,
  prospects_count integer,
  a_tier_count integer,
  average_score double precision,
  error_message text,
  results_csv text,
  results_md text,
  log_md text,
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz
);

alter table public.research_runs enable row level security;

drop policy if exists "Allow public read for research_runs" on public.research_runs;
create policy "Allow public read for research_runs"
  on public.research_runs
  for select
  using (true);

alter publication supabase_realtime add table public.research_runs;

-- Beta waitlist emails from /beta
create table if not exists public.beta_waitlist (
  id bigint generated always as identity primary key,
  email text not null unique,
  website text,
  created_at timestamptz not null default now()
);

alter table public.beta_waitlist enable row level security;
