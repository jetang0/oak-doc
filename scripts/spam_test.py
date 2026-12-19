import argparse
import asyncio
import csv
import json
import os
import secrets
import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from api.ratelimit import ip_hash


def percentile(values: List[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = int(round((percentile_value / 100.0) * (len(ordered) - 1)))
    return ordered[index]


def allowed_url(url: str) -> bool:
    return urlparse(url).hostname in ("localhost", "127.0.0.1", "::1")


async def post(
    client: httpx.AsyncClient, url: str, source: str
) -> Tuple[Optional[int], str]:
    comment_id = str(uuid.uuid4())
    marker = "AUDITMARK-" + uuid.UUID(comment_id).hex
    payload = {
        "id": comment_id,
        "clip_id": "eval-audit",
        "display_name": marker[:40],
        "body": marker,
        "owner_tag": "b" * 64,
        "elapsed_ms": 5000,
    }
    try:
        response = await client.post(
            url + "/comments",
            json=payload,
            headers={"X-Forwarded-For": source},
        )
        return response.status_code, comment_id
    except httpx.RequestError:
        return None, comment_id


def source_ip(group: int, host: int) -> str:
    return "198.51.%d.%d" % (group, host)


async def cleanup(comment_ids: List[str], sources: List[str]) -> None:
    import asyncpg

    secret = os.environ.get("IP_HASH_SECRET")
    database_url = os.environ.get("DATABASE_URL")
    if not secret or not database_url:
        raise RuntimeError("API cleanup configuration is unavailable")

    dates = [
        datetime.now(timezone.utc).date() + timedelta(days=offset)
        for offset in (-1, 0, 1)
    ]
    hashes = [
        ip_hash(secret, hash_date, source)
        for source in sources
        for hash_date in dates
    ]
    conn = await asyncpg.connect(database_url, statement_cache_size=0)
    try:
        if comment_ids:
            await conn.execute(
                "delete from comments where id = any($1::uuid[])",
                [uuid.UUID(comment_id) for comment_id in comment_ids],
            )
        if hashes:
            await conn.execute(
                "delete from abuse_events where ip_hash = any($1::text[])",
                hashes,
            )
    finally:
        await conn.close()


async def run_scenarios(
    url: str, count: int, sources_count: int
) -> Tuple[dict, Dict[str, List[float]], List[str], List[str]]:
    results = {}
    samples = {}
    comment_ids = []
    all_sources = []

    async with httpx.AsyncClient(timeout=30.0) as client:
        single_source = source_ip(100, 200)
        all_sources.append(single_source)
        statuses = []
        latencies = []

        async def single_request():
            started = asyncio.get_running_loop().time()
            status, comment_id = await post(client, url, single_source)
            latencies.append((asyncio.get_running_loop().time() - started) * 1000)
            statuses.append(status)
            comment_ids.append(comment_id)

        await asyncio.gather(*(single_request() for _ in range(count)))
        results["single_source"] = {
            "accepted": statuses.count(201),
            "blocked": statuses.count(429),
            "errors": sum(status not in (201, 429) for status in statuses),
        }
        samples["single_source"] = latencies
        await cleanup(comment_ids, [single_source])
        comment_ids.clear()

        many_sources = [source_ip(100, 1 + index) for index in range(sources_count)]
        all_sources.extend(many_sources)

        async def many_wave():
            wave_statuses = []

            async def many_request(source):
                started = asyncio.get_running_loop().time()
                status, comment_id = await post(client, url, source)
                latencies_many.append(
                    (asyncio.get_running_loop().time() - started) * 1000
                )
                wave_statuses.append(status)
                comment_ids.append(comment_id)

            await asyncio.gather(*(many_request(source) for source in many_sources))
            return wave_statuses

        latencies_many = []
        first_wave = await many_wave()
        await asyncio.sleep(61.0)
        second_wave = await many_wave()
        many_statuses = first_wave + second_wave
        results["many_sources"] = {
            "accepted": many_statuses.count(201),
            "blocked": many_statuses.count(429),
            "false_positives": many_statuses.count(429),
            "errors": sum(status not in (201, 429) for status in many_statuses),
        }
        samples["many_sources"] = latencies_many
        await cleanup(comment_ids, many_sources)
        comment_ids.clear()

        control_source = source_ip(100, 250)
        all_sources.append(control_source)
        control_statuses = []
        control_latencies = []
        for index in range(3):
            started = asyncio.get_running_loop().time()
            status, comment_id = await post(client, url, control_source)
            control_latencies.append(
                (asyncio.get_running_loop().time() - started) * 1000
            )
            control_statuses.append(status)
            comment_ids.append(comment_id)
            if index < 2:
                await asyncio.sleep(61.0)
        results["legitimate_control"] = {
            "accepted": control_statuses.count(201),
            "blocked": control_statuses.count(429),
            "false_positives": control_statuses.count(429),
            "errors": sum(
                status not in (201, 429) for status in control_statuses
            ),
        }
        samples["legitimate_control"] = control_latencies
        await cleanup(comment_ids, [control_source])
        comment_ids.clear()

    return results, samples, comment_ids, all_sources


def aggregate_runs(runs: List[dict], latency_samples: Dict[str, List[float]]) -> dict:
    result = {}
    for scenario in ("single_source", "many_sources", "legitimate_control"):
        metrics = {}
        keys = runs[0][scenario].keys()
        for key in keys:
            metrics[key] = sum(run[scenario][key] for run in runs)
        metrics["p50_ms"] = percentile(latency_samples[scenario], 50)
        metrics["p95_ms"] = percentile(latency_samples[scenario], 95)
        result[scenario] = metrics
    return result


def start_local_api(mode: str, port: int, log_path: Path):
    env = os.environ.copy()
    env.setdefault("IP_HASH_SECRET", secrets.token_hex(32))
    env["TRUST_PROXY_HOPS"] = "1"
    env["POST_PER_MIN"] = "3"
    env["POST_PER_HOUR"] = "10"
    env["GLOBAL_POST_PER_HOUR"] = "100"
    env["DELETE_PER_MIN"] = "10"
    env["RATE_LIMIT_ENABLED"] = "false" if mode == "baseline" else "true"
    log_handle = log_path.open("w", encoding="utf-8")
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
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return process, env, log_handle


def wait_for_api(process, url: str) -> None:
    time.sleep(2)
    if process.poll() is not None:
        raise RuntimeError("Local API exited before becoming ready")
    response = httpx.get(url + "/health", timeout=5.0)
    if response.status_code != 200:
        raise RuntimeError("Local API health check failed")


def require_ignored_output():
    check = subprocess.run(
        ["git", "check-ignore", "-q", "audit-output/spam-test-protected.json"],
        cwd=str(ROOT),
        check=False,
    )
    if check.returncode != 0:
        raise RuntimeError("audit-output is not gitignored; refusing to write evidence")


def stop_local_api(process, log_handle) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
    log_handle.close()


def run_repetitions(url: str, repetitions: int, count: int, sources_count: int):
    runs = []
    samples = {
        "single_source": [],
        "many_sources": [],
        "legitimate_control": [],
    }
    for _ in range(repetitions):
        run_data, run_samples, comment_ids, sources = asyncio.run(
            run_scenarios(url, count, sources_count)
        )
        runs.append(run_data)
        for scenario, values in run_samples.items():
            samples[scenario].extend(values)
    return runs, aggregate_runs(runs, samples)


def write_results(mode: str, repetitions: int, count: int, sources_count: int, runs: List[dict], aggregate: dict) -> None:
    output = ROOT / "audit-output"
    output.mkdir(exist_ok=True)
    payload = {
        "mode": mode,
        "repetitions": repetitions,
        "single_source_requests_per_run": count,
        "simulated_sources": sources_count,
        "posts_per_simulated_source": 2,
        "runs": runs,
        "aggregate": aggregate,
    }
    json_path = output / ("spam-test-" + mode + ".json")
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    csv_path = output / ("spam-test-" + mode + ".csv")
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["scenario", "metric", "value"])
        writer.writeheader()
        for scenario, metrics in aggregate.items():
            for metric, value in metrics.items():
                writer.writerow(
                    {"scenario": scenario, "metric": metric, "value": value}
                )


def main() -> int:
    require_ignored_output()
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8000")
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--m", type=int, default=50)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--start-server", action="store_true")
    parser.add_argument("--mode", choices=("protected", "baseline"), default=None)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if not allowed_url(args.url) and not args.start_server:
        print("Refusing to run against a non-localhost URL.")
        return 2
    if args.repetitions < 1 or args.n < 1 or args.m < 1:
        print("Counts and repetitions must be positive.")
        return 2

    mode = args.mode or (
        "baseline"
        if os.getenv("RATE_LIMIT_ENABLED", "true").lower() in ("false", "0", "no")
        else "protected"
    )
    process = None
    log_handle = None
    env_before = os.environ.get("RATE_LIMIT_ENABLED")
    try:
        if args.start_server:
            output = ROOT / "audit-output"
            output.mkdir(exist_ok=True)
            process, env, log_handle = start_local_api(
                mode, args.port, output / ("spam-api-" + mode + ".log")
            )
            os.environ.update({
                key: value
                for key, value in env.items()
                if key in (
                    "IP_HASH_SECRET",
                    "DATABASE_URL",
                    "TRUST_PROXY_HOPS",
                    "POST_PER_MIN",
                    "POST_PER_HOUR",
                    "GLOBAL_POST_PER_HOUR",
                    "DELETE_PER_MIN",
                    "RATE_LIMIT_ENABLED",
                )
            })
            url = "http://127.0.0.1:%d" % args.port
            wait_for_api(process, url)
        else:
            url = args.url

        runs, aggregate = run_repetitions(
            url, args.repetitions, args.n, args.m
        )
        write_results(mode, args.repetitions, args.n, args.m, runs, aggregate)
        for scenario, metrics in aggregate.items():
            print(
                "%s: accepted=%d blocked=%d false_positives=%d errors=%d p50=%.1fms p95=%.1fms"
                % (
                    scenario,
                    metrics.get("accepted", 0),
                    metrics.get("blocked", 0),
                    metrics.get("false_positives", 0),
                    metrics.get("errors", 0),
                    metrics["p50_ms"],
                    metrics["p95_ms"],
                )
            )
        return 0
    finally:
        if env_before is None:
            os.environ.pop("RATE_LIMIT_ENABLED", None)
        else:
            os.environ["RATE_LIMIT_ENABLED"] = env_before
        if process is not None:
            stop_local_api(process, log_handle)


if __name__ == "__main__":
    sys.exit(main())
