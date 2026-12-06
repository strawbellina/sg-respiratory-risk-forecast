# Decisions log

A running log of every decision, bug, finding and rule fixed in advance, written week by week as the project went.
Later entries sometimes override earlier ones; where that happens the earlier entry has a *Superseded* note and is
kept as written, so the reasoning stays visible. For the polished summary, see the [README](../README.md).

### Where things ended up
| Result | Value | Section |
|---|---|---|
| Walk-forward MAE, 52 test weeks | final model (ridge predicting the change, with weather) **113.2** vs naive 141.5 (−20%); same model without weather 142.3; first version (ridge predicting the level) 117.8 | Week 7, Sprint Day 5 |
| High risk tier | caught **9 of 14** busy weeks, 2 false alarms (naive: 9 of 14, 5) | Sprint Days 1, 5 |
| Haze, Sep–Oct 2026 | under-forecast **about 3×** the usual amount; PSI correlates 0.75 with URTI, 0.74 with the error | Sprint Days 2, 5 |
| Cost | extra visits × \$90.36, the full (unsubsidised) cost of a consultation | Sprint Day 5 |
| Robustness | random forest and gradient boosting don't clearly beat ridge (115–127 vs 113); every model beats naive; the tier's edge over naive holds in about 90% of block-bootstrap resamples | Sprint Day 6 |
| Live forecast | current week, refreshed every Sunday | Sprint Day 3, Summary |

### Why URTI, weekly, polyclinic attendances and weather
- **URTI** is by far the highest-volume condition in CDA's Weekly Infectious Disease Bulletin: about 2,600
  polyclinic attendances a day in 2025, nearly 6 times the next (acute diarrhoea, about 440). It drives much of
  the seasonal load on primary care, so it's where a demand forecast is most useful.
- **Weekly** because the bulletin is the only consistent, public, multi-year series of respiratory attendances in
  Singapore, and it's weekly; a week is also the horizon for planning rosters and clinic sessions.
- **Polyclinic attendances, not infections**, because that's what's counted, and it's what capacity planning needs.
- **Weather** because it's public, real-time and itself forecastable, so a signal from it is usable before the week
  starts. The open question was whether it adds anything in a tropical climate, where the link is weaker than in
  countries with distinct flu seasons.
- **Built to work live from the start:** every evaluation uses only data that would have been published by the
  forecast Sunday, so the test results reflect how the forecast would perform in real use.

### Sections
Weeks 2–4: data extraction, URTI cleaning, merge and EDA · Week 5: features, split and haze rule · Week 6:
baseline · Week 7: walk-forward evaluation and the publication-delay correction · Sprint prep: haze-period data ·
Sprint Days 1–4: risk/cost layer, haze case study, live forecast and dashboard, README and cleanup · Summary ·
Sprint Day 5: audit, 2027 calendar, bias experiment and model change, single cost · Sprint Day 6: the bar,
robustness checks, live-weeks rule.

# Week 2 (Sep 7 – Sep 13): Environmental Data Extraction & Storage (src/extract_environment.py)

*Note: the backfill window was one year at this point ("365-day", "366 rows" below); Week 4 extended it to Jan
2023. The script now takes `--start`, `--end` and `--metrics` instead of edited dates (Sprint Day 4).*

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
WHERE date = ?`) in `backfill_metric()` to skip dates already present before making an API call. This makes the backfill safe to interrupt (e.g. laptop sleep, manual stop) and rerun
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

# Week 3 (Sep 14 – Sep 20): URTI Data Cleaning (notebooks/01-URTI-data-cleaning.ipynb)

*Superseded in part: Week 4 extended URTI to 2023–2026 and the notebook no longer trims to the weather window.*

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

# Week 5 (Oct 12 – Oct 18): Feature engineering (src/features.py, src/calendar_features.py)

### Decision: feature set
*Superseded by the Week 7 correction: URTI lags are 2–3, not 1–2, because of the publication delay.*

One row per bulletin week (Sun–Sat), saved to the `weekly_features` table. The target is `urti_cases`, and the
features are:
- `urti_lag1`, `urti_lag2`
- `total_rainfall`, `avg_temp` and `avg_humidity`, each at lags 1 and 2
- `season_sin`, `season_cos`
- `school_closed_days` for the target week, which is known in advance from the MOE calendar

Same-week weather is left out because it isn't known when forecasting. PSI is excluded (see Week 4). The table is
built in `src/features.py`.

### Bug found: missing PSI days were dropping whole weeks of usable weather
`weather_psi` inner-joins PSI, rainfall, temperature and humidity, so a day with no PSI reading also lost its other
three readings. The `= 7` filter in `weekly_merged` then dropped the whole week. 8 of the 11 weeks missing from
`weekly_merged` were missing only PSI (Apr–May 2023 plus four single days in 2023–24). Since PSI isn't a feature,
`features.py` builds weekly weather directly from `daily_rainfall`, `daily_temperature` and `daily_humidity`,
still requiring all 7 days. `weekly_merged` is unchanged because the EDA and the haze rule rely on it.

### Decision: build on the full URTI calendar, then reindex before shifting
URTI has all 193 weeks with no gaps, so weather is left-joined onto `urti_cases` rather than the other way round.
A week with incomplete weather keeps its URTI value and can still be a target, since the model only uses weather
from the two weeks before. The frame is then reindexed onto a full `W-SUN` calendar so `shift(k)` always means
k weeks back. Together with the PSI fix, this gives 189 usable weeks instead of 168 (2023-01-29 to 2026-09-06).
Lags were checked by date lookup against `urti_cases` and `weekly_merged`, not by row position.

### Decision: no imputation of missing weather days
After the PSI fix, only three weeks of weather are incomplete:
- 2023-01-01: 6 days missing, too many to fill.
- 2023-01-08: 2 days missing.
- 2026-09-06: not missing, just after the backfill's end date.

Filling 2023-01-08 with the average of its other days would add one training row, which isn't worth an extra
assumption.

### Decision: school calendar returns NaN outside its coverage
`school_closed_days` covers 2022-11-19 to 2026-09-13 and returns NaN outside that range rather than 0, so
uncovered weeks are dropped instead of being quietly treated as term time. The 2026 Oct–Dec dates (Deepavali,
year-end break) had to be added before the haze case study. *(Done on Sprint Day 2.)*

### Decision: seasonal terms from day of year
`season_sin` and `season_cos` use the mid-week day of year divided by 365.25, rather than the ISO week number,
which jumps between years with 52 and 53 weeks. Late December and early January come out as neighbours.

### Decision: train/test split (fixed before any modelling)
*Updated in Week 7: with the publication delay, the fixed training set ends 2025-08-24 (135 weeks) and the naive
benchmark is 141.5, not 99. The split dates themselves didn't change.*

| Set | Weeks (by `week_start`) | Rows |
|---|---|---|
| Train | 2023-01-29 to 2025-08-31 | 136 |
| Test | 2025-09-07 to 2026-08-30 (last week ends 2026-09-05) | 52 |
| Haze holdout | 2026-09-13 onwards | after the Nov backfill |

The split is chronological and nothing is shuffled. The week of 2026-09-06 is in none of the sets: it sits
between test and the haze holdout. Test rows use train-period values as lags, which is fine because those weeks
are already known at forecast time. The naive "same as last week" MAE on the test set is **99**, lower than the
131 over all weeks in Week 4. This is the number the Week 6 baseline has to beat.

### Decision: haze-week rule (fixed before seeing haze data)
A haze week is any week whose `max_psi` in `weekly_merged` is above 100. That means at least one day where the
daily average of the 24-hour PSI, averaged across the five regions, exceeds 100, the start of NEA's "Unhealthy"
band (101–200). This is stricter than "any region above 100 for any hour", because regional averaging and
daily averaging both smooth out peaks. Post-haze weeks are the 2 weeks after the last haze week. This matches the
model's lag-2 features and the Week 4 EDA, where weather–URTI associations peaked at lags 1–2 and faded
afterwards. A week with a missing PSI day and no recorded day above 100 counts as neither haze nor normal and
is reported separately. PSI coverage for Sep–Nov 2026 must be checked after the backfill.

# Week 6 (Oct 19 – Oct 25): Baseline (src/baseline.py)

*Superseded: the numbers below assumed last week's URTI was available and were replaced in Week 7. The method
(how alpha is chosen) still applies, with `gap=1` added.*

### Decision: how the ridge penalty is chosen
Each ridge model is a `StandardScaler` + `Ridge` pipeline, fit once on the 136 training weeks. Alpha is chosen from
30 values between 0.01 and 1000 (log-spaced) by `GridSearchCV` with `TimeSeriesSplit(n_splits=5)`, scored by MAE.
Each fold trains on earlier weeks and validates on the next 22, so validation always comes after training. Because
the scaler is inside the pipeline, each fold is scaled using only its own training weeks. The test set is not used
until the final models are fixed.

### Result: weather ridge edges past naive, but not reliably
| Model | Test MAE (52 weeks) | Alpha |
|---|---|---|
| Naive "same as last week" | 99.2 | — |
| Ridge, no weather | 108.0 | 0.01 |
| Ridge, with weather | 92.7 | 8.53 |

Ridge without weather is worse than naive: it mostly copies last week (`urti_lag1`), then pulls towards the average
through `urti_lag2` and the seasonal terms. Adding weather gives a 6.6 MAE improvement over naive, but it wins in
only 25 of 52 weeks, and the gain is small next to the week-to-week variation (rough t ≈ 0.5). The improvement is all
in the second half of the test year (86 vs 103), with none in the first half (100 vs 96).

The gain isn't just from the weather model's stronger penalty. Refitting the no-weather model at the same alpha
(8.53) gives 104.0, still well above 92.7, so about 11 of the 15-point gap comes from the weather features. This was
a diagnostic only, since it uses the test set, and it wasn't used to choose either model.

Weather coefficients match the Week 4 EDA: higher rainfall and humidity at lag 1 come before more URTI, and
temperature adds little once humidity is included. The features are correlated, so individual coefficients
shouldn't be over-read. Walk-forward evaluation (Week 7) will show whether the gain holds up.

### Notes
- The no-weather model chose the smallest alpha in the grid (0.01). A no-penalty fit gives the same MAE (108.0), so
  the grid boundary doesn't matter.
- The first CV fold trains on only 26 weeks, less than a full seasonal cycle, so its score is noisier but counts
  equally in the average.

# Week 7 (Oct 26 – Nov 1): Evaluation (src/evaluate.py)

### Decision: final model selection rule (fixed before running walk-forward)
The final model is whichever of naive, ridge without weather and ridge with weather has the lowest walk-forward MAE
on the 52 test weeks. RMSE is reported alongside but doesn't decide; if the winner on MAE has a clearly worse RMSE,
that is noted. If neither ridge model beats naive, naive is the final model and this is reported as the result.

*Updated on Sprint Day 5: the rule was applied again with two "predict the change" models added; ridge predicting
the change, with weather, won (113.2) and is now the final model.*

### Correction: URTI is published about 5 days after the week ends (affects Weeks 5–6)
CDA publishes each week's bulletin about 5 days after the week ends (Oct 11–17 came out Oct 22). Forecasts are
made on the Sunday a week starts, so the latest published URTI is 2 weeks back. Weeks 5–6 assumed last week's URTI
was available, which it wouldn't be in live use. The Week 5–6 entries above are left as they were; these changes
replace them:
- **Features:** URTI lags 2–3 instead of 1–2 (`LATEST_URTI_LAG = 2` in `features.py`). Weather lags 1–2 are
  unchanged because data.gov.sg weather is real-time. Still 189 usable weeks.
- **Naive benchmark:** "same as the latest published week" (lag 2), test MAE 141.5, not 99.2.
- **Training data:** only weeks whose URTI is published by forecast day (`published()` in `baseline.py`). The
  fixed training set now ends 2025-08-24 (135 weeks), and cross-validation uses `gap=1` so tuning follows the same rule.
- **Week 6 rerun (fixed fit):** naive 141.5, ridge without weather 147.2, ridge with weather 132.6. These replace
  the Week 6 numbers.

### Result: walk-forward evaluation
For each of the 52 test weeks, both ridge models are refit on every week published by that Sunday, with alpha
re-chosen by the same cross-validation, and forecast that one week. Results are saved to `results/results.csv` and
plotted in `docs/figures/walk_forward_residuals.png`.

| Model | MAE | RMSE | Weeks beating naive | Rough t vs naive |
|---|---|---|---|---|
| Naive (latest published week) | 141.5 | 187.9 | — | — |
| Ridge, no weather | 147.5 | 177.8 | 22 of 52 | −0.4 |
| Ridge, with weather | **117.8** | **150.1** | 26 of 52 | 1.3 |

**Final model (by the rule above): ridge with weather.** It also has the lowest RMSE, so the two metrics agree.

- **Its gain comes from avoiding big misses.** It wins only half the weeks, but its worst miss is 468 against naive's
  681. Naive lags every wave by two weeks, so it fails when a wave turns (worst: 2026-06-07, still forecasting the
  May peak after the drop).
- **Suggestive, not significant.** A 17% MAE reduction, consistent with the EDA, but t ≈ 1.3 over one test year
  (about a 20% chance of a gain this size by luck), and consecutive weeks aren't independent.
- **Ridge without weather is worse than naive**, so the gain isn't just from using ridge.
- **Both ridge models under-forecast** by about 70 on average (35 of 52 weeks), most during the Jan and May waves.
  Ridge shrinks towards the training average, and with URTI 2 weeks old it can't keep up with rises.
- **Alpha is unstable:** 3.9 to 304 across weeks for the weather model, another sign of noisy data.
- **Weather coefficients match the EDA:** higher humidity, lower temperature and more rainfall at lags 1–2 come
  before more URTI.

**Follow-up for the buffer week (Nov 16–22):** a "predict the change" ridge, which shrinks towards the latest
published value instead of the average, could reduce the under-forecasting. It would be reported as a follow-up
experiment, not a replacement for this result, since the selection rule was fixed before these numbers were seen.
*(Not done in the buffer week; moved to Future work in the README.)*

# Sprint prep (Nov 26 – Nov 27): Haze-period data refresh (notebooks/01-URTI-data-cleaning.ipynb, src/extract_environment.py)

### Decision: two weeks of URTI entered by hand from PDF bulletins
CDA's 2026 Excel only reached 1–7 Nov, but the weekly PDF bulletins for 8–14 Nov (2731) and 15–21 Nov (2749) were
already out. These are added in notebook 01 as provisional values; Excel rows win if CDA later fills the same weeks.
The PDFs report the same series: their 2025 column (2487, 2445) matches the 2025 Excel exactly, aligned by E-week.
They are needed for a live forecast on Sun 29 Nov, whose URTI lags 2–3 are exactly these two weeks. `urti_cases`
now has 203 weeks, 2023-01-01 to 2026-11-21.

### Data refresh
Weather and PSI backfilled from 10 Sep to 25 Nov 2026. 30 Oct and 2 Nov are slightly short at source and are kept,
as with earlier gaps. PSI had 22 days above 100 between 15 Sep and 25 Oct, with an unbroken run from 6 to 21 Oct
peaking at 188.3 on 16 Oct, so the haze holdout contains real haze weeks.

### Limitation
CDA's yearly Excel lags the weekly PDFs by about 2 weeks, so a live pipeline has to read the PDFs or accept an
extra 2-week delay.

# Sprint Day 1 (Nov 27): Risk/cost layer (src/risk.py)

### Decision: tier cut-offs (fixed before looking at the haze weeks)
Tiers are set from the 135 training weeks' actual URTI: **low** below the 50th percentile (2500), **medium**
2500–2779, **high** above the 80th percentile (2779). There is no official "high URTI week" threshold for
Singapore. Flu surveillance uses epidemic thresholds such as mean + 1–2 SD or the Moving Epidemic Method, but those
assume clear flu seasons, which Singapore's URTI doesn't have. The 80th percentile (about mean + 0.84 SD) is a
milder version: about 1 week in 5 counts as high, rare enough to act on, and common enough to evaluate. The test
year has 14 high weeks (more than the 10 expected, because URTI ran higher than in training). A 90th-percentile
cut-off would leave 7, where one week moves recall by 14 points.

### Decision: compare the forecast with the model's own scale
Comparing the ridge forecast with the fixed 2779 cut-off flags only 2 test weeks and catches 1 of 14, because ridge
under-forecasts by about 70 (Week 7). But it ranks weeks well: ROC AUC 0.93, against 0.76 for naive. So each week's
forecast tier uses that week's model: high if the forecast is above the 80th percentile of the model's own fitted
values on the weeks it was trained on, low if below their 50th. Those fitted values are shrunk the same way as the
forecast, so the bias cancels, and everything used is known on forecast Sunday. The actual (truth) tiers still use
the fixed URTI cut-offs.

**Caveat:** the fixed cut-off was tried on the test year first and replaced after its 1-of-14 result. The
replacement uses no test answers, but its choice was influenced by them, so the test-year scores below are slightly
optimistic. The haze holdout, whose tiers haven't been looked at, is the clean check.

### Result: high tier over the 52 test weeks
| Rule | Caught | False alarms | Recall | Precision | ROC AUC |
|---|---|---|---|---|---|
| Ridge with weather, own-scale cut-offs | **9 of 14** | **2** | 64% | 82% | 0.93 |
| Ridge with weather, fixed cut-off | 1 of 14 | 1 | 7% | 50% | 0.93 |
| Naive, fixed cut-off | 9 of 14 | 5 | 64% | 64% | 0.76 |

- Ridge catches as many high weeks as naive with fewer than half the false alarms.
- No actual high week was forecast as low, and no actual low week as high.
- The low tier is weak: only 4 of 11 actual low weeks were forecast low (7 came out medium).
- With 14 high weeks, one week moves recall by 7 points, so the percentages are rough.

### Decision: capacity and cost assumption
Extra visits = (forecast − typical week) × 7, where the typical week is the training median (2500 average daily
attendances) and quieter weeks count as 0. The cost is shown as a range using SingHealth Polyclinics' consultation
fee ([Charges & Payment](https://polyclinic.singhealth.com.sg/clinic-visit/charges-and-payment), checked
2026-11-27): **\$19.60** (Singapore citizen, subsidised) to **\$90.36** (non-resident, close to the unsubsidised cost).
It covers the consultation only, not medication, and assumes every extra URTI attendance is a polyclinic
consultation at that fee, so it is a rough lower bound, not claims data. Over the test year the forecasts imply
about 43,000 extra visits, \$0.84M to \$3.88M. Weekly figures are in `results/risk.csv`.

*Superseded on Sprint Day 5: one cost per visit (\$90.36), and the tier and cost figures are now from the final
model.*
# Sprint Day 2 (Nov 27): Haze case study (src/haze.py, src/calendar_features.py)

### Decision: school calendar extended to 31 Dec 2026
Added the year-end break (Sat 21 Nov – Thu 31 Dec; Term 4 ends Fri 20 Nov) and Deepavali's day off in lieu (Mon 9 Nov,
since 8 Nov is a Sunday) from MOE's 2026 calendar
([press release](https://www.moe.gov.sg/news/press-releases/20250730-school-terms-and-holidays-for-2026),
[calendar](https://www.moe.gov.sg/calendar)). Children's Day (2 Oct) stays out as primary-only. The 9 Nov holiday
matches the week 45 PDF's "4.5 working days". Earlier weeks are unchanged (walk-forward MAE still 117.8).

### Decision: week labels
Applied the Week 5 rule (weekly `max_psi` in `weekly_merged` above 100) to the 10 holdout weeks with URTI. All
weeks have 7 PSI days. 20–26 Sep (max 91.7) sits between two haze weeks; it was counted as part of **one haze
episode from 13 Sep to 31 Oct (7 weeks)**, so post-haze is 1–14 Nov and 15–21 Nov is normal.

MOH's Haze Subsidy Scheme ran from **12 Oct to 11 Nov 2026** (start:
[MOH, 11 Oct 2026](https://www.moh.gov.sg/newsroom/haze-subsidy-scheme-to-start-at-public-health-preparedness-clinics-and-polyclinics-from-12-october-2026/);
deactivated with effect from 12 Nov: [HealthHub](https://www.healthhub.sg/support-and-tools/costs-and-financing/haze-subsidy-scheme)).
It covers URTI and other haze-related conditions, once a doctor judges the condition haze-related. All citizens
could use it at polyclinics, paying at most \$10 instead of \$19.60. Children, the elderly and lower-income groups
could also use it at participating GP clinics, which the bulletin doesn't cover. So it changed the price of a
polyclinic URTI visit in the middle of the haze, and its effect on our target could go either way: cheaper
polyclinic visits could add attendances, and GP access could take some away. The haze weeks are therefore also
split into before the subsidy (13 Sep – 10 Oct, 4 weeks) and subsidy active (11–31 Oct, 3 weeks). This split was
added after the rule was fixed but **before any holdout forecast was looked at**; the combined 7-week result is
reported as planned. The scheme also covered both post-haze weeks (1–7 Nov, and 8–14 Nov until Wed 11 Nov); only
15–21 Nov comes after it.

### Result: the model under-forecast during the haze, about 2.5 times its usual amount
Forecasts are made as in Week 7: each week refit on the weeks published by that Sunday. Errors are actual −
forecast, so positive means under-forecast.

| Group | Weeks | Ridge MAE | Ridge mean error | Naive MAE | Naive mean error |
|---|---|---|---|---|---|
| Haze, before subsidy | 4 | 155 | +155 | 241 | +241 |
| Haze, subsidy active | 3 | 341 | +192 | 386 | +78 |
| **Haze, all** | **7** | **235** | **+171** | 303 | +171 |
| Post-haze | 2 | 125 | −125 | 217 | −217 |
| Normal | 1 | 131 | −131 | 25 | +25 |
| Test year (reference) | 52 | 118 | +68 | 141 | −2 |

![Haze case study](figures/haze_case_study.png)

- **Every haze week was under-forecast except the last.** The first six haze weeks' errors were larger than
  58–100% of test-year errors. The peak week (11–17 Oct, PSI 188) was under-forecast by 538, more than any week in
  the test year.
- **The rise matches MOH.** URTI went from 2295 (6–12 Sep) to 3260 (11–17 Oct), +42%. MOH reports haze-related
  polyclinic attendances rose about 25% over the same period
  ([MOH](https://www.moh.gov.sg/newsroom/increase-in-haze-related-attendances-at-polyclinics-and-emergency-departments-during-recent-haze-episode/)).
- **URTI moved with PSI.** Across the 10 holdout weeks, weekly max PSI correlates 0.75 with actual URTI and 0.81
  with the ridge error (the model has no PSI, so its error is the part weather and past URTI don't explain).
  With 10 weeks from one episode these are descriptive, not statistically reliable, and flu season overlaps.
  This differs from the Week 4 EDA, which found no PSI association because training PSI never exceeded 93.
- **Then the model over-forecast.** URTI fell from 18 Oct, but the model still had the high 2-week-old URTI lags,
  so 25 Oct – 21 Nov were over-forecast. MOH also reports numbers falling after the subsidy started. The fall
  happened while PSI dropped, the subsidy was running and flu season may have been passing, so it can't be put
  down to any one of these.
- **Tiers (clean check of the Day 1 rule):** 4 holdout weeks were actually high (4–31 Oct). The forecast caught
  2 of 4 (18–24 and 25–31 Oct), with 3 false alarms (1–21 Nov). The 2-week URTI delay makes the tier lag the wave
  on both sides, so it's weaker than the test year's 9 of 14 with 2 false alarms.

**What this means for a planner (added Sprint Day 6):** when weekly max PSI is above 100, treat the forecast as a
floor, not an estimate. The model has no PSI input, so it can't see haze-driven visits. With the final model it
under-forecast in 6 of the 7 haze weeks, by about 3× its usual amount, with the worst miss (524) in the peak-PSI
week. This applies to all haze weeks, not only the peak.

### Limitations
- **Influenza season overlaps the haze.** MOH notes it's hard to separate haze-related respiratory illness from
  other causes, especially during flu season. The bulletin has no influenza series, so the extra URTI can't be
  attributed to haze alone. The result shows URTI was unexpectedly high during the haze, not that haze caused it.
- **Subsidy (12 Oct – 11 Nov):** polyclinic URTI in the later haze and post-haze weeks reflects a price change as
  well as illness, in an unknown direction (cheaper polyclinic visits vs some patients moving to subsidised GPs),
  and only for visits a doctor judged haze-related. During the scheme, eligible citizens paid at most \$10, not the
  \$19.60 used as the low end of the Day 1 cost range, with the government covering the difference. GP visits
  aren't in the bulletin, so the total burden isn't measured.
- **Small sample:** 7 haze weeks from one episode, so the results are descriptive with no significance test.
  The episode also overlaps the end of Term 4 and the run-up to the Dec–Jan seasonal rise.
- MOH doesn't track healthcare costs attributable to haze, which supports treating the Day 1 cost as a rough
  assumption rather than a measured figure.

# Sprint Day 3 (Nov 28): Live forecast and dashboard (src/forecast.py, app.py)

### Decision: weekly weather built for every week, not just URTI weeks
`load_weekly()` used to build weekly weather only for weeks that already had a URTI row. A live forecast needs
last week's weather before that week's URTI is published, so weather is now built for every complete Sun–Sat
week from the daily tables and URTI is joined onto it. Training rows are unchanged because `build_features` still
drops weeks without URTI: `results.csv` and `haze.csv` were rerun and are byte-identical.

### Decision: which week is "the latest forecast"
`forecast.py` forecasts the latest week whose features are all available: URTI lags 2–3 published and the
previous week's weather complete. It trains on weeks published by that Sunday, like the walk-forward. With weather
to 25 Nov and URTI to 21 Nov, that is **22–28 Nov 2026: 2739, medium tier** (high cut-off 2769), trained on 198
weeks with URTI to 8–14 Nov. Weekly routine: backfill weather to Saturday, add any new bulletin, rerun
`forecast.py`.

### Decision: the dashboard reads small CSVs only
The database is git-ignored (574 MB), so `app.py` reads `results/` only: `urti_history.csv` and
`latest_forecast.csv` (written by `forecast.py`), plus `results.csv`, `risk.csv` and `haze.csv`. The history chart
is interactive (Altair, hover for each week's actual and forecasts); the haze chart reuses its PNG.

### Decision: show a likely range, not just a point
The headline and chart show "most likely between" the forecast + the 10th and 90th percentiles of the test-year
walk-forward errors (−95 to +235), i.e. the range the actual fell in for 80% of test weeks. It's skewed upwards
because the model under-forecasts on average. The naive benchmark is hidden by default, behind a checkbox.

# Summary (Nov 28): why the haze case study, what the dashboard shows, the weekly routine

*Figures below are from before the Sprint Day 5 model change. With the final model: haze under-forecast 161 a day
vs 56 normally (about 3×), worst miss 524, error correlation with PSI 0.74, haze-week tiers 2 of 4 caught with 2
false alarms; the dashboard shows MAE 113 (20% better than naive) and a single cost.*

### Why the haze case study was done
It was not just to measure a correlation. It had three jobs:
1. **Stress-test the model on an event it had never seen.** Training (2023–2025) had no haze. During the 7 haze
   weeks the model under-forecast by 171 a day on average, against 68 normally, with its worst miss in the
   peak-PSI week. Lesson for a planner: during haze, expect more URTI than the forecast says.
2. **Find out whether PSI matters at unhealthy levels.** Week 4 found no PSI link only because PSI never went above
   93, so PSI was left out and the haze held out to test this later. Main evidence: the model's errors were
   unusually large and positive in haze weeks compared with normal weeks. Supporting evidence: URTI correlated 0.75
   with PSI and the model's error 0.81, and MOH reported a ~25% rise. A link, not proof of cause (flu season, the
   subsidy, one episode).
3. **Test the Day 1 tier rule on unseen weeks.** It caught 2 of 4 high weeks with 3 false alarms, weaker than in
   the test year, because the 2-week URTI delay makes it lag fast waves.

**What it leads to (future work):** add a haze flag, or PSI above 100 as a feature, so the forecast and tier go
up during haze. This couldn't be justified before the case study.

### What the dashboard shows (app.py)
- **Headline:** the forecast for the current week (Sun–Sat), in plain words with a likely range, e.g. "Expect a
  medium week: about 2,739 a day, most likely 2,644–2,975", plus the risk tier, extra visits vs a typical week
  and the cost range.
- **Model box:** ridge with weather, off by 118 a day on average (4.3%), 17% better than repeating the latest
  published week; worse than that without weather.
- **History chart:** actual URTI and the walk-forward forecasts with their likely range. Forecasts start in Sep
  2025 because 2023 – Aug 2025 was training; every forecast shown was made with only the data published by its
  Sunday. The naive benchmark is behind a checkbox. Forecasts trail turning points because the latest URTI is 2 weeks old.
- **Weather and URTI:** wetter, more humid, cooler weeks are followed 1–2 weeks later by more URTI; it adds real
  forecasting value but is modest, and it's an association, not cause.
- **Tier performance:** ridge caught 9 of 14 high weeks with 2 false alarms (naive: 9 of 14, 5).
- **Haze case study:** the chart and its summary.
- **Assumptions and limitations:** publication delay, attendances vs infections, cost source, PDF weeks.

### Weekly routine (every Sunday)
The forecast is for the week starting that Sunday. It uses weather from the last 2 weeks (real-time, up to
Saturday) and URTI from 2–3 weeks back (the latest CDA has published), and gives the number about 12 days before
CDA publishes the actual.
1. `python src/extract_environment.py`: fetches the last 2 weeks up to yesterday (Saturday) and rebuilds the daily
   tables; days already loaded are skipped. Add `--metrics weather` to skip PSI, which is only needed to watch
   for haze, not for the forecast.
2. If a new CDA bulletin is out, add it (yearly Excel, or the PDF weeks in notebook 01) and rerun notebook 01.
3. `python src/forecast.py`
4. Refresh the dashboard. It reloads the CSVs automatically when they change.

# Sprint Day 4 (Nov 28): README, review and cleanup

### Decision: README written for a health-tech reader
Rewritten to lead with the problem (polyclinics see a week's URTI load about 12 days after it ends) and the user
(capacity planners), then the findings, then the method. It uses the field's terms: nowcasting (estimating the
current week before the official figure is published), early warning, and evaluation under real reporting delays.
It adds how a planner would act on each tier, and a note that only aggregated public data is used.

### Decision: command-line options for the weekly backfill
`extract_environment.py` used to need its dates edited and its metric lines uncommented each run, which is
error-prone for a weekly routine. It now takes `--start`, `--end` and `--metrics`, and by default fetches the
last 2 weeks up to yesterday. It refuses an `--end` of today or later: the backfill skips any day that already
has rows, so a half-finished day would be stored incomplete and never refetched.

### Decision: a leakage test
`tests/test_no_leakage.py` checks with synthetic data that URTI features are at least 2 weeks old, that
training never includes weeks unpublished on forecast day, and that the live forecast week needs published URTI
and complete weather. Leakage is the failure mode that would make every result in this log look better than it
is, so it's the one worth a test.

### Cleanup
Marked superseded entries above, added a front section with final results and motivation, fixed stale docstrings,
and added `.DS_Store` to `.gitignore`.

# Sprint Day 5 (Nov 29): audit, 2027 calendar, bias experiment, model change, single cost

### Audit findings acted on
A gap audit of the repo and every decision found: (1) the school calendar ended on 31 Dec 2026, so the forecast
for the week of 27 Dec would have stopped with missing features; (2) the forecast leans low (mean error +68,
under in 67% of test weeks), and the cost inherited that; (3) the README headline ("weather improves the
forecast") claimed more than the evidence (t ≈ 1.2 vs naive with autocorrelation-robust errors; the whole gain
came in the second half of the test year); (4) the likely range was only checked on the year it was built from;
(5) wording: a "per week" that should be "per day", and tier vs typical-week scales not explained. Data checks:
about 8 days since 2023 have under 80% of the usual weather readings (e.g. 5–7 Nov 2024), so those weeks'
rainfall totals are slightly low; not material, noted in Limitations.

### Decision: 2027 MOE calendar
Added from MOE's School Calendar 2027 (primary/secondary). Year-end 2026 break now runs to 3 Jan 2027 (school
reopens Mon 4 Jan; P2–6 start Tue 5 Jan, treated as reopening on the 4th as in 2026). Weekday days off in lieu
included (9 Feb, 3 May); weekend holidays and holidays inside vacations change nothing; Children's Day is
primary-only and left out, as in earlier years. `CALENDAR_END` is now 31 Dec 2027. Past weeks are unchanged.

### Why the model runs low
- Ridge doesn't penalise the intercept, so on training weeks the average error is exactly 0. The penalty
  doesn't create bias on average.
- It compresses forecasts: fitted values vary about half as much as actual URTI (SD 160 vs 308, alpha 137 on the
  first training set). So it over-forecasts quiet weeks and under-forecasts busy ones (mean error −69 / +59 /
  +204 in low / medium / high actual weeks).
- Level shift: the test year averaged 2,677 against 2,537 in training, and the intercept is anchored to training.
- The 2-week delay: the error correlates 0.63 with how much URTI moved in the 2 unpublished weeks.

### Experiment: bias correction (src/bias_variants.py, results/bias_variants.csv)
Two variants against the first version (V0, ridge predicting URTI), same walk-forward, data known on each Sunday
only. **Rule fixed before running:** adopt a variant only if, on the 52 test weeks, its MAE is below V0's, its
mean error is closer to 0, and its high tier catches at least as many high weeks without more false alarms.

| | MAE | Mean error | High tier caught / false alarms |
|---|---|---|---|
| V0, predicts URTI | 117.8 | +68 | 9 / 2 |
| V1, V0 + mean of its last 8 published errors | 141.4 | +10 | 9 / 2 |
| V2, predicts the change from the latest published week | **113.2** | +56 | 9 / 2 |

V1 fails: it nearly removes the bias but chasing recent errors adds variance (bias-variance trade-off). V2
passes all three parts, so it's adopted. Its gain over V0 is small and within noise (better in 31 of 52 weeks,
t ≈ 0.8), but it beats naive more clearly than V0 did (30 of 52 weeks, t ≈ 1.7 vs 26, t ≈ 1.3), its errors are
steadier across the year (MAE 117 / 109 in each half vs 129 / 107), and it does no worse on the 11 weeks after
the test year. Without weather, the same change model scored 142.3, no better than naive, so the weather
finding still holds. ROC AUC of the high tier fell from 0.93 to 0.88 (not part of the rule). The remaining low
lean (+56) is the 2-week delay, which no correction can recover.

**Caveat:** both variants exist because the first version was seen to run low on the test year, so V2's edge is
partly test-informed. The clean check is the live weeks from here on.

### Decision: ridge predicting the change is the final model
`evaluate.py` now runs four ridge models (level or change, each with and without weather); the Week 7 rule picks
the change model with weather. `risk.py`, `haze.py`, `forecast.py` and the dashboard use it (`FINAL_MODEL =
"ridge_change"`). Updated results: MAE 113.2 (4.1%); high tier 9 of 14, 2 false alarms, AUC 0.88; haze weeks
under-forecast 161 a day vs 56 normally (about 3×), worst miss 524 in the peak-PSI week, error correlation with
PSI 0.74, haze-week tiers 2 of 4 caught with 2 false alarms (3 before); on the 10 weeks after the test year MAE
203 vs naive 258. The likely range (middle 80% of test-year errors) held for 5 of those 10 weeks. Live forecast
for 22–28 Nov: 2,731 (medium), likely 2,631–2,973.

### Decision: one cost per visit, \$90.36
Reverses Day 1's range. \$19.60 and \$90.36 answered different questions (what a citizen pays vs what the visit
costs the system), so showing them as a range read like uncertainty. For capacity planning the system cost is
the right measure, since the subsidy is still paid by someone; the non-resident fee is used as the full cost,
consultation only, so still a lower bound. The dashboard tooltip says a subsidised citizen pays \$19.60 of it.
Over the test year: about 48,700 extra visits, \$4.40M.

### Wording
README headline softened to "weather helps, modestly" with the 10-unseen-weeks result; the low lean, the likely
range's 5 of 10, and the weather-data gaps added to Limitations; the dashboard's haze text now says "a day", and
the tier tooltip explains the two scales. A leakage test for the change model was added (5 tests pass).

# Sprint Day 6 (Dec 5): the bar, robustness checks, live-weeks rule (src/robustness.py)

### What the bar was
The bar was the Week 7 rule, fixed before any walk-forward results: beat naive on walk-forward MAE, otherwise
report naive as the result. It answers two questions: is the model useful (113.2 vs naive 141.5, passed), and does
weather add the value (113.2 vs 142.3 for the same model without weather, passed). The Day 5 rule added a stricter
bar for any changed model (lower MAE, less bias, tier no worse). What the bar did **not** include: a minimum size
of improvement, a significance requirement, or a target for the tiers (they are judged against naive). It is the
bar that matters to a planner, "better than the simple alternative under real reporting delays", but a low one,
which is why the result is described as suggestive.

### Robustness check 1: would a standard ML model clearly beat ridge?
Random forest and gradient boosting, under the same walk-forward as `evaluate.py` (refit every week on data
published by that Sunday; a small hyperparameter grid chosen each time by the same time-ordered CV, scored by MAE),
each predicting the level and the change. **Fixed before running:** this is a check, not a new selection round.
Adding candidates after the test year has been seen would be choosing on the test set, so a tree model that did
better would be reported and left as future work, not swapped in.

| Model | MAE | RMSE | Mean error | PR AUC (high weeks) |
|---|---|---|---|---|
| **Ridge, change (final)** | **113.2** | 149.0 | +56 | 0.72 |
| Gradient boosting, level | 115.4 | 144.5 | +38 | 0.71 |
| Ridge, level (first version) | 117.8 | 150.1 | +68 | 0.75 |
| Gradient boosting, change | 118.5 | 149.8 | +37 | 0.71 |
| Random forest, level | 121.7 | 151.4 | +49 | 0.74 |
| Random forest, change | 126.9 | 158.6 | +41 | 0.67 |
| Naive | 141.5 | 187.9 | −2 | 0.53 |

- **No model clearly beats ridge.** All six sit within 113–127, differences well inside the noise seen elsewhere
  in this log. With 135 training weeks, the extra flexibility of trees doesn't pay off, as expected.
- **Every model beats naive comfortably,** so "a model using these features beats the latest published week"
  doesn't depend on choosing ridge.
- **Gradient boosting (level) is worth noting:** slightly worse MAE but lower RMSE and less bias (+38 vs +56).
  Averaging it with ridge is a possible future experiment, to be judged on live weeks, not the test year.

### Robustness check 2: could the high tier's edge over naive be luck?
The 14 high test weeks are really 3 waves (1 week in Sep 2025, 9 weeks Dec 2025 – Feb 2026, 4 weeks in May 2026),
so the evidence is thinner than "52 weeks" suggests. Weeks are correlated, which shrinks the effective sample;
it doesn't make the features uninformative.
- **Where the rules differ is a pattern, not noise.** Both miss the starts of waves (28 Dec, 3 and 10 May),
  because the latest published URTI is 2 weeks old. Naive's 3 extra false alarms all come just after a wave ends
  (8 Mar, 31 May, 7 Jun), when it is still repeating a busy week; the final model, which predicts the change with
  season and school terms, expected the fall.
- **Moving-block bootstrap** (10,000 resamples of the 52 weeks in 4-week blocks, so neighbouring weeks stay
  together): the final model keeps fewer false alarms than naive in **93%** of resamples and a higher PR AUC in
  **91%** (PR AUC difference, 90% interval −0.03 to +0.40).
- **Reading:** probably real, not proof; in about 1 resample in 10 a different mix of weeks erases the edge.
- **Other tier metrics for reference:** high-vs-not accuracy 87% (naive 81%; never flagging scores 73%, so
  accuracy is misleading here), PR AUC 0.72 (naive 0.53, random 0.27), three-tier accuracy 63%.

### Decision: a bar for the live weeks (fixed before any live result)
The live weeks are the clean test, since nothing can be tuned on them. **Rule:** the model stays in use if its
MAE over the live weeks stays below naive's, reviewed after 13 live weeks (one quarter). If it doesn't, naive
becomes the published forecast and the model is reported as not having held up. Live weeks are those forecast by
`forecast.py` from 29 Nov 2026 onwards, scored once CDA publishes each week's actual.
`forecast.py` records each one in `results/forecast_log.csv` with the naive forecast, and fills in the actual
and both errors as CDA publishes them; it prints the live MAE so far. The first logged week is 29 Nov – 5 Dec
(forecast 2,712, naive 2,749).

### Deployment (Dec 6)
The dashboard is live on Streamlit Community Cloud at [sg-urti-forecast.streamlit.app](https://sg-urti-forecast.streamlit.app). It needs no secrets:
it reads only the small CSVs in `results/`, which are tracked, while `data/` (the database and raw bulletins) stays
git-ignored and local. `requirements.txt` was trimmed from a full `pip freeze` (80 packages, including Mac-only
ones) to the 9 packages the project imports, and checked in a fresh environment before deploying. Updates are
not automatic: after each Sunday's run, pushing the updated CSVs makes the app reload. Automating the weekly run
stays in Future work.

# Sprint Day 7 (Dec 6): dashboard redesigned for planners (app.py, .streamlit/config.toml, src/forecast.py)

### Decision: the dashboard is written for polyclinic and hospital operations planners
The first version was dense and used data-science terms (MAE, walk-forward, naive benchmark, ROC AUC). It now leads
with what a planner needs, and moves the method into collapsed sections:
- **This week:** a tier with an icon and word (never colour alone), the expected patients a day and likely range,
  and a "What to do" box per tier (from the README's planner table). It advises planning towards the top of the
  range, because the forecast runs a little low in most weeks.
- **How far can you trust it?** Four lines: usually within about 4%; leans low (too low in about 2 of 3 weeks);
  the range held in 8 of 10 test weeks and 5 of 10 since; slow to spot the start of a surge (2-week delay).
- **History chart:** the last 12 months by default, one-line caption.
- **During haze:** rewritten as advice. The forecast can't see haze, was too low in 6 of 7 haze weeks by about 160
  a day (about 3× its usual shortfall), so treat it as a minimum while PSI is above 100. Caveats (flu season, the
  subsidy) kept in a caption.
- **Collapsed:** busy-week warnings in plain words, how it works, assumptions and limitations.
All numbers in the text are computed from the results files, so they update with the data.

### Decision: automatic haze alert
`forecast.py` now saves the highest daily PSI in the week before the forecast week (the haze rule's measure), the
number of days with PSI, and `haze_alert` (above 100). The dashboard shows a warning at the top when it's set.
Checked against the haze episode: the week of 11–17 Oct gives 188.3, matching the case study. The alert path was
tested with a temporary copy of the data.

### Decision: theme
`.streamlit/config.toml` sets Inter (Google Fonts, falling back to the default sans-serif) with calmer heading
sizes, for readability.

### Revision: layout built on dashboard design principles (same day)
The first redesign was still too dense, with small type and little visual hierarchy. Revised using common
dashboard guidance (5-second test, important numbers big and at the top, one job per colour, details on demand):
- **Above the fold, only what a planner acts on:** a hero card (tier word and icon, a very large expected-patients
  number, "plan for up to" the top of the range, and the action), three cards with context (+/− vs a typical
  week, extra patients, extra cost), and one reading note (runs a little low; can miss a surge's first week;
  treat as a minimum during haze).
- **Details in tabs:** History, Haze case study, How reliable is it?, Method.
- **Type:** base text 18px, a larger title, the forecast number about 4× body size; secondary text grey.
- **Colour:** tier colours only on the hero card and always with the word; teal for the forecast everywhere;
  red only for the haze alert.
- **Removed:** heading link icons (Streamlit adds them to every heading) and the developer menu for viewers.

### Revision: redundancy removed, FAQ instead of reliability and method tabs (same day)
A reader-first pass found repeated or competing information:
- **Main card:** "plan for up to 2,878" and "likely range 2,535 – 2,878" repeated the same number; now one line,
  "Likely 2,535 – 2,878 · plan for the top end".
- **Cards:** "+136 a day vs typical" and "952 extra patients this week" were the same fact (136 × 7), so they are
  merged, leaving two cards (extra patients, extra cost). Each also shows the figure at the top of the range,
  labelled with the daily number it comes from ("up to 2,647 if demand reaches 2,878 a day"), so it matches the
  advice to plan for the top end and isn't confused with patients a day.
- **Reading note:** cut to what isn't said elsewhere above the fold (the surge blind spot and the haze rule).
- **"How reliable is it?" and "Method" tabs** overlapped each other and the note; replaced by a **Common
  questions** section of 10 click-to-open questions. The busy-weeks table became one sentence (9 of 14 caught,
  2 false alarms, against 9 with 5 for repeating the latest week); its precision column repeated the false alarms.
- **No search box:** 10 one-line questions scan faster than a search control, and the browser's find works.
- **README:** the busy-week cut-off is shown as 2,780 (exact value 2,779.5), matching the dashboard.
