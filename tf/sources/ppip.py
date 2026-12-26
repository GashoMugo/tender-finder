"""Source adapter: PPIP / tenders.go.ke public API (Government of Kenya).

Endpoint discovered from the portal's own JS bundle: GET /api/active-tenders
returns Laravel pagination {data: [...], total, per_page, ...}. Public, no auth.

PII note: the API embeds personal user objects (created_by: name, id_number,
personal phone/email). Those keys are dropped here and never stored.
"""
from __future__ import annotations

import json
import logging

from ..dates import strip_html
from ..schema import TenderRecord

log = logging.getLogger("tenderfinder.ppip")

SOURCE_KEY = "ppip"


def _pe_name(item: dict) -> str:
    pe = item.get("pe") or (item.get("created_by") or {}).get("pe") or {}
    return (pe.get("name") or "UNKNOWN PROCURING ENTITY").strip()


def parse_item(item: dict, portal: str) -> TenderRecord:
    pe = item.get("pe") or (item.get("created_by") or {}).get("pe") or {}
    tid = item.get("id")
    docs = []
    for d in item.get("documents") or []:
        u = d.get("url")
        if u:
            docs.append(u if u.startswith("http") else portal.rstrip("/") + u)
    deadline = (item.get("close_at") or "").strip() or None
    if deadline and len(deadline) == 16:
        pass  # "YYYY-MM-DD HH:MM"
    elif deadline:
        deadline = deadline[:16]
    agpo = [g.get("name") for g in (item.get("agpo_groups") or []) if g.get("name")]
    return TenderRecord(
        uid=f"{SOURCE_KEY}:{tid}",
        source=SOURCE_KEY,
        source_url=f"{portal.rstrip('/')}/tenders/{tid}",
        title=strip_html(item.get("title") or "").strip(),
        buyer=_pe_name(item),
        deadline=deadline,
        published_at=(item.get("published_at") or "")[:10] or None,
        category=(item.get("procurement_category") or {}).get("title"),
        method=(item.get("procurement_method") or {}).get("title"),
        ref=(item.get("tender_ref") or "").strip() or None,
        venue=strip_html(item.get("venue") or "").strip() or None,
        description=strip_html(item.get("description") or "").strip()[:2000],
        doc_urls=docs,
        signals={
            "tender_fee": item.get("tender_fee") or 0,
            "is_reservation": bool(item.get("is_reservation")),
            "is_agpo": bool(item.get("is_agpo")),
            "agpo_groups": agpo,
            "bid_security_value": item.get("bid_security_value"),
            "bid_security_percent": item.get("bid_security_percent"),
            "validity_days": item.get("validity_in_days"),
            "pe_status": pe.get("status"),
            "pe_url": pe.get("org_url"),
            "pe_email": pe.get("email"),
            "pe_city": pe.get("city"),
            "buyer_ref_id": tid,
            "api_record_url": f"{portal.rstrip('/')}/api/tender/{tid}",
        },
    )


def fetch(client, cfg) -> dict:
    """Fetch up to cfg.ppip_max_pages pages of active tenders.

    Returns {records, notes, status, records_seen}.
    Degrades gracefully: a mid-run budget/network failure keeps what it has.
    """
    records: list[TenderRecord] = []
    notes: list[str] = []
    pages_done = 0
    total_available = None
    error = None
    for page in range(1, cfg.ppip_max_pages + 1):
        url = f"{cfg.ppip_api}?page={page}"
        try:
            res = client.fetch(url)
        except Exception as exc:
            error = f"{exc.__class__.__name__}: {exc}"
            notes.append(f"page {page} failed: {error}")
            break
        try:
            payload = json.loads(res.body)
        except ValueError:
            error = f"page {page}: non-JSON body"
            notes.append(f"{error}, skipping")
            break
        items = payload.get("data") or []
        total_available = payload.get("total", total_available)
        if not items:
            break
        for item in items:
            try:
                records.append(parse_item(item, cfg.ppip_portal))
            except Exception as exc:  # one bad record must not kill the run
                ident = item.get("id") if isinstance(item, dict) else "?"
                notes.append(f"record {ident} parse failed: {exc.__class__.__name__}")
        pages_done += 1
        if page < payload.get("last_page", page):
            import time
            time.sleep(cfg.politeness_delay_seconds)
    notes.append(
        f"fetched {pages_done} page(s) of {total_available or '?'} active tenders "
        f"({len(records)} records parsed)"
    )
    status = "ok" if records else ("failed" if error else "empty")
    if error and records:
        status = "degraded"
    return {
        "records": records,
        "notes": notes,
        "status": status,
        "fetched_pages": pages_done,
        "available": total_available,
        "source_url": cfg.ppip_api,
    }
