# webscrape-analytics

An automated, modular ETL web scraping, data validation, reporting, and interactive analytics application built with Python 3.11+ targeting [Books to Scrape](https://books.toscrape.com/).

---

## 1. Project Overview

`webscrape-analytics` collects publicly available book catalogue data from [Books to Scrape](https://books.toscrape.com/), cleans and validates every record, persists raw and processed snapshots to structured JSON and CSV files, generates Pandas-backed analytical reports, and visualizes results in a 6-page Streamlit + Plotly dashboard.

It is engineered as a standalone Python package with:
- A polite, resilient HTTP client (`requests` + `urllib3` retries + `robots.txt` checks + rate limiting)
- A clean separation between scraping, transformation, validation, persistence, analytics, CLI, and UI
- Full offline unit and integration test coverage using local HTML fixtures and mocked HTTP sessions

---

## 2. Problem Statement

Raw HTML pages on websites are designed for human browsing, not data analysis:
- Prices contain currency symbols or encoding artifacts (`£51.77`, `Â£53.74`).
- Star ratings appear as CSS classes (`star-rating Three`) instead of integers.
- Availability text mixes status and stock counts (`In stock (22 available)`).
- Repeated pagination runs can introduce duplicate records or accidentally overwrite historical snapshots.
- Missing, malformed, or network-failed responses can crash naive one-file scraper scripts.

This project solves those problems with a fault-tolerant, testable ETL pipeline that produces clean, versioned datasets, objective summary statistics, and an interactive exploration interface.

---

## 3. Features

### Scraping Engine
- Reusable `requests.Session` client with descriptive `User-Agent`, timeouts, and exponential retry backoff (`429`, `500`, `502`, `503`, `504`).
- Configurable request rate limiting (`rate_limit_seconds`) and cached per-origin `robots.txt` checks (failing closed on `401`/`403` or unreachable policies).
- UTF-8-first decoding to prevent `£` mojibake when servers omit charset headers.
- Safe BeautifulSoup HTML parsing (`lxml`) and relative-to-absolute URL resolution.
- Loop-guarded, same-origin multi-page pagination with optional `max_pages` cap and graceful per-page failure tracking.

### Transformation, Validation & Persistence
- Unicode normalization and whitespace cleanup.
- Numeric price conversion (`float`, 2 decimals) and integer star rating conversion (`1–5`).
- Standardized availability (`in_stock`, `out_of_stock`, `unknown`) with boolean flag and extracted stock count.
- Normalized product URL and stable `product_id` deduplication (preserving original `product_url`).
- UTC ISO-8601 `extracted_at` timestamp on every record and export envelope.
- Strict schema validation separating valid vs. invalid records with logged rejection reasons.
- Automatic directory creation, UTF-8 exports (`books_raw.json`, `books.csv`, `books.json`), deterministic column ordering, and configurable overwrite protection (`version`, `error`, `overwrite`).

### Analytics, CLI & Dashboard
- Pandas summary analytics covering total records, price/rating stats, availability & category distributions, top expensive & highest-rated books, price stats by category, missing values, and duplicates.
- Human-readable `analytics_report.txt` and structured JSON `summary_report.json`.
- Standalone `argparse` CLI (`python main.py scrape`) with progress output, summary counts, and clear exit codes (`0`, `1`, `2`, `130`).
- 6-page Streamlit + Plotly dashboard (**Dashboard**, **Run Scraper**, **Dataset Explorer**, **Analytics**, **Reports**, **Settings**) with caching, explicit trigger-only scraping, repeat-run guards, empty-data states, and CSV/JSON/TXT downloads.

---

## 4. Technology Stack

| Layer | Technology |
| --- | --- |
| Language | Python 3.11+ |
| Scraping | `requests`, `beautifulsoup4`, `lxml` |
| Data Processing & Analytics | `pandas` |
| Visualization | `plotly` |
| Web Dashboard | `streamlit` |
| Configuration | `python-dotenv`, `pyproject.toml` |
| Storage | CSV + JSON (UTF-8) + plain-text reports |
| Testing & Linting | `pytest`, `pytest-cov`, `ruff`, `mypy` |

---

## 5. System Architecture

```mermaid
flowchart LR
    A["Books to Scrape"] --> B["scraping/client.py\n(HTTP, retries, rate limit, robots.txt)"]
    B --> C["scraping/parser.py & extractor.py\n(BeautifulSoup extraction)"]
    C --> D["scraping/pagination.py\n(Multi-page traversal & loop guard)"]
    D --> E["processing/cleaner.py\n(Normalize, price, rating, dedupe)"]
    E --> F["processing/validator.py\n(Schema & range checks)"]
    F --> G["pipeline/etl.py\n(ETL Coordinator)"]
    G --> H["pipeline/exporter.py\n(books_raw.json, books.csv, books.json)"]
    G --> I["analytics/report.py\n(analytics_report.txt, summary_report.json)"]
    H --> J["dashboard/app.py\n(Streamlit + Plotly UI)"]
    I --> J
    K["main.py CLI"] --> G
```

| Module | Responsibility |
| --- | --- |
| `src/webscrape_analytics/config.py` | Load typed runtime settings from `.env` and environment variables |
| `src/webscrape_analytics/logger.py` | Idempotent console and UTF-8 file logging |
| `src/webscrape_analytics/models.py` | Shared dataclasses (`RawBookRecord`, `BookRecord`, `ValidationResult`, `TransformationResult`) |
| `src/webscrape_analytics/scraping/client.py` | HTTP session, headers, timeouts, retries, rate limiting, `robots.txt` |
| `src/webscrape_analytics/scraping/parser.py` | Safe BeautifulSoup HTML parsing helpers |
| `src/webscrape_analytics/scraping/extractor.py` | Extract book cards and product detail records |
| `src/webscrape_analytics/scraping/pagination.py` | Multi-page catalogue navigation with loop/origin/error guards |
| `src/webscrape_analytics/processing/cleaner.py` | Clean text/prices/ratings/availability, add timestamps, deduplicate |
| `src/webscrape_analytics/processing/validator.py` | Validate mandatory fields, types, ranges, URLs, and timestamps |
| `src/webscrape_analytics/pipeline/etl.py` | Coordinate Extract → Transform → Validate workflow |
| `src/webscrape_analytics/pipeline/exporter.py` | Persist raw JSON, processed CSV, and processed JSON with overwrite policies |
| `src/webscrape_analytics/analytics/report.py` | Pandas summary metrics, text report formatting, JSON/TXT persistence |
| `src/webscrape_analytics/dashboard/data_loader.py` | Safe artifact loading, filtering, and download serialization |
| `src/webscrape_analytics/dashboard/charts.py` | Clean Plotly chart builders |
| `src/webscrape_analytics/dashboard/app.py` | 6-page Streamlit interface |
| `src/webscrape_analytics/main.py` | Standalone CLI entry point (`scrape` command) |

---

## 6. Project Folder Structure

```text
webscrape-analytics/
├── .env.example
├── .gitignore
├── app.py                        # Root Streamlit launcher (local & Community Cloud)
├── main.py                       # Root CLI launcher (`python main.py scrape`)
├── pyproject.toml                # Metadata, dependencies, pytest/ruff/mypy config
├── requirements.txt              # Runtime and development dependencies
├── README.md
├── docs/
│   └── screenshots/              # Add screenshots of the running app here
├── data/
│   ├── raw/                      # books_raw.json (gitignored)
│   ├── processed/                # books.csv, books.json (gitignored)
│   └── reports/                  # summary_report.json, analytics_report.txt (gitignored)
├── logs/                         # Application log files (gitignored)
├── src/
│   └── webscrape_analytics/
│       ├── __init__.py
│       ├── config.py
│       ├── logger.py
│       ├── models.py
│       ├── main.py
│       ├── scraping/
│       │   ├── __init__.py
│       │   ├── client.py
│       │   ├── parser.py
│       │   ├── extractor.py
│       │   └── pagination.py
│       ├── processing/
│       │   ├── __init__.py
│       │   ├── cleaner.py
│       │   └── validator.py
│       ├── pipeline/
│       │   ├── __init__.py
│       │   ├── etl.py
│       │   └── exporter.py
│       ├── analytics/
│       │   ├── __init__.py
│       │   └── report.py
│       └── dashboard/
│           ├── __init__.py
│           ├── app.py
│           ├── charts.py
│           └── data_loader.py
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── fixtures/
    │   ├── listing_missing_fields.html
    │   ├── listing_page_1.html
    │   ├── listing_page_2.html
    │   └── product_detail.html
    ├── integration/
    │   ├── __init__.py
    │   └── test_etl.py
    └── unit/
        ├── __init__.py
        ├── test_cleaner.py
        ├── test_client.py
        ├── test_config_and_logger.py
        ├── test_dashboard.py
        ├── test_exporter.py
        ├── test_extractor.py
        ├── test_main.py
        ├── test_package.py
        ├── test_pagination.py
        ├── test_parser.py
        ├── test_report.py
        └── test_validator.py
```

---

## 7. Installation Instructions

### Prerequisites
- Python **3.11+**
- Git

### Setup

```powershell
# 1. Clone the repository
git clone https://github.com/<your-username>/webscrape-analytics.git
cd webscrape-analytics

# 2. Create and activate a virtual environment (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# macOS / Linux:
# python3 -m venv .venv
# source .venv/bin/activate

# 3. Install dependencies and package
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

# 4. Create local environment config (optional)
Copy-Item .env.example .env    # macOS/Linux: cp .env.example .env
```

---

## 8. How to Run the Scraper

The CLI works independently of Streamlit:

```powershell
# Scrape all permitted catalogue pages
python main.py scrape

# Polite 1-page test run with 1.0s delay and top-10 rankings
python main.py scrape --max-pages 1 --delay 1.0 --top-n 10

# Protect historical outputs strictly (fail instead of versioning/overwriting)
python main.py scrape --max-pages 2 --overwrite-policy error

# Explicitly overwrite existing output files
python main.py scrape --max-pages 2 --overwrite-policy overwrite

# Show all CLI flags
python main.py scrape --help
```

Alternate invocations (after `pip install -e .`):
```powershell
python -m webscrape_analytics.main scrape --max-pages 1
webscrape-analytics scrape --max-pages 1
```

Generated outputs:
- `data/raw/books_raw.json` — original extracted records before transformation
- `data/processed/books.csv` — clean tabular dataset
- `data/processed/books.json` — clean structured records with metadata envelope
- `data/reports/summary_report.json` — structured analytics JSON
- `data/reports/analytics_report.txt` — human-readable summary report

By default, `overwrite_policy=version` preserves existing historical files by creating timestamped siblings (e.g., `books_20270101T154441Z.csv`).

---

## 9. How to Launch Streamlit

```powershell
streamlit run app.py
```

Or launch the packaged module directly:
```powershell
streamlit run src/webscrape_analytics/dashboard/app.py
```

For **Streamlit Community Cloud**, point your deployed app to:
- **Main file path:** `app.py`
- **Dependencies:** `requirements.txt`

The dashboard never scrapes automatically on page load or rerun. Use the **Run Scraper** page to trigger an explicit run, or run `python main.py scrape` first to populate `data/`.

---

## 10. Example Dataset Schema

Processed dataset (`data/processed/books.csv` and each item inside `data/processed/books.json`):

| Column | Type | Example Value | Description |
| --- | --- | --- | --- |
| `product_id` | `str` | `slug:a-light-in-the-attic_1000` | Stable identifier (`upc:` preferred, else `slug:`/`url:`) |
| `title` | `str` | `A Light in the Attic` | Whitespace-normalized book title |
| `price_gbp` | `float` | `51.77` | Numeric price in GBP |
| `rating` | `int` | `3` | Star rating (`1`–`5`) |
| `availability` | `str` | `in_stock` | Standardized status (`in_stock`, `out_of_stock`, `unknown`) |
| `in_stock` | `bool` | `True` | Boolean stock indicator |
| `stock_count` | `int` | `0` | Parsed stock count (`0` when listing pages omit count) |
| `category` | `str` | `All products` | Book category or listing heading |
| `product_url` | `str` | `https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html` | Original absolute product URL |
| `extracted_at` | `str` | `2027-01-01T15:44:41+00:00` | UTC ISO-8601 extraction timestamp |
| `upc` | `str \| None` | `a897fe39b1053632` | Product UPC (populated from detail pages) |
| `description` | `str \| None` | `It's hard to imagine...` | Product description (populated from detail pages) |
| `num_reviews` | `int` | `0` | Review count |

*(Note: `upc` and `description` are blank on listing-only scrapes and populated when extracting individual product detail pages.)*

---

## 11. Testing Instructions

All unit and integration tests run completely offline using local HTML fixtures, mocked HTTP sessions, temporary directories (`tmp_path`), and Streamlit's `AppTest`.

```powershell
# Run the full test suite
pytest -v

# Check coverage of core business logic
pytest --cov=webscrape_analytics.scraping --cov=webscrape_analytics.processing --cov=webscrape_analytics.pipeline --cov=webscrape_analytics.analytics --cov=webscrape_analytics.config --cov=webscrape_analytics.logger --cov-report=term-missing -v

# Run linter
ruff check app.py main.py src tests
```

Verified status:
- **92 tests passed** (`0` live network dependencies)
- **94% coverage** across core business logic modules (`logger.py` 100%, `pagination.py` 99%, `exporter.py` 98%, `client.py` 97%, `parser.py` 97%, `config.py` 96%, `etl.py` 94%, `validator.py` 93%, `extractor.py` 93%, `report.py` 93%, `cleaner.py` 90%)
- **Ruff:** `All checks passed!`

---

## 12. Screenshots

Run `streamlit run app.py` and capture screenshots of your live pages into `docs/screenshots/`:
- `dashboard.png` — KPI cards, top-rated preview, and recent scraping activity
- `run_scraper.png` — On-demand ETL execution controls and run summary
- `dataset_explorer.png` — Filters, sorting, interactive table, and download buttons
- `analytics.png` — Interactive Plotly distributions and category price comparisons
- `reports.png` — Saved TXT/JSON analytical reports viewer

Once saved in `docs/screenshots/`, uncomment the links below:

```markdown
<!--
![Dashboard](docs/screenshots/dashboard.png)
![Run Scraper](docs/screenshots/run_scraper.png)
![Dataset Explorer](docs/screenshots/dataset_explorer.png)
![Analytics](docs/screenshots/analytics.png)
![Reports](docs/screenshots/reports.png)
-->
```

---

## 13. Future Improvements

- Optionally crawl individual product detail pages to populate `upc`, `description`, true breadcrumb `category`, and exact `stock_count`.
- Add SQLite/PostgreSQL persistence backend alongside CSV and JSON exports.
- Add historical trend charts comparing price and stock changes across timestamped snapshots.
- Add GitHub Actions CI to run `pytest` and `ruff` automatically on every push and pull request.
- Add a Dockerfile for containerized CLI and dashboard deployment.
- Support asynchronous fetching (`httpx` / `asyncio`) with strict politeness limits for larger catalogues.

---

## 14. License

This project is licensed under the **MIT License**. See [pyproject.toml](pyproject.toml) for package metadata.

### Data Ethics & Responsible Scraping
[Books to Scrape](https://books.toscrape.com/) is a sandbox site specifically designed for practicing web scraping. Always review a website's `robots.txt` and terms of service before scraping any external site.
