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

# Week 5 (Oct 12 – Oct 18): Feature engineering (src/features.py, src/calendar_features.py)

### Decision: feature set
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
uncovered weeks are dropped instead of being quietly treated as term time. **The 2026 Oct–Dec dates (Deepavali,
year-end break) must be added before the haze case study.**

### Decision: seasonal terms from day of year
`season_sin` and `season_cos` use the mid-week day of year divided by 365.25, rather than the ISO week number,
which jumps between years with 52 and 53 weeks. Late December and early January come out as neighbours.

### Decision: train/test split (fixed before any modelling)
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
2026-11-27): **$19.60** (Singapore citizen, subsidised) to **$90.36** (non-resident, close to the unsubsidised cost).
It covers the consultation only, not medication, and assumes every extra URTI attendance is a polyclinic
consultation at that fee, so it is a rough lower bound, not claims data. Over the test year the forecasts imply
about 43,000 extra visits, $0.84M to $3.88M. Weekly figures are in `results/risk.csv`.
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
could use it at polyclinics, paying at most $10 instead of $19.60. Children, the elderly and lower-income groups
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

### Limitations
- **Influenza season overlaps the haze.** MOH notes it's hard to separate haze-related respiratory illness from
  other causes, especially during flu season. The bulletin has no influenza series, so the extra URTI can't be
  attributed to haze alone. The result shows URTI was unexpectedly high during the haze, not that haze caused it.
- **Subsidy (12 Oct – 11 Nov):** polyclinic URTI in the later haze and post-haze weeks reflects a price change as
  well as illness, in an unknown direction (cheaper polyclinic visits vs some patients moving to subsidised GPs),
  and only for visits a doctor judged haze-related. During the scheme, eligible citizens paid at most $10, not the
  $19.60 used as the low end of the Day 1 cost range, with the government covering the difference. GP visits
  aren't in the bulletin, so the total burden isn't measured.
- **Small sample:** 7 haze weeks from one episode, so the results are descriptive with no significance test.
  The episode also overlaps the end of Term 4 and the run-up to the Dec–Jan seasonal rise.
- MOH doesn't track healthcare costs attributable to haze, which supports treating the Day 1 cost as a rough
  assumption rather than a measured figure.
