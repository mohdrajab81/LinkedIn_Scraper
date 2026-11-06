"""
Jobs and profile CLI entry point used by run.ps1.

Run:
    .\\run.ps1 --target jobs
    python scripts/scrape_jobs.py --help
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from linkedin_scraper.cli import main


if __name__ == "__main__":
    main()
