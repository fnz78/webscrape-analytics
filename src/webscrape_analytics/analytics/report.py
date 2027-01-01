"""Analytical report generation module.

Responsibility:
    Compute descriptive statistics from processed book datasets using Pandas
    and keep pure analytical calculations separate from readable text/JSON
    presentation and persistence.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

import pandas as pd

from webscrape_analytics.pipeline.exporter import OverwritePolicy, resolve_output_path
from webscrape_analytics.processing.cleaner import normalize_product_url, utc_timestamp_iso

logger = logging.getLogger(__name__)


def _to_finite_float(value: Any) -> float | None:
    """Convert a numeric scalar to a rounded Python float, or None if invalid/non-finite."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, 2)


def _coerce_numeric_series(df: pd.DataFrame, column: str) -> pd.Series:
    """Return a Series of valid finite floats for `column`, safely ignoring bad values."""
    if column not in df.columns or df.empty:
        return pd.Series(dtype="float64")
    numeric = pd.to_numeric(df[column], errors="coerce")
    numeric = numeric.where(numeric.map(lambda v: math.isfinite(v) if pd.notna(v) else False))
    return numeric.dropna()


def _clean_label_series(df: pd.DataFrame, column: str) -> pd.Series:
    """Return non-empty trimmed string labels for a categorical column."""
    if column not in df.columns or df.empty:
        return pd.Series(dtype="object")
    labels = df[column].apply(
        lambda val: val.strip() if isinstance(val, str) and val.strip() else "Unknown"
    )
    return labels


def _compute_numeric_stats(series: pd.Series) -> dict[str, Any]:
    """Compute count, average, minimum, and maximum for a clean numeric Series."""
    if series.empty:
        return {"count": 0, "average": None, "min": None, "max": None}
    return {
        "count": int(series.count()),
        "average": _to_finite_float(series.mean()),
        "min": _to_finite_float(series.min()),
        "max": _to_finite_float(series.max()),
    }


def _compute_missing_values(df: pd.DataFrame) -> dict[str, Any]:
    """Count missing or whitespace-only string cells per column and overall."""
    if df.empty or len(df.columns) == 0:
        return {"total_missing_cells": 0, "by_column": {}}

    by_column: dict[str, int] = {}
    total_missing = 0
    for column in df.columns:
        col_series = df[column]
        is_missing = col_series.isna() | col_series.apply(
            lambda value: isinstance(value, str) and not value.strip()
        )
        count = int(is_missing.sum())
        by_column[str(column)] = count
        total_missing += count

    return {"total_missing_cells": total_missing, "by_column": by_column}


def _compute_duplicate_count(df: pd.DataFrame) -> int:
    """Count duplicate rows in `df` using normalized `product_url` (or `product_id`/full row)."""
    if df.empty:
        return 0
    if "product_url" in df.columns:
        normalized_urls = df["product_url"].apply(
            lambda url: normalize_product_url(url) if isinstance(url, str) else ""
        )
        non_empty = normalized_urls[normalized_urls != ""]
        if not non_empty.empty:
            return int(non_empty.duplicated().sum())
    if "product_id" in df.columns:
        non_empty_ids = df["product_id"].dropna().astype(str).str.strip()
        non_empty_ids = non_empty_ids[non_empty_ids != ""]
        if not non_empty_ids.empty:
            return int(non_empty_ids.duplicated().sum())
    return int(df.duplicated().sum())


def _compute_book_ranking(
    df: pd.DataFrame,
    *,
    sort_by: list[str],
    ascending: list[bool],
    filter_column: str,
    top_n: int,
) -> list[dict[str, Any]]:
    """Return top `top_n` books ranked cleanly after coercing numeric sort columns."""
    if df.empty or top_n <= 0 or filter_column not in df.columns:
        return []

    working = df.copy()
    if "price_gbp" in working.columns:
        working["_price_num"] = pd.to_numeric(working["price_gbp"], errors="coerce")
        working["_price_num"] = working["_price_num"].where(
            working["_price_num"].map(lambda v: math.isfinite(v) if pd.notna(v) else False)
        )
    if "rating" in working.columns:
        working["_rating_num"] = pd.to_numeric(working["rating"], errors="coerce")
        working["_rating_num"] = working["_rating_num"].where(
            working["_rating_num"].map(lambda v: math.isfinite(v) if pd.notna(v) else False)
        )

    sort_col_map = {"price_gbp": "_price_num", "rating": "_rating_num"}
    mapped_filter = sort_col_map.get(filter_column, filter_column)
    if mapped_filter not in working.columns:
        return []

    working = working.dropna(subset=[mapped_filter])
    if working.empty:
        return []

    actual_sort_cols: list[str] = []
    actual_ascending: list[bool] = []
    for col, asc in zip(sort_by, ascending, strict=True):
        mapped = sort_col_map.get(col, col)
        if mapped in working.columns:
            actual_sort_cols.append(mapped)
            actual_ascending.append(asc)

    ranked = working.sort_values(
        by=actual_sort_cols,
        ascending=actual_ascending,
        na_position="last",
    ).head(top_n)

    records: list[dict[str, Any]] = []
    for _, row in ranked.iterrows():
        rating_val = row.get("_rating_num") if "_rating_num" in ranked.columns else None
        price_val = row.get("_price_num") if "_price_num" in ranked.columns else None
        records.append(
            {
                "title": str(row["title"]) if pd.notna(row.get("title")) else None,
                "category": str(row["category"]) if pd.notna(row.get("category")) else None,
                "price_gbp": _to_finite_float(price_val),
                "rating": int(rating_val) if pd.notna(rating_val) else None,
                "product_url": (
                    str(row["product_url"]) if pd.notna(row.get("product_url")) else None
                ),
            }
        )
    return records


def _compute_price_by_category(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Compute count, average, minimum, and maximum prices grouped by category."""
    if df.empty or "category" not in df.columns or "price_gbp" not in df.columns:
        return []

    working = pd.DataFrame(
        {
            "category": _clean_label_series(df, "category"),
            "price_gbp": pd.to_numeric(df["price_gbp"], errors="coerce"),
        }
    )
    working["price_gbp"] = working["price_gbp"].where(
        working["price_gbp"].map(lambda v: math.isfinite(v) if pd.notna(v) else False)
    )
    working = working.dropna(subset=["price_gbp"])
    if working.empty:
        return []

    grouped = (
        working.groupby("category", as_index=False)["price_gbp"]
        .agg(count="count", average_price="mean", min_price="min", max_price="max")
        .sort_values(by=["average_price", "category"], ascending=[False, True])
    )

    return [
        {
            "category": str(row["category"]),
            "count": int(row["count"]),
            "average_price": _to_finite_float(row["average_price"]),
            "min_price": _to_finite_float(row["min_price"]),
            "max_price": _to_finite_float(row["max_price"]),
        }
        for _, row in grouped.iterrows()
    ]


def generate_summary_report(
    df: pd.DataFrame,
    *,
    top_n: int = 5,
    duplicates_removed: int = 0,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Compute structured analytical statistics from a processed books DataFrame.

    All returned values are derived directly from `df` and converted to plain
    JSON-serializable Python types suitable for both text reports and Streamlit.
    """
    if top_n < 1:
        raise ValueError(f"top_n must be >= 1, got {top_n}")
    if duplicates_removed < 0:
        raise ValueError(f"duplicates_removed must be >= 0, got {duplicates_removed}")

    timestamp = generated_at or utc_timestamp_iso()
    total_records = int(len(df))

    price_series = _coerce_numeric_series(df, "price_gbp")
    rating_series = _coerce_numeric_series(df, "rating")
    rating_series = rating_series[(rating_series >= 1) & (rating_series <= 5)]

    availability_counts = _clean_label_series(df, "availability").value_counts().sort_index()
    availability_distribution = {str(k): int(v) for k, v in availability_counts.items()}

    category_series = _clean_label_series(df, "category")
    if category_series.empty:
        category_distribution: dict[str, int] = {}
    else:
        cat_counts = category_series.value_counts()
        sorted_cats = sorted(cat_counts.items(), key=lambda item: (-int(item[1]), str(item[0])))
        category_distribution = {str(k): int(v) for k, v in sorted_cats}

    in_df_duplicates = _compute_duplicate_count(df)

    report: dict[str, Any] = {
        "generated_at": timestamp,
        "total_records": total_records,
        "price_stats": _compute_numeric_stats(price_series),
        "rating_stats": _compute_numeric_stats(rating_series),
        "availability_distribution": availability_distribution,
        "category_distribution": category_distribution,
        "most_expensive_books": _compute_book_ranking(
            df,
            sort_by=["price_gbp", "title"],
            ascending=[False, True],
            filter_column="price_gbp",
            top_n=top_n,
        ),
        "highest_rated_books": _compute_book_ranking(
            df,
            sort_by=["rating", "price_gbp", "title"],
            ascending=[False, True, True],
            filter_column="rating",
            top_n=top_n,
        ),
        "price_by_category": _compute_price_by_category(df),
        "missing_values": _compute_missing_values(df),
        "duplicates": {
            "in_dataset": in_df_duplicates,
            "removed_during_etl": int(duplicates_removed),
            "total_detected": in_df_duplicates + int(duplicates_removed),
        },
    }

    logger.info(
        "Generated analytics summary for %d record(s) (%d categories, %d duplicates detected).",
        total_records,
        len(category_distribution),
        report["duplicates"]["total_detected"],
    )
    return report


def _format_currency(value: float | None) -> str:
    """Format a GBP price value for human-readable report output."""
    return "N/A" if value is None else f"£{value:.2f}"


def _format_rating(value: float | None) -> str:
    """Format a star rating statistic for human-readable report output."""
    return "N/A" if value is None else f"{value:.2f} / 5"


def format_text_report(report: dict[str, Any]) -> str:
    """Render a structured summary report dictionary as readable plain text."""
    lines: list[str] = [
        "WEB SCRAPE ANALYTICS REPORT",
        "===========================",
        f"Generated at: {report.get('generated_at', 'N/A')}",
        f"Total records collected: {report.get('total_records', 0)}",
        "",
    ]

    price_stats = report.get("price_stats", {})
    lines.extend(
        [
            "PRICE SUMMARY (GBP)",
            "-------------------",
            f"Valid price count : {price_stats.get('count', 0)}",
            f"Average price     : {_format_currency(price_stats.get('average'))}",
            f"Minimum price     : {_format_currency(price_stats.get('min'))}",
            f"Maximum price     : {_format_currency(price_stats.get('max'))}",
            "",
        ]
    )

    rating_stats = report.get("rating_stats", {})
    lines.extend(
        [
            "RATING SUMMARY",
            "--------------",
            f"Valid rating count: {rating_stats.get('count', 0)}",
            f"Average rating    : {_format_rating(rating_stats.get('average'))}",
            "",
        ]
    )

    lines.extend(["AVAILABILITY DISTRIBUTION", "-------------------------"])
    avail = report.get("availability_distribution", {})
    if avail:
        lines.extend(f"- {status}: {count}" for status, count in avail.items())
    else:
        lines.append("- No data available")
    lines.append("")

    lines.extend(["CATEGORY DISTRIBUTION", "---------------------"])
    categories = report.get("category_distribution", {})
    if categories:
        lines.extend(f"- {cat}: {count}" for cat, count in categories.items())
    else:
        lines.append("- No data available")
    lines.append("")

    lines.extend(["MOST EXPENSIVE BOOKS", "--------------------"])
    expensive = report.get("most_expensive_books", [])
    if expensive:
        for idx, book in enumerate(expensive, start=1):
            lines.append(
                f"{idx}. {book.get('title')} ({book.get('category')}) — "
                f"{_format_currency(book.get('price_gbp'))} | Rating: {book.get('rating')}/5"
            )
    else:
        lines.append("- No data available")
    lines.append("")

    lines.extend(["HIGHEST-RATED BOOKS", "-------------------"])
    top_rated = report.get("highest_rated_books", [])
    if top_rated:
        for idx, book in enumerate(top_rated, start=1):
            lines.append(
                f"{idx}. {book.get('title')} ({book.get('category')}) — "
                f"Rating: {book.get('rating')}/5 | {_format_currency(book.get('price_gbp'))}"
            )
    else:
        lines.append("- No data available")
    lines.append("")

    lines.extend(["PRICE STATISTICS BY CATEGORY", "----------------------------"])
    by_cat = report.get("price_by_category", [])
    if by_cat:
        for entry in by_cat:
            lines.append(
                f"- {entry['category']} (n={entry['count']}): "
                f"avg={_format_currency(entry['average_price'])}, "
                f"min={_format_currency(entry['min_price'])}, "
                f"max={_format_currency(entry['max_price'])}"
            )
    else:
        lines.append("- No data available")
    lines.append("")

    missing = report.get("missing_values", {})
    lines.extend(
        [
            "MISSING VALUE STATISTICS",
            "------------------------",
            f"Total missing cells: {missing.get('total_missing_cells', 0)}",
        ]
    )
    by_column = missing.get("by_column", {})
    if by_column:
        lines.extend(f"- {col}: {count}" for col, count in by_column.items())
    else:
        lines.append("- No columns present")
    lines.append("")

    duplicates = report.get("duplicates", {})
    lines.extend(
        [
            "DUPLICATE RECORD STATISTICS",
            "---------------------------",
            f"Duplicates in dataset       : {duplicates.get('in_dataset', 0)}",
            f"Duplicates removed in ETL   : {duplicates.get('removed_during_etl', 0)}",
            f"Total duplicates detected   : {duplicates.get('total_detected', 0)}",
        ]
    )

    return "\n".join(lines) + "\n"


def save_report(
    report: dict[str, Any],
    output_path: Path,
    *,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
) -> Path:
    """Write a structured analytics summary report dictionary to UTF-8 JSON."""
    target = resolve_output_path(
        output_path,
        overwrite_policy=overwrite_policy,
        extracted_at=report.get("generated_at"),
    )
    target.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("Saved JSON analytics report to %s", target)
    return target


def save_text_report(
    report: dict[str, Any],
    output_path: Path,
    *,
    overwrite_policy: OverwritePolicy | str = OverwritePolicy.VERSION,
) -> Path:
    """Render and write the readable `analytics_report.txt` file using UTF-8 encoding."""
    target = resolve_output_path(
        output_path,
        overwrite_policy=overwrite_policy,
        extracted_at=report.get("generated_at"),
    )
    target.write_text(format_text_report(report), encoding="utf-8")
    logger.info("Saved text analytics report to %s", target)
    return target
