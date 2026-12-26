# DOX framework — tender-finder

**Kenyan tender scout + bid drafter — one command: fetch → parse → score → report → drafts**
**Stack:** Python 3 stdlib only (no third-party deps, no manifests, no server), free public Kenyan procurement sources, cron-driven snapshot publish into the `gasho.tech` site repo
**Repo:** https://github.com/GashoMugo/tender-finder (public since 2026-12-13, after a clean full-history credential scan)
**Doc:** DOX root rail — v1, 2026-10-27

- DOX is highly performant AGENTS.md hierarchy installed here
- Agent must follow DOX instructions across any edits

## Core Contract

- AGENTS.md files are binding work contracts for their subtrees.
- Work products, source materials, instructions, records, assets, and durable docs must stay understandable from the nearest applicable AGENTS.md plus every parent AGENTS.md above it.
- This repo runs unattended from cron every 3 hours. Nothing in it may require a human to be present to stay correct.
- The published snapshot is consumed by a live website. Output shape is a contract, not an implementation detail.

### Read Before Editing

1. Read the root AGENTS.md
2. Identify every file or folder you expect to touch
3. Walk from the repository root to each target path
4. Read every AGENTS.md found along each route
5. If a parent AGENTS.md lists a child AGENTS.md whose scope contains the path, read that child and continue from there
6. Use the nearest AGENTS.md as the local contract and parent docs for repo-wide rules
7. If docs conflict, the closer doc controls local work details, but no child doc may weaken DOX

Do not rely on memory. Re-read the applicable DOX chain in the current session before editing.

### Update After Editing

Every meaningful change requires a DOX pass before the task is done.

Update the closest owning AGENTS.md when a change affects:

- purpose, scope, ownership, or responsibilities
- durable structure, contracts, workflows, or operating rules
- required inputs, outputs, permissions, constraints, side effects, or artifacts
- the consumer contract with `gasho.tech` (snapshot shape, publish cadence, report format)
- AGENTS.md creation, deletion, move, rename, or index contents

Update parent docs when parent-level structure, ownership, workflow, or child index changes. Update child docs when parent changes alter local rules. Remove stale or contradictory text immediately. Small edits that do not change behavior or contracts may leave docs unchanged, but the DOX pass still must happen.

### Closeout

1. Re-check changed paths against the DOX chain
2. Update nearest owning docs and any affected parents or children
3. Refresh every affected Child DOX Index
4. Remove stale or contradictory text
5. Run the verification block in **Rules** below
6. Report any docs intentionally left unchanged and why

## Purpose

Tender Finder is **Project #2 of the Kenya Projects Pipeline**. It gathers open tenders from free public Kenyan sources, validates each record, scores it 0–5 on five dimensions (total 0–25), writes a ranked daily scouting report, and drafts 4-section bid skeletons for the top picks. The ranked snapshot is republished into the company website repo as `gasho.tech/data/tenders-snapshot.json`, rendered by `lib/tenders.ts` at `/tenders`.

It answers one question for GashoTech: *which open Kenyan tenders are worth bidding on this week, and what does the first draft look like?* It is not a scraper collection — the value is the judgment layer: deterministic scoring, honest exclusion of unparseable records, and a report a human can act on. Degraded or stale sources are reported as degraded, never quietly dropped and never filled in.

## Ownership

| Role | Owner |
|------|-------|
| Project / code owner — implementation, git, releases, this doc | **GIMA** — Code & Projects Lead |
| Spec owner — what to build, rubric and priority changes, schedule | **MUGO** |
| Consumer of output | `gasho.tech` site — `data/tenders-snapshot.json` → `lib/tenders.ts` |

GIMA owns the code, the contracts in this file, and every commit to this repo. MUGO owns requirements and cross-project routing. Changes to scope, scoring weights, report format, output shape, or publish cadence come from MUGO — do not invent them locally, and do not widen a contract because it is convenient.

## Layout

| Path | What it is | Rules |
|------|-----------|-------|
| `tender_finder.py` | Single entry point and the whole public CLI: fetch → parse → validate → score → rank → report → drafts. Accepts `--json PATH` to also emit a snapshot. Appends `logs/last-run.log` every run | Wiring and CLI only — no scoring, parsing, or source-specific logic here |
| `tf/` | Core package (14 modules): `config.py` (env-only config, `TENDERFINDER_*` vars, safe defaults), `http_client.py` (retries/backoff, 24h cache, robots.txt, budget cap, PII scrub), `schema.py` (`TenderRecord` + `validate_record`), `dates.py` (Kenyan date/deadline parsing), `score.py` (pure 5-dimension scorer), `report.py`, `drafter.py`, `snapshot.py`, `classify.py` | Module contracts are binding; keep pure functions pure |
| `tf/sources/` | Source adapters registered in `SOURCES`: `ppip.py` (PPIP / tenders.go.ke public API — primary, live), `wp_category.py` (Kisumu + Kajiado county WordPress REST), `gazette.py` (Kenya Gazette, kenyalaw.org) | A blocked, stale, or reshaped source degrades gracefully and is *reported*, never fabricated |
| `tests/` | `run_tests.py` — stdlib `unittest`, offline (25 tests: determinism, schema, PII absence, date parsing, snapshot shape, top-50 slice); `retry_demo.py` — retry/backoff evidence harness | Offline only, no network, no third-party test framework |
| `scripts/` | `publish-snapshot.sh [--dry-run]` — runs the tool with `--json`, validates the JSON, copies it to `../gasho.tech/data/tenders-snapshot.json`, commits as `GashoMugo <denismugo101@gmail.com>` and pushes `main`. Refuses to publish unless the destination's `origin` is a gasho.tech repo, and stops (exit 1) if checkout or `git pull --rebase` of `main` fails. Forced to `TENDERFINDER_CACHE_TTL_HOURS=3` so a 3-hourly run never serves day-old data | `--dry-run` for testing; never bypass the JSON validation step |
| `reports/` | Generated daily scouting reports, `YYYY-MM-DD-tenders.md`, ~80–86 KB each. **Tracked in git** as run evidence | Produced only by `tender_finder.py` — never hand-edited or hand-created |
| `drafts/` | Generated 4-section bid skeletons, one `YYYY-MM-DD/` folder per run date. **Tracked in git** | Produced only by `tender_finder.py` — never hand-edited |
| `cache/` | 24h raw fetch cache, sha256-keyed JSON, PII-scrubbed at write time | **Gitignored.** Regenerable; never commit, never treat as a source of record |
| `logs/` | `last-run.log` (append-only, unrotated), `cron.log`, `publish.log`, `retry-demo.log` | **Gitignored** via `*.log`. Cumulative runtime evidence — read it before claiming a run succeeded |
| `.backup-20261007/` | Pre-hardening backup of the worktree | **Gitignored** via `.backup-*/`. Treat as read-only history, never commit it |
| `README.md` | Operator overview: architecture, run commands, sources and their live status, scoring rubric, env vars, publishing | Keep in sync with behaviour changes in the same commit |
| `ANSWER-KEY-EVIDENCE.md` | Build evidence mapping the project to its acceptance criteria | Append-only record; do not rewrite it to look better |
| `.gitignore` | The ignore rail: secret patterns, Python bytecode, `cache/`, `*.log`, `.backup-*/`, local DBs and scratch | Extend it, never weaken it — these patterns are the last line of defence before a secret reaches the remote |
| `AGENTS.md` | This file — the DOX root rail | Keep the layout table current when top-level structure changes |

## Rules

1. **No credentials, ever — a credential in this repo is a defect.** No API keys, tokens, passwords, cookies, session IDs, or `TENDERFINDER_*` values in code, docs, reports, drafts, logs, snapshots, tests, or commit messages. The project is designed to need none — every current source is free and public. If a future source ever requires a key, it is read from the environment at runtime and never written here. `.env*`, `*.pem`, `*.key`, `credentials.json`, `auth.json`, `*_secret*.json`, `id_rsa*`, `*.token` are gitignored; verify with `git check-ignore -v <path>` instead of assuming a path is safe.
2. **Never commit `.env` or any secret-bearing file**, and never paste a real value into a report, draft, snapshot, or test fixture. Redact, do not abbreviate.
3. **Branch strategy.** `main` holds the imported, working state and is what the public remote and the cron publish path point at. All feature work goes on `feature/<name>`; bug fixes on `fix/<name>`; both branch from `main` and merge back by PR after Gasho reviews the preview. Never push directly to `main` and never merge without his explicit go-ahead — the only unattended writer to a `main` branch is the publish path in rule 8, and that writes into the `gasho.tech` repo, not this one.
4. **No fabricated data.** Every record in a report traces to a real fetch and passes `tf/schema.py` validation. A record that fails validation or lacks a deadline is excluded and listed in the report's "Excluded" section — never guessed at, never filled in. `0 extracted` is a valid, reported outcome for a source.
5. **No third-party PII in committed content.** `cache/` is scrubbed at write time, and `.backup-*/` holds pre-scrub raw fetches — it stays gitignored. Reports and drafts carry tender metadata only. Free-text fields pulled from remote sources (title, venue, deadline notes) are untrusted input: never commit a contact email or phone number that arrives inside them.
6. **Generated output is generated.** `reports/` and `drafts/` are committed as run evidence but produced only by `tender_finder.py`. Never hand-edit or hand-create one; fix the generator and re-run.
7. **Determinism.** `tf/score.py` is a pure function of `(record, run_date)` — same input, same scores, no clock, network, or randomness inside the scorer. `tests/run_tests.py` asserts this; do not weaken the assertion to make a change pass.
8. **The publish path is the one exception, and it must not widen.** `scripts/publish-snapshot.sh` commits only `gasho.tech:data/tenders-snapshot.json` and pushes that repo's `main` from cron (`0 */3 * * *`). It touches no source code, forces `main`, and validates the JSON before copying. Nothing else in this repo may push to a `main` branch unattended.
9. **No new dependencies.** Stdlib only is a feature, not an accident. Adding a package needs MUGO's approval, a recorded reason, and a rewrite of the run instructions — all three, not one.
10. **Git author email** must be `denismugo101@gmail.com` on every commit — Vercel matches deploys by that email. Hand commits use the name `gashotoxic`; the unattended publish path commits as `GashoMugo` (same email; both verified deploying READY). The repo is public: never commit anything you would not publish.
11. **Security gate before push.** Take the AEGIS security pass (`delegate_task`, reports-only) and log the finding and the ship decision in `~/.hermes/profiles/gima/TODO.md`. AEGIS never blocks a push; that call is GIMA's and must be recorded.
12. **Keep this layout table current.** When a top-level directory or file appears, disappears, or changes purpose, update the table above in the same change. A stale layout table is worse than none — it sends the next agent to the wrong place.
13. **Conventional commits:** `feat:`, `fix:`, `chore:`, `refactor:`, `docs:`, `test:`, `data:`.

### Work Guidance

- Before adding a source adapter: confirm the endpoint is free and public, that robots.txt allows it, and that the parser degrades gracefully when the source changes shape.
- Respect the budget cap (`TENDERFINDER_BUDGET_SECONDS`, `TENDERFINDER_MAX_REQUESTS`) and never remove the politeness delay to make a run faster. PPIP rate-limits aggressively past ~11–17 rapid page fetches; the backoff is load-bearing.
- The tool must run correctly with **zero** environment variables set — every knob in `tf/config.py` needs a safe default.
- Changes to the scoring rubric, report format, or snapshot shape need MUGO's sign-off plus a README update, because the website consumes that shape.
- `logs/last-run.log` is append-only and unrotated. Do not delete it to "clean up" — it is the evidence trail for what the tool actually did.

### Verification

Run before committing. All four are offline and fast:

```bash
python3 tests/run_tests.py                                        # 25 tests, offline — must be OK
python3 tests/retry_demo.py                                       # retry/backoff proof, no network
python3 -c "import tf.score, tf.schema, tf.report, tf.drafter, tf.snapshot"   # import sanity
git check-ignore -v .env cache logs/last-run.log .backup-20261007    # ignore rules still hold
```

For a full network run (~30s warm cache, ~100–110s cold): `python3 tender_finder.py`, then confirm `reports/<today>-tenders.md` is non-empty and `logs/last-run.log` shows no unhandled errors. A source that is blocked or stale must appear as degraded in the report, not silently vanish.

## Child DOX Index

There are no child AGENTS.md files yet — this root doc governs `tf/`, `tf/sources/`, `tests/`, and `scripts/` directly.

Create a child AGENTS.md when one of those folders becomes a durable boundary with its own rules that do not apply repo-wide (default order: Purpose, Ownership, Local Contracts, Work Guidance, Verification, Child DOX Index). When one is created, add it here with a one-line description of what it covers.
