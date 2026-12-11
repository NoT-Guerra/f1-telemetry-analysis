"""Pit stops and the race time they cost.

Pit loss is measured the way strategists use it: the extra time of the in-lap plus
the out-lap compared with two of the driver's normal laps around the stop. That
number already contains the pit-lane speed limit, the stationary time and the
slow first lap on cold tyres, so it can be plugged directly into a strategy model.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .tyres import _neutralised, _seconds

# A stop whose pit-lane time exceeds the race median by this much was slow
# (wheel problem, unsafe-release hold, time penalty) and is not representative.
SLOW_STOP_MARGIN_S = 5.0
# Fewer representative stops than this and the race gives no reliable pit loss.
MIN_STOPS = 3


def pit_stops(laps: pd.DataFrame, window: int = 5) -> pd.DataFrame:
    """Detect pit stops and estimate the time lost for each one.

    A stop is a lap with ``PitInTime`` followed by the same driver's lap with
    ``PitOutTime``. The reference pace is the median of the driver's green-flag laps
    within ``window`` laps of the stop (pit laps excluded).

    Columns: Driver, InLap, PitLaneS (pit entry line to exit line), InLapS, OutLapS,
    RefLapS, PitLossS, UnderNeutralisation, Representative, Note, CompoundBefore,
    CompoundAfter.

    ``UnderNeutralisation`` is true when SC/VSC/red flag was out on the lap before,
    during or after the stop (a stop just before a Safety Car is also distorted).
    ``Representative`` marks the stops a strategy model should learn from: not
    neutralised, no yellow flag on the in/out lap, not on lap 1, and a normal time
    in the pit lane (not a slow stop or a penalty served in the box).
    """
    df = laps.sort_values(["Driver", "LapNumber"]).copy()
    df["LapTimeS"] = _seconds(df["LapTime"])
    status = df["TrackStatus"] if "TrackStatus" in df else pd.Series("1", index=df.index)
    df["Neutralised"] = status.map(_neutralised)
    df["Yellow"] = status.astype(str).str.contains("2")
    df["IsPitLap"] = df["PitInTime"].notna() | df["PitOutTime"].notna()

    rows = []
    for driver, g in df.groupby("Driver"):
        g = g.set_index("LapNumber")
        for lap_no in g.index[g["PitInTime"].notna()]:
            out_no = lap_no + 1
            if out_no not in g.index or pd.isna(g.at[out_no, "PitOutTime"]):
                continue  # retirement in the pits or missing data
            near = g[(abs(g.index - lap_no) <= window) & ~g["IsPitLap"] & ~g["Neutralised"]]
            near = near[near.index > 1]
            ref = float(near["LapTimeS"].median()) if len(near) else np.nan
            in_s, out_s = g.at[lap_no, "LapTimeS"], g.at[out_no, "LapTimeS"]
            lane = _seconds(pd.Series([g.at[out_no, "PitOutTime"] - g.at[lap_no, "PitInTime"]]))
            around = [n for n in (lap_no - 1, lap_no, out_no, out_no + 1) if n in g.index]
            rows.append(
                {
                    "Driver": driver,
                    "InLap": int(lap_no),
                    "PitLaneS": float(lane.iloc[0]),
                    "InLapS": float(in_s),
                    "OutLapS": float(out_s),
                    "RefLapS": ref,
                    "PitLossS": float(in_s + out_s - 2 * ref),
                    "UnderNeutralisation": bool(g.loc[around, "Neutralised"].any()),
                    "Yellow": bool(g.at[lap_no, "Yellow"] or g.at[out_no, "Yellow"]),
                    "CompoundBefore": g.at[lap_no, "Compound"] if "Compound" in g else None,
                    "CompoundAfter": g.at[out_no, "Compound"] if "Compound" in g else None,
                }
            )
    stops = pd.DataFrame(rows)
    if stops.empty:
        return stops
    lane_median = stops.loc[~stops["UnderNeutralisation"], "PitLaneS"].median()
    if np.isnan(lane_median):
        lane_median = stops["PitLaneS"].median()
    notes = []
    for _, r in stops.iterrows():
        if r["UnderNeutralisation"]:
            notes.append("SC/VSC")
        elif r["InLap"] == 1:
            notes.append("lap 1")
        elif r["PitLaneS"] > lane_median + SLOW_STOP_MARGIN_S:
            notes.append("slow stop or penalty")
        elif r["Yellow"]:
            notes.append("yellow flag")
        else:
            notes.append("")
    stops["Note"] = notes
    stops["Representative"] = stops["Note"].eq("") & stops["PitLossS"].notna()
    return stops.drop(columns="Yellow")


def typical_pit_loss(stops: pd.DataFrame, min_stops: int = MIN_STOPS) -> float:
    """Median pit loss of representative stops, in seconds.

    NaN when the race has fewer than ``min_stops`` representative stops (e.g. most
    teams stopped under a Safety Car), because one or two stops are not enough to
    tell a normal stop from a disturbed one.
    """
    if stops.empty:
        return float("nan")
    if "Representative" in stops:
        good = stops.loc[stops["Representative"], "PitLossS"].dropna()
    else:
        good = stops.loc[~stops["UnderNeutralisation"], "PitLossS"].dropna()
    if len(good) >= 4:  # remaining outliers: traffic on the out-lap, etc.
        q1, q3 = good.quantile([0.25, 0.75])
        good = good[good <= q3 + 1.5 * (q3 - q1)]
    return float(good.median()) if len(good) >= min_stops else float("nan")
