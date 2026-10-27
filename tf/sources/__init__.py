"""Source registry."""
from . import gazette, ppip, wp_category

SOURCES = [
    ("ppip", "PPIP / tenders.go.ke (national portal API)", ppip.fetch),
    ("county-wp", "County portals (WordPress REST: Kisumu, Kajiado)", wp_category.fetch),
    ("gazette", "Kenya Gazette (kenyalaw.org archive)", gazette.fetch),
]
