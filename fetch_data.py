"""Pull ERCOT data for the game days and save to data/raw/.

Run from the project folder:
    python fetch_data.py                          # the default game days
    python fetch_data.py 2024-08-20 2025-01-05    # any days you like (YYYY-MM-DD)
Then run  python build_game_data.py  to turn the raw files into game days.

Days already in data/raw/ are skipped (delete their files to re-pull). ERCOT rate-limits
fast calls, so the script waits a few seconds between requests: a day takes about a minute.
Needs .env with ERCOT_API_USERNAME, ERCOT_API_PASSWORD, ERCOT_PUBLIC_API_SUBSCRIPTION_KEY.
"""

import os
import sys
import time
import traceback

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

import gridstatus  # noqa: E402
from gridstatus.ercot_api.ercot_api import ErcotAPI  # noqa: E402

HUB = "HB_NORTH"
DEFAULT_DAYS = ["2025-04-06", "2025-04-07", "2026-08-23"]
DAYS = sys.argv[1:] or DEFAULT_DAYS
PAUSE = 8  # seconds between API calls (ERCOT returns HTTP 429 if you go faster)

OUT = os.path.join("data", "raw")
os.makedirs(OUT, exist_ok=True)

api = ErcotAPI()
results = []


def save(df, name):
    path = os.path.join(OUT, f"{name}.csv")
    df.to_csv(path, index=False)
    results.append((name, "OK", len(df)))
    print(f"  saved {path} ({len(df)} rows)")


def attempt(name, fn):
    print(f"-> {name}")
    time.sleep(PAUSE)
    try:
        df = fn()
        if df is None or len(df) == 0:
            results.append((name, "EMPTY", 0))
            print("  empty")
            return None
        save(df, name)
        return df
    except Exception as exc:  # keep going on failure
        results.append((name, f"FAIL: {type(exc).__name__}: {str(exc)[:120]}", 0))
        traceback.print_exc(limit=1)
        return None


def hub_only(df):
    if "Location" in df.columns:
        return df[df["Location"] == HUB].reset_index(drop=True)
    return df


for day in DAYS:
    try:
        d = pd.Timestamp(day)
    except ValueError:
        print(f"Skipping '{day}': use YYYY-MM-DD")
        continue
    day = d.strftime("%Y-%m-%d")
    if os.path.exists(os.path.join(OUT, f"{day.replace('-', '')}_da_price.csv")):
        print(f"{day}: already in {OUT}, skipping")
        continue
    nxt = d + pd.Timedelta(days=1)
    prev = d - pd.Timedelta(days=1)
    tag = day.replace("-", "")

    # Prices for the delivery day
    attempt(f"{tag}_da_price", lambda: hub_only(api.get_spp_day_ahead_hourly(d, nxt)))
    attempt(f"{tag}_rt_price", lambda: hub_only(api.get_spp_real_time_15_min(d, nxt)))

    # Forecast vintages: every hourly report posted from 8 AM the day before
    # through 2 AM the day after. Includes the vintage at the 10 AM DAM deadline,
    # intraday updates, and actuals for the day.
    start = prev + pd.Timedelta(hours=8)
    end = nxt + pd.Timedelta(hours=2)
    attempt(f"{tag}_wind_vintages", lambda: api.get_wind_actual_and_forecast_hourly(start, end))
    attempt(f"{tag}_solar_vintages", lambda: api.get_solar_actual_and_forecast_hourly(start, end))
    # Load forecast: just the reports posted in the hour before the DAM deadline
    attempt(
        f"{tag}_load_fcst_dam_vintage",
        lambda: api.get_load_forecast_by_model(
            prev + pd.Timedelta(hours=9), prev + pd.Timedelta(hours=10)
        ),
    )
    # Actual load by weather zone for the day
    attempt(f"{tag}_load_actual", lambda: api.get_load_by_weather_zone(d, nxt))

print("\n=== SUMMARY ===")
for name, status, n in results:
    print(f"{name:35s} {status}  rows={n}")
