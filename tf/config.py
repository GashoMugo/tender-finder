"""Configuration — env-sourced only, no secrets required (all sources public).

Every knob is an environment variable with a safe default. No API keys are used
by this tool; any future key MUST come from env, never from code.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    # Budget cap per run (Tier 1)
    budget_seconds: int = _int_env("TENDERFINDER_BUDGET_SECONDS", 600)
    max_requests: int = _int_env("TENDERFINDER_MAX_REQUESTS", 80)
    # Fetch behaviour
    cache_ttl_hours: int = _int_env("TENDERFINDER_CACHE_TTL_HOURS", 24)
    max_retries: int = _int_env("TENDERFINDER_MAX_RETRIES", 3)
    backoff_base_seconds: float = float(os.environ.get("TENDERFINDER_BACKOFF_BASE", "1.0"))
    request_timeout_seconds: int = _int_env("TENDERFINDER_TIMEOUT", 30)
    politeness_delay_seconds: float = float(os.environ.get("TENDERFINDER_POLITE_DELAY", "1.0"))
    # Scope
    ppip_max_pages: int = _int_env("TENDERFINDER_PPIP_MAX_PAGES", 30)
    wp_max_posts: int = _int_env("TENDERFINDER_WP_MAX_POSTS", 10)
    stale_days: int = _int_env("TENDERFINDER_STALE_DAYS", 30)
    top_picks: int = _int_env("TENDERFINDER_TOP_PICKS", 3)
    user_agent: str = os.environ.get(
        "TENDERFINDER_USER_AGENT", "GashoTechTenderFinder/1.0 (tender scouting; +https://gashotech.com)"
    )
    # Sources
    ppip_api: str = os.environ.get("TENDERFINDER_PPIP_API", "https://tenders.go.ke/api/active-tenders")
    ppip_portal: str = os.environ.get("TENDERFINDER_PPIP_PORTAL", "https://tenders.go.ke")
    gazette_year_url: str = os.environ.get(
        "TENDERFINDER_GAZETTE_URL", "https://kenyalaw.org/gazettes/"
    )
    wp_sources: tuple = (
        # (label, base url of WordPress site, buyer name to attribute)
        ("kisumu-county", "https://www.kisumu.go.ke", "County Government of Kisumu"),
        ("kajiado-county", "https://kajiado.go.ke", "County Government of Kajiado"),
    )

    dirs: dict = field(default_factory=dict)


def load_config(root: str) -> Config:
    cfg = Config()
    object.__setattr__(cfg, "dirs", {
        "root": root,
        "cache": f"{root}/cache",
        "reports": f"{root}/reports",
        "drafts": f"{root}/drafts",
        "logs": f"{root}/logs",
    })
    return cfg
