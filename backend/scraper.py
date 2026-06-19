"""
Google Maps "Popular Times" scraper.

The popular-times histogram is embedded in the raw HTML of a Google Maps place
page inside a large JavaScript blob (historically ``window.APP_INITIALIZATION_STATE``).
Google changes the exact index path of this data fairly often, so instead of
hard-coding a path like ``data[6][84][0]`` we parse every JSON structure we can
find in the page and then *recursively pattern-match on the shape of the data*:

A "popular times" block is a list of up to 7 days, where each day looks like::

    [day_number, [ [hour, busyness_pct, ...], [hour, busyness_pct, ...], ... ], ...]

i.e. a day index followed by a list of hour entries, each starting with an hour
(0-23) and a busyness percentage (0-100). Matching on this shape means we keep
working even when Google reshuffles the surrounding arrays.
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional

import httpx

# Day numbering inside Google's data is 1-based starting on Sunday
# (1 = Sunday ... 7 = Saturday). We normalise everything to a Monday-first
# week for display, which is the common heatmap convention.
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
}

# A consent cookie avoids the EU consent interstitial that hides the data.
_COOKIES = {"CONSENT": "YES+cb.20210720-07-p0.en+FX+410"}


class ScrapeError(Exception):
    """Base error for anything that goes wrong while scraping."""


class RateLimited(ScrapeError):
    """Google answered with a 429 / captcha / consent wall."""


class PopularTimesNotFound(ScrapeError):
    """The page loaded fine but contained no popular-times data."""


# --------------------------------------------------------------------------- #
# Fetching
# --------------------------------------------------------------------------- #
def _build_url(query: str) -> str:
    """Turn whatever the user pasted into a fetchable Google Maps URL."""
    query = query.strip()
    if query.startswith("http://") or query.startswith("https://"):
        return query
    # Treat as a free-text place name / search.
    return "https://www.google.com/maps/search/" + httpx.QueryParams({"q": query}).get("q", query).replace(" ", "+")


def fetch_html(query: str, timeout: float = 20.0) -> tuple[str, str]:
    """
    Resolve short links / search terms and return ``(final_url, html)``.

    Raises :class:`RateLimited` on 429 / consent walls and :class:`ScrapeError`
    on other transport failures.
    """
    url = _build_url(query)
    try:
        with httpx.Client(
            headers=_BROWSER_HEADERS,
            cookies=_COOKIES,
            follow_redirects=True,
            timeout=timeout,
        ) as client:
            # Ask for the English / US version so the labels are predictable.
            resp = client.get(url, params={"hl": "en", "gl": "us"})
    except httpx.HTTPError as exc:  # network / DNS / timeout
        raise ScrapeError(f"Could not reach Google Maps: {exc}") from exc

    if resp.status_code == 429:
        raise RateLimited(
            "Google Maps is rate limiting requests (HTTP 429). "
            "Please wait a minute and try again."
        )
    if resp.status_code >= 400:
        raise ScrapeError(
            f"Google Maps returned HTTP {resp.status_code}. "
            "The URL may be invalid or temporarily blocked."
        )

    html = resp.text
    lowered = html[:5000].lower()
    if "consent.google.com" in str(resp.url) or "before you continue to google" in lowered:
        raise RateLimited(
            "Google served a consent / captcha wall instead of the place page."
        )
    return str(resp.url), html


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _extract_json_blobs(html: str) -> list[Any]:
    """
    Pull every parseable JSON array/object out of the page.

    We grab the ``APP_INITIALIZATION_STATE`` blob plus any other large array
    literals, then also descend into embedded ``)]}'``-prefixed JSON strings
    that Google stores inside those arrays.
    """
    blobs: list[Any] = []

    # 1. The main initialization blob: window.APP_INITIALIZATION_STATE=[...];
    for m in re.finditer(r"APP_INITIALIZATION_STATE\s*=\s*(\[)", html):
        parsed = _parse_balanced(html, m.start(1))
        if parsed is not None:
            blobs.append(parsed)

    # 2. Any other very large array literals in inline scripts (best effort).
    if not blobs:
        for m in re.finditer(r"window\.APP_OPTIONS\s*=\s*(\[)", html):
            parsed = _parse_balanced(html, m.start(1))
            if parsed is not None:
                blobs.append(parsed)

    # 3. Descend into embedded ")]}'" JSON strings stored inside the blobs.
    expanded: list[Any] = []
    for blob in blobs:
        expanded.append(blob)
        for s in _iter_strings(blob):
            stripped = s.lstrip()
            if stripped.startswith(")]}'"):
                payload = stripped[stripped.find("\n") + 1:] if "\n" in stripped else stripped[4:]
                try:
                    expanded.append(json.loads(payload))
                except (json.JSONDecodeError, ValueError):
                    pass
    return expanded


def _parse_balanced(text: str, open_idx: int) -> Optional[Any]:
    """Scan from an opening bracket to its match and json.loads the slice."""
    depth = 0
    in_str = False
    escape = False
    for i in range(open_idx, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                snippet = text[open_idx : i + 1]
                try:
                    return json.loads(snippet)
                except (json.JSONDecodeError, ValueError):
                    return None
    return None


def _iter_strings(node: Any):
    """Yield every string contained anywhere in a nested list/dict."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for el in node:
            yield from _iter_strings(el)
    elif isinstance(node, dict):
        for el in node.values():
            yield from _iter_strings(el)


def _is_hour_entry(el: Any) -> bool:
    return (
        isinstance(el, list)
        and len(el) >= 2
        and isinstance(el[0], int)
        and 0 <= el[0] <= 23
        and isinstance(el[1], (int, float))
        and not isinstance(el[1], bool)
        and 0 <= el[1] <= 100
    )


def _looks_like_hour_list(lst: Any) -> bool:
    if not isinstance(lst, list) or len(lst) < 3:
        return False
    good = sum(1 for el in lst if _is_hour_entry(el))
    # Most entries must look like hour entries, and hours should be unique-ish.
    return good >= len(lst) - 1 and good >= 3


def _looks_like_day(d: Any) -> bool:
    if not isinstance(d, list) or len(d) < 2:
        return False
    if not (isinstance(d[0], int) and not isinstance(d[0], bool) and 0 <= d[0] <= 7):
        return False
    return any(_looks_like_hour_list(x) for x in d[1:])


def _hour_list_of_day(d: list) -> list:
    for x in d[1:]:
        if _looks_like_hour_list(x):
            return x
    return []


def _find_week_blocks(node: Any, results: list) -> None:
    """Recursively collect candidate 7-day popular-times containers."""
    if isinstance(node, list):
        if 2 <= len(node) <= 7 and all(_looks_like_day(d) for d in node):
            results.append(node)
        for el in node:
            _find_week_blocks(el, results)
    elif isinstance(node, dict):
        for el in node.values():
            _find_week_blocks(el, results)


def _normalise_week(block: list) -> list[list[int]]:
    """
    Convert a matched week block into a Monday-first 7x24 matrix of busyness %.

    Google numbers days 1-7 starting on Sunday; we remap to Monday-first.
    """
    # google_to_monday[ google_day_number ] -> index 0..6 (Mon..Sun)
    google_to_monday = {1: 6, 2: 0, 3: 1, 4: 2, 5: 3, 6: 4, 7: 5}

    matrix = [[0] * 24 for _ in range(7)]
    seen = set()
    for d in block:
        day_no = d[0]
        target = google_to_monday.get(day_no)
        if target is None or target in seen:
            # Fall back to source order if numbering is unexpected.
            target = next((i for i in range(7) if i not in seen), 0)
        seen.add(target)
        for el in _hour_list_of_day(d):
            hour, pct = int(el[0]), int(round(el[1]))
            matrix[target][hour] = max(0, min(100, pct))
    return matrix


def parse_popular_times(html: str) -> list[list[int]]:
    """Return a Monday-first 7x24 busyness matrix or raise PopularTimesNotFound."""
    candidates: list[list] = []
    for blob in _extract_json_blobs(html):
        _find_week_blocks(blob, candidates)

    if not candidates:
        raise PopularTimesNotFound(
            "No popular-times data found for this place. Many places (e.g. small "
            "businesses, parks, or anything without enough visit data) simply "
            "don't have it on Google Maps."
        )

    # Pick the richest candidate: most days, then most non-zero hour data.
    def score(block: list) -> tuple[int, int]:
        nonzero = 0
        for d in block:
            nonzero += sum(1 for el in _hour_list_of_day(d) if el[1] > 0)
        return (len(block), nonzero)

    best = max(candidates, key=score)
    matrix = _normalise_week(best)

    if not any(any(row) for row in matrix):
        raise PopularTimesNotFound("Popular-times data was found but is empty.")
    return matrix


def _extract_place_name(html: str) -> Optional[str]:
    m = re.search(r"<meta\s+content=\"([^\"]+)\"\s+itemprop=\"name\"", html)
    if m:
        return m.group(1)
    m = re.search(r"<title>([^<]+)</title>", html)
    if m:
        name = m.group(1).replace(" - Google Maps", "").strip()
        return name or None
    return None


def scrape_popular_times(query: str) -> dict:
    """High-level entry point used by the API."""
    final_url, html = fetch_html(query)
    matrix = parse_popular_times(html)
    return {
        "name": _extract_place_name(html) or "Unknown place",
        "url": final_url,
        "days": DAYS,
        "popular_times": matrix,  # 7 x 24, Monday-first, 0-100
    }
