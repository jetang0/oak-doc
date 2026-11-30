create extension if not exists pgcrypto;  -- gen_random_uuid() (built in on PG13+, harmless here)

create table if not exists comments (
  id           uuid primary key default gen_random_uuid(),
  clip_id      text not null,
  display_name text not null check (char_length(display_name) between 1 and 40),
  body         text not null check (char_length(body) between 1 and 1000),
  created_at   timestamptz not null default now(),
  owner_tag    text not null check (owner_tag ~ '^[0-9a-f]{64}$'),
  hidden       boolean not null default false
);
create index if not exists comments_clip_created_idx
  on comments (clip_id, created_at);

create table if not exists abuse_events (
  id         bigint generated always as identity primary key,
  ip_hash    text not null,
  created_at timestamptz not null default now()
);
create index if not exists abuse_events_ip_created_idx
  on abuse_events (ip_hash, created_at);

create table if not exists settings (
  key   text primary key,
  value text not null
);
insert into settings (key, value)
values ('comments_enabled', 'true')
on conflict (key) do nothing;