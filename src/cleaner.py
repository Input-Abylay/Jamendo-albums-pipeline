"""Stage 2 - clean and preprocess the raw scraped records with pandas.

Steps (each one is logged and counted in the cleaning report):
  1. text normalization   - HTML entities, Unicode NFC, whitespace/tab/newline removal,
                            lower-case genre + tags, empty strings -> missing
  2. type conversion      - "1,328,998" -> 1328998 (int), "2026-07-14" -> date,
                            album/artist IDs extracted from the URLs -> int
  3. missing values       - title/artist/date taken from the album page when the card had none,
                            rows without ID/title/artist are dropped, failed album pages keep
                            NULL statistics + has_details = 0 (we do NOT invent zeros)
  4. duplicates           - exact duplicate rows, then the same album found in several
                            genre/sort lists -> one row with all genres where it was found
  5. validity checks      - negative counts, release dates in the future
  6. derived features     - release_year, album_age_days, favourites per 1000 listens,
                            popularity tier, tag_count, has_description

Run alone:  python -m src.cleaner         (reads data/raw_albums.json)
"""
import html
import json
import logging
import re
import unicodedata

import numpy as np
import pandas as pd

from src import config

log = logging.getLogger(__name__)

# Final columns stored in SQLite (order matters for the loader)
FINAL_COLUMNS = [
    "album_id", "title", "artist", "artist_id", "primary_genre", "found_in_genres",
    "found_in_lists", "best_list_position", "release_date", "release_year", "album_age_days",
    "track_count", "listens", "favourites", "downloads", "favourites_per_1k_listens",
    "popularity_tier", "tags", "tag_count", "has_description", "description",
    "has_details", "album_url", "artist_url", "cover_url", "scraped_at",
]
COUNT_COLUMNS = ["listens", "favourites", "downloads"]
TEXT_COLUMNS = ["title", "artist", "detail_title", "detail_artist", "description", "genre"]


# ---------- 1. text normalization ----------
def normalize_text(value):
    """'  Color&amp;Out\\n\\t ' -> 'Color&Out'. Returns NaN for empty values."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    text = unicodedata.normalize("NFC", html.unescape(str(value)))
    text = re.sub(r"\s+", " ", text).strip()                  # tabs, newlines, double spaces
    return text if text else np.nan


def normalize_tags(tags) -> str | float:
    """['Rock', ' rock', 'Indie'] -> 'rock,indie' (lower-case, no duplicates, order kept)."""
    if not isinstance(tags, (list, tuple, np.ndarray)) or len(tags) == 0:
        return np.nan
    cleaned = [normalize_text(t) for t in tags]
    cleaned = [t.lower().lstrip("#") for t in cleaned if isinstance(t, str)]
    return ",".join(dict.fromkeys(cleaned)) or np.nan


def normalize_text_fields(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    df = df.copy()
    changed = {}
    for column in TEXT_COLUMNS:
        if column in df:
            before = df[column]
            df[column] = df[column].map(normalize_text)
            changed[column] = int((before.notna() & (before.astype(str) != df[column].astype(str))).sum())
    df["genre"] = df["genre"].str.lower()
    df["tags"] = df["tags"].map(normalize_tags) if "tags" in df else np.nan
    report["text_columns_normalized"] = [c for c in TEXT_COLUMNS if c in df] + ["tags"]
    report["text_values_changed"] = {c: n for c, n in changed.items() if n}
    return df


# ---------- 2. type conversion ----------
def parse_count(value) -> float:
    """'1,328,998' -> 1328998.0, '2.5k' -> 2500.0, None/'' -> NaN."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    text = str(value).strip().lower().replace(",", "").replace(" ", "")
    multiplier = 1
    if text.endswith("k"):
        multiplier, text = 1_000, text[:-1]
    elif text.endswith("m"):
        multiplier, text = 1_000_000, text[:-1]
    try:
        return float(text) * multiplier
    except ValueError:
        return np.nan


def extract_id(url, kind: str):
    """'/album/641408/the-next-american-experiment' -> 641408"""
    match = re.search(rf"/{kind}/(\d+)", str(url))
    return int(match.group(1)) if match else np.nan


def convert_types(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    df = df.copy()
    df["album_id"] = df["album_url"].map(lambda u: extract_id(u, "album")).astype("Int64")
    df["artist_id"] = df["artist_url"].map(lambda u: extract_id(u, "artist")).astype("Int64")
    for column in COUNT_COLUMNS:
        df[column] = df[column].map(parse_count).round().astype("Int64")
    df["track_count"] = pd.to_numeric(df["track_count"], errors="coerce").astype("Int64")
    df["list_position"] = pd.to_numeric(df["list_position"], errors="coerce").astype("Int64")
    for column in ["release_date", "detail_date"]:
        df[column] = pd.to_datetime(df[column], errors="coerce", format="%Y-%m-%d")
    df["scraped_at"] = pd.to_datetime(df["scraped_at"], utc=True, errors="coerce")
    # absolute URLs are easier to use outside the website
    for column in ["album_url", "artist_url"]:
        df[column] = np.where(df[column].notna(), config.BASE_URL + df[column].astype(str), None)
    report["dtypes_after_conversion"] = {c: str(t) for c, t in df.dtypes.items()}
    return df


# ---------- 3. missing values ----------
def handle_missing_values(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    df = df.copy()
    report["missing_before"] = {c: int(n) for c, n in df.isna().sum().items() if n}

    # the album page shows the same title/artist/date -> use it when the card had none
    filled = {}
    for target, source in [("title", "detail_title"), ("artist", "detail_artist"),
                           ("release_date", "detail_date")]:
        mask = df[target].isna() & df[source].notna()
        filled[target] = int(mask.sum())
        df.loc[mask, target] = df.loc[mask, source]
    report["filled_from_album_page"] = filled

    # a record without ID, title or artist is useless -> drop it
    critical = ["album_id", "title", "artist"]
    missing_critical = df[critical].isna().any(axis=1)
    report["dropped_missing_critical"] = int(missing_critical.sum())
    df = df[~missing_critical]

    # album page failed (timeout) -> statistics unknown: keep NULL, mark with a flag
    df["has_details"] = df[COUNT_COLUMNS].notna().all(axis=1).astype(int)
    report["records_without_details"] = int((df["has_details"] == 0).sum())
    # 0 rendered track rows means the track list was not loaded, not an empty album
    report["track_count_zero_to_null"] = int((df["track_count"] == 0).sum())
    df.loc[df["track_count"] == 0, "track_count"] = pd.NA
    df["has_description"] = df["description"].notna().astype(int)
    return df.reset_index(drop=True)


# ---------- 4. duplicates ----------
def remove_duplicates(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    report["rows_before_dedup"] = len(df)
    hashable = df.drop(columns=["tags"]).astype(str)
    report["exact_duplicate_rows"] = int(hashable.duplicated().sum())
    df = df[~hashable.duplicated()]

    # the same album appears in several lists (e.g. 'rock' and 'pop', 'bestOf' and 'latest')
    report["duplicate_album_ids"] = int(df.duplicated(subset="album_id").sum())
    df = df.assign(list_name=df["genre"] + ":" + df["sort_order"])
    where_found = (df.groupby("album_id")
                     .agg(found_in_genres=("genre", lambda g: ",".join(dict.fromkeys(g))),
                          found_in_lists=("list_name", "nunique"),
                          best_list_position=("list_position", "min")))
    # keep the first occurrence = the genre list where the album was seen first
    df = (df.drop_duplicates(subset="album_id", keep="first")
            .drop(columns=["list_name"])
            .merge(where_found, left_on="album_id", right_index=True)
            .rename(columns={"genre": "primary_genre"})
            .reset_index(drop=True))
    report["rows_after_dedup"] = len(df)
    return df


# ---------- 5. validity checks ----------
def validate_values(df: pd.DataFrame, report: dict) -> pd.DataFrame:
    df = df.copy()
    negative = (df[COUNT_COLUMNS] < 0).any(axis=1).fillna(False)
    report["negative_counts_set_to_null"] = int(negative.sum())
    df.loc[negative, COUNT_COLUMNS] = pd.NA

    scrape_day = df["scraped_at"].dt.tz_localize(None).dt.normalize()
    future = df["release_date"] > scrape_day
    report["future_release_dates_set_to_null"] = int(future.sum())
    df.loc[future, "release_date"] = pd.NaT
    return df


# ---------- 6. derived features ----------
def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    scrape_day = df["scraped_at"].dt.tz_localize(None).dt.normalize()
    df["release_year"] = df["release_date"].dt.year.astype("Int64")
    df["album_age_days"] = (scrape_day - df["release_date"]).dt.days.astype("Int64")
    listens = df["listens"].astype("Float64")
    df["favourites_per_1k_listens"] = (df["favourites"].astype("Float64") * 1000
                                       / listens.where(listens > 0)).round(3)
    df["popularity_tier"] = pd.cut(df["listens"].astype("Float64"),
                                   bins=[-1, 1_000, 10_000, 100_000, np.inf],
                                   labels=["low", "medium", "high", "very_high"]).astype(object)
    df.loc[df["listens"].isna(), "popularity_tier"] = "unknown"
    df["tag_count"] = df["tags"].map(lambda t: len(t.split(",")) if isinstance(t, str) else 0)
    return df


def clean(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    report = {"raw_records": len(raw_df)}
    df = normalize_text_fields(raw_df, report)
    df = convert_types(df, report)
    df = handle_missing_values(df, report)
    df = remove_duplicates(df, report)
    df = validate_values(df, report)
    df = add_features(df)
    df = df[FINAL_COLUMNS].sort_values(["primary_genre", "best_list_position", "album_id"]).reset_index(drop=True)
    report["clean_records"] = len(df)
    report["missing_after"] = {c: int(n) for c, n in df.isna().sum().items() if n}
    return df, report


def log_report(report: dict) -> None:
    log.info("raw records:                    %d", report["raw_records"])
    log.info("text normalized in columns:     %s", ", ".join(report["text_columns_normalized"]))
    log.info("values changed by normalization: %s", report["text_values_changed"])
    log.info("filled from album page:         %s", report["filled_from_album_page"])
    log.info("dropped (no id/title/artist):   %d", report["dropped_missing_critical"])
    log.info("records without album details:  %d (statistics kept as NULL)", report["records_without_details"])
    log.info("track_count 0 -> NULL:          %d", report["track_count_zero_to_null"])
    log.info("exact duplicate rows removed:   %d", report["exact_duplicate_rows"])
    log.info("same album in several lists:    %d merged", report["duplicate_album_ids"])
    log.info("negative counts -> NULL:        %d", report["negative_counts_set_to_null"])
    log.info("future release dates -> NULL:   %d", report["future_release_dates_set_to_null"])
    log.info("missing values left (NULL):     %s", report["missing_after"])
    log.info("clean records:                  %d", report["clean_records"])


def run_cleaning() -> dict:
    """Read raw JSON -> clean -> save CSV. Fails if fewer than MIN_RECORDS remain."""
    raw_df = pd.DataFrame(json.loads(config.RAW_JSON_PATH.read_text()))
    df, report = clean(raw_df)
    log_report(report)
    if len(df) < config.MIN_RECORDS:
        raise ValueError(f"only {len(df)} clean records, at least {config.MIN_RECORDS} are required")
    df.to_csv(config.CLEANED_PATH, index=False)
    log.info("cleaned data saved to %s", config.CLEANED_PATH.name)
    return report


if __name__ == "__main__":
    config.setup_logging()
    run_cleaning()
