"""Unit tests for `webscrape_analytics.scraping.parser` using local HTML fixtures."""

from __future__ import annotations

import pytest

from webscrape_analytics.scraping.parser import (
    extract_breadcrumb_category,
    extract_page_heading,
    extract_product_description,
    extract_product_table,
    find_book_cards,
    find_next_page_href,
    parse_html,
    safe_select_attr,
    safe_select_text,
)


@pytest.mark.unit
def test_parse_html_rejects_non_string() -> None:
    with pytest.raises(TypeError, match="Expected HTML string"):
        parse_html(None)  # type: ignore[arg-type]


@pytest.mark.unit
def test_parse_html_handles_empty_string_with_warning(caplog: pytest.LogCaptureFixture) -> None:
    soup = parse_html("   ")
    assert find_book_cards(soup) == []
    assert "empty HTML" in caplog.text


@pytest.mark.unit
def test_find_book_cards_and_next_link(
    listing_page_1_html: str,
    listing_page_2_html: str,
) -> None:
    soup1 = parse_html(listing_page_1_html)
    cards = find_book_cards(soup1)
    assert len(cards) == 3
    assert find_next_page_href(soup1) == "catalogue/page-2.html"
    assert extract_page_heading(soup1) == "All products"

    soup2 = parse_html(listing_page_2_html)
    assert len(find_book_cards(soup2)) == 1
    assert find_next_page_href(soup2) is None
    assert extract_page_heading(soup2) == "Travel"


@pytest.mark.unit
def test_product_detail_helpers(product_detail_html: str) -> None:
    soup = parse_html(product_detail_html)
    assert extract_breadcrumb_category(soup) == "Poetry"
    assert extract_product_description(soup) == (
        "It's hard to imagine a world without A Light in the Attic."
    )
    table = extract_product_table(soup)
    assert table["UPC"] == "a897fe39b1053632"
    assert table["Number of reviews"] == "0"


@pytest.mark.unit
def test_safe_helpers_handle_missing_elements() -> None:
    soup = parse_html("<html><body><p>Hello</p></body></html>")
    assert safe_select_text(soup, "div.missing") is None
    assert safe_select_attr(soup, "a.missing", "href") is None
    assert extract_breadcrumb_category(soup) is None
    assert extract_product_description(soup) is None
    assert extract_product_table(soup) == {}
    assert extract_page_heading(soup) is None
