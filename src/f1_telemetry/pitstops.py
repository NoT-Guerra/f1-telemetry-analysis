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


def pit_stops(laps: pd.DataFrame, window: int = 5) -> pd.DataFrame:
    """Detect pit stops and estimate the time lost for each one.

    A stop is a lap with ``PitInTime`` followed by the same driver's lap with
    ``PitOutTime``. The reference pace is the median of the driver's green-flag laps
    within ``window`` laps of the stop (pit laps excluded).

    Columns: Driver, InLap, PitLaneS (pit entry line to exit line), InLapS, OutLapS,
    RefLapS, PitLossS, UnderNeutralisation, CompoundBefore, CompoundAfter.
    """
    df = laps.sort_values(["Driver", "LapNumber"]).copy()
    df["LapTimeS"] = _seconds(df["LapTime"])
    status = df["TrackStatus"] if "TrackStatus" in df else pd.Series("1", index=df.index)
    df["Neutralised"] = status.map(_neutralised)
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
            rows.append(
                {
                    "Driver": driver,
                    "InLap": int(lap_no),
                    "PitLaneS": float(lane.iloc[0]),
                    "InLapS": float(in_s),
                    "OutLapS": float(out_s),
                    "RefLapS": ref,
                    "PitLossS": float(in_s + out_s - 2 * ref),
                    "UnderNeutralisation": bool(
                        g.at[lap_no, "Neutralised"] or g.at[out_no, "Neutralised"]
                    ),
                    "CompoundBefore": g.at[lap_no, "Compound"] if "Compound" in g else None,
                    "CompoundAfter": g.at[out_no, "Compound"] if "Compound" in g else None,
                }
            )
    return pd.DataFrame(rows)


def typical_pit_loss(stops: pd.DataFrame) -> float:
    """Median green-flag pit loss in seconds (NaN if there were no green-flag stops)."""
    if stops.empty:
        return float("nan")
    green = stops[~stops["UnderNeutralisation"]]["PitLossS"].dropna()
    # Drop obvious outliers (slow stops, penalties served in the box).
    if len(green) >= 4:
        q1, q3 = green.quantile([0.25, 0.75])
        green = green[green <= q3 + 1.5 * (q3 - q1)]
    return float(green.median()) if len(green) else float("nan")
