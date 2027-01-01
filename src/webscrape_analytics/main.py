"""Command-line entry point for webscrape-analytics.

Responsibility:
    Parse CLI arguments, load configuration, initialize logging, coordinate
    the existing ETL, export, and analytics modules, display progress and
    summary output, and return well-defined process exit codes.

    Works completely independently of the Streamlit dashboard.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from webscrape_analytics import __version__
from webscrape_analytics.analytics.report import (
    generate_summary_report,
    save_report,
    save_text_report,
)
from webscrape_analytics.config import Settings, load_settings
from webscrape_analytics.logger import setup_logging
from webscrape_analytics.pipeline.etl import ETLResult, run_etl
from webscrape_analytics.pipeline.exporter import OverwritePolicy, export_dataset_bundle
from webscrape_analytics.scraping.client import HttpClientError

logger = logging.getLogger(__name__)

EXIT_SUCCESS = 0
EXIT_ERROR = 1
EXIT_INTERRUPTED = 130


def _positive_int(raw: str) -> int:
    """Validate that a CLI integer argument is strictly positive."""
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected a positive integer, got {raw!r}.") from exc
    if value < 1:
        raise argparse.ArgumentTypeError(f"Expected a positive integer (>= 1), got {value}.")
    return value


def _non_negative_float(raw: str) -> float:
    """Validate that a CLI float argument is non-negative."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Expected a non-negative number, got {raw!r}.") from exc
    if value < 0:
        raise argparse.ArgumentTypeError(f"Expected a non-negative number (>= 0), got {value}.")
    return value


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser for `webscrape-analytics`."""
    parser = argparse.ArgumentParser(
        prog="webscrape-analytics",
        description="Automated ETL web scraping and analytics CLI for Books to Scrape.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    scrape_parser = subparsers.add_parser(
        "scrape",
        help="Run the complete ETL pipeline: scrape, clean, validate, export, and report.",
    )
    scrape_parser.add_argument(
        "--base-url",
        type=str,
        default=None,
        help="Starting catalogue URL (defaults to BASE_URL from settings/.env).",
    )
    scrape_parser.add_argument(
        "--max-pages",
        type=_positive_int,
        default=None,
        help="Maximum number of catalogue pages to process.",
    )
    scrape_parser.add_argument(
        "--delay",
        type=_non_negative_float,
        default=None,
        help="Minimum delay in seconds between HTTP requests.",
    )
    scrape_parser.add_argument(
        "--overwrite-policy",
        choices=[policy.value for policy in OverwritePolicy],
        default=OverwritePolicy.VERSION.value,
        help="How to handle existing output files (default: version).",
    )
    scrape_parser.add_argument(
        "--top-n",
        type=_positive_int,
        default=5,
        help="Number of top books to include in report rankings (default: 5).",
    )
    scrape_parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to a custom .env configuration file.",
    )
    scrape_parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default=None,
        help="Override configured logging level.",
    )

    return parser


def _apply_cli_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    """Return a `Settings` copy with explicitly supplied CLI flags applied."""
    overrides: dict[str, object] = {}
    if args.base_url is not None:
        overrides["base_url"] = args.base_url
    if args.max_pages is not None:
        overrides["max_pages"] = args.max_pages
    if args.delay is not None:
        overrides["rate_limit_seconds"] = args.delay
    if args.log_level is not None:
        overrides["log_level"] = args.log_level
    return replace(settings, **overrides) if overrides else settings


def _print_summary(etl_result: ETLResult, output_paths: dict[str, Path]) -> None:
    """Print a concise human-readable summary of the ETL run and generated files."""
    counts = etl_result.summary_counts()
    print("\nPipeline Summary")
    print("----------------")
    print(f"Stop reason         : {etl_result.stop_reason}")
    print(f"Pages processed     : {counts['pages_processed']}")
    print(f"Pages failed        : {counts['pages_failed']}")
    print(f"Pages skipped       : {counts['pages_skipped']}")
    print(f"Records extracted   : {counts['total_extracted']}")
    print(f"Valid records       : {counts['valid_records']}")
    print(f"Rejected records    : {counts['invalid_records']}")
    print(f"Duplicates removed  : {counts['duplicates_removed']}")
    print(f"Extraction errors   : {counts['extraction_errors']}")

    print("\nGenerated Files")
    print("---------------")
    for label, path in output_paths.items():
        print(f"{label:<18}: {path}")


def _run_scrape_command(args: argparse.Namespace) -> int:
    """Execute the `scrape` subcommand by coordinating existing modules."""
    try:
        settings = _apply_cli_overrides(load_settings(env_file=args.env_file), args)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    setup_logging(level=settings.log_level, log_file=settings.log_file)
    policy = OverwritePolicy(args.overwrite_policy)

    print(
        f"Starting webscrape-analytics ETL pipeline\n"
        f"  Target URL       : {settings.base_url}\n"
        f"  Max pages        : {settings.max_pages if settings.max_pages else 'all permitted'}\n"
        f"  Rate limit (sec) : {settings.rate_limit_seconds}\n"
        f"  Overwrite policy : {policy.value}"
    )

    try:
        print("\n[1/3] Running extraction, transformation, and validation...")
        etl_result = run_etl(settings)

        if (
            etl_result.stop_reason in {"fetch_failed", "robots_disallowed"}
            and not etl_result.valid_records
            and not etl_result.raw_records
        ):
            logger.error(
                "ETL halted before collecting any records (stop_reason=%s).",
                etl_result.stop_reason,
            )
            _print_summary(etl_result, {})
            print(
                f"\nError: Pipeline failed during extraction ({etl_result.stop_reason}). "
                f"Check {settings.log_file} for details.",
                file=sys.stderr,
            )
            return EXIT_ERROR

        print("[2/3] Exporting raw and processed datasets (CSV + JSON)...")
        output_paths = export_dataset_bundle(
            raw_records=etl_result.raw_records,
            processed_records=etl_result.valid_records,
            settings=settings,
            extracted_at=etl_result.extracted_at,
            overwrite_policy=policy,
        )

        print("[3/3] Generating analytical summary reports...")
        report = generate_summary_report(
            etl_result.to_dataframe(),
            top_n=args.top_n,
            duplicates_removed=etl_result.duplicate_count,
            generated_at=etl_result.extracted_at,
        )
        output_paths["report_json"] = save_report(
            report,
            settings.reports_dir / settings.report_json_filename,
            overwrite_policy=policy,
        )
        output_paths["report_txt"] = save_text_report(
            report,
            settings.reports_dir / settings.report_txt_filename,
            overwrite_policy=policy,
        )

    except HttpClientError as exc:
        logger.error("Network/HTTP error during pipeline execution: %s", exc)
        print(f"\nError: Network failure — {exc}", file=sys.stderr)
        return EXIT_ERROR
    except FileExistsError as exc:
        logger.error("Refused to overwrite existing output file: %s", exc)
        print(f"\nError: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        logger.warning("Pipeline interrupted by user.")
        print("\nInterrupted by user.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception as exc:
        logger.exception("Unexpected error during pipeline execution: %s", exc)
        print(f"\nUnexpected error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    _print_summary(etl_result, output_paths)

    if etl_result.failed_pages:
        print(
            "\nWarning: One or more pages failed during extraction. "
            f"Check {settings.log_file} for details.",
            file=sys.stderr,
        )
        return EXIT_ERROR

    return EXIT_SUCCESS


def main(argv: Sequence[str] | None = None) -> int:
    """Run the webscrape-analytics command-line interface."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scrape":
        return _run_scrape_command(args)

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
