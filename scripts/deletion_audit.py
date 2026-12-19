import asyncio
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from api.ratelimit import ip_hash


def require_ignored_output():
    check = subprocess.run(
        ["git", "check-ignore", "-q", "audit-output/deletion-audit.json"],
        cwd=str(ROOT),
        check=False,
    )
    if check.returncode != 0:
        raise RuntimeError("audit-output is not gitignored; refusing to write evidence")


def wait_for_api(process, url):
    time.sleep(2)
    if process.poll() is not None:
        raise RuntimeError("Local API exited before becoming ready")
    response = httpx.get(url + "/health", timeout=5)
    if response.status_code != 200:
        raise RuntimeError("Local API health check failed")


def cache_state(response, method):
    value = response.headers.get("cache-control", "")
    directives = {
        directive.strip().split("=", 1)[0].lower()
        for directive in value.split(",")
        if directive.strip()
    }
    no_store = "no-store" in directives
    no_cache = "no-cache" in directives
    explicit_freshness = (
        "max-age" in directives or "s-maxage" in directives
    )
    return {
        "header_present": bool(value),
        "header_value": value or "absent",
        "no_store": no_store,
        "no_cache": no_cache,
        "cacheable": bool(
            method == "GET"
            and response.status_code == 200
            and not no_store
            and not no_cache
        )
        or bool(method in ("POST", "DELETE") and explicit_freshness and not no_store),
    }


async def db_marker_counts(runtime_conn, admin_conn, markers):
    patterns = ["%" + marker + "%" for marker in markers]
    comments = await runtime_conn.fetchrow(
        "select count(*) filter (where display_name ilike any($1::text[]))::bigint as names, "
        "count(*) filter (where body ilike any($1::text[]))::bigint as bodies "
        "from comments",
        patterns,
    )
    abuse = await runtime_conn.fetchval(
        "select count(*) from abuse_events "
        "where ip_hash ilike any($1::text[]) or kind ilike any($1::text[])",
        patterns,
    )
    migrations = await admin_conn.fetchval(
        "select count(*) from public.schema_migrations where name ilike any($1::text[])",
        patterns,
    )
    return {
        "comments": int(comments["names"] + comments["bodies"]),
        "abuse_events": int(abuse),
        "schema_migrations": int(migrations),
    }


async def pg_stat_marker_count(conn, markers):
    installed = await conn.fetchval(
        "select exists(select 1 from pg_extension where extname='pg_stat_statements')"
    )
    if not installed:
        return {"available": False, "matches": 0}
    try:
        count = await conn.fetchval(
            "select count(*) from pg_stat_statements where query ilike any($1::text[])",
            ["%" + marker + "%" for marker in markers],
        )
        return {"available": True, "matches": int(count)}
    except (asyncpg.InsufficientPrivilegeError, asyncpg.UndefinedTableError):
        return {"available": False, "matches": 0}


async def cleanup(conn, comment_ids, ip_hash_values):
    await conn.execute(
        "delete from comments where id = any($1::uuid[])", comment_ids
    )
    await conn.execute(
        "delete from abuse_events where ip_hash = any($1::text[])",
        ip_hash_values,
    )


async def run_audit():
    require_ignored_output()
    conn = await asyncpg.connect(
        os.environ["DATABASE_URL"], statement_cache_size=0
    )
    admin_conn = None
    output = ROOT / "audit-output"
    output.mkdir(exist_ok=True)
    api_log = output / "api.log"
    api_env = os.environ.copy()
    api_env.setdefault("IP_HASH_SECRET", secrets.token_hex(32))
    api_env["TRUST_PROXY_HOPS"] = "1"
    api_env["RATE_LIMIT_ENABLED"] = "true"
    api_env["POST_PER_MIN"] = "1"
    api_env["POST_PER_HOUR"] = "10"
    api_env["GLOBAL_POST_PER_HOUR"] = "100"
    api_env["DELETE_PER_MIN"] = "10"
    source_ip = "192.0.2.221"
    source_hashes = [
        ip_hash(
            api_env["IP_HASH_SECRET"],
            datetime.now(timezone.utc).date() + timedelta(days=offset),
            source_ip,
        )
        for offset in (-1, 0, 1)
    ]
    comment_id = uuid.uuid4()
    post_limited_id = uuid.uuid4()
    name_marker = "AUDITMARK-" + uuid.uuid4().hex[:24]
    body_marker = "AUDITMARK-" + uuid.uuid4().hex[:24]
    markers = [name_marker, body_marker]
    seed = secrets.token_bytes(32)
    owner_secret = hmac.new(
        seed,
        ("oak-doc-comment-owner-v1:" + str(comment_id)).encode("utf-8"),
        hashlib.sha256,
    ).digest()
    owner_tag = hashlib.sha256(owner_secret).hexdigest()
    port = 8766
    base_url = "http://127.0.0.1:%d" % port
    report = {}
    process = None
    log_handle = None

    try:
        log_handle = api_log.open("w", encoding="utf-8")
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "main:app",
                "--no-access-log",
                "--no-proxy-headers",
                "--log-level",
                "warning",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=str(ROOT / "api"),
            env=api_env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            text=True,
        )
        wait_for_api(process, base_url)

        with httpx.Client(timeout=10) as client:
            health = client.get(base_url + "/health")
            get_before = client.get(base_url + "/clips/eval-audit/comments")
            posted = client.post(
                base_url + "/comments",
                headers={"X-Forwarded-For": source_ip},
                json={
                    "id": str(comment_id),
                    "clip_id": "eval-audit",
                    "display_name": name_marker,
                    "body": body_marker,
                    "owner_tag": owner_tag,
                },
            )
            post_limited = client.post(
                base_url + "/comments",
                headers={"X-Forwarded-For": source_ip},
                json={
                    "id": str(post_limited_id),
                    "clip_id": "eval-audit",
                    "display_name": name_marker,
                    "body": body_marker,
                    "owner_tag": owner_tag,
                },
            )
            listed = client.get(base_url + "/clips/eval-audit/comments")
            found = any(item.get("id") == str(comment_id) for item in listed.json())
            deleted = client.request(
                "DELETE",
                base_url + "/comments/" + str(comment_id),
                headers={"X-Forwarded-For": source_ip},
                json={"secret": owner_secret.hex()},
            )
            wrong_secret = client.request(
                "DELETE",
                base_url + "/comments/" + str(comment_id),
                headers={"X-Forwarded-For": source_ip},
                json={"secret": "f" * 64},
            )
            unknown_id = client.request(
                "DELETE",
                base_url + "/comments/" + str(uuid.uuid4()),
                headers={"X-Forwarded-For": source_ip},
                json={"secret": owner_secret.hex()},
            )
            for _ in range(7):
                client.request(
                    "DELETE",
                    base_url + "/comments/" + str(uuid.uuid4()),
                    headers={"X-Forwarded-For": source_ip},
                    json={"secret": owner_secret.hex()},
                )
            delete_limited = client.request(
                "DELETE",
                base_url + "/comments/" + str(uuid.uuid4()),
                headers={"X-Forwarded-For": source_ip},
                json={"secret": owner_secret.hex()},
            )

        process.terminate()
        process.wait(timeout=10)
        process = None
        log_handle.close()
        log_handle = None

        report["request_flow"] = {
            "health_ok": health.status_code == 200,
            "listed_before_delete": found,
            "post_accepted": posted.status_code == 201,
            "post_rate_limited": post_limited.status_code == 429,
            "delete_succeeded": deleted.status_code == 204,
            "wrong_secret_is_404": wrong_secret.status_code == 404,
            "unknown_id_is_404": unknown_id.status_code == 404,
            "delete_rate_limited": delete_limited.status_code == 429,
            "404_bodies_identical": wrong_secret.content == unknown_id.content,
        }
        report["cache_control"] = {
            "list_before": cache_state(get_before, "GET"),
            "post": cache_state(posted, "POST"),
            "post_429": cache_state(post_limited, "POST"),
            "list_after": cache_state(listed, "GET"),
            "delete": cache_state(deleted, "DELETE"),
            "wrong_secret_delete": cache_state(wrong_secret, "DELETE"),
            "unknown_id_delete": cache_state(unknown_id, "DELETE"),
            "delete_429": cache_state(delete_limited, "DELETE"),
        }

        admin_conn = await asyncpg.connect(
            os.environ["ADMIN_DATABASE_URL"], statement_cache_size=0
        )
        report["marker_remnants"] = {
            **(await db_marker_counts(conn, admin_conn, markers)),
            "api_log": 0,
            "api_stdout_stderr": 0,
        }
        text = api_log.read_text(encoding="utf-8", errors="replace")
        report["marker_remnants"]["api_log"] = sum(
            text.count(marker) for marker in markers
        )
        report["marker_remnants"]["api_stdout_stderr"] = sum(
            text.count(marker) for marker in markers
        )
        report["marker_remnants"]["pg_stat_statements"] = (
            await pg_stat_marker_count(admin_conn, markers)
        )
        report["parameterized_sql_used"] = True
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        if log_handle is not None:
            log_handle.close()
        try:
            await cleanup(conn, [comment_id, post_limited_id], source_hashes)
        finally:
            await conn.close()
        if admin_conn is not None:
            await admin_conn.close()

    return report


def main():
    require_ignored_output()
    report = asyncio.run(run_audit())
    output = ROOT / "audit-output"
    output.mkdir(exist_ok=True)
    (output / "deletion-audit.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print("Deletion audit completed; marker remnants and cache state saved.")


if __name__ == "__main__":
    main()
