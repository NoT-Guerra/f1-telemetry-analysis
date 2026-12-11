"""Synthetic, fully deterministic data shaped like FastF1 frames.

The tests never touch the network: each fixture is built so the expected answer
(lap delta, degradation slope, pit loss) is known in closed form.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

LAP_LENGTH = 5000.0  # metres


def make_lap_telemetry(speed_scale: float = 1.0, hz: float = 4.0) -> pd.DataFrame:
    """One lap with a speed profile that dips into three 'corners'."""
    dist = np.linspace(0, LAP_LENGTH, 4000)
    speed_ms = 70 - 35 * np.exp(-(((dist[:, None] - [1200, 2600, 4100]) / 150) ** 2)).sum(1)
    speed_ms *= speed_scale
    dt = np.diff(dist) / ((speed_ms[1:] + speed_ms[:-1]) / 2)
    t = np.concatenate([[0], np.cumsum(dt)])
    # resample on a time grid like a real logger (and like FastF1's car data)
    grid = np.arange(0, t[-1], 1 / hz)
    d = np.interp(grid, t, dist)
    v = np.interp(grid, t, speed_ms) * 3.6
    braking = np.gradient(v) < -0.5
    return pd.DataFrame(
        {
            "Time": pd.to_timedelta(grid, unit="s"),
            "Distance": d,
            "Speed": v,
            "Throttle": np.where(braking, 0.0, 100.0),
            "Brake": braking,
            "nGear": np.clip((v // 45).astype(int) + 1, 1, 8),
            "RPM": 8000 + 30 * (v % 45),
            "DRS": np.zeros_like(v),
            "X": 1000 * np.cos(2 * np.pi * d / LAP_LENGTH),
            "Y": 1000 * np.sin(2 * np.pi * d / LAP_LENGTH),
        }
    )


@pytest.fixture
def telemetry_pair():
    return make_lap_telemetry(1.0), make_lap_telemetry(0.99)


TRUE_DEG = {"SOFT": 0.12, "MEDIUM": 0.07, "HARD": 0.04}
TRUE_BASE = {"SOFT": 81.0, "MEDIUM": 81.4, "HARD": 81.8}
TRUE_PIT_LOSS = 22.0
TOTAL_LAPS = 50


def make_race_laps(fuel_s_per_lap: float = 0.06, sc_lap: int | None = 30) -> pd.DataFrame:
    """Two-stop race for four drivers with known degradation and pit loss.

    Stints: SOFT laps 1-15, MEDIUM 16-32, HARD 33-50. The in-lap carries half of the
    pit loss and the out-lap the other half. Each driver has a constant pace offset.
    """
    rng = np.random.default_rng(0)
    plan = [("SOFT", 1, 15), ("MEDIUM", 16, 32), ("HARD", 33, TOTAL_LAPS)]
    rows = []
    for i, drv in enumerate(["AAA", "BBB", "CCC", "DDD"]):
        offset = 0.25 * i
        for stint, (comp, first, last) in enumerate(plan, start=1):
            for lap in range(first, last + 1):
                life = lap - first + 1
                fuel = fuel_s_per_lap * (TOTAL_LAPS - lap + 1)
                t = TRUE_BASE[comp] + TRUE_DEG[comp] * life + fuel + offset
                t += rng.normal(0, 0.03)
                status = "1"
                pit_in = pit_out = pd.NaT
                if lap == last and lap != TOTAL_LAPS:
                    t += TRUE_PIT_LOSS / 2
                    pit_in = pd.Timedelta(seconds=lap * 90)
                if lap == first and lap != 1:
                    t += TRUE_PIT_LOSS / 2
                    pit_out = pd.Timedelta(seconds=(lap - 1) * 90 + 20)
                if lap == 1:
                    t += 5
                if sc_lap is not None and lap in (sc_lap, sc_lap + 1):
                    status = "4"
                    t += 25
                rows.append(
                    {
                        "Driver": drv,
                        "LapNumber": float(lap),
                        "LapTime": pd.Timedelta(seconds=t),
                        "Stint": float(stint),
                        "Compound": comp,
                        "TyreLife": float(life),
                        "PitInTime": pit_in,
                        "PitOutTime": pit_out,
                        "TrackStatus": status,
                        "Deleted": False,
                    }
                )
    return pd.DataFrame(rows)


@pytest.fixture
def race_laps():
    return make_race_laps()
