"""Unit tests for `webscrape_analytics.processing.validator`."""

from __future__ import annotations

import pytest

from webscrape_analytics.models import BookRecord
from webscrape_analytics.processing.validator import validate_record, validate_records


def _valid_book() -> BookRecord:
    return BookRecord(
        product_id="slug:a-light-in-the-attic_1000",
        title="A Light in the Attic",
        price_gbp=51.77,
        rating=3,
        availability="in_stock",
        in_stock=True,
        stock_count=22,
        category="Poetry",
        product_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        extracted_at="2027-01-01T15:30:00+00:00",
        num_reviews=0,
    )


@pytest.mark.unit
def test_validate_record_accepts_valid_book() -> None:
    result = validate_record(_valid_book())
    assert result.is_valid is True
    assert result.errors == []


@pytest.mark.unit
def test_validate_record_reports_all_invalid_fields() -> None:
    bad = BookRecord(
        product_id="",
        title="   ",
        price_gbp=-1.0,
        rating=6,
        availability="unknown",
        in_stock=False,
        stock_count=-2,
        category="",
        product_url="not-a-url",
        extracted_at="not-a-timestamp",
        num_reviews=-5,
    )
    result = validate_record(bad)
    assert result.is_valid is False
    error_text = " ".join(result.errors)
    for field_name in (
        "product_id",
        "title",
        "category",
        "price_gbp",
        "rating",
        "availability",
        "stock_count",
        "num_reviews",
        "product_url",
        "extracted_at",
    ):
        assert field_name in error_text


@pytest.mark.unit
def test_validate_records_splits_valid_and_invalid() -> None:
    good = _valid_book()
    bad = _valid_book()
    bad.price_gbp = -10.0

    valid, invalid = validate_records([good, bad])
    assert len(valid) == 1
    assert len(invalid) == 1
    assert not invalid[0][1].is_valid
