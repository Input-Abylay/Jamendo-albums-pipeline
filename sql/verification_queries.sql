-- Queries to inspect the result in the SQLite database.
-- Run:  sqlite3 -header -column data/output.db < sql/verification_queries.sql

-- 1. How many albums are stored, and are there duplicates? (duplicates must be 0)
SELECT COUNT(*) AS total_albums,
       COUNT(*) - COUNT(DISTINCT album_id) AS duplicate_ids
FROM albums;

-- 2. Albums and average popularity per genre
SELECT primary_genre,
       COUNT(*)                AS albums,
       ROUND(AVG(listens))     AS avg_listens,
       MAX(listens)            AS max_listens,
       ROUND(AVG(track_count), 1) AS avg_tracks
FROM albums
GROUP BY primary_genre
ORDER BY albums DESC;

-- 3. Top 10 albums by listens
SELECT album_id, title, artist, primary_genre, release_date, listens, favourites, downloads
FROM albums
ORDER BY listens DESC
LIMIT 10;

-- 4. Missing values per important column (NULL is allowed only where it makes sense)
SELECT SUM(release_date IS NULL) AS no_release_date,
       SUM(listens IS NULL)      AS no_listens,
       SUM(track_count IS NULL)  AS no_track_count,
       SUM(description IS NULL)  AS no_description,
       SUM(tags IS NULL)         AS no_tags
FROM albums;

-- 5. Albums that were found in more than one genre list (merged duplicates)
SELECT album_id, title, artist, found_in_genres, found_in_lists
FROM albums
WHERE found_in_lists > 1
ORDER BY found_in_lists DESC
LIMIT 10;

-- 6. Popularity tiers
SELECT popularity_tier, COUNT(*) AS albums
FROM albums
GROUP BY popularity_tier
ORDER BY albums DESC;

-- 7. History of pipeline runs (one row per load - proof of every execution)
SELECT * FROM pipeline_runs ORDER BY run_id;
