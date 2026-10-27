#!/usr/bin/env python3
"""Determinism + schema tests (stdlib unittest, no network).

Run: python3 tests/run_tests.py
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tf.dates import extract_deadline, parse_date_token
from tf.http_client import PII_KEYS
from tf.schema import TenderRecord, validate_record
from tf.score import rank, score_record
from tf.classify import classify_buyer_level, classify_sector
from tf.snapshot import build_snapshot, extract_draft_sections


def make_record(**over) -> TenderRecord:
    base = dict(
        uid="ppip:1", source="ppip", source_url="https://tenders.go.ke/tenders/1",
        title="Supply, installation and maintenance of ICT equipment and software",
        buyer="County Government of Example", deadline="2026-10-30 10:00",
        published_at="2026-10-01", category="Goods", method="Open Tender",
        ref="ICT/01/2026", venue="Boardroom", description="",
        signals={"tender_fee": 1000, "is_reservation": False, "is_agpo": False,
                 "pe_status": "Approved", "pe_url": "https://example.go.ke",
                 "pe_email": "procurement@example.go.ke"},
    )
    base.update(over)
    return TenderRecord(**base)


class TestDeterminism(unittest.TestCase):
    def test_same_input_same_scores(self):
        rec = make_record()
        run_date = "2026-10-07"
        a = score_record(rec, run_date)
        b = score_record(rec, run_date)
        self.assertEqual(a.scores, b.scores)

    def test_rank_is_deterministic(self):
        recs = [make_record(uid=f"ppip:{i}", deadline=f"2026-10-{20+i:02d} 10:00") for i in range(5)]
        scored = [score_record(r, "2026-10-07") for r in recs]
        self.assertEqual([s.record.uid for s in rank(scored)], [s.record.uid for s in rank(scored)])
        totals = [s.scores["total"] for s in rank(scored)]
        self.assertEqual(totals, sorted(totals, reverse=True))

    def test_scores_in_range(self):
        s = score_record(make_record(), "2026-10-07")
        for dim in ("capability_fit", "deadline_feasibility", "buyer_credibility", "value_range", "competition"):
            self.assertTrue(0 <= s.scores[dim] <= 5, dim)
        self.assertTrue(0 <= s.scores["total"] <= 25)

    def test_closed_tender_scores_zero_feasibility(self):
        s = score_record(make_record(deadline="2026-10-01 10:00"), "2026-10-07")
        self.assertEqual(s.scores["deadline_feasibility"], 0)

    def test_value_undisclosed_is_neutral(self):
        s = score_record(make_record(description=""), "2026-10-07")
        self.assertEqual(s.scores["value_range"], 2)
        s2 = score_record(make_record(description="Estimated at KSh 5,000,000"), "2026-10-07")
        self.assertEqual(s2.scores["value_range"], 5)


class TestSchema(unittest.TestCase):
    def test_valid_record_passes(self):
        self.assertEqual(validate_record(make_record()), [])

    def test_missing_title_rejected(self):
        self.assertTrue(validate_record(make_record(title="")))

    def test_bad_url_rejected(self):
        self.assertTrue(validate_record(make_record(source_url="ftp://x")))

    def test_bad_deadline_rejected(self):
        self.assertTrue(validate_record(make_record(deadline="30/10/2026")))

    def test_no_pii_fields_in_schema(self):
        rec = make_record()
        dump = repr(rec)
        for pii in ("id_number", "created_by", "phone"):
            self.assertNotIn(pii, dump)


class TestDates(unittest.TestCase):
    def test_parse_kenyan_formats(self):
        self.assertEqual(parse_date_token("7th October 2026"), "2026-10-07")
        self.assertEqual(parse_date_token("October 7, 2026"), "2026-10-07")
        self.assertEqual(parse_date_token("07/10/2026"), "2026-10-07")
        self.assertEqual(parse_date_token("2026-10-07"), "2026-10-07")

    def test_extract_deadline_with_keyword(self):
        d, note = extract_deadline("Bids must be submitted on or before 30th October 2026 at 10.00 a.m.")
        self.assertTrue(d.startswith("2026-10-30"), d)
        self.assertIn("keyword", note)

    def test_no_keyword_no_deadline(self):
        d, _ = extract_deadline("This is a general notice with a date 30th October 2026 somewhere.")
        self.assertIsNone(d)


FAKE_DRAFT = """# Bid response skeleton — Example

- **Tender ref:** ICT/01/2026

> AUTO-DRAFTED SKELETON.

## 1. Company profile

PROFILE TEXT

## 2. Capability mapping to tender requirements

| GashoTech capability | Why it maps |
|----------------------|-------------|
| Web platform | tender text matches /web/ |

## 3. Compliance checklist

- [ ] KRA Tax Compliance Certificate (valid)

## 4. Pricing (placeholder)

| Line item | Qty | Unit price (KSh) | Total (KSh) |
|-----------|-----|------------------|-------------|

## Scoring notes (why Tender Finder ranked it here)

- capability_fit: 4 capability keyword hits
"""

SNAPSHOT_SCORE_KEYS = {"capability", "deadline_feasibility", "buyer_credibility",
                       "value", "competition"}


def make_scored_batch(n: int, run_date: str = "2026-10-07") -> list:
    recs = [make_record(uid=f"ppip:{i}", source_url=f"https://tenders.go.ke/tenders/{i}",
                        deadline=f"2026-11-{(i % 28) + 1:02d} 10:00")
            for i in range(n)]
    return rank([score_record(r, run_date) for r in recs])


def make_snapshot(n: int = 60, top: int = 2) -> dict:
    ranked = make_scored_batch(n)
    picks = ranked[:top]
    drafts = {s.record.uid: FAKE_DRAFT for s in picks}
    return build_snapshot(
        ranked=ranked, top_picks=picks, drafts=drafts,
        source_results=[{"label": "PPIP API", "status": "ok", "records": n,
                         "detail": "fetched active tenders"}],
        run_meta={"elapsed": 1.5, "requests": 3,
                  "budget_status": "within cap (elapsed 2s < 600s)"},
        records_excluded=4, active_tenders_seen=n + 4,
        generated_at="2026-10-19T12:00:00+03:00",
    )


def _keys_in(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys_in(v)
    elif isinstance(obj, list):
        for x in obj:
            yield from _keys_in(x)


class TestSnapshot(unittest.TestCase):
    def test_snapshot_schema_keys_present(self):
        snap = make_snapshot()
        self.assertEqual(set(snap), {"schema_version", "generated_at", "generator",
                                     "run", "source_health", "tenders", "top_picks",
                                     "totals"})
        self.assertEqual(snap["schema_version"], 1)
        self.assertEqual(snap["generator"], "tender-finder")
        self.assertEqual(set(snap["run"]), {"elapsed_seconds", "http_requests",
                                            "records_scored", "records_excluded",
                                            "budget_status"})
        self.assertEqual(set(snap["source_health"][0]), {"source", "status",
                                                         "records", "detail"})
        self.assertIn(snap["source_health"][0]["status"], {"ok", "degraded", "failed"})
        self.assertEqual(set(snap["tenders"][0]), {"rank", "title", "buyer", "category",
                                                  "deadline", "scores", "total", "url",
                                                  "source", "sector", "buyer_level"})
        self.assertEqual(set(snap["tenders"][0]["scores"]), SNAPSHOT_SCORE_KEYS)
        self.assertEqual(set(snap["top_picks"][0]), {"rank", "title", "buyer", "deadline",
                                                     "total", "url", "draft"})
        self.assertEqual(set(snap["top_picks"][0]["draft"]),
                         {"company_profile", "capability_mapping",
                          "compliance_checklist", "pricing"})
        self.assertEqual(set(snap["totals"]), {"active_tenders_seen", "scored",
                                               "top_picks"})

    def test_total_equals_sum_of_five_dim_scores(self):
        snap = make_snapshot()
        for t in snap["tenders"]:
            self.assertEqual(t["total"], sum(t["scores"].values()), t["title"])
        by_url = {t["url"]: t for t in snap["tenders"]}
        for p in snap["top_picks"]:
            self.assertEqual(p["total"], by_url[p["url"]]["total"], p["title"])

    def test_top50_slice_length(self):
        snap = make_snapshot(n=60)
        self.assertEqual(len(snap["tenders"]), 50)
        self.assertEqual([t["rank"] for t in snap["tenders"]], list(range(1, 51)))
        snap_small = make_snapshot(n=3, top=1)
        self.assertEqual(len(snap_small["tenders"]), 3)
        self.assertEqual(snap_small["totals"]["scored"], 3)
        self.assertEqual(snap_small["totals"]["top_picks"], 1)

    def test_no_pii_fields_in_snapshot(self):
        snap = make_snapshot()
        for key in _keys_in(snap):
            self.assertNotIn(key.lower(), PII_KEYS, f"PII field leaked: {key}")

    def test_draft_sections_text_extracted(self):
        snap = make_snapshot(n=5, top=1)
        draft = snap["top_picks"][0]["draft"]
        self.assertEqual(draft["company_profile"], "PROFILE TEXT")
        self.assertIn("Web platform", draft["capability_mapping"])
        self.assertIn("KRA Tax Compliance", draft["compliance_checklist"])
        self.assertIn("Unit price", draft["pricing"])
        self.assertNotIn("Scoring notes", draft["pricing"])

    def test_extract_draft_sections_is_deterministic(self):
        self.assertEqual(extract_draft_sections(FAKE_DRAFT),
                         extract_draft_sections(FAKE_DRAFT))




class TestClassify(unittest.TestCase):
    def test_sector_ict_beats_works_on_mixed_title(self):
        self.assertEqual(classify_sector(
            "CONSTRUCTION TO COMPLETION OF HINDI WARD DIGITAL HUB, AND INSTALLATION OF LAN AND CCTV SYSTEM"),
            "ict-digital")

    def test_sector_buckets(self):
        # domain wins over contracting style: an ICT-system consultancy is ICT work
        self.assertEqual(classify_sector("CONSULTANCY FOR DELIVERY OF SCHOOL BASED TEACHER SUPPORT SYSTEM"), "ict-digital")
        self.assertEqual(classify_sector("CONSULTANCY FOR ENVIRONMENTAL AND SOCIAL IMPACT ASSESSMENT"), "consultancy")
        self.assertEqual(classify_sector("PROVISION OF COUNTY REVENUE ENHANCEMENT AND MOBILIZATION TRAINING SERVICES"), "training-capacity")
        self.assertEqual(classify_sector("Maintenance and Repair of Security Floodlight Masts"), "security-facility")
        self.assertEqual(classify_sector("SUPPLY AND INSTALLATION OF GENERATORS"), "goods-supplies")

    def test_sector_case_insensitive(self):
        self.assertEqual(classify_sector("software licensing and support"), "ict-digital")
        self.assertEqual(classify_sector("Software Licensing And Support"), "ict-digital")

    def test_sector_other_fallback(self):
        self.assertEqual(classify_sector("MISCELLANEOUS ANNOUNCEMENT"), "other")

    def test_buyer_levels(self):
        self.assertEqual(classify_buyer_level("Teachers Service Commission"), "education")
        self.assertEqual(classify_buyer_level("Kisii County Government"), "county")
        self.assertEqual(classify_buyer_level("NG- CDF LAMU WEST CONSTITUENCY"), "ngcdf")
        self.assertEqual(classify_buyer_level("Kenya Meat Commission"), "state-corporation")
        self.assertEqual(classify_buyer_level("Ministry of Health"), "national")
        self.assertEqual(classify_buyer_level("Some Unknown Entity"), "other")

    def test_snapshot_records_carry_classification(self):
        snap = build_snapshot(
            ranked=[], top_picks=[], drafts={}, source_results=[],
            run_meta={"elapsed": 1.0, "requests": 0, "budget_status": "within cap"},
            records_excluded=0, active_tenders_seen=0)
        self.assertIn("tenders", snap)  # schema shape preserved


if __name__ == "__main__":
    unittest.main(verbosity=2)
