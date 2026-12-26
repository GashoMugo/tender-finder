"""Tidies third-party text and links before anything is published.

The patterns here are bounded so they run in linear time on any input.
"""
from __future__ import annotations

import math
import re
import unicodedata
from urllib.parse import urlsplit

MAX_FIELD = 300
MAX_URL = 500  # longer links are left out whole, never shortened
_PRE_CAP = 20_000  # never run the patterns below on more than this

_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}")
# Kenyan (07.., 01.., 020.., 254..) and +international numbers. Digits inside a
# reference or a path ("KNH/0712345678") are left alone.
_DAY, _MONTH = r"(?:3[01]|[12]\d|0?[1-9])", r"(?:1[0-2]|0?[1-9])"
_DMY = _DAY + r"[-. ]" + _MONTH + r"[-. ]20\d\d(?!\d)"
_DATE = r"(?:" + _DMY + r"|20\d\d[-. ]" + _MONTH + r"[-. ]" + _DAY + r"(?!\d))"
# One number; it stops before a date that follows it.
_ONE = r"(?:\+|\(?\b0|\b254)(?:[ .()-]{0,2}(?!(?<!\d)" + _DMY + r")\d){8,13}"
# Dates are matched first and kept. Numbers joined by "/" go together.
_PHONE = re.compile(
    r"(?<!\w)(?P<date>" + _DATE + r")|(?<![\w/])" + _ONE
    + r"(?:\s{0,2}/\s{0,2}(?:" + _ONE + r"|\d{6,10})){0,8}(?!\w|/\d)"
)
_YEAR = re.compile(r"(?<!\d)20[2-4]\d(?!\d)")
# ID numbers only when labelled: a bare 8-digit run is usually an amount or a ref.
_ID = re.compile(
    r"\b(?:national\s{1,3}id(?:entity)?|i\.?d\.?|passport)"
    r"\s{0,3}(?:card\s{0,3})?(?:no\.?|number|#)?\s{0,3}[:-]?\s{0,3}[A-Z]?\d{6,9}\b"
    r"|\b[AP]\d{9}[A-Z]\b",  # KRA PIN
    re.I,
)
# A payment instruction needs somewhere to send the money: a channel or bank
# account with a number, or a "pay/send" verb with a phone or account number.
# Naming a payment service (an "M-Pesa integration" tender) is ordinary text.
_GAP = r"(?:[\s:#.,=()\[\]\u2012-\u2015\u2212-]|(?:no|nos|number|num|is|business|account|code)\b){0,10}?"
_NUMBER = r"(?:\d{5,}|\d{3}[ -]\d{3}(?!\d))"
_VERB = r"\b(?:pay|send|deposit|remit)\b"
_NEAR = r"(?:[^.;!?]|\.(?!\s)){0,60}?"  # same sentence; "5,000.00" does not end it
_DDMMYYYY = r"(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])20\d\d(?!\d)"  # "till 31122026"
_PEOPLE = (r"\s+(?:beneficiaries|students|pupils|learners|subscribers|households|farmers|members"
           r"|users|people|persons|employees|staff|teachers|pensioners|customers|residents|parents)\b")
_PAYMENT = re.compile(
    r"\b(?:pay\s?bill|buy\s?goods(?:\s+and\s+services)?|m-?\s?pesa|airtel\s+money"
    r"|(?:a/c|acc(?:ount)?)\s{0,3}(?:no\b|number\b|#))" + _GAP + _NUMBER
    + r"|\btill" + _GAP + r"(?!" + _DDMMYYYY + r")" + _NUMBER
    + r"|\b(?:pay(?:able|ment)?|send|deposit|remit)\b" + _NEAR
    + r"\b(?:account|acc|a/c)(?![A-Za-z])" + _GAP + r"\d{6,}"
    + r"|\b(?:pay|send|deposit|remit|transfer|lipa)\b[^.;!?]{0,80}?"
    r"(?<![\w/])(?:\+?254|0)[ -]?[17]\d(?:[ -]?\d){7}(?!\d)"
    # "pay to 555123", but not "pay stipends to 15000 beneficiaries"
    + r"|\b(?:pay|deposit)\b" + _NEAR + r"\b(?:to|into)\b\s{0,3}\d{5,}(?!\d|" + _PEOPLE + r")"
    # "send"/"remit" are everyday words: they need money, or nothing after the number
    + r"|\b(?:send|remit)\b" + _NEAR + r"\b(?:fees?|money|cash|payment|amount|kshs?|kes)\b"
    + _NEAR + r"\b(?:to|into)\b\s{0,3}\d{5,}"
    + r"|\b(?:send|remit)\b" + _NEAR + r"\b(?:to|into)\b\s{0,3}\d{5,}(?=\s*(?:$|[.,;!?)]))"
    + "|" + _VERB + r"[^.;!?]{0,60}?\bk(?:shs?|es)\b[^.;!?]{0,60}?"
    r"\b(?:m-?\s?pesa|airtel\s+money|pay\s?bill|till)\b",
    re.I,
)
# "No. 247247" and "KSh. 500" do not end a sentence.
_ABBREVIATION = re.compile(r"\b(nos?|kshs?|acc|tel)\.", re.I)
_SENTENCE_END = re.compile(r"(?<=[.;!?])(?<!\bno\.)(?<!\bnos\.)(?<!\bksh\.)(?<!\bkshs\.)(?<!\bacc\.)(?<!\btel\.)\s+", re.I)
_REMOVED = "[payment instruction removed]"


def _asks_for_payment(text: str) -> bool:
    return _PAYMENT.search(_ABBREVIATION.sub(r"\1", text)) is not None


def _drop_payment_text(text: str) -> str:
    if not _asks_for_payment(text):
        return text
    text = " ".join(_REMOVED if _asks_for_payment(s) else s for s in _SENTENCE_END.split(text))
    # still there, e.g. spread over two sentences: keep nothing from the field
    return _REMOVED if _asks_for_payment(text) else text


def one_line(value) -> str:
    """Collapse line breaks and runs of space; drop control, bidi and unpaired characters."""
    text = " ".join(str(value)[:_PRE_CAP].split())
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs"))


def _phone(match) -> str:
    text = match.group(0)
    if match.group("date"):
        return text
    # "CORP 02 2026 2029" is a tender number with its years, not a landline.
    if not text.startswith(("+", "07", "01", "254", "(")) and _YEAR.search(text):
        return text
    return "[phone removed]"


def scrub_contacts(text: str) -> str:
    """Remove email addresses, phone numbers and labelled ID numbers."""
    text = _EMAIL.sub("[email removed]", text)
    text = _ID.sub("[ID removed]", text)
    return _PHONE.sub(_phone, text)


def clean_field(value, limit: int = MAX_FIELD) -> str:
    """A source field made fit to show under our name."""
    if value is None:
        return ""
    text = scrub_contacts(_drop_payment_text(one_line(value)))
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def as_number(value):
    """int/float from a source number (e.g. "5,000.00"), else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value)[:40].replace(",", "").strip())
    except ValueError:
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _host(url: str) -> str | None:
    """Host[:port] of a plain http(s) URL, or None if it is anything else."""
    if not isinstance(url, str) or "\\" in url or any(c.isspace() or not c.isprintable() for c in url):
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or not parts.hostname:
        return None
    name = parts.hostname.removeprefix("www.")
    return f"{name}:{port}" if port else name


def _own_site(cfg, source: str) -> str | None:
    if source == "ppip":
        return cfg.ppip_portal
    if source == "gazette":
        return cfg.gazette_year_url
    for label, base, _buyer in cfg.wp_sources:
        if source == f"wp:{label}":
            return base
    return None


def sanitize_record(rec, cfg) -> str | None:
    """Clean a TenderRecord in place. Returns a reason if it must be dropped."""
    rec.uid = one_line(rec.uid)[:100]  # first: a dropped record is reported by it
    own = _host(_own_site(cfg, rec.source) or "")
    rec.doc_urls = [u for u in rec.doc_urls if len(u) <= MAX_URL]
    if len(str(rec.source_url)) > MAX_URL:
        return "source link is too long"
    for url in [rec.source_url, *rec.doc_urls]:
        if own is None or _host(url) != own:
            return f"link is not on the source's own site: {one_line(url)[:120]!r}"
    rec.title = clean_field(rec.title)
    rec.buyer = clean_field(rec.buyer)
    for name in ("category", "method", "ref", "venue"):
        setattr(rec, name, clean_field(getattr(rec, name)) or None)
    rec.deadline_note = clean_field(rec.deadline_note)
    rec.description = one_line(rec.description)
    for key in ("tender_fee", "bid_security_value", "bid_security_percent", "validity_days"):
        if key in rec.signals:
            rec.signals[key] = as_number(rec.signals[key])
    return None
