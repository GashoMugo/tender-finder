"""Date/text parsing helpers shared by source adapters (Kenyan formats)."""
from __future__ import annotations

import re
from datetime import datetime

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

# "7th October 2026", "7 October 2026", "October 7, 2026", "07/10/2026", "2026-10-07"
_PAT_DMY = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b"
)
_PAT_MDY = re.compile(
    r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b"
)
_PAT_NUMERIC = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_PAT_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_PAT_TIME = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?\b", re.I)


# A tag may not contain "<", so each scan stops at the next one.
_TAG = re.compile(r"<(/?)([A-Za-z]*)(?![A-Za-z])[^<>]*>")


def _drop_tags(text: str) -> str:
    """Tags out, and the contents of <script>/<style> with them."""
    out: list[str] = []
    pos = 0
    hidden = ""  # name of the script/style element we are inside
    for m in _TAG.finditer(text):
        closing, name = m.group(1), m.group(2).lower()
        if hidden:
            if closing and name == hidden:
                hidden, pos = "", m.end()
            continue
        out.append(text[pos:m.start()])
        pos = m.end()
        if not closing and name in ("script", "style"):
            hidden = name
    if not hidden:
        out.append(text[pos:])
    return " ".join(out)


def strip_html(text: str) -> str:
    text = _drop_tags(text)
    text = text.replace("&#038;", "&").replace("&amp;", "&")
    return re.sub(r"\s+", " ", text).strip()


def parse_date_token(token: str) -> str | None:
    """Return 'YYYY-MM-DD' or None for a single date-ish token."""
    token = token.strip()
    m = _PAT_ISO.fullmatch(token)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = _PAT_DMY.fullmatch(token)
        if m:
            d = int(m.group(1))
            mo = MONTHS.get(m.group(2).lower())
            y = int(m.group(3))
        else:
            m = _PAT_MDY.fullmatch(token)
            if m:
                mo = MONTHS.get(m.group(1).lower())
                d = int(m.group(2))
                y = int(m.group(3))
            else:
                m = _PAT_NUMERIC.fullmatch(token)
                if not m:
                    return None
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if mo > 12:  # dd/mm/yyyy
                    d, mo = mo, d
    if not mo or not (1 <= mo <= 12) or not (1 <= d <= 31) or not (1900 < y < 2200):
        return None
    try:
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def extract_deadline(text: str) -> tuple[str | None, str]:
    """Find a submission deadline in free text. Returns ('YYYY-MM-DD HH:MM', note)
    or (None, reason). Conservative: only accepts dates near deadline keywords."""
    flat = strip_html(text)
    keywords = re.compile(
        r"(?:clos(?:e|es|ing|d)|submission|submit|deadline|on or before|received on or before|"
        r"delivered on or before|tender box)",
        re.I,
    )
    pats = (_PAT_DMY, _PAT_ISO, _PAT_NUMERIC)
    for m in keywords.finditer(flat):
        window = flat[m.start(): m.start() + 160]
        for pat in pats:
            dm = pat.search(window)
            if not dm:
                continue
            iso = parse_date_token(dm.group(0))
            if not iso:
                continue
            time_str, time_note = _parse_time(window[dm.end(): dm.end() + 40])
            note = f"keyword '{m.group(0)}' + date '{dm.group(0)}' ({time_note})"
            return f"{iso} {time_str}", note
    return None, "no deadline phrase found"


def _parse_time(after: str) -> tuple[str, str]:
    """Best-effort 'HH:MM' from text after a date. Returns (time, note)."""
    tm = _PAT_TIME.search(after)
    if tm and tm.group(1):
        hour = int(tm.group(1))
        minute = int(tm.group(2) or 0)
        mer = (tm.group(3) or "").lower().replace(".", "")
        if mer.startswith("p") and hour < 12:
            hour += 12
        if mer.startswith("a") and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            label = f"{tm.group(0)}".strip()
            return f"{hour:02d}:{minute:02d}", f"time {label}"
    return "23:59", "time not stated in notice; end-of-day assumed"
