"""Unit tests for `webscrape_analytics.scraping.extractor` using local HTML fixtures."""

from __future__ import annotations

import pytest

from webscrape_analytics.scraping.extractor import (
    extract_book_details,
    extract_books_from_listing,
)
from webscrape_analytics.scraping.parser import parse_html


@pytest.mark.unit
def test_extract_books_from_listing_page_1(listing_page_1_html: str) -> None:
    soup = parse_html(listing_page_1_html)
    records = extract_books_from_listing(soup, "https://books.toscrape.com/index.html")

    assert len(records) == 3
    assert set(records[0].keys()) == {
        "title",
        "price",
        "rating",
        "availability",
        "category",
        "product_url",
    }

    assert records[0] == {
        "title": "A Light in the Attic",
        "price": 51.77,
        "rating": 3,
        "availability": "In stock",
        "category": "All products",
        "product_url": "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
    }
    assert records[1]["title"] == "Tipping the Velvet"
    assert records[1]["price"] == 53.74
    assert records[1]["rating"] == 5
    assert records[1]["availability"] == "In stock (20 available)"
    assert records[2]["rating"] == 1
    assert records[2]["availability"] == "Out of stock"


@pytest.mark.unit
def test_extract_books_resolves_nested_relative_urls(listing_page_2_html: str) -> None:
    soup = parse_html(listing_page_2_html)
    records = extract_books_from_listing(soup, "https://books.toscrape.com/catalogue/page-2.html")

    assert len(records) == 1
    assert records[0]["category"] == "Travel"
    assert (
        records[0]["product_url"]
        == "https://books.toscrape.com/catalogue/its-only-the-himalayas_981/index.html"
    )


@pytest.mark.unit
def test_extract_books_logs_missing_and_invalid_fields(
    listing_missing_fields_html: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    soup = parse_html(listing_missing_fields_html)
    records = extract_books_from_listing(soup, "https://books.toscrape.com/catalogue/page-3.html")

    assert len(records) == 2
    bad_record, good_record = records
    assert bad_record["title"] == "Book Without Href"
    assert bad_record["price"] is None
    assert bad_record["rating"] is None
    assert bad_record["product_url"] is None
    assert bad_record["availability"] is None
    assert "Missing product URL" in caplog.text
    assert "Failed to convert price" in caplog.text

    assert good_record["title"] == "Good Book"
    assert good_record["price"] == 12.5
    assert good_record["rating"] == 2
    assert good_record["product_url"] == "https://books.toscrape.com/catalogue/good-book_101/index.html"


@pytest.mark.unit
def test_extract_books_records_error_when_no_cards_found() -> None:
    soup = parse_html("<html><body><p>Empty catalogue</p></body></html>")
    errors: list[str] = []
    records = extract_books_from_listing(
        soup,
        "https://books.toscrape.com/empty.html",
        errors=errors,
    )
    assert records == []
    assert len(errors) == 1
    assert "No book cards found" in errors[0]


@pytest.mark.unit
def test_extract_book_details(product_detail_html: str) -> None:
    soup = parse_html(product_detail_html)
    product_url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    detail = extract_book_details(soup, product_url)

    assert detail["title"] == "A Light in the Attic"
    assert detail["price"] == 51.77
    assert detail["rating"] == 3
    assert detail["availability"] == "In stock (22 available)"
    assert detail["category"] == "Poetry"
    assert detail["product_url"] == product_url
    assert detail["upc"] == "a897fe39b1053632"
    assert detail["num_reviews"] == "0"
    assert detail["description"] == "It's hard to imagine a world without A Light in the Attic."


@pytest.mark.unit
def test_extract_books_strict_mode_raises_on_card_error(
    listing_page_1_html: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from webscrape_analytics.scraping import extractor

    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise RuntimeError("card parse exploded")

    monkeypatch.setattr(extractor, "extract_book_from_card", boom)
    soup = parse_html(listing_page_1_html)

    with pytest.raises(extractor.ExtractionError, match="card parse exploded"):
        extract_books_from_listing(soup, "https://books.toscrape.com/index.html", strict=True)


@pytest.mark.unit
def test_extract_book_handles_missing_price_and_rating_elements(
    caplog: pytest.LogCaptureFixture,
) -> None:
    minimal_html = """
    <html><body>
        <h1>Sparse</h1>
        <article class="product_pod">
            <h3><a href="sparse_1/index.html" title="Sparse Book">Sparse Book</a></h3>
        </article>
    </body></html>
    """
    soup = parse_html(minimal_html)
    records = extract_books_from_listing(soup, "https://books.toscrape.com/index.html")
    assert len(records) == 1
    assert records[0]["price"] is None
    assert records[0]["rating"] is None
    assert "Missing price element" in caplog.text
    assert "Missing star-rating element" in caplog.text
