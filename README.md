# Tender Finder

Kenyan tender scout + bid drafter. One command fetches open tenders from public
Kenyan sources, scores each 0-5 on five dimensions, writes a ranked scouting
report, and drafts bid skeletons for the top picks.

Project #2 of the Kenya Projects Pipeline. Built by GIMA for GashoTech.

## 5-minute architecture

    tender_finder.py            one command: fetch -> parse -> score -> report -> drafts
    tf/
      config.py                 env-only configuration + budget cap (no secrets needed)
      http_client.py            fetch w/ retries+backoff, 24h cache, robots.txt, budget
      schema.py                 TenderRecord + validation (no PII fields exist here)
      dates.py                  Kenyan date/deadline parsing
      safety.py                 checks on third-party text and links
      score.py                  deterministic 5-dimension scorer (pure function)
      report.py                 reports/YYYY-MM-DD-tenders.md writer
      drafter.py                4-section bid skeletons for top picks
      sources/
        ppip.py                 PPIP / tenders.go.ke public API (primary, live)
        wp_category.py          county portals via WordPress REST (Kisumu, Kajiado)
        gazette.py              Kenya Gazette archive (kenyalaw.org) monitor
    reports/                    daily scouting reports
    drafts/YYYY-MM-DD/          bid skeletons for top picks
    cache/                      24h raw-fetch cache (PII-scrubbed at write time)
    logs/last-run.log           every request/retry/cache-hit (cumulative evidence)
    tests/run_tests.py          determinism + schema + parsing tests (stdlib only)
    tests/test_safety.py        input handling and publisher tests (offline)
    tests/retry_demo.py         retry/backoff evidence harness (local, no network)

Data flow: source adapter -> TenderRecord -> validate -> score (pure) ->
rank -> report.md + drafts/. A record that fails validation or lacks a
deadline is excluded and listed in the report's "Excluded" section — never
guessed at.

## How to run

    cd tender-finder
    python3 tender_finder.py        # ~100-110s cold cache, ~30s warm; 39-50 HTTP requests cold
    python3 tests/run_tests.py      # offline tests
    python3 tests/test_safety.py    # input handling + publisher, offline
    python3 tests/retry_demo.py     # retry/backoff proof

No installs (Python 3 stdlib only), no API keys, no accounts.

Outputs land in `reports/YYYY-MM-DD-tenders.md` and `drafts/YYYY-MM-DD/`.

## Sources

| Source | What | Live status (2026-10-07) |
|--------|------|--------------------------|
| PPIP / tenders.go.ke `/api/active-tenders` | national procurement portal (Government of Kenya) | LIVE — ~496 active tenders, Laravel-paginated JSON |
| County portals (kisumu.go.ke, kajiado.go.ke) | county tender-notice categories via wp-json REST | Reachable but STALE (last notices 2020/2019) — reported as degraded, excluded from ranking |
| Kenya Gazette (kenyalaw.org/gazettes) | official gazette archive | LIVE — issues are PDFs; adapter monitors/links latest issues, extracts records only when notice+deadline genuinely parse (0 extracted is a valid, reported outcome) |

All sources are free public endpoints. robots.txt is checked per origin and
honoured. Rate limits (HTTP 429) are honoured with Retry-After-aware backoff.

## Scoring rubric (deterministic — same input, same scores)

Five dimensions, 0-5 each; total 0-25. `score_record(record, run_date)` is a
pure function of the record and the run date.

1. **Capability fit** — distinct GashoTech-capability keyword hits
   (IT, software, web/website, applications/systems/portal/database/data,
   networks, cyber/security/surveillance/CCTV, automation/AI/ML, cloud/ERP,
   computers/servers/broadband/internet, licensing, digital/technology/smart,
   consultancy/support): 4+ hits = 5, 3 = 4, 2 = 3, 1 = 2, 0 = 0
   (1 if the category is services/consultancy).
2. **Deadline feasibility** — days from run date to close:
   >=21 = 5, 14-20 = 4, 7-13 = 3, 3-6 = 2, 1-2 = 1, closed = 0.
3. **Buyer credibility** — Approved/registered status +2 (official
   publication +1), buyer website +1, buyer contact email +1,
   public-entity name pattern +1. Clamped 0-5.
4. **Value range** — disclosed KSh value banding: 2M-20M = 5, 20M-100M = 4,
   500k-2M = 3, >100M = 3, <500k = 2. **Undisclosed = 2 (neutral) — values are
   never estimated.**
5. **Competition** (higher = better odds) — direct/low-value method = 4,
   restricted/alternative = 3, open/unknown = 2; reserved/AGPO = -2;
   tender fee >= KSh 1,000 = +1. Clamped 0-5.

Ranking: total desc, then earliest deadline, then uid. Top picks need
capability fit >= 3 AND deadline feasibility >= 2 (still open); top N (default 3)
get bid skeletons.

## Tier 1 standards mapping

| Standard | Where |
|----------|-------|
| retries with backoff on fetch failures | `tf/http_client.py` (exponential 1s/2s/4s; 429 honours Retry-After); proof: `logs/retry-demo.log`, `tests/retry_demo.py` |
| raw fetches cached 24h | `tf/http_client.py` `_cache_get/_cache_put`, sha256-keyed JSON in `cache/`, TTL env-configurable |
| budget cap per run | `tf/http_client.py` `Budget` — request cap (default 80) + wall-clock cap (default 600s); both recorded in the report |
| source URL logged per record | every report row carries its source URL; every fetch is logged |
| schema-validated parsed records | `tf/schema.py` `validate_record` — invalid records dropped and listed in "Excluded" |
| secrets env-sourced only | no secrets exist at all; all config from `TENDERFINDER_*` env vars |
| no PII stored | schema has no PII fields; PPIP personal user objects stripped at parse AND scrubbed from cache at write; org-level buyer contact kept for bid drafting |
| README | this file |

## Judgment calls (made overnight, documented)

1. **PII stripping** — the PPIP API embeds personal user objects (names, ID
   numbers, personal phones/emails). Dropped at parse time and scrubbed from
   cached bodies. Organisation-level buyer fields (entity name, office email,
   website) are kept because bid responses need them.
2. **Gazette honesty** — gazette notices live in PDF issues; the adapter
   monitors and links the latest real issues but extracts records only when a
   notice and deadline genuinely parse from HTML. "0 extracted, monitored" is a
   valid reported state.
3. **Stale county portals** — posts older than 30 days are listed as excluded
   with their dates, not silently dropped.
4. **Undisclosed value = neutral 2** — never estimated from vibes.
5. **Deadline times** — when a notice states no time, end-of-day (23:59) is
   assumed and flagged in the record's deadline note.
6. **Top-pick bar** — capability fit >= 3 and at least ~3 days left: a tender
   closing in 48h is not a realistic bid, so it ranks but never gets a draft.

## Env vars (all optional)

    TENDERFINDER_BUDGET_SECONDS=600     per-run wall-clock cap
    TENDERFINDER_MAX_REQUESTS=80        per-run request cap
    TENDERFINDER_CACHE_TTL_HOURS=24     fetch cache TTL
    TENDERFINDER_MAX_RETRIES=3          fetch retries per URL
    TENDERFINDER_BACKOFF_BASE=1.0       exponential backoff base (seconds)
    TENDERFINDER_POLITE_DELAY=1.0       delay between pages of one source
    TENDERFINDER_PPIP_MAX_PAGES=30      pages of 10 from the PPIP API
    TENDERFINDER_STALE_DAYS=30          county posts older than this are excluded
    TENDERFINDER_TOP_PICKS=3            bid skeletons per run

## Snapshot + scheduled publishing

    python3 tender_finder.py --json PATH

`--json` additionally writes the machine-readable snapshot (`tf/snapshot.py`):
top 50 ranked tenders, the run's top picks with their 4 draft sections
text-extracted from the generated draft files, run metadata and source health —
the JSON contract consumed by the gasho.tech site
(`data/tenders-snapshot.json`).

`scripts/publish-snapshot.sh [--dry-run]` runs the tool with `--json` to a temp
file and publishes it to `data/tenders-snapshot.json` in the site repo. It uses
its own clone of that repo (`DEST_REPO`, default `../gasho.tech`), which is
hard-reset to `origin/main` on every run, so set it up once and use it for
nothing else:

    git clone https://github.com/GashoMugo/gasho.tech <dir>
    git -C <dir> config publisher.owned true

The script refuses a clone without that mark, pushes only the one snapshot
commit it made, refuses an empty tender list, refuses a list under half the
published one while a source that fed it is failing, holds a lock
(`logs/publish.lock`) and stops after 15 minutes. `--dry-run` never commits or
pushes. Every publish is logged to `logs/publish.log`; cron runs it every 3
hours.

**Source text checks** (`tf/safety.py`): shown fields are one line of at most 300
characters, contact details and payment instructions are left out, links must be
on the source's own site, and fetched replies are limited to 5 MB.

**Cache override (documented):** the fetch cache TTL defaults to 24h but the
publish schedule is 3h, so `publish-snapshot.sh` exports
`TENDERFINDER_CACHE_TTL_HOURS=3` — cached fetches are still used, but only
entries ≤ 3h old count as fresh; older ones are refetched, keeping published
data at least as fresh as the schedule.

## Housekeeping notes

- `.backup-20261007/` — pre-hardening backup kept for reversibility. Its
  `cache-raw-pii/` snapshot has since been scrubbed with the same
  `tf/http_client.py::_scrub_pii` used on the live cache (verified: no PII keys
  remain). Contents: one earlier report, drafts, and run log from the same day.
  Safe to delete once the build is accepted.
- `cache/` bodies are PII-scrubbed at write time (raw source JSON contains
  personal user objects; the no-PII rule wins over raw fidelity).
