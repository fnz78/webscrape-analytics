"""Unit tests for `webscrape_analytics.analytics.report`."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from webscrape_analytics.analytics.report import (
    format_text_report,
    generate_summary_report,
    save_report,
    save_text_report,
)
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS

TIMESTAMP = "2027-01-01T15:40:00+00:00"


def _sample_df() -> pd.DataFrame:
    rows = [
        {
            "product_id": "slug:a_1",
            "title": "Alpha Poetry",
            "price_gbp": 10.0,
            "rating": 5,
            "availability": "in_stock",
            "in_stock": True,
            "stock_count": 4,
            "category": "Poetry",
            "product_url": "https://books.toscrape.com/catalogue/a_1/index.html",
            "extracted_at": TIMESTAMP,
            "upc": "u1",
            "description": "Poem",
            "num_reviews": 1,
        },
        {
            "product_id": "slug:b_2",
            "title": "Beta Poetry",
            "price_gbp": 30.0,
            "rating": 3,
            "availability": "in_stock",
            "in_stock": True,
            "stock_count": 2,
            "category": "Poetry",
            "product_url": "https://books.toscrape.com/catalogue/b_2/index.html",
            "extracted_at": TIMESTAMP,
            "upc": None,
            "description": "   ",
            "num_reviews": 0,
        },
        {
            "product_id": "slug:c_3",
            "title": "Gamma Travel",
            "price_gbp": 50.0,
            "rating": 4,
            "availability": "out_of_stock",
            "in_stock": False,
            "stock_count": 0,
            "category": "Travel",
            "product_url": "https://books.toscrape.com/catalogue/c_3/index.html",
            "extracted_at": TIMESTAMP,
            "upc": "u3",
            "description": "Trip",
            "num_reviews": 2,
        },
        {
            "product_id": "slug:c_3",
            "title": "Gamma Travel Dup",
            "price_gbp": 50.0,
            "rating": 4,
            "availability": "out_of_stock",
            "in_stock": False,
            "stock_count": 0,
            "category": "Travel",
            "product_url": "https://books.toscrape.com/catalogue/c_3/index.html#dup",
            "extracted_at": TIMESTAMP,
            "upc": "u3",
            "description": "Trip",
            "num_reviews": 2,
        },
    ]
    return pd.DataFrame(rows, columns=list(BOOK_DATAFRAME_COLUMNS))


@pytest.mark.unit
def test_generate_summary_report_computes_all_metrics() -> None:
    report = generate_summary_report(
        _sample_df(),
        top_n=2,
        duplicates_removed=3,
        generated_at=TIMESTAMP,
    )

    assert report["generated_at"] == TIMESTAMP
    assert report["total_records"] == 4
    assert report["price_stats"] == {"count": 4, "average": 35.0, "min": 10.0, "max": 50.0}
    assert report["rating_stats"] == {"count": 4, "average": 4.0, "min": 3.0, "max": 5.0}
    assert report["availability_distribution"] == {"in_stock": 2, "out_of_stock": 2}
    assert report["category_distribution"] == {"Poetry": 2, "Travel": 2}

    expensive = report["most_expensive_books"]
    assert len(expensive) == 2
    assert expensive[0]["price_gbp"] == 50.0

    highest_rated = report["highest_rated_books"]
    assert highest_rated[0]["title"] == "Alpha Poetry"
    assert highest_rated[0]["rating"] == 5

    by_category = report["price_by_category"]
    assert by_category == [
        {
            "category": "Travel",
            "count": 2,
            "average_price": 50.0,
            "min_price": 50.0,
            "max_price": 50.0,
        },
        {
            "category": "Poetry",
            "count": 2,
            "average_price": 20.0,
            "min_price": 10.0,
            "max_price": 30.0,
        },
    ]

    assert report["missing_values"]["total_missing_cells"] == 2
    assert report["missing_values"]["by_column"]["upc"] == 1
    assert report["missing_values"]["by_column"]["description"] == 1

    assert report["duplicates"] == {
        "in_dataset": 1,
        "removed_during_etl": 3,
        "total_detected": 4,
    }


@pytest.mark.unit
def test_generate_summary_report_handles_empty_dataframe() -> None:
    empty_df = pd.DataFrame(columns=list(BOOK_DATAFRAME_COLUMNS))
    report = generate_summary_report(empty_df, generated_at=TIMESTAMP)

    assert report["total_records"] == 0
    assert report["price_stats"] == {"count": 0, "average": None, "min": None, "max": None}
    assert report["rating_stats"] == {"count": 0, "average": None, "min": None, "max": None}
    assert report["availability_distribution"] == {}
    assert report["category_distribution"] == {}
    assert report["most_expensive_books"] == []
    assert report["highest_rated_books"] == []
    assert report["price_by_category"] == []
    assert report["missing_values"] == {"total_missing_cells": 0, "by_column": {}}
    assert report["duplicates"] == {"in_dataset": 0, "removed_during_etl": 0, "total_detected": 0}


@pytest.mark.unit
def test_generate_summary_report_handles_invalid_and_missing_values() -> None:
    dirty_df = pd.DataFrame(
        [
            {
                "title": "Bad Price",
                "price_gbp": "not-a-number",
                "rating": 99,
                "availability": None,
                "category": "  ",
                "product_url": "https://books.toscrape.com/catalogue/x/index.html",
            },
            {
                "title": "Infinite Price",
                "price_gbp": float("inf"),
                "rating": "bad",
                "availability": "in_stock",
                "category": "Fiction",
                "product_url": "https://books.toscrape.com/catalogue/y/index.html",
            },
            {
                "title": "Good Book",
                "price_gbp": 24.5,
                "rating": 4,
                "availability": "in_stock",
                "category": "Fiction",
                "product_url": "https://books.toscrape.com/catalogue/z/index.html",
            },
        ]
    )

    report = generate_summary_report(dirty_df, generated_at=TIMESTAMP)
    assert report["total_records"] == 3
    assert report["price_stats"] == {"count": 1, "average": 24.5, "min": 24.5, "max": 24.5}
    assert report["rating_stats"] == {"count": 1, "average": 4.0, "min": 4.0, "max": 4.0}
    assert report["availability_distribution"] == {"Unknown": 1, "in_stock": 2}
    assert report["category_distribution"] == {"Fiction": 2, "Unknown": 1}
    assert len(report["most_expensive_books"]) == 1
    assert report["most_expensive_books"][0]["title"] == "Good Book"


@pytest.mark.unit
def test_format_and_save_reports(tmp_path: Path) -> None:
    report = generate_summary_report(_sample_df(), generated_at=TIMESTAMP)
    text = format_text_report(report)

    assert "WEB SCRAPE ANALYTICS REPORT" in text
    assert "Total records collected: 4" in text
    assert "Average price     : £35.00" in text
    assert "Average rating    : 4.00 / 5" in text
    assert "Alpha Poetry" in text
    assert "Travel (n=2): avg=£50.00" in text
    assert "Duplicates in dataset       : 1" in text

    txt_path = save_text_report(report, tmp_path / "reports" / "analytics_report.txt")
    json_path = save_report(report, tmp_path / "reports" / "summary_report.json")

    assert txt_path.exists()
    assert json_path.exists()
    assert "£35.00" in txt_path.read_text(encoding="utf-8")

    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["total_records"] == 4
    assert loaded["price_stats"]["average"] == 35.0


@pytest.mark.unit
def test_format_text_report_for_empty_dataset() -> None:
    report = generate_summary_report(pd.DataFrame(), generated_at=TIMESTAMP)
    text = format_text_report(report)
    assert "Total records collected: 0" in text
    assert "Average price     : N/A" in text
    assert "Average rating    : N/A" in text
    assert "- No data available" in text
