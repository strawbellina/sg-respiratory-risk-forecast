"""
Builds weekly_merged: one row per bulletin week (Sun-Sat) with URTI and weekly PSI and weather, keeping only weeks
where all 7 days have all four metrics. Used by the EDA notebook and by the haze rule (max_psi > 100, see
decisions.md). The model uses features.py instead, which doesn't drop weeks for missing PSI days.
Run from the repo root after extract_environment.py and notebook 01.
"""

import sqlite3

def build_weekly(conn):
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS weekly_merged")
    cur.execute("""
        CREATE TABLE weekly_merged AS
        SELECT
            u.week_start,
            u.week_end,
            u."Acute Upper Respiratory Tract infections" AS urti_cases,
            COUNT(w.date)                          AS n_days,
            ROUND(AVG(w.daily_avg_psi), 1)         AS avg_psi,
            MAX(w.daily_avg_psi)                   AS max_psi,
            ROUND(SUM(w.daily_total_rainfall), 2)  AS total_rainfall,
            ROUND(AVG(w.daily_avg_temp), 2)        AS avg_temp,
            ROUND(AVG(w.daily_avg_humidity), 2)    AS avg_humidity
        FROM urti_cases u
        JOIN weather_psi w
          ON w.date BETWEEN u.week_start AND u.week_end
        GROUP BY u.week_start, u.week_end
        HAVING COUNT(w.date) == 7
    """)
    conn.commit()

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    build_weekly(conn)
    print(conn.execute("SELECT COUNT(*), MIN(week_start), MAX(week_end) FROM weekly_merged").fetchone())
    conn.close()