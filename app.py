"""
Streamlit dashboard: latest forecast and risk tier, URTI history with walk-forward forecasts, tier performance,
and the haze case study. Reads only the small CSVs in results/ (the database is git-ignored).
Run from the repo root:  streamlit run app.py
"""

from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st

from src.risk import COST_PER_VISIT, CITIZEN_FEE, FINAL_MODEL, evaluate_high_tier

RESULTS = Path("results")
HAZE_START, HAZE_END = pd.Timestamp("2026-09-13"), pd.Timestamp("2026-11-01")  # episode 13 Sep - 31 Oct
FORECAST, NAIVE = "Forecast (ridge + weather)", "Naive benchmark"
SERIES = {"Actual": "actual", FORECAST: FINAL_MODEL, NAIVE: "naive"}

st.set_page_config(page_title="SG URTI Risk Forecast", layout="wide")

# Palette from the Week 7 figures; actual uses the theme's ink so it reads in light and dark mode
dark = getattr(getattr(st, "context", None), "theme", None)
dark = getattr(dark, "type", "light") == "dark"
INK = "#e8e6df" if dark else "#0b0b0b"
COLORS = {"Actual": INK, FORECAST: "#1baf7a", NAIVE: "#2a78d6"}
BAND = "#1baf7a"
SHADE = "#3a3832" if dark else "#ece9e0"

# ---------- Data ----------

FILES = ["urti_history.csv", "results.csv", "haze.csv", "risk.csv", "latest_forecast.csv"]

@st.cache_data
def load(versions):
    """versions = the files' last-modified times, so the cache reloads when forecast.py rewrites a CSV."""
    hist = pd.read_csv(RESULTS / "urti_history.csv", parse_dates=["week_start", "week_end"])
    test = pd.read_csv(RESULTS / "results.csv", parse_dates=["week_start", "week_end"])
    haze = pd.read_csv(RESULTS / "haze.csv", parse_dates=["week_start", "week_end"])
    risk = pd.read_csv(RESULTS / "risk.csv", parse_dates=["week_start"])
    latest = pd.read_csv(RESULTS / "latest_forecast.csv", parse_dates=["week_start", "week_end"]).iloc[0]
    fc = pd.concat([test.assign(period="Test year"), haze.assign(period="Haze holdout")], ignore_index=True)
    return hist, fc, haze, risk, test, latest

hist, fc, haze, risk, test, latest = load(tuple((RESULTS / f).stat().st_mtime for f in FILES))
held = haze[f"{FINAL_MODEL}_error"].between(latest.err_p10, latest.err_p90)  # likely range on weeks after the test year

# ---------- Headline ----------

st.title("Singapore URTI risk forecast")
st.caption("Weekly polyclinic attendances for acute upper respiratory tract infections (average per day), "
           "forecast from NEA weather. Data: CDA Weekly Infectious Disease Bulletin, data.gov.sg.")

wk = f"{latest.week_start:%-d %b} – {latest.week_end:%-d %b %Y}"
st.subheader(f"Forecast for {wk}")
article = "an" if latest.tier == "high" else "a"
st.markdown(f"#### Expect {article} **{latest.tier}** week: about **{latest.forecast:,.0f}** URTI attendances a day, "
            f"most likely between {latest.likely_low:,.0f} and {latest.likely_high:,.0f}.")
c1, c2, c3, c4 = st.columns(4)
c1.metric("Forecast avg daily attendances", f"{latest.forecast:,.0f}")
c2.metric("Risk tier", latest.tier.capitalize(),
          help=f"High above {latest.tier_high_cut:,.0f}, low below {latest.tier_low_cut:,.0f} "
               "(percentiles of the model's own fitted values, see decisions.md). Tiers compare the forecast with "
               f"the model's own scale; extra visits compare it with a typical actual week ({latest.typical_week:,.0f}).")
c3.metric("Extra visits vs a typical week", f"{latest.extra_weekly_visits:,.0f}",
          help=f"(forecast − {latest.typical_week:,.0f} typical) × 7 days; quieter weeks count as 0.")
c4.metric("Extra cost (consultations)", f"${latest.extra_cost / 1000:,.0f}k",
          help=f"Extra visits × \\${COST_PER_VISIT:.2f}, the full (unsubsidised) cost of a polyclinic consultation, "
               f"taken as SingHealth Polyclinics' non-resident fee. A subsidised citizen pays \\${CITIZEN_FEE:.2f} of "
               "this; the rest is subsidy. Excludes medication, so a lower bound.")
st.caption(f"Forecast made on Sunday {latest.week_start:%-d %b} for the week ahead, using URTI published up to the "
           f"week of {pd.Timestamp(latest.latest_urti_week):%-d %b} (CDA publishes about 5 days after a week ends) and "
           f"weather to the Saturday before. 'Most likely' = the range the actual fell in for 80% of test-year weeks; "
           f"it held for {held.sum()} of the {len(held)} weeks since, a period that included the haze.")

err = test["actual"] - test[FINAL_MODEL]
mae = {name: (test["actual"] - test[col]).abs().mean() for name, col in
       {"model": FINAL_MODEL, "naive": "naive", "no_weather": "ridge_change_no_weather"}.items()}
gain = (1 - mae["model"] / mae["naive"]) * 100
st.info(f"**Model:** ridge regression with weather, refit every week, predicting how much URTI will change from the "
        f"latest published week. Tested on a full year it was off by **{mae['model']:.0f} a day on average "
        f"({(err.abs() / test['actual']).mean() * 100:.1f}%)**, {gain:.0f}% better than simply repeating the latest "
        f"published week ({mae['naive']:.0f}); without weather the same model was no better than that "
        f"({mae['no_weather']:.0f}). Suggestive rather than conclusive: one test year. It tends to run low, by "
        f"{err.mean():.0f} a day on average, mostly because URTI keeps moving in the 2 weeks not yet published, so "
        "read the forecast as the lower middle of the likely range.")

# ---------- History chart ----------

st.subheader("History and walk-forward forecasts")
st.caption("Each forecast was made with only the data published by that Sunday. The green band is the likely range. "
           "Forecasts trail turning points because the latest published URTI is 2 weeks old. "
           "The y-axis doesn't start at zero, which makes gaps look larger than they are. Shaded: Sep–Oct 2026 haze.")

long = pd.concat([
    hist.rename(columns={"urti_cases": "value"}).assign(series="Actual")[["week_start", "week_end", "series", "value"]],
    *[fc.rename(columns={col: "value"}).assign(series=name)[["week_start", "week_end", "series", "value"]]
      for name, col in SERIES.items() if col != "actual"],
])
long["mid"] = long["week_start"] + pd.Timedelta(days=3)

c_from, c_naive = st.columns([3, 1])
start = c_from.radio("Show from", ["2023", "2024", "2025", "2026", "Forecast period (Sep 2025 –)"],
                     index=4, horizontal=True)
since = pd.Timestamp("2025-09-01") if start.startswith("Forecast") else pd.Timestamp(f"{start}-01-01")
show_naive = c_naive.checkbox("Compare with naive benchmark", value=False,
                              help="Repeats the latest published week. The baseline the model has to beat.")
view = long[(long.week_start >= since) & (show_naive | (long.series != NAIVE))]

order = [s for s in SERIES if show_naive or s != NAIVE]
color = alt.Color("series:N", scale=alt.Scale(domain=order, range=[COLORS[s] for s in order]),
                  legend=alt.Legend(title=None, orient="top"))
x = alt.X("mid:T", title=None)
y = alt.Y("value:Q", title="avg daily attendances", scale=alt.Scale(zero=False))

shade = alt.Chart(pd.DataFrame({"a": [HAZE_START], "b": [HAZE_END]})).mark_rect(color=SHADE).encode(x="a:T", x2="b:T")
lines = alt.Chart(view).mark_line(strokeWidth=2).encode(x=x, y=y, color=color)

lo, hi = latest.err_p10, latest.err_p90
band_df = fc[fc.week_start >= since].assign(mid=lambda d: d.week_start + pd.Timedelta(days=3),
                                            lo=lambda d: d[FINAL_MODEL] + lo, hi=lambda d: d[FINAL_MODEL] + hi)
band = alt.Chart(band_df).mark_area(color=BAND, opacity=0.15).encode(x="mid:T", y="lo:Q", y2="hi:Q")

# Crosshair: one rule + tooltip per week showing every series
wide = view.pivot_table(index=["mid", "week_start", "week_end"], columns="series", values="value").reset_index()
hover = alt.selection_point(fields=["mid"], nearest=True, on="pointerover", empty=False)
tooltip = [alt.Tooltip("week_start:T", title="Week from", format="%d %b %Y")] + \
          [alt.Tooltip(field=s, type="quantitative", format=",.0f") for s in order if s in wide]
rule = alt.Chart(wide).mark_rule(color="#898781").encode(
    x="mid:T", opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=tooltip).add_params(hover)
points = alt.Chart(view).mark_point(filled=True, size=60).encode(
    x=x, y=y, color=color, opacity=alt.condition(hover, alt.value(1), alt.value(0))
).transform_filter(hover)

latest_pt = alt.Chart(pd.DataFrame({"mid": [latest.week_start + pd.Timedelta(days=3)], "value": [latest.forecast],
                                    "lo": [latest.likely_low], "hi": [latest.likely_high],
                                    "label": [f"This week {latest.forecast:,.0f}"]}))
latest_range = latest_pt.mark_rule(color=BAND, strokeWidth=3, opacity=0.6).encode(x="mid:T", y="lo:Q", y2="hi:Q")
latest_mark = latest_pt.mark_point(shape="diamond", size=120, filled=True, color=COLORS[FORECAST]).encode(
    x="mid:T", y="value:Q", tooltip=[alt.Tooltip("label:N", title="Latest"),
                                     alt.Tooltip("lo:Q", title="Likely from", format=",.0f"),
                                     alt.Tooltip("hi:Q", title="Likely to", format=",.0f")])
latest_text = latest_pt.mark_text(align="left", dx=8, dy=-8, color=INK).encode(x="mid:T", y="value:Q", text="label:N")

st.altair_chart((shade + band + lines + rule + points + latest_range + latest_mark + latest_text).properties(height=380),
                width="stretch", theme="streamlit")

# ---------- Weather and URTI ----------

st.subheader("What's the link between weather and URTI?")
st.markdown(f"""
- **Direction:** wetter, more humid and cooler weeks are followed 1–2 weeks later by more URTI attendances,
  in line with Singapore studies on rainfall and humidity and respiratory infections.
- **It adds forecasting value:** with the weather removed the same model is no better than naive; with weather
  it's {gain:.0f}% better. Suggestive rather than conclusive, since it rests on one test year.
- **But it's modest:** weather explains only part of the week-to-week movement (correlations of about ±0.2 after
  removing trends). Virus strains, immunity and holidays drive much of the rest, and aren't in the data.
- **An association, not cause:** cool, wet weeks also cluster in Dec–Jan, URTI's usual season.
""")

# ---------- Tier performance ----------

st.subheader("How well does the high tier work?")
is_high = risk["actual_tier"] == "high"
high_cut = latest.urti_high
rows = {
    FORECAST: evaluate_high_tier(is_high, risk["forecast_tier"] == "high", risk[FINAL_MODEL]),
    NAIVE: evaluate_high_tier(is_high, test["naive"] > high_cut, test["naive"]),
}
perf = pd.DataFrame(rows).T
perf["Caught"] = perf.apply(lambda r: f"{r['caught']:.0f} of {r['high weeks']:.0f}", axis=1)
perf["False alarms"] = perf["false alarms"].astype(int)
perf["Precision"] = (perf["precision"] * 100).round().astype(int).astype(str) + "%"
perf["ROC AUC"] = perf["ROC AUC"].round(2)
st.dataframe(perf[["Caught", "False alarms", "Precision", "ROC AUC"]], width="stretch")
st.caption(f"52 test weeks (Sep 2025 – Aug 2026). A high week is actual URTI above {high_cut:,.0f}, the top 20% of "
           "training weeks. With 14 high weeks, one week moves recall by about 7 points.")

# ---------- Haze ----------

st.subheader("Haze case study, Sep–Oct 2026")
left, right = st.columns([3, 2])
left.image("docs/figures/haze_case_study.png", width="stretch")
hz = haze[haze["group"].str.startswith("Haze")]
hz_err, usual = hz[f"{FINAL_MODEL}_error"].mean(), err.mean()
right.markdown(f"""
- PSI isn't in the model: 2023–2025 had no haze, so its effect couldn't be learned.
- In the {len(hz)} haze weeks the model **under-forecast by {hz_err:.0f} a day on average**,
  about {hz_err / usual:.1f}× its usual {usual:.0f}. The worst miss was the peak-PSI week.
- URTI moved with PSI (correlation {haze['max_psi'].corr(haze['actual']):.2f}), and so did the model's error
  ({haze['max_psi'].corr(haze[f"{FINAL_MODEL}_error"]):.2f}). MOH reported a ~25% rise in haze-related polyclinic
  attendances over the same period.
- **A link, not proof of cause:** one episode, overlapping flu season and MOH's Haze Subsidy Scheme
  (12 Oct – 11 Nov), which cut polyclinic fees for haze-related conditions.
""")

# ---------- Assumptions ----------

with st.expander("Assumptions and limitations"):
    st.markdown(f"""
- **Publication delay:** CDA publishes each week about 5 days after it ends, so a forecast made on Sunday uses
  URTI from 2 weeks back. Weather from data.gov.sg is real-time.
- **Model:** ridge regression on URTI lags 2–3, weather lags 1–2 (rainfall, temperature, humidity), seasonal terms
  and school closures, refit every week. It predicts the change from the latest published week, so its penalty
  pulls towards that week rather than the long-run average. Walk-forward MAE {mae['model']:.0f} vs {mae['naive']:.0f} for naive.
- **Target is attendances, not infections:** it also reflects care-seeking, school holidays and fees.
- **Cost:** full consultation cost (\\${COST_PER_VISIT:.2f}, the non-resident fee), not medication or claims data; a
  rough lower bound.
- **Recent URTI weeks** may be entered from CDA's weekly PDFs before the yearly Excel catches up.
- Full reasoning and every rule fixed in advance: `docs/decisions.md` in the repository.
""")
