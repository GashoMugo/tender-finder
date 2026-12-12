"""Bid drafter: writes a 4-section response skeleton per top pick.

Sections (answer key): company profile, capability mapping to the tender's
requirements, compliance checklist extracted from the tender, pricing
placeholder. Skeleton only — a human fills the substance.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

COMPANY_PROFILE = """## 1. Company profile

**GashoTech** — Nairobi, Kenya. AI, automation, cybersecurity and web/software
engineering company.

- Capabilities: custom software & web platforms, AI/ML solutions and
  integrations, cybersecurity services (assessment, hardening, monitoring),
  process automation, IT support and maintenance.
- Delivery model: local team, agile sprints, documented handover, post-delivery
  support.
- [ ] Confirm current registration details (AGPO/PPRA, tax compliance, KRA PIN,
  business registration) before submission — attach certificates.
- [ ] Attach company profile document (PDF) and 2-3 reference letters.

> TODO(human): paste the official registered company profile text here.
"""

REQUIREMENT_HINTS = re.compile(
    r"(software|web|website|ict|network|system|data|security|automation|digital|"
    r"cloud|maintenance|support|supply|delivery|installation|development|"
    r"implementation|consultancy|training|licen[cs]e|upgrade)",
    re.I,
)

COMPLIANCE_BASE = [
    "Signed tender form / bid submission form (as per tender document)",
    "Certificate of registration / incorporation",
    "KRA Tax Compliance Certificate (valid)",
    "AGPO/PPRA registration certificate where applicable",
    "Bid security of the stated amount/form (see tender details above), if required",
    "Proof of financial capacity (bank statement / credit line) if requested",
    "Technical specification compliance matrix (Section 2 of this skeleton)",
    "Manufacturer's authorization letters for quoted products, if applicable",
    "Signed confidentiality / non-collusion declaration",
    "Contact sheet: company address, phone, email (organisation-level contacts only)",
]


def _capability_map(rec) -> list[tuple[str, str]]:
    text = f"{rec.title} {rec.description}"
    rows = []
    mapping = [
        (r"web|website|portal|online", "Web platform design, development & hosting (GashoTech core)"),
        (r"software|application|system|erp|database|data", "Custom software & data systems (GashoTech core)"),
        (r"cyber|security|surveillance|cctv", "Cybersecurity & security systems services"),
        (r"automation|artificial intelligence|machine learning|\bai\b|smart", "AI & process automation (GashoTech core)"),
        (r"network|broadband|internet|server", "Networks & infrastructure"),
        (r"ict|computer|maintenance|support", "ICT equipment maintenance & technical support"),
        (r"licen[cs]e", "Software licensing & renewals"),
        (r"training|consultanc", "IT consultancy & training"),
        (r"supply|delivery|installation", "Supply, delivery & installation management"),
    ]
    for pat, capability in mapping:
        if re.search(pat, text, re.I):
            rows.append((capability, f"tender text matches /{pat}/"))
    if not rows:
        rows.append(("General IT/technology delivery", "no specific keyword match; review tender document manually"))
    return rows


def _as_amount(value) -> float | None:
    """Coerce a source-provided money value to float; None if unparseable.

    Sources pass values through verbatim (e.g. "150,000.00"), so formatting
    with :,.0f must never be applied to the raw record value.
    """
    if value is None:
        return None
    try:
        amount = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    # "nan", "inf" and overflow ("1e400") parse as floats; never print them into a draft.
    return amount if math.isfinite(amount) else None


def _compliance_extract(rec) -> list[str]:
    items = list(COMPLIANCE_BASE)
    extra = []
    bid_security = _as_amount(rec.signals.get("bid_security_value"))
    if bid_security is not None:
        extra.append(f"Bid security: KSh {bid_security:,.0f} (from source record)")
    if rec.signals.get("bid_security_percent"):
        extra.append(f"Bid security: {rec.signals['bid_security_percent']}% of tender sum (from source record)")
    if rec.signals.get("validity_days"):
        extra.append(f"Bid validity period: {rec.signals['validity_days']} days (from source record)")
    if rec.venue:
        extra.append(f"Submission venue: {rec.venue}")
    if rec.doc_urls:
        extra.append("Tender document(s) attached at source: " + ", ".join(rec.doc_urls))
    return extra + items


def write_draft(path: str, rec, score_notes: list[str]) -> str:
    caps = _capability_map(rec)
    compliance = _compliance_extract(rec)
    lines = [
        f"# Bid response skeleton — {rec.title}",
        "",
        f"- **Tender ref:** {rec.ref or 'see source'}",
        f"- **Buyer:** {rec.buyer}",
        f"- **Deadline:** {rec.deadline or 'see source'} ({rec.deadline_note or 'as published'})",
        f"- **Source:** {rec.source_url}",
        f"- **Category:** {rec.category or '—'} · **Method:** {rec.method or '—'}",
        "",
        "> AUTO-DRAFTED SKELETON. Sections are scaffolding for a human bid writer.",
        "> Nothing here should be submitted without human review and the tender document.",
        "",
        COMPANY_PROFILE,
        "## 2. Capability mapping to tender requirements",
        "",
        "| GashoTech capability | Why it maps |",
        "|----------------------|-------------|",
    ]
    for cap, why in caps:
        lines.append(f"| {cap} | {why} |")
    lines += [
        "",
        "> TODO(human): open the tender document, list each stated requirement",
        "> verbatim, and map it to a concrete GashoTech deliverable + reference.",
        "",
        "## 3. Compliance checklist",
        "",
    ]
    for item in compliance:
        lines.append(f"- [ ] {item}")
    lines += [
        "",
        "## 4. Pricing (placeholder)",
        "",
        "| Line item | Qty | Unit price (KSh) | Total (KSh) |",
        "|-----------|-----|------------------|-------------|",
        "| TODO — item 1 from tender BoQ | | | |",
        "| TODO — item 2 | | | |",
        "| **Total bid sum** | | | |",
        "",
        "- [ ] Prices exclusive/inclusive of VAT as the tender requires (confirm)",
        "- [ ] Bid security arranged and attached",
        "- [ ] Priced schedule matches the tender's BoQ line-for-line",
        "",
        "## Scoring notes (why Tender Finder ranked it here)",
        "",
    ]
    lines += [f"- {n}" for n in score_notes]
    lines.append("")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path
