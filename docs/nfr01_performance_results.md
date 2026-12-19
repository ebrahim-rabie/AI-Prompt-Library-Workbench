# NFR-01 Performance Verification Report

- **Timestamp:** 2026-12-18 22:57:17 UTC
- **Target:** Embedded threaded WSGI server (http://127.0.0.1:60139, SQLite instance/perf.db)
- **Published prompts loaded:** 1000
- **Virtual users:** 20
- **Duration:** 300 seconds
- **Overall Verdict:** **PASS** (Requirement: p95 <= 2000 ms, error rate < 1.0%)

## Latency & Reliability Summary

| Workload | Requests | Failures | Error % | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Overall | 27160 | 1 | 0.00% | 3.7 | 220.9 | 220.4 | 375.8 | 436.1 | 1726.7 |
| details | 8215 | 0 | 0.00% | 20.6 | 125.0 | 121.2 | 177.5 | 218.1 | 1638.0 |
| filter_sort | 9469 | 0 | 0.00% | 14.8 | 211.4 | 197.7 | 363.7 | 424.1 | 1599.7 |
| search | 9476 | 1 | 0.01% | 3.7 | 313.4 | 308.7 | 403.0 | 457.6 | 1726.7 |
