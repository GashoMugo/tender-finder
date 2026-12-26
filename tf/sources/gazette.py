"""Source adapter: Kenya Gazette via kenyalaw.org gazette archive.

The official Kenya Gazette is published as PDF issues; individual tender
notices inside Special Issues are not machine-extractable without full PDF
text mining (out of MVP scope). This adapter:

1. fetches the current-year gazette index (real, reachable),
2. records the most recent issues as 'monitored sources' with live links,
3. attempts light notice extraction from an issue page's HTML text and only
   produces records when BOTH a notice and a deadline are genuinely parsed.

Anything less is reported honestly as 'monitored, 0 extracted' — never faked.
"""
from __future__ import annotations

import logging
import re

from ..dates import extract_deadline, strip_html
from ..schema import TenderRecord

log = logging.getLogger("tenderfinder.gazette")

SOURCE_KEY = "gazette"


def fetch(client, cfg) -> dict:
    records: list[TenderRecord] = []
    notes: list[str] = []
    monitored: list[tuple[str, str]] = []  # (issue url, label)
    status = "failed"
    try:
        year_url = cfg.gazette_year_url if cfg.gazette_year_url.rstrip("/").endswith(tuple("0123456789")) \
            else cfg.gazette_year_url.rstrip("/") + "/"
        res = client.fetch(year_url)
        status = "degraded"
        html = res.body
        links = re.findall(r'href="(https://kenyalaw\.org/akn/ke/officialGazette/[^"]+)"', html)
        if not links:
            links = re.findall(r'href="(/akn/ke/officialGazette/[^"]+)"', html)
            links = ["https://kenyalaw.org" + l for l in links]
        if not links:
            # the index lists years; hop to the current year's issue list
            from datetime import datetime
            year = str(datetime.now().year)
            year_link = [h for h in re.findall(r'href="([^"]*)"', html) if f"/gazettes/{year}" in h]
            if year_link:
                yurl = year_link[0]
                yurl = yurl if yurl.startswith("http") else "https://kenyalaw.org" + yurl
                notes.append(f"index lists years; following current-year link {yurl}")
                yres = client.fetch(yurl)
                yhtml = yres.body
                links = re.findall(r'href="(https://kenyalaw\.org/akn/ke/officialGazette/[^"]+)"', yhtml)
                if not links:
                    links = re.findall(r'href="(/akn/ke/officialGazette/[^"]+)"', yhtml)
                    links = ["https://kenyalaw.org" + l for l in links]
        seen: list[str] = []
        for l in links:
            if l not in seen:
                seen.append(l)
        latest = seen[:3]
        notes.append(f"gazette index fetched; {len(seen)} issue links found, monitoring latest {len(latest)}")
        for issue_url in latest:
            monitored.append((issue_url, issue_url.rsplit("/", 1)[-1]))
            try:
                ires = client.fetch(issue_url)
                text = strip_html(ires.body)
                # An issue page may expose notice text; only extract a record when
                # a tender-ish heading AND a deadline are both present.
                for m in re.finditer(r"(tender|rfq|request for (?:proposal|quotation))", text, re.I):
                    window = text[max(0, m.start() - 120): m.start() + 400]
                    deadline, dnote = extract_deadline(window)
                    if deadline:
                        title = strip_html(window[:120])
                        import hashlib
                        uid_hash = hashlib.sha256(
                            (issue_url + str(m.start())).encode()
                        ).hexdigest()[:12]
                        records.append(TenderRecord(
                            uid=f"{SOURCE_KEY}:{uid_hash}",
                            source=SOURCE_KEY,
                            source_url=issue_url,
                            title=title[:180] or "Kenya Gazette tender notice",
                            buyer="Kenya Gazette notice (see source)",
                            deadline=deadline,
                            published_at=None,
                            category="Gazette notice",
                            method=None,
                            ref=None,
                            venue=None,
                            description=window[:2000],
                            doc_urls=[],
                            signals={"pe_status": "Kenya Gazette (official)", "tender_fee": 0,
                                     "is_reservation": False, "is_agpo": False},
                            deadline_note=f"extracted from gazette issue text: {dnote}",
                        ))
            except Exception as exc:
                notes.append(f"issue page {issue_url} failed ({exc.__class__.__name__}: {exc})")
        if records:
            status = "ok"
        else:
            notes.append(
                "0 structured notices extracted from gazette issue pages (notices live in PDFs); "
                "issues listed as monitored sources only — nothing fabricated"
            )
    except Exception as exc:
        notes.append(f"gazette index fetch failed ({exc.__class__.__name__}: {exc})")
        status = "failed"
    return {
        "records": records,
        "notes": notes,
        "monitored": monitored,
        "status": status,
        "source_url": cfg.gazette_year_url,
    }
