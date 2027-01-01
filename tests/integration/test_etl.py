"""Integration tests for `webscrape_analytics.pipeline.etl`."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from webscrape_analytics.config import Settings
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS, run_etl
from webscrape_analytics.scraping.client import HttpClient


@pytest.mark.integration
def test_run_etl_connects_mocked_extraction_cleaning_and_validation(
    listing_page_1_html: str,
    listing_page_2_html: str,
) -> None:
    client = MagicMock(spec=HttpClient)
    pages = {
        "https://books.toscrape.com/index.html": listing_page_1_html,
        "https://books.toscrape.com/catalogue/page-2.html": listing_page_2_html,
    }
    client.get.side_effect = lambda url: pages[url]

    settings = Settings(base_url="https://books.toscrape.com/index.html")
    result = run_etl(settings, client=client, extracted_at="2027-01-01T15:30:00+00:00")

    assert result.stop_reason == "completed"
    assert len(result.pages_processed) == 2
    assert result.total_extracted == 4
    assert len(result.valid_records) == 4
    assert result.invalid_records == []
    assert result.duplicate_count == 0

    counts = result.summary_counts()
    assert counts["valid_records"] == 4
    assert counts["pages_processed"] == 2

    df = result.to_dataframe()
    assert list(df.columns) == list(BOOK_DATAFRAME_COLUMNS)
    assert len(df) == 4
    assert set(df["availability"]) == {"in_stock", "out_of_stock"}
    assert df["price_gbp"].dtype.kind == "f"
    assert df["rating"].between(1, 5).all()
    assert all(datetime.fromisoformat(ts) for ts in df["extracted_at"])


@pytest.mark.integration
def test_run_etl_handles_mixed_valid_invalid_and_duplicate_records(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw_records = [
        {
            "title": "  Valid   Book ",
            "price": "£20.50",
            "rating": "Four",
            "availability": "In stock (10 available)",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/valid_1/index.html",
        },
        {
            "title": "Valid Book Duplicate",
            "price": "£20.50",
            "rating": "Four",
            "availability": "In stock (10 available)",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/valid_1/index.html#ref",
        },
        {
            "title": "",
            "price": "£15.00",
            "rating": "Three",
            "availability": "In stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/missing-title_2/index.html",
        },
        {
            "title": "Bad Price",
            "price": "N/A",
            "rating": "Three",
            "availability": "In stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/bad-price_3/index.html",
        },
        {
            "title": "Bad Rating",
            "price": "£12.00",
            "rating": 9,
            "availability": "In stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/bad-rating_4/index.html",
        },
    ]

    result = run_etl(Settings(), raw_records=raw_records)

    assert result.stop_reason == "provided_records"
    assert result.total_extracted == 5
    assert len(result.valid_records) == 1
    assert result.duplicate_count == 1
    assert len(result.invalid_records) == 3
    assert result.valid_records[0].title == "Valid Book"
    assert datetime.fromisoformat(result.valid_records[0].extracted_at)
    assert "failed validation" in caplog.text
    assert "failed cleaning" in caplog.text


@pytest.mark.integration
def test_run_etl_handles_empty_dataset() -> None:
    result = run_etl(Settings(), raw_records=[])
    assert result.total_extracted == 0
    assert result.valid_records == []
    assert result.invalid_records == []
    assert result.duplicate_count == 0

    df = result.to_dataframe()
    assert df.empty
    assert list(df.columns) == list(BOOK_DATAFRAME_COLUMNS)
