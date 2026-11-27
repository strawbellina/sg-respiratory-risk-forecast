# sg-respiratory-risk-forecast

# Respiratory Illness Risk Forecasting from Environmental Data

Forecasting weekly URTI (respiratory illness) attendance risk in Singapore from weather and air quality data, translated into a risk tier.

**Status:** 🚧 In progress (started Aug 2026)

## Why this project

Environmental conditions (rainfall, humidity, air quality) are known contributing risk factors for respiratory illness transmission and severity, but the relationship in tropical climates like Singapore's is less studied and less clean than in temperate countries with distinct flu seasons. This project explores whether environmental drivers carry a usable predictive signal, and what that signal could mean for downstream healthcare capacity or insurance risk planning.

This isn't a claim that weather *causes* illness. It's a model of one contributing, forecastable risk factor among several as discussed in [Limitations](#limitations).

## What it does

1. **Extracts** daily weather and PSI/air quality data (NEA APIs) and weekly URTI attendance data (MOH Weekly Infectious Disease Bulletin)
2. **Stores** it in a SQLite database, joined by date/week
3. **Forecasts** next-week URTI attendance / spike probability using engineered lag features
4. **Translates** the forecast into an risk figure
5. **Visualizes** all of the above in an interactive dashboard

## Tech stack

- **Extraction:** Python, `requests`
- **Storage:** SQLite
- **Analysis/modeling:** pandas, scikit-learn
- **Dashboard:** Streamlit
- **Data sources:** [NEA (weather/PSI)](https://www.nea.gov.sg), [data.gov.sg](https://data.gov.sg), MOH Weekly Infectious Disease Bulletin

## Model

Ridge regression was chosen over tree-based models because the dataset is small (135 training weeks), the EDA relationships were monotonic, the coefficients directly answer whether weather adds signal, and trees cannot extrapolate beyond the training range. Non-linear models are left as future work if more history becomes available.

## Findings so far

- **Weather improves the forecast.** In walk-forward testing over a full year (52 weeks), ridge regression with weather cut the mean absolute error by 17% against a naive "latest published week" forecast (118 vs 141 average daily attendances). Ridge without weather did not beat naive.
- **Risk tier.** The high-risk tier caught 9 of 14 busy weeks with 2 false alarms (naive: 9 of 14, 5 false alarms).
- **Haze case study (Sep–Oct 2026).** PSI wasn't used in the model because the 2023–2025 training data had no haze. During the 2026 haze, URTI rose with PSI (correlation 0.75), and the weather-only model under-forecast by about 2.5 times its usual amount, with its error tracking PSI (correlation 0.81). This matches MOH's reported rise of about 25% in haze-related polyclinic attendances. It is one 10-week episode that overlapped flu season and MOH's Haze Subsidy Scheme, so it is evidence of a link, not proof of cause, and it marks haze as a gap a planning tool should flag.

![Haze case study](docs/figures/haze_case_study.png)

Full reasoning, rules fixed in advance, and caveats are in [docs/decisions.md](docs/decisions.md).

## Background

Weather and air quality don't cause infection directly — the virus does. But they're documented contributing factors to transmission and susceptibility, even in Singapore's tropical climate where seasonal patterns are less pronounced than in temperate countries:

- Rainfall was associated with a rise in influenza A cases about 3 weeks later, in a study of paediatric patients in Singapore (Tan et al., *Science of the Total Environment*, 2022 — [ScienceDirect](https://www.sciencedirect.com/science/article/pii/S0013935122017807). 
- Absolute humidity was linked to a substantially higher subsequent risk of influenza B infection in the same study.
- Nitrogen dioxide, an air pollution marker (related to PSI), was associated with more influenza B cases.
- A broader systematic review of climate and health research in Singapore found consistent positive associations between rainfall/humidity and several respiratory illnesses, alongside inconsistent effects for other pollutants (Lee et al., *The Lancet Regional Health – Western Pacific*, 2023 — [full text](https://www.thelancet.com/journals/lanwpc/article/PIIS2666-6065(23)00265-1/fulltext)).


## Setup

```bash
git clone <repo-url>
cd <repo-name>
python3 -m venv venv
source venv/bin/activate 
pip install -r requirements.txt
```

*(Full run instructions will be added as each pipeline stage is completed.)*

**Weather / PSI** — NEA real-time and historical data via [data.gov.sg](https://data.gov.sg), no API key required:
- [PSI](https://data.gov.sg/datasets?formats=API&resultId=d_fe37906a0182569d891506e815e819b7)
- [Rainfall](https://data.gov.sg/datasets?formats=API&resultId=d_6580738cdd7db79374ed3152159fbd69)
- [Air temperature](https://data.gov.sg/datasets?formats=API&resultId=d_66b77726bbae1b33f218db60ff5861f0)
- [Relative humidity](https://data.gov.sg/datasets?formats=API&resultId=d_2d3b0c4da128a9a59efca806441e1429)

**Respiratory illness (Acute URTI)** — Weekly Infectious Disease Bulletin, Communicable Diseases Agency (CDA), Singapore:
- [2026 bulletins](https://www.cda.gov.sg/resources/weekly-infectious-diseases-bulletin-2026/)
- [2025 bulletins](https://www.cda.gov.sg/resources/weekly-infectious-diseases-bulletin-2025/)

## Limitations

- Environmental factors are one of several drivers of respiratory illness incidence — population immunity, circulating strains, and vaccination rates are not modeled here.
- The cost/capacity translation relies on a documented public assumption rather than actual insurance claims data, which isn't publicly available in Singapore. Each extra visit above a typical week is costed at the SingHealth polyclinic consultation fee, $19.60 (citizen, subsidised) to $90.36 (non-resident, close to unsubsidised) ([source](https://polyclinic.singhealth.com.sg/clinic-visit/charges-and-payment), checked Nov 2026). Medication isn't included, so it's a lower bound.
- Tropical climates show weaker, less consistent weather-illness relationships than temperate regions with clear flu seasons — model performance is expected to reflect this.

## Author

Anna Yu - Data science student exploring risk forecasting, open to internship opportunities