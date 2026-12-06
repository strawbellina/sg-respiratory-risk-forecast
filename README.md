# Nowcasting Singapore's Polyclinic URTI Demand from Weather

Singapore's polyclinics learn how many patients came in with acute upper respiratory tract infections (URTI) each week only when the national bulletin is published, about 12 days after the week starts. This project estimates that number **at the start of the week** from real-time weather, turns it into a low/medium/high risk tier with an extra-visits and cost estimate for capacity planning, and tests where the forecast breaks: the Sep–Oct 2026 haze.

**Status:** ✅ Complete (Aug – Dec 2026). Live forecast updated weekly.

**▶ Live dashboard: [sg-urti-forecast.streamlit.app](https://sg-urti-forecast.streamlit.app)** (if it has been idle, click "wake up" and allow about 30 seconds)

![Dashboard](docs/figures/dashboard.png)

## Key findings

- **Weather helps, modestly.** Tested week by week over a full year (52 weeks), the model was off by **113 attendances a day on average (about 4% of typical volume)**, **20% better** than repeating the latest published week (141). Without weather the same model was no better than that (142). It also stayed ahead on the 10 later weeks it had never seen, a period that included the haze (203 vs 258). Suggestive rather than conclusive: one test year, and the gain isn't statistically clear-cut.
- **The risk tier is usable.** The high-risk tier caught **9 of 14** busy weeks with **2 false alarms** (naive: 9 of 14 with 5).
- **Haze is a blind spot worth flagging.** PSI wasn't a model input because 2023–2025 had no haze. During the Sep–Oct 2026 haze the model under-forecast by **about 3 times its usual amount**, URTI rose with PSI (correlation 0.75) and so did the model's error (0.74), consistent with MOH's reported ~25% rise in haze-related polyclinic attendances. One episode, overlapping flu season, so this is evidence of a link, not proof of cause.

## How a planner would use this

The dashboard gives each Sunday's forecast in plain words, e.g. *"Expect a medium week: about 2,712 URTI attendances a day, most likely between 2,612 and 2,954."* An illustration of how the tier could be acted on:

| Tier | What it means | Possible response |
|---|---|---|
| **High** | above the busiest 20% of normal weeks: about 280 or more attendances a day above a typical week (about 1,950 or more extra visits that week) | add clinic sessions or staff, extend hours, check medication stock |
| **Medium** | busier than a typical week | monitor; plan for moderate extra load |
| **Low** | a typical or quiet week | usual staffing |
| **Haze (PSI above 100)** | the forecast is likely too low (it under-forecast by about 3× its usual amount in 2026) | treat the forecast as a floor, not an estimate |

## Why this project

Weather and air quality are known contributing risk factors for respiratory illness, but the relationship in tropical climates like Singapore's is weaker and less studied than in temperate countries with distinct flu seasons. This project asks whether that signal is strong enough to be **useful for primary-care capacity planning**, and builds the full path from public data to a weekly forecast someone could act on. (The same forecast could inform health insurers' risk planning, but capacity is the main use.)

- **Why URTI:** it's by far the highest-volume condition in the national bulletin, about 2,600 polyclinic attendances a day in 2025, nearly 6× the next. It drives much of the seasonal load on primary care.
- **Why weekly:** the bulletin is the only consistent, public, multi-year series of respiratory attendances in Singapore, and a week is the horizon for planning rosters and clinic sessions.
- **Why weather:** it's public, real-time and itself forecastable, so a signal from it is usable before the week starts.

This isn't a claim that weather *causes* illness. It's a model of one contributing, forecastable risk factor among several, as discussed in [Limitations](#limitations).

## How it works

```mermaid
flowchart LR
    A[data.gov.sg API<br/>rainfall, temperature,<br/>humidity, PSI] --> C[(SQLite)]
    B[CDA weekly bulletins<br/>URTI attendances] --> C
    C --> D[Weekly features<br/>URTI + weather lags,<br/>season, school holidays]
    D --> E[Ridge regression<br/>predicts the weekly change,<br/>refit every week]
    E --> F[results/*.csv<br/>forecasts, tiers, cost]
    F --> G[Streamlit dashboard]
```

| Step | File | What it does |
|---|---|---|
| Extract weather | `src/extract_environment.py` | Pulls daily readings from data.gov.sg (resume-safe backfill) into SQLite |
| Clean URTI | `notebooks/01-URTI-data-cleaning.ipynb` | Parses CDA's yearly bulletins (plus newer weekly PDFs) into `urti_cases` |
| Merge & explore | `src/merge_weekly.py`, `notebooks/02-eda-weekly-data.ipynb` | Weekly table and EDA |
| Features | `src/features.py`, `src/calendar_features.py` | Lags, seasonal terms, MOE school closures |
| Model & evaluation | `src/baseline.py`, `src/evaluate.py` | Ridge vs naive, walk-forward over the test year |
| Risk & cost | `src/risk.py` | Low/medium/high tiers, high-tier precision/recall, extra visits and cost |
| Haze case study | `src/haze.py` | Forecast errors in haze vs normal weeks |
| Live forecast | `src/forecast.py` | Forecasts the current week; writes the CSVs the dashboard reads |
| Dashboard | `app.py` | Streamlit + Altair |

## Forecasting setup

**Built to work live (a nowcast).** CDA publishes each week's bulletin about 5 days after the week ends, so on a Sunday the latest URTI available is from 2 weeks ago. Weather from data.gov.sg is real-time. Every forecast in this project, including the historical tests, uses only what would have been published by that Sunday. For example, the forecast made on **Sun 29 Nov** for **29 Nov – 5 Dec** uses:

| Input | Weeks | Why |
|---|---|---|
| URTI | 15–21 Nov, 8–14 Nov | latest published (2–3 weeks back) |
| Weather | 22–28 Nov, 15–21 Nov | real-time (1–2 weeks back) |

That gives the number about 12 days before CDA publishes the actual. All results below were evaluated under these real reporting delays, and a [leakage test](tests/test_no_leakage.py) checks that no unpublished URTI ever reaches the model.

**Features:** URTI lags 2–3; total rainfall, average temperature and humidity at lags 1–2; seasonal terms (sin/cos of day of year); school-closed weekdays from MOE calendars. PSI is excluded (no haze in the training period).

**Model:** ridge regression (scikit-learn, `StandardScaler` + `Ridge`), penalty chosen by time-ordered cross-validation. Ridge was chosen over tree-based models because the dataset is small (135 training weeks), the EDA relationships were monotonic, the coefficients directly show whether weather adds signal, and trees can't extrapolate beyond the training range. The model predicts the **change** from the latest published week rather than the level: ridge's penalty shrinks forecasts towards a reference point, and this makes that point the latest published week instead of the training average, which had made the first version run low in busy weeks.

**Testing:** train on Jan 2023 – Aug 2025, test on Sep 2025 – Aug 2026 by walk-forward: each test week is forecast by a model refit on every week published by that Sunday. The split, the model-selection rule, the tier cut-offs and the haze-week rule were all written down before seeing the results they decide. The change model was added later, after the first version was seen to run low; it was adopted under a rule fixed before it was run, but it's partly informed by the test year ([decisions.md](docs/decisions.md), Sprint Day 5).

## Results

**Walk-forward, 52 test weeks** (average daily attendances):

| Model | MAE | RMSE |
|---|---|---|
| Naive (latest published week) | 141.5 | 187.9 |
| Ridge level, no weather | 147.5 | 177.8 |
| Ridge level, with weather (first version) | 117.8 | 150.1 |
| Ridge change, no weather | 142.3 | 173.7 |
| **Ridge change, with weather (final)** | **113.2** | **149.0** |

Weather coefficients match the EDA: wetter, more humid and cooler weeks are followed 1–2 weeks later by more URTI. Both model forms do no better than naive without weather. The gain over naive is suggestive rather than statistically conclusive (better in 30 of 52 weeks; rough t ≈ 1.7), and the change model's gain over the first version is within noise (better in 31 of 52 weeks). It comes from avoiding big misses at turning points. The final model still runs low (mean error +56 a day, down from +68), mostly because URTI keeps moving in the 2 weeks not yet published.

**Robustness: would a standard ML model do better?** Random forest and gradient boosting, under the same walk-forward and tuning, each predicting the level and the change, scored 115–127. None clearly beats ridge (113), and every model beats naive (141), so the result doesn't depend on choosing ridge. With 135 training weeks, the extra flexibility of trees doesn't pay off ([decisions.md](docs/decisions.md), Sprint Day 6).

**Risk tiers.** Low below 2,500, medium 2,500–2,780, high above 2,780 (the 50th and 80th percentiles of training weeks). Because ridge's forecasts are shrunk (they vary less than actual URTI), each forecast is compared with the same percentiles of the model's own fitted values, which uses only data known on forecast day.

| High tier (14 high weeks) | Caught | False alarms | ROC AUC |
|---|---|---|---|
| **Final model** | **9 of 14** | **2** | **0.88** |
| Naive | 9 of 14 | 5 | 0.76 |

**Could it be luck?** The 14 high weeks are really 3 waves, so the evidence is thinner than it looks. Both rules miss the start of waves (the latest URTI is 2 weeks old); naive's extra false alarms all come just after a wave ends, when it is still repeating a busy week. In a block bootstrap of the test weeks, the model keeps fewer false alarms than naive in 93% of resamples: probably real, not proof.

**Capacity and cost.** Extra visits = (forecast − typical week of 2,500) × 7 days, costed at \$90.36 per polyclinic consultation: the full (unsubsidised) cost, taken as the non-resident fee. A subsidised citizen pays \$19.60 of it; the rest is subsidy (see [Limitations](#limitations)).

## Haze case study (Sep–Oct 2026)

![Haze case study](docs/figures/haze_case_study.png)

The 2026 transboundary haze was held out from the start to answer three questions:

1. **How does the model cope with an event it has never seen?** It under-forecast in 6 of the 7 haze weeks, by 161 a day on average against 56 normally. The worst miss (524) was the peak-PSI week (PSI 188), larger than any test-year error.
2. **Does PSI matter at unhealthy levels?** In 2023–2025 PSI never exceeded 93 and showed no link. During the haze, URTI moved with PSI (correlation 0.75) and so did the model's error (0.74). URTI rose 42% from early September to mid-October; MOH reported a ~25% rise in all haze-related polyclinic attendances.
3. **Does the tier rule hold on unseen weeks?** It caught 2 of 4 high weeks with 2 false alarms: weaker, because the 2-week URTI delay makes it lag fast waves.

**Caveats:** influenza season overlapped the haze and the bulletin has no flu series; MOH's Haze Subsidy Scheme (12 Oct – 11 Nov) cut polyclinic fees for haze-related conditions mid-episode; and this is a single 10-week episode, so the results are descriptive. Haze week = weekly max of daily PSI above 100 (NEA's "Unhealthy" band), defined before the haze data was seen.

**Why PSI isn't added as a feature yet.** A haze flag (PSI above 100) is the natural next step, but it was deliberately left out for now:
- **Too little to learn from:** one episode of 7 haze weeks, overlapping a large flu wave (91% of positive flu samples in October were H1N1) and MOH's fee subsidy, so the model couldn't separate haze from flu or the subsidy.
- **It would remove the only test:** the 2026 haze is the one unseen haze period. Training on it would leave nothing to check the flag against, and it would look perfect on the weeks it was fitted to.
- **It changes nothing in normal weeks:** the flag is 0 almost all the time, so it only matters in the next haze, where its effect is least certain.

Instead, the dashboard shows an automatic **haze alert** when last week's PSI went above 100 and tells planners to treat the forecast as a minimum. When another haze episode happens, the flag can be trained on 2026 and tested on the new one.

## Dashboard

Live at **[sg-urti-forecast.streamlit.app](https://sg-urti-forecast.streamlit.app)** (Streamlit Community Cloud), refreshed when the weekly CSVs are pushed. `app.py` shows the current week's forecast in plain words with a likely range (where the actual fell for 80% of test weeks; it held for 5 of the 10 weeks since, which included the haze), the risk tier, extra visits and cost; the URTI history with every walk-forward forecast and its range (naive benchmark optional); the weather–URTI relationship; tier performance; and the haze case study. It reads only the small CSVs in `results/`, so it runs without the database.

## Setup and run

```bash
git clone https://github.com/strawbellina/sg-respiratory-risk-forecast.git
cd sg-respiratory-risk-forecast
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

**Just the dashboard** (uses the committed CSVs):

```bash
streamlit run app.py
```

**Full pipeline.** `data/` (the SQLite database and bulletin files) isn't in the repo, since the database is ~570 MB. To rebuild it:

1. Optional: create a `.env` with `DATA_GOV_SG_API_KEY=...` for a higher API rate limit (works without one, more slowly).
2. Download CDA's yearly Weekly Infectious Disease Bulletin Excel files (2023–2026) into `data/`.
3. Run, from the repo root:

```bash
python src/extract_environment.py --start 2023-01-01   # weather/PSI backfill to yesterday (resume-safe; takes hours)
# run notebooks/01-URTI-data-cleaning.ipynb    -> urti_cases
python src/merge_weekly.py
python src/features.py
python src/evaluate.py              # walk-forward results + residual plot
python src/risk.py                  # tiers and cost
python src/haze.py                  # haze case study
python src/bias_variants.py         # optional: the bias-correction experiment (Sprint Day 5)
python src/robustness.py            # optional: tree models vs ridge, and the tier luck check (Sprint Day 6)
python src/forecast.py              # latest forecast for the dashboard
python tests/test_no_leakage.py     # leakage checks (no database needed)
streamlit run app.py
```

**Weekly update (every Sunday):**

```bash
python src/extract_environment.py   # last 2 weeks up to yesterday; already-loaded days are skipped
# if a new CDA bulletin is out: add it to data/ and rerun notebook 01
python src/forecast.py
```

The dashboard reloads the CSVs automatically. Each run also adds the week's forecast and the naive forecast to `results/forecast_log.csv` and fills in actuals as CDA publishes them. The model stays in use if it beats naive over the first 13 live weeks, a rule fixed before any live result.

## Repository structure

```
app.py                      Streamlit dashboard
src/                        pipeline (extraction, features, model, evaluation, risk, haze, forecast)
notebooks/                  URTI cleaning, EDA
results/                    forecasts, tiers, haze results, latest forecast, live forecast log (CSVs)
tests/                      leakage checks
docs/decisions.md           every decision, rule fixed in advance, bug found and caveat, week by week
docs/project_flow.md        project plan and timeline
docs/figures/               charts and dashboard screenshot
```

## Data sources

Only aggregated, publicly published data is used: national weekly attendance counts and island-wide weather averages. No patient-level or personal data.

**Weather / PSI:** NEA real-time and historical data via [data.gov.sg](https://data.gov.sg):
- [PSI](https://data.gov.sg/datasets?formats=API&resultId=d_fe37906a0182569d891506e815e819b7)
- [Rainfall](https://data.gov.sg/datasets?formats=API&resultId=d_6580738cdd7db79374ed3152159fbd69)
- [Air temperature](https://data.gov.sg/datasets?formats=API&resultId=d_66b77726bbae1b33f218db60ff5861f0)
- [Relative humidity](https://data.gov.sg/datasets?formats=API&resultId=d_2d3b0c4da128a9a59efca806441e1429)

**Respiratory illness (acute URTI):** Weekly Infectious Disease Bulletin, Communicable Diseases Agency (CDA), Singapore:
- [2026 bulletins](https://www.cda.gov.sg/resources/weekly-infectious-diseases-bulletin-2026/)
- [2025 bulletins](https://www.cda.gov.sg/resources/weekly-infectious-diseases-bulletin-2025/)

**Other:**
- School calendars: [MOE school terms and holidays](https://www.moe.gov.sg/calendar)
- Consultation fees: [SingHealth Polyclinics, Charges & Payment](https://polyclinic.singhealth.com.sg/clinic-visit/charges-and-payment)
- Haze: [MOH, increase in haze-related attendances](https://www.moh.gov.sg/newsroom/increase-in-haze-related-attendances-at-polyclinics-and-emergency-departments-during-recent-haze-episode/); [MOH, Haze Subsidy Scheme from 12 Oct 2026](https://www.moh.gov.sg/newsroom/haze-subsidy-scheme-to-start-at-public-health-preparedness-clinics-and-polyclinics-from-12-october-2026/); [HealthHub, Haze Subsidy Scheme](https://www.healthhub.sg/support-and-tools/costs-and-financing/haze-subsidy-scheme)

## Background

Weather and air quality don't cause infection directly; the virus does. But they're documented contributing factors to transmission and susceptibility, even in Singapore's tropical climate where seasonal patterns are less pronounced than in temperate countries:

- Rainfall was associated with a rise in influenza A cases about 3 weeks later, in a study of paediatric patients in Singapore (Tan et al., *Science of the Total Environment*, 2022, [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0013935122017807)).
- Absolute humidity was linked to a substantially higher subsequent risk of influenza B infection in the same study.
- Nitrogen dioxide, an air pollution marker (related to PSI), was associated with more influenza B cases.
- A broader systematic review of climate and health research in Singapore found consistent positive associations between rainfall/humidity and several respiratory illnesses, alongside inconsistent effects for other pollutants (Lee et al., *The Lancet Regional Health – Western Pacific*, 2023, [full text](https://www.thelancet.com/journals/lanwpc/article/PIIS2666-6065(23)00265-1/fulltext)).

## Limitations

- **Weather is one driver among several.** Circulating strains, population immunity and vaccination aren't modelled and likely explain much of the variation. Correlations with weather were modest (about ±0.2 after removing trends), and weather and season overlap (cool, wet weeks cluster in Dec–Jan).
- **Attendances, not infections.** The target is average daily polyclinic attendances, which also reflect care-seeking, school holidays and fees (e.g. the 2026 haze subsidy).
- **2-week reporting delay.** Forecasts trail turning points because the latest URTI is 2 weeks old.
- **Runs low.** The forecast is below the actual in about two-thirds of test weeks (+56 a day on average), mostly in rising weeks the 2-week delay hides. Read it as the lower middle of the likely range.
- **The likely range is calibrated on the test year.** It held for 80% of those weeks by construction, but for 5 of the 10 weeks since (haze and after).
- **One test year and one haze episode.** The weather gain is suggestive, not statistically conclusive. The change model was chosen after seeing the first version's errors, so its small edge is partly test-informed. The haze findings rest on 7 haze weeks overlapping flu season.
- **Cost is a rough lower bound.** It uses a public consultation fee, not insurance claims data (not publicly available in Singapore): \$90.36, the non-resident fee, as the full cost of a visit, excluding medication. MOH doesn't track haze-attributable costs either.
- **Small weather data gaps.** About 8 days since 2023 have under 80% of the usual readings (e.g. 5–7 Nov 2024), so those weeks' rainfall totals are slightly low.
- **Provisional recent data.** The newest URTI weeks may be hand-entered from CDA's weekly PDFs before the yearly Excel catches up.

## Future work

**More data vs new features.** The model is refit every week, so each newly published week adds one more training example. That refines the effects it already models, but slowly (one week is about 0.5% more data). The current features carry real signal: with weather the model is 20% more accurate than without it (113 vs 142). The remaining error, though, comes from things no current feature measures, and closing it needs new inputs rather than more weeks:

| Gap | Evidence | New input that could close it |
|---|---|---|
| The 2 weeks of URTI not yet published | the largest identifiable part of the error: it correlates 0.63 with how much URTI moved in those 2 weeks, and both the model and naive miss the starts of waves | an earlier illness signal, such as search trends for fever or cough, pharmacy sales or school absences |
| Haze | under-forecast about 3× more than usual in the 2026 haze; PSI isn't an input | a haze flag (PSI above 100), after the next episode: train on 2026, test on the new one (see [Haze case study](#haze-case-study-sepoct-2026)) |
| Which viruses are circulating | weather and season only hint at flu waves | flu positivity from the same CDA bulletin (e.g. 23% of samples in late Nov 2026); it explains waves but comes with the same 2-week delay |

Also:
- Automate weekly bulletin ingestion (the PDFs are released before the Excel).

Full reasoning, rules fixed in advance and caveats: [docs/decisions.md](docs/decisions.md).

## Author

Anna Yu - Data science student interested in health tech and public-health analytics, open to internship opportunities
