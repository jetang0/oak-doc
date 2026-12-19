import asyncio
import hashlib
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def require_ignored_output():
    check = subprocess.run(
        ["git", "check-ignore", "-q", "audit-output/retention-check.json"],
        cwd=str(ROOT),
        check=False,
    )
    if check.returncode != 0:
        raise RuntimeError("audit-output is not gitignored; refusing to write evidence")


async def run_check():
    admin = await asyncpg.connect(
        os.environ["ADMIN_DATABASE_URL"], statement_cache_size=0
    )
    runtime = None
    synthetic_hashes = [
        hashlib.sha256(("AUDITMARK-retention-" + uuid.uuid4().hex).encode()).hexdigest()
        for _ in range(2)
    ]
    report = {}
    try:
        extension = await admin.fetchval(
            "select exists(select 1 from pg_extension where extname='pg_cron')"
        )
        job = None
        job_error = False
        if extension:
            try:
                job = await admin.fetchrow(
                    "select jobid, schedule, active from cron.job "
                    "where jobname='purge-abuse-events' order by jobid limit 1"
                )
            except asyncpg.UndefinedTableError:
                job_error = True

        columns = await admin.fetch(
            "select table_schema, table_name, column_name "
            "from information_schema.columns "
            "where table_schema not in ('pg_catalog','information_schema') "
            "and table_name in "
            "(select tablename from pg_tables where schemaname=table_schema) "
            "order by table_name, ordinal_position"
        )
        raw_ip_columns = [
            {
                "schema": row["table_schema"],
                "table": row["table_name"],
                "column": row["column_name"],
            }
            for row in columns
            if re.search(
                r"(?:^|_)(?:ip|ip4|ip6|ip_addr|ip_address|client_addr|"
                r"remote_addr|source_addr)(?:_|$)",
                row["column_name"],
                flags=re.IGNORECASE,
            )
        ]
        invalid_hashes = await admin.fetchval(
            "select count(*) from abuse_events "
            "where ip_hash is null or ip_hash !~ '^[0-9a-f]{64}$'"
        )

        previous_run = None
        if job and job["active"]:
            previous_run = await admin.fetchval(
                "select max(start_time) from cron.job_run_details where jobid=$1",
                job["jobid"],
            )

        runtime = await asyncpg.connect(
            os.environ["DATABASE_URL"], statement_cache_size=0
        )
        inserted_at = await runtime.fetchval("select now()")
        for value in synthetic_hashes:
            await runtime.execute(
                "insert into abuse_events (ip_hash, kind, created_at) "
                "values ($1, 'post', now() - interval '25 hours')",
                value,
            )

        purge_observed = False
        waited_seconds = 0
        if job and job["active"]:
            deadline = time.monotonic() + 16 * 60
            while time.monotonic() < deadline:
                await asyncio.sleep(30)
                waited_seconds += 30
                latest_run = await admin.fetchval(
                    "select max(start_time) from cron.job_run_details where jobid=$1",
                    job["jobid"],
                )
                if latest_run and (
                    previous_run is None or latest_run > previous_run
                ) and latest_run >= inserted_at:
                    purge_observed = True
                    break

        remaining = await runtime.fetchval(
            "select count(*) from abuse_events where ip_hash = any($1::text[])",
            synthetic_hashes,
        )
        oldest_age = await runtime.fetchval(
            "select extract(epoch from (now() - min(created_at))) / 3600 "
            "from abuse_events where ip_hash = any($1::text[])",
            synthetic_hashes,
        )
        oldest_table_age = await runtime.fetchval(
            "select extract(epoch from (now() - min(created_at))) / 3600 "
            "from abuse_events"
        )
        report = {
            "pg_cron_installed": bool(extension),
            "purge_job_exists": bool(job),
            "purge_job_active": bool(job["active"]) if job else False,
            "purge_job_schedule": job["schedule"] if job else None,
            "purge_run_observed_after_insert": purge_observed,
            "waited_seconds": waited_seconds,
            "synthetic_rows_inserted": len(synthetic_hashes),
            "synthetic_rows_remaining": int(remaining),
            "oldest_remaining_age_hours": (
                float(oldest_age) if oldest_age is not None else None
            ),
            "oldest_abuse_event_age_hours": (
                float(oldest_table_age)
                if oldest_table_age is not None
                else None
            ),
            "raw_ip_like_columns": raw_ip_columns,
            "raw_ip_columns_found": len(raw_ip_columns),
            "invalid_ip_hash_rows": int(invalid_hashes),
            "cron_schema_query_unavailable": job_error,
        }
        return report
    finally:
        if runtime is not None:
            try:
                await runtime.execute(
                    "delete from abuse_events where ip_hash = any($1::text[])",
                    synthetic_hashes,
                )
            finally:
                await runtime.close()
        await admin.close()


def main():
    require_ignored_output()
    report = asyncio.run(run_check())
    output = ROOT / "audit-output"
    output.mkdir(exist_ok=True)
    (output / "retention-check.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(
        "Retention check: job=%s active=%s remaining=%d invalid_hashes=%d"
        % (
            report["purge_job_exists"],
            report["purge_job_active"],
            report["synthetic_rows_remaining"],
            report["invalid_ip_hash_rows"],
        )
    )


if __name__ == "__main__":
    main()
