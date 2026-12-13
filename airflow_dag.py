"""Airflow DAG: Jamendo albums  website -> SQLite pipeline.

    scrape_albums  ->  clean_albums  ->  load_to_sqlite

* schedule "@daily": at most one run every 24 hours (00:00 UTC), catchup=False
  so Airflow does not try to "replay" the days before the first start.
* every task has 2 retries with an exponentially growing delay (2 min, 4 min)
  - a website timeout or a browser that did not start is usually fixed by trying again.
* the tasks exchange FILES, not data: scrape writes data/raw_albums.json,
  clean reads it and writes data/cleaned_albums.csv, load reads that CSV.
  Through XCom we only pass small summaries (record counts) - XCom is not
  meant for big datasets.
* all messages of src/*.py go to the Airflow task log via Python logging.
"""
import logging
from datetime import datetime, timedelta

from airflow.providers.standard.operators.python import PythonOperator
from airflow.sdk import DAG

log = logging.getLogger("jamendo_pipeline")

default_args = {
    "owner": "abylay_alibiy",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
    "execution_timeout": timedelta(minutes=60),
}


def scrape_task(**context):
    from src import scraper                       # imported here: keeps DAG parsing fast
    log.info("STEP 1/3 SCRAPING started (run_id=%s)", context["run_id"])
    raw_df = scraper.scrape()
    summary = {"raw_records": len(raw_df),
               "unique_albums": int(raw_df["album_url"].nunique()),
               "lists": int(raw_df.groupby(["genre", "sort_order"]).ngroups)}
    log.info("STEP 1/3 SCRAPING finished: %s", summary)
    return summary                                # -> XCom


def clean_task(**context):
    from src import cleaner
    scraped = context["ti"].xcom_pull(task_ids="scrape_albums")
    log.info("STEP 2/3 CLEANING started, input from scrape task: %s", scraped)
    report = cleaner.run_cleaning()
    summary = {k: report[k] for k in ("raw_records", "exact_duplicate_rows", "duplicate_album_ids",
                                      "dropped_missing_critical", "records_without_details",
                                      "clean_records")}
    log.info("STEP 2/3 CLEANING finished: %s", summary)
    return summary


def load_task(**context):
    from src import loader
    cleaned = context["ti"].xcom_pull(task_ids="clean_albums")
    log.info("STEP 3/3 LOADING started, input from clean task: %s", cleaned)
    result = loader.run_loading(run_label=context["run_id"], raw_records=cleaned["raw_records"])
    log.info("STEP 3/3 LOADING finished: %s", result)
    log.info("PIPELINE OK: %d raw -> %d clean -> %d inserted / %d updated -> %d rows in albums",
             cleaned["raw_records"], cleaned["clean_records"], result["inserted_rows"],
             result["updated_rows"], result["rows_after"])
    return result


with DAG(
    dag_id="jamendo_albums_pipeline",
    description="Scrape Jamendo albums with Playwright, clean with pandas, load into SQLite",
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["final-project", "playwright", "sqlite"],
) as dag:
    scrape = PythonOperator(task_id="scrape_albums", python_callable=scrape_task)
    clean = PythonOperator(task_id="clean_albums", python_callable=clean_task)
    load = PythonOperator(task_id="load_to_sqlite", python_callable=load_task)

    scrape >> clean >> load
