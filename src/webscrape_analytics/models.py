"""Shared domain data models.

Responsibility:
    Define typed representations for raw scraped book records, cleaned book
    records, validation outcomes, and transformation summaries passed between layers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class RawBookRecord:
    """Unprocessed book attributes extracted directly from HTML."""

    title: str | None = None
    price: str | float | None = None
    rating: str | int | None = None
    availability: str | None = None
    category: str | None = None
    product_url: str | None = None
    upc: str | None = None
    description: str | None = None
    num_reviews: str | int | None = None


@dataclass(slots=True)
class BookRecord:
    """Cleaned and validated book record ready for analytics and export."""

    product_id: str
    title: str
    price_gbp: float
    rating: int
    availability: str
    in_stock: bool
    stock_count: int
    category: str
    product_url: str
    extracted_at: str
    upc: str | None = None
    description: str | None = None
    num_reviews: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert this book record into a plain JSON-serializable dictionary."""
        return asdict(self)


@dataclass(slots=True)
class ValidationResult:
    """Outcome of validating a single book record."""

    is_valid: bool
    errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TransformationResult:
    """Summary of a batch cleaning, deduplication, and validation run."""

    valid_records: list[BookRecord] = field(default_factory=list)
    invalid_records: list[tuple[dict[str, Any], ValidationResult]] = field(default_factory=list)
    duplicate_count: int = 0
    total_input: int = 0
