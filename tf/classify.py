"""Deterministic keyword classification for the snapshot: sector + buyer_level.

Pure functions, no I/O. Matching is case-insensitive with WORD BOUNDARIES
(`\\blan\\b` must never match "miscellaneous"). A keyword ending in '*' is a
stem: it matches from a word start onwards (`school*` matches "schools").

Bucket semantics: sector = the DOMAIN of the work, not the contracting style.
An ICT-flavoured consultancy ("CONSULTANCY FOR ... TEACHER SUPPORT SYSTEM")
lands in ict-digital on purpose — the page's audience filters by "work in my
field", and an ICT buyer wants all ICT-domain tenders in one bucket regardless
of whether the engagement is a consultancy, supply or works contract. Pure
non-ICT consultancies (ESIA, audits) land in consultancy.

Enums (exact strings — the gashotech.com/tenders filter UI depends on them):
  sector:       ict-digital | consultancy | works-infrastructure |
                goods-supplies | security-facility | training-capacity | other
  buyer_level:  national | county | ngcdf | state-corporation | education | other

These labels are display/routing aids — they never affect scoring, ranking or
the report. An unclassifiable item lands in 'other' honestly.
"""
from __future__ import annotations

import re

SECTORS = ("ict-digital", "consultancy", "works-infrastructure",
           "goods-supplies", "security-facility", "training-capacity", "other")

BUYER_LEVELS = ("national", "county", "ngcdf", "state-corporation",
                "education", "other")

# Order matters: first matching rule wins.
_SECTOR_RULES = (
    ("ict-digital", ("software", "ict", "it", "digital", "lan", "cctv", "system",
                     "internet", "network", "data", "artificial intelligence",
                     "ai", "computer*", "website", "web", "erp", "scanner*",
                     "e-govern*", "online", "technolog*")),
    ("consultancy", ("consultancy", "consulting", "consultant*", "advisory",
                     "expression of interest", "feasibility study", "study",
                     "assessment", "review of")),
    ("training-capacity", ("training", "retooling", "capacity building",
                           "capacity-building", "workshop*", "capacity enhancement")),
    ("works-infrastructure", ("construction", "completion of", "civil", "road",
                              "building", "drilling", "borehole", "electrification",
                              "plumbing", "renovation")),
    ("security-facility", ("security services", "security guards", "guarding",
                           "floodlight", "flood light", "cleaning", "facility",
                           "fumigation", "landscaping")),
    ("goods-supplies", ("supply", "supplies", "provision of goods", "purchase of",
                        "delivery of", "hire of")),
)

_BUYER_RULES = (
    ("education", ("teacher*", "tsc", "school*", "polytechnic*", "universit*",
                   "college*", "education*", "academic*", "institute of")),
    ("county", ("county", "counties")),
    ("ngcdf", ("ng-cdf", "ngcdf", "cdf", "constituen*")),
    ("state-corporation", ("commission*", "authorit*", "board*", "corporat*",
                           "parastatal", "company limited", "sacco*", "hospital*")),
    ("national", ("ministr*", "state department", "national", "kenya government",
                  "public service")),
)


def _has(text: str, kw: str) -> bool:
    """Word-boundary match; trailing '*' = stem match from a word start."""
    if kw.endswith("*"):
        return re.search(r"\b" + re.escape(kw[:-1]), text) is not None
    return re.search(r"\b" + re.escape(kw) + r"\b", text) is not None


def classify_sector(title: str) -> str:
    """Classify a tender TITLE into a sector bucket (case-insensitive)."""
    t = title.lower()
    for sector, keywords in _SECTOR_RULES:
        if any(_has(t, k) for k in keywords):
            return sector
    return "other"


def classify_buyer_level(buyer: str) -> str:
    """Classify a BUYER name into a procuring-entity level (case-insensitive)."""
    b = buyer.lower()
    for level, keywords in _BUYER_RULES:
        if any(_has(b, k) for k in keywords):
            return level
    return "other"
