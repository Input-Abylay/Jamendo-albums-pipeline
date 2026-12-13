# Data dictionary

Description of every dataset produced by the pipeline. The values in the *Range / example* columns
come from the database after the three Airflow runs of 2026-12-13 (565 albums).

| File | Stage | Rows | Description |
|---|---|---|---|
| `data/raw_albums.json` | 1 scrape | 600 | exactly what the scraper extracted, one object per album card (same album can appear in several lists) |
| `data/raw_albums.csv` | 1 scrape | 600 | the same raw records as a flat table (`tags` is a list written as text) |
| `data/cleaned_albums.csv` | 2 clean | 564 | cleaned dataset, one row per album, same columns as the `albums` table without the two load timestamps |
| `data/output.db` | 3 load | 565 | SQLite3 database with the tables `albums` and `pipeline_runs` (schema: `sql/schema.sql`) |

---

## 1. Raw records – `data/raw_albums.json` / `.csv`

All values are kept exactly as they appear on the website (strings, whitespace, thousands separators).

| Field | Type (raw) | Source on the website | Example |
|---|---|---|---|
| `album_url` | string | link of the album card in the list | `/album/641408/the-next-american-experiment` |
| `title` | string | card title | `The Next American Experiment` |
| `release_date` | string `YYYY-MM-DD` | `<meta content>` inside the card title | `2026-07-14` |
| `artist` | string | card subtitle | `Claire` |
| `cover_url` | string | card image | `https://usercontent.jamendo.com?...&id=641408&width=300` |
| `genre` | string | Jamendo community (genre) of the list being scrolled | `rock` |
| `sort_order` | string | value of the sort drop-down: `bestOf` or `latest` | `bestOf` |
| `list_position` | integer | position of the card in that list (1 = top) | `1` |
| `scraped_at` | string ISO-8601 UTC | time the list was scraped | `2026-12-13T09:22:31+00:00` |
| `detail_title` | string | `<h1>` of the album page | `The Next American Experiment` |
| `artist_url` | string | artist link on the album page | `/artist/605962/claire` |
| `detail_artist` | string | artist name on the album page (contains tabs/newlines) | `"\n\t\t\tClaire\n\t\t"` |
| `tags` | list of strings | hashtags on the album page | `["rock", "singersongwriter", "guitar"]` |
| `detail_date` | string `YYYY-MM-DD` | date shown on the album page | `2026-07-13` |
| `listens` | string | album page statistics | `"1,313"` |
| `favourites` | string | album page statistics | `"2"` |
| `downloads` | string | album page statistics | `"19"` |
| `track_count` | integer | number of track rows on the album page | `6` |
| `description` | string or null | "About this album" text | `Produced by TAMC. Vocals by Claire...` |

---

## 2. Table `albums` (also `data/cleaned_albums.csv`)

One row per album. Primary key: `album_id`. "NULL allowed" means the value can be missing and why.

| Column | SQLite type | Meaning | Derived from / cleaning rule | Range / example | NULL allowed |
|---|---|---|---|---|---|
| `album_id` | INTEGER **PK** | Jamendo album ID | number extracted from `album_url` | 591042 .. 652316 | no |
| `title` | TEXT | album title | whitespace/HTML entities normalized; from album page if missing on the card | `Lieder ohne Worte 3` | no (row dropped) |
| `artist` | TEXT | artist name | normalized; from album page if missing on the card | `Ravello` (254 different artists) | no (row dropped) |
| `artist_id` | INTEGER | Jamendo artist ID | number extracted from `artist_url` | 1336 .. 607711 | yes – album page not read |
| `primary_genre` | TEXT | genre list where the album was found first | raw `genre`, lower-case | `rock`, `electronic`, `jazz`, `hiphop`, `pop` | no |
| `found_in_genres` | TEXT | all genres whose lists contained the album | merged duplicates, comma-separated | `jazz` or `electronic,pop` | no |
| `found_in_lists` | INTEGER | number of different genre+sort lists with this album | count of merged duplicates | 1 .. 2 | no |
| `best_list_position` | INTEGER | best (lowest) position in any list | min of `list_position` | 1 .. 60 | no |
| `release_date` | TEXT `YYYY-MM-DD` | release date | from the card, else album page; future dates → NULL | 2025-01-06 .. 2026-12-12 | yes |
| `release_year` | INTEGER | year of `release_date` | derived | 2025 .. 2026 | yes |
| `album_age_days` | INTEGER | days between release and scrape | derived | 1 .. 706 | yes |
| `track_count` | INTEGER | number of tracks | 0 rendered tracks → NULL | 1 .. 35 | yes |
| `listens` | INTEGER | number of listens | `"1,313"` → 1313; negative → NULL | 0 .. 99,178 | yes – album page not read |
| `favourites` | INTEGER | users who added the album to favourites | same conversion | 0 .. 4 | yes – album page not read |
| `downloads` | INTEGER | number of downloads | same conversion | 0 .. 60 | yes – album page not read |
| `favourites_per_1k_listens` | REAL | favourites per 1,000 listens | `favourites * 1000 / listens` | 0 .. 5.714 | yes – when `listens = 0` (1 album) |
| `popularity_tier` | TEXT | listens bucket | `pd.cut`: low < 1k ≤ medium < 10k ≤ high < 100k ≤ very_high; `unknown` if no listens | low 422, medium 104, high 39 | no |
| `tags` | TEXT | hashtags of the album | lower-case, `#` removed, duplicates removed, comma-separated | `jazz,smoothjazz,piano` | yes – album without tags |
| `tag_count` | INTEGER | number of tags | derived | 1 .. 9 | no |
| `has_description` | INTEGER 0/1 | album has an "About" text | derived | 1 = 350 albums | no |
| `description` | TEXT | "About this album" text | whitespace normalized | – | yes – 215 albums have no text |
| `has_details` | INTEGER 0/1 | album page was read successfully | 1 if listens, favourites and downloads exist | 1 for all 565 | no |
| `album_url` | TEXT UNIQUE | absolute album URL | `https://www.jamendo.com` + raw URL | `https://www.jamendo.com/album/591042/...` | no |
| `artist_url` | TEXT | absolute artist URL | same | `https://www.jamendo.com/artist/367733/ravello` | yes |
| `cover_url` | TEXT | cover image URL | unchanged | `https://usercontent.jamendo.com?...` | yes |
| `scraped_at` | TEXT ISO-8601 UTC | time of the scrape that produced the current values | from the scraper | `2026-12-13T09:23:51Z` | no |
| `first_seen_at` | TEXT ISO-8601 UTC | time the album was first inserted | set on INSERT, never updated | `2026-12-13T08:29:21Z` | no |
| `last_updated_at` | TEXT ISO-8601 UTC | time of the last load that touched the row | set on every UPSERT | `2026-12-13T09:33:44Z` | no |

Indexes: `primary_genre`, `artist_id`, `release_date`.

---

## 3. Table `pipeline_runs`

One row per execution of the load step – the history of all pipeline runs.

| Column | SQLite type | Meaning | Example |
|---|---|---|---|
| `run_id` | INTEGER PK AUTOINCREMENT | sequence number of the load | `1` |
| `run_label` | TEXT | Airflow `run_id` (or `manual` when run with `main.py`) | `scheduled__2026-12-13T00:00:00+00:00` |
| `loaded_at` | TEXT ISO-8601 UTC | time of the load | `2026-12-13T08:29:21Z` |
| `raw_records` | INTEGER | records produced by the scraper | `600` |
| `clean_records` | INTEGER | records after cleaning | `564` |
| `inserted_rows` | INTEGER | new albums inserted | `564` |
| `updated_rows` | INTEGER | existing albums updated | `0` |
| `total_rows_after` | INTEGER | rows in `albums` after this load | `564` |
