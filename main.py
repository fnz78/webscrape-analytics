"""Root CLI launcher allowing `python main.py scrape` without editable install."""

from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from webscrape_analytics.main import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
