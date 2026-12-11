import numpy as np
import pandas as pd
import pytest

from f1_telemetry.tyres import (
    FuelModel,
    add_fuel_corrected,
    clean_laps,
    degradation_by_compound,
    stint_summary,
)

from conftest import TOTAL_LAPS, TRUE_BASE, TRUE_DEG, make_race_laps

# conftest uses 0.06 s/lap of fuel effect: 100 kg * 0.03 s/kg spread over 50 laps
FUEL = FuelModel(start_fuel_kg=100.0, seconds_per_kg=0.03)


def test_clean_laps_drops_pit_sc_and_first_lap(race_laps):
    clean = clean_laps(race_laps)
    assert (clean["LapNumber"] > 1).all()
    assert clean["PitInTime"].isna().all() and clean["PitOutTime"].isna().all()
    assert not clean["LapNumber"].isin([30, 31]).any()
    assert "LapTimeS" in clean


def test_clean_laps_drops_slow_outliers(race_laps):
    laps = race_laps.copy()
    laps.loc[laps.index[20], "LapTime"] = pd.Timedelta(seconds=200)
    clean = clean_laps(laps)
    assert clean["LapTimeS"].max() < 100


def test_fuel_model():
    assert FUEL.fuel_on_board(1, 50) == pytest.approx(100)
    assert FUEL.fuel_on_board(51, 50) == pytest.approx(0)
    assert FUEL.correction(26, 50) == pytest.approx(1.5)


def test_degradation_recovers_true_slopes(race_laps):
    clean = add_fuel_corrected(clean_laps(race_laps), TOTAL_LAPS, FUEL)
    deg = degradation_by_compound(clean)
    assert list(deg["Compound"]) == ["SOFT", "MEDIUM", "HARD"]
    for _, r in deg.iterrows():
        assert r["DegSPerLap"] == pytest.approx(TRUE_DEG[r["Compound"]], abs=0.01)
        # base pace = true base + median driver offset + residual fuel term (one lap)
        assert r["BaseLapS"] == pytest.approx(TRUE_BASE[r["Compound"]] + 0.375, abs=0.15)
        assert r["Stints"] == 4


def test_without_fuel_correction_deg_is_underestimated(race_laps):
    raw = clean_laps(race_laps)
    deg = degradation_by_compound(raw).set_index("Compound")
    assert deg.loc["HARD", "DegSPerLap"] < TRUE_DEG["HARD"] - 0.04


def test_stint_summary(race_laps):
    clean = add_fuel_corrected(clean_laps(race_laps), TOTAL_LAPS, FUEL)
    s = stint_summary(clean)
    assert len(s) == 12
    soft = s[s["Compound"] == "SOFT"]
    assert np.allclose(soft["DegSPerLap"], TRUE_DEG["SOFT"], atol=0.02)


def test_no_track_status_column_is_fine():
    laps = make_race_laps(sc_lap=None).drop(columns="TrackStatus")
    assert len(clean_laps(laps)) > 0


def test_fuel_model_for_season():
    assert FuelModel.for_season(2025).start_fuel_kg == 100.0
    assert FuelModel.for_season(2026).start_fuel_kg == 70.0


def test_degradation_of_no_laps_is_empty(race_laps):
    assert degradation_by_compound(race_laps.iloc[0:0].assign(LapTimeS=[])).empty
