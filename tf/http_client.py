"""HTTP layer: 24h fetch cache, retries with exponential backoff, robots.txt
respect, and a per-run request/time budget cap (Tier 1)."""
from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from pathlib import Path

from .safety import scrub_contacts

log = logging.getLogger("tenderfinder.http")

# Keys dropped from any cached JSON body before it touches disk (no-PII rule).
# Sources embed personal user objects (names, ID numbers, personal phones and
# emails, photos); organisation-level buyer fields are kept.
PII_KEYS = {
    "id_number", "phone", "telephone", "alt_email", "validation_token",
    "auth_letter", "created_by", "updated_by", "deleted_by", "directors",
    "subscribers", "team_members", "photo", "gender",
}

# Organisation-level fields and links: the free-text scrub leaves them as sent.
KEEP_KEYS = {"email", "url", "link", "org_url", "guid"}

MAX_BODY_BYTES = 5 * 1024 * 1024


def _read_capped(resp) -> str:
    data = resp.read(MAX_BODY_BYTES + 1)
    if len(data) > MAX_BODY_BYTES:
        raise FetchError(f"reply larger than {MAX_BODY_BYTES} bytes")
    return data.decode("utf-8", "replace")


def _scrub_pii(body: str) -> str:
    """Drop PII_KEYS from a JSON body and remove emails, phone numbers and ID
    numbers from its free text (or from the whole body if it is not JSON)."""
    try:
        data = json.loads(body)
    except ValueError:
        return scrub_contacts(body)

    def walk(obj):
        if isinstance(obj, dict):
            return {k: v if k in KEEP_KEYS and isinstance(v, str) else walk(v)
                    for k, v in obj.items() if k not in PII_KEYS}
        if isinstance(obj, list):
            return [walk(x) for x in obj]
        if isinstance(obj, str):
            return scrub_contacts(obj)
        return obj

    return json.dumps(walk(data))


class BudgetExceeded(RuntimeError):
    pass


class FetchError(RuntimeError):
    pass


@dataclass
class FetchResult:
    url: str
    status: int
    body: str
    from_cache: bool
    attempts: int
    elapsed: float


@dataclass
class Budget:
    max_requests: int
    max_seconds: float
    started_at: float = field(default_factory=time.monotonic)
    requests: int = 0
    cache_hits: int = 0

    def check(self) -> None:
        if self.requests >= self.max_requests:
            raise BudgetExceeded(f"request budget exhausted ({self.requests}/{self.max_requests})")
        if time.monotonic() - self.started_at >= self.max_seconds:
            raise BudgetExceeded(
                f"time budget exhausted ({time.monotonic() - self.started_at:.0f}s/{self.max_seconds:.0f}s)"
            )

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at


class HttpClient:
    def __init__(self, cfg, cache_dir: str):
        self.cfg = cfg
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.budget = Budget(cfg.max_requests, cfg.budget_seconds)
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.log_records: list[str] = []

    # ---- cache ------------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / (hashlib.sha256(url.encode()).hexdigest() + ".json")

    def _cache_get(self, url: str) -> str | None:
        p = self._cache_path(url)
        if not p.exists():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        age = time.time() - data.get("fetched_at", 0)
        if age > self.cfg.cache_ttl_hours * 3600:
            return None
        if data.get("status") != 200:
            return None
        self.budget.cache_hits += 1
        self._log(f"CACHE HIT age={age:.0f}s {url}")
        return data.get("body", "")

    def _cache_put(self, url: str, status: int, body: str) -> None:
        p = self._cache_path(url)
        p.write_text(
            json.dumps({"url": url, "status": status, "fetched_at": time.time(),
                        "body": _scrub_pii(body)}),
            encoding="utf-8",
        )

    # ---- robots -----------------------------------------------------------
    def _robots_allowed(self, url: str) -> bool:
        from urllib.parse import urlparse
        origin = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
        if origin not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            robots_url = origin + "/robots.txt"
            try:
                self.budget.check()
                self.budget.requests += 1
                req = urllib.request.Request(robots_url, headers={"User-Agent": self.cfg.user_agent})
                with urllib.request.urlopen(req, timeout=self.cfg.request_timeout_seconds) as resp:
                    rp.parse(_read_capped(resp).splitlines())
                self._robots[origin] = rp
                self._log(f"GET {robots_url} -> {resp.status} (robots loaded)")
            except Exception as exc:  # no robots.txt / unreachable -> allow, note it
                self._robots[origin] = None
                self._log(f"GET {robots_url} -> unavailable ({exc.__class__.__name__}); defaulting to allow")
        rp = self._robots[origin]
        return True if rp is None else rp.can_fetch(self.cfg.user_agent, url)

    # ---- fetch ------------------------------------------------------------
    def fetch(self, url: str, force_refresh: bool = False) -> FetchResult:
        start = time.monotonic()
        if not force_refresh:
            cached = self._cache_get(url)
            if cached is not None:
                return FetchResult(url, 200, cached, True, 0, time.monotonic() - start)

        if not self._robots_allowed(url):
            raise FetchError(f"disallowed by robots.txt: {url}")

        last_exc: Exception | None = None
        attempts = 0
        for attempt in range(1, self.cfg.max_retries + 1):
            attempts = attempt
            self.budget.check()
            self.budget.requests += 1
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": self.cfg.user_agent, "Accept": "application/json,text/html,*/*"}
                )
                with urllib.request.urlopen(req, timeout=self.cfg.request_timeout_seconds) as resp:
                    body = _read_capped(resp)
                    status = resp.status
                self._log(f"GET {url} -> {status} (attempt {attempt})")
                if status == 200:
                    self._cache_put(url, status, body)
                    return FetchResult(url, status, body, False, attempts, time.monotonic() - start)
                last_exc = FetchError(f"HTTP {status} for {url}")
            except urllib.error.HTTPError as exc:
                last_exc = exc
                self._log(f"GET {url} -> HTTP {exc.code} (attempt {attempt})")
                if exc.code == 429:
                    # rate limited: honour Retry-After when present, else exponential-ish
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        wait = float(retry_after) if retry_after else 0
                    except ValueError:
                        wait = 0
                    wait = max(wait, 5.0 * (2 ** (attempt - 1)))
                    self._log(f"RATE-LIMIT 429 -> backing off {wait:.0f}s for {url}")
                    if attempt < self.cfg.max_retries:
                        time.sleep(min(wait, 60))
                    continue
                if exc.code in (401, 403, 404):  # not transient: no point retrying
                    break
            except FetchError as exc:  # oversized: asking again will not help
                last_exc = exc
                self._log(f"GET {url} -> {exc} (attempt {attempt})")
                break
            except Exception as exc:  # URLError, timeout, ...
                last_exc = exc
                self._log(f"GET {url} -> ERROR {exc.__class__.__name__}: {exc} (attempt {attempt})")
            if attempt < self.cfg.max_retries:
                backoff = self.cfg.backoff_base_seconds * (2 ** (attempt - 1))
                self._log(f"BACKOFF {backoff:.1f}s before retry of {url}")
                time.sleep(backoff)
        raise FetchError(f"failed after {attempts} attempt(s): {url} ({last_exc})")

    def _log(self, line: str) -> None:
        self.log_records.append(line)
        log.info(line)
