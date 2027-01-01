"""Data loading, artifact discovery, filtering, and download helpers for the dashboard.

Responsibility:
    Keep filesystem reads, CSV/JSON loading, snapshot discovery, and dataset
    filtering cleanly separated from Streamlit UI rendering.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from webscrape_analytics.config import Settings
from webscrape_analytics.pipeline.etl import BOOK_DATAFRAME_COLUMNS

logger = logging.getLogger(__name__)


def _empty_books_dataframe() -> pd.DataFrame:
    """Return an empty DataFrame using the canonical processed books schema."""
    return pd.DataFrame(columns=list(BOOK_DATAFRAME_COLUMNS))


def list_matching_files(directory: Path, stem: str, suffix: str) -> list[Path]:
    """Return base and versioned files matching `<stem>[_*]<suffix>`, newest first."""
    if not directory.exists() or not directory.is_dir():
        return []
    candidates = [
        path
        for path in directory.iterdir()
        if path.is_file()
        and path.suffix.lower() == suffix.lower()
        and (path.stem == stem or path.stem.startswith(f"{stem}_"))
    ]
    candidates.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    return candidates


def find_latest_file(directory: Path, stem: str, suffix: str) -> Path | None:
    """Return the most recently modified file matching `<stem>[_*]<suffix>`, or None."""
    matches = list_matching_files(directory, stem, suffix)
    return matches[0] if matches else None


def load_processed_dataset(csv_path: Path | None) -> pd.DataFrame:
    """Safely load a processed books CSV into a DataFrame.

    Returns an empty schema-preserving DataFrame when the file is missing,
    empty, or unreadable.
    """
    if csv_path is None or not csv_path.exists() or not csv_path.is_file():
        return _empty_books_dataframe()

    try:
        df = pd.read_csv(csv_path, encoding="utf-8")
    except (pd.errors.EmptyDataError, pd.errors.ParserError, OSError, UnicodeDecodeError) as exc:
        logger.warning("Failed to load processed CSV %s: %s", csv_path, exc)
        return _empty_books_dataframe()

    if df.empty and len(df.columns) == 0:
        return _empty_books_dataframe()

    if "price_gbp" in df.columns:
        df["price_gbp"] = pd.to_numeric(df["price_gbp"], errors="coerce")
    if "rating" in df.columns:
        df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    if "stock_count" in df.columns:
        df["stock_count"] = pd.to_numeric(df["stock_count"], errors="coerce")
    if "num_reviews" in df.columns:
        df["num_reviews"] = pd.to_numeric(df["num_reviews"], errors="coerce")

    return df


def load_json_report(json_path: Path | None) -> dict[str, Any] | None:
    """Safely load a JSON analytics report dictionary, or return None."""
    if json_path is None or not json_path.exists() or not json_path.is_file():
        return None
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to load JSON report %s: %s", json_path, exc)
        return None
    return data if isinstance(data, dict) else None


def load_text_report(txt_path: Path | None) -> str | None:
    """Safely load a plain-text analytics report, or return None."""
    if txt_path is None or not txt_path.exists() or not txt_path.is_file():
        return None
    try:
        return txt_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning("Failed to load text report %s: %s", txt_path, exc)
        return None


def list_dataset_artifacts(settings: Settings) -> list[dict[str, Any]]:
    """List real files across raw, processed, and report directories (newest first)."""
    locations: list[tuple[str, Path]] = [
        ("Raw Data", settings.raw_data_dir),
        ("Processed Data", settings.processed_data_dir),
        ("Report", settings.reports_dir),
    ]
    artifacts: list[dict[str, Any]] = []
    for artifact_type, directory in locations:
        if not directory.exists() or not directory.is_dir():
            continue
        for entry in directory.iterdir():
            if not entry.is_file() or entry.name.startswith("."):
                continue
            stat = entry.stat()
            modified = datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(timespec="seconds")
            artifacts.append(
                {
                    "type": artifact_type,
                    "name": entry.name,
                    "path": str(entry),
                    "size_bytes": stat.st_size,
                    "modified_utc": modified,
                    "_mtime": stat.st_mtime,
                }
            )

    artifacts.sort(key=lambda item: float(item["_mtime"]), reverse=True)
    for item in artifacts:
        item.pop("_mtime", None)
    return artifacts


def filter_dataset(
    df: pd.DataFrame,
    *,
    search_query: str = "",
    categories: Sequence[str] | None = None,
    price_range: tuple[float, float] | None = None,
    rating_range: tuple[int, int] | None = None,
    sort_by: str | None = None,
    ascending: bool = True,
) -> pd.DataFrame:
    """Apply search, category, price, rating filters, and sorting without mutating `df`."""
    if df.empty:
        return df.copy()

    filtered = df.copy()

    query = search_query.strip().lower()
    if query:
        title_mask = (
            filtered["title"].fillna("").astype(str).str.lower().str.contains(query, regex=False)
            if "title" in filtered.columns
            else pd.Series(False, index=filtered.index)
        )
        cat_mask = (
            filtered["category"].fillna("").astype(str).str.lower().str.contains(query, regex=False)
            if "category" in filtered.columns
            else pd.Series(False, index=filtered.index)
        )
        filtered = filtered[title_mask | cat_mask]

    if categories and "category" in filtered.columns:
        allowed = set(categories)
        filtered = filtered[filtered["category"].isin(allowed)]

    if price_range is not None and "price_gbp" in filtered.columns:
        low_price, high_price = price_range
        prices = pd.to_numeric(filtered["price_gbp"], errors="coerce")
        filtered = filtered[prices.between(low_price, high_price, inclusive="both")]

    if rating_range is not None and "rating" in filtered.columns:
        low_rating, high_rating = rating_range
        ratings = pd.to_numeric(filtered["rating"], errors="coerce")
        filtered = filtered[ratings.between(low_rating, high_rating, inclusive="both")]

    if sort_by and sort_by in filtered.columns:
        filtered = filtered.sort_values(by=sort_by, ascending=ascending, na_position="last")

    return filtered.reset_index(drop=True)


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialize a DataFrame to UTF-8 CSV bytes for download."""
    return df.to_csv(index=False).encode("utf-8")


def dataframe_to_json_bytes(df: pd.DataFrame) -> bytes:
    """Serialize a DataFrame to UTF-8 JSON bytes for download."""
    records = json.loads(df.to_json(orient="records"))
    return json.dumps(records, ensure_ascii=False, indent=2).encode("utf-8")
