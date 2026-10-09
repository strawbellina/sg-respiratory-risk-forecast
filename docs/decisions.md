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

# Week 4 (Sep 21 – Sep 27): Weekly merge, EDA & history extension (src/merge_weekly.py, notebooks/02-eda-weekly-data.ipynb)

### Finding: one year of data was too weak to answer the question
The first EDA used 51 weeks (Sep 2025 – Sep 2026). Temperature and PSI looked strongly correlated with URTI
(temperature about −0.49 at lags 2–3), but both were negative at every lag and collapsed to near zero after
taking week-to-week differences, so they reflected shared seasonal drift rather than a lagged effect. Only humidity
and rainfall showed a weak positive hint at about 3 weeks. With one year, each season appeared once, so seasonal
patterns couldn't be separated from one-off infection waves, and calendar effects were inconsistent
(URTI fell during the March and June breaks but rose during the December break).

### Decision: extend the history back to Jan 2023
Extended both datasets to start in Jan 2023, roughly 3.5 years. Started at 2023 rather than earlier to avoid the
2020–2022 COVID years, which would distort the URTI series. Considered downloading data.gov.sg's yearly historical
CSVs instead, but stuck with the existing API backfill: it was already resume-safe, so extending it only meant
changing `start_date` and letting it run (with `caffeinate -i` to stop the laptop sleeping). URTI was extended by
loading the 2023–2026 CDA bulletins with one `load_bulletin(year)` function and concatenating them.

### Accepted gap: missing and incomplete source days
Backfill coverage checks against the expected 1,348 days (2023-01-01 to 2026-09-09) found:
- 2–9 Jan 2023 missing from PSI, temperature and humidity, with rainfall and PSI also sparse on 1 Jan. Since
  independent datasets fail on the same dates, this is most likely a gap at the source, not a script error.
- 21 PSI days missing in total, mostly in Apr–May 2023.
- Some rainfall days with far fewer or far more readings than the expected 288 per day.

Weeks containing a missing day are dropped automatically by the inner join plus the `= 7` filter, leaving
182 complete weeks (2023-01-15 to 2026-09-05). The odd rainfall reading counts are noted here; the rainfall
correlations were checked and are robust to the extreme week, but the individual days were not corrected.

### Finding: the weather signal survives with more data
With 182 weeks, temperature (−0.50 at lag 2), humidity (+0.45 at lag 1) and rainfall (+0.25) correlate with URTI
1–2 weeks later. Unlike the one-year sample, about ±0.2 survives differencing at lag 1 for all three, so the
signal is smaller than the raw correlations suggest but not purely seasonal. Pearson and Spearman agree within 0.04,
and removing the 312 mm rainfall week changes rainfall correlations by 0.01 at most. URTI's own lag-1
autocorrelation is 0.81, and a naive "same as last week" forecast has MAE 131 versus 220 for the overall mean,
which sets the benchmark for modelling.

### Decision: exclude PSI and hold out the Oct 2026 haze
PSI shows no association at any lag, but the period has no haze (weekly max PSI 93), so the effect at unhealthy
levels can't be tested. PSI is excluded from the model. The haze episode from late Sep/Oct 2026 is held out as a
case study: the model is trained on pre-haze data, and its forecast errors in haze weeks are compared with normal
test-set errors. A haze week is defined in advance as any week with a day of 24-hour PSI above 100.

### Decision: school holiday feature from MOE calendars
Built `school_closed_days` (closed weekdays per week, 0–5) from MOE's yearly press releases for 2023–2026, using the
primary/secondary calendar and excluding Children's Day (primary only). Mid-year and short breaks average 11–13%
below term time, but year-end breaks are higher, likely because the Dec–Jan seasonal rise outweighs the closure
effect. Seasonal terms and `school_closed_days` will both go into the model to separate the two.

### Limitations
- **Modest signal:** correlations of about ±0.2 after differencing are suggestive, not proof, especially given
  about 35 comparisons tested.
- **Weeks aren't independent:** with lag-1 autocorrelation of 0.81, the 182 weeks carry less independent
  information than their count suggests.
- **Weather and season overlap:** cool, humid weeks cluster in Dec–Jan, URTI's seasonal peak, so their effects are
  hard to separate even with 3.5 years.
- **No haze in the training data:** the model can't learn PSI effects at unhealthy levels.
- **Target is attendances, not infections:** URTI is the bulletin's average daily polyclinic attendances, which
  also reflect care-seeking behaviour (e.g. fewer visits during school holidays), not just illness.
- **Unobserved drivers:** circulating virus strains and population immunity aren't in the data and likely explain
  much of the variation.