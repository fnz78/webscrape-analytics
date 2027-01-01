"""Smoke tests verifying the initialized package structure and metadata."""

from __future__ import annotations

import pytest

import webscrape_analytics


@pytest.mark.unit
def test_package_exposes_version() -> None:
    """Package should expose a non-empty semantic version string."""
    assert isinstance(webscrape_analytics.__version__, str)
    assert webscrape_analytics.__version__
