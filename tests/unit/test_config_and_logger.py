"""Unit tests for `webscrape_analytics.config` and `webscrape_analytics.logger`."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from webscrape_analytics.config import load_settings
from webscrape_analytics.logger import setup_logging


@pytest.mark.unit
def test_load_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "BASE_URL=https://example.org/books/",
                "MAX_PAGES=3",
                "RATE_LIMIT_SECONDS=1.25",
                "RESPECT_ROBOTS_TXT=true",
                "LOG_LEVEL=debug",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("BASE_URL", raising=False)
    monkeypatch.delenv("MAX_PAGES", raising=False)
    monkeypatch.delenv("RATE_LIMIT_SECONDS", raising=False)
    monkeypatch.delenv("RESPECT_ROBOTS_TXT", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)

    settings = load_settings(env_file=env_file)
    assert settings.base_url == "https://example.org/books/"
    assert settings.max_pages == 3
    assert settings.rate_limit_seconds == 1.25
    assert settings.respect_robots_txt is True
    assert settings.log_level == "DEBUG"


@pytest.mark.unit
def test_load_settings_rejects_invalid_max_pages(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")
    monkeypatch.setenv("MAX_PAGES", "0")

    with pytest.raises(ValueError, match="MAX_PAGES must be >= 1"):
        load_settings(env_file=empty_env)


@pytest.mark.unit
def test_setup_logging_creates_file_and_is_idempotent(tmp_path: Path) -> None:
    log_file = tmp_path / "logs" / "app.log"
    logger = setup_logging(level="INFO", log_file=log_file)
    initial_count = len(logger.handlers)

    # Calling setup_logging again with the same file must not duplicate handlers.
    logger_again = setup_logging(level="INFO", log_file=log_file)
    assert logger_again is logger
    assert len(logger_again.handlers) == initial_count

    logger.info("Phase 8 logger verification")
    for handler in logger.handlers:
        handler.flush()
    assert log_file.exists()
    assert "Phase 8 logger verification" in log_file.read_text(encoding="utf-8")

    # Clean up file handlers added in this test so pytest tmp_path cleanup succeeds cleanly.
    for handler in list(logger.handlers):
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == log_file:
            logger.removeHandler(handler)
            handler.close()
