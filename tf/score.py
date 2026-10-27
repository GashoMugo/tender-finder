"""Deterministic scoring: 5 dimensions, 0-5 each, total 0-25.

scoring(record, run_date) is a pure function: same record + same run date
yields identical scores, always. No randomness, no wall-clock reads except the
explicit run_date parameter.

Rubric (documented in README too):

1. capability_fit — distinct GashoTech-capability keyword hits in title+description:
   4+ hits -> 5, 3 -> 4, 2 -> 3, 1 -> 2, 0 hits -> 1 if category suggests
   services/consultancy, else 0.
2. deadline_feasibility — days from run_date to deadline:
   >=21 -> 5, 14-20 -> 4, 7-13 -> 3, 3-6 -> 2, 1-2 -> 1, <=0 -> 0 (closed).
3. buyer_credibility — Approved/official status +2 (or +1 if only 'official'
   wording), buyer has website +1, buyer has contact email +1, buyer name looks
   like a public entity +1. Clamped 0-5.
4. value_range — if a KSh value is disclosed in text: band it
   (500k-2M -> 3, 2M-20M -> 5, 20M-100M -> 4, >100M -> 3, <500k -> 2);
   undisclosed -> 2 (neutral — never estimated from vibes).
5. competition (higher = better odds) — baseline by method:
   Direct/Low value -> 4, Alternative/Restricted -> 3, Open/unknown -> 2;
   reserved (AGPO/Youth/Women/PWD) -> -2 (GashoTech not in those groups);
   tender fee >= 1000 KSh -> +1 (deters casual bidders). Clamped 0-5.
"""
from __future__ import annotations

import re
from datetime import datetime

from .schema import Scored, TenderRecord

CAPABILITY_KEYWORDS = [
    r"\bict\b", r"\bit\b", r"\bsoftware\b", r"\bweb\b", r"\bwebsite\b",
    r"\bweb\s?site\b", r"\bapp(?:lication)?s?\b", r"\bsystems?\b", r"\bportal\b",
    r"\bdatabase\b", r"\bdata\b", r"\bnetworks?\b", r"\bcyber", r"\bsecurity\b",
    r"\bsurveillance\b", r"\bcctv\b", r"\bautomation\b", r"\bautomated\b",
    r"\bartificial intelligence\b", r"\bmachine learning\b", r"\bai\b",
    r"\bcloud\b", r"\berp\b", r"\bcustomi[sz]ation\b", r"\bmaintenance of (?:ict|computers?|systems?)\b",
    r"\bcomputers?\b", r"\bservers?\b", r"\bbroadband\b", r"\binternet\b",
    r"\blicen[cs]e\b", r"\bemail\b", r"\bdigital\b", r"\btechnology\b",
    r"\btechnologies\b", r"\bsmart\b", r"\bconsultanc(?:y|ies)\b", r"\bsupport services\b",
]

MONEY_RE = re.compile(r"(?:kshs?\.?|kes|ksh\.?\s?)([\d,]+(?:\.\d{2})?)", re.I)
PUBLIC_ENTITY_RE = re.compile(
    r"(county|ministry|authority|board|commission|ng-?cdf|constituency|university|"
    r"college|school|hospital|kenya|national|government|parastatal|agency|institute)",
    re.I,
)

DIMS = ("capability_fit", "deadline_feasibility", "buyer_credibility", "value_range", "competition")


def _days_to(deadline: str, run_date: str) -> float:
    dl = datetime.strptime(deadline[:16], "%Y-%m-%d %H:%M") if len(deadline) > 10 else datetime.strptime(deadline, "%Y-%m-%d")
    rd = datetime.strptime(run_date[:10], "%Y-%m-%d")
    return (dl - rd).total_seconds() / 86400.0


def _capability_fit(rec: TenderRecord) -> tuple[int, str]:
    text = f"{rec.title} {rec.description}".lower()
    hits = [p for p in CAPABILITY_KEYWORDS if re.search(p, text)]
    n = len(set(hits))
    if n >= 4:
        return 5, f"{n} capability keyword hits"
    if n == 3:
        return 4, "3 capability keyword hits"
    if n == 2:
        return 3, "2 capability keyword hits"
    if n == 1:
        return 2, "1 capability keyword hit"
    cat = (rec.category or "").lower()
    if "service" in cat or "consult" in cat:
        return 1, "no keyword hits; services/consultancy category"
    return 0, "no capability keyword hits"


def _deadline_feasibility(rec: TenderRecord, run_date: str) -> tuple[int, str]:
    if not rec.deadline:
        return 0, "no deadline"
    d = _days_to(rec.deadline, run_date)
    if d <= 0:
        return 0, f"closed ({d:.1f} days ago)"
    if d >= 21:
        return 5, f"{d:.0f} days left"
    if d >= 14:
        return 4, f"{d:.0f} days left"
    if d >= 7:
        return 3, f"{d:.0f} days left"
    if d >= 3:
        return 2, f"{d:.0f} days left"
    return 1, f"{d:.1f} days left"


def _buyer_credibility(rec: TenderRecord) -> tuple[int, str]:
    s = rec.signals
    score = 0
    why = []
    status = (s.get("pe_status") or "").lower()
    if status in ("approved", "registered"):
        score += 2
        why.append("buyer status Approved/registered +2")
    elif "official" in status or "gazette" in status:
        score += 1
        why.append("official publication +1")
    if s.get("pe_url"):
        score += 1
        why.append("buyer website +1")
    if s.get("pe_email"):
        score += 1
        why.append("buyer contact email +1")
    if PUBLIC_ENTITY_RE.search(rec.buyer or ""):
        score += 1
        why.append("public-entity name pattern +1")
    return min(score, 5), "; ".join(why) or "no credibility signals"


def _value_range(rec: TenderRecord) -> tuple[int, str]:
    text = f"{rec.title} {rec.description}"
    m = MONEY_RE.search(text)
    if m:
        try:
            amount = float(m.group(1).replace(",", ""))
        except ValueError:
            amount = None
        if amount is not None:
            if 500_000 <= amount < 2_000_000:
                return 3, f"disclosed value KSh {amount:,.0f} (500k-2M)"
            if 2_000_000 <= amount < 20_000_000:
                return 5, f"disclosed value KSh {amount:,.0f} (2M-20M sweet spot)"
            if 20_000_000 <= amount < 100_000_000:
                return 4, f"disclosed value KSh {amount:,.0f} (20M-100M)"
            if amount >= 100_000_000:
                return 3, f"disclosed value KSh {amount:,.0f} (>100M, heavy competition likely)"
            return 2, f"disclosed value KSh {amount:,.0f} (<500k)"
    return 2, "value not disclosed in source; neutral score (never estimated)"


def _competition(rec: TenderRecord) -> tuple[int, str]:
    s = rec.signals
    method = (rec.method or "").lower()
    score = 2
    why = ["open/unknown method baseline 2"]
    if "direct" in method or "low value" in method:
        score = 4
        why = ["direct/low-value method baseline 4"]
    elif "restricted" in method or "alternative" in method:
        score = 3
        why = ["restricted/alternative method baseline 3"]
    if s.get("is_reservation") or s.get("is_agpo"):
        score -= 2
        why.append("reserved/AGPO (we are not in those groups) -2")
    fee = s.get("tender_fee") or 0
    if fee >= 1000:
        score += 1
        why.append(f"tender fee KSh {fee:,.0f} deters casual bidders +1")
    return max(0, min(score, 5)), "; ".join(why)


def score_record(rec: TenderRecord, run_date: str) -> Scored:
    notes: list[str] = []
    cf, n1 = _capability_fit(rec)
    df, n2 = _deadline_feasibility(rec, run_date)
    bc, n3 = _buyer_credibility(rec)
    vr, n4 = _value_range(rec)
    cp, n5 = _competition(rec)
    notes.extend([f"capability_fit: {n1}", f"deadline_feasibility: {n2}",
                  f"buyer_credibility: {n3}", f"value_range: {n4}", f"competition: {n5}"])
    scores = {
        "capability_fit": cf,
        "deadline_feasibility": df,
        "buyer_credibility": bc,
        "value_range": vr,
        "competition": cp,
        "total": cf + df + bc + vr + cp,
    }
    return Scored(record=rec, scores=scores, notes=notes)


def rank(scored: list[Scored]) -> list[Scored]:
    """Deterministic ordering: total desc, then deadline asc, then uid asc."""
    return sorted(
        scored,
        key=lambda s: (
            -s.scores["total"],
            s.record.deadline or "9999-12-31 23:59",
            s.record.uid,
        ),
    )
