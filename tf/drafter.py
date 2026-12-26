"""Bid drafter: writes a 4-section response skeleton per top pick.

Sections (answer key): company profile, capability mapping to the tender's
requirements, compliance checklist extracted from the tender, pricing.

The four section bodies are published on a public web page, so they hold no
internal notes, search patterns or blank price rows.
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
    "Technical specification compliance matrix",
    "Manufacturer's authorization letters for quoted products, if applicable",
    "Signed confidentiality / non-collusion declaration",
    "Contact sheet: company address, phone, email (organisation-level contacts only)",
]


def _capability_map(rec) -> list[tuple[str, str]]:
    text = f"{rec.title} {rec.description}"
    rows = []
    mapping = [
        (r"web|website|portal|online", "Web platform design, development & hosting (GashoTech core)",
         "web, portal or online services"),
        (r"software|application|system|erp|database|data", "Custom software & data systems (GashoTech core)",
         "software, systems or data"),
        (r"cyber|security|surveillance|cctv", "Cybersecurity & security systems services",
         "security or surveillance"),
        (r"automation|artificial intelligence|machine learning|ai\b|smart", "AI & process automation (GashoTech core)",
         "automation, AI or smart systems"),
        (r"network|broadband|internet|server", "Networks & infrastructure", "networks, internet or servers"),
        (r"ict|computer|maintenance|support", "ICT equipment maintenance & technical support",
         "ICT equipment, maintenance or support"),
        (r"licen[cs]e", "Software licensing & renewals", "licences"),
        (r"training|consultanc", "IT consultancy & training", "training or consultancy"),
        (r"supply|delivery|installation", "Supply, delivery & installation management",
         "supply, delivery or installation"),
    ]
    for pat, capability, topic in mapping:
        if re.search(rf"\b(?:{pat})", text, re.I):
            rows.append((capability, f"The notice mentions {topic}"))
    if not rows:
        rows.append(("General IT/technology delivery", "Check the tender documents to confirm the fit"))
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
        "> Matched from the notice's title and description. Check every requirement",
        "> against the tender documents.",
        "",
        "## 3. Compliance checklist",
        "",
    ]
    for item in compliance:
        lines.append(f"- [ ] {item}")
    lines += [
        "",
        "## 4. Pricing",
        "",
        "No prices are shown here. Build the priced schedule line by line from the bill",
        "of quantities in the official tender documents, treat VAT as they require and",
        "arrange any bid security they ask for.",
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
