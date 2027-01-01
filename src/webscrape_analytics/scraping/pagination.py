"""Pagination module.

Responsibility:
    Navigate all permitted catalogue pages starting from an entry URL while
    avoiding infinite loops, respecting domain boundaries and optional page
    limits, handling failed pages gracefully, and tracking processing status.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from webscrape_analytics.scraping.client import (
    HttpClient,
    HttpClientError,
    RobotsDisallowedError,
)
from webscrape_analytics.scraping.extractor import extract_books_from_listing
from webscrape_analytics.scraping.parser import find_next_page_href, parse_html

logger = logging.getLogger(__name__)


def normalize_url(url: str) -> str:
    """Normalize a URL by removing fragments and lowercasing scheme and host."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ""))


def get_next_page_url(soup: BeautifulSoup, current_url: str) -> str | None:
    """Return the absolute URL of the next listing page, or None on the last page."""
    href = find_next_page_href(soup)
    if not href or not href.strip():
        return None
    next_url = urljoin(current_url, href.strip())
    return normalize_url(next_url)


@dataclass(slots=True)
class PaginationResult:
    """Summary of a paginated crawl across catalogue listing pages."""

    records: list[dict[str, Any]] = field(default_factory=list)
    pages_processed: list[str] = field(default_factory=list)
    failed_pages: dict[str, str] = field(default_factory=dict)
    skipped_pages: dict[str, str] = field(default_factory=dict)
    extraction_errors: list[str] = field(default_factory=list)
    stop_reason: str = "completed"


def paginate_catalogue(
    client: HttpClient,
    start_url: str,
    *,
    max_pages: int | None = None,
    parser: str = "lxml",
    page_extractor: Callable[[BeautifulSoup, str], list[dict[str, Any]]] | None = None,
) -> PaginationResult:
    """Traverse permitted listing pages starting at `start_url` and collect records.

    Safeguards:
        - Tracks normalized visited URLs to prevent infinite loops.
        - Restricts navigation to the starting origin (`scheme://netloc`).
        - Enforces optional `max_pages` limit.
        - Captures `RobotsDisallowedError`, `HttpClientError`, and extraction
          errors without crashing, recording every outcome on `PaginationResult`.
    """
    if max_pages is not None and max_pages < 1:
        raise ValueError(f"max_pages must be >= 1 or None, got {max_pages}")

    result = PaginationResult()
    visited: set[str] = set()
    start_normalized = normalize_url(start_url)
    start_parts = urlsplit(start_normalized)
    allowed_origin = (start_parts.scheme, start_parts.netloc)

    current_url: str | None = start_normalized

    while current_url is not None:
        if max_pages is not None and len(result.pages_processed) >= max_pages:
            result.stop_reason = "max_pages_reached"
            logger.info("Reached max_pages=%d; stopping pagination.", max_pages)
            break

        if current_url in visited:
            result.stop_reason = "loop_detected"
            logger.warning("Detected pagination loop at %s; stopping.", current_url)
            break

        current_parts = urlsplit(current_url)
        if (current_parts.scheme, current_parts.netloc) != allowed_origin:
            result.skipped_pages[current_url] = "cross_origin"
            result.stop_reason = "cross_origin_link"
            logger.warning("Refusing cross-origin pagination link: %s", current_url)
            break

        visited.add(current_url)

        try:
            html = client.get(current_url)
        except RobotsDisallowedError as exc:
            result.skipped_pages[current_url] = str(exc)
            result.stop_reason = "robots_disallowed"
            logger.warning("Skipping disallowed page %s: %s", current_url, exc)
            break
        except HttpClientError as exc:
            result.failed_pages[current_url] = str(exc)
            result.stop_reason = "fetch_failed"
            logger.error("Failed to fetch page %s: %s", current_url, exc)
            break

        soup = parse_html(html, parser=parser)
        try:
            if page_extractor is not None:
                page_records = page_extractor(soup, current_url)
            else:
                page_records = extract_books_from_listing(
                    soup,
                    current_url,
                    errors=result.extraction_errors,
                )
        except Exception as exc:
            error_msg = f"Failed to extract records from {current_url}: {exc}"
            logger.exception(error_msg)
            result.failed_pages[current_url] = error_msg
            result.extraction_errors.append(error_msg)
            # Still attempt to advance to the next page so one bad page doesn't hide the rest.
            next_url = get_next_page_url(soup, current_url)
            current_url = next_url
            continue

        result.records.extend(page_records)
        result.pages_processed.append(current_url)
        logger.info(
            "Processed page %d (%s): collected %d records (total=%d).",
            len(result.pages_processed),
            current_url,
            len(page_records),
            len(result.records),
        )

        next_url = get_next_page_url(soup, current_url)
        if next_url is None:
            result.stop_reason = "completed"
            logger.info("No next-page link found after %s; pagination complete.", current_url)
        current_url = next_url

    return result
