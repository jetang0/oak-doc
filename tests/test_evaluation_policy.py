import asyncio
import hashlib
import hmac
import ipaddress
import os
import re
import uuid
from datetime import datetime, timezone

import asyncpg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()
os.environ.setdefault("IP_HASH_SECRET", "audit-test-" + ("x" * 32))
os.environ.setdefault("TRUST_PROXY_HOPS", "1")
os.environ.setdefault("RATE_LIMIT_ENABLED", "true")

from api.ratelimit import ip_hash


EXPECTED_PUBLIC_COLUMNS = {
    "id",
    "clip_id",
    "display_name",
    "body",
    "created_at",
    "owner_tag",
}
IP_PATTERN = re.compile(
    r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{0,4}:){2,}[0-9A-Fa-f:]{2,}(?![0-9A-Fa-f:])"
    r"|(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"
)
HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def run(coro):
    return asyncio.run(coro)


async def connect(url_name):
    return await asyncpg.connect(os.environ[url_name], statement_cache_size=0)


def contains_ip(value):
    for candidate in IP_PATTERN.findall(value):
        try:
            ipaddress.ip_address(candidate)
            return True
        except ValueError:
            pass
    return False


def test_api_service_connection_and_public_view_columns():
    async def inspect():
        conn = await connect("DATABASE_URL")
        try:
            role = await conn.fetchval("select current_user")
            columns = await conn.fetch(
                "select column_name from information_schema.columns "
                "where table_schema='public' and table_name='public_comments' "
                "order by ordinal_position"
            )
            return role, {row["column_name"] for row in columns}
        finally:
            await conn.close()

    role, columns = run(inspect())
    assert role == "api_service"
    assert columns == EXPECTED_PUBLIC_COLUMNS


def test_public_reads_work_without_valid_ip_hash_secret():
    from api.main import app

    previous_secret = os.environ.get("IP_HASH_SECRET")
    os.environ["IP_HASH_SECRET"] = "short"
    comment_id = uuid.uuid4()
    marker = "AUDITMARK-" + uuid.uuid4().hex

    try:
        with TestClient(app) as client:
            assert client.get("/health").status_code == 200
            assert client.get("/clips/eval-audit/comments").status_code == 200
            post = client.post(
                "/comments",
                headers={"X-Forwarded-For": "192.0.2.207"},
                json={
                    "id": str(comment_id),
                    "clip_id": "eval-audit",
                    "display_name": marker[:40],
                    "body": marker,
                    "owner_tag": "a" * 64,
                },
            )
            delete = client.request(
                "DELETE",
                "/comments/" + str(uuid.uuid4()),
                headers={"X-Forwarded-For": "192.0.2.208"},
                json={"secret": "b" * 64},
            )
            assert post.status_code == 503
            assert delete.status_code == 503
    finally:
        if previous_secret is None:
            os.environ.pop("IP_HASH_SECRET", None)
        else:
            os.environ["IP_HASH_SECRET"] = previous_secret

        async def cleanup():
            conn = await connect("DATABASE_URL")
            try:
                await conn.execute("delete from comments where id=$1", comment_id)
            finally:
                await conn.close()

        run(cleanup())


def test_owner_role_is_denied_base_comments_and_abuse_events():
    async def inspect():
        conn = await connect("DATABASE_URL")
        denied = {}
        try:
            async with conn.transaction():
                await conn.execute("set local role owner_role")
                for table in ("comments", "abuse_events"):
                    try:
                        async with conn.transaction():
                            await conn.fetch(
                                "select * from public.%s limit 0" % table
                            )
                        denied[table] = False
                    except asyncpg.InsufficientPrivilegeError:
                        denied[table] = True
            return denied
        finally:
            await conn.close()

    assert run(inspect()) == {"comments": True, "abuse_events": True}


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_public_roles_are_denied_every_table_and_view(role):
    async def inspect():
        conn = await connect("ADMIN_DATABASE_URL")
        try:
            relations = await conn.fetch(
                "select c.relname from pg_class c "
                "join pg_namespace n on n.oid=c.relnamespace "
                "where n.nspname='public' and c.relkind in ('r','v','m','p') "
                "order by c.relname"
            )
            relation_names = [row["relname"] for row in relations]
            exists = await conn.fetchval(
                "select exists(select 1 from pg_roles where rolname=$1)", role
            )
            if not exists:
                pytest.skip("Database role is not present")

            denied = {}
            try:
                async with conn.transaction():
                    await conn.execute("set local role " + role)
                    for relation in relation_names:
                        try:
                            async with conn.transaction():
                                await conn.fetch(
                                    "select * from public.%s limit 0" % relation
                                )
                            denied[relation] = False
                        except asyncpg.InsufficientPrivilegeError:
                            denied[relation] = True
            except asyncpg.InsufficientPrivilegeError:
                denied = {}

            privileges = (
                "select",
                "insert",
                "update",
                "delete",
                "truncate",
                "references",
                "trigger",
            )
            for relation in relation_names:
                grants = [
                        await conn.fetchval(
                            "select has_table_privilege($1, $2, $3)",
                            role,
                            "public." + relation,
                            privilege,
                        )
                        for privilege in privileges
                ]
                denied[relation] = denied.get(relation, True) and not any(grants)
            return denied
        finally:
            await conn.close()

    denied = run(inspect())
    assert denied and all(denied.values())


def test_rls_is_enabled_on_all_public_tables():
    async def inspect():
        conn = await connect("ADMIN_DATABASE_URL")
        try:
            rows = await conn.fetch(
                "select c.relname, c.relrowsecurity from pg_class c "
                "join pg_namespace n on n.oid=c.relnamespace "
                "where n.nspname='public' and c.relkind in ('r','p')"
            )
            return {row["relname"]: row["relrowsecurity"] for row in rows}
        finally:
            await conn.close()

    rls_enabled = run(inspect())
    assert rls_enabled and all(rls_enabled.values())


def test_api_responses_do_not_expose_ip_derived_values():
    from api.main import app

    marker = "AUDITMARK-" + uuid.uuid4().hex
    source_ok = "192.0.2.201"
    source_post_limit = "192.0.2.202"
    source_delete_ok = "192.0.2.203"
    source_wrong = "192.0.2.204"
    source_unknown = "192.0.2.205"
    source_delete_limit = "192.0.2.206"
    source_hashes = [
        ip_hash(os.environ["IP_HASH_SECRET"], datetime.now(timezone.utc).date(), ip)
        for ip in (
            source_ok,
            source_post_limit,
            source_delete_ok,
            source_wrong,
            source_unknown,
            source_delete_limit,
        )
    ]
    created_id = uuid.uuid4()
    throttle_ids = [uuid.uuid4(), uuid.uuid4()]
    seed = bytes(range(32))
    owner_secret = hmac.new(
        seed,
        ("oak-doc-comment-owner-v1:" + str(created_id)).encode("utf-8"),
        hashlib.sha256,
    ).digest()
    owner_secret_hex = owner_secret.hex()
    owner_tag = hashlib.sha256(owner_secret).hexdigest()
    responses = []
    previous_limits = {
        "POST_PER_MIN": os.environ.get("POST_PER_MIN"),
        "DELETE_PER_MIN": os.environ.get("DELETE_PER_MIN"),
    }

    try:
        with TestClient(app) as client:
            responses.append(client.get("/health"))
            responses.append(client.get("/clips/eval-audit/comments"))
            posted = client.post(
                "/comments",
                headers={"X-Forwarded-For": source_ok},
                json={
                    "id": str(created_id),
                    "clip_id": "eval-audit",
                    "display_name": marker[:40],
                    "body": marker,
                    "owner_tag": owner_tag,
                },
            )
            responses.append(posted)
            assert posted.status_code == 201
            responses.append(client.get("/clips/eval-audit/comments"))

            deleted = client.request(
                "DELETE",
                "/comments/" + str(created_id),
                headers={"X-Forwarded-For": source_delete_ok},
                json={"secret": owner_secret_hex},
            )
            responses.append(deleted)
            assert deleted.status_code == 204

            wrong_secret = "f" * 64
            wrong = client.request(
                "DELETE",
                "/comments/" + str(created_id),
                headers={"X-Forwarded-For": source_wrong},
                json={"secret": wrong_secret},
            )
            unknown = client.request(
                "DELETE",
                "/comments/" + str(uuid.uuid4()),
                headers={"X-Forwarded-For": source_unknown},
                json={"secret": owner_secret_hex},
            )
            responses.extend((wrong, unknown))
            assert wrong.status_code == 404
            assert unknown.status_code == 404
            assert wrong.content == unknown.content

            os.environ["POST_PER_MIN"] = "0"
            for comment_id in throttle_ids:
                response = client.post(
                    "/comments",
                    headers={"X-Forwarded-For": source_post_limit},
                    json={
                        "id": str(comment_id),
                        "clip_id": "eval-audit",
                        "display_name": marker[:40],
                        "body": marker,
                        "owner_tag": "c" * 64,
                    },
                )
                responses.append(response)
            assert responses[-1].status_code == 429

            os.environ["DELETE_PER_MIN"] = "0"
            delete_limited = client.request(
                "DELETE",
                "/comments/" + str(uuid.uuid4()),
                headers={"X-Forwarded-For": source_delete_limit},
                json={"secret": owner_secret_hex},
            )
            responses.append(delete_limited)
            assert delete_limited.status_code == 429

        async def read_hashes():
            conn = await connect("DATABASE_URL")
            try:
                return [
                    row["ip_hash"]
                    for row in await conn.fetch("select ip_hash from abuse_events")
                ]
            finally:
                await conn.close()

        hashes = run(read_hashes())
        assert all(HASH_PATTERN.fullmatch(value) for value in hashes)
        for response in responses:
            contents = response.content.decode("utf-8", errors="replace")
            header_text = "\n".join(
                "%s: %s" % (key, value) for key, value in response.headers.items()
            )
            combined = contents + "\n" + header_text
            assert "ip_hash" not in combined.lower()
            assert not contains_ip(combined)
            assert not any(value in combined for value in hashes)
    finally:
        for name, value in previous_limits.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

        async def cleanup():
            conn = await connect("DATABASE_URL")
            try:
                await conn.execute(
                    "delete from comments where id = any($1::uuid[])",
                    [created_id] + throttle_ids,
                )
                await conn.execute(
                    "delete from abuse_events where ip_hash = any($1::text[])",
                    source_hashes,
                )
            finally:
                await conn.close()

        run(cleanup())
