"""Source adapter: county/municipality WordPress tender-notice categories.

Many county portals run WordPress and expose wp-json REST. This adapter
discovers the site's 'tender' category, pulls recent posts, and extracts a
deadline from the notice text when one is present. Posts without a parseable
deadline or older than the stale cutoff are reported but NOT ranked (a ranked
record must carry a deadline, per the answer key).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta

from ..dates import extract_deadline, strip_html
from ..schema import TenderRecord

log = logging.getLogger("tenderfinder.wp")

SOURCE_KEY = "wp"


def _deadline_note(dtext: str) -> str:
    return ""


def fetch(client, cfg) -> dict:
    records: list[TenderRecord] = []
    notes: list[str] = []
    excluded: list[tuple[str, str]] = []   # (title/url, reason)
    any_ok = False
    for label, base, buyer in cfg.wp_sources:
        base = base.rstrip("/")
        cats_url = f"{base}/wp-json/wp/v2/categories?search=tender&per_page=20"
        try:
            res = client.fetch(cats_url)
            cats = json.loads(res.body)
        except Exception as exc:
            notes.append(f"{label}: category discovery failed ({exc.__class__.__name__}: {exc})")
            continue
        if not isinstance(cats, list) or not cats:
            notes.append(f"{label}: no 'tender' category found on this site")
            continue
        # prefer slug exactly 'tender'/'tenders'/'tender-notice'; else most posts
        def rank(c):
            slug = (c.get("slug") or "").lower()
            exact = 0 if slug in ("tender", "tenders", "tender-notice", "tender-notices") else 1
            return (exact, -(c.get("count") or 0))
        cat = sorted(cats, key=rank)[0]
        posts_url = (
            f"{base}/wp-json/wp/v2/posts?categories={cat['id']}"
            f"&per_page={cfg.wp_max_posts}&orderby=date&order=desc"
        )
        try:
            res = client.fetch(posts_url)
            posts = json.loads(res.body)
        except Exception as exc:
            notes.append(f"{label}: posts fetch failed ({exc.__class__.__name__}: {exc})")
            continue
        any_ok = True
        cutoff = (datetime.now() - timedelta(days=cfg.stale_days)).strftime("%Y-%m-%d")
        newest = None
        for p in posts:
            try:
                title = strip_html((p.get("title") or {}).get("rendered", ""))
                link = p.get("link") or base
                pub = (p.get("date") or "")[:10]
                newest = max(newest or pub, pub)
                content = (p.get("content") or {}).get("rendered", "")
                deadline, dnote = extract_deadline(f"{title}. {content}")
                if pub and pub < cutoff:
                    excluded.append((f"{title} ({link})", f"stale: published {pub}, cutoff {cutoff}"))
                    continue
                if not deadline:
                    excluded.append((f"{title} ({link})", f"no parseable deadline (published {pub})"))
                    continue
                rec = TenderRecord(
                    uid=f"{SOURCE_KEY}:{label}:{p.get('id')}",
                    source=f"{SOURCE_KEY}:{label}",
                    source_url=link,
                    title=title,
                    buyer=buyer,
                    deadline=deadline,
                    published_at=pub or None,
                    category="Tender notice",
                    method=None,
                    ref=None,
                    venue=None,
                    description=strip_html(content)[:2000],
                    doc_urls=[],
                    signals={
                        "pe_status": "Published on official county site",
                        "pe_url": base,
                        "tender_fee": 0,
                        "is_reservation": False,
                        "is_agpo": False,
                    },
                    deadline_note=dnote,
                )
                records.append(rec)
            except Exception as exc:  # one bad post must not kill the run
                notes.append(f"{label}: post skipped ({exc.__class__.__name__})")
        notes.append(
            f"{label}: category '{cat.get('slug')}' ({cat.get('count')} posts), "
            f"fetched {len(posts)}, newest {newest}, cutoff {cutoff}"
        )
    status = "ok" if records else ("degraded" if any_ok else "failed")
    return {
        "records": records,
        "notes": notes,
        "excluded": excluded,
        "status": status,
        "source_url": "wp-json category feeds (per county, see notes)",
    }
