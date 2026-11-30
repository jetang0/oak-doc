-- Roles (no passwords in the repo; set api_service's password once in the SQL Editor)
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'api_service') then
    create role api_service login;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'owner_role') then
    create role owner_role nologin;
  end if;
end
$$;

grant owner_role to api_service;

-- Row Level Security: with no policy, non-owner roles see and write nothing.
-- 003_policies.sql opens access for api_service only.
alter table comments     enable row level security;
alter table abuse_events enable row level security;
alter table settings     enable row level security;

-- Views (run with the view owner's privileges, so they bypass RLS on comments)
create or replace view public_comments with (security_invoker = false) as
  select id, clip_id, display_name, body, created_at
  from comments
  where hidden = false;

create or replace view owner_comments with (security_invoker = false) as
  select id, clip_id, display_name, body, created_at, hidden
  from comments;

-- Grants
grant usage on schema public to api_service, owner_role;

grant select, insert, update, delete on comments     to api_service;
grant select, insert, delete         on abuse_events to api_service;
grant select, update                 on settings     to api_service;
grant select on public_comments to api_service;

grant select on owner_comments to owner_role;
-- owner_role intentionally gets NO grant on abuse_events or the comments table.

-- Close Supabase's default exposure so the auto-generated REST API can't bypass FastAPI
revoke all on all tables    in schema public from anon, authenticated;
revoke all on all functions in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables    from anon, authenticated;
alter default privileges in schema public revoke all on functions from anon, authenticated;