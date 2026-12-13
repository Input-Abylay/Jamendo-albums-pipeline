"""Central configuration: paths, scraping parameters and logging.

Every scraping parameter can be overridden with an environment variable, e.g.
    ALBUMS_PER_LIST=40 GENRES=rock,jazz python -m src.scraper
No account or API key is needed - we only read public pages of jamendo.com.
"""
import logging
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# ---------- Folders ----------
DATA_DIR = PROJECT_ROOT / "data"
RESULTS_DIR = PROJECT_ROOT / "results"
SQL_DIR = PROJECT_ROOT / "sql"
for folder in (DATA_DIR, RESULTS_DIR):
    folder.mkdir(exist_ok=True)

# ---------- Files produced by each stage ----------
RAW_JSON_PATH = DATA_DIR / "raw_albums.json"          # exactly what the scraper extracted
RAW_CSV_PATH = DATA_DIR / "raw_albums.csv"            # same data as a flat table (uncleaned)
CLEANED_PATH = DATA_DIR / "cleaned_albums.csv"        # final processed dataset
DB_PATH = DATA_DIR / "output.db"                      # SQLite3 database
SCHEMA_PATH = SQL_DIR / "schema.sql"
SUMMARY_PATH = RESULTS_DIR / "pipeline_summary.json"

# ---------- Website ----------
BASE_URL = "https://www.jamendo.com"
# community page of one genre, the album list is rendered by JavaScript
LISTING_URL = BASE_URL + "/community/{genre}/albums"

# genres (Jamendo "communities") we collect; all of them exist in the genre <select>
GENRES = [g.strip() for g in os.getenv("GENRES", "rock,electronic,jazz,hiphop,pop").split(",") if g.strip()]
# values of the sort <select id="select_filter_albums">: bestOf | trending | latest
# bestOf is the default of the page, latest is chosen by changing the drop-down
# (trending is only a fixed top-12 chart, so it is not useful here)
SORT_ORDERS = [s.strip() for s in os.getenv("SORT_ORDERS", "bestOf,latest").split(",") if s.strip()]
ALBUMS_PER_LIST = int(os.getenv("ALBUMS_PER_LIST", "60"))      # cards taken from each genre+sort list
MAX_DETAIL_PAGES = int(os.getenv("MAX_DETAIL_PAGES", "1000"))  # safety cap for album pages

# ---------- Browser behaviour ----------
HEADLESS = os.getenv("HEADLESS", "1") != "0"
PAGE_TIMEOUT_MS = 45_000          # max wait for navigation / selectors
SCROLL_PAUSE_MS = 1_500           # wait after each scroll so the next batch can load
MAX_IDLE_SCROLLS = 6              # stop scrolling after N scrolls without new cards
DETAIL_DELAY_MS = 300             # polite pause between album pages
PAGE_RETRIES = 3                  # attempts per page before it is skipped
MAX_BROWSER_RESTARTS = 3          # new browser after a crash (e.g. laptop went to sleep)
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 "
              "(student project KBTU; low-rate educational scraping)")

# ---------- Data quality ----------
MIN_RECORDS = 200                 # assignment requirement after cleaning


def setup_logging() -> None:
    """Same log format for command line runs; Airflow attaches its own handlers."""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
