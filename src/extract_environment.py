"""
Environment data extraction pipeline for the respiratory illness risk forecasting project.
"""

import sqlite3
import requests
import time
from datetime import date, timedelta
import os
from dotenv import load_dotenv
from pathlib import Path

# ---------- Config ----------

env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)
API_KEY = os.environ.get("DATA_GOV_SG_API_KEY")
REQUESTS_PER_10S = 12 if API_KEY else 6
MIN_INTERVAL = 10 / REQUESTS_PER_10S
print(f"Using API key: {bool(API_KEY)}, rate: {REQUESTS_PER_10S}/10s")

RAW_TABLES = {
    "raw_psi": "avg_psi",
    "raw_rainfall": "avg_rainfall",
    "raw_temperature": "avg_temp",
    "raw_humidity": "avg_humidity",
}

# ---------- Fetching ----------

def fetch_env_data(endpoint, query_date=None, max_retries=5):
    """Pull ALL pages of data from a data.gov.sg v2 real-time environment endpoint."""
    url = f"https://api-open.data.gov.sg/v2/real-time/api/{endpoint}"
    headers = {"x-api-key": API_KEY} if API_KEY else {}
    all_readings = []
    pagination_token = None

    while True:
        params = {}
        if query_date:
            params["date"] = query_date
        if pagination_token:
            params["paginationToken"] = pagination_token

        for attempt in range(max_retries):
            response = requests.get(url, params=params, headers=headers)
            if response.status_code == 429:
                wait = 10 * (attempt + 1)
                print(f"Rate limited, waiting {wait}s...")
                time.sleep(wait)
                continue
            response.raise_for_status()
            break
        else:
            raise Exception("Max retries exceeded due to rate limiting")

        time.sleep(MIN_INTERVAL)

        result = response.json()
        key = "readings" if "readings" in result["data"] else "items"
        all_readings.extend(result["data"].get(key, []))

        pagination_token = result["data"].get("paginationToken")
        if not pagination_token:
            break

    result["data"][key] = all_readings
    return result

# ---------- Extraction ----------

def extract_daily_psi(response):
    rows = []
    for entry in response["data"]["items"]:
        regional_psi = entry["readings"]["psi_twenty_four_hourly"]
        avg_psi = sum(regional_psi.values()) / len(regional_psi)
        rows.append({
            "date": entry["date"][:10],
            "timestamp": entry["timestamp"],
            "avg_psi": round(avg_psi, 1)
        })
    return rows

def _extract_station_rows(response, value_key):
    """Shared logic for rainfall/temperature/humidity."""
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
    return _extract_station_rows(response, "avg_rainfall")

def extract_temp_rows(response):
    return _extract_station_rows(response, "avg_temp")

def extract_humidity_rows(response):
    return _extract_station_rows(response, "avg_humidity")

# ---------- Storage setup (safe to rerun — never drops data) ----------

def create_tables(conn):
    cur = conn.cursor()
    for table, col in RAW_TABLES.items():
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {table} (
                date TEXT,
                timestamp TEXT,
                {col} REAL,
                PRIMARY KEY (date, timestamp)
            )
        """)
    conn.commit()

# ---------- Backfill (safe to interrupt + rerun, skips completed days) ----------

def backfill_metric(conn, endpoint, extract_fn, table_name, value_col, start_date, end_date):
    cur = conn.cursor()
    current = start_date
    while current <= end_date:
        date_str = current.strftime("%Y-%m-%d")

        cur.execute(f"SELECT 1 FROM {table_name} WHERE date = ? LIMIT 1", (date_str,))
        if cur.fetchone():
            print(f"{date_str}: already have data, skipping")
            current += timedelta(days=1)
            continue

        try:
            raw = fetch_env_data(endpoint, query_date=date_str)
            rows = extract_fn(raw)
            cur.executemany(
                f"INSERT OR IGNORE INTO {table_name} (date, timestamp, {value_col}) "
                f"VALUES (:date, :timestamp, :{value_col})",
                rows
            )
            conn.commit()
            print(f"{date_str}: {len(rows)} rows inserted")
        except Exception as e:
            print(f"{date_str}: failed — {e}")
        current += timedelta(days=1)

# ---------- Aggregation (always safe to rerun — rebuilds from raw_*) ----------

def build_aggregates(conn):
    cur = conn.cursor()

    cur.execute("DROP TABLE IF EXISTS daily_psi")
    cur.execute("""CREATE TABLE daily_psi AS
        SELECT date, ROUND(AVG(avg_psi), 1) AS daily_avg_psi
        FROM raw_psi GROUP BY date""")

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

# ---------- Main ----------

if __name__ == "__main__":
    conn = sqlite3.connect("data/environment.db")
    create_tables(conn)  # safe to call every run — CREATE TABLE IF NOT EXISTS only

    end_date = date(2026, 11, 25)
    start_date = date(2026, 9, 10)  # haze-period refresh; history from 2023-01-01 is already loaded

    # Uncomment whichever metrics to backfill
    # Already-completed dates are skipped automatically.
    # backfill_metric(conn, "rainfall", extract_rainfall_rows, "raw_rainfall", "avg_rainfall", start_date, end_date)
    # backfill_metric(conn, "air-temperature", extract_temp_rows, "raw_temperature", "avg_temp", start_date, end_date)
    # backfill_metric(conn, "relative-humidity", extract_humidity_rows, "raw_humidity", "avg_humidity", start_date, end_date)
    # backfill_metric(conn, "psi", extract_daily_psi, "raw_psi", "avg_psi", start_date, end_date)

    # Only rebuild aggregates once ALL 4 raw tables have full 365-day coverage,
    # otherwise the JOIN in weather_psi will silently drop any day missing from one table.
    build_aggregates(conn)
    
    conn.execute("SELECT COUNT(*) FROM weather_psi").fetchone()
    conn.close()