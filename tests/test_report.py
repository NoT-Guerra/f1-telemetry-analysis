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
