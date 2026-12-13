"""Stage 3 - store the cleaned albums in SQLite3 (data/output.db).

Table creation:  sql/schema.sql is executed every time (CREATE TABLE IF NOT EXISTS).

Duplicate prevention / daily re-runs:
  * album_id is the PRIMARY KEY
  * rows are written with an UPSERT:
        INSERT ... ON CONFLICT(album_id) DO UPDATE SET <all scraped columns> ...
    -> a new album is inserted, an album we already have gets its fresh statistics
       (listens grow every day), first_seen_at is never overwritten.
  * everything runs in ONE transaction: if something fails, nothing is half-written.

Run alone:  python -m src.loader           (loads data/cleaned_albums.csv)
            python -m src.loader --init    (only creates the tables)
"""
import logging
import sqlite3
import sys
from datetime import datetime, timezone

import pandas as pd

from src import config
from src.cleaner import FINAL_COLUMNS

log = logging.getLogger(__name__)


def get_connection() -> sqlite3.Connection:
    return sqlite3.connect(config.DB_PATH)


def create_tables(connection: sqlite3.Connection) -> None:
    connection.executescript(config.SCHEMA_PATH.read_text())


def prepare_rows(df: pd.DataFrame, now: str) -> list[tuple]:
    df = df[FINAL_COLUMNS].copy()
    df["release_date"] = pd.to_datetime(df["release_date"]).dt.strftime("%Y-%m-%d")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    df["first_seen_at"] = now
    df["last_updated_at"] = now
    df = df.astype(object).where(df.notna(), None)          # NaN / <NA> -> SQL NULL
    # numpy / pandas scalars -> plain Python values that sqlite3 understands
    return [tuple(v.item() if hasattr(v, "item") else v for v in row)
            for row in df.itertuples(index=False)]


def build_upsert_sql() -> str:
    columns = FINAL_COLUMNS + ["first_seen_at", "last_updated_at"]
    placeholders = ", ".join("?" for _ in columns)
    updates = ", ".join(f"{c} = excluded.{c}" for c in columns
                        if c not in ("album_id", "first_seen_at"))
    return (f"INSERT INTO albums ({', '.join(columns)}) VALUES ({placeholders}) "
            f"ON CONFLICT(album_id) DO UPDATE SET {updates}")


def count_rows(connection: sqlite3.Connection) -> int:
    return connection.execute("SELECT COUNT(*) FROM albums").fetchone()[0]


def load(df: pd.DataFrame, run_label: str = "manual", raw_records: int | None = None) -> dict:
    """Upsert all clean rows in one transaction and record the run in pipeline_runs."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = prepare_rows(df, now)
    connection = get_connection()
    try:
        create_tables(connection)
        before = count_rows(connection)
        with connection:                                   # one transaction, rollback on error
            connection.executemany(build_upsert_sql(), rows)
            after = count_rows(connection)
            inserted = after - before
            updated = len(rows) - inserted
            connection.execute(
                "INSERT INTO pipeline_runs (run_label, loaded_at, raw_records, clean_records, "
                "inserted_rows, updated_rows, total_rows_after) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_label, now, raw_records if raw_records is not None else len(rows),
                 len(rows), inserted, updated, after))
    except sqlite3.Error as error:
        log.error("SQLite error while loading: %s", error)
        raise
    finally:
        connection.close()

    stats = {"clean_records": len(rows), "rows_before": before, "inserted_rows": inserted,
             "updated_rows": updated, "rows_after": after}
    log.info("load into %s: %d records -> %d inserted, %d updated, table now has %d rows",
             config.DB_PATH.name, len(rows), inserted, updated, after)
    return stats


def verify(expected_ids: pd.Series | None = None) -> dict:
    """SQL checks executed after loading - their output is the proof in the Airflow log."""
    connection = get_connection()
    try:
        checks = {
            "total_rows": "SELECT COUNT(*) FROM albums",
            "duplicate_album_ids": "SELECT COUNT(*) - COUNT(DISTINCT album_id) FROM albums",
            "rows_without_title_or_artist": "SELECT COUNT(*) FROM albums WHERE title IS NULL OR artist IS NULL",
            "rows_with_details": "SELECT COUNT(*) FROM albums WHERE has_details = 1",
            "pipeline_runs_logged": "SELECT COUNT(*) FROM pipeline_runs",
        }
        result = {name: connection.execute(sql).fetchone()[0] for name, sql in checks.items()}
        if expected_ids is not None:
            stored = {r[0] for r in connection.execute("SELECT album_id FROM albums")}
            result["clean_ids_missing_in_db"] = len(set(expected_ids.astype(int)) - stored)
        per_genre = connection.execute(
            "SELECT primary_genre, COUNT(*), ROUND(AVG(listens)) FROM albums "
            "GROUP BY primary_genre ORDER BY COUNT(*) DESC").fetchall()
        sample = connection.execute(
            "SELECT album_id, title, artist, primary_genre, release_date, listens "
            "FROM albums ORDER BY listens DESC LIMIT 5").fetchall()
    finally:
        connection.close()

    for name, value in result.items():
        log.info("check %-30s %s", name, value)
    log.info("albums per genre (genre, count, avg listens): %s", per_genre)
    for row in sample:
        log.info("top album: %s", row)
    return result


def run_loading(run_label: str = "manual", raw_records: int | None = None) -> dict:
    df = pd.read_csv(config.CLEANED_PATH)
    stats = load(df, run_label, raw_records)
    checks = verify(df["album_id"])
    if checks["duplicate_album_ids"] or checks.get("clean_ids_missing_in_db"):
        raise RuntimeError(f"database verification failed: {checks}")
    return {**stats, **checks}


if __name__ == "__main__":
    config.setup_logging()
    if "--init" in sys.argv:
        with get_connection() as conn:
            create_tables(conn)
        log.info("tables created in %s", config.DB_PATH)
    else:
        run_loading()
