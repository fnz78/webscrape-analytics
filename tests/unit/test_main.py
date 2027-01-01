"""Unit tests for `webscrape_analytics.main` CLI entry point."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from webscrape_analytics.config import Settings
from webscrape_analytics.main import EXIT_ERROR, EXIT_INTERRUPTED, EXIT_SUCCESS, main
from webscrape_analytics.models import BookRecord, ValidationResult
from webscrape_analytics.pipeline.etl import ETLResult
from webscrape_analytics.scraping.client import HttpClientError

TIMESTAMP = "2027-01-01T15:43:00+00:00"


def _tmp_settings(tmp_path: Path) -> Settings:
    return Settings(
        raw_data_dir=tmp_path / "data" / "raw",
        processed_data_dir=tmp_path / "data" / "processed",
        reports_dir=tmp_path / "data" / "reports",
        log_dir=tmp_path / "logs",
        log_file=tmp_path / "logs" / "test.log",
    )


def _sample_etl_result() -> ETLResult:
    valid = BookRecord(
        product_id="slug:book-1",
        title="Book One",
        price_gbp=25.0,
        rating=4,
        availability="in_stock",
        in_stock=True,
        stock_count=5,
        category="Fiction",
        product_url="https://books.toscrape.com/catalogue/book-1/index.html",
        extracted_at=TIMESTAMP,
    )
    return ETLResult(
        valid_records=[valid],
        invalid_records=[
            ({"title": ""}, ValidationResult(is_valid=False, errors=["Missing or empty 'title'."]))
        ],
        raw_records=[
            {
                "title": "Book One",
                "price": "£25.00",
                "rating": "Four",
                "availability": "In stock (5 available)",
                "category": "Fiction",
                "product_url": "https://books.toscrape.com/catalogue/book-1/index.html",
            },
            {
                "title": "",
                "price": "£10.00",
                "rating": "Two",
                "availability": "In stock",
                "category": "Fiction",
                "product_url": "https://books.toscrape.com/catalogue/book-2/index.html",
            },
        ],
        duplicate_count=1,
        total_extracted=3,
        pages_processed=["https://books.toscrape.com/index.html"],
        stop_reason="max_pages_reached",
        extracted_at=TIMESTAMP,
    )


@pytest.mark.unit
def test_scrape_command_exports_all_outputs_and_prints_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _tmp_settings(tmp_path)
    etl_result = _sample_etl_result()

    with (
        patch("webscrape_analytics.main.load_settings", return_value=settings),
        patch("webscrape_analytics.main.setup_logging"),
        patch("webscrape_analytics.main.run_etl", return_value=etl_result) as mock_etl,
    ):
        code = main(["scrape", "--max-pages", "1", "--delay", "0.2", "--top-n", "3"])

    assert code == EXIT_SUCCESS
    passed_settings = mock_etl.call_args.args[0]
    assert passed_settings.max_pages == 1
    assert passed_settings.rate_limit_seconds == 0.2

    expected_files = [
        tmp_path / "data" / "raw" / "books_raw.json",
        tmp_path / "data" / "processed" / "books.csv",
        tmp_path / "data" / "processed" / "books.json",
        tmp_path / "data" / "reports" / "summary_report.json",
        tmp_path / "data" / "reports" / "analytics_report.txt",
    ]
    for path in expected_files:
        assert path.exists(), f"Expected generated file: {path}"

    report = json.loads(expected_files[3].read_text(encoding="utf-8"))
    assert report["total_records"] == 1
    assert report["duplicates"]["removed_during_etl"] == 1

    out = capsys.readouterr().out
    assert "Pages processed     : 1" in out
    assert "Records extracted   : 3" in out
    assert "Valid records       : 1" in out
    assert "Rejected records    : 1" in out
    assert "Duplicates removed  : 1" in out
    assert "analytics_report.txt" in out


@pytest.mark.unit
def test_scrape_command_returns_error_when_fetch_fails_with_no_records(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _tmp_settings(tmp_path)
    failed = ETLResult(
        failed_pages={"https://books.toscrape.com/": "Connection refused"},
        stop_reason="fetch_failed",
        extracted_at=TIMESTAMP,
    )

    with (
        patch("webscrape_analytics.main.load_settings", return_value=settings),
        patch("webscrape_analytics.main.setup_logging"),
        patch("webscrape_analytics.main.run_etl", return_value=failed),
    ):
        code = main(["scrape"])

    assert code == EXIT_ERROR
    err = capsys.readouterr().err
    assert "fetch_failed" in err


@pytest.mark.unit
def test_scrape_command_returns_error_on_partial_page_failure(tmp_path: Path) -> None:
    settings = _tmp_settings(tmp_path)
    partial = _sample_etl_result()
    partial.failed_pages = {"https://books.toscrape.com/catalogue/page-2.html": "HTTP 503"}

    with (
        patch("webscrape_analytics.main.load_settings", return_value=settings),
        patch("webscrape_analytics.main.setup_logging"),
        patch("webscrape_analytics.main.run_etl", return_value=partial),
    ):
        code = main(["scrape"])

    assert code == EXIT_ERROR


@pytest.mark.unit
def test_scrape_command_handles_network_overwrite_interrupt_and_unexpected_errors(
    tmp_path: Path,
) -> None:
    settings = _tmp_settings(tmp_path)

    cases = [
        (HttpClientError("timeout"), EXIT_ERROR),
        (FileExistsError("exists"), EXIT_ERROR),
        (KeyboardInterrupt(), EXIT_INTERRUPTED),
        (RuntimeError("boom"), EXIT_ERROR),
    ]
    for exc, expected_code in cases:
        with (
            patch("webscrape_analytics.main.load_settings", return_value=settings),
            patch("webscrape_analytics.main.setup_logging"),
            patch("webscrape_analytics.main.run_etl", side_effect=exc),
        ):
            assert main(["scrape"]) == expected_code


@pytest.mark.unit
def test_scrape_command_requires_valid_arguments() -> None:
    with pytest.raises(SystemExit) as exc_info:
        main([])
    assert exc_info.value.code == 2

    with pytest.raises(SystemExit) as exc_info:
        main(["scrape", "--max-pages", "0"])
    assert exc_info.value.code == 2


@pytest.mark.unit
def test_root_main_py_help_works_standalone() -> None:
    root_script = Path(__file__).resolve().parents[2] / "main.py"
    completed = subprocess.run(
        [sys.executable, str(root_script), "scrape", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0
    assert "--max-pages" in completed.stdout
    assert "--overwrite-policy" in completed.stdout
