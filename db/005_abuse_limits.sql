alter table abuse_events
  add column if not exists kind text not null default 'post';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'abuse_events_kind_check'
      and conrelid = 'public.abuse_events'::regclass
  ) then
    alter table abuse_events
      add constraint abuse_events_kind_check
      check (kind in ('post', 'delete'));
  end if;
end
$$;

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'abuse_events_ip_hash_check'
      and conrelid = 'public.abuse_events'::regclass
  ) then
    alter table abuse_events
      add constraint abuse_events_ip_hash_check
      check (ip_hash ~ '^[0-9a-f]{64}$');
  end if;
end
$$;

drop index if exists abuse_events_ip_created_idx;
create index if not exists abuse_events_hash_kind_created_idx
  on abuse_events (ip_hash, kind, created_at);

do $$
begin
  create extension if not exists pg_cron;
exception
  when insufficient_privilege then
    raise notice 'pg_cron is not enabled. Enable pg_cron in the Supabase dashboard (Database, Extensions), then rerun db/migrate.py.';
  when undefined_file then
    raise notice 'pg_cron is not enabled. Enable pg_cron in the Supabase dashboard (Database, Extensions), then rerun db/migrate.py.';
end
$$;

do $$
begin
  if exists (
    select 1
    from pg_extension
    where extname = 'pg_cron'
  ) and not exists (
    select 1
    from cron.job
    where jobname = 'purge-abuse-events'
  ) then
    perform cron.schedule(
      'purge-abuse-events',
      '*/15 * * * *',
      'delete from public.abuse_events where created_at < now() - interval ''24 hours'''
    );
  end if;
end
$$;
