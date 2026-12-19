-- RLS is already enabled in 002_roles.sql. With RLS on and no policy, a role
-- sees zero rows and cannot write. These policies open access only for api_service.
-- anon and authenticated get none, so they are denied by default.

drop policy if exists api_all on comments;
create policy api_all on comments
  for all to api_service
  using (true) with check (true);

drop policy if exists api_all on abuse_events;
create policy api_all on abuse_events
  for all to api_service
  using (true) with check (true);

drop policy if exists api_all on settings;
create policy api_all on settings
  for all to api_service
  using (true) with check (true);