"""Unit tests for `webscrape_analytics.pipeline.exporter` using temporary directories."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from webscrape_analytics.config import Settings
from webscrape_analytics.models import BookRecord, RawBookRecord
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS
from webscrape_analytics.pipeline.exporter import (
    OverwritePolicy,
    export_dataset_bundle,
    export_raw_json,
    export_to_csv,
    export_to_json,
)

TIMESTAMP = "2027-01-01T15:39:44+00:00"


def _sample_raw() -> list[RawBookRecord | dict[str, object]]:
    return [
        RawBookRecord(
            title="  A Light in the Attic  ",
            price="£51.77",
            rating="Three",
            availability="In stock (22 available)",
            category="Poetry",
            product_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        ),
        {
            "title": "Café & Résumé",
            "price": "£19.99",
            "rating": "Five",
            "availability": "Out of stock",
            "category": "Fiction",
            "product_url": "https://books.toscrape.com/catalogue/cafe-resume_2/index.html",
        },
    ]


def _sample_processed() -> list[BookRecord]:
    return [
        BookRecord(
            product_id="slug:a-light-in-the-attic_1000",
            title="A Light in the Attic",
            price_gbp=51.77,
            rating=3,
            availability="in_stock",
            in_stock=True,
            stock_count=22,
            category="Poetry",
            product_url="https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
            extracted_at=TIMESTAMP,
            upc="a897fe39b1053632",
            description="Poetry collection",
            num_reviews=0,
        ),
        BookRecord(
            product_id="slug:cafe-resume_2",
            title="Café & Résumé",
            price_gbp=19.99,
            rating=5,
            availability="out_of_stock",
            in_stock=False,
            stock_count=0,
            category="Fiction",
            product_url="https://books.toscrape.com/catalogue/cafe-resume_2/index.html",
            extracted_at=TIMESTAMP,
        ),
    ]


@pytest.mark.unit
def test_export_raw_json_creates_dir_and_preserves_utf8(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "raw" / "books_raw.json"
    written = export_raw_json(_sample_raw(), target, extracted_at=TIMESTAMP)

    assert written == target
    assert target.exists()

    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["extracted_at"] == TIMESTAMP
    assert payload["record_count"] == 2
    assert payload["records"][0]["price"] == "£51.77"
    assert payload["records"][1]["title"] == "Café & Résumé"


@pytest.mark.unit
def test_export_to_csv_uses_deterministic_columns_and_utf8(tmp_path: Path) -> None:
    target = tmp_path / "processed" / "books.csv"
    written = export_to_csv(_sample_processed(), target, extracted_at=TIMESTAMP)

    assert written == target
    with target.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(BOOK_DATAFRAME_COLUMNS)
        rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["title"] == "A Light in the Attic"
    assert rows[0]["price_gbp"] == "51.77"
    assert rows[0]["extracted_at"] == TIMESTAMP
    assert rows[1]["title"] == "Café & Résumé"


@pytest.mark.unit
def test_export_to_json_includes_timestamp_and_deterministic_key_order(tmp_path: Path) -> None:
    target = tmp_path / "processed" / "books.json"
    written = export_to_json(_sample_processed(), target, extracted_at=TIMESTAMP)

    assert written == target
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["extracted_at"] == TIMESTAMP
    assert payload["record_count"] == 2
    assert list(payload["records"][0].keys()) == list(BOOK_DATAFRAME_COLUMNS)
    assert payload["records"][1]["title"] == "Café & Résumé"


@pytest.mark.unit
def test_exports_handle_empty_datasets_safely(tmp_path: Path) -> None:
    raw_path = export_raw_json([], tmp_path / "raw" / "books_raw.json", extracted_at=TIMESTAMP)
    csv_path = export_to_csv([], tmp_path / "processed" / "books.csv", extracted_at=TIMESTAMP)
    json_path = export_to_json([], tmp_path / "processed" / "books.json", extracted_at=TIMESTAMP)

    assert json.loads(raw_path.read_text(encoding="utf-8")) == {
        "extracted_at": TIMESTAMP,
        "record_count": 0,
        "records": [],
    }
    assert json.loads(json_path.read_text(encoding="utf-8")) == {
        "extracted_at": TIMESTAMP,
        "record_count": 0,
        "records": [],
    }
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        rows = list(reader)
    assert rows == [list(BOOK_DATAFRAME_COLUMNS)]


@pytest.mark.unit
def test_overwrite_policies_protect_historical_files(tmp_path: Path) -> None:
    target = tmp_path / "processed" / "books.csv"
    first = export_to_csv(_sample_processed(), target, extracted_at=TIMESTAMP)
    assert first == target

    # Default VERSION policy preserves original file and writes timestamped siblings.
    second = export_to_csv(_sample_processed(), target, extracted_at=TIMESTAMP)
    third = export_to_csv(_sample_processed(), target, extracted_at=TIMESTAMP)
    assert second != target
    assert second.name == "books_20270101T153944Z.csv"
    assert third.name == "books_20270101T153944Z_1.csv"
    assert target.exists() and second.exists() and third.exists()

    # ERROR policy raises instead of replacing historical data.
    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        export_to_csv(
            _sample_processed(),
            target,
            overwrite_policy=OverwritePolicy.ERROR,
        )

    # OVERWRITE policy explicitly replaces the file.
    replaced = export_to_csv(
        [],
        target,
        overwrite_policy=OverwritePolicy.OVERWRITE,
    )
    assert replaced == target
    with target.open("r", encoding="utf-8", newline="") as handle:
        assert len(list(csv.DictReader(handle))) == 0


@pytest.mark.unit
def test_export_dataset_bundle_returns_all_generated_paths(tmp_path: Path) -> None:
    settings = Settings(
        raw_data_dir=tmp_path / "data" / "raw",
        processed_data_dir=tmp_path / "data" / "processed",
        reports_dir=tmp_path / "data" / "reports",
    )

    paths = export_dataset_bundle(
        raw_records=_sample_raw(),
        processed_records=_sample_processed(),
        settings=settings,
        extracted_at=TIMESTAMP,
    )

    assert set(paths.keys()) == {"raw_json", "processed_csv", "processed_json"}
    assert paths["raw_json"] == tmp_path / "data" / "raw" / "books_raw.json"
    assert paths["processed_csv"] == tmp_path / "data" / "processed" / "books.csv"
    assert paths["processed_json"] == tmp_path / "data" / "processed" / "books.json"
    assert all(path.exists() for path in paths.values())
