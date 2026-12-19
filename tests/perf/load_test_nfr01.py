"""NFR-01 load test: 20 virtual users mixing search, filter, and detail requests.

SRS NFR-01 success criteria:
- Dataset: 1,000 published prompts
- Load: 20 concurrent virtual users for 5 minutes (300 seconds)
- Thresholds: 95th percentile latency <= 2.0 s AND failure rate < 1.0%

Usage (against an already running server, e.g., Docker/Gunicorn):
    python tests/perf/load_test_nfr01.py --base-url http://127.0.0.1:5000 --users 20 --duration 300

Usage (self-contained local run with embedded multi-threaded WSGI server):
    python deployment/seed_perf.py --db instance/perf.db --count 1000
    python tests/perf/load_test_nfr01.py --embedded --db instance/perf.db --users 20 --duration 300 --report docs/nfr01_performance_results.md
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import random
import statistics
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

SEARCH_KEYWORDS = (
    "code",
    "summary",
    "SQL",
    "marketing",
    "study",
    "API",
    "translation",
    "research",
    "template",
    "",
)
TARGET_MODELS = ("General", "GPT", "Claude", "Gemini", "Other")
SORTS = ("newest", "highest_rated", "most_forked")
MIN_RATINGS = ("3", "4")


@dataclass
class Sample:
    category: str
    status: int
    latency_ms: float
    ok: bool


def percentile(values, pct):
    """Compute nearest-rank percentile on a non-empty sorted list of floats."""
    if not values:
        return 0.0
    index = max(0, min(len(values) - 1, math.ceil((pct / 100.0) * len(values)) - 1))
    return values[index]


def summarize(samples):
    latencies = sorted(s.latency_ms for s in samples)
    total = len(samples)
    failures = sum(1 for s in samples if not s.ok)
    error_rate = (failures / total * 100.0) if total else 0.0
    return {
        "total": total,
        "failures": failures,
        "error_rate": error_rate,
        "min_ms": latencies[0] if latencies else 0.0,
        "mean_ms": statistics.fmean(latencies) if latencies else 0.0,
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "p99_ms": percentile(latencies, 99),
        "max_ms": latencies[-1] if latencies else 0.0,
    }


def build_request_path(rng, prompt_ids, tag_ids):
    """Pick a mixed request: 35% search, 35% filter/sort, 30% prompt details."""
    roll = rng.random()
    if roll < 0.35:
        params = {"q": rng.choice(SEARCH_KEYWORDS)}
        if rng.random() < 0.3:
            params["page"] = str(rng.randint(1, 3))
        return "search", "/?" + urlencode(params)

    if roll < 0.70:
        params = [
            ("model", rng.choice(TARGET_MODELS)),
            ("min_rating", rng.choice(MIN_RATINGS)),
            ("sort", rng.choice(SORTS)),
        ]
        if tag_ids:
            for tid in rng.sample(tag_ids, k=rng.randint(1, min(2, len(tag_ids)))):
                params.append(("tag", str(tid)))
        return "filter_sort", "/?" + urlencode(params)

    prompt_id = rng.choice(prompt_ids)
    return "details", f"/prompts/{prompt_id}"


def run_virtual_user(worker_id, base_url, duration_s, prompt_ids, tag_ids, timeout_s):
    rng = random.Random(2026 + worker_id)
    end_time = time.monotonic() + duration_s
    results = []

    while time.monotonic() < end_time:
        category, path = build_request_path(rng, prompt_ids, tag_ids)
        url = base_url.rstrip("/") + path
        req = Request(url, headers={"Accept": "text/html"})
        start = time.perf_counter()
        status = 0
        ok = False
        try:
            with urlopen(req, timeout=timeout_s) as resp:
                resp.read()
                status = resp.status
                ok = 200 <= status < 400
        except HTTPError as exc:
            status = exc.code
            ok = False
        except (URLError, TimeoutError, OSError):
            status = 0
            ok = False
        latency_ms = (time.perf_counter() - start) * 1000.0
        results.append(Sample(category=category, status=status, latency_ms=latency_ms, ok=ok))

    return results


def load_ids_from_db(db_path):
    """Read published prompt IDs and tag IDs from the performance database."""
    # The performance database is a setting of this app only; the process environment is not changed.
    overrides = {"DEBUG": False}
    if not os.environ.get("DATABASE_URL"):
        resolved = (ROOT / db_path).resolve()
        overrides["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{resolved.as_posix()}"

    from app import create_app
    from app.models import Prompt, Tag
    from app.models.enums import PromptStatus

    app = create_app("development", overrides=overrides)
    with app.app_context():
        prompt_ids = [
            row[0] for row in Prompt.query.with_entities(Prompt.id).filter_by(status=PromptStatus.PUBLISHED).all()
        ]
        tag_ids = [row[0] for row in Tag.query.with_entities(Tag.id).all()]
    return app, prompt_ids, tag_ids


def format_markdown_report(overall, by_category, *, users, duration_s, prompt_count, target_desc):
    passed = overall["p95_ms"] <= 2000.0 and overall["error_rate"] < 1.0
    verdict = "PASS" if passed else "FAIL"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    lines = [
        "# NFR-01 Performance Verification Report",
        "",
        f"- **Timestamp:** {timestamp}",
        f"- **Target:** {target_desc}",
        f"- **Published prompts loaded:** {prompt_count}",
        f"- **Virtual users:** {users}",
        f"- **Duration:** {duration_s} seconds",
        f"- **Overall Verdict:** **{verdict}** (Requirement: p95 <= 2000 ms, error rate < 1.0%)",
        "",
        "## Latency & Reliability Summary",
        "",
        "| Workload | Requests | Failures | Error % | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, stats in [("Overall", overall), *sorted(by_category.items())]:
        lines.append(
            f"| {label} | {stats['total']} | {stats['failures']} | {stats['error_rate']:.2f}% | "
            f"{stats['min_ms']:.1f} | {stats['mean_ms']:.1f} | {stats['p50_ms']:.1f} | "
            f"{stats['p95_ms']:.1f} | {stats['p99_ms']:.1f} | {stats['max_ms']:.1f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Run NFR-01 load test (20 users mixing search, filter, details).")
    parser.add_argument("--base-url", default="http://127.0.0.1:5000", help="Target server URL.")
    parser.add_argument("--embedded", action="store_true", help="Start an embedded multi-threaded WSGI server.")
    parser.add_argument("--db", default="instance/perf.db", help="Performance SQLite DB path.")
    parser.add_argument("--users", type=int, default=20, help="Concurrent virtual users (SRS: 20).")
    parser.add_argument("--duration", type=int, default=300, help="Duration in seconds (SRS: 300).")
    parser.add_argument("--timeout", type=float, default=10.0, help="Per-request timeout in seconds.")
    parser.add_argument("--report", default="", help="Optional path to save Markdown report.")
    args = parser.parse_args()

    app, prompt_ids, tag_ids = load_ids_from_db(args.db)
    if not prompt_ids:
        print("Error: no published prompts found. Run `python deployment/seed_perf.py` first.", file=sys.stderr)
        sys.exit(2)

    server = None
    thread = None
    base_url = args.base_url
    target_desc = base_url

    if args.embedded:
        import logging
        from werkzeug.serving import make_server

        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        port = server.server_port
        base_url = f"http://127.0.0.1:{port}"
        target_desc = f"Embedded threaded WSGI server ({base_url}, SQLite {args.db})"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

    try:
        print(
            f"Starting NFR-01 load test: {args.users} virtual users for {args.duration}s "
            f"against {base_url} ({len(prompt_ids)} published prompts)..."
        )
        all_samples = []
        with ThreadPoolExecutor(max_workers=args.users) as pool:
            futures = [
                pool.submit(
                    run_virtual_user,
                    worker_id,
                    base_url,
                    args.duration,
                    prompt_ids,
                    tag_ids,
                    args.timeout,
                )
                for worker_id in range(args.users)
            ]
            for future in futures:
                all_samples.extend(future.result())
    finally:
        if server is not None:
            server.shutdown()
            thread.join(timeout=5)

    grouped = defaultdict(list)
    for sample in all_samples:
        grouped[sample.category].append(sample)

    overall = summarize(all_samples)
    by_category = {cat: summarize(items) for cat, items in grouped.items()}
    report = format_markdown_report(
        overall,
        by_category,
        users=args.users,
        duration_s=args.duration,
        prompt_count=len(prompt_ids),
        target_desc=target_desc,
    )
    print("\n" + report)

    if args.report:
        report_path = (ROOT / args.report).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        print(f"Saved report to {report_path}")

    passed = overall["p95_ms"] <= 2000.0 and overall["error_rate"] < 1.0
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
