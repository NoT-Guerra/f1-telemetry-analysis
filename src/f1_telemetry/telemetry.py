"""Two-driver lap telemetry comparison.

FastF1 telemetry is sampled in time, at slightly different instants for each car.
To compare two laps we resample both onto a shared distance grid and integrate the
time difference along the lap, which is how a race engineer reads a delta trace.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TRACE_CHANNELS = ("Speed", "Throttle", "Brake", "nGear", "RPM", "DRS")


@dataclass
class LapComparison:
    """Result of :func:`compare_laps`.

    ``traces`` has one row per distance sample with ``<channel>_<driver>`` columns
    and a ``Delta`` column: seconds that driver B is behind driver A at that point
    (positive = B slower).
    """

    driver_a: str
    driver_b: str
    traces: pd.DataFrame
    lap_time_a: float
    lap_time_b: float

    @property
    def final_delta(self) -> float:
        return self.lap_time_b - self.lap_time_a


def _to_seconds(values) -> np.ndarray:
    s = pd.Series(values)
    if pd.api.types.is_timedelta64_dtype(s):
        return s.dt.total_seconds().to_numpy(dtype=float)
    return s.to_numpy(dtype=float)


def resample_on_distance(tel: pd.DataFrame, grid: np.ndarray) -> pd.DataFrame:
    """Interpolate a single-lap telemetry frame onto ``grid`` (metres).

    ``tel`` needs ``Distance`` and ``Time`` (lap-relative). Continuous channels are
    linearly interpolated, discrete ones (gear, brake, DRS) take the nearest sample.
    """
    if "Distance" not in tel or "Time" not in tel:
        raise ValueError("telemetry needs 'Distance' and 'Time' columns")
    tel = tel.sort_values("Distance").drop_duplicates("Distance")
    dist = tel["Distance"].to_numpy(dtype=float)
    time = np.interp(grid, dist, _to_seconds(tel["Time"]))
    out = {"Distance": grid, "Time": time - time[0]}

    idx = np.clip(np.searchsorted(dist, grid), 0, len(dist) - 1)
    for ch in TRACE_CHANNELS:
        if ch not in tel:
            continue
        values = tel[ch].to_numpy()
        if ch in ("nGear", "Brake", "DRS"):
            out[ch] = values[idx].astype(float)
        else:
            out[ch] = np.interp(grid, dist, values.astype(float))
    return pd.DataFrame(out)


def compare_telemetry(
    tel_a: pd.DataFrame,
    tel_b: pd.DataFrame,
    driver_a: str = "A",
    driver_b: str = "B",
    step: float = 5.0,
) -> LapComparison:
    """Compare two single-lap telemetry frames on a common distance grid."""
    length = min(tel_a["Distance"].max(), tel_b["Distance"].max())
    grid = np.arange(0.0, length, step)
    ra = resample_on_distance(tel_a, grid)
    rb = resample_on_distance(tel_b, grid)

    traces = pd.DataFrame({"Distance": grid})
    for col in ra.columns.drop("Distance"):
        traces[f"{col}_{driver_a}"] = ra[col]
    for col in rb.columns.drop("Distance"):
        traces[f"{col}_{driver_b}"] = rb[col]
    traces["Delta"] = rb["Time"] - ra["Time"]

    return LapComparison(
        driver_a=driver_a,
        driver_b=driver_b,
        traces=traces,
        lap_time_a=float(_to_seconds(tel_a["Time"]).max()),
        lap_time_b=float(_to_seconds(tel_b["Time"]).max()),
    )


def compare_laps(lap_a, lap_b, step: float = 5.0) -> LapComparison:
    """Compare two FastF1 ``Lap`` objects (e.g. each driver's fastest lap).

    Car data is sampled at ~4 Hz and its clock is not the timing-loop clock, so the
    telemetry lap time can be off by a few hundredths. Each lap's time axis is
    scaled so that it ends on the official lap time: the gap trace then finishes on
    the real gap.
    """
    tels = []
    for lap in (lap_a, lap_b):
        # interpolate_edges adds samples exactly on the timing line at both ends
        tel = lap.get_car_data(interpolate_edges=True).add_distance()
        t = _to_seconds(tel["Time"])
        t = t - t[0]
        tel["Time"] = t * (lap["LapTime"].total_seconds() / t[-1])
        tels.append(tel)
    cmp = compare_telemetry(*tels, lap_a["Driver"], lap_b["Driver"], step=step)
    cmp.lap_time_a = lap_a["LapTime"].total_seconds()
    cmp.lap_time_b = lap_b["LapTime"].total_seconds()
    return cmp


def minisector_deltas(cmp: LapComparison, n_sectors: int = 25) -> pd.DataFrame:
    """Split the lap into ``n_sectors`` equal-length mini-sectors.

    Returns, per mini-sector, the time each driver spent in it, the gain of driver A
    (positive = A faster) and the faster driver's code.
    """
    tr = cmp.traces
    a, b = cmp.driver_a, cmp.driver_b
    edges = np.linspace(tr["Distance"].iloc[0], tr["Distance"].iloc[-1], n_sectors + 1)
    t_a = np.interp(edges, tr["Distance"], tr[f"Time_{a}"])
    t_b = np.interp(edges, tr["Distance"], tr[f"Time_{b}"])
    df = pd.DataFrame(
        {
            "MiniSector": np.arange(1, n_sectors + 1),
            "Start": edges[:-1],
            "End": edges[1:],
            f"Time_{a}": np.diff(t_a),
            f"Time_{b}": np.diff(t_b),
        }
    )
    df["GainA"] = df[f"Time_{b}"] - df[f"Time_{a}"]
    df["Faster"] = np.where(df["GainA"] >= 0, a, b)
    return df


def sector_deltas(lap_a, lap_b) -> pd.DataFrame:
    """Official sector times of two laps and the gap in each (B minus A, seconds)."""
    rows = []
    for i in (1, 2, 3):
        col = f"Sector{i}Time"
        ta = pd.Timedelta(lap_a[col]).total_seconds()
        tb = pd.Timedelta(lap_b[col]).total_seconds()
        rows.append({"Sector": f"S{i}", lap_a["Driver"]: ta, lap_b["Driver"]: tb, "Delta": tb - ta})
    return pd.DataFrame(rows)


def braking_zones(trace: pd.DataFrame, brake_col: str, min_length: float = 10.0) -> pd.DataFrame:
    """Find braking zones (start/end distance) from a resampled boolean brake channel."""
    on = trace[brake_col].to_numpy() > 0.5
    dist = trace["Distance"].to_numpy()
    edges = np.flatnonzero(np.diff(on.astype(int)))
    starts = list(edges[on[edges + 1]] + 1)
    ends = list(edges[~on[edges + 1]] + 1)
    if on[0]:
        starts.insert(0, 0)
    if on[-1]:
        ends.append(len(on) - 1)
    zones = [(dist[s], dist[e]) for s, e in zip(starts, ends, strict=False)]
    df = pd.DataFrame(zones, columns=["Start", "End"])
    return df[(df["End"] - df["Start"]) >= min_length].reset_index(drop=True)
