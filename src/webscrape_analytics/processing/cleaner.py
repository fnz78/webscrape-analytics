"""Data cleaning and transformation module.

Responsibility:
    Normalize raw scraped values (whitespace, prices, star ratings, availability
    statuses, stable product identifiers, UTC extraction timestamps) and remove
    duplicate records before validation, export, and analytics.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from webscrape_analytics.models import (
    BookRecord,
    RawBookRecord,
    TransformationResult,
    ValidationResult,
)

logger = logging.getLogger(__name__)

RATING_WORD_TO_INT: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}

AVAILABILITY_IN_STOCK = "in_stock"
AVAILABILITY_OUT_OF_STOCK = "out_of_stock"
AVAILABILITY_UNKNOWN = "unknown"

_WHITESPACE_RE = re.compile(r"\s+")
_PRICE_CLEAN_RE = re.compile(r"[^0-9.\-]")
_STOCK_COUNT_RE = re.compile(r"\((\d+)\s+available\)", re.IGNORECASE)
_INT_RE = re.compile(r"\d+")


def utc_timestamp_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def clean_text(raw_text: str | None) -> str:
    """Normalize Unicode and collapse leading, trailing, and repeated whitespace."""
    if raw_text is None:
        return ""
    normalized = unicodedata.normalize("NFKC", str(raw_text))
    return _WHITESPACE_RE.sub(" ", normalized).strip()


def clean_price(raw_price: str | int | float | None) -> float:
    """Convert a raw currency value (e.g., '£51.77' or 'Â£51.77') into a float."""
    if raw_price is None or isinstance(raw_price, bool):
        raise ValueError(f"Price value is missing or invalid: {raw_price!r}")

    if isinstance(raw_price, (int, float)):
        value = float(raw_price)
    else:
        cleaned = clean_text(raw_price).replace(",", "")
        numeric_text = _PRICE_CLEAN_RE.sub("", cleaned)
        if not numeric_text:
            raise ValueError(f"No numeric price found in {raw_price!r}")
        value = float(numeric_text)

    if not math.isfinite(value) or value < 0:
        raise ValueError(f"Price must be a finite non-negative number, got {value!r}")

    return round(value, 2)


def clean_rating(raw_rating: str | int | None) -> int:
    """Convert a textual rating (e.g., 'Three') or numeric string into an integer (1-5)."""
    if raw_rating is None or isinstance(raw_rating, bool):
        raise ValueError(f"Rating value is missing or invalid: {raw_rating!r}")

    if isinstance(raw_rating, int):
        rating = raw_rating
    else:
        text = clean_text(raw_rating).lower()
        if text in RATING_WORD_TO_INT:
            rating = RATING_WORD_TO_INT[text]
        else:
            tokens = text.split()
            matched_word = next((t for t in tokens if t in RATING_WORD_TO_INT), None)
            if matched_word is not None:
                rating = RATING_WORD_TO_INT[matched_word]
            else:
                digit_match = _INT_RE.search(text)
                if not digit_match:
                    raise ValueError(f"Unrecognized star rating: {raw_rating!r}")
                rating = int(digit_match.group(0))

    if not 1 <= rating <= 5:
        raise ValueError(f"Rating must be between 1 and 5, got {rating}")

    return rating


def parse_availability(raw_availability: str | None) -> tuple[str, bool, int]:
    """Standardize availability text into `(status, in_stock, stock_count)`."""
    text = clean_text(raw_availability)
    if not text:
        return AVAILABILITY_UNKNOWN, False, 0

    lowered = text.lower()
    if lowered in {AVAILABILITY_IN_STOCK, "available"}:
        return AVAILABILITY_IN_STOCK, True, 0
    if lowered in {AVAILABILITY_OUT_OF_STOCK, "unavailable"}:
        return AVAILABILITY_OUT_OF_STOCK, False, 0

    count_match = _STOCK_COUNT_RE.search(text)
    stock_count = int(count_match.group(1)) if count_match else 0

    if "out of stock" in lowered or "unavailable" in lowered:
        return AVAILABILITY_OUT_OF_STOCK, False, 0
    if "in stock" in lowered or "available" in lowered:
        return AVAILABILITY_IN_STOCK, True, stock_count

    return AVAILABILITY_UNKNOWN, False, 0


def parse_review_count(raw_reviews: str | int | None) -> int:
    """Convert raw review count text or integer to a non-negative integer."""
    if raw_reviews is None or isinstance(raw_reviews, bool):
        return 0
    if isinstance(raw_reviews, int):
        return max(0, raw_reviews)
    cleaned = clean_text(raw_reviews)
    if not cleaned:
        return 0
    match = _INT_RE.search(cleaned)
    if not match:
        raise ValueError(f"Invalid review count: {raw_reviews!r}")
    return int(match.group(0))


def normalize_product_url(product_url: str | None) -> str:
    """Normalize a product URL for reliable duplicate detection."""
    cleaned = clean_text(product_url)
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, "")
    )


def build_product_id(product_url: str | None, upc: str | None = None) -> str:
    """Generate a stable identifier for deduplication using UPC or canonical URL slug."""
    cleaned_upc = clean_text(upc).lower() if upc else ""
    if cleaned_upc:
        return f"upc:{cleaned_upc}"

    cleaned_url = clean_text(product_url)
    if cleaned_url:
        parsed = urlsplit(cleaned_url)
        path_parts = [part for part in parsed.path.split("/") if part and part != "index.html"]
        if path_parts:
            slug = path_parts[-1].lower()
            if slug:
                return f"slug:{slug}"
        digest = hashlib.sha256(cleaned_url.encode("utf-8")).hexdigest()[:16]
        return f"url:{digest}"

    return ""


def _record_to_mapping(raw_record: RawBookRecord | Mapping[str, Any]) -> dict[str, Any]:
    """Normalize either a `RawBookRecord` or dictionary into a plain mapping."""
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


def clean_record(
    raw_record: RawBookRecord | Mapping[str, Any],
    *,
    extracted_at: str | None = None,
) -> BookRecord:
    """Transform a raw book record into a cleaned `BookRecord`."""
    data = _record_to_mapping(raw_record)
    title = clean_text(data.get("title"))
    category = clean_text(data.get("category"))
    product_url = clean_text(data.get("product_url"))
    upc = clean_text(data.get("upc")) or None
    description = clean_text(data.get("description")) or None

    price_source = data.get("price_gbp") if "price_gbp" in data else data.get("price")
    price_gbp = clean_price(price_source)
    rating = clean_rating(data.get("rating"))
    availability, in_stock, stock_count = parse_availability(data.get("availability"))

    if data.get("stock_count") is not None and stock_count == 0:
        stock_count = int(data["stock_count"])
    if data.get("in_stock") is not None and availability == AVAILABILITY_UNKNOWN:
        in_stock = bool(data["in_stock"])
        availability = AVAILABILITY_IN_STOCK if in_stock else AVAILABILITY_OUT_OF_STOCK

    num_reviews = parse_review_count(data.get("num_reviews"))
    product_id = clean_text(data.get("product_id")) or build_product_id(product_url, upc=upc)
    timestamp = clean_text(extracted_at or data.get("extracted_at")) or utc_timestamp_iso()

    return BookRecord(
        product_id=product_id,
        title=title,
        price_gbp=price_gbp,
        rating=rating,
        availability=availability,
        in_stock=in_stock,
        stock_count=stock_count,
        category=category,
        product_url=product_url,
        extracted_at=timestamp,
        upc=upc,
        description=description,
        num_reviews=num_reviews,
    )


def deduplicate_records(records: Sequence[BookRecord]) -> tuple[list[BookRecord], int]:
    """Remove duplicate `BookRecord` entries using normalized product URLs and stable IDs."""
    seen_urls: set[str] = set()
    seen_ids: set[str] = set()
    unique: list[BookRecord] = []
    duplicates = 0

    for record in records:
        norm_url = normalize_product_url(record.product_url)
        stable_id = record.product_id or build_product_id(record.product_url, upc=record.upc)

        is_duplicate = (norm_url and norm_url in seen_urls) or (
            stable_id and stable_id in seen_ids
        )
        if is_duplicate:
            duplicates += 1
            logger.debug(
                "Dropped duplicate record (product_id=%s, url=%s, title=%s)",
                stable_id,
                record.product_url,
                record.title,
            )
            continue

        if norm_url:
            seen_urls.add(norm_url)
        if stable_id:
            seen_ids.add(stable_id)
        unique.append(record)

    return unique, duplicates


def transform_records(
    raw_records: Sequence[RawBookRecord | Mapping[str, Any]],
    *,
    extracted_at: str | None = None,
) -> TransformationResult:
    """Clean, validate, and deduplicate a batch of raw scraped book records."""
    from webscrape_analytics.processing.validator import validate_record

    if not raw_records:
        logger.info("Received empty dataset for transformation; returning 0 records.")
        return TransformationResult()

    batch_timestamp = extracted_at or utc_timestamp_iso()
    cleaned_candidates: list[BookRecord] = []
    invalid_records: list[tuple[dict[str, Any], ValidationResult]] = []

    for index, raw_record in enumerate(raw_records):
        if not isinstance(raw_record, (RawBookRecord, Mapping)):
            reason = (
                f"Malformed record entry: expected mapping or RawBookRecord, "
                f"got {type(raw_record).__name__}."
            )
            result = ValidationResult(is_valid=False, errors=[reason])
            invalid_records.append(({"raw_value": repr(raw_record)}, result))
            logger.warning("Record %d rejected before cleaning: %s", index, reason)
            continue

        raw_mapping = _record_to_mapping(raw_record)
        try:
            cleaned = clean_record(raw_mapping, extracted_at=batch_timestamp)
        except (ValueError, TypeError) as exc:
            result = ValidationResult(is_valid=False, errors=[str(exc)])
            invalid_records.append((raw_mapping, result))
            logger.warning(
                "Record %d failed cleaning (url=%s): %s",
                index,
                raw_mapping.get("product_url"),
                exc,
            )
            continue

        validation = validate_record(cleaned)
        if not validation.is_valid:
            invalid_records.append((cleaned.to_dict(), validation))
            logger.warning(
                "Record %d failed validation (id=%s, url=%s): %s",
                index,
                cleaned.product_id,
                cleaned.product_url,
                "; ".join(validation.errors),
            )
            continue

        cleaned_candidates.append(cleaned)

    unique_records, duplicate_count = deduplicate_records(cleaned_candidates)
    logger.info(
        "Transformed %d records: %d valid unique, %d invalid, %d duplicates removed.",
        len(raw_records),
        len(unique_records),
        len(invalid_records),
        duplicate_count,
    )
    return TransformationResult(
        valid_records=unique_records,
        invalid_records=invalid_records,
        duplicate_count=duplicate_count,
        total_input=len(raw_records),
    )
