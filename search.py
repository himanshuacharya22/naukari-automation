"""search.py — Build search URLs, iterate job cards, and paginate results."""

from __future__ import annotations

import re
import time
from typing import Generator
from urllib.parse import quote_plus

from playwright.sync_api import Page


# ── URL builder ──────────────────────────────────────────────────────────────

def build_search_url(
    keywords: str,
    location: str,
    experience: str,
) -> str:
    """
    Construct a Naukri search URL matching the real frontend format.

    Format:
        https://www.naukri.com/{keyword-slug}-jobs
            ?k={keywords}
            &l={location}
            &experience={n}
            &qproductJobSource=2

    Examples:
        keywords="python", location="Gurugram", experience="3"
        → https://www.naukri.com/python-jobs?k=python&l=Gurugram&experience=3&qproductJobSource=2
    """
    # Build path slug from keywords (strip punctuation, join with hyphens)
    key_clean = re.sub(r"[^\w\s]", " ", keywords.strip().lower())
    key_slug  = re.sub(r"\s+", "-", key_clean.strip())

    base = f"https://www.naukri.com/{key_slug}-jobs"

    params: list[str] = [
        f"k={quote_plus(keywords.strip())}",   # keyword search param
        "qproductJobSource=2",                  # tells Naukri this is a keyword search
    ]
    if location:
        params.append(f"l={quote_plus(location.strip())}")
    if experience:
        params.append(f"experience={quote_plus(experience.strip())}")

    return f"{base}?{'&'.join(params)}"


# ── Card extraction helpers ──────────────────────────────────────────────────

_CARD_SELECTORS = [
    ".srp-jobtuple-wrapper",
    "article.jobTuple",
    ".jobTuple",
    ".cust-job-tuple",
    "[data-job-id]",
]

_TITLE_SELECTORS = [
    "a.title",
    "a[title]",
    "h2 a",
    ".title",
    "a.jobTitle",
]

_COMPANY_SELECTORS = [
    "a.comp-name",
    ".comp-name",
    "a.subTitle",
    ".subTitle",
    "span.company",
]


def _get_cards_locator(page: Page):
    for sel in _CARD_SELECTORS:
        loc = page.locator(sel)
        if loc.count() > 0:
            return loc
    return page.locator("article")


def _text_of(card, selectors: list[str]) -> str:
    for sel in selectors:
        loc = card.locator(sel).first
        if loc.count() > 0:
            txt = loc.inner_text().strip()
            if txt:
                return re.sub(r"\s+", " ", txt)
    return ""


def _job_id_from_card(card) -> str:
    for attr in ("data-job-id", "data-job-id-new", "id"):
        val = card.get_attribute(attr)
        if val:
            return val
    href_loc = card.locator("a[href*='job-listings']").first
    if href_loc.count() > 0:
        href = href_loc.get_attribute("href") or ""
        match = re.search(r"/(\d+)", href)
        if match:
            return match.group(1)
    return f"unknown-{time.time_ns()}"


def _job_link_from_card(card) -> str:
    for sel in ("a[href*='job-listings']", "a.title", "h2 a"):
        loc = card.locator(sel).first
        if loc.count() > 0:
            href = loc.get_attribute("href") or ""
            if href:
                return href if href.startswith("http") else f"https://www.naukri.com{href}"
    return ""


# ── Apply-on-card detection ──────────────────────────────────────────────────

# Selectors that indicate the job supports direct Naukri apply (Easy Apply)
# These badges appear ON THE SEARCH CARD itself — no need to open the job page.
_EASY_APPLY_CARD_SELECTORS = [
    "button:has-text('Easy Apply')",
    "a:has-text('Easy Apply')",
    "[class*='easy-apply']",
    "[class*='easyApply']",
    "span:has-text('Easy Apply')",
    "button:has-text('Apply')",       # plain Apply (not redirecting to company site)
]

# Labels that mean it's an EXTERNAL apply — not a direct Naukri apply
_EXTERNAL_LABELS = {"apply on company site", "external apply", "view on company site"}


def _has_direct_apply(card) -> bool:
    """
    Return True if the search card has a direct-apply button/badge
    (Easy Apply or plain Apply) that does NOT redirect to an external site.
    """
    for sel in _EASY_APPLY_CARD_SELECTORS:
        loc = card.locator(sel).first
        if loc.count() == 0:
            continue
        label = (loc.inner_text() or "").strip().lower()
        if any(ext in label for ext in _EXTERNAL_LABELS):
            continue
        return True
    return False


def get_job_info(card) -> dict:
    """Extract basic job metadata from a card locator."""
    return {
        "title":          _text_of(card, _TITLE_SELECTORS) or "Unknown Title",
        "company":        _text_of(card, _COMPANY_SELECTORS) or "Unknown Company",
        "job_id":         _job_id_from_card(card),
        "url":            _job_link_from_card(card),
        "has_easy_apply": _has_direct_apply(card),
    }


# ── Experience slider ─────────────────────────────────────────────────────────

_SLIDER_RAIL   = ".rc-slider-rail, .rc-slider .rc-slider-rail"
_SLIDER_HANDLE = ".handle, .rc-slider-handle"
_SLIDER_MIN    = 0
_SLIDER_MAX    = 30   # Naukri slider range: 0–30 years


def set_experience_filter(page: Page, experience: float) -> None:
    """
    Set Naukri's experience slider to the given year using keyboard arrow keys.

    rc-slider supports keyboard control when focused:
      Home  → jump to minimum (0)
      ArrowRight → +1 year per press

    Args:
        experience: Desired experience in years (e.g. 1.0, 1.5 → rounded to 1).
    """
    try:
        handle = page.locator(_SLIDER_HANDLE).first
        if handle.count() == 0:
            print("[search] Experience slider not found — skipping filter.")
            return

        # Naukri's slider is integer-only; round to nearest whole year
        exp_years = max(_SLIDER_MIN, min(_SLIDER_MAX, round(experience)))

        handle.scroll_into_view_if_needed()
        handle.click()                          # focus the handle
        page.wait_for_timeout(300)

        handle.press("Home")                    # reset to 0
        page.wait_for_timeout(200)

        for _ in range(exp_years):              # step right once per year
            handle.press("ArrowRight")

        page.wait_for_timeout(1500)             # let results reload
        print(f"[search] Experience filter set to {exp_years} year(s).")

    except Exception as e:  # noqa: BLE001
        print(f"[search] Could not set experience slider: {e}")


# ── Pagination ───────────────────────────────────────────────────────────────

_NEXT_SELECTORS = [
    "a:has-text('Next')",
    "button:has-text('Next')",
    "a[aria-label='Next']",
    ".pagination-wrapper a[class*='next']",
]


def _go_to_next_page(page: Page) -> bool:
    """Click the Next button if present. Returns True if navigation happened."""
    for sel in _NEXT_SELECTORS:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible():
            loc.click()
            page.wait_for_timeout(2500)
            return True
    return False


# ── Main iterator ────────────────────────────────────────────────────────────

def iter_job_cards(
    page: Page,
    max_cards: int = 200,
) -> Generator[dict, None, None]:
    """
    Yield job info dicts for every unique card found across all search pages.

    IMPORTANT: All card info is eagerly collected into plain dicts BEFORE any
    card is yielded. This prevents stale-locator errors when try_apply navigates
    away from the search page and back between yields.
    """
    seen_ids: set[str] = set()
    total_yielded = 0

    while total_yielded < max_cards:
        cards = _get_cards_locator(page)
        count = cards.count()
        if count == 0:
            print("[search] No job cards found on this page.")
            break

        print(f"[search] Found {count} job cards on current page.")

        # ── Eagerly snapshot ALL card info on this page into plain dicts ──
        # Must be done before any yield so we never hold a live locator
        # across a page navigation.
        page_infos: list[dict] = []
        for idx in range(count):
            try:
                card = cards.nth(idx)
                info = get_job_info(card)
                jid  = info["job_id"]
                if jid in seen_ids:
                    continue
                seen_ids.add(jid)
                page_infos.append(info)
            except Exception as e:  # noqa: BLE001
                print(f"[search] Skipping card {idx} (read error: {e})")

        if not page_infos:
            break

        # ── Now yield the snapshots — safe even if the page navigates ──
        for info in page_infos:
            if total_yielded >= max_cards:
                return
            total_yielded += 1
            yield info

        if not _go_to_next_page(page):
            break
