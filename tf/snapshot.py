"""Machine-readable snapshot writer: data/tenders-snapshot.json.

Emits the stable JSON contract consumed by the gasho.tech site:

    schema_version, generated_at (ISO8601 with offset), generator,
    run {elapsed_seconds, http_requests, records_scored, records_excluded,
         budget_status},
    source_health [{source, status(=ok|degraded|failed), records, detail}],
    tenders  = TOP 50 by rank  [{rank, title, buyer, category, deadline,
              scores{capability, deadline_feasibility, buyer_credibility,
              value, competition}, total, url, source}],
    top_picks = flagged picks [{rank, title, buyer, deadline, total, url,
              draft{company_profile, capability_mapping, compliance_checklist,
              pricing}}],
    totals {active_tenders_seen, scored, top_picks}

Draft sections are text-extracted from the generated markdown drafts (the same
files written to drafts/) — never re-generated separately, so the snapshot and
the draft files can never disagree. No secrets, no PII fields, deterministic
apart from generated_at/elapsed which are wall-clock by definition.

Snapshot score keys shorten the internal names (capability_fit -> capability,
value_range -> value); the internal scoring/report pipeline is untouched.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

from tf.classify import classify_buyer_level, classify_sector

# internal score key -> snapshot score key
SCORE_KEY_MAP = {
    "capability_fit": "capability",
    "deadline_feasibility": "deadline_feasibility",
    "buyer_credibility": "buyer_credibility",
    "value_range": "value",
    "competition": "competition",
}

TOP_TENDERS = 50

SECTION_KEYS = {"1": "company_profile", "2": "capability_mapping",
                "3": "compliance_checklist", "4": "pricing"}


def extract_draft_sections(md: str) -> dict:
    """Split a generated bid-draft markdown file into its 4 answer-key sections."""
    sections = {k: "" for k in ("company_profile", "capability_mapping",
                                "compliance_checklist", "pricing")}
    for part in re.split(r"(?m)^## ", md)[1:]:
        m = re.match(r"([1-4])\.", part)
        if not m:
            continue  # e.g. '## Scoring notes' — not part of the contract
        body = part.split("\n", 1)[1] if "\n" in part else ""
        sections[SECTION_KEYS[m.group(1)]] = body.strip()
    return sections


def _norm_status(status: str) -> str:
    """Map internal source status onto the contract enum ok|degraded|failed."""
    s = (status or "").lower()
    if s == "ok":
        return "ok"
    if s in ("failed", "budget-cut"):
        return "failed"
    return "degraded"


def build_snapshot(*, ranked, top_picks, drafts: dict, source_results: list,
                   run_meta: dict, records_excluded: int,
                   active_tenders_seen: int, generated_at: str | None = None) -> dict:
    """Pure assembly from a completed run — no fetching, no scoring."""
    now = generated_at or datetime.now().astimezone().isoformat(timespec="seconds")
    rank_of = {s.record.uid: i for i, s in enumerate(ranked, 1)}

    tenders = []
    for i, s in enumerate(ranked[:TOP_TENDERS], 1):
        r = s.record
        tenders.append({
            "rank": i,
            "title": r.title,
            "buyer": r.buyer,
            "category": r.category or "",
            "deadline": r.deadline or "",
            "scores": {out_k: int(s.scores[in_k]) for in_k, out_k in SCORE_KEY_MAP.items()},
            "total": int(s.scores["total"]),
            "url": r.source_url,
            "source": r.source,
            "sector": classify_sector(r.title),
            "buyer_level": classify_buyer_level(r.buyer),
        })

    picks = []
    for s in top_picks:
        r = s.record
        draft = extract_draft_sections(drafts.get(r.uid, ""))
        if not all(draft.values()):
            continue  # the draft failed: no pick is better than an empty one
        picks.append({
            "rank": rank_of.get(r.uid, 0),
            "title": r.title,
            "buyer": r.buyer,
            "deadline": r.deadline or "",
            "total": int(s.scores["total"]),
            "url": r.source_url,
            "draft": draft,
        })

    return {
        "schema_version": 1,
        "generated_at": now,
        "generator": "tender-finder",
        "run": {
            "elapsed_seconds": round(float(run_meta["elapsed"]), 1),
            "http_requests": int(run_meta["requests"]),
            "records_scored": len(ranked),
            "records_excluded": int(records_excluded),
            "budget_status": run_meta["budget_status"],
        },
        "source_health": [
            {
                "source": sr["label"],
                "status": _norm_status(sr["status"]),
                "records": int(sr["records"]),
                "detail": (sr.get("detail") or "").replace("\n", " ")[:400],
            }
            for sr in source_results
        ],
        "tenders": tenders,
        "top_picks": picks,
        "totals": {
            "active_tenders_seen": int(active_tenders_seen),
            "scored": len(ranked),
            "top_picks": len(picks),
        },
    }


def write_snapshot(path: str, snapshot: dict) -> str:
    """Write the snapshot as stable, pretty JSON (trailing newline)."""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path
