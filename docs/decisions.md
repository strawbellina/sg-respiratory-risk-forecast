# Week 2 (Sep 7 – Sep 13): Environmental Data Extraction & Storage (src/extract_environment.py)

### Decision: SQLite over CSV for storage
Chose SQLite (`data/environment.db`) instead of flat CSV files, per the project's SQL emphasis. Using `INSERT OR IGNORE` with a `PRIMARY KEY (date, timestamp)`
constraint gives natural deduplication, and Week 4's dataset merge will use a SQL
JOIN instead of a pandas merge.

### Decision: python-dotenv for API key management
Store the data.gov.sg API key in a git-ignored `.env` file rather than hardcoding
it or relying on shell exports (which don't persist across terminal sessions/restarts).

### Bug found: pagination was silently truncating results
Initial `fetch_env_data` implementation was only capturing ~25 for rainfall due to a pagination handling issue. Fixed by properly looping on `paginationToken` until exhausted. Caught this by comparing actual row counts against expected reporting frequency. NEA's documentation confirms rainfall is collected every 5 minutes (~288 readings per day). 

### Bug found: unconditional DROP TABLE was wiping backfill progress
An early version dropped and recreated `raw_rainfall`/`raw_temperature`/`raw_humidity` at the start of every script run — intended as a one-time fix for the pagination bug above, but left in the permanent code path. 

This meant any interrupted or re-run backfill lost all prior progress, which made the process painfully slow in practice: every time my laptop slept, timed out, or I had to stop the script partway through, the next run wiped everything and started the 365-day backfill completely from scratch. Fixed by separating one-time schema setup (`CREATE TABLE IF NOT EXISTS`, safe to rerun) from the backfill logic, and removing the DROP entirely from the regular run path.

### Decision: resume-safe backfill with per-day skip check
Added a check at the start of each day's loop iteration (`SELECT 1 FROM {table}
WHERE date = ?`) (line 130) to skip dates already present before making an API call. This makes the backfill safe to interrupt (e.g. laptop sleep, manual stop) and rerun
without data loss or duplicate work - important given the 365-day range and
rate-limited API.

### Resolved: 1 missing day of data
`raw_temperature` is missing data for [2026-04-03] due to a failed API fetch during
backfill that wasn't manually retried. Re-running the backfill
(which skips completed days) filled the gap, so `weather_psi` now has 366 rows
with full coverage.
### Schema
Four raw tables (`raw_psi`, `raw_rainfall`, `raw_temperature`, `raw_humidity`),
each with `(date, timestamp, value)` and a composite primary key on
`(date, timestamp)`. Daily aggregates (`daily_psi`, `daily_rainfall`, etc.) are
rebuilt from raw tables via `build_aggregates()`, then joined into a single
`weather_psi` table (one row per date), the table Week 3 & 4 work will build on.

# Week 3 (Sep 14 – Sep 20): URTI Data Cleaning (notebooks/URTI-data-cleaning.ipynb)

### Decision: use CDA weekly bulletins, not an API
MOH's Weekly Infectious Disease Bulletin is now published by the Communicable
Diseases Agency (CDA) as one Excel file per year, not a clean API. Downloaded the 2025
and 2026 bulletins and kept only the "Acute Upper Respiratory Tract infections"
column.

### Decision: parse the week range into week_start / week_end
The bulletin stores each week as a single string ("dd/mm/yyyy - dd/mm/yyyy").
Split it on " - " and parsed both halves into proper dates, so the Week 4 SQL
JOIN can use `BETWEEN week_start AND week_end`.

### Decision: combine 2025 and 2026 files, then trim to the weather window
Concatenated the two yearly files, then kept only weeks that overlap the
weather data range (2025-09-09 to 2026-09-09). The overlap rule keeps the two
edge weeks, which are only partly covered by weather data. Week 4 handles
these by filtering on days of coverage.

### Decision: store as urti_cases in the same SQLite database
Wrote the cleaned table to `data/environment.db` with `if_exists="replace"`,
so the notebook can be rerun safely without duplicating rows. Dates are saved
as Python date objects, which pandas writes as ISO text (YYYY-MM-DD), which is
what the Week 4 `BETWEEN` comparison relies on.
