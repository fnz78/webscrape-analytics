"""Streamlit analytics dashboard for webscrape-analytics.

Responsibility:
    Provide a clean, minimal 6-page interface integrating directly with the
    existing backend ETL, export, and analytics modules without duplicating
    scraping or transformation logic.

Pages:
    1. Dashboard        - Real KPIs and recent scraping activity
    2. Run Scraper      - Explicit user-triggered ETL execution with guards
    3. Dataset Explorer - Interactive table, filters, sorting, and downloads
    4. Analytics        - Interactive Plotly visualizations
    5. Reports          - View and download generated TXT/JSON reports
    6. Settings         - Safe request delay configuration and output paths
"""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

# Ensure `src/` is importable when launched directly via `streamlit run .../app.py`.
_SRC_DIR = Path(__file__).resolve().parents[2]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from webscrape_analytics.analytics.report import (  # noqa: E402
    format_text_report,
    generate_summary_report,
    save_report,
    save_text_report,
)
from webscrape_analytics.config import Settings, load_settings  # noqa: E402
from webscrape_analytics.dashboard.charts import (  # noqa: E402
    build_availability_chart,
    build_category_distribution_chart,
    build_price_by_category_chart,
    build_price_distribution_chart,
    build_rating_distribution_chart,
)
from webscrape_analytics.dashboard.data_loader import (  # noqa: E402
    dataframe_to_csv_bytes,
    dataframe_to_json_bytes,
    filter_dataset,
    find_latest_file,
    list_dataset_artifacts,
    list_matching_files,
    load_json_report,
    load_processed_dataset,
    load_text_report,
)
from webscrape_analytics.logger import setup_logging  # noqa: E402
from webscrape_analytics.pipeline.etl import run_etl  # noqa: E402
from webscrape_analytics.pipeline.exporter import (  # noqa: E402
    OverwritePolicy,
    export_dataset_bundle,
)
from webscrape_analytics.scraping.client import HttpClientError  # noqa: E402

PAGES: tuple[str, ...] = (
    "Dashboard",
    "Run Scraper",
    "Dataset Explorer",
    "Analytics",
    "Reports",
    "Settings",
)

MIN_SAFE_DELAY_SECONDS = 0.2
MAX_SAFE_DELAY_SECONDS = 10.0


def _get_file_mtime(path: Path | None) -> float:
    """Return file mtime for cache invalidation, or 0.0 when missing."""
    if path is None or not path.exists():
        return 0.0
    return path.stat().st_mtime


@st.cache_data(show_spinner=False)
def _cached_load_csv(path_str: str, _mtime: float) -> pd.DataFrame:
    """Cache processed CSV loading keyed by path and modification time."""
    return load_processed_dataset(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_load_json_report(path_str: str, _mtime: float) -> dict[str, Any] | None:
    """Cache JSON analytics report loading keyed by path and modification time."""
    return load_json_report(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_load_text_report(path_str: str, _mtime: float) -> str | None:
    """Cache text analytics report loading keyed by path and modification time."""
    return load_text_report(Path(path_str))


@st.cache_data(show_spinner=False)
def _cached_summary_report(
    csv_path_str: str,
    _mtime: float,
    duplicates_removed: int = 0,
) -> dict[str, Any]:
    """Compute and cache structured analytics directly from the processed CSV."""
    df = load_processed_dataset(Path(csv_path_str))
    return generate_summary_report(df, duplicates_removed=duplicates_removed)


def _get_active_settings() -> Settings:
    """Return base settings merged with any safe session-state overrides."""
    if "base_settings" not in st.session_state:
        st.session_state["base_settings"] = load_settings()
    base: Settings = st.session_state["base_settings"]

    delay = float(st.session_state.get("setting_rate_limit", max(base.rate_limit_seconds, 0.5)))
    delay = max(MIN_SAFE_DELAY_SECONDS, min(MAX_SAFE_DELAY_SECONDS, delay))
    max_pages = st.session_state.get("setting_max_pages", base.max_pages)
    return replace(base, rate_limit_seconds=delay, max_pages=max_pages)


def _load_latest_dataset(settings: Settings) -> tuple[Path | None, pd.DataFrame]:
    """Locate and load the most recent processed CSV snapshot."""
    csv_stem = Path(settings.export_csv_filename).stem
    csv_suffix = Path(settings.export_csv_filename).suffix or ".csv"
    latest_csv = find_latest_file(settings.processed_data_dir, csv_stem, csv_suffix)
    if latest_csv is None:
        return None, load_processed_dataset(None)
    return latest_csv, _cached_load_csv(str(latest_csv), _get_file_mtime(latest_csv))


def _render_empty_data_state(settings: Settings) -> None:
    """Display a clear, actionable empty state when no dataset is present yet."""
    st.info(
        "No processed book dataset was found yet. Open **Run Scraper** to collect data "
        f"or run `python main.py scrape --max-pages 1` to generate `{settings.processed_data_dir}`."
    )


def _format_bytes(size: int) -> str:
    """Format file size in bytes into a concise readable label."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def _render_dashboard_page(settings: Settings) -> None:
    """Render Page 1: KPI summary and recent scraping activity."""
    st.header("Dashboard")
    st.caption("Overview of the latest processed dataset and pipeline activity.")

    latest_csv, df = _load_latest_dataset(settings)
    if latest_csv is None or df.empty:
        _render_empty_data_state(settings)
    else:
        report = _cached_summary_report(str(latest_csv), _get_file_mtime(latest_csv))
        price_avg = report["price_stats"]["average"]
        rating_avg = report["rating_stats"]["average"]
        total_categories = len(report["category_distribution"])

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Books Collected", f"{report['total_records']:,}")
        col2.metric("Average Price", f"£{price_avg:.2f}" if price_avg is not None else "N/A")
        col3.metric("Average Rating", f"{rating_avg:.2f} / 5" if rating_avg is not None else "N/A")
        col4.metric("Total Categories", f"{total_categories:,}")

        st.caption(f"Source dataset: `{latest_csv}`")

        st.subheader("Top Rated Books Preview")
        top_books = report.get("highest_rated_books") or []
        if top_books:
            preview_df = pd.DataFrame(top_books)[
                ["title", "category", "rating", "price_gbp", "product_url"]
            ]
            st.dataframe(
                preview_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "price_gbp": st.column_config.NumberColumn("Price (£)", format="£%.2f"),
                    "rating": st.column_config.NumberColumn("Rating", format="%d ★"),
                    "product_url": st.column_config.LinkColumn("Product Link", display_text="Open"),
                },
            )
        else:
            st.caption("No rated books available in the current dataset.")

    st.divider()
    st.subheader("Recent Scraping Activity")

    last_run: dict[str, Any] | None = st.session_state.get("last_scrape_summary")
    if last_run:
        st.success(
            f"Last session run ({last_run['extracted_at']}): "
            f"{last_run['pages_processed']} page(s) processed, "
            f"{last_run['valid_records']} valid record(s), "
            f"{last_run['invalid_records']} rejected."
        )

    artifacts = list_dataset_artifacts(settings)
    if artifacts:
        activity_rows = [
            {
                "Type": item["type"],
                "File": item["name"],
                "Size": _format_bytes(int(item["size_bytes"])),
                "Last Modified (UTC)": item["modified_utc"],
                "Path": item["path"],
            }
            for item in artifacts[:10]
        ]
        st.dataframe(pd.DataFrame(activity_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No generated dataset or report files found yet.")


def _execute_scrape_workflow(
    settings: Settings,
    *,
    max_pages: int | None,
    overwrite_policy: OverwritePolicy,
    top_n: int,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Run the existing ETL, export, and report modules once (no duplicated logic)."""
    run_settings = replace(settings, max_pages=max_pages)
    setup_logging(level=run_settings.log_level, log_file=run_settings.log_file)

    etl_result = run_etl(run_settings)
    counts = etl_result.summary_counts()

    if (
        etl_result.stop_reason in {"fetch_failed", "robots_disallowed"}
        and not etl_result.valid_records
        and not etl_result.raw_records
    ):
        summary = {
            **counts,
            "stop_reason": etl_result.stop_reason,
            "extracted_at": etl_result.extracted_at,
            "output_paths": {},
        }
        return (
            False,
            f"Extraction halted before collecting records ({etl_result.stop_reason}). "
            f"See `{run_settings.log_file}` for details.",
            summary,
        )

    output_paths = export_dataset_bundle(
        raw_records=etl_result.raw_records,
        processed_records=etl_result.valid_records,
        settings=run_settings,
        extracted_at=etl_result.extracted_at,
        overwrite_policy=overwrite_policy,
    )
    report = generate_summary_report(
        etl_result.to_dataframe(),
        top_n=top_n,
        duplicates_removed=etl_result.duplicate_count,
        generated_at=etl_result.extracted_at,
    )
    output_paths["report_json"] = save_report(
        report,
        run_settings.reports_dir / run_settings.report_json_filename,
        overwrite_policy=overwrite_policy,
    )
    output_paths["report_txt"] = save_text_report(
        report,
        run_settings.reports_dir / run_settings.report_txt_filename,
        overwrite_policy=overwrite_policy,
    )

    summary = {
        **counts,
        "stop_reason": etl_result.stop_reason,
        "extracted_at": etl_result.extracted_at,
        "output_paths": {k: str(v) for k, v in output_paths.items()},
    }
    if etl_result.failed_pages:
        return (
            False,
            "Completed with partial page failures. Check logs for details.",
            summary,
        )
    return True, "Pipeline completed successfully.", summary


def _render_run_scraper_page(settings: Settings) -> None:
    """Render Page 2: Explicit user-triggered ETL execution with repeat-run protection."""
    st.header("Run Scraper")
    st.caption(
        "Scraping runs strictly on demand when you click **Start Scraping** — "
        "never automatically on page refresh."
    )

    if "is_scraping" not in st.session_state:
        st.session_state["is_scraping"] = False

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        default_pages = settings.max_pages if settings.max_pages is not None else 1
        max_pages = st.number_input(
            "Max pages",
            min_value=1,
            max_value=50,
            value=int(default_pages),
            step=1,
            help="Limit catalogue pages per run for polite scraping.",
        )
    with col_b:
        policy_default = st.session_state.get(
            "setting_overwrite_policy", OverwritePolicy.VERSION.value
        )
        policy_value = st.selectbox(
            "Overwrite policy",
            options=[p.value for p in OverwritePolicy],
            index=[p.value for p in OverwritePolicy].index(policy_default),
            help="`version` keeps historical files intact by adding a timestamp suffix.",
        )
    with col_c:
        top_n = st.number_input(
            "Top books in report",
            min_value=1,
            max_value=25,
            value=5,
            step=1,
        )

    st.caption(
        f"Target URL: `{settings.base_url}` · Request delay: `{settings.rate_limit_seconds:.2f}s` "
        f"· robots.txt enforced: `{'Yes' if settings.respect_robots_txt else 'No'}`"
    )

    start_clicked = st.button(
        "Start Scraping",
        type="primary",
        disabled=bool(st.session_state["is_scraping"]),
    )

    if start_clicked and not st.session_state["is_scraping"]:
        st.session_state["is_scraping"] = True
        try:
            with st.status("Running ETL pipeline...", expanded=True) as status:
                st.write(
                    f"Extracting up to {int(max_pages)} page(s) with "
                    f"{settings.rate_limit_seconds:.2f}s delay between requests..."
                )
                ok, message, summary = _execute_scrape_workflow(
                    settings,
                    max_pages=int(max_pages),
                    overwrite_policy=OverwritePolicy(policy_value),
                    top_n=int(top_n),
                )
                if summary is not None:
                    st.session_state["last_scrape_summary"] = summary
                st.cache_data.clear()

                if ok:
                    status.update(label="Scraping complete", state="complete", expanded=True)
                    st.success(message)
                else:
                    status.update(label="Scraping finished with errors", state="error")
                    st.error(message)
        except HttpClientError as exc:
            st.error(f"Network/HTTP failure: {exc}")
        except FileExistsError as exc:
            st.error(f"Output protection stopped export: {exc}")
        except Exception as exc:
            st.error(f"Unexpected error during pipeline execution: {exc}")
        finally:
            st.session_state["is_scraping"] = False

    last_summary: dict[str, Any] | None = st.session_state.get("last_scrape_summary")
    if last_summary:
        st.divider()
        st.subheader("Latest Execution Summary")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Pages Processed", last_summary["pages_processed"])
        m2.metric("Records Extracted", last_summary["total_extracted"])
        m3.metric("Valid Records", last_summary["valid_records"])
        m4.metric("Rejected Records", last_summary["invalid_records"])

        st.caption(
            f"Stop reason: `{last_summary['stop_reason']}` · "
            f"Duplicates removed: `{last_summary['duplicates_removed']}` · "
            f"Failed pages: `{last_summary['pages_failed']}` · "
            f"Skipped pages: `{last_summary['pages_skipped']}`"
        )
        paths = last_summary.get("output_paths") or {}
        if paths:
            st.write("**Generated files:**")
            for label, file_path in paths.items():
                st.write(f"- `{label}`: `{file_path}`")


def _render_dataset_explorer_page(settings: Settings) -> None:
    """Render Page 3: Interactive dataset table, filters, sorting, and downloads."""
    st.header("Dataset Explorer")
    csv_stem = Path(settings.export_csv_filename).stem
    csv_suffix = Path(settings.export_csv_filename).suffix or ".csv"
    available_csvs = list_matching_files(settings.processed_data_dir, csv_stem, csv_suffix)

    if not available_csvs:
        _render_empty_data_state(settings)
        return

    selected_csv = st.selectbox(
        "Dataset snapshot",
        options=available_csvs,
        format_func=lambda p: p.name,
    )
    df = _cached_load_csv(str(selected_csv), _get_file_mtime(selected_csv))

    if df.empty:
        st.warning(f"`{selected_csv.name}` is empty or could not be parsed.")
        return

    col1, col2, col3, col4 = st.columns([2, 2, 1.5, 1])
    with col1:
        search_query = st.text_input("Search title or category", placeholder="e.g. Sapiens")
    with col2:
        categories_list = (
            sorted(df["category"].dropna().astype(str).unique().tolist())
            if "category" in df.columns
            else []
        )
        selected_categories = st.multiselect("Category filter", options=categories_list)
    with col3:
        sortable_cols = [
            col for col in ["title", "price_gbp", "rating", "category", "stock_count"]
            if col in df.columns
        ]
        sort_by = st.selectbox("Sort by", options=sortable_cols or list(df.columns))
    with col4:
        sort_order = st.selectbox("Order", options=["Ascending", "Descending"])

    f1, f2 = st.columns(2)
    price_range: tuple[float, float] | None = None
    with f1:
        valid_prices = (
            pd.to_numeric(df["price_gbp"], errors="coerce").dropna()
            if "price_gbp" in df.columns
            else pd.Series(dtype="float64")
        )
        if not valid_prices.empty:
            min_p = float(valid_prices.min())
            max_p = float(valid_prices.max())
            if min_p < max_p:
                price_range = st.slider(
                    "Price range (£)",
                    min_value=min_p,
                    max_value=max_p,
                    value=(min_p, max_p),
                    step=0.01,
                )
            else:
                st.caption(f"All records priced at £{min_p:.2f}")

    rating_range: tuple[int, int] | None = None
    with f2:
        if "rating" in df.columns:
            rating_range = st.slider("Rating range (★)", min_value=1, max_value=5, value=(1, 5))

    filtered_df = filter_dataset(
        df,
        search_query=search_query,
        categories=selected_categories or None,
        price_range=price_range,
        rating_range=rating_range,
        sort_by=sort_by,
        ascending=(sort_order == "Ascending"),
    )

    st.caption(f"Showing **{len(filtered_df):,}** of **{len(df):,}** record(s).")

    st.dataframe(
        filtered_df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "price_gbp": st.column_config.NumberColumn("Price (£)", format="£%.2f"),
            "rating": st.column_config.NumberColumn("Rating", format="%d ★"),
            "product_url": st.column_config.LinkColumn("Product URL", display_text="Open"),
        },
    )

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            label="Download Filtered CSV",
            data=dataframe_to_csv_bytes(filtered_df),
            file_name="books_filtered.csv",
            mime="text/csv",
            disabled=filtered_df.empty,
        )
    with dl2:
        st.download_button(
            label="Download Filtered JSON",
            data=dataframe_to_json_bytes(filtered_df),
            file_name="books_filtered.json",
            mime="application/json",
            disabled=filtered_df.empty,
        )


def _render_analytics_page(settings: Settings) -> None:
    """Render Page 4: Interactive Plotly visualizations built from real data."""
    st.header("Analytics")
    latest_csv, df = _load_latest_dataset(settings)

    if latest_csv is None or df.empty:
        _render_empty_data_state(settings)
        return

    report = _cached_summary_report(str(latest_csv), _get_file_mtime(latest_csv))
    st.caption(f"Live analytics computed from `{latest_csv}` ({report['total_records']:,} books).")

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        price_fig = build_price_distribution_chart(df)
        if price_fig is not None:
            st.plotly_chart(price_fig, use_container_width=True)
        else:
            st.info("No valid price values available for distribution chart.")
    with r1c2:
        rating_fig = build_rating_distribution_chart(df)
        if rating_fig is not None:
            st.plotly_chart(rating_fig, use_container_width=True)
        else:
            st.info("No valid rating values available for distribution chart.")

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        cat_fig = build_category_distribution_chart(df)
        if cat_fig is not None:
            st.plotly_chart(cat_fig, use_container_width=True)
        else:
            st.info("No category data available.")
    with r2c2:
        avail_fig = build_availability_chart(df)
        if avail_fig is not None:
            st.plotly_chart(avail_fig, use_container_width=True)
        else:
            st.info("No availability data available.")

    comparison_fig = build_price_by_category_chart(report)
    if comparison_fig is not None:
        st.plotly_chart(comparison_fig, use_container_width=True)

    st.subheader("Price Statistics by Category")
    price_by_cat = report.get("price_by_category") or []
    if price_by_cat:
        st.dataframe(
            pd.DataFrame(price_by_cat),
            use_container_width=True,
            hide_index=True,
            column_config={
                "average_price": st.column_config.NumberColumn("Avg (£)", format="£%.2f"),
                "min_price": st.column_config.NumberColumn("Min (£)", format="£%.2f"),
                "max_price": st.column_config.NumberColumn("Max (£)", format="£%.2f"),
            },
        )
    else:
        st.info("No category price statistics available.")


def _render_reports_page(settings: Settings) -> None:
    """Render Page 5: Display and download generated TXT and JSON reports."""
    st.header("Reports")

    txt_stem = Path(settings.report_txt_filename).stem
    txt_suffix = Path(settings.report_txt_filename).suffix or ".txt"
    json_stem = Path(settings.report_json_filename).stem
    json_suffix = Path(settings.report_json_filename).suffix or ".json"

    txt_files = list_matching_files(settings.reports_dir, txt_stem, txt_suffix)
    json_files = list_matching_files(settings.reports_dir, json_stem, json_suffix)

    if not txt_files and not json_files:
        latest_csv, df = _load_latest_dataset(settings)
        if latest_csv is None or df.empty:
            _render_empty_data_state(settings)
            return
        st.info(
            "No saved report files found yet. Showing a live report computed from "
            f"`{latest_csv.name}`."
        )
        live_report = _cached_summary_report(str(latest_csv), _get_file_mtime(latest_csv))
        live_text = format_text_report(live_report)
        st.code(live_text, language="text")
        st.download_button(
            "Download Text Report",
            data=live_text.encode("utf-8"),
            file_name="analytics_report.txt",
            mime="text/plain",
        )
        st.download_button(
            "Download JSON Report",
            data=json.dumps(live_report, ensure_ascii=False, indent=2).encode("utf-8"),
            file_name="summary_report.json",
            mime="application/json",
        )
        return

    tab_txt, tab_json = st.tabs(["Text Report", "Structured JSON Report"])

    with tab_txt:
        if txt_files:
            selected_txt = st.selectbox(
                "Select text report",
                options=txt_files,
                format_func=lambda p: p.name,
            )
            content = _cached_load_text_report(str(selected_txt), _get_file_mtime(selected_txt))
            if content is not None:
                st.code(content, language="text")
                st.download_button(
                    label="Download TXT Report",
                    data=content.encode("utf-8"),
                    file_name=selected_txt.name,
                    mime="text/plain",
                )
            else:
                st.warning(f"Could not read `{selected_txt.name}`.")
        else:
            st.info("No `analytics_report.txt` file found yet.")

    with tab_json:
        if json_files:
            selected_json = st.selectbox(
                "Select JSON report",
                options=json_files,
                format_func=lambda p: p.name,
            )
            data = _cached_load_json_report(str(selected_json), _get_file_mtime(selected_json))
            if data is not None:
                st.json(data)
                st.download_button(
                    label="Download JSON Report",
                    data=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
                    file_name=selected_json.name,
                    mime="application/json",
                )
            else:
                st.warning(f"Could not parse `{selected_json.name}`.")
        else:
            st.info("No `summary_report.json` file found yet.")


def _render_settings_page(settings: Settings) -> None:
    """Render Page 6: Safe request delay configuration and output locations."""
    st.header("Settings")
    st.caption("Configure polite scraping defaults for the current session and inspect paths.")

    with st.form("settings_form"):
        delay = st.slider(
            "Request delay (seconds)",
            min_value=MIN_SAFE_DELAY_SECONDS,
            max_value=MAX_SAFE_DELAY_SECONDS,
            value=float(settings.rate_limit_seconds),
            step=0.1,
            help=(
                "Minimum wait between HTTP requests "
                "(enforced floor prevents aggressive scraping)."
            ),
        )
        default_pages = st.number_input(
            "Default max pages per run",
            min_value=1,
            max_value=50,
            value=int(settings.max_pages if settings.max_pages is not None else 1),
            step=1,
        )
        overwrite_policy = st.selectbox(
            "Default overwrite policy",
            options=[p.value for p in OverwritePolicy],
            index=[p.value for p in OverwritePolicy].index(
                st.session_state.get("setting_overwrite_policy", OverwritePolicy.VERSION.value)
            ),
        )
        submitted = st.form_submit_button("Save Session Settings")

    if submitted:
        st.session_state["setting_rate_limit"] = float(delay)
        st.session_state["setting_max_pages"] = int(default_pages)
        st.session_state["setting_overwrite_policy"] = overwrite_policy
        st.success(
            f"Saved session settings: delay={delay:.1f}s, "
            f"max_pages={int(default_pages)}, policy={overwrite_policy}."
        )

    st.divider()
    st.subheader("Target & Policy")
    st.write(f"- **Base URL:** `{settings.base_url}`")
    st.write(f"- **Request timeout:** `{settings.request_timeout_seconds}s`")
    st.write(f"- **Max retries:** `{settings.max_retries}`")
    st.write(
        f"- **Respect robots.txt:** `{'Enabled' if settings.respect_robots_txt else 'Disabled'}`"
    )

    st.divider()
    st.subheader("Dataset & Output Locations")
    location_rows = [
        ("Raw Data", settings.raw_data_dir, settings.raw_json_filename),
        ("Processed CSV", settings.processed_data_dir, settings.export_csv_filename),
        ("Processed JSON", settings.processed_data_dir, settings.export_json_filename),
        ("JSON Report", settings.reports_dir, settings.report_json_filename),
        ("Text Report", settings.reports_dir, settings.report_txt_filename),
        ("Application Log", settings.log_dir, settings.log_file.name),
    ]
    rows = [
        {
            "Artifact": label,
            "Directory": str(directory),
            "Default File": filename,
            "Directory Exists": "Yes" if directory.exists() else "No",
        }
        for label, directory, filename in location_rows
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def render_dashboard() -> None:
    """Render the complete webscrape-analytics Streamlit application."""
    st.set_page_config(
        page_title="webscrape-analytics",
        page_icon="📚",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    settings = _get_active_settings()

    with st.sidebar:
        st.title("webscrape-analytics")
        st.caption("Books to Scrape ETL & Analytics")
        page = st.radio("Navigation", options=PAGES, label_visibility="collapsed")
        st.divider()
        st.caption(f"Target: `{settings.base_url}`")
        st.caption(f"Delay: `{settings.rate_limit_seconds:.1f}s`")

    page_handlers = {
        "Dashboard": _render_dashboard_page,
        "Run Scraper": _render_run_scraper_page,
        "Dataset Explorer": _render_dataset_explorer_page,
        "Analytics": _render_analytics_page,
        "Reports": _render_reports_page,
        "Settings": _render_settings_page,
    }
    page_handlers[page](settings)


if __name__ == "__main__":
    render_dashboard()
