alter table comments drop column if exists token_hash;
alter table comments
  add column if not exists owner_tag text
  check (owner_tag is null or owner_tag ~ '^[0-9a-f]{64}$');

create or replace view public_comments with (security_invoker = false) as
  select id, clip_id, display_name, body, created_at, owner_tag
  from comments
  where hidden = false;
