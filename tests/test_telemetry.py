import numpy as np
import pytest

from f1_telemetry.telemetry import (
    braking_zones,
    compare_telemetry,
    minisector_deltas,
    resample_on_distance,
)


def test_resample_keeps_grid_and_monotonic_time(telemetry_pair):
    tel, _ = telemetry_pair
    grid = np.arange(0, 4900, 10.0)
    r = resample_on_distance(tel, grid)
    assert len(r) == len(grid)
    assert np.all(np.diff(r["Time"]) > 0)
    assert set(r["nGear"].unique()) <= set(range(1, 9))


def test_resample_requires_columns(telemetry_pair):
    tel, _ = telemetry_pair
    with pytest.raises(ValueError):
        resample_on_distance(tel.drop(columns="Time"), np.arange(0, 100.0))


def test_delta_grows_for_slower_driver(telemetry_pair):
    fast, slow = telemetry_pair
    cmp = compare_telemetry(fast, slow, "FAS", "SLO")
    delta = cmp.traces["Delta"].to_numpy()
    assert delta[0] == pytest.approx(0, abs=1e-6)
    # 1 % slower everywhere -> gap grows to about 1 % of the lap time. Linear
    # interpolation of 4 Hz samples adds a few ms of noise in the corners.
    assert np.all(np.diff(delta) >= -5e-3)
    quarters = delta[np.linspace(0, len(delta) - 1, 5).astype(int)]
    assert np.all(np.diff(quarters) > 0)
    assert delta[-1] == pytest.approx(cmp.lap_time_a * 0.0101, rel=0.05)
    assert cmp.final_delta > 0


def test_minisectors_sum_to_lap_and_pick_faster(telemetry_pair):
    fast, slow = telemetry_pair
    cmp = compare_telemetry(fast, slow, "FAS", "SLO")
    minis = minisector_deltas(cmp, n_sectors=20)
    assert len(minis) == 20
    assert minis["GainA"].sum() == pytest.approx(cmp.traces["Delta"].iloc[-1], abs=1e-6)
    assert (minis["Faster"] == "FAS").all()


def test_braking_zones_found_at_corners(telemetry_pair):
    fast, slow = telemetry_pair
    cmp = compare_telemetry(fast, slow, "FAS", "SLO")
    zones = braking_zones(cmp.traces, "Brake_FAS")
    assert len(zones) == 3
    for apex, (_, z) in zip([1200, 2600, 4100], zones.iterrows(), strict=True):
        assert z["Start"] < apex + 50 and z["End"] > apex - 400
