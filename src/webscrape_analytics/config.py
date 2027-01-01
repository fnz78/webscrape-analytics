"""Application configuration loaded from environment variables.

Responsibility:
    Centralize runtime settings (target URL, HTTP retry/rate-limit parameters,
    robots.txt policy, output paths, and logging configuration) backed by `.env` files.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True, slots=True)
class Settings:
    """Typed configuration container for the ETL application."""

    base_url: str = "https://books.toscrape.com/"
    request_timeout_seconds: int = 15
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    rate_limit_seconds: float = 0.5
    user_agent: str = "webscrape-analytics/0.1.0 (educational-project; +https://books.toscrape.com/)"
    respect_robots_txt: bool = True
    max_pages: int | None = None
    raw_data_dir: Path = Path("data/raw")
    processed_data_dir: Path = Path("data/processed")
    reports_dir: Path = Path("data/reports")
    export_csv_filename: str = "books.csv"
    export_json_filename: str = "books.json"
    raw_json_filename: str = "books_raw.json"
    report_json_filename: str = "summary_report.json"
    report_txt_filename: str = "analytics_report.txt"
    log_dir: Path = Path("logs")
    log_level: str = "INFO"
    log_file: Path = Path("logs/webscrape_analytics.log")


def _get_optional_int(name: str) -> int | None:
    """Read an optional positive integer environment variable."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    value = int(raw)
    if value < 1:
        raise ValueError(f"Environment variable {name} must be >= 1, got {value}.")
    return value


def _get_bool(name: str, default: bool) -> bool:
    """Read a boolean environment variable."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(env_file: Path | None = None) -> Settings:
    """Load application settings from environment variables and an optional `.env` file."""
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=False)
    else:
        load_dotenv(override=False)

    defaults = Settings()
    return Settings(
        base_url=os.getenv("BASE_URL", defaults.base_url).strip() or defaults.base_url,
        request_timeout_seconds=int(
            os.getenv("REQUEST_TIMEOUT_SECONDS", str(defaults.request_timeout_seconds))
        ),
        max_retries=int(os.getenv("MAX_RETRIES", str(defaults.max_retries))),
        retry_backoff_seconds=float(
            os.getenv("RETRY_BACKOFF_SECONDS", str(defaults.retry_backoff_seconds))
        ),
        rate_limit_seconds=float(
            os.getenv("RATE_LIMIT_SECONDS", str(defaults.rate_limit_seconds))
        ),
        user_agent=os.getenv("USER_AGENT", defaults.user_agent).strip() or defaults.user_agent,
        respect_robots_txt=_get_bool("RESPECT_ROBOTS_TXT", defaults.respect_robots_txt),
        max_pages=_get_optional_int("MAX_PAGES"),
        raw_data_dir=Path(os.getenv("RAW_DATA_DIR", str(defaults.raw_data_dir))),
        processed_data_dir=Path(
            os.getenv("PROCESSED_DATA_DIR", str(defaults.processed_data_dir))
        ),
        reports_dir=Path(os.getenv("REPORTS_DIR", str(defaults.reports_dir))),
        export_csv_filename=os.getenv("EXPORT_CSV_FILENAME", defaults.export_csv_filename),
        export_json_filename=os.getenv("EXPORT_JSON_FILENAME", defaults.export_json_filename),
        raw_json_filename=os.getenv("RAW_JSON_FILENAME", defaults.raw_json_filename),
        report_json_filename=os.getenv("REPORT_JSON_FILENAME", defaults.report_json_filename),
        report_txt_filename=os.getenv("REPORT_TXT_FILENAME", defaults.report_txt_filename),
        log_dir=Path(os.getenv("LOG_DIR", str(defaults.log_dir))),
        log_level=os.getenv("LOG_LEVEL", defaults.log_level).strip().upper() or defaults.log_level,
        log_file=Path(os.getenv("LOG_FILE", str(defaults.log_file))),
    )
