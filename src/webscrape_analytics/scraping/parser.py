"""HTML parsing module using BeautifulSoup.

Responsibility:
    Convert raw HTML strings into navigable BeautifulSoup document trees and
    expose reusable helpers that safely query page elements.
"""

from __future__ import annotations

import logging

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

DEFAULT_HTML_PARSER = "lxml"


def parse_html(html: str, parser: str = DEFAULT_HTML_PARSER) -> BeautifulSoup:
    """Parse an HTML string into a BeautifulSoup document."""
    if not isinstance(html, str):
        raise TypeError(f"Expected HTML string, got {type(html).__name__}")
    if not html.strip():
        logger.warning("Received empty HTML document to parse.")
    return BeautifulSoup(html, parser)


def safe_select_one(parent: BeautifulSoup | Tag, selector: str) -> Tag | None:
    """Return the first matching element for a CSS selector, or None if missing."""
    return parent.select_one(selector)


def safe_select_attr(
    parent: BeautifulSoup | Tag,
    selector: str,
    attribute: str,
) -> str | None:
    """Return a string attribute value from the first matching element, or None."""
    element = safe_select_one(parent, selector)
    if element is None:
        return None
    raw_value = element.get(attribute)
    if isinstance(raw_value, list):
        return " ".join(str(item) for item in raw_value)
    if raw_value is None:
        return None
    return str(raw_value)


def safe_select_text(parent: BeautifulSoup | Tag, selector: str) -> str | None:
    """Return stripped text from the first matching element, or None if missing."""
    element = safe_select_one(parent, selector)
    if element is None:
        return None
    return element.get_text(" ", strip=True)


def find_book_cards(soup: BeautifulSoup) -> list[Tag]:
    """Return all book card elements (`article.product_pod`) on a listing page."""
    return list(soup.select("article.product_pod"))


def find_next_page_href(soup: BeautifulSoup) -> str | None:
    """Return the raw `href` of the pagination next-page link, or None."""
    return safe_select_attr(soup, "li.next > a", "href")


def extract_page_heading(soup: BeautifulSoup) -> str | None:
    """Return the main heading (`div.page-header h1`) text, or None."""
    return safe_select_text(soup, "div.page-header h1")


def extract_breadcrumb_category(soup: BeautifulSoup) -> str | None:
    """Extract the category name from a product page breadcrumb trail."""
    items = soup.select("ul.breadcrumb li")
    # Expected Books to Scrape breadcrumb: Home > Books > <Category> > <Book Title>
    if len(items) < 3:
        return None
    return items[-2].get_text(" ", strip=True) or None


def extract_product_description(soup: BeautifulSoup) -> str | None:
    """Extract the product description paragraph following `#product_description`."""
    marker = safe_select_one(soup, "#product_description")
    if marker is None:
        return None
    sibling = marker.find_next_sibling("p")
    if not isinstance(sibling, Tag):
        return None
    return sibling.get_text(" ", strip=True) or None


def extract_product_table(soup: BeautifulSoup) -> dict[str, str]:
    """Parse key/value pairs from the product information table."""
    details: dict[str, str] = {}
    for row in soup.select("table.table-striped tr"):
        header = row.find("th")
        value = row.find("td")
        if isinstance(header, Tag) and isinstance(value, Tag):
            key = header.get_text(" ", strip=True)
            val = value.get_text(" ", strip=True)
            if key:
                details[key] = val
    return details
