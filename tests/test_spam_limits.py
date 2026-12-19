import os
import re
import uuid
from datetime import date, datetime, timezone

import asyncpg
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

load_dotenv()

os.environ.setdefault("IP_HASH_SECRET", "test-" + ("x" * 32))
os.environ["TRUST_PROXY_HOPS"] = "1"
os.environ["POST_PER_MIN"] = "3"
os.environ["POST_PER_HOUR"] = "10"
os.environ["GLOBAL_POST_PER_HOUR"] = "100"
os.environ["DELETE_PER_MIN"] = "10"
os.environ["RATE_LIMIT_ENABLED"] = "true"

from api.ratelimit import ip_hash, normalize_ip


SECRET = os.environ["IP_HASH_SECRET"]
OWNER_TAG = "a" * 64


@pytest.fixture
def api():
    import api.main as main

    with TestClient(main.app) as client:
        yield client


def comment_payload(source_id=None, clip_id="eval-audit"):
    comment_id = str(source_id or uuid.uuid4())
    marker = "AUDITMARK-" + comment_id.replace("-", "")[:24]
    return {
        "id": comment_id,
        "clip_id": clip_id,
        "display_name": marker,
        "body": marker + "-" + comment_id,
        "owner_tag": OWNER_TAG,
    }


async def cleanup_comment(comment_id):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    await conn.execute("delete from comments where id=$1", comment_id)
    await conn.close()


async def cleanup_hashes(hashes):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    await conn.execute(
        "delete from abuse_events where ip_hash = any($1::text[])",
        hashes,
    )
    await conn.close()


def run(coro):
    import asyncio
    return asyncio.run(coro)


def current_utc_date():
    return datetime.now(timezone.utc).date()


def test_hash_is_deterministic_daily_and_ipv6_networked():
    first = ip_hash(SECRET, date(2026, 1, 2), "203.0.113.9")
    assert first == ip_hash(SECRET, date(2026, 1, 2), "203.0.113.9")
    assert re.fullmatch(r"[0-9a-f]{64}", first)
    assert first != ip_hash(SECRET, date(2026, 1, 3), "203.0.113.9")
    assert first != ip_hash(SECRET, date(2026, 1, 2), "203.0.113.10")
    assert ip_hash(SECRET, date(2026, 1, 2), "2001:db8:1234:5678::1") == ip_hash(
        SECRET, date(2026, 1, 2), "2001:db8:1234:5678:ffff::1"
    )
    assert normalize_ip("testclient") == "testclient"


def test_fourth_post_per_minute_and_different_source(api):
    source = "198.51.100.10"
    ids = []
    hashes = [ip_hash(SECRET, current_utc_date(), source)]
    try:
        for index in range(4):
            comment_id = uuid.uuid4()
            ids.append(comment_id)
            response = api.post(
                "/comments",
                json=comment_payload(comment_id),
                headers={"X-Forwarded-For": source},
            )
            assert response.status_code == (429 if index == 3 else 201)
        assert "Retry-After" in api.post(
            "/comments",
            json=comment_payload(uuid.uuid4()),
            headers={"X-Forwarded-For": source},
        ).headers

        other_id = uuid.uuid4()
        ids.append(other_id)
        response = api.post(
            "/comments",
            json=comment_payload(other_id),
            headers={"X-Forwarded-For": "198.51.100.11"},
        )
        assert response.status_code == 201
        hashes.append(ip_hash(SECRET, current_utc_date(), "198.51.100.11"))
    finally:
        for comment_id in ids:
            run(cleanup_comment(comment_id))
        run(cleanup_hashes(hashes))


def test_rejected_attempt_and_duplicate_record_events(api):
    source = "198.51.100.20"
    source_hash = ip_hash(SECRET, current_utc_date(), source)
    ids = []
    try:
        for index in range(4):
            comment_id = uuid.uuid4()
            ids.append(comment_id)
            response = api.post(
                "/comments",
                json=comment_payload(comment_id),
                headers={"X-Forwarded-For": source},
            )
            assert response.status_code == (429 if index == 3 else 201)

        duplicate_id = uuid.uuid4()
        ids.append(duplicate_id)
        first = api.post(
            "/comments",
            json=comment_payload(duplicate_id),
            headers={"X-Forwarded-For": "198.51.100.21"},
        )
        assert first.status_code == 201
        duplicate = api.post(
            "/comments",
            json=comment_payload(duplicate_id),
            headers={"X-Forwarded-For": "198.51.100.21"},
        )
        assert duplicate.status_code == 409
    finally:
        for comment_id in ids:
            run(cleanup_comment(comment_id))
        run(cleanup_hashes([
            source_hash,
            ip_hash(SECRET, current_utc_date(), "198.51.100.21"),
        ]))


def test_global_ceiling(api):
    os.environ["GLOBAL_POST_PER_HOUR"] = "2"
    ids = []
    hashes = []
    try:
        for index in range(3):
            comment_id = uuid.uuid4()
            ids.append(comment_id)
            source = "198.51.100." + str(30 + index)
            hashes.append(ip_hash(SECRET, current_utc_date(), source))
            response = api.post(
                "/comments",
                json=comment_payload(comment_id),
                headers={"X-Forwarded-For": source},
            )
            assert response.status_code == (429 if index == 2 else 201)
    finally:
        os.environ["GLOBAL_POST_PER_HOUR"] = "100"
        for comment_id in ids:
            run(cleanup_comment(comment_id))
        run(cleanup_hashes(hashes))


def test_honeypot_and_min_fill(api):
    source = "198.51.100.40"
    source_hash = ip_hash(SECRET, current_utc_date(), source)
    honeypot_id = uuid.uuid4()
    payload = comment_payload(honeypot_id)
    payload["website"] = "https://bot.invalid"
    try:
        response = api.post(
            "/comments",
            json=payload,
            headers={"X-Forwarded-For": source},
        )
        assert response.status_code == 201
        assert set(response.json()) >= {"id", "created_at"}

        payload = comment_payload(uuid.uuid4())
        payload["elapsed_ms"] = 1999
        response = api.post(
            "/comments",
            json=payload,
            headers={"X-Forwarded-For": source},
        )
        assert response.status_code == 429
    finally:
        run(cleanup_comment(honeypot_id))
        run(cleanup_hashes([source_hash]))


def test_spoofed_leftmost_does_not_change_bucket(api):
    right = "198.51.100.50"
    right_hash = ip_hash(SECRET, current_utc_date(), right)
    ids = []
    try:
        for index in range(4):
            comment_id = uuid.uuid4()
            ids.append(comment_id)
            response = api.post(
                "/comments",
                json=comment_payload(comment_id),
                headers={"X-Forwarded-For": "203.0.113.%d, %s" % (index, right)},
            )
            assert response.status_code == (429 if index == 3 else 201)
    finally:
        for comment_id in ids:
            run(cleanup_comment(comment_id))
        run(cleanup_hashes([right_hash]))


def test_nothing_leaks(api):
    test_ip = "198.51.100.60"
    comment_id = uuid.uuid4()
    source_hash = ip_hash(SECRET, current_utc_date(), test_ip)
    try:
        response = api.post(
            "/comments",
            json=comment_payload(comment_id),
            headers={"X-Forwarded-For": test_ip},
        )
        assert response.status_code == 201
        assert test_ip not in str(response.json())
        assert test_ip not in str(dict(response.headers))
        assert source_hash not in str(response.json())
        assert source_hash not in str(dict(response.headers))

        async def check_hashes():
            conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
            hashes = await conn.fetch("select ip_hash from abuse_events")
            await conn.close()
            return [row["ip_hash"] for row in hashes]

        hashes = run(check_hashes())
        assert all(re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes)
        assert all(test_ip not in value for value in hashes)
    finally:
        run(cleanup_comment(comment_id))
        run(cleanup_hashes([source_hash]))


def test_rate_limit_disabled_baseline(api):
    os.environ["RATE_LIMIT_ENABLED"] = "false"
    ids = []
    try:
        for index in range(5):
            comment_id = uuid.uuid4()
            ids.append(comment_id)
            response = api.post(
                "/comments",
                json=comment_payload(comment_id),
                headers={"X-Forwarded-For": "198.51.100.70"},
            )
            assert response.status_code == 201
    finally:
        os.environ["RATE_LIMIT_ENABLED"] = "true"
        for comment_id in ids:
            run(cleanup_comment(comment_id))


@pytest.mark.skipif(
    not os.environ.get("ADMIN_DATABASE_URL"),
    reason="ADMIN_DATABASE_URL is not configured",
)
def test_pg_cron_purge_job_exists():
    async def check():
        conn = await asyncpg.connect(os.environ["ADMIN_DATABASE_URL"], statement_cache_size=0)
        try:
            return await conn.fetchval(
                "select count(*) from cron.job where jobname='purge-abuse-events'"
            )
        finally:
            await conn.close()

    assert run(check()) >= 1
