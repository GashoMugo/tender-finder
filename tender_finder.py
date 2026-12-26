#!/usr/bin/env python3
"""TENDER FINDER — one command: fetch -> parse -> score -> report -> bid drafts.

    python3 tender_finder.py

Outputs:
    reports/YYYY-MM-DD-tenders.md   ranked scouting report
    drafts/YYYY-MM-DD/*.md          bid skeletons for top picks
    logs/last-run.log               every request/retry/cache-hit (evidence)
    cache/                          raw fetches, 24h TTL

Usage:
    python3 tender_finder.py [--json PATH]
    --json PATH   also write the machine-readable snapshot (tf/snapshot.py)
                  to PATH — top 50 ranked tenders + top picks with their 4
                  draft sections text-extracted from the generated drafts,
                  run meta and source health.

Tier 1: retries w/ backoff, 24h cache, per-run budget cap, schema-validated
records, env-only config, no PII, README. Real sources only; blocked/stale
sources degrade gracefully and are reported — never fabricated.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tf.config import load_config
from tf.drafter import write_draft
from tf.http_client import BudgetExceeded, HttpClient
from tf.report import write_report
from tf.safety import clean_field, sanitize_record
from tf.schema import Scored, validate_record
from tf.score import rank, score_record
from tf.sources import SOURCES

ROOT = os.path.dirname(os.path.abspath(__file__))


def setup_logging(log_dir: str) -> logging.Logger:
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger("tenderfinder")
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s")
    fh = logging.FileHandler(os.path.join(log_dir, "last-run.log"), mode="a", encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    sh.setLevel(logging.WARNING)
    logger.handlers.clear()
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="tender_finder", description=__doc__)
    p.add_argument("--json", metavar="PATH", default=None,
                   help="write the machine-readable snapshot JSON to PATH")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    t0 = time.monotonic()
    cfg = load_config(ROOT)
    log = setup_logging(cfg.dirs["logs"])
    run_date = datetime.now().strftime("%Y-%m-%d")
    log.warning("Tender Finder run %s — budget %ss/%s requests", run_date,
                cfg.budget_seconds, cfg.max_requests)

    for d in (cfg.dirs["cache"], cfg.dirs["reports"], cfg.dirs["drafts"]):
        os.makedirs(d, exist_ok=True)

    client = HttpClient(cfg, cfg.dirs["cache"])

    # ---- fetch ----------------------------------------------------------
    all_records = []
    excluded: list[tuple[str, str]] = []
    source_results: list[dict] = []
    judgment_calls = [
        "PPIP API payloads embed personal user objects (names, ID numbers, personal phones/emails); "
        "these are stripped at parse time per the no-PII rule. Organisation-level buyer contact "
        "(entity name, office email, website) is kept because bid responses need it.",
        "Kenya Gazette tender notices live inside PDF issues; the gazette adapter monitors and links "
        "the latest real issues but extracts records only when both a notice and a deadline parse out "
        "of the HTML. It reports '0 extracted' honestly rather than guessing.",
        "County portals (Kisumu, Kajiado) publish via WordPress but their tender categories are stale; "
        "posts older than the stale cutoff are listed as excluded, not silently dropped.",
        "Value-range score is 2 (neutral) when the source discloses no tender value — values are never "
        "estimated from vibes to pad scores.",
        "Deadline times not stated in a notice are set to end-of-day (23:59) and flagged in the "
        "record's deadline note.",
        "Top-pick bar: capability fit >= 3, deadline feasibility >= 2 (still open), top N by total. "
        "Below the bar -> no draft, reported as such.",
    ]

    budget_status = "within cap"
    for key, label, fetch_fn in SOURCES:
        try:
            result = fetch_fn(client, cfg)
        except BudgetExceeded as exc:
            budget_status = f"STOPPED: {exc}"
            source_results.append({"label": label, "status": "budget-cut", "records": 0, "detail": str(exc)})
            log.warning("budget hit during %s: %s", key, exc)
            continue
        except Exception as exc:  # a dead source must never kill the run
            source_results.append({"label": label, "status": "failed", "records": 0,
                                   "detail": f"{exc.__class__.__name__}: {exc}"})
            log.warning("source %s failed: %s", key, exc)
            continue
        recs = result["records"]
        all_records.extend(recs)
        excluded.extend(result.get("excluded", []))
        detail_parts = result["notes"][:]
        for m in result.get("monitored", [])[:3]:
            detail_parts.append(f"monitored: {m[0]}")
        source_results.append({
            "label": label,
            "status": result["status"],
            "records": len(recs),
            "detail": clean_field(" · ".join(detail_parts), 400),
        })
        log.info("source %s -> %s (%d records)", key, result["status"], len(recs))

    # ---- validate + score ----------------------------------------------
    valid: list[Scored] = []
    # entries the adapters excluded carry raw source text into the report
    excluded = [(clean_field(what, 500), why) for what, why in excluded]
    for rec in all_records:
        try:
            as_sent = dataclasses.replace(rec)  # scoring reads the source's own words
            reason = sanitize_record(rec, cfg)
            if reason:
                excluded.append((rec.uid, reason))
                log.warning("dropped record %s: %s", rec.uid, reason)
                continue
            problems = validate_record(rec)
            if problems:
                excluded.append((f"{rec.uid} ({rec.source_url})", "schema invalid: " + "; ".join(problems)))
                log.warning("dropped invalid record %s: %s", rec.uid, problems)
                continue
            if not rec.deadline:
                excluded.append((f"{rec.title} ({rec.source_url})", "no deadline — cannot rank"))
                continue
            scored = score_record(as_sent, run_date)
            scored.record = rec  # everything shown comes from the cleaned record
            valid.append(scored)
        except Exception as exc:  # noqa: BLE001 — one bad record must not abort the run
            excluded.append((rec.uid, f"unreadable record: {exc.__class__.__name__}"))
            log.warning("skipped record %s: %s", rec.uid, exc)

    ranked = rank(valid)

    # ---- top picks + drafts ---------------------------------------------
    top_picks = [s for s in ranked if s.scores["capability_fit"] >= 3 and s.scores["deadline_feasibility"] >= 2]
    top_picks = top_picks[: cfg.top_picks]
    draft_paths: dict[str, str] = {}
    for i, s in enumerate(top_picks, 1):
        slug = re.sub(r"[^a-z0-9]+", "-", s.record.title.lower()).strip("-")[:60]
        path = os.path.join(cfg.dirs["drafts"], run_date, f"{i:02d}-{slug}.md")
        try:
            write_draft(path, s.record, s.notes)
        except Exception as exc:  # noqa: BLE001 — one bad record must not abort the run
            log.warning("draft failed for %s (%s): %s", s.record.uid, path, exc)
            continue
        draft_paths[s.record.uid] = os.path.relpath(path, ROOT)
        log.info("draft written: %s", path)

    # ---- report ----------------------------------------------------------
    elapsed = time.monotonic() - t0
    run_meta = {
        "elapsed": elapsed,
        "budget_seconds": cfg.budget_seconds,
        "requests": client.budget.requests,
        "max_requests": cfg.max_requests,
        "cache_hits": client.budget.cache_hits,
        "budget_status": budget_status if budget_status != "within cap"
        else f"within cap (elapsed {elapsed:.0f}s < {cfg.budget_seconds}s)",
    }
    report_path = os.path.join(cfg.dirs["reports"], f"{run_date}-tenders.md")
    write_report(
        report_path,
        run_date=run_date,
        ranked=ranked,
        top_picks=top_picks,
        draft_paths=draft_paths,
        source_results=source_results,
        excluded=excluded,
        run_meta=run_meta,
        judgment_calls=judgment_calls,
    )

    # ---- snapshot (machine-readable, --json PATH) -----------------------
    if args.json:
        from tf.snapshot import build_snapshot, write_snapshot
        draft_texts: dict[str, str] = {}
        for uid, rel in draft_paths.items():
            try:
                with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                    draft_texts[uid] = f.read()
            except OSError:
                draft_texts[uid] = ""
        snapshot = build_snapshot(
            ranked=ranked,
            top_picks=top_picks,
            drafts=draft_texts,
            source_results=source_results,
            run_meta=run_meta,
            records_excluded=len(excluded),
            active_tenders_seen=len(all_records),
        )
        write_snapshot(args.json, snapshot)

    print(f"\nTENDER FINDER — run complete ({elapsed:.1f}s, "
          f"{client.budget.requests} requests, {client.budget.cache_hits} cache hits)")
    print(f"  report : {report_path}")
    print(f"  ranked : {len(ranked)} tenders · top picks: {len(top_picks)} · excluded: {len(excluded)}")
    for uid, p in draft_paths.items():
        print(f"  draft  : {p}")
    if args.json:
        print(f"  snapshot: {args.json}")
    print(f"  log    : {os.path.join(cfg.dirs['logs'], 'last-run.log')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
