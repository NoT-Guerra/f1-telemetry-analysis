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


def test_stop_just_before_safety_car_is_flagged():
    laps = make_race_laps(sc_lap=33)  # SC starts the lap after the second out-lap
    stops = pit_stops(laps)
    assert set(stops.loc[stops["UnderNeutralisation"], "InLap"]) == {32}


def test_slow_stop_is_not_representative(race_laps):
    import pandas as pd

    laps = race_laps.copy()
    idx = laps.index[(laps["Driver"] == "AAA") & (laps["LapNumber"] == 16)]
    laps.loc[idx, "PitOutTime"] = laps.loc[idx, "PitOutTime"] + pd.Timedelta(seconds=10)
    stops = pit_stops(laps)
    slow = stops[(stops["Driver"] == "AAA") & (stops["InLap"] == 15)].iloc[0]
    assert not slow["Representative"] and "slow" in slow["Note"]


def test_too_few_representative_stops_gives_nan(race_laps):
    stops = pit_stops(race_laps)
    stops["Representative"] = False
    stops.loc[stops.index[:2], "Representative"] = True
    loss = typical_pit_loss(stops)
    assert loss != loss  # NaN
