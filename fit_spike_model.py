"""Fit a spike model for the Bayesian house from historical game days.

Run from the project folder:   python fit_spike_model.py
Needs:                         pip install scikit-learn
Reads:                         data/train/*.csv  (made by build_game_data.py)
                               NEVER the game days: see days.py. The script stops if any
                               game day (or a day next to one) sneaks into the training set,
                               and the saved model records its training days so the engine
                               can refuse a model that has seen a game day.
Writes:                        spike_model.json  (loaded by SpikeModel below)

What it learns
--------------
1. prior_high  = P(spike | public info), from a logistic regression.
2. v_high/v_low = how far a spike / normal hour typically lands from the public fair value
                  (offsets in $, measured from history).

Everything uses only information the house sees by the river: day-ahead price, wind and
load forecasts, hour, season, and last hour's real-time vs day-ahead gap. It never uses
actuals or this hour's rt_price as a feature.

Validation is leave-one-DAY-out, because hours inside a day are strongly correlated and a
random split would flatter the model. We report Brier score vs a base-rate baseline and a
reliability table (does "20%" mean 20%?).

You need many days (and a few dozen spike hours) for this to mean anything. With only the
three bundled days the script will tell you so and stop (use --force to fit anyway).
"""

import argparse
import glob
import json
import os

import numpy as np
import pandas as pd

import days as daylib
from main.build_game_data import PRICE_PER_GW_SHORTFALL
from engine import RIVER_MOMENTUM

TRAIN_DIR = os.path.join("data", "train")
OUT_PATH = "spike_model.json"
MIN_SPIKES = 20

FEATURES = ["shortfall_gw", "net_load_gw", "load_gw", "hour_sin", "hour_cos",
            "month_sin", "month_cos", "log_da", "prev_gap"]


# ---- data ---------------------------------------------------------------------------
def load_days(train_dir=TRAIN_DIR):
    frames = []
    for path in sorted(glob.glob(os.path.join(train_dir, "*.csv"))):
        tag = os.path.basename(path)[:-4]
        df = pd.read_csv(path).sort_values("hour").reset_index(drop=True)
        df["day"] = tag
        df["month"] = int(tag[4:6])
        df["prev_gap"] = (df.rt_price - df.da_price).shift(1).fillna(0.0)
        frames.append(df)
    if not frames:
        raise SystemExit("No training days in data/train/. Pull non-game days with fetch_data.py, "
                         "then run build_game_data.py.")
    daylib.assert_no_peeking([f.day.iloc[0] for f in frames])
    return pd.concat(frames, ignore_index=True)


def make_features(df):
    """Public-information features. Works on any DataFrame with the game-file columns
    plus `month` and `prev_gap` (last hour's RT - DA, 0 for hour 0)."""
    f = pd.DataFrame(index=df.index)
    wind_dam = df.wind_fcst_dam.fillna(0.0)
    wind_late = df.wind_fcst_latest.fillna(wind_dam)
    solar = df.get("solar_fcst_latest", pd.Series(0.0, index=df.index)).fillna(0.0)
    load = df.load_fcst_dam.fillna(df.load_fcst_dam.median() if df.load_fcst_dam.notna().any() else 0.0)
    f["shortfall_gw"] = (wind_dam - wind_late) / 1000.0
    f["load_gw"] = load / 1000.0
    f["net_load_gw"] = (load - wind_late - solar) / 1000.0   # scarcity signal
    f["hour_sin"] = np.sin(2 * np.pi * df.hour / 24)
    f["hour_cos"] = np.cos(2 * np.pi * df.hour / 24)
    f["month_sin"] = np.sin(2 * np.pi * df.month / 12)
    f["month_cos"] = np.cos(2 * np.pi * df.month / 12)
    f["log_da"] = np.log1p(df.da_price.clip(lower=0))
    f["prev_gap"] = df.prev_gap.clip(-50, 200)
    return f[FEATURES]


def public_fair(df):
    """Same public fair value the engine shows at the river."""
    shortfall = ((df.wind_fcst_dam - df.wind_fcst_latest) / 1000.0).fillna(0.0)
    return df.da_price + PRICE_PER_GW_SHORTFALL * shortfall + RIVER_MOMENTUM * df.prev_gap


def spike_label(df, spike_abs, spike_ratio):
    """Spike = RT beats DA by more than max(spike_abs, spike_ratio * |DA|)."""
    gap = df.rt_price - df.da_price
    return (gap > np.maximum(spike_abs, spike_ratio * df.da_price.abs())).astype(int)


# ---- model ----------------------------------------------------------------------------
def make_pipeline(C):
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline as mk
    from sklearn.preprocessing import StandardScaler
    return mk(StandardScaler(), LogisticRegression(C=C, max_iter=2000))


def reliability(y, p, bins=5):
    q = pd.qcut(pd.Series(p), q=bins, duplicates="drop")
    t = pd.DataFrame({"p": p, "y": y, "bin": q.values})
    return t.groupby("bin", observed=True).agg(n=("y", "size"), predicted=("p", "mean"),
                                              actual=("y", "mean")).round(3)


def cross_validate(X, y, groups, C):
    from sklearn.model_selection import LeaveOneGroupOut
    oof = np.full(len(y), np.nan)
    for tr, te in LeaveOneGroupOut().split(X, y, groups):
        if y.iloc[tr].nunique() < 2:          # no spikes in training days: fall back to base rate
            oof[te] = y.iloc[tr].mean()
            continue
        m = make_pipeline(C).fit(X.iloc[tr], y.iloc[tr])
        oof[te] = m.predict_proba(X.iloc[te])[:, 1]
    return oof


def brier(y, p):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


# ---- the drop-in the engine can use -------------------------------------------------------
class SpikeModel:
    """Loads spike_model.json and turns one hour's public info into (v_low, v_high, prior_high).

    Usage in engine.py (river street):
        model = SpikeModel.load()
        row_df = pd.DataFrame([{**r.to_dict(), "month": month, "prev_gap": prev_gap}])
        v_low, v_high, prior_high = model.scenarios(row_df, fair)
    """

    def __init__(self, spec):
        daylib.assert_no_peeking(spec.get("trained_on", {}).get("day_list", []), "this spike model")
        self.spec = spec

    @classmethod
    def load(cls, path=OUT_PATH):
        with open(path) as f:
            return cls(json.load(f))

    def prior_high(self, df):
        s = self.spec
        X = make_features(df)[s["features"]].to_numpy(float)
        z = (X - np.array(s["mean"])) / np.array(s["scale"])
        logit = z @ np.array(s["coef"]) + s["intercept"]
        return float(np.clip(1 / (1 + np.exp(-logit[0])), 0.005, 0.95))

    def scenarios(self, df, fair):
        p = self.prior_high(df)
        return fair + self.spec["low_offset"], fair + self.spec["high_offset"], p


# ---- main ---------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spike-abs", type=float, default=100.0, help="min $ gap of RT over DA to call a spike")
    ap.add_argument("--spike-ratio", type=float, default=2.0, help="...or this multiple of |DA|, whichever is bigger")
    ap.add_argument("--C", type=float, default=0.3, help="inverse regularization (smaller = simpler model)")
    ap.add_argument("--force", action="store_true", help="fit even with too few spikes/days")
    args = ap.parse_args()

    df = load_days()
    X, fair = make_features(df), public_fair(df)
    y = spike_label(df, args.spike_abs, args.spike_ratio)
    groups = df.day
    n_days, n_spikes = groups.nunique(), int(y.sum())
    print(f"{len(df)} hours, {n_days} days, {n_spikes} spike hours ({y.mean():.1%}). "
          f"Spike = RT - DA > max(${args.spike_abs:.0f}, {args.spike_ratio}x|DA|)")

    if (n_days < 5 or n_spikes < MIN_SPIKES) and not args.force:
        print(f"\nNot enough data to fit honestly (need >= 5 days and >= {MIN_SPIKES} spike hours).")
        print("Pull more days:  python fetch_data.py 2024-08-20 2024-01-16 ...  then "
              "python build_game_data.py. Mix seasons, include some spiky days, and skip the game days.")
        return

    # 1) honest out-of-day evaluation
    oof = cross_validate(X, y, groups, args.C)
    base = np.full(len(y), y.mean())
    print(f"\nLeave-one-day-out Brier score: model {brier(y, oof):.4f}   "
          f"base-rate baseline {brier(y, base):.4f}   (lower is better)")
    print("\nReliability (predicted vs actual spike rate, by bin):")
    print(reliability(y, oof).to_string())

    # 2) scenario sizes: how far spike / normal hours land from public fair value
    miss = df.rt_price - fair
    high_off = float(miss[y == 1].mean()) if n_spikes else 200.0
    low_off = float(miss[y == 0].mean())
    print(f"\nSpike hours land ${high_off:+,.1f} from public fair on average; "
          f"normal hours ${low_off:+,.1f}.")

    # 3) consistency: does p*v_high + (1-p)*v_low track the real price better than fair alone?
    implied = fair + oof * high_off + (1 - oof) * low_off
    print(f"Mean abs error vs RT, out of day:  fair alone ${np.abs(df.rt_price - fair).mean():,.2f}   "
          f"mixture ${np.abs(df.rt_price - implied).mean():,.2f}")

    # 4) final fit on everything, save
    model = make_pipeline(args.C).fit(X, y)
    scaler, lr = model.steps[0][1], model.steps[1][1]
    spec = {
        "features": FEATURES,
        "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
        "coef": lr.coef_[0].tolist(), "intercept": float(lr.intercept_[0]),
        "high_offset": high_off, "low_offset": low_off,
        "trained_on": {"days": int(n_days), "day_list": sorted(groups.unique().tolist()), "hours": int(len(df)), "spikes": n_spikes,
                       "spike_abs": args.spike_abs, "spike_ratio": args.spike_ratio, "C": args.C},
    }
    with open(OUT_PATH, "w") as f:
        json.dump(spec, f, indent=2)
    print(f"\nSaved {OUT_PATH}")
    print("Strongest drivers (standardized coefficients):")
    for name, c in sorted(zip(FEATURES, lr.coef_[0]), key=lambda t: -abs(t[1])):
        print(f"  {name:14s} {c:+.2f}")


if __name__ == "__main__":
    main()
