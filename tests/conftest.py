"""Shared pytest fixtures for unit and integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    """Return the path to the local HTML fixtures directory."""
    return FIXTURES_DIR


@pytest.fixture
def listing_page_1_html() -> str:
    """Return local HTML fixture for catalogue listing page 1."""
    return (FIXTURES_DIR / "listing_page_1.html").read_text(encoding="utf-8")


@pytest.fixture
def listing_page_2_html() -> str:
    """Return local HTML fixture for catalogue listing page 2 (final page)."""
    return (FIXTURES_DIR / "listing_page_2.html").read_text(encoding="utf-8")


@pytest.fixture
def listing_missing_fields_html() -> str:
    """Return local HTML fixture containing cards with missing/invalid fields."""
    return (FIXTURES_DIR / "listing_missing_fields.html").read_text(encoding="utf-8")


@pytest.fixture
def product_detail_html() -> str:
    """Return local HTML fixture for an individual book product page."""
    return (FIXTURES_DIR / "product_detail.html").read_text(encoding="utf-8")
