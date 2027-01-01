"""Unit and AppTest tests for the Streamlit dashboard modules."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest
from streamlit.testing.v1 import AppTest

from webscrape_analytics.analytics.report import generate_summary_report
from webscrape_analytics.config import Settings
from webscrape_analytics.dashboard.charts import (
    build_availability_chart,
    build_category_distribution_chart,
    build_price_by_category_chart,
    build_price_distribution_chart,
    build_rating_distribution_chart,
)
from webscrape_analytics.dashboard.data_loader import (
    dataframe_to_csv_bytes,
    dataframe_to_json_bytes,
    filter_dataset,
    find_latest_file,
    list_dataset_artifacts,
    load_json_report,
    load_processed_dataset,
    load_text_report,
)
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS

TIMESTAMP = "2027-01-01T15:45:00+00:00"


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "product_id": "slug:a",
                "title": "Alpha Poetry",
                "price_gbp": 15.0,
                "rating": 5,
                "availability": "in_stock",
                "in_stock": True,
                "stock_count": 4,
                "category": "Poetry",
                "product_url": "https://books.toscrape.com/catalogue/a/index.html",
                "extracted_at": TIMESTAMP,
                "upc": None,
                "description": None,
                "num_reviews": 0,
            },
            {
                "product_id": "slug:b",
                "title": "Beta Travel",
                "price_gbp": 45.0,
                "rating": 2,
                "availability": "out_of_stock",
                "in_stock": False,
                "stock_count": 0,
                "category": "Travel",
                "product_url": "https://books.toscrape.com/catalogue/b/index.html",
                "extracted_at": TIMESTAMP,
                "upc": None,
                "description": None,
                "num_reviews": 0,
            },
        ],
        columns=list(BOOK_DATAFRAME_COLUMNS),
    )


@pytest.mark.unit
def test_load_processed_dataset_handles_missing_empty_and_corrupt(tmp_path: Path) -> None:
    assert list(load_processed_dataset(None).columns) == list(BOOK_DATAFRAME_COLUMNS)
    assert load_processed_dataset(tmp_path / "missing.csv").empty

    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("", encoding="utf-8")
    assert load_processed_dataset(empty_csv).empty

    valid_csv = tmp_path / "books.csv"
    _sample_df().to_csv(valid_csv, index=False, encoding="utf-8")
    loaded = load_processed_dataset(valid_csv)
    assert len(loaded) == 2
    assert loaded["price_gbp"].iloc[0] == 15.0


@pytest.mark.unit
def test_find_latest_file_and_artifacts(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    rep_dir = tmp_path / "reports"
    raw_dir.mkdir()
    proc_dir.mkdir()
    rep_dir.mkdir()

    older = proc_dir / "books.csv"
    older.write_text("title\nOld\n", encoding="utf-8")
    os.utime(older, (time.time() - 60, time.time() - 60))

    newer = proc_dir / "books_20270101T154500Z.csv"
    newer.write_text("title\nNew\n", encoding="utf-8")

    rep_json = rep_dir / "summary_report.json"
    rep_json.write_text(json.dumps({"total_records": 2}), encoding="utf-8")
    rep_txt = rep_dir / "analytics_report.txt"
    rep_txt.write_text("report text", encoding="utf-8")

    assert find_latest_file(proc_dir, "books", ".csv") == newer
    assert load_json_report(rep_json) == {"total_records": 2}
    assert load_json_report(tmp_path / "bad.json") is None
    assert load_text_report(rep_txt) == "report text"

    settings = Settings(raw_data_dir=raw_dir, processed_data_dir=proc_dir, reports_dir=rep_dir)
    artifacts = list_dataset_artifacts(settings)
    assert len(artifacts) == 4


@pytest.mark.unit
def test_filter_dataset_and_download_bytes() -> None:
    df = _sample_df()
    filtered = filter_dataset(
        df,
        search_query="alpha",
        categories=["Poetry"],
        price_range=(10.0, 20.0),
        rating_range=(4, 5),
        sort_by="price_gbp",
        ascending=True,
    )
    assert len(filtered) == 1
    assert filtered.iloc[0]["title"] == "Alpha Poetry"

    csv_bytes = dataframe_to_csv_bytes(filtered)
    assert b"Alpha Poetry" in csv_bytes

    json_payload = json.loads(dataframe_to_json_bytes(filtered).decode("utf-8"))
    assert len(json_payload) == 1
    assert json_payload[0]["title"] == "Alpha Poetry"


@pytest.mark.unit
def test_chart_builders_return_figures_or_none_on_empty() -> None:
    df = _sample_df()
    report = generate_summary_report(df, generated_at=TIMESTAMP)

    assert isinstance(build_price_distribution_chart(df), go.Figure)
    assert isinstance(build_rating_distribution_chart(df), go.Figure)
    assert isinstance(build_category_distribution_chart(df), go.Figure)
    assert isinstance(build_availability_chart(df), go.Figure)
    assert isinstance(build_price_by_category_chart(report), go.Figure)

    empty = pd.DataFrame(columns=list(BOOK_DATAFRAME_COLUMNS))
    assert build_price_distribution_chart(empty) is None
    assert build_rating_distribution_chart(empty) is None
    assert build_category_distribution_chart(empty) is None
    assert build_availability_chart(empty) is None
    assert build_price_by_category_chart({}) is None


@pytest.mark.unit
def test_streamlit_app_renders_all_pages_without_exceptions_or_auto_scrape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_script = Path(__file__).resolve().parents[2] / "app.py"
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    rep_dir = tmp_path / "reports"
    log_dir = tmp_path / "logs"
    for directory in (raw_dir, proc_dir, rep_dir, log_dir):
        directory.mkdir()

    monkeypatch.setenv("RAW_DATA_DIR", str(raw_dir))
    monkeypatch.setenv("PROCESSED_DATA_DIR", str(proc_dir))
    monkeypatch.setenv("REPORTS_DIR", str(rep_dir))
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("LOG_FILE", str(log_dir / "app.log"))

    # Empty-state check first.
    at = AppTest.from_file(str(app_script)).run(timeout=15)
    assert not at.exception
    assert any("No processed book dataset" in info.value for info in at.info)

    # Populate a temporary processed dataset so KPI/chart/explorer/report pages render real data.
    df = _sample_df()
    df.to_csv(proc_dir / "books.csv", index=False, encoding="utf-8")
    report = generate_summary_report(df, generated_at=TIMESTAMP)
    (rep_dir / "summary_report.json").write_text(json.dumps(report), encoding="utf-8")
    (rep_dir / "analytics_report.txt").write_text("Sample real report\n", encoding="utf-8")

    at = AppTest.from_file(str(app_script)).run(timeout=15)
    assert not at.exception
    assert len(at.metric) == 4
    assert at.metric[0].value == "2"

    for page_name in (
        "Run Scraper",
        "Dataset Explorer",
        "Analytics",
        "Reports",
        "Settings",
    ):
        at.sidebar.radio[0].set_value(page_name).run(timeout=15)
        assert not at.exception, f"Page {page_name!r} raised an exception: {at.exception}"
