"""
Environment data extraction pipeline for the respiratory illness risk forecasting project.
"""

import sqlite3
# SQLite --> entire database is just a single file, good for solo projects
# extraction pipeline: API call -> clean rows -> SQLite staging table -> SQL aggregation -> SQL join
import requests
import time
from datetime import date, timedelta


# ---------- Fetching ----------

def fetch_env_data(endpoint, query_date=None, max_retries=5):
    """Pull ALL pages of data from a data.gov.sg v2 real-time environment endpoint,
    retrying with backoff if rate-limited (429)."""
    url = f"https://api-open.data.gov.sg/v2/real-time/api/{endpoint}"
    all_readings = []
    pagination_token = None

    while True:
        params = {}
        if query_date:
            params["date"] = query_date
        if pagination_token:
            params["paginationToken"] = pagination_token

        for attempt in range(max_retries):
            # sends http get request & result is stored in response
            response = requests.get(url, params=params)
            if response.status_code == 429:
                wait = 10 * (attempt + 1)
                print(f"Rate limited, waiting {wait}s...")
                time.sleep(wait)
                continue
            response.raise_for_status()
            break
        else:
            raise Exception("Max retries exceeded due to rate limiting")

        result = response.json()
        # PSI uses "items", station-based endpoints use "readings" — handle both
        key = "readings" if "readings" in result["data"] else "items"
        all_readings.extend(result["data"].get(key, []))

        pagination_token = result["data"].get("paginationToken")
        if not pagination_token:
            break  # no more pages, stop looping
        time.sleep(1)

    # rebuild a result object matching the original shape, but with all pages merged
    result["data"][key] = all_readings
    return result


# ---------- Extraction (raw response -> clean rows) ----------

# simplify it into clean rows
def extract_daily_psi(response):
    """Simplify raw PSI API response into one row per hour: date, hour, avg PSI across regions."""
    rows = []
    for entry in response["data"]["items"]:
        regional_psi = entry["readings"]["psi_twenty_four_hourly"]
        avg_psi = sum(regional_psi.values()) / len(regional_psi)
        rows.append({
            "date": entry["date"],
            "timestamp": entry["timestamp"],
            "avg_psi": round(avg_psi, 1)
        })
    return rows


def _extract_station_rows(response, value_key):
    """Shared logic for rainfall/temperature/humidity: one row per timestamp,
    avg across stations. (rainfall/temp/humidity all share this same station-based shape,
    so one function handles all three instead of copy-pasting it 3x)"""
    rows = []
    for entry in response["data"]["readings"]:
        timestamp = entry["timestamp"]
        station_values = [s["value"] for s in entry["data"]]
        avg_value = sum(station_values) / len(station_values)
        rows.append({
            "date": timestamp[:10],
            "timestamp": timestamp,
            value_key: round(avg_value, 2)
        })
    return rows


def extract_rainfall_rows(response):
    """Simplify raw rainfall response into one row per timestamp: date, timestamp, avg rainfall across stations."""
    return _extract_station_rows(response, "avg_rainfall")


def extract_temp_rows(response):
    """Simplify raw temperature response into one row per timestamp: date, timestamp, avg temp across stations."""
    return _extract_station_rows(response, "avg_temp")


def extract_humidity_rows(response):
    """Simplify raw humidity response into one row per timestamp: date, timestamp, avg humidity across stations."""
    return _extract_station_rows(response, "avg_humidity")


# ---------- Storage ----------

# connect (creates the file if it doesn't exist yet)
conn = sqlite3.connect("data/environment.db")
cur = conn.cursor()

# sqlite3.execute() doesn't actually understand Python, it just takes whatever string
# u give it and passes it along to SQLite's own SQL engine, which parses and runs it as a SQL command.

RAW_TABLES = {
    "raw_psi": "avg_psi",
    "raw_rainfall": "avg_rainfall",
    "raw_temperature": "avg_temp",
    "raw_humidity": "avg_humidity",
}

for table, col in RAW_TABLES.items():
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {table} (
            date TEXT,
            timestamp TEXT,
            {col} REAL,
            PRIMARY KEY (date, timestamp)
        )
    """)
    # added PRIMARY KEY (date, timestamp) above, so that it's unique
conn.commit()  # commit saves it to my db file permanently


def backfill_metric(endpoint, extract_fn, table_name, value_col, start_date, end_date):
    """Loop over a date range, fetch + extract + insert for one metric."""
    current = start_date
    while current <= end_date:
        date_str = current.strftime("%Y-%m-%d")
        try:
            raw = fetch_env_data(endpoint, query_date=date_str)
            rows = extract_fn(raw)
            # Inserts every dictionary in rows as a row into the table, in one batch
            cur.executemany(
                f"INSERT OR IGNORE INTO {table_name} (date, timestamp, {value_col}) "
                f"VALUES (:date, :timestamp, :{value_col})",
                rows
            )
            # fix: changed INSERT to INSERT OR IGNORE — skips rows that already exist instead of erroring or duplicating
            conn.commit()
            print(f"{date_str}: {len(rows)} rows inserted")
        except Exception as e:
            print(f"{date_str}: failed — {e}")
        current += timedelta(days=1)
        time.sleep(1.5)  # increased to be safer, 0.5 got rate-limited a lot


# ---------- Backfill (12-month window, fixed end date) ----------

# checked that it goes back at least a year back
# backfill dates 1 year back
end_date = date(2026, 9, 9)  # fix the end date for consistency 
start_date = end_date - timedelta(days=180)

# backfill the last 12 months of PSI
# PSI already backfilled successfully (366 days) -- leave commented, no pagination issue there
# backfill_metric("psi", extract_daily_psi, "raw_psi", "avg_psi", start_date, end_date)

# Rainfall/temperature/humidity had a pagination bug (only ~25/288 readings per day).
# Dropping and rebuilding them fresh with the fixed fetch_env_data before re-backfilling.
for table in ["raw_rainfall", "raw_temperature", "raw_humidity"]:
    cur.execute(f"DROP TABLE IF EXISTS {table}")
conn.commit()
for table, col in RAW_TABLES.items():
    if table != "raw_psi":
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {table} (
                date TEXT,
                timestamp TEXT,
                {col} REAL,
                PRIMARY KEY (date, timestamp)
            )
        """)
conn.commit()

backfill_metric("rainfall", extract_rainfall_rows, "raw_rainfall", "avg_rainfall", start_date, end_date)
backfill_metric("air-temperature", extract_temp_rows, "raw_temperature", "avg_temp", start_date, end_date)
backfill_metric("relative-humidity", extract_humidity_rows, "raw_humidity", "avg_humidity", start_date, end_date)


# ---------- Daily aggregation ----------

# now aggregate to one value per day using SQL & store it in db
# for new dates added, drop table and recreate
cur.execute("DROP TABLE IF EXISTS daily_psi")
cur.execute("""CREATE TABLE daily_psi AS
    SELECT date, ROUND(AVG(avg_psi), 1) AS daily_avg_psi
    FROM raw_psi GROUP BY date""")

# daily aggregate — SUM, not AVG, since rainfall is an amount per interval
cur.execute("DROP TABLE IF EXISTS daily_rainfall")
cur.execute("""CREATE TABLE daily_rainfall AS
    SELECT date, ROUND(SUM(avg_rainfall), 2) AS daily_total_rainfall
    FROM raw_rainfall GROUP BY date""")

cur.execute("DROP TABLE IF EXISTS daily_temperature")
cur.execute("""CREATE TABLE daily_temperature AS
    SELECT date, ROUND(AVG(avg_temp), 2) AS daily_avg_temp
    FROM raw_temperature GROUP BY date""")

cur.execute("DROP TABLE IF EXISTS daily_humidity")
cur.execute("""CREATE TABLE daily_humidity AS
    SELECT date, ROUND(AVG(avg_humidity), 2) AS daily_avg_humidity
    FROM raw_humidity GROUP BY date""")
conn.commit()


# ---------- Final combined table ----------

cur.execute("DROP TABLE IF EXISTS weather_psi")
cur.execute("""
    CREATE TABLE weather_psi AS
    SELECT p.date, p.daily_avg_psi, r.daily_total_rainfall, t.daily_avg_temp, h.daily_avg_humidity
    FROM daily_psi p
    JOIN daily_rainfall r ON p.date = r.date
    JOIN daily_temperature t ON p.date = t.date
    JOIN daily_humidity h ON p.date = h.date
""")
conn.commit()

print(cur.execute("SELECT COUNT(*) FROM weather_psi").fetchone())
print(cur.execute("SELECT * FROM weather_psi ORDER BY date DESC LIMIT 5").fetchall())

conn.close()