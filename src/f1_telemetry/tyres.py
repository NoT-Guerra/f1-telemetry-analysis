"""Tyre degradation from race laps.

Pipeline: pick representative ("clean") laps, remove the fuel-mass effect, then fit
lap time against tyre age. The per-compound model uses a common slope with a
separate intercept for every stint, so the different pace of each car and driver
does not leak into the degradation estimate.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Track status codes from the F1 timing feed.
# 1 green, 2 yellow, 4 safety car, 5 red flag, 6 VSC deployed, 7 VSC ending.
NEUTRALISED_STATUS = ("4", "5", "6", "7")

DRY_COMPOUNDS = ("SOFT", "MEDIUM", "HARD")


@dataclass(frozen=True)
class FuelModel:
    """Linear fuel-burn model used to correct lap times.

    Defaults are typical public figures: about 100 kg at the start and ~0.03 s of
    lap time per kg of fuel. They are deliberately exposed so they can be tuned.
    """

    start_fuel_kg: float = 100.0
    seconds_per_kg: float = 0.03

    @classmethod
    def for_season(cls, year: int) -> FuelModel:
        """Default model for a season.

        Until 2025 cars could carry up to 110 kg and typically started with ~100 kg.
        From 2026 the regulations limit fuel by energy, which allows roughly 70 kg
        per race, so the starting load is lower.
        """
        return cls(start_fuel_kg=70.0) if year >= 2026 else cls()

    def fuel_on_board(self, lap_number, total_laps: int):
        lap = np.asarray(lap_number, dtype=float)
        burned = self.start_fuel_kg * (lap - 1) / total_laps
        return np.clip(self.start_fuel_kg - burned, 0.0, None)

    def correction(self, lap_number, total_laps: int):
        """Seconds to subtract from a lap time to get an 'empty tank' lap time."""
        return self.seconds_per_kg * self.fuel_on_board(lap_number, total_laps)


def _seconds(col: pd.Series) -> pd.Series:
    if pd.api.types.is_timedelta64_dtype(col):
        return col.dt.total_seconds()
    return col.astype(float)


def _neutralised(status) -> bool:
    if status is None or (isinstance(status, float) and np.isnan(status)):
        return False
    return any(code in str(status) for code in NEUTRALISED_STATUS)


def clean_laps(laps: pd.DataFrame, max_ratio: float = 1.07) -> pd.DataFrame:
    """Keep laps that represent the car's real pace.

    Removed: lap 1, in-laps and out-laps, laps under SC/VSC/red flag, deleted laps,
    laps without a time, and anything slower than ``max_ratio`` x the driver's median.
    Adds a ``LapTimeS`` column (seconds).
    """
    df = laps.copy()
    df["LapTimeS"] = _seconds(df["LapTime"])
    mask = df["LapTimeS"].notna() & (df["LapNumber"] > 1)
    if "PitInTime" in df:
        mask &= df["PitInTime"].isna()
    if "PitOutTime" in df:
        mask &= df["PitOutTime"].isna()
    if "TrackStatus" in df:
        mask &= ~df["TrackStatus"].map(_neutralised)
    if "Deleted" in df:
        mask &= ~df["Deleted"].fillna(False).astype(bool)
    df = df[mask]

    median = df.groupby("Driver")["LapTimeS"].transform("median")
    return df[df["LapTimeS"] <= median * max_ratio].copy()


def add_fuel_corrected(
    laps: pd.DataFrame, total_laps: int, fuel: FuelModel | None = None
) -> pd.DataFrame:
    """Add ``FuelCorrectedS``: lap time with the fuel-mass effect removed."""
    fuel = fuel or FuelModel()
    df = laps.copy()
    if "LapTimeS" not in df:
        df["LapTimeS"] = _seconds(df["LapTime"])
    df["FuelCorrectedS"] = df["LapTimeS"] - fuel.correction(df["LapNumber"], total_laps)
    return df


def stint_summary(laps: pd.DataFrame) -> pd.DataFrame:
    """One row per driver stint: compound, laps, tyre age range and linear deg slope."""
    value = "FuelCorrectedS" if "FuelCorrectedS" in laps else "LapTimeS"
    rows = []
    for (driver, stint), g in laps.groupby(["Driver", "Stint"]):
        slope = np.nan
        if len(g) >= 4 and g["TyreLife"].nunique() > 1:
            slope = np.polyfit(g["TyreLife"].astype(float), g[value], 1)[0]
        rows.append(
            {
                "Driver": driver,
                "Stint": int(stint),
                "Compound": g["Compound"].iloc[0],
                "Laps": len(g),
                "FirstLap": int(g["LapNumber"].min()),
                "LastLap": int(g["LapNumber"].max()),
                "TyreLifeStart": int(g["TyreLife"].min()),
                "TyreLifeEnd": int(g["TyreLife"].max()),
                "MedianLapS": float(g["LapTimeS"].median()),
                "DegSPerLap": float(slope),
            }
        )
    return pd.DataFrame(rows)


def degradation_by_compound(laps: pd.DataFrame, min_laps: int = 4) -> pd.DataFrame:
    """Pooled degradation per compound (fixed-effects regression).

    For each compound, lap times and tyre ages are de-meaned within each driver
    stint and a single slope is fitted on the pooled data. ``BaseLapS`` is the
    median stint intercept, i.e. the fuel-corrected lap time on a new tyre.
    """
    value = "FuelCorrectedS" if "FuelCorrectedS" in laps else "LapTimeS"
    rows = []
    for compound, comp in laps.groupby("Compound"):
        groups = [g for _, g in comp.groupby(["Driver", "Stint"]) if len(g) >= min_laps]
        if not groups:
            continue
        xs, ys, intercept_parts = [], [], []
        for g in groups:
            x = g["TyreLife"].to_numpy(dtype=float)
            y = g[value].to_numpy(dtype=float)
            xs.append(x - x.mean())
            ys.append(y - y.mean())
            intercept_parts.append((x.mean(), y.mean()))
        x_all, y_all = np.concatenate(xs), np.concatenate(ys)
        denom = float(np.sum(x_all**2))
        if denom == 0:
            continue
        slope = float(np.sum(x_all * y_all) / denom)
        resid = y_all - slope * x_all
        dof = max(len(x_all) - len(groups) - 1, 1)
        stderr = float(np.sqrt(np.sum(resid**2) / dof / denom))
        intercepts = [ym - slope * xm for xm, ym in intercept_parts]
        rows.append(
            {
                "Compound": compound,
                "DegSPerLap": slope,
                "DegStdErr": stderr,
                "BaseLapS": float(np.median(intercepts)),
                "Stints": len(groups),
                "Laps": int(len(x_all)),
            }
        )
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    order = {c: i for i, c in enumerate(DRY_COMPOUNDS)}
    return out.sort_values("Compound", key=lambda s: s.map(order).fillna(99)).reset_index(drop=True)
