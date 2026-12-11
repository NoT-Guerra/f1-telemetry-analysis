import pytest

from f1_telemetry.pitstops import pit_stops, typical_pit_loss

from conftest import TRUE_PIT_LOSS, make_race_laps


def test_detects_every_stop(race_laps):
    stops = pit_stops(race_laps)
    assert len(stops) == 8  # 4 drivers x 2 stops
    assert set(stops["InLap"]) == {15, 32}
    assert set(zip(stops["CompoundBefore"], stops["CompoundAfter"], strict=True)) == {
        ("SOFT", "MEDIUM"),
        ("MEDIUM", "HARD"),
    }
    assert (stops["PitLaneS"] == 20).all()


def test_pit_loss_close_to_truth(race_laps):
    stops = pit_stops(race_laps)
    # reference laps straddle a tyre change, so allow ~1 s of model error
    assert typical_pit_loss(stops) == pytest.approx(TRUE_PIT_LOSS, abs=1.0)


def test_stop_under_safety_car_is_flagged_and_excluded():
    laps = make_race_laps(sc_lap=32)  # SC on the second in-lap
    stops = pit_stops(laps)
    flagged = stops[stops["UnderNeutralisation"]]
    assert set(flagged["InLap"]) == {32}
    assert typical_pit_loss(stops) == pytest.approx(TRUE_PIT_LOSS, abs=1.0)


def test_empty():
    import pandas as pd

    assert typical_pit_loss(pd.DataFrame()) != typical_pit_loss(pd.DataFrame())  # NaN
