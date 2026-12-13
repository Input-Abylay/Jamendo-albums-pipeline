"""Run the whole pipeline once without Airflow: scrape -> clean -> load.

    python main.py                 # full run (opens the website)
    python main.py --skip-scrape   # re-use data/raw_albums.json (no internet needed)
"""
import json
import logging
import sys
import time

from src import cleaner, config, loader, scraper

log = logging.getLogger("main")


def main() -> None:
    config.setup_logging()
    started = time.time()
    if "--skip-scrape" in sys.argv:
        log.info("STEP 1/3 SCRAPING skipped, using %s", config.RAW_JSON_PATH.name)
    else:
        log.info("STEP 1/3 SCRAPING")
        scraper.scrape()
    log.info("STEP 2/3 CLEANING")
    report = cleaner.run_cleaning()
    log.info("STEP 3/3 LOADING")
    result = loader.run_loading(raw_records=report["raw_records"])

    summary = {"raw_records": report["raw_records"], "clean_records": report["clean_records"],
               "inserted_rows": result["inserted_rows"], "updated_rows": result["updated_rows"],
               "rows_in_db": result["rows_after"], "seconds": round(time.time() - started)}
    config.SUMMARY_PATH.write_text(json.dumps({"summary": summary, "cleaning_report": report},
                                              indent=2, default=str))
    log.info("PIPELINE OK: %s", summary)


if __name__ == "__main__":
    main()
