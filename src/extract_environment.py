import sqlite3
import requests

def fetch_env_data(endpoint, query_date=None):
    """Pull data from a data.gov.sg v2 real-time environment endpoint."""
    url = f"https://api-open.data.gov.sg/v2/real-time/api/{endpoint}"
    # endpoint is replaced with whatever u pass into the function 
    params = {}
    if query_date:
        params["date"] = query_date

    response = requests.get(url, params=params)
    response.raise_for_status()
    return response.json()

# fetch PSI data
psi_data = fetch_env_data("psi", query_date="2026-08-30")

# NEW: simplify it into clean rows
def extract_daily_psi(psi_response):
    """Simplify raw PSI API response into one row per hour: date, hour, avg PSI across regions."""
    rows = []
    for entry in psi_response["data"]["items"]:
        regional_psi = entry["readings"]["psi_twenty_four_hourly"]
        avg_psi = sum(regional_psi.values()) / len(regional_psi)
        rows.append({
            "date": entry["date"],
            "timestamp": entry["timestamp"],
            "avg_psi": round(avg_psi, 1)
        })
    return rows

daily_rows = extract_daily_psi(psi_data)
for row in daily_rows:
    print(row)

# connect (creates the file if it doesn't exist yet)
conn = sqlite3.connect("data/environment.db")
cur = conn.cursor()

# create a staging table for raw hourly PSI readings
cur.execute("""
CREATE TABLE IF NOT EXISTS raw_psi (
    date TEXT,
    timestamp TEXT,
    avg_psi REAL,
    PRIMARY KEY (date, timestamp)
)
""")
# FIX 2: added PRIMARY KEY (date, timestamp) above, so duplicate
# hourly readings can't be inserted twice

# insert the hourly rows you already extracted
cur.executemany(
    "INSERT OR IGNORE INTO raw_psi (date, timestamp, avg_psi) VALUES (:date, :timestamp, :avg_psi)",
    daily_rows
)
# FIX 2: changed INSERT to INSERT OR IGNORE — skips rows that already
# exist instead of erroring or duplicating
conn.commit()

# now aggregate to one value per day using SQL, not pandas
daily_psi = cur.execute("""
    SELECT date, ROUND(AVG(avg_psi), 1) AS daily_avg_psi
    FROM raw_psi
    GROUP BY date
""").fetchall()

print(daily_psi)

conn.close()
