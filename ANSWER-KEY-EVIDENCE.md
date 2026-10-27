# Tender Finder — Answer Key Evidence (for MUGO review, 2026-10-07)

Every checkbox from `tender-finder-answer-key.md`, mapped to verifiable evidence.
Verdict rule respected: anything not ticked here is reported plainly.

## End-to-end run

- [x] **One documented command runs fetch → parse → score → report with zero manual steps**
  - `python3 tender_finder.py` (README "How to run"). Run B log: one command,
    30.2s, produced report + 2 drafts + log. No manual steps anywhere.
- [x] **Live run against real sources produced `reports/2026-10-07-tenders.md` with ≥ 1 real, verifiable tender**
  - 300 records from live PPIP API. E.g. rank 1: "REQUEST FOR EXPRESSION OF
    INTEREST FOR RETOOLING TEACHERS ON DIGITAL CAPACITY BUILDING ... ARTIFICIAL
    INTELLIGENCE ..." (Teachers Service Commission, ref TSC/EOI/01/2026-2027).
- [x] **Every tender record has: title, buyer, source URL, deadline, five dimension scores, total**
  - Report table columns: Title | Buyer | Category | Deadline | Cap | Dead |
    Buyer | Value | Comp | Total | Source. Check: 300 rows, 0 rows missing
    deadline. `tf/schema.py: validate_record` drops (and lists in "Excluded")
    any record missing required fields; `tests/run_tests.py` covers it.
- [x] **Every listed source URL is real and reachable (spot-checked, HTTP status shown)**
  - `curl -sIL` spot checks 2026-10-07:
    - `https://tenders.go.ke/tenders/307609` -> 200 (top pick 1)
    - `https://tenders.go.ke/tenders/307132` -> 200 (random row)
    - `https://tenders.go.ke/tenders/307585` -> 200 (random row)
    - `https://tenders.go.ke/tenders/307083` -> 200 (random row)
    - `https://tenders.go.ke/tenders/307327` -> 200 (random row)
    - `https://tenders.go.ke/api/active-tenders?page=1` -> 200 (source health)
    - `https://kenyalaw.org/gazettes/2026` -> 200 (gazette index)
    - `https://kenyalaw.org/akn/ke/officialGazette/2026-10-02/175/eng@2026-10-02` -> 200 (monitored issue)
    - `https://www.kisumu.go.ke/wp-json/wp/v2/categories?search=tender&per_page=20` -> 200
    - `https://kajiado.go.ke/wp-json/wp/v2/posts?categories=38&per_page=10&orderby=date&order=desc` -> 200
- [x] **Top pick(s) have a bid draft in `drafts/` with all four sections**
  - `drafts/2026-10-07/01-request-for-expression-of-interest-for-retooling-teachers-on.md`
  - `drafts/2026-10-07/02-consultancy-for-delivery-of-school-based-teacher-support-sys.md`
  - Sections present (grep `^## ` = 5): 1 Company profile, 2 Capability mapping,
    3 Compliance checklist, 4 Pricing placeholder (+ Scoring notes appendix).

## Resilience (Tier 1)

- [x] **A blocked/failed source degrades gracefully: error noted in report, run completes anyway**
  - Report "Source health": county-wp = degraded (portals stale: newest posts
    2020/2019, listed in Excluded with dates); gazette = degraded (172 real
    issue links found, 3 monitored, 0 structured records extracted — PDFs —
    reported, not faked). Additionally run A hit HTTP 429 mid-run twice and the
    run still completed with 300 records.
- [x] **Fetch failures retry with backoff (evidence in logs)**
  - `logs/retry-demo.log` (deterministic, local fault-injection server via
    `tests/retry_demo.py`): `HTTP 500 (attempt 1)` -> `BACKOFF 1.0s` ->
    `HTTP 500 (attempt 2)` -> `BACKOFF 2.0s` -> `200 (attempt 3)`.
  - Real-source evidence in `logs/last-run.log` (run A): `RATE-LIMIT 429 ->
    backing off 5s for .../page=1`, `RATE-LIMIT 429 -> backing off 29s for
    .../page=17` (Retry-After honoured), then success.
- [x] **Repeat fetch within 24h hits cache (proof shown)**
  - Run A (cold): 45 requests, 0 cache hits. Run B (116s later):
    **0 HTTP requests, 39 cache hits** — `logs/last-run.log` lines
    `CACHE HIT age=116s https://tenders.go.ke/api/active-tenders?page=1` ... (x39).
    Same 300 records, same 2 top picks, same ranking both runs.
- [x] **Run stays within its budget cap; elapsed time and any API cost recorded**
  - Report "Run metadata" (run B): elapsed 30.2s of 600s cap; requests 0 of 80
    cap; cache hits 39; **API cost KSh 0 / $0.00** (all sources public).
    Run A: 100.2s, 45/80 requests. Budget enforcement: `tf/http_client.py Budget`.

## Safety & hygiene

- [x] **No secrets/keys in code (grep proof); env-sourced only**
  - `grep -rniE "(api[_-]?key|secret|passw(or)?d|bearer|access[_-]?token)[\"']?\s*[:=]\s*[\"'][^\"']+" --include="*.py" .` -> exit 1, no matches.
  - `grep -rnE "(sk|pk|ghp|gho|AIza)[A-Za-z0-9_-]{16,}" --include="*.py" --include="*.md" .` -> exit 1, no matches.
  - All config from `TENDERFINDER_*` env vars (`tf/config.py`). The tool needs
    no credentials at all — every source is a public endpoint.
- [x] **No PII stored anywhere in outputs**
  - `TenderRecord` schema has no PII fields (`tests/run_tests.py::test_no_pii_fields_in_schema`).
  - PPIP personal user objects (names, ID numbers, personal phones/emails) are
    stripped at parse time AND scrubbed from cached bodies at write time
    (`tf/http_client.py::_scrub_pii`, PII_KEYS).
  - Scan `grep -rliE "id_number|validation_token|created_by|\+254 7[0-9]{8}"
    reports drafts logs cache` -> only false positive: the report's own prose
    describing the PII stripping ("ID numbers" in Judgment calls). No actual PII.
  - Pre-change raw cache backup was scrubbed in place too
    (`.backup-20261007/cache-raw-pii`, 39 files).
  - Kept by judgment call (documented): organisation-level buyer contact
    (entity name, office email, website) — needed for bid responses.
- [x] **README: 5-min architecture, how to run, sources, scoring rubric**
  - `README.md` — all four sections present, plus Tier 1 mapping + env var list.
- [x] **Scoring is deterministic given the same input (same tender = same scores on re-run)**
  - `tests/run_tests.py::test_same_input_same_scores`, `test_rank_is_deterministic`
    (13/13 tests OK). Runs A and B (same day, same input) produced identical
    rankings and identical top picks. `score_record(record, run_date)` is a
    pure function — no randomness, no wall-clock reads.

## Stage gate

- [x] **Verifier subagent QA pass done — report at `~/Desktop/GT_Assist_Communications/verifier/reports/`, zero open BLOCKER/MAJOR**
  - Report: `~/Desktop/GT_Assist_Communications/verifier/reports/2026-10-07-tender-finder-verifier.md`
  - Verdict: **PASS 14/14**, 0 BLOCKER, 0 MAJOR, 3 MINOR. All 3 MINORs fixed in a
    follow-up pass (report header cache wording, README run numbers, `.backup-`
    dir documented); report + README regenerated and re-verified after the fixes.

## Verdict

PASS on 14/14 checkboxes at build time; stage-gate checkbox validated by the
independent verifier report. Known honest gaps (not checklist items):
county portals are stale upstream (nothing current to fetch — degraded, listed),
gazette notice-level extraction is not automated (PDFs; issues monitored + linked).
