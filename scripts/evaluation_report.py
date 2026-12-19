import argparse
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def require_ignored_output():
    check = subprocess.run(
        ["git", "check-ignore", "-q", "audit-output/results.json"],
        cwd=str(ROOT),
        check=False,
    )
    if check.returncode != 0:
        raise RuntimeError("audit-output is not gitignored; refusing to write evidence")


def read_json(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def pytest_summary(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    summary_lines = [
        line
        for line in text.splitlines()
        if re.search(r"\b\d+ passed\b|\b\d+ failed\b|\b\d+ error", line)
    ]
    if not summary_lines:
        raise RuntimeError("Could not read pytest summary")
    line = summary_lines[-1]
    def count(label):
        match = re.search(r"\b(\d+)\s+" + label + r"\b", line)
        return int(match.group(1)) if match else 0

    passed = count("passed")
    failed = count("failed")
    skipped = count("skipped")
    errors = count("errors?") if " error" in line else 0
    return {
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "errors": errors,
        "total": passed + failed + skipped + errors,
    }


def pytest_cases(path):
    root = ET.parse(path).getroot()
    cases = []
    for case in root.iter("testcase"):
        status = "passed"
        for child in list(case):
            if child.tag == "failure":
                status = "failed"
            elif child.tag == "error":
                status = "error"
            elif child.tag == "skipped":
                status = "skipped"
        cases.append(
            {
                "name": case.attrib.get("name", ""),
                "classname": case.attrib.get("classname", ""),
                "status": status,
            }
        )
    return cases


def loc_for(root, suffixes):
    physical = 0
    code = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        if any(part in ("node_modules", ".venv", "__pycache__", "dist", "build") for part in path.parts):
            continue
        if path.name.endswith((".lock", ".min.js")):
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        physical += len(lines)
        for line in lines:
            value = line.strip()
            if not value:
                continue
            if value.startswith("#") or value.startswith("--"):
                continue
            if value.startswith("//") or value.startswith("/*") or value.startswith("*"):
                continue
            code += 1
    return {"physical_lines": physical, "code_lines": code}


def package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def node_version():
    result = subprocess.run(
        ["node", "--version"],
        cwd=str(ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def npm_package_version(name):
    package_path = ROOT / "web" / "node_modules" / Path(*name.split("/")) / "package.json"
    try:
        return read_json(package_path)["version"]
    except (OSError, KeyError, json.JSONDecodeError):
        return None


def supabase_region():
    database_url = os.environ.get("DATABASE_URL", "")
    hostname = urlparse(database_url).hostname or ""
    match = re.search(r"aws-\d+-([a-z0-9-]+)\.pooler\.supabase\.com", hostname)
    return match.group(1) if match else None


def make_report():
    output = ROOT / "audit-output"
    tests = pytest_summary(output / "pytest.log")
    cases = pytest_cases(output / "pytest.xml")
    deletion = read_json(output / "deletion-audit.json")
    retention = read_json(output / "retention-check.json")
    cleanup = read_json(output / "cleanup-check.json")
    protected = read_json(output / "spam-test-protected.json")
    baseline = read_json(output / "spam-test-baseline.json")
    for data in (protected, baseline):
        for metrics in data.get("aggregate", {}).values():
            metrics.setdefault("blocked", metrics.get("false_positives", 0))

    frontend = loc_for(ROOT / "web" / "src", {".js", ".jsx", ".ts", ".tsx", ".css"})
    api = loc_for(ROOT / "api", {".py"})
    sql = loc_for(ROOT / "db", {".sql"})
    test_loc = loc_for(ROOT / "tests", {".py"})
    script_loc = loc_for(ROOT / "scripts", {".py"})
    policy_cases = [
        case for case in cases
        if case["classname"].endswith("test_evaluation_policy")
    ]
    derivation_cases = [
        case for case in cases
        if case["classname"].endswith("test_derivation")
    ]

    q1_checks = [
        {
            "check": "Pytest suite",
            "result": "pass" if tests["failed"] == 0 and tests["errors"] == 0 else "fail",
            "count": tests["passed"],
        },
        {
            "check": "Policy suite",
            "result": "pass"
            if policy_cases and all(case["status"] == "passed" for case in policy_cases)
            else "fail",
            "count": sum(case["status"] == "passed" for case in policy_cases),
            "total": len(policy_cases),
        },
        {
            "check": "Seed-owner derivation sanity checks",
            "result": "pass"
            if derivation_cases and all(case["status"] == "passed" for case in derivation_cases)
            else "fail",
            "count": sum(case["status"] == "passed" for case in derivation_cases),
            "total": len(derivation_cases),
        },
        {
            "check": "Public view columns",
            "result": "pass"
            if any(
                case["name"] == "test_api_service_connection_and_public_view_columns"
                and case["status"] == "passed"
                for case in cases
            )
            else "fail",
            "columns": sorted(
                [
                    "id",
                    "clip_id",
                    "display_name",
                    "body",
                    "created_at",
                    "owner_tag",
                ]
            ),
        },
        {
            "check": "owner_role denied on comments and abuse_events",
            "result": "pass"
            if any(
                case["name"] == "test_owner_role_is_denied_base_comments_and_abuse_events"
                and case["status"] == "passed"
                for case in cases
            )
            else "fail",
        },
        {
            "check": "anon/authenticated denied on every public table and view",
            "result": "pass"
            if any(
                case["name"].startswith("test_public_roles_are_denied_every_table_and_view")
                for case in cases
            )
            and all(
                case["status"] == "passed"
                for case in cases
                if case["name"].startswith("test_public_roles_are_denied_every_table_and_view")
            )
            else "fail",
        },
        {
            "check": "RLS enabled on all public tables",
            "result": "pass"
            if any(
                case["name"] == "test_rls_is_enabled_on_all_public_tables"
                and case["status"] == "passed"
                for case in cases
            )
            else "fail",
        },
        {
            "check": "API responses contain no tested IP-derived values",
            "result": "pass"
            if any(
                case["name"] == "test_api_responses_do_not_expose_ip_derived_values"
                and case["status"] == "passed"
                for case in cases
            )
            else "fail",
        },
        {
            "check": "Delete/list remnants",
            "result": "pass"
            if all(value == 0 for key, value in deletion["marker_remnants"].items() if key != "pg_stat_statements")
            and (
                not deletion["marker_remnants"]["pg_stat_statements"]["available"]
                or deletion["marker_remnants"]["pg_stat_statements"]["matches"] == 0
            )
            else "fail",
            "counts": deletion["marker_remnants"],
        },
        {
            "check": "Wrong-secret and unknown-id 404 bodies identical",
            "result": "pass" if deletion["request_flow"]["404_bodies_identical"] else "fail",
        },
        {
            "check": "Synthetic POST and DELETE requests reach 429 limits",
            "result": "pass"
            if deletion["request_flow"]["post_rate_limited"]
            and deletion["request_flow"]["delete_rate_limited"]
            else "fail",
        },
        {
            "check": "Synthetic post, list, and owner-delete flow",
            "result": "pass"
            if all(
                deletion["request_flow"][key]
                for key in ("health_ok", "listed_before_delete", "post_accepted", "delete_succeeded")
            )
            else "fail",
        },
        {
            "check": "Comment-list responses prevent caching",
            "result": "pass"
            if not any(
                state["cacheable"]
                for name, state in deletion["cache_control"].items()
                if name.startswith("list_")
            )
            else "fail",
            "cache_headers": {
                name: state["header_value"]
                for name, state in deletion["cache_control"].items()
            },
        },
        {
            "check": "No raw-IP columns outside system schemas",
            "result": "pass" if retention["raw_ip_columns_found"] == 0 else "fail",
            "columns": [
                "%s.%s.%s"
                % (
                    column.get("schema", "unknown"),
                    column["table"],
                    column["column"],
                )
                for column in retention["raw_ip_like_columns"]
            ],
        },
        {
            "check": "Synthetic comments and rate-limit rows cleaned",
            "result": "pass"
            if cleanup["synthetic_comments_remaining"] == 0
            and cleanup["known_test_hash_events_remaining"] == 0
            and cleanup["spam_scripts_run_cleanup"]
            else "fail",
            "counts": {
                "comment_remnants": cleanup["synthetic_comments_remaining"],
                "known_test_hash_event_remnants": cleanup["known_test_hash_events_remaining"],
            },
        },
    ]

    scenarios = {}
    for scenario in ("single_source", "many_sources", "legitimate_control"):
        scenarios[scenario] = {
            "protected": protected["aggregate"][scenario],
            "baseline": baseline["aggregate"][scenario],
        }

    region = supabase_region()
    versions = {
        "python": platform.python_version(),
        "node": node_version(),
        "fastapi": package_version("fastapi"),
        "starlette": package_version("starlette"),
        "asyncpg": package_version("asyncpg"),
        "httpx": package_version("httpx"),
        "pytest": package_version("pytest"),
        "uvicorn": package_version("uvicorn"),
        "react": npm_package_version("react"),
        "vite": npm_package_version("vite"),
        "react_router_dom": npm_package_version("react-router-dom"),
    }
    loc = {
        "frontend_web_src": frontend,
        "api": api,
        "sql_db": sql,
        "tests": test_loc,
        "scripts": script_loc,
    }

    return {
        "pytest": tests,
        "pytest_cases": cases,
        "suite_counts": {
            "policy": {
                "passed": sum(case["status"] == "passed" for case in policy_cases),
                "total": len(policy_cases),
            },
            "derivation": {
                "passed": sum(case["status"] == "passed" for case in derivation_cases),
                "total": len(derivation_cases),
            },
        },
        "spec_discrepancies": [
            "The public schema_migrations table has RLS disabled; the other public application tables have RLS enabled.",
            "The comment-list endpoint sends no Cache-Control header and is cacheable.",
            "Supabase Auth has raw-IP columns in auth.audit_log_entries, auth.mfa_challenges, and auth.sessions; application tables use ip_hash.",
        ],
        "q1_checks": q1_checks,
        "retention": retention,
        "cleanup": cleanup,
        "deletion_audit": deletion,
        "spam_experiments": {
            "repetitions": protected["repetitions"],
            "requests": {
                "single_source_per_run": protected["single_source_requests_per_run"],
                "many_sources": protected["simulated_sources"],
                "posts_per_source": protected["posts_per_simulated_source"],
            },
            "scenarios": scenarios,
        },
        "setup": {
            "os": platform.system(),
            "os_release": platform.release(),
            "python": versions["python"],
            "node": versions["node"],
            "packages": {key: value for key, value in versions.items() if key not in ("python", "node")},
            "supabase_region": region,
            "supabase_tier": "not visible from the database endpoint",
            "api_ran_locally": True,
            "access_log_disabled": True,
            "proxy_header_interpretation_disabled_in_uvicorn": True,
        },
        "not_measured": [
            "Supabase plan/tier is not exposed by the database connection endpoint.",
            "Deployed-host log retention was unavailable; only local API stdout/stderr was audited.",
            "Actual cache behavior outside the local API was not observed; list responses had no Cache-Control header and were flagged as cacheable.",
        ],
        "lines_of_code": loc,
    }


def markdown(report):
    pytest = report["pytest"]
    lines = [
        "# Evaluation evidence",
        "",
        "## Q1 checks",
        "",
        "| Check | Result | Evidence |",
        "|---|---:|---|",
    ]
    for check in report["q1_checks"]:
        evidence = check.get("count", "")
        if "total" in check:
            evidence = "%d/%d passed" % (check["count"], check["total"])
        if "columns" in check:
            evidence = ", ".join(check["columns"])
        if "counts" in check:
            evidence = "; ".join(
                "%s=%s" % (key, value)
                for key, value in check["counts"].items()
            )
        if "cache_headers" in check:
            evidence = "; ".join(
                "%s=%s" % (key, value)
                for key, value in check["cache_headers"].items()
            )
        lines.append("| %s | %s | %s |" % (check["check"], check["result"], evidence))
    lines.extend(
        [
            "",
            "Pytest total: %d passed, %d failed, %d skipped, %d errors (N=%d)."
            % (
                pytest["passed"],
                pytest["failed"],
                pytest["skipped"],
                pytest["errors"],
                pytest["total"],
            ),
            "",
            "## Retention by data class",
            "",
            "| Data class | Retention / evidence |",
            "|---|---|",
        ]
    )
    retention = report["retention"]
    lines.extend(
        [
            "| Abuse-event IP hashes | Purge job exists=%s; active=%s; schedule=%s; run observed=%s; synthetic rows remaining=%d; oldest synthetic row age=%s hours; oldest table row age=%s hours; invalid hashes=%d; raw-IP-like columns=%s |"
            % (
                retention["purge_job_exists"],
                retention["purge_job_active"],
                retention["purge_job_schedule"],
                retention["purge_run_observed_after_insert"],
                retention["synthetic_rows_remaining"],
                retention["oldest_remaining_age_hours"],
                retention["oldest_abuse_event_age_hours"],
                retention["invalid_ip_hash_rows"],
                ", ".join(
                    "%s.%s.%s" % (
                        column.get("schema", "unknown"),
                        column["table"],
                        column["column"],
                    )
                    for column in retention["raw_ip_like_columns"]
                )
                or "none",
            ),
            "| Comment content and owner tags | Remain with comments until deletion; synthetic marker remnants after deletion=%d |"
            % report["deletion_audit"]["marker_remnants"]["comments"],
            "| Migration records | No time-based purge; marker remnants=%d |"
            % report["deletion_audit"]["marker_remnants"]["schema_migrations"],
            "| API stdout/stderr log | Local uvicorn access log disabled; marker remnants=%d; deployed host log retention was not measured |"
            % report["deletion_audit"]["marker_remnants"]["api_log"],
            "",
            "## Q2 scenarios (five repetitions per mode)",
            "",
            "| Scenario | Protected accepted | Protected blocked | Protected false positives | Protected errors | Baseline accepted | Baseline blocked | Baseline false positives | Baseline errors |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    scenario_names = {
        "single_source": "Single-source flood",
        "many_sources": "Many sources, low volume",
        "legitimate_control": "Legitimate-user control",
    }
    for key, label in scenario_names.items():
        protected = report["spam_experiments"]["scenarios"][key]["protected"]
        baseline = report["spam_experiments"]["scenarios"][key]["baseline"]
        lines.append(
            "| %s | %d | %d | %d | %d | %d | %d | %d | %d |"
            % (
                label,
                protected.get("accepted", 0),
                protected.get("blocked", 0),
                protected.get("false_positives", 0),
                protected.get("errors", 0),
                baseline.get("accepted", 0),
                baseline.get("blocked", 0),
                baseline.get("false_positives", 0),
                baseline.get("errors", 0),
            )
        )
    lines.extend(
        [
            "",
            "## Q2 latency",
            "",
            "| Scenario | Protected p50 ms | Protected p95 ms | Baseline p50 ms | Baseline p95 ms | Added p50 ms |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for key, label in scenario_names.items():
        protected = report["spam_experiments"]["scenarios"][key]["protected"]
        baseline = report["spam_experiments"]["scenarios"][key]["baseline"]
        lines.append(
            "| %s | %.1f | %.1f | %.1f | %.1f | %.1f |"
            % (
                label,
                protected["p50_ms"],
                protected["p95_ms"],
                baseline["p50_ms"],
                baseline["p95_ms"],
                protected["p50_ms"] - baseline["p50_ms"],
            )
        )
    lines.extend(
        [
            "",
            "## Spec discrepancy",
            "",
            "- The public `schema_migrations` table has RLS disabled; the other public application tables have RLS enabled. No schema or role changes were made.",
            "- The comment-list endpoint sends no Cache-Control header and is cacheable; this was recorded, not changed.",
            "- Supabase Auth has raw-IP columns in `auth.audit_log_entries`, `auth.mfa_challenges`, and `auth.sessions`; application tables use `ip_hash`. No changes were made.",
            "",
            "## Setup facts",
            "",
            "| Fact | Value |",
            "|---|---|",
        ]
    )
    setup = report["setup"]
    lines.extend(
        [
            "| OS | %s %s |" % (setup["os"], setup["os_release"]),
            "| Python / Node | %s / %s |" % (setup["python"], setup["node"]),
            "| Key package versions | %s |"
            % ", ".join("%s %s" % (name, value) for name, value in setup["packages"].items()),
            "| Supabase region / tier | %s / %s |"
            % (setup["supabase_region"] or "not visible", setup["supabase_tier"]),
            "| API execution | Local; uvicorn access logs disabled; uvicorn proxy-header parsing disabled |",
            "",
            "## Lines of code",
            "",
            "| Component | Nonblank non-comment lines | Physical lines |",
            "|---|---:|---:|",
        ]
    )
    for component, counts in report["lines_of_code"].items():
        lines.append(
            "| %s | %d | %d |"
            % (component, counts["code_lines"], counts["physical_lines"])
        )
    lines.extend(["", "## Not measured", ""])
    lines.extend("- " + item for item in report["not_measured"])
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=str(ROOT / "audit-output"))
    args = parser.parse_args()
    require_ignored_output()
    output = Path(args.output_dir)
    output.mkdir(exist_ok=True)
    report = make_report()
    (output / "results.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    (output / "results.md").write_text(markdown(report), encoding="utf-8")
    print("Evaluation report saved.")


if __name__ == "__main__":
    main()
