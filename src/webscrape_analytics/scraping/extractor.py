"""Record extraction module.

Responsibility:
    Extract title, price, rating, availability, category, and product URL
    (plus optional detail-page metadata) from parsed BeautifulSoup HTML,
    returning consistent Python dictionaries while reusing shared conversion
    helpers from `webscrape_analytics.processing.cleaner`.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from webscrape_analytics.processing.cleaner import clean_price, clean_rating, clean_text
from webscrape_analytics.scraping.parser import (
    extract_breadcrumb_category,
    extract_page_heading,
    extract_product_description,
    extract_product_table,
    find_book_cards,
    safe_select_attr,
    safe_select_one,
    safe_select_text,
)

logger = logging.getLogger(__name__)

_DEFAULT_LISTING_CATEGORY = "All products"
_RATING_CLASS_WORDS = frozenset({"one", "two", "three", "four", "five"})


class ExtractionError(ValueError):
    """Raised when extracting required data from an HTML element fails in strict mode."""


def _parse_rating_from_element(parent: BeautifulSoup | Tag, context: str) -> int | None:
    """Extract and convert a `star-rating <Word>` CSS class into an integer (1-5)."""
    rating_el = safe_select_one(parent, "p.star-rating")
    if rating_el is None:
        logger.warning("Missing star-rating element (%s).", context)
        return None

    classes = rating_el.get("class")
    class_list = classes if isinstance(classes, list) else []
    rating_word = next((cls for cls in class_list if cls.lower() in _RATING_CLASS_WORDS), None)
    if rating_word is None:
        logger.warning("Star-rating element has unrecognized classes %r (%s).", class_list, context)
        return None

    try:
        return clean_rating(rating_word)
    except ValueError as exc:
        logger.error("Failed to convert rating %r (%s): %s", rating_word, context, exc)
        return None


def _parse_price_from_selector(
    parent: BeautifulSoup | Tag,
    selector: str,
    context: str,
) -> float | None:
    """Extract and convert a price element into a numeric float."""
    raw_price = safe_select_text(parent, selector)
    if raw_price is None:
        logger.warning("Missing price element '%s' (%s).", selector, context)
        return None

    try:
        return clean_price(raw_price)
    except ValueError as exc:
        logger.error("Failed to convert price %r (%s): %s", raw_price, context, exc)
        return None


def _resolve_listing_category(soup: BeautifulSoup, category: str | None) -> str | None:
    """Determine the listing category from an explicit override or page heading."""
    if category is not None:
        cleaned = clean_text(category)
        return cleaned or None
    heading = extract_page_heading(soup)
    if heading is None:
        return None
    cleaned_heading = clean_text(heading)
    return cleaned_heading or _DEFAULT_LISTING_CATEGORY


def _build_record_dict(
    *,
    title: str | None,
    price: float | None,
    rating: int | None,
    availability: str | None,
    category: str | None,
    product_url: str | None,
) -> dict[str, Any]:
    """Build a consistent dictionary shape for extracted book records."""
    return {
        "title": title,
        "price": price,
        "rating": rating,
        "availability": availability,
        "category": category,
        "product_url": product_url,
    }


def extract_book_from_card(
    card: Tag,
    page_url: str,
    *,
    category: str | None = None,
    card_index: int | None = None,
) -> dict[str, Any]:
    """Extract a single book dictionary from a listing card (`article.product_pod`)."""
    context = f"page={page_url}" + (f", card={card_index}" if card_index is not None else "")

    raw_title = safe_select_attr(card, "h3 > a", "title") or safe_select_text(card, "h3 > a")
    title = clean_text(raw_title) if raw_title is not None else None
    if not title:
        logger.warning("Missing book title (%s).", context)

    raw_href = safe_select_attr(card, "h3 > a", "href")
    product_url = urljoin(page_url, raw_href.strip()) if raw_href and raw_href.strip() else None
    if product_url is None:
        logger.warning("Missing product URL (%s).", context)

    price = _parse_price_from_selector(card, "p.price_color", context)
    rating = _parse_rating_from_element(card, context)

    raw_availability = safe_select_text(card, "p.instock.availability") or safe_select_text(
        card, "p.availability"
    )
    availability = clean_text(raw_availability) if raw_availability is not None else None
    if not availability:
        logger.warning("Missing availability text (%s).", context)

    cleaned_category = clean_text(category) if category is not None else None

    return _build_record_dict(
        title=title or None,
        price=price,
        rating=rating,
        availability=availability or None,
        category=cleaned_category or None,
        product_url=product_url,
    )


def extract_books_from_listing(
    soup: BeautifulSoup,
    page_url: str,
    *,
    category: str | None = None,
    strict: bool = False,
    errors: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Extract book dictionaries from all cards on a catalogue listing page."""
    cards = find_book_cards(soup)
    if not cards:
        message = f"No book cards found on listing page: {page_url}"
        logger.warning(message)
        if errors is not None:
            errors.append(message)
        return []

    resolved_category = _resolve_listing_category(soup, category)
    records: list[dict[str, Any]] = []

    for index, card in enumerate(cards):
        try:
            record = extract_book_from_card(
                card,
                page_url,
                category=resolved_category,
                card_index=index,
            )
            records.append(record)
        except Exception as exc:
            message = f"Failed extracting card {index} on {page_url}: {exc}"
            logger.exception(message)
            if errors is not None:
                errors.append(message)
            if strict:
                raise ExtractionError(message) from exc

    logger.info("Extracted %d book record(s) from %s", len(records), page_url)
    return records


def extract_book_details(soup: BeautifulSoup, product_url: str) -> dict[str, Any]:
    """Extract full book attributes (including table metadata) from a product page."""
    context = f"product_url={product_url}"
    table = extract_product_table(soup)

    raw_title = safe_select_text(soup, "div.product_main h1")
    title = clean_text(raw_title) if raw_title is not None else None
    if not title:
        logger.warning("Missing product title (%s).", context)

    price = _parse_price_from_selector(soup, "p.price_color", context)
    rating = _parse_rating_from_element(soup, context)

    raw_availability = safe_select_text(soup, "p.instock.availability") or table.get("Availability")
    availability = clean_text(raw_availability) if raw_availability is not None else None

    raw_category = extract_breadcrumb_category(soup)
    category = clean_text(raw_category) if raw_category is not None else None

    raw_description = extract_product_description(soup)
    description = clean_text(raw_description) if raw_description is not None else None

    upc = clean_text(table.get("UPC")) or None
    num_reviews_raw = clean_text(table.get("Number of reviews")) or None

    record = _build_record_dict(
        title=title or None,
        price=price,
        rating=rating,
        availability=availability or None,
        category=category or None,
        product_url=product_url,
    )
    record.update(
        {
            "upc": upc,
            "description": description,
            "num_reviews": num_reviews_raw,
        }
    )
    return record
