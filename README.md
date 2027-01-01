# webscrape-analytics

An automated ETL web scraping and data analytics application built with Python 3.11+ targeting [Books to Scrape](https://books.toscrape.com/).

> **Status:** Phase 1 complete — project scaffold initialized. Scraping, cleaning, validation, ETL, reporting, and dashboard logic will be implemented in subsequent phases.

## Tech Stack

- **Language:** Python 3.11+
- **Scraping:** Requests + BeautifulSoup (`lxml` parser backend)
- **Data Processing:** Pandas
- **Storage:** CSV + JSON
- **Dashboard:** Streamlit
- **Testing:** Pytest
- **Configuration:** `python-dotenv` + `pyproject.toml`

## Architecture & Module Responsibilities

| Module | Responsibility |
| --- | --- |
| `src/webscrape_analytics/config.py` | Load and expose typed application settings from environment variables |
| `src/webscrape_analytics/logger.py` | Configure structured console and file logging |
| `src/webscrape_analytics/models.py` | Shared data structures for raw and cleaned book records |
| `src/webscrape_analytics/scraping/client.py` | HTTP requests, headers, retries, timeouts, and rate limiting |
| `src/webscrape_analytics/scraping/parser.py` | Parse HTML documents with BeautifulSoup |
| `src/webscrape_analytics/scraping/extractor.py` | Extract individual book records from parsed HTML |
| `src/webscrape_analytics/scraping/pagination.py` | Navigate across catalogue pages |
| `src/webscrape_analytics/processing/cleaner.py` | Clean prices, ratings, availability, and text fields |
| `src/webscrape_analytics/processing/validator.py` | Validate extracted and cleaned records |
| `src/webscrape_analytics/pipeline/etl.py` | Coordinate the Extract–Transform–Load workflow |
| `src/webscrape_analytics/pipeline/exporter.py` | Export structured datasets to CSV and JSON |
| `src/webscrape_analytics/analytics/report.py` | Generate analytical statistics and summary reports |
| `src/webscrape_analytics/dashboard/app.py` | Streamlit interactive analytics dashboard |
| `src/webscrape_analytics/main.py` | Command-line entry point |

## Project Structure

```text
webscrape-analytics/
├── .env.example
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── README.md
├── data/
│   ├── raw/
│   ├── processed/
│   └── reports/
├── logs/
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
│           └── app.py
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── unit/
    │   ├── __init__.py
    │   ├── test_package.py
    │   ├── test_client.py
    │   ├── test_parser.py
    │   ├── test_extractor.py
    │   ├── test_pagination.py
    │   ├── test_cleaner.py
    │   ├── test_validator.py
    │   ├── test_exporter.py
    │   └── test_report.py
    └── integration/
        ├── __init__.py
        └── test_etl.py
```

## Setup Instructions

### 1. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

### 3. Configure environment variables

Copy `.env.example` to `.env` and customize values if needed:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

### 4. Run tests

```bash
pytest
```

### 5. Planned Usage (available after implementation phases)

```bash
# Run the ETL pipeline via CLI
webscrape-analytics

# Or run as a module
python -m webscrape_analytics.main

# Launch the Streamlit dashboard
streamlit run src/webscrape_analytics/dashboard/app.py
```

## Data Ethics & Responsible Scraping

[Books to Scrape](https://books.toscrape.com/) is a sandbox site specifically designed for practicing web scraping. Even against practice sites, this project is structured to support polite HTTP headers, timeouts, retries, and configurable rate limiting.
