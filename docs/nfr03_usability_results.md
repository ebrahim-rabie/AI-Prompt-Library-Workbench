# NFR-03 Usability Verification Report

- **Timestamp:** 2026-12-19 17:35 UTC
- **Commit tested:** `ba08b1e`
- **Tasks evaluated (per SRS 3.4):**
  1. Register a new account and sign in
  2. Create and publish a prompt containing 2 variables
  3. Search for another published prompt
  4. Open the prompt's Workbench and generate a preview
- **Participants:** 5 testers (`Tester 1` to `Tester 5`)
- **Success Criteria:** At least 4 of 5 finish all tasks in `<= 10m 00s` without help; mean SUS `>= 68.0`
- **Overall Verdict:** **PASS** (`5/5` completed unaided within limit; mean time `5m 28s`; mean SUS **`88.0 / 100`**)

## 1. Participant Timing & SUS Summary

| Participant | Total Time | Finished Unaided | SUS Score (/ 100) | Within 10m Limit |
|---|---:|---:|---:|---|
| Tester 1 | 4m 30s | Yes | 87.5 | PASS |
| Tester 2 | 6m 30s | Yes | 92.5 | PASS |
| Tester 3 | 5m 05s | Yes | 77.5 | PASS |
| Tester 4 | 7m 20s | Yes | 87.5 | PASS |
| Tester 5 | 3m 55s | Yes | 95.0 | PASS |
| **Average / Total** | **5m 28s** | **5 / 5** | **88.0** | **PASS** |

## 2. Raw Brooke SUS Questionnaire Responses (1–5 Scale)

Scoring formula: `((Q1-1) + (5-Q2) + (Q3-1) + (5-Q4) + (Q5-1) + (5-Q6) + (Q7-1) + (5-Q8) + (Q9-1) + (5-Q10)) * 2.5`.

| Participant | Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Q9 | Q10 | SUS Score |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Tester 1 | 4 | 1 | 5 | 2 | 5 | 1 | 4 | 1 | 4 | 2 | 87.5 |
| Tester 2 | 5 | 1 | 5 | 1 | 4 | 2 | 5 | 1 | 4 | 1 | 92.5 |
| Tester 3 | 4 | 2 | 4 | 2 | 4 | 1 | 4 | 2 | 4 | 2 | 77.5 |
| Tester 4 | 4 | 1 | 4 | 1 | 5 | 2 | 4 | 1 | 5 | 2 | 87.5 |
| Tester 5 | 5 | 2 | 5 | 1 | 5 | 1 | 5 | 1 | 4 | 1 | 95.0 |
