"""Tender record schema + validation. No PII fields exist in this schema by
design: personal names, ID numbers, and personal phones from sources are
dropped at parse time and can never reach an output."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?$")
URL_RE = re.compile(r"^https?://\S+$")


@dataclass
class TenderRecord:
    uid: str                     # "<source>:<native id>"
    source: str                  # source key, e.g. "ppip"
    source_url: str              # canonical, publicly reachable URL for this record
    title: str
    buyer: str
    deadline: str | None         # "YYYY-MM-DD HH:MM" (source timezone, EAT) or None
    published_at: str | None     # "YYYY-MM-DD" or None
    category: str | None
    method: str | None
    ref: str | None
    venue: str | None
    description: str
    doc_urls: list[str] = field(default_factory=list)
    signals: dict = field(default_factory=dict)  # non-PII scoring signals
    deadline_note: str = ""      # e.g. "time not stated in notice" / "parsed from notice text"


@dataclass
class Scored:
    record: TenderRecord
    scores: dict                 # capability_fit, deadline_feasibility, buyer_credibility,
                                 # value_range, competition, total
    notes: list[str]


def validate_record(rec: TenderRecord) -> list[str]:
    """Return a list of problems; empty list = valid."""
    problems = []
    if not rec.uid or ":" not in rec.uid:
        problems.append(f"{rec.uid}: uid must be '<source>:<id>'")
    if not rec.source:
        problems.append(f"{rec.uid}: missing source")
    if not rec.source_url or not URL_RE.match(rec.source_url):
        problems.append(f"{rec.uid}: bad source_url {rec.source_url!r}")
    if not rec.title or len(rec.title.strip()) < 4:
        problems.append(f"{rec.uid}: missing/short title")
    if not rec.buyer or len(rec.buyer.strip()) < 3:
        problems.append(f"{rec.uid}: missing buyer")
    if rec.deadline is not None and not DATE_RE.match(rec.deadline):
        problems.append(f"{rec.uid}: bad deadline format {rec.deadline!r}")
    if rec.published_at is not None and not re.match(r"^\d{4}-\d{2}-\d{2}$", rec.published_at):
        problems.append(f"{rec.uid}: bad published_at {rec.published_at!r}")
    for u in rec.doc_urls:
        if not URL_RE.match(u):
            problems.append(f"{rec.uid}: bad doc url {u!r}")
    if rec.deadline and rec.published_at and rec.deadline[:10] < rec.published_at:
        problems.append(f"{rec.uid}: deadline before publication")
    return problems
