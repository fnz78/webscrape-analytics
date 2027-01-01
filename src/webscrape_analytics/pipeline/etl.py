"""ETL orchestration module.

Responsibility:
    Coordinate the Extract -> Transform -> Validate workflow by connecting the
    scraping engine (`webscrape_analytics.scraping`), cleaner
    (`webscrape_analytics.processing.cleaner`), and validator
    (`webscrape_analytics.processing.validator`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from webscrape_analytics.config import Settings
from webscrape_analytics.models import (
    BookRecord,
    RawBookRecord,
    TransformationResult,
    ValidationResult,
)
from webscrape_analytics.processing.cleaner import transform_records, utc_timestamp_iso
from webscrape_analytics.scraping.client import HttpClient
from webscrape_analytics.scraping.pagination import PaginationResult, paginate_catalogue

logger = logging.getLogger(__name__)

BOOK_DATAFRAME_COLUMNS: tuple[str, ...] = (
    "product_id",
    "title",
    "price_gbp",
    "rating",
    "availability",
    "in_stock",
    "stock_count",
    "category",
    "product_url",
    "extracted_at",
    "upc",
    "description",
    "num_reviews",
)


@dataclass(slots=True)
class ETLResult:
    """Structured outcome of an Extract–Transform–Validate pipeline run."""

    valid_records: list[BookRecord] = field(default_factory=list)
    invalid_records: list[tuple[dict[str, Any], ValidationResult]] = field(default_factory=list)
    raw_records: list[RawBookRecord | Mapping[str, Any]] = field(default_factory=list)
    duplicate_count: int = 0
    total_extracted: int = 0
    pages_processed: list[str] = field(default_factory=list)
    failed_pages: dict[str, str] = field(default_factory=dict)
    skipped_pages: dict[str, str] = field(default_factory=dict)
    extraction_errors: list[str] = field(default_factory=list)
    stop_reason: str = "completed"
    extracted_at: str = ""

    def summary_counts(self) -> dict[str, int]:
        """Return compact integer counts describing the pipeline run."""
        return {
            "pages_processed": len(self.pages_processed),
            "pages_failed": len(self.failed_pages),
            "pages_skipped": len(self.skipped_pages),
            "total_extracted": self.total_extracted,
            "valid_records": len(self.valid_records),
            "invalid_records": len(self.invalid_records),
            "duplicates_removed": self.duplicate_count,
            "extraction_errors": len(self.extraction_errors),
        }

    def to_dataframe(self) -> pd.DataFrame:
        """Convert valid `BookRecord` entries into a typed Pandas DataFrame.

        Returns an empty DataFrame with the canonical schema when there are no
        valid records so downstream analytics and exporters remain predictable.
        """
        if not self.valid_records:
            return pd.DataFrame(columns=list(BOOK_DATAFRAME_COLUMNS))
        rows = [record.to_dict() for record in self.valid_records]
        return pd.DataFrame(rows, columns=list(BOOK_DATAFRAME_COLUMNS))


def extract_stage(
    settings: Settings,
    *,
    client: HttpClient | None = None,
) -> PaginationResult:
    """Run the Extract stage across permitted catalogue pages."""
    start_url = settings.base_url
    if client is not None:
        logger.info(
            "Starting extraction stage from %s (max_pages=%s)",
            start_url,
            settings.max_pages,
        )
        return paginate_catalogue(
            client,
            start_url,
            max_pages=settings.max_pages,
        )

    with HttpClient(
        user_agent=settings.user_agent,
        timeout_seconds=settings.request_timeout_seconds,
        max_retries=settings.max_retries,
        retry_backoff_seconds=settings.retry_backoff_seconds,
        rate_limit_seconds=settings.rate_limit_seconds,
        respect_robots_txt=settings.respect_robots_txt,
    ) as managed_client:
        logger.info(
            "Starting extraction stage from %s (max_pages=%s)",
            start_url,
            settings.max_pages,
        )
        return paginate_catalogue(
            managed_client,
            start_url,
            max_pages=settings.max_pages,
        )


def transform_and_validate_stage(
    raw_records: Sequence[RawBookRecord | Mapping[str, Any]],
    *,
    extracted_at: str | None = None,
) -> TransformationResult:
    """Run the Transform & Validate stage over extracted records."""
    timestamp = extracted_at or utc_timestamp_iso()
    logger.info(
        "Starting transform & validate stage for %d raw record(s) (timestamp=%s)",
        len(raw_records),
        timestamp,
    )
    return transform_records(raw_records, extracted_at=timestamp)


def run_etl(
    settings: Settings,
    *,
    client: HttpClient | None = None,
    raw_records: Sequence[RawBookRecord | Mapping[str, Any]] | None = None,
    extracted_at: str | None = None,
) -> ETLResult:
    """Coordinate extraction, transformation, validation, and deduplication.

    Passing `raw_records` bypasses HTTP extraction (useful for offline replay
    or tests). Passing `client` lets callers supply a configured/mocked client.
    """
    run_timestamp = extracted_at or utc_timestamp_iso()

    if raw_records is None:
        pagination_result = extract_stage(settings, client=client)
        extracted_items: Sequence[RawBookRecord | Mapping[str, Any]] = pagination_result.records
        pages_processed = pagination_result.pages_processed
        failed_pages = pagination_result.failed_pages
        skipped_pages = pagination_result.skipped_pages
        extraction_errors = pagination_result.extraction_errors
        stop_reason = pagination_result.stop_reason
    else:
        extracted_items = raw_records
        pages_processed = []
        failed_pages = {}
        skipped_pages = {}
        extraction_errors = []
        stop_reason = "provided_records"

    transformed = transform_and_validate_stage(extracted_items, extracted_at=run_timestamp)

    result = ETLResult(
        valid_records=transformed.valid_records,
        invalid_records=transformed.invalid_records,
        raw_records=list(extracted_items),
        duplicate_count=transformed.duplicate_count,
        total_extracted=transformed.total_input,
        pages_processed=pages_processed,
        failed_pages=failed_pages,
        skipped_pages=skipped_pages,
        extraction_errors=extraction_errors,
        stop_reason=stop_reason,
        extracted_at=run_timestamp,
    )

    counts = result.summary_counts()
    logger.info(
        "ETL complete (stop_reason=%s): %s",
        result.stop_reason,
        ", ".join(f"{key}={value}" for key, value in counts.items()),
    )
    return result


def run_pipeline(settings: Settings) -> dict[str, int]:
    """Execute the ETL pipeline and return run summary counts."""
    return run_etl(settings).summary_counts()
