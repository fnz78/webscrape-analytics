"""Data export and persistence module.

Responsibility:
    Persist raw extracted records as JSON and validated/transformed book records
    as CSV and JSON with UTF-8 encoding, automatic directory creation,
    deterministic column ordering, UTC extraction timestamps, and explicit
    overwrite protection so historical snapshots are never lost accidentally.

    This module is completely independent of the Streamlit dashboard.
"""

from __future__ import annotations

import csv
import json
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from webscrape_analytics.config import Settings
from webscrape_analytics.models import BookRecord, RawBookRecord
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS
from webscrape_analytics.processing.cleaner import utc_timestamp_iso

logger = logging.getLogger(__name__)


class OverwritePolicy(StrEnum):
    """Policy governing what happens when a target output file already exists."""

    VERSION = "version"
    ERROR = "error"
    OVERWRITE = "overwrite"


def _format_timestamp_slug(iso_timestamp: str | None = None) -> str:
    """Return a filesystem-safe UTC timestamp suffix (e.g., `20270101T153944Z`)."""
    if iso_timestamp:
        dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        dt_utc = dt.astimezone(UTC)
    else:
        dt_utc = datetime.now(UTC)
    return dt_utc.strftime("%Y%m%dT%H%M%SZ")


def resolve_output_path(
    output_path: Path,
    *,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
    extracted_at: str | None = None,
) -> Path:
    """Resolve the destination file path while enforcing `overwrite_policy`.

    Also creates missing parent directories automatically.
    """
    policy = OverwritePolicy(overwrite_policy)
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    if not target.exists():
        return target

    if policy is OverwritePolicy.OVERWRITE:
        logger.warning("Overwriting existing file per explicit policy: %s", target)
        return target

    if policy is OverwritePolicy.ERROR:
        raise FileExistsError(
            f"Refusing to overwrite existing file {target} (overwrite_policy='error')."
        )

    # VERSION policy: keep historical file untouched and generate a timestamped sibling.
    stamp = _format_timestamp_slug(extracted_at)
    candidate = target.with_name(f"{target.stem}_{stamp}{target.suffix}")
    counter = 1
    while candidate.exists():
        candidate = target.with_name(f"{target.stem}_{stamp}_{counter}{target.suffix}")
        counter += 1

    logger.info(
        "Target %s already exists; preserving historical file and writing to %s",
        target,
        candidate,
    )
    return candidate


def _book_record_to_ordered_dict(
    record: BookRecord | Mapping[str, Any],
    columns: Sequence[str] = BOOK_DATAFRAME_COLUMNS,
) -> dict[str, Any]:
    """Convert a processed record into a dict with deterministic key ordering."""
    source = record.to_dict() if isinstance(record, BookRecord) else dict(record)
    return {col: source.get(col) for col in columns}


def _raw_record_to_dict(raw_record: RawBookRecord | Mapping[str, Any]) -> dict[str, Any]:
    """Convert a raw record into a JSON-serializable dict without transforming values."""
    if isinstance(raw_record, RawBookRecord):
        return {
            "title": raw_record.title,
            "price": raw_record.price,
            "rating": raw_record.rating,
            "availability": raw_record.availability,
            "category": raw_record.category,
            "product_url": raw_record.product_url,
            "upc": raw_record.upc,
            "description": raw_record.description,
            "num_reviews": raw_record.num_reviews,
        }
    return dict(raw_record)


def export_raw_json(
    raw_records: Sequence[RawBookRecord | Mapping[str, Any]],
    output_path: Path,
    *,
    extracted_at: str | None = None,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
) -> Path:
    """Save original extracted records (before transformation) as UTF-8 JSON."""
    timestamp = extracted_at or utc_timestamp_iso()
    target = resolve_output_path(
        output_path,
        overwrite_policy=overwrite_policy,
        extracted_at=timestamp,
    )

    payload = {
        "extracted_at": timestamp,
        "record_count": len(raw_records),
        "records": [_raw_record_to_dict(record) for record in raw_records],
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Exported %d raw record(s) to JSON: %s", len(raw_records), target)
    return target


def export_to_csv(
    records: Sequence[BookRecord | Mapping[str, Any]],
    output_path: Path,
    *,
    columns: Sequence[str] = BOOK_DATAFRAME_COLUMNS,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
    extracted_at: str | None = None,
) -> Path:
    """Export processed book records to a UTF-8 CSV with deterministic column order.

    Writes the header row even when `records` is empty.
    """
    target = resolve_output_path(
        output_path,
        overwrite_policy=overwrite_policy,
        extracted_at=extracted_at,
    )
    ordered_columns = list(columns)

    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ordered_columns)
        writer.writeheader()
        for record in records:
            writer.writerow(_book_record_to_ordered_dict(record, ordered_columns))

    logger.info("Exported %d processed record(s) to CSV: %s", len(records), target)
    return target


def export_to_json(
    records: Sequence[BookRecord | Mapping[str, Any]],
    output_path: Path,
    *,
    columns: Sequence[str] = BOOK_DATAFRAME_COLUMNS,
    extracted_at: str | None = None,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
) -> Path:
    """Export processed book records to a UTF-8 JSON envelope with metadata."""
    timestamp = extracted_at or (
        records[0].extracted_at
        if records and isinstance(records[0], BookRecord) and records[0].extracted_at
        else utc_timestamp_iso()
    )
    target = resolve_output_path(
        output_path,
        overwrite_policy=overwrite_policy,
        extracted_at=timestamp,
    )

    ordered_columns = list(columns)
    serialized = [_book_record_to_ordered_dict(record, ordered_columns) for record in records]
    payload = {
        "extracted_at": timestamp,
        "record_count": len(serialized),
        "records": serialized,
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Exported %d processed record(s) to JSON: %s", len(serialized), target)
    return target


def export_dataset_bundle(
    *,
    raw_records: Sequence[RawBookRecord | Mapping[str, Any]],
    processed_records: Sequence[BookRecord | Mapping[str, Any]],
    settings: Settings,
    extracted_at: str | None = None,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
) -> dict[str, Path]:
    """Export raw JSON, processed CSV, and processed JSON into configured directories.

    Returns a dictionary mapping artifact labels to the generated file paths.
    """
    timestamp = extracted_at or utc_timestamp_iso()

    raw_path = export_raw_json(
        raw_records,
        settings.raw_data_dir / settings.raw_json_filename,
        extracted_at=timestamp,
        overwrite_policy=overwrite_policy,
    )
    csv_path = export_to_csv(
        processed_records,
        settings.processed_data_dir / settings.export_csv_filename,
        extracted_at=timestamp,
        overwrite_policy=overwrite_policy,
    )
    json_path = export_to_json(
        processed_records,
        settings.processed_data_dir / settings.export_json_filename,
        extracted_at=timestamp,
        overwrite_policy=overwrite_policy,
    )

    return {
        "raw_json": raw_path,
        "processed_csv": csv_path,
        "processed_json": json_path,
    }
