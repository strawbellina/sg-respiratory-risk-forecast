# Weather-driven respiratory illness risk forecasting
 
## Why this project
 
This project explores whether environmental drivers — rain, humidity, PSI/haze — carry a usable predictive signal for URTI (upper respiratory tract infection) attendance, and what that signal could mean for downstream healthcare capacity or insurance risk planning. Concretely: can weather + PSI data be turned into a risk tier (low/medium/high) that's actually useful for planning ahead, rather than just an academic correlation. The end goal is a pipeline that takes NEA weather/PSI data, forecasts URTI risk, and translates that into a rough capacity/cost impact number — wrapped in a dashboard I can actually show people.
 
**Timeline:** 13 weeks, Aug 31 – Nov 29 2026. Realistically 4-6 hrs/week around work, so ~65-75 hours total. I'm committing at least at the end of every week no matter what — even if it's messy or half-done.
 
---
 
## Phase 1: Foundations & data (Weeks 1–4)
 
**Week 1 (Aug 31 – Sep 6):** Get the repo up, sketch out a README, get one NEA weather/PSI API call actually working end to end. 
 
**Week 2 (Sep 7 – Sep 13):** Build out the full environmental extraction script (weather + PSI) and start saving to SQLite instead. 
 
**Week 3 (Sep 14 – Sep 20):** Track down the MOH Weekly Infectious Disease Bulletin data (URTI numbers) - probably data.gov.sg or the MOH site directly — and clean it up. Expecting this to be fiddly since it's weekly reports, not a tidy API.
 
**Week 4 (Sep 21 – Sep 27):** Merge both datasets into one table by week, do first-pass EDA. Specifically looking for lag effects — does PSI or rainfall a few weeks back predict a URTI bump now, rather than same-week correlation.
 
> **Checkpoint:** met — one clean merged dataset and plots that hint at a relationship.
 
**On SQL:** using SQLite with `weather_psi` and `urti_cases` tables rather than flat CSVs. Extraction script does `INSERT`s, and the week 4 merge is a SQL `JOIN` rather than a pandas merge. 
---
 
## Revised timeline (updated Oct 11)
 
Behind schedule by about two weeks and short on time due to coursework, so the remaining work runs at **2 hours a week** until late November, followed by a focused sprint after that.
 
Rules for the 2-hour weeks:
- One task, one commit per week.
- If a task runs over 2 hours, stop and carry the rest to the next week rather than eating into coursework.
- Start each session by reading the last commit message.
 
### Phase 2: Modeling (2 hrs/week)
 
**Oct 12 – Oct 18: Feature engineering.** `src/features.py` and `src/calendar_features.py`: URTI and weather lags 1–2, seasonal terms (sin/cos of day of year), `school_closed_days`. PSI excluded. Reindex onto a full weekly calendar before shifting so lags stay aligned across dropped weeks. Write the split dates and the haze-week rule into `decisions.md` before any modelling.
 
**Oct 19 – Oct 25: Baseline.** Chronological split (train up to 2025-08-31, test 2025-09-07 to 2026-09-05). Compare a naive "same as last week" forecast against ridge regression with and without weather. Three MAE numbers, pipeline running start to finish.
 
**Oct 26 – Nov 1: Evaluation.** Walk-forward MAE/RMSE, residual plot, final model chosen. Save weekly actuals and forecasts to `results.csv`.
 
**Nov 2 – Nov 8: Risk/cost layer.** Turn the forecast into a risk tier (low/medium/high) and a rough cost/capacity estimate, with the assumptions written down somewhere visible. Evaluate the tiers with precision and recall for the high tier (and ROC AUC, using the forecast as the score). Report counts alongside percentages, e.g. "caught 9 of 12 high weeks": with only ~10–15 high weeks in the test set, one week can shift the percentages a lot.
 
> **Checkpoint:** by Nov 8 the whole pipeline runs end to end — data in, forecast out, risk number out.
 
**Nov 9 – Nov 15: Haze data prep.** Run the weather backfill overnight from 2026-09-10 to the latest date, download the latest CDA bulletin, rerun the cleaning and merge, and check how far the data reaches. Any time left goes to drafting the README's architecture and setup sections.
 
**Nov 16 – Nov 22: Buffer.** Catch up on anything that slipped. Skip entirely if exams fall here.
 
### Phase 3: Sprint (Nov 27 – Dec 4)
 
**Day 1: Risk/cost layer** (moved from Nov 2–8, which slipped). Tiers, high-tier precision/recall/ROC AUC, capacity and cost range.
 
**Day 2: Haze case study.** Add the Oct–Dec 2026 school dates to `calendar_features.py`, run the trained model on the haze holdout (2026-09-13 onwards) and compare haze and post-haze residuals, and tiers, with normal test-set residuals. Haze week = any week with a day of 24-hour PSI above 100, defined in advance.
 
**Day 3: Streamlit dashboard.** URTI history, latest forecast and risk tier, plus one haze chart (actual vs forecast with PSI shaded). Static charts are fine.
 
**Day 4: README.** Problem statement, architecture diagram, setup steps, haze case study section, limitations, screenshots. Deploy to Streamlit Community Cloud only if time allows (reading the small committed CSVs, not the database).
 
**Day 5: Spare.** Finish anything left. 
---
 
## If I fall behind
 
Cutting in this order, not randomly:
1. ~~Drop the second/comparison model~~ — already dropped; ridge regression only.
2. Simplify the dashboard — static charts over a broken interactive one.
3. Skip deployment — local setup with clear README instructions is still fine.
4. Skip the haze case study only if the data isn't published in time; write it up as planned future work instead.
5. Not cutting, ever: the README, the extraction script, an honest limitations section, and the weekly commits. 
 
## Definition of done
 
- [x] Extraction script runs and produces a clean merged dataset
- [x] At least one trained, evaluated forecasting model
- [x] Forecast translated into a risk/cost number with a stated assumption
- [x] Dashboard showing historical data and current forecast
- [x] README with problem statement, architecture, setup steps, and limitations
- [x] Commit history showing weekly progress, not one final upload
- [x] Bonus: haze case study comparing forecast errors during the Oct 2026 haze

## Outcome (Nov 28, 2026)

Finished in the sprint, with every Definition of done item met, including the haze case study. Deploying the
dashboard was cut from the sprint (local setup is documented instead) and is listed as future work. Results are
in the [README](../README.md); the reasoning behind every decision is in [decisions.md](decisions.md).

*Update (Dec 6, 2026): the dashboard was deployed after all, to Streamlit Community Cloud at
[sg-urti-forecast.streamlit.app](https://sg-urti-forecast.streamlit.app). It reads the committed CSVs in `results/` and refreshes when they are pushed
after each Sunday's run.*
