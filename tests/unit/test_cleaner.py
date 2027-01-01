"""Unit tests for `webscrape_analytics.processing.cleaner`."""

from __future__ import annotations

import pytest

from webscrape_analytics.processing.cleaner import (
    AVAILABILITY_IN_STOCK,
    AVAILABILITY_OUT_OF_STOCK,
    AVAILABILITY_UNKNOWN,
    build_product_id,
    clean_price,
    clean_rating,
    clean_record,
    clean_text,
    parse_availability,
    transform_records,
)


@pytest.mark.unit
def test_clean_text_collapses_whitespace() -> None:
    assert clean_text("  Hello   \n\t World  ") == "Hello World"
    assert clean_text(None) == ""


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("£51.77", 51.77),
        ("Â£53.74", 53.74),
        ("  $1,234.50 ", 1234.5),
        (19, 19.0),
        (12.345, 12.35),
    ],
)
def test_clean_price_valid_values(raw: str | int | float, expected: float) -> None:
    assert clean_price(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize("raw", [None, "", "free", "-5.00", float("nan"), True])
def test_clean_price_rejects_invalid_values(raw: object) -> None:
    with pytest.raises(ValueError):
        clean_price(raw)  # type: ignore[arg-type]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("One", 1),
        ("two", 2),
        ("star-rating Three", 3),
        ("4", 4),
        (5, 5),
    ],
)
def test_clean_rating_valid_values(raw: str | int, expected: int) -> None:
    assert clean_rating(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize("raw", [None, "", "Zero", 0, 6, "unknown", False])
def test_clean_rating_rejects_invalid_values(raw: object) -> None:
    with pytest.raises(ValueError):
        clean_rating(raw)  # type: ignore[arg-type]


@pytest.mark.unit
def test_parse_availability_standardizes_values() -> None:
    assert parse_availability("In stock (22 available)") == (AVAILABILITY_IN_STOCK, True, 22)
    assert parse_availability("  In   stock ") == (AVAILABILITY_IN_STOCK, True, 0)
    assert parse_availability("Out of stock") == (AVAILABILITY_OUT_OF_STOCK, False, 0)
    assert parse_availability("Backordered soon") == (AVAILABILITY_UNKNOWN, False, 0)
    assert parse_availability(None) == (AVAILABILITY_UNKNOWN, False, 0)


@pytest.mark.unit
def test_build_product_id_prefers_upc_then_slug() -> None:
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    assert build_product_id(url, upc="A897FE39") == "upc:a897fe39"
    assert build_product_id(url) == "slug:a-light-in-the-attic_1000"


@pytest.mark.unit
def test_clean_record_preserves_url_and_adds_timestamp() -> None:
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    record = clean_record(
        {
            "title": "  A Light   in the Attic  ",
            "price": "£51.77",
            "rating": "Three",
            "availability": "In stock (22 available)",
            "category": "  Poetry ",
            "product_url": url,
        },
        extracted_at="2027-01-01T15:30:00+00:00",
    )

    assert record.product_id == "slug:a-light-in-the-attic_1000"
    assert record.title == "A Light in the Attic"
    assert record.price_gbp == 51.77
    assert record.rating == 3
    assert record.availability == AVAILABILITY_IN_STOCK
    assert record.in_stock is True
    assert record.stock_count == 22
    assert record.category == "Poetry"
    assert record.product_url == url
    assert record.extracted_at == "2027-01-01T15:30:00+00:00"


@pytest.mark.unit
def test_transform_records_deduplicates_and_separates_invalid() -> None:
    raw = [
        {
            "title": "Book A",
            "price": "£10.00",
            "rating": "Four",
            "availability": "In stock (5 available)",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/book-a_1/index.html",
        },
        {
            "title": "Book A Duplicate",
            "price": "£10.00",
            "rating": "Four",
            "availability": "In stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/book-a_1/index.html",
        },
        {
            "title": "Broken Book",
            "price": "invalid",
            "rating": "Two",
            "availability": "In stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/broken_2/index.html",
        },
    ]

    result = transform_records(raw, extracted_at="2027-01-01T15:30:00+00:00")

    assert result.total_input == 3
    assert len(result.valid_records) == 1
    assert result.duplicate_count == 1
    assert len(result.invalid_records) == 1
    assert result.valid_records[0].title == "Book A"


@pytest.mark.unit
def test_transform_records_empty_dataset() -> None:
    result = transform_records([])
    assert result.total_input == 0
    assert result.valid_records == []
    assert result.invalid_records == []
    assert result.duplicate_count == 0


@pytest.mark.unit
def test_transform_records_deduplicates_normalized_product_urls() -> None:
    raw = [
        {
            "title": "Travel Guide",
            "price": "£25.00",
            "rating": "Five",
            "availability": "In stock (3 available)",
            "category": "Travel",
            "product_url": "https://Books.ToScrape.com/catalogue/travel_10/index.html#top",
        },
        {
            "title": "Travel Guide Variant",
            "price": "£25.00",
            "rating": "Five",
            "availability": "In stock (3 available)",
            "category": "Travel",
            "product_url": "https://books.toscrape.com/catalogue/travel_10/index.html/",
        },
    ]
    result = transform_records(raw, extracted_at="2027-01-01T15:30:00+00:00")
    assert len(result.valid_records) == 1
    assert result.duplicate_count == 1
    assert result.invalid_records == []


@pytest.mark.unit
def test_transform_records_rejects_missing_title_bad_rating_and_malformed_entry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw = [
        {
            "title": "   ",
            "price": "£19.99",
            "rating": "Three",
            "availability": "In stock",
            "category": "Poetry",
            "product_url": "https://books.toscrape.com/catalogue/no-title_1/index.html",
        },
        {
            "title": "Bad Rating Book",
            "price": "£19.99",
            "rating": "Seven",
            "availability": "In stock",
            "category": "Poetry",
            "product_url": "https://books.toscrape.com/catalogue/bad-rating_2/index.html",
        },
        "not-a-record-dict",
    ]
    result = transform_records(raw, extracted_at="2027-01-01T15:30:00+00:00")  # type: ignore[arg-type]
    assert result.valid_records == []
    assert len(result.invalid_records) == 3
    assert "Missing or empty 'title'" in caplog.text
    assert "Unrecognized star rating" in caplog.text
    assert "Malformed record entry" in caplog.text
