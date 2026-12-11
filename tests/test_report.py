import json
from types import SimpleNamespace

import pandas as pd
import pytest

from f1_telemetry.report import race_parameters, summary_text

from conftest import TRUE_DEG, TRUE_PIT_LOSS


def test_race_parameters_from_session_like_object(race_laps):
    race = SimpleNamespace(
        laps=race_laps,
        event={"EventName": "Test Grand Prix", "EventDate": pd.Timestamp("2025-09-07")},
    )
    params = race_parameters(race)
    tables = params.pop("_tables")
    assert params["total_laps"] == 50
    assert params["pit_loss_s"] == pytest.approx(TRUE_PIT_LOSS, abs=1.0)
    for comp, true in TRUE_DEG.items():
        assert params["compounds"][comp]["deg_s_per_lap"] == pytest.approx(true, abs=0.01)
    json.dumps(params)  # must be serialisable for the strategy simulator
    assert not tables["stops"].empty
    text = summary_text(params)
    assert "Test Grand Prix 2025" in text and "SOFT" in text


def test_front_row_prefers_classification_then_valid_laps():
    from f1_telemetry.report import front_row

    laps = pd.DataFrame(
        {
            "Driver": ["AAA", "BBB", "CCC"],
            "LapTime": pd.to_timedelta([80.0, 80.5, 79.0], unit="s"),
            "Deleted": [False, False, True],  # CCC's lap was deleted for track limits
        }
    )
    ses = SimpleNamespace(laps=laps, results=None)
    assert front_row(ses) == ("AAA", "BBB")
    ses.results = pd.DataFrame({"Abbreviation": ["BBB", "AAA"], "Position": [1.0, 2.0]})
    assert front_row(ses) == ("BBB", "AAA")
