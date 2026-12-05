"""
Calendar features: seasonal terms and school closures per bulletin week (Sun-Sat).
School dates are from MOE's yearly press releases (primary/secondary calendar),
first built in notebooks/02-eda-weekly-data.ipynb.
"""

import numpy as np
import pandas as pd

# ---------- MOE school calendar ----------

HOLIDAY_RANGES = [
    # 2022 year-end break running into 2023 (school reopened Tue 3 Jan 2023)
    ("2022-11-19", "2023-01-02"),
    # 2023
    ("2023-03-11", "2023-03-19"),
    ("2023-05-27", "2023-06-25"),
    ("2023-09-02", "2023-09-10"),
    ("2023-11-18", "2023-12-31"),
    # 2024
    ("2024-03-09", "2024-03-17"),
    ("2024-05-25", "2024-06-23"),
    ("2024-08-31", "2024-09-08"),
    ("2024-11-16", "2024-12-31"),
    # 2025
    ("2025-03-15", "2025-03-23"),
    ("2025-05-31", "2025-06-29"),
    ("2025-09-06", "2025-09-14"),
    ("2025-11-22", "2026-01-01"),   # school reopened Fri 2 Jan 2026
    # 2026
    ("2026-03-14", "2026-03-23"),   # incl. 23 Mar day off in lieu
    ("2026-05-30", "2026-06-28"),
    ("2026-09-05", "2026-09-13"),
    ("2026-11-21", "2027-01-03"),   # year-end break (Term 4 ends Fri 20 Nov); school reopens Mon 4 Jan 2027
    # 2027 (MOE school calendar 2027; P2-6 start Tue 5 Jan, a day after P1, treated as reopening on 4 Jan)
    ("2027-03-13", "2027-03-21"),
    ("2027-05-29", "2027-06-27"),
    ("2027-09-04", "2027-09-12"),
    ("2027-11-20", "2027-12-31"),   # year-end break (Term 4 ends Fri 19 Nov)
]

SINGLE_DAYS = [
    # 2023
    "2023-01-23", "2023-01-24",     # Chinese New Year (+ day in lieu)
    "2023-04-07",                   # Good Friday
    "2023-04-24",                   # Hari Raya Puasa day off in lieu
    "2023-05-01",                   # Labour Day
    "2023-06-29",                   # Hari Raya Haji
    "2023-07-03",                   # Youth Day school holiday
    "2023-08-09", "2023-08-10",     # National Day + day after
    "2023-09-01",                   # Teachers' Day
    "2023-11-13",                   # Deepavali (in lieu)
    # 2024
    "2024-01-01",                   # New Year's Day
    "2024-02-12", "2024-02-13",     # Chinese New Year in lieu + school day off
    "2024-03-29",                   # Good Friday
    "2024-04-10",                   # Hari Raya Puasa
    "2024-05-01",                   # Labour Day
    "2024-05-22",                   # Vesak Day
    "2024-07-01",                   # Youth Day school holiday
    "2024-08-09",                   # National Day
    "2024-08-30",                   # Teachers' Day
    "2024-10-31",                   # Deepavali
    # 2025
    "2025-01-01",                   # New Year's Day
    "2025-01-29", "2025-01-30",     # Chinese New Year
    "2025-03-31",                   # Hari Raya Puasa
    "2025-04-18",                   # Good Friday
    "2025-05-01",                   # Labour Day
    "2025-05-12",                   # Vesak Day
    "2025-07-07",                   # Youth Day school holiday
    "2025-08-11",                   # National Day school holiday
    "2025-09-05",                   # Teachers' Day
    "2025-10-20",                   # Deepavali
    # 2026
    "2026-02-17", "2026-02-18",     # Chinese New Year
    "2026-04-03",                   # Good Friday
    "2026-05-01",                   # Labour Day
    "2026-05-27",                   # Hari Raya Haji
    "2026-07-06",                   # Youth Day school holiday
    "2026-08-10",                   # National Day day off in lieu
    "2026-09-04",                   # Teachers' Day
    "2026-11-09",                   # Deepavali day off in lieu (8 Nov is a Sunday)
    # 2027 (weekend holidays and those inside vacations change nothing, so only their weekday days off are listed;
    # Children's Day is primary-only and left out, as in earlier years)
    "2027-02-08", "2027-02-09",     # Chinese New Year public holiday in lieu + school day off in lieu
    "2027-03-10",                   # Hari Raya Puasa
    "2027-03-26",                   # Good Friday
    "2027-05-03",                   # Labour Day school day off in lieu (1 May is a Saturday)
    "2027-05-17",                   # Hari Raya Haji
    "2027-05-20",                   # Vesak Day
    "2027-07-05",                   # Youth Day school holiday
    "2027-08-09", "2027-08-10",     # National Day + day after
    "2027-09-03",                   # Teachers' Day
    "2027-10-28",                   # Deepavali
]

# Weeks outside this range get NaN rather than a silent 0.
# Extend both lists with MOE's 2028 calendar before using weeks after 31 Dec 2027.
CALENDAR_START = pd.Timestamp("2022-11-19")
CALENDAR_END = pd.Timestamp("2027-12-31")

CLOSED_DAYS = set(pd.to_datetime(SINGLE_DAYS))
for start, end in HOLIDAY_RANGES:
    CLOSED_DAYS |= set(pd.date_range(start, end))

# ---------- Features ----------

def school_closed_days(week_start):
    """Number of closed weekdays (0-5) in the 7 days from week_start."""
    days = pd.date_range(week_start, periods=7)
    if days[0] < CALENDAR_START or days[-1] > CALENDAR_END:
        return np.nan
    return sum(d in CLOSED_DAYS and d.weekday() < 5 for d in days)

def seasonal_terms(week_starts):
    """sin/cos of the week's position in the year, so late Dec and early Jan sit next to each other.
    Uses the mid-week day of year / 365.25 rather than ISO week number to avoid the 52/53-week jump."""
    week_starts = pd.DatetimeIndex(week_starts)
    angle = 2 * np.pi * (week_starts + pd.Timedelta(days=3)).dayofyear / 365.25
    return pd.DataFrame({"season_sin": np.sin(angle), "season_cos": np.cos(angle)}, index=week_starts)
