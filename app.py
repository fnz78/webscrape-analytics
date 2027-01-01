"""Root Streamlit entry point compatible with local runs and Streamlit Community Cloud.

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from webscrape_analytics.dashboard.app import render_dashboard  # noqa: E402

if __name__ == "__main__":
    render_dashboard()
