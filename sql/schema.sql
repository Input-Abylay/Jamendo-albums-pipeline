-- SQLite3 schema for the Jamendo album pipeline.
-- Executed by src/loader.py (create_tables) before every load; IF NOT EXISTS makes it safe to re-run.
-- Manual run:  sqlite3 data/output.db < sql/schema.sql

-- One row per album. album_id is Jamendo's own numeric album ID -> natural PRIMARY KEY,
-- so the same album can never be stored twice (the loader uses an UPSERT on it).
CREATE TABLE IF NOT EXISTS albums (
    album_id                  INTEGER PRIMARY KEY,               -- from /album/<id>/<slug>
    title                     TEXT    NOT NULL,
    artist                    TEXT    NOT NULL,
    artist_id                 INTEGER,                           -- from /artist/<id>/<slug>
    primary_genre             TEXT    NOT NULL,                  -- genre list where the album was found first
    found_in_genres           TEXT    NOT NULL,                  -- comma-separated, e.g. 'rock,pop'
    found_in_lists            INTEGER NOT NULL CHECK (found_in_lists >= 1),
    best_list_position        INTEGER NOT NULL CHECK (best_list_position >= 1),
    release_date              TEXT,                              -- ISO date YYYY-MM-DD
    release_year              INTEGER CHECK (release_year BETWEEN 1900 AND 2100),
    album_age_days            INTEGER CHECK (album_age_days >= 0),
    track_count               INTEGER CHECK (track_count >= 1),
    listens                   INTEGER CHECK (listens >= 0),      -- NULL = album page could not be read
    favourites                INTEGER CHECK (favourites >= 0),
    downloads                 INTEGER CHECK (downloads >= 0),
    favourites_per_1k_listens REAL    CHECK (favourites_per_1k_listens >= 0),
    popularity_tier           TEXT    NOT NULL
        CHECK (popularity_tier IN ('low', 'medium', 'high', 'very_high', 'unknown')),
    tags                      TEXT,                              -- comma-separated, lower-case
    tag_count                 INTEGER NOT NULL CHECK (tag_count >= 0),
    has_description           INTEGER NOT NULL CHECK (has_description IN (0, 1)),
    description               TEXT,
    has_details               INTEGER NOT NULL CHECK (has_details IN (0, 1)),
    album_url                 TEXT    NOT NULL UNIQUE,
    artist_url                TEXT,
    cover_url                 TEXT,
    scraped_at                TEXT    NOT NULL,                  -- ISO-8601 UTC, time of the last scrape
    first_seen_at             TEXT    NOT NULL,                  -- set once, when the album is inserted
    last_updated_at           TEXT    NOT NULL                   -- changed by every load that touches the row
);

CREATE INDEX IF NOT EXISTS idx_albums_genre   ON albums(primary_genre);
CREATE INDEX IF NOT EXISTS idx_albums_artist  ON albums(artist_id);
CREATE INDEX IF NOT EXISTS idx_albums_release ON albums(release_date);

-- One row per pipeline run (written by the load step) -> history / proof of every execution.
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_label         TEXT    NOT NULL,                          -- Airflow run_id or 'manual'
    loaded_at         TEXT    NOT NULL,                          -- ISO-8601 UTC
    raw_records       INTEGER NOT NULL,
    clean_records     INTEGER NOT NULL,
    inserted_rows     INTEGER NOT NULL,
    updated_rows      INTEGER NOT NULL,
    total_rows_after  INTEGER NOT NULL
);
