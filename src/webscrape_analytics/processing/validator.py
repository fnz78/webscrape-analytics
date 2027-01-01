"""Data validation module.

Responsibility:
    Verify that extracted and cleaned book records satisfy required schema,
    type, range, URL, timestamp, and completeness constraints before export.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from webscrape_analytics.models import BookRecord, ValidationResult
from webscrape_analytics.processing.cleaner import (
    AVAILABILITY_IN_STOCK,
    AVAILABILITY_OUT_OF_STOCK,
)

logger = logging.getLogger(__name__)

VALID_AVAILABILITY_VALUES = frozenset({AVAILABILITY_IN_STOCK, AVAILABILITY_OUT_OF_STOCK})


def _is_valid_http_url(url: str | None) -> bool:
    """Return True if `url` is an absolute HTTP or HTTPS URL with a network location."""
    if not url or not isinstance(url, str):
        return False
    parsed = urlsplit(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _is_valid_iso_timestamp(timestamp: str | None) -> bool:
    """Return True if `timestamp` parses as an ISO-8601 datetime string."""
    if not timestamp or not isinstance(timestamp, str):
        return False
    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _extract_field(record: BookRecord | Mapping[str, Any], name: str) -> Any:
    """Retrieve a field value from either a `BookRecord` or mapping."""
    if isinstance(record, Mapping):
        return record.get(name)
    return getattr(record, name, None)


def validate_record(record: BookRecord | Mapping[str, Any]) -> ValidationResult:
    """Validate a single `BookRecord` (or cleaned dict) and return any discovered errors."""
    errors: list[str] = []

    product_id = _extract_field(record, "product_id")
    if not isinstance(product_id, str) or not product_id.strip():
        errors.append("Missing or empty 'product_id'.")

    title = _extract_field(record, "title")
    if not isinstance(title, str) or not title.strip():
        errors.append("Missing or empty 'title'.")

    category = _extract_field(record, "category")
    if not isinstance(category, str) or not category.strip():
        errors.append("Missing or empty 'category'.")

    price = _extract_field(record, "price_gbp")
    if price is None and isinstance(record, Mapping):
        price = record.get("price")
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        errors.append(f"Invalid 'price_gbp': expected numeric value, got {price!r}.")
    elif not math.isfinite(price) or price < 0:
        errors.append(f"Invalid 'price_gbp': must be finite and >= 0, got {price!r}.")

    rating = _extract_field(record, "rating")
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        errors.append(f"Invalid 'rating': expected integer 1-5, got {rating!r}.")

    availability = _extract_field(record, "availability")
    if availability not in VALID_AVAILABILITY_VALUES:
        errors.append(
            f"Invalid 'availability': expected one of {sorted(VALID_AVAILABILITY_VALUES)}, "
            f"got {availability!r}."
        )

    stock_count = _extract_field(record, "stock_count")
    if stock_count is not None and (
        isinstance(stock_count, bool) or not isinstance(stock_count, int) or stock_count < 0
    ):
        errors.append(f"Invalid 'stock_count': expected integer >= 0, got {stock_count!r}.")

    num_reviews = _extract_field(record, "num_reviews")
    if num_reviews is not None and (
        isinstance(num_reviews, bool) or not isinstance(num_reviews, int) or num_reviews < 0
    ):
        errors.append(f"Invalid 'num_reviews': expected integer >= 0, got {num_reviews!r}.")

    product_url = _extract_field(record, "product_url")
    if not _is_valid_http_url(product_url):
        errors.append(f"Invalid 'product_url': expected HTTP(S) URL, got {product_url!r}.")

    extracted_at = _extract_field(record, "extracted_at")
    if not _is_valid_iso_timestamp(extracted_at):
        errors.append(f"Invalid 'extracted_at': expected ISO-8601 timestamp, got {extracted_at!r}.")

    return ValidationResult(is_valid=not errors, errors=errors)


def validate_records(
    records: Sequence[BookRecord | Mapping[str, Any]],
) -> tuple[list[Any], list[tuple[Any, ValidationResult]]]:
    """Validate a sequence of records, returning `(valid_records, invalid_with_results)`."""
    valid: list[Any] = []
    invalid: list[tuple[Any, ValidationResult]] = []

    for index, record in enumerate(records):
        result = validate_record(record)
        if result.is_valid:
            valid.append(record)
        else:
            invalid.append((record, result))
            logger.warning(
                "Validation failed for record %d: %s",
                index,
                "; ".join(result.errors),
            )

    return valid, invalid
