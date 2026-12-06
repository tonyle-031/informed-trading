"""Turn the raw ERCOT pulls in data/raw/ into one hour-by-hour game file per day.

Run from the project folder:  python build_game_data.py
Writes one CSV per day with 24 rows (one per delivery hour):
  game days (listed in days.py)  -> data/game/<YYYYMMDD>.csv   (what the game plays)
  every other day                -> data/train/<YYYYMMDD>.csv  (for training models)
Days within a day of a game day are skipped, so no model can peek at the game.

Columns
-------
hour              0..23 (hour starting, Central time)
da_price          day-ahead price at HB_NORTH ($/MWh). Public before the hour.
rt_price          average of the four 15-min real-time prices in the hour. This is
                  what every trade settles against. HIDDEN until the hour ends.
wind_fcst_dam     system wind forecast (STWPF, MW) as of the 10 AM day-ahead deadline
wind_fcst_latest  system wind forecast from the last report posted before the hour
wind_actual       actual system wind output (MW). Hidden until the hour ends.
solar_fcst_dam, solar_fcst_latest, solar_actual   same idea for solar
load_fcst_dam     system load forecast (MW) as of the day-ahead deadline
load_actual       actual system load (MW). Hidden until the hour ends.
public_fair       the public best guess of the hour's price (see PUBLIC FAIR VALUE)
v_low, v_high     the two price "scenarios" the Bayesian bot reasons over
prior_high        public probability of the high scenario, chosen so that
                  prior_high * v_high + (1 - prior_high) * v_low == public_fair

PUBLIC FAIR VALUE (tunable, see constants below)
  public_fair = da_price + PRICE_PER_GW_SHORTFALL * (wind shortfall in GW)
  where wind shortfall = wind_fcst_dam - wind_fcst_latest (positive = less wind than
  the day-ahead market expected, which pushes prices up).
"""

import glob
import os
import warnings

import numpy as np
import pandas as pd

import days as daylib

RAW = os.path.join("data", "raw")
OUT = os.path.join("data", "game")
TRAIN = os.path.join("data", "train")
TZ = "US/Central"
warnings.filterwarnings("ignore", category=DeprecationWarning)

# ---- tunable knobs -------------------------------------------------------
PRICE_PER_GW_SHORTFALL = 4.0  # $/MWh added to fair value per GW of wind shortfall
LOW_GAP_MIN, LOW_GAP_FRAC = 15.0, 0.4  # v_low = fair - max(15, 0.4*|fair|)
HIGH_GAP_MIN, HIGH_GAP_FRAC = 200.0, 3.0  # v_high = fair + max(200, 3*|fair|)
# ---------------------------------------------------------------------------

# Setting you to Central Time Zone.
def _ts(s):
    return pd.to_datetime(s, utc=True).dt.tz_convert(TZ)

def _read(tag, name):
    path = os.path.join(RAW, f"{tag}_{name}.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    return pd.read_csv(path)

def _vintage_value(df, col, interval_starts, cutoff_for):
    """For each interval start, take `col` from the latest report posted at or
    before cutoff_for(interval_start)."""
    out = []
    for t in interval_starts:
        cutoff = cutoff_for(t)
        rows = df[(df["Interval Start"] == t) & (df["Publish Time"] <= cutoff)]
        rows = rows.dropna(subset=[col])
        out.append(rows.sort_values("Publish Time")[col].iloc[-1] if len(rows) else np.nan)
    return out

def _actual_value(df, col, interval_starts):
    """Actual output: the latest report that has a non-null value for that hour."""
    out = []
    for t in interval_starts:
        rows = df[df["Interval Start"] == t].dropna(subset=[col])
        out.append(rows.sort_values("Publish Time")[col].iloc[-1] if len(rows) else np.nan)
    return out

# Data that represents where you exactly are in the day progression.
def build_day(tag):
    day = pd.Timestamp(f"{tag[:4]}-{tag[4:6]}-{tag[6:]}", tz=TZ)
    dam_deadline = day - pd.Timedelta(days=1) + pd.Timedelta(hours=10)

    da = _read(tag, "da_price")
    rt = _read(tag, "rt_price")
    for df in (da, rt):
        df["Interval Start"] = _ts(df["Interval Start"])

    hours = da.sort_values("Interval Start")["Interval Start"].tolist()
    if len(hours) != 24:
        print(f"  warning: {tag} has {len(hours)} day-ahead hours (DST day?)")

    g = pd.DataFrame({"interval_start": hours})
    g["hour"] = [t.hour for t in hours]
    g["da_price"] = da.sort_values("Interval Start")["SPP"].to_numpy()

    rt["hour_start"] = rt["Interval Start"].dt.floor("h")
    rt_hourly = rt.groupby("hour_start")["SPP"].mean()
    g["rt_price"] = [rt_hourly.get(t, np.nan) for t in hours]

    def before_hour(t):
        return t - pd.Timedelta(minutes=1)

    def at_deadline(_t):
        return dam_deadline

    # Wind and solar: many hourly vintages
    for name, fcst_col, act_col, prefix in [
        ("wind_vintages", "STWPF SYSTEM WIDE", "GEN SYSTEM WIDE", "wind"),
        ("solar_vintages", "STPPF SYSTEM WIDE", "GEN SYSTEM WIDE", "solar"),
    ]:
        try:
            df = _read(tag, name)
        except FileNotFoundError:
            print(f"  {tag}: no {name}, leaving {prefix} columns empty")
            g[[f"{prefix}_fcst_dam", f"{prefix}_fcst_latest", f"{prefix}_actual"]] = np.nan
            continue
        df["Interval Start"] = _ts(df["Interval Start"])
        df["Publish Time"] = _ts(df["Publish Time"])
        g[f"{prefix}_fcst_dam"] = _vintage_value(df, fcst_col, hours, at_deadline)
        g[f"{prefix}_fcst_latest"] = _vintage_value(df, fcst_col, hours, before_hour)
        g[f"{prefix}_actual"] = _actual_value(df, act_col, hours)

    # Load forecast at the deadline (use the model ERCOT flags as in use)
    # Tries to load in imported data from 2025, April 7th prices by the hour.
    try:
        lf = _read(tag, "load_fcst_dam_vintage")
        lf["Interval Start"] = _ts(lf["Interval Start"])
        if "In Use Flag" in lf.columns:
            in_use = lf[lf["In Use Flag"].astype(str).str.lower().isin(["true", "y", "1"])]
            if len(in_use):
                lf = in_use
        lf = lf.groupby("Interval Start")["System Total"].mean()
        g["load_fcst_dam"] = [lf.get(t, np.nan) for t in hours]
    except FileNotFoundError:
        g["load_fcst_dam"] = np.nan

    try:
        la = _read(tag, "load_actual")
        la["Interval Start"] = _ts(la["Interval Start"])
        la = la.set_index("Interval Start")["System Total"]
        g["load_actual"] = [la.get(t, np.nan) for t in hours]
    except FileNotFoundError:
        g["load_actual"] = np.nan

    # Public fair value and the two-scenario setup for the Bayesian bot
    shortfall_gw = ((g["wind_fcst_dam"] - g["wind_fcst_latest"]) / 1000.0).fillna(0.0)
    g["public_fair"] = g["da_price"] + PRICE_PER_GW_SHORTFALL * shortfall_gw
    low_gap = np.maximum(LOW_GAP_MIN, LOW_GAP_FRAC * g["public_fair"].abs())
    high_gap = np.maximum(HIGH_GAP_MIN, HIGH_GAP_FRAC * g["public_fair"].abs())
    g["v_low"] = g["public_fair"] - low_gap
    g["v_high"] = g["public_fair"] + high_gap
    g["prior_high"] = low_gap / (low_gap + high_gap)

    g = g.drop(columns=["interval_start"])
    g = g.round(2)
    g["prior_high"] = (low_gap / (low_gap + high_gap)).round(4)
    return g


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TRAIN, exist_ok=True)
    tags = sorted({os.path.basename(p).split("_")[0] for p in glob.glob(os.path.join(RAW, "*_da_price.csv"))})
    if not tags:
        print("No data/raw/*_da_price.csv files found. Run fetch_data.py first.")
        return
    for tag in tags:
        if daylib.is_game_day(tag):
            folder = OUT
        elif daylib.too_close(tag):
            print(f"{tag}: skipped, within {daylib.BUFFER_DAYS} day(s) of a game day (no peeking)")
            continue
        else:
            folder = TRAIN
        g = build_day(tag)
        path = os.path.join(folder, f"{tag}.csv")
        g.to_csv(path, index=False)
        spike = g.loc[g["rt_price"].idxmax()]
        print(
            f"{tag}: {len(g)} hours -> {path} | max RT ${spike.rt_price:,.0f} at hour {int(spike.hour)}"
            f" (DA ${spike.da_price:,.0f}) | missing values: {int(g.isna().sum().sum())}"
        )


if __name__ == "__main__":
    main()
