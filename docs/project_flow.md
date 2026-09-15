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
 
> **Checkpoint:** by the end of week 4 I should have one clean merged dataset and a couple of plots that at least hint at a relationship. If there's genuinely nothing there, better to catch it now and rethink than to find out in week 10.
 
**On SQL:** using SQLite with `weather_psi` and `urti_cases` tables rather than flat CSVs. Extraction script does `INSERT`s, and the week 4 merge is a SQL `JOIN` rather than a pandas merge — partly for good practice, partly because "I built a SQL pipeline" is a much better answer in an interview than "I read two CSVs into pandas." Budgeting an extra hour or two most weeks for this so it doesn't eat into the rest of the work.
 
---
 
## Phase 2: Modeling (Weeks 5–8)
 
**Week 5 (Sep 28 – Oct 4):** Feature engineering — lag features, rolling averages. Committing this as its own step since it's the part I'll actually want to explain later.
 
**Week 6 (Oct 5 – Oct 11):** Chronological train/test split, baseline model (logistic or linear regression). Not chasing accuracy yet, just want the pipeline running start to finish.
 
**Week 7 (Oct 12 – Oct 18):** Evaluate the baseline, try something stronger (random forest probably), light tuning. Keeping evaluation simple — MAE/RMSE, or precision/recall if I end up framing it as spike detection instead of a continuous forecast.
 
**Week 8 (Oct 19 – Oct 25):** Build the risk/cost translation layer — turning the forecast into a risk tier (low/medium/high) and a rough cost/capacity estimate, with the underlying assumption clearly written down somewhere visible. This is the step that turns "epidemiology model" into something that actually looks like an insurance/risk output.
 
> **Checkpoint:** by end of week 8 the whole pipeline should run end to end — data in, forecast out, risk number out. Everything from here is polish, not core functionality. If I'm behind at this point, dropping the second model is the easy cut — a simple pipeline that works beats a complex one that doesn't.
 
---
 
## Phase 3: Dashboard & delivery (Weeks 9–13)
 
**Week 9 (Oct 26 – Nov 1):** Basic Streamlit dashboard — historical data plus current forecast. Fine if it's ugly at this stage, just needs to work.
 
**Week 10 (Nov 2 – Nov 8):** Add interactivity — date range selector, risk score display, a simple chart. Polishing the visuals here, not touching the underlying logic.
 
**Week 11 (Nov 9 – Nov 15):** Deploy (Streamlit Community Cloud or HF Spaces). A live link matters a lot for how finished this looks to anyone reviewing it, so this is worth prioritizing over extra polish elsewhere.
 
**Week 12 (Nov 16 – Nov 22):** Buffer week. Catch up on whatever's slipped, actually write the README properly instead of leaving it as a skeleton.
 
**Week 13 (Nov 23 – Nov 29):** Final pass — screenshots, an architecture diagram in the README, last commit. Adding a short limitations section too; I'd rather show I know where the gaps are than pretend there aren't any.
 
---
 
## If I fall behind
 
Cutting in this order, not randomly:
1. Drop the second/comparison model — one working model is enough
2. Simplify the dashboard — static charts over a broken interactive one
3. Skip deployment — local setup with clear README instructions is still fine
4. Not cutting, ever: the README, the extraction script, and the weekly commits — these are what anyone will actually look at first
## Definition of done
 
- [ ] Extraction script runs and produces a clean merged dataset
- [ ] At least one trained, evaluated forecasting model
- [ ] Forecast translated into a risk/cost number with a stated assumption
- [ ] Dashboard showing historical data and current forecast
- [ ] README with problem statement, architecture, setup steps, and limitations
- [ ] Commit history showing weekly progress, not one final upload