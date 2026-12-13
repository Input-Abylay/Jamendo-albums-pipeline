# Final Project – Jamendo Albums: from website to database

**Course:** Data Collection & Preparation
**Team:** Abylay Almaskhanov ([@Input-Abylay](https://github.com/Input-Abylay)), Alibiy Armiyanov ([@miluca31](https://github.com/miluca31))
**Website:** [Jamendo Music](https://www.jamendo.com) – community album lists, e.g. <https://www.jamendo.com/community/rock/albums>

A complete mini data pipeline that **scrapes** album data from a JavaScript-rendered website with
**Playwright**, **cleans** it with **pandas**, **stores** it in a **SQLite3** table and runs the whole
workflow **once a day** with **Apache Airflow**.

```
 jamendo.com (JS, infinite scroll)                                   Airflow DAG  jamendo_albums_pipeline  (@daily)
 ┌──────────────────────────────┐   ┌───────────────────┐   ┌─────────────────────┐   ┌───────────────────────────┐
 │ /community/<genre>/albums    │──>│ scrape_albums     │──>│ clean_albums        │──>│ load_to_sqlite            │
 │ /album/<id>/<slug>           │   │ src/scraper.py    │   │ src/cleaner.py      │   │ src/loader.py             │
 └──────────────────────────────┘   │ Playwright        │   │ pandas              │   │ sqlite3 + sql/schema.sql  │
                                    └────────┬──────────┘   └─────────┬───────────┘   └────────────┬──────────────┘
                                   data/raw_albums.json/.csv   data/cleaned_albums.csv     data/output.db (albums,
                                                                                            pipeline_runs)
```

> **Why Jamendo and not Bandcamp?** We first registered Bandcamp Discover. When we started the
> scraper, Bandcamp answered every automated browser with a CAPTCHA ("Client Challenge") instead of the
> album list, so the data could only be collected by bypassing its bot protection. We did not want to do
> that, so we changed the website to Jamendo **with the instructor's approval**. Jamendo's `robots.txt`
> allows the pages we read (only `/api` is disallowed and we never call it directly), and its Terms of Use
> only forbid *commercial* text and data mining.

---

## 1. Website description

[Jamendo Music](https://www.jamendo.com) is a platform for independent artists who publish their music
under Creative Commons licences. Every genre has a *community* page with an album list.

Why it is a **dynamic** website (static `requests` + BeautifulSoup would not work):

| Dynamic behaviour | How the scraper handles it |
|---|---|
| The first HTML response contains only an empty list and a loader – album cards are added by JavaScript | `page.wait_for_selector("a.link-wrap[href^='/album/']")` waits until the cards exist |
| **Infinite scroll** – 12 albums are shown, the next 6 are requested from the server every time you reach the bottom | the scraper scrolls (`mouse.wheel` + `scroll_into_view_if_needed`), reads the cards after every scroll and stops at the limit or after 6 scrolls without new cards; if loading stalls it scrolls up a little and down again |
| **Interactive filters** – a `<select>` switches the list between *Best Of*, *Trending* and *Latest* without reloading the page | `page.select_option("#select_filter_albums", "latest")`, then waits until the first card changes and the network is quiet |
| Album statistics (listens, favourites, downloads, tags, tracks) exist only on the album page | every unique album page is opened once and read with one JavaScript function |

### Collected fields

Full description of every column (raw, cleaned, database): **[docs/data_dictionary.md](docs/data_dictionary.md)**.


| Field | Source | Example |
|---|---|---|
| album_id, album_url | card link `/album/641408/...` | `641408` |
| title, artist, release_date, cover_url | album card in the list | `The Next American Experiment`, `Claire`, `2026-07-14` |
| genre, sort_order, list_position | list we were scrolling | `rock`, `bestOf`, `1` |
| artist_id, artist_url | album page | `605962` |
| listens, favourites, downloads | album page `.stats` | `"1,313"`, `"2"`, `"19"` |
| tags | album page hashtags | `rock, singersongwriter, guitar` |
| track_count, description | album page | `6`, `Produced by TAMC...` |

## 2. Project structure

```
├── README.md
├── requirements.txt
├── airflow_dag.py            # Airflow DAG: scrape_albums >> clean_albums >> load_to_sqlite
├── main.py                   # runs the same 3 steps once without Airflow
├── .airflowignore            # Airflow parses only airflow_dag.py from this folder
├── src/
│   ├── config.py             # paths, genres, sort orders, limits, timeouts
│   ├── scraper.py            # stage 1 – Playwright scraping
│   ├── cleaner.py            # stage 2 – cleaning & preprocessing (pandas)
│   └── loader.py             # stage 3 – SQLite3 table creation + UPSERT + checks
├── sql/
│   ├── schema.sql            # table creation script (CREATE TABLE albums, pipeline_runs)
│   └── verification_queries.sql
├── scripts/
│   ├── airflow_env.sh        # environment variables for Airflow (AIRFLOW_HOME, dags folder, ...)
│   ├── export_airflow_logs.py# copies the task logs of a run to results/airflow_logs/
│   └── make_figures.py       # charts for the report, read from data/output.db
├── figures/                  # charts + Airflow UI screenshots of the successful runs
├── data/
│   ├── raw_albums.json       # raw scraper output (also as raw_albums.csv)
│   ├── cleaned_albums.csv    # cleaned dataset
│   └── output.db             # SQLite3 database
├── results/
│   ├── airflow_logs/         # task logs of the successful Airflow run (proof)
│   ├── airflow_run_states.txt# run / task states printed by the Airflow CLI
│   └── pipeline_summary.json # counts of every stage (written when you run main.py)
└── docs/
    ├── data_dictionary.md    # every field of every dataset: type, meaning, cleaning rule, range
    └── bandcamp_captcha.png  # the CAPTCHA that made us switch from Bandcamp
```

## 3. Installation

Requirements: **Python 3.11** (Airflow 3.4 supports 3.10–3.13), macOS or Linux (on Windows use WSL2 –
Airflow does not run natively on Windows), internet access.

```bash
python3.11 -m venv .venv
source .venv/bin/activate

# 1) scraping + cleaning libraries and the Chromium browser for Playwright
pip install -r requirements.txt
playwright install chromium

# 2) Apache Airflow – always with the official constraints file, otherwise pip resolves
#    incompatible versions of its ~200 dependencies
pip install "apache-airflow==3.4.1" \
  --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.11.txt"
```

## 4. How to run the scraping (without Airflow)

```bash
python -m src.scraper            # stage 1 only  -> data/raw_albums.json, data/raw_albums.csv
python -m src.cleaner            # stage 2 only  -> data/cleaned_albums.csv
python -m src.loader             # stage 3 only  -> data/output.db
python -m src.loader --init      # only create the tables from sql/schema.sql

python main.py                   # all three stages in a row
python main.py --skip-scrape     # clean + load the existing raw_albums.json (no internet)
```

Scraper settings can be changed with environment variables (defaults in `src/config.py`):

| Variable | Default | Meaning |
|---|---|---|
| `GENRES` | `rock,electronic,jazz,hiphop,pop` | Jamendo communities to scrape |
| `SORT_ORDERS` | `bestOf,latest` | values of the sort drop-down; one list per genre and sort order |
| `ALBUMS_PER_LIST` | `60` | albums taken from every list |
| `MAX_DETAIL_PAGES` | `1000` | maximum number of album pages opened |
| `HEADLESS` | `1` | `HEADLESS=0` opens a visible browser window (nice for the demo) |

A quick demo run (< 1 min, 1 genre, visible browser):

```bash
HEADLESS=0 GENRES=rock ALBUMS_PER_LIST=24 MAX_DETAIL_PAGES=5 python -m src.scraper
```

A full run takes about **12 minutes**: 10 lists (≈ 3 min) + ≈ 560 album pages (≈ 0.9 s each).

## 5. How to run Airflow

```bash
source .venv/bin/activate
source scripts/airflow_env.sh        # AIRFLOW_HOME=./airflow_home, dags folder = project folder
airflow standalone                   # first start: creates the metadata DB + admin user
```

* `airflow standalone` starts the scheduler, DAG processor, triggerer and the web UI at
  <http://localhost:8080>. The login is `admin`, the password is printed in the terminal and saved in
  `airflow_home/simple_auth_manager_passwords.json.generated`.
* The DAG **`jamendo_albums_pipeline`** is unpaused automatically
  (`DAGS_ARE_PAUSED_AT_CREATION=False`), so the scheduler creates the run of the current day by itself.
* Start an extra run manually: the ▶ button in the UI, or
  ```bash
  airflow dags trigger jamendo_albums_pipeline
  ```
* Useful commands (in a second terminal, after `source scripts/airflow_env.sh`):
  ```bash
  airflow dags list-import-errors                      # must print "No data found"
  airflow tasks list jamendo_albums_pipeline           # scrape_albums, clean_albums, load_to_sqlite
  airflow dags list-runs jamendo_albums_pipeline       # state of every run
  airflow dags test jamendo_albums_pipeline            # run the whole DAG once in the terminal
  ```

### DAG design

| Setting | Value | Why |
|---|---|---|
| `schedule` | `@daily` | runs once every 24 h (00:00 UTC) – never more often |
| `catchup` | `False` | no automatic runs for the days before the first start |
| `max_active_runs` | `1` | two scrapes never run at the same time |
| `retries` | `2`, `retry_delay` 2 min, exponential backoff (max 10 min) | network timeouts / a browser that did not start are retried automatically |
| `execution_timeout` | 60 min | a hanging browser cannot block the pipeline forever |
| data between tasks | files in `data/` | XCom only carries small summaries (record counts), not the dataset |

Logs: each task writes to `airflow_home/logs/dag_id=jamendo_albums_pipeline/run_id=.../task_id=.../attempt=N.log`
(visible in the UI → Grid → task → *Logs*). The logs of our successful run are copied to
[`results/airflow_logs/`](results/airflow_logs/).

## 6. Cleaning & preprocessing (src/cleaner.py)

| Step | What exactly happens |
|---|---|
| Text normalization | HTML entities decoded, Unicode NFC, tabs/newlines/double spaces removed (`"\n\t\tClaire\n"` → `"Claire"`), genre and tags lower-case, tags de-duplicated, empty strings → missing |
| Type conversion | `"1,328,998"` → `1328998` (integer, also `2.5k` → `2500`), `"2026-07-14"` → date, album/artist ID extracted from the URL → integer, relative URLs → absolute |
| Missing values | title/artist/date from the album page if the card had none; rows without ID, title or artist are dropped; if an album page failed, statistics stay **NULL** with `has_details = 0` (we do not invent zeros); `track_count = 0` → NULL |
| Duplicates | exact duplicate rows removed; the same album found in several lists (e.g. *rock* and *pop*, *Best Of* and *Latest*) is merged into one row, keeping all genres in `found_in_genres` and the count in `found_in_lists` |
| Validity | negative counts → NULL, release dates after the scrape date → NULL |
| New features | `release_year`, `album_age_days`, `favourites_per_1k_listens`, `popularity_tier` (low < 1k ≤ medium < 10k ≤ high < 100k ≤ very_high listens), `tag_count`, `has_description` |
| Quality gate | if fewer than **200** clean records remain, the task fails (and Airflow retries it) |

## 7. Database (sql/schema.sql)

Table **`albums`** – one row per album, `album_id INTEGER PRIMARY KEY`, `CHECK` constraints on every
numeric column, indexes on genre, artist and release date. Table **`pipeline_runs`** – one row per load
with the counts of that run.

The loader uses an **UPSERT**
`INSERT ... ON CONFLICT(album_id) DO UPDATE SET ...` inside **one transaction**:
new albums are inserted, albums we already have get their new statistics (listens grow every day) and
`first_seen_at` is never overwritten. Running the pipeline again never creates duplicates.

```bash
sqlite3 -header -column data/output.db < sql/verification_queries.sql
```

## 8. Expected output

End of the successful **scheduled** Airflow run `scheduled__2026-12-13T00:00:00+00:00`
(all three tasks green, 11.5 min in total; full logs in [`results/airflow_logs/`](results/airflow_logs/)):

```
scrape_albums   list genre='electronic' sort='latest': 60 albums collected
                listing pages done: 600 cards in total
                scraping finished in 681 s: 600 raw records, 564 unique albums, 0 album pages failed
clean_albums    values changed by normalization: {'title': 23, 'detail_title': 23, 'detail_artist': 600, 'description': 323}
                same album in several lists:    36 merged
                missing values left (NULL):     {'description': 214}
                clean records:                  564
load_to_sqlite  load into output.db: 564 records -> 564 inserted, 0 updated, table now has 564 rows
                check duplicate_album_ids            0
                check clean_ids_missing_in_db        0
                PIPELINE OK: 600 raw -> 564 clean -> 564 inserted / 0 updated -> 564 rows in albums
```

A second run on an existing database inserts only the albums that are new since the last run and
**updates** the others (fresh listens / favourites / downloads) – the row count never contains duplicates.

The exact numbers change a little from day to day, because the *Latest* lists get new albums and
the *Best Of* lists are re-ranked. In the Airflow UI all three tasks are green (success).

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `Executable doesn't exist ... chromium` | run `playwright install chromium` |
| `BrowserType.launch: Timeout` | rare on macOS; Airflow retries the task automatically, or run again |
| `TargetClosedError: ... browser has been closed` | the browser died (e.g. the laptop went to sleep). The scraper restarts it up to 3 times and continues; if that is not enough, Airflow retries the task. Keep the laptop on power or run `caffeinate -i` during long runs |
| `FileNotFoundError: 'airflow'` when starting standalone | the virtualenv is not active – run `source scripts/airflow_env.sh` (it adds `.venv/bin` to `PATH`) |
| DAG not visible in the UI | `airflow dags list-import-errors`; check that `AIRFLOW__CORE__DAGS_FOLDER` points to the project folder |
| `only N clean records, at least 200 are required` | the website was slow / changed – look at the scrape task log, increase `ALBUMS_PER_LIST` |
| task crashes on macOS right after start | `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES` must be set (done in `scripts/airflow_env.sh`) |

## 10. Authors

| Author | GitHub | Main responsibility |
|---|---|---|
| Abylay Almaskhanov | [@Input-Abylay](https://github.com/Input-Abylay) | website analysis, Playwright scraper (`src/scraper.py`), Airflow DAG and setup |
| Alibiy Armiyanov | [@miluca31](https://github.com/miluca31) | cleaning (`src/cleaner.py`), SQLite schema and loader (`sql/`, `src/loader.py`), data dictionary, figures |

Both authors designed the pipeline together, tested it and wrote the documentation.
