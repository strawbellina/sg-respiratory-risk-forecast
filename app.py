"""
Streamlit dashboard for polyclinic and hospital operations planners. Above the fold: this week's tier, the
expected patients a day, the range to plan for and what to do, three context cards and one reading note. Detail
sits in tabs (history, haze case study, reliability, method). Reads only the small CSVs in results/.
Run from the repo root:  streamlit run app.py
"""

from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st

from src.risk import COST_PER_VISIT, CITIZEN_FEE, FINAL_MODEL, evaluate_high_tier

RESULTS = Path("results")
REPO = "https://github.com/strawbellina/sg-respiratory-risk-forecast"
HAZE_START, HAZE_END = pd.Timestamp("2026-09-13"), pd.Timestamp("2026-11-01")  # episode 13 Sep - 31 Oct
FORECAST, NAIVE = "Forecast", "Repeat latest published week"
SERIES = {"Actual": "actual", FORECAST: FINAL_MODEL, NAIVE: "naive"}

st.set_page_config(page_title="URTI Demand Forecast", page_icon="🏥", layout="wide")

# ---------- Colours: each has one job ----------
# Tier colours appear only on the hero card, always with the word; teal = forecast; red = haze alert only.

# The theme is fixed to light (.streamlit/config.toml), so one palette is used for every viewer.
INK = "#141413"
MUTED = "#5f5e59"
LINE = "#d9d8d1"
TEAL = "#1baf7a"
SHADE = "#ece9e0"
TIER_STYLE = {  # (accent, card tint)
    "low": ("#1f7a3a", "#edf7ef"),
    "medium": ("#9a6400", "#fdf5e4"),
    "high": ("#b42318", "#fdeceb"),
}
TIERS = {  # icon, word, action
    "low": ("●", "Low demand", "Usual staffing."),
    "medium": ("▲", "Medium demand", "Monitor, and have extra cover ready in case demand reaches the top of the range."),
    "high": ("⚠", "High demand", "Add clinic sessions or staff, extend hours, and check medication stock."),
}
COLORS = {"Actual": INK, FORECAST: TEAL, NAIVE: "#2a78d6"}

CSS = """
<style>
[data-testid="stHeaderActionElements"] {display: none;}   /* heading link icons */
.block-container {padding-top: 4.5rem; max-width: 1200px;}
.subtitle {color: MUTED; font-size: 1.05rem; margin: -0.6rem 0 1.2rem;}
.hero {border-left: 10px solid ACCENT; background: TINT; border-radius: 16px; padding: 26px 32px; margin: 4px 0 22px;}
.hero-tier {color: ACCENT; font-weight: 700; font-size: 1.05rem; letter-spacing: .08em; text-transform: uppercase;}
.hero-week {color: MUTED; font-size: 1.05rem; margin-top: 2px;}
.hero-num {color: INK; font-size: 4.6rem; font-weight: 700; line-height: 1.05; margin: 12px 0 6px;}
.hero-num span {font-size: 1.25rem; font-weight: 500; color: MUTED; margin-left: 12px;}
.hero-range {color: INK; font-size: 1.2rem;}
.hero-action {color: INK; font-size: 1.15rem; font-weight: 600; margin-top: 16px;}
.kpi {border: 1px solid LINE; border-radius: 14px; padding: 18px 22px; height: 100%;}
.kpi-num {color: INK; font-size: 2.3rem; font-weight: 700; line-height: 1.15;}
.kpi-label {color: MUTED; font-size: 1rem; margin-top: 4px;}
.foot {color: MUTED; font-size: .9rem; margin-top: 2rem;}
</style>
"""

def css(tier):
    accent, tint = TIER_STYLE[tier]
    out = CSS
    for k, v in {"ACCENT": accent, "TINT": tint, "MUTED": MUTED, "INK": INK, "LINE": LINE}.items():
        out = out.replace(k, v)
    return out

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

# Numbers quoted in the text, all computed from the results files
err = test["actual"] - test[FINAL_MODEL]
mae = {name: (test["actual"] - test[col]).abs().mean() for name, col in
       {"model": FINAL_MODEL, "naive": "naive", "no_weather": "ridge_change_no_weather"}.items()}
mape = (err.abs() / test["actual"]).mean() * 100
held = haze[f"{FINAL_MODEL}_error"].between(latest.err_p10, latest.err_p90)
hz = haze[haze["group"].str.startswith("Haze")]
hz_err = hz[f"{FINAL_MODEL}_error"]

def n(x):
    return f"{x:,.0f}"

# ---------- Above the fold ----------

st.markdown(css(latest.tier), unsafe_allow_html=True)
st.title("URTI Demand Forecast", anchor=False)
st.markdown('<div class="subtitle">Acute upper respiratory infections · Singapore polyclinics · '
            'updated every Sunday</div>', unsafe_allow_html=True)

if latest.get("haze_alert", False):
    st.error(f"**Haze last week: PSI reached {latest.psi_last_week_max:.0f}.** Treat this forecast as a minimum. "
             f"In the 2026 haze it was too low by about {n(hz_err.mean())} patients a day.", icon="⚠️")

icon, word, action = TIERS[latest.tier]
wk = f"{latest.week_start:%-d} – {latest.week_end:%-d %b %Y}"
st.markdown(f"""
<div class="hero">
  <div class="hero-tier">{icon}&nbsp; {word}</div>
  <div class="hero-week">This week · {wk}</div>
  <div class="hero-num">{n(latest.forecast)}<span>patients a day expected</span></div>
  <div class="hero-range">Plan for up to <b>{n(latest.likely_high)}</b> &nbsp;·&nbsp; likely range
       {n(latest.likely_low)} – {n(latest.likely_high)}</div>
  <div class="hero-action">▶ {action}</div>
</div>
""", unsafe_allow_html=True)

diff = latest.forecast - latest.typical_week
cards = [
    (f"{'+' if diff >= 0 else '−'}{n(abs(diff))}", f"a day {'above' if diff >= 0 else 'below'} a typical week "
                                                   f"({n(latest.typical_week)})"),
    (n(latest.extra_weekly_visits), "extra patients this week"),
    (f"&#36;{latest.extra_cost / 1000:,.0f}k", "extra consultation cost this week"),
]
for col, (num, label) in zip(st.columns(3, gap="medium"), cards):
    col.markdown(f'<div class="kpi"><div class="kpi-num">{num}</div><div class="kpi-label">{label}</div></div>',
                 unsafe_allow_html=True)

st.write("")
st.info("**Reading this forecast:** it usually runs a little low and can miss the first week of a surge, so plan "
        "towards the top of the range. **During haze (PSI above 100), treat it as a minimum.**", icon="ℹ️")

# ---------- Details, one tab at a time ----------

t_hist, t_haze, t_rel, t_method = st.tabs(["History", "Haze case study", "How reliable is it?", "Method"])

with t_hist:
    c_from, c_naive = st.columns([3, 2])
    start = c_from.radio("Show", ["Last 12 months", "Since Sep 2025", "Since 2023"], index=0, horizontal=True,
                         label_visibility="collapsed")
    since = {"Last 12 months": latest.week_start - pd.Timedelta(days=365),
             "Since Sep 2025": pd.Timestamp("2025-09-01"), "Since 2023": pd.Timestamp("2023-01-01")}[start]
    show_naive = c_naive.checkbox("Compare with repeating the latest week", value=False)

    long = pd.concat([
        hist.rename(columns={"urti_cases": "value"}).assign(series="Actual")[["week_start", "week_end", "series", "value"]],
        *[fc.rename(columns={col: "value"}).assign(series=name)[["week_start", "week_end", "series", "value"]]
          for name, col in SERIES.items() if col != "actual"],
    ])
    long["mid"] = long["week_start"] + pd.Timedelta(days=3)
    view = long[(long.week_start >= since) & (show_naive | (long.series != NAIVE))]

    order = [s for s in SERIES if show_naive or s != NAIVE]
    color = alt.Color("series:N", scale=alt.Scale(domain=order, range=[COLORS[s] for s in order]),
                      legend=alt.Legend(title=None, orient="top", labelFontSize=14))
    x = alt.X("mid:T", title=None, axis=alt.Axis(labelFontSize=13))
    y = alt.Y("value:Q", title="patients a day", scale=alt.Scale(zero=False),
              axis=alt.Axis(labelFontSize=13, titleFontSize=14))

    shade = alt.Chart(pd.DataFrame({"a": [HAZE_START], "b": [HAZE_END]})).mark_rect(color=SHADE).encode(x="a:T", x2="b:T")
    lines = alt.Chart(view).mark_line(strokeWidth=2.5).encode(x=x, y=y, color=color)
    lo, hi = latest.err_p10, latest.err_p90
    band_df = fc[fc.week_start >= since].assign(mid=lambda d: d.week_start + pd.Timedelta(days=3),
                                                lo=lambda d: d[FINAL_MODEL] + lo, hi=lambda d: d[FINAL_MODEL] + hi)
    band = alt.Chart(band_df).mark_area(color=TEAL, opacity=0.15).encode(x="mid:T", y="lo:Q", y2="hi:Q")

    wide = view.pivot_table(index=["mid", "week_start", "week_end"], columns="series", values="value").reset_index()
    hover = alt.selection_point(fields=["mid"], nearest=True, on="pointerover", empty=False)
    tooltip = [alt.Tooltip("week_start:T", title="Week from", format="%d %b %Y")] + \
              [alt.Tooltip(field=s, type="quantitative", format=",.0f") for s in order if s in wide]
    rule = alt.Chart(wide).mark_rule(color="#898781").encode(
        x="mid:T", opacity=alt.condition(hover, alt.value(1), alt.value(0)), tooltip=tooltip).add_params(hover)
    points = alt.Chart(view).mark_point(filled=True, size=70).encode(
        x=x, y=y, color=color, opacity=alt.condition(hover, alt.value(1), alt.value(0))).transform_filter(hover)

    latest_pt = alt.Chart(pd.DataFrame({"mid": [latest.week_start + pd.Timedelta(days=3)], "value": [latest.forecast],
                                        "lo": [latest.likely_low], "hi": [latest.likely_high],
                                        "label": [f"This week {n(latest.forecast)}"]}))
    latest_range = latest_pt.mark_rule(color=TEAL, strokeWidth=3, opacity=0.6).encode(x="mid:T", y="lo:Q", y2="hi:Q")
    latest_mark = latest_pt.mark_point(shape="diamond", size=140, filled=True, color=TEAL).encode(
        x="mid:T", y="value:Q", tooltip=[alt.Tooltip("label:N", title="Latest"),
                                         alt.Tooltip("lo:Q", title="Likely from", format=",.0f"),
                                         alt.Tooltip("hi:Q", title="Likely to", format=",.0f")])
    latest_text = latest_pt.mark_text(align="left", dx=10, dy=-10, color=INK, fontSize=14, fontWeight="bold").encode(
        x="mid:T", y="value:Q", text="label:N")

    st.altair_chart((shade + band + lines + rule + points + latest_range + latest_mark + latest_text)
                    .properties(height=380), width="stretch", theme="streamlit")
    st.caption("Green band: likely range · grey shading: Sep–Oct 2026 haze · each past forecast used only the "
               "data available that Sunday.")

with t_haze:
    h1, h2 = st.columns([2, 3], gap="large")
    with h1:
        st.subheader("During haze, plan for more than the forecast", anchor=False)
        st.markdown(f"""
- **It can't see haze.** Air quality isn't an input: 2023–2025 had no haze to learn from.
- **In 2026 it was too low in {(hz_err > 0).sum()} of {len(hz_err)} haze weeks**, by about
  **{n(hz_err.mean())} patients a day**, around {hz_err.mean() / err.mean():.0f}× its usual shortfall.
- **Worst in the peak-haze week:** {n(hz_err.max())} a day too low.
- **So when PSI is above 100, treat it as a minimum.** An alert appears at the top of the page automatically.
""")
        st.caption("Why we can't be certain it was the haze: flu season overlapped, and MOH's Haze Subsidy Scheme "
                   "(12 Oct – 11 Nov) changed polyclinic fees mid-episode. MOH reported a ~25% rise in "
                   "haze-related polyclinic visits over the same period.")
    h2.image("docs/figures/haze_case_study.png", width="stretch")

with t_rel:
    r1, r2 = st.columns(2, gap="large")
    with r1:
        st.subheader("Day to day", anchor=False)
        st.markdown(f"""
- **Usually close:** typically off by about {mape:.0f}% ({n(mae['model'])} patients a day).
- **Leans a little low:** too low in about 2 of every 3 weeks, so plan towards the top of the range.
- **The range** held in 8 of 10 weeks in testing, and {held.sum()} of the {len(held)} weeks since (a period that
  included the haze).
- **Slow to spot a new surge:** URTI figures arrive 2 weeks late, so the first 1–2 weeks of a wave are often missed.
""")
    with r2:
        st.subheader("Warning about busy weeks", anchor=False)
        is_high = risk["actual_tier"] == "high"
        high_cut = latest.urti_high
        rows = {
            "This forecast": evaluate_high_tier(is_high, risk["forecast_tier"] == "high", risk[FINAL_MODEL]),
            "Repeating the latest week": evaluate_high_tier(is_high, test["naive"] > high_cut, test["naive"]),
        }
        perf = pd.DataFrame(rows).T
        perf["Busy weeks warned"] = perf.apply(lambda r: f"{r['caught']:.0f} of {r['high weeks']:.0f}", axis=1)
        perf["False alarms"] = perf["false alarms"].astype(int)
        perf["Right when it says high"] = (perf["precision"] * 100).round().astype(int).astype(str) + "%"
        st.dataframe(perf[["Busy weeks warned", "False alarms", "Right when it says high"]], width="stretch")
        st.caption(f"Tested over Sep 2025 – Aug 2026. A busy week is above {n(high_cut)} patients a day (the busiest "
                   "20% of normal weeks). The 14 busy weeks came in 3 waves, so treat these as a guide.")

with t_method:
    st.markdown(f"""
- **Data:** weekly polyclinic URTI figures from CDA's bulletin; NEA rainfall, temperature and humidity from
  data.gov.sg. Only published, aggregated data, no patient records.
- **Model:** ridge regression, refit every week. It predicts the change from the latest published week, using URTI
  from 2–3 weeks ago, weather from the past 2 weeks, the time of year and school holidays.
- **Tested the way it's used:** every past forecast used only data published by that Sunday. Over a full year it
  was off by {n(mae['model'])} a day on average, against {n(mae['naive'])} for repeating the latest published week
  ({(1 - mae['model'] / mae['naive']) * 100:.0f}% better). Without weather the same model did no better
  ({n(mae['no_weather'])}).
- **Weather link:** wetter, more humid and cooler weeks are followed 1–2 weeks later by more URTI: a modest
  association, not a cause.
- **Cost:** extra patients × \\${COST_PER_VISIT:.2f}, the full cost of a polyclinic consultation (non-resident fee);
  a subsidised citizen pays \\${CITIZEN_FEE:.2f} of it. Consultation only, so a rough minimum.
- **Limits:** counts visits, not infections; URTI is published 2 weeks late; one test year and one haze episode;
  the newest weeks are provisional until CDA's yearly file catches up.
""")

st.markdown(f'<div class="foot">Data: CDA Weekly Infectious Disease Bulletin · NEA via data.gov.sg · '
            f'<a href="{REPO}">Method, code and decisions on GitHub</a></div>', unsafe_allow_html=True)
