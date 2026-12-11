import json
from datetime import datetime, timezone

import pandas as pd

from f1_telemetry import batch

PARAMS = {
    "event": "Test GP",
    "year": 2022,
    "total_laps": 50,
    "pit_loss_s": 22.0,
    "compounds": {"SOFT": {"deg_s_per_lap": 0.1, "base_lap_s": 90.0}},
    "quali_comparison": {"drivers": ["AAA", "BBB"], "lap_time_s": [80.0, 80.2]},
}


def fake_races(year, now=None):
    return pd.DataFrame({"RoundNumber": [1, 2, 3], "EventName": ["One GP", "Two GP", "Three GP"]})


class Builder:
    def __init__(self, fail_round=None, exc=None):
        self.calls = []
        self.fail_round, self.exc = fail_round, exc or RuntimeError("boom")

    def __call__(self, year, rnd, out_dir, cache_dir=None):
        self.calls.append((year, rnd))
        if rnd == self.fail_round:
            raise self.exc
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "race_params.json").write_text(json.dumps(PARAMS))
        return {"params": PARAMS}


def _run(tmp_path, builder, **kw):
    return batch.run(
        [2022],
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        pause_s=0,
        builder=builder,
        races=fake_races,
        **kw,
    )


def test_processes_all_then_skips_on_rerun(tmp_path):
    b = Builder()
    assert _run(tmp_path, b)["done"] == 3
    assert (tmp_path / "2022" / "01_one_gp" / "race_params.json").exists()
    index = pd.read_csv(tmp_path / "index.csv")
    assert len(index) == 3 and index["pole_gap_s"].iloc[0] == 0.2

    b2 = Builder()
    counts = _run(tmp_path, b2)
    assert b2.calls == [] and counts["skipped"] == 3


def test_failure_is_recorded_and_retried_only_on_request(tmp_path):
    counts = _run(tmp_path, Builder(fail_round=2))
    assert counts == {"done": 2, "skipped": 0, "failed": 1, "no_data": 0}
    status = batch.read_status(tmp_path / "status.csv")
    assert status[(2022, 2)]["status"] == "failed"

    b = Builder()
    _run(tmp_path, b)
    assert b.calls == []
    _run(tmp_path, b, retry_failed=True)
    assert b.calls == [(2022, 2)]


def test_missing_data_is_classified(tmp_path):
    class DataNotLoadedError(Exception):
        pass

    counts = _run(tmp_path, Builder(fail_round=1, exc=DataNotLoadedError("no data")))
    assert counts["no_data"] == 1


def test_rate_limit_stops_and_resumes(tmp_path):
    class RateLimitExceededError(Exception):
        pass

    b = Builder(fail_round=2, exc=RateLimitExceededError())
    _run(tmp_path, b)
    assert b.calls == [(2022, 1), (2022, 2)]  # stopped before round 3
    b2 = Builder()
    _run(tmp_path, b2)
    assert b2.calls == [(2022, 2), (2022, 3)]


def test_completed_races_filters_future(monkeypatch):
    import fastf1

    sched = pd.DataFrame(
        {
            "RoundNumber": [1, 2],
            "EventName": ["Past GP", "Future GP"],
            "EventDate": pd.to_datetime(["2026-03-01", "2026-12-20"]),
            "Session5DateUtc": pd.to_datetime(["2026-03-01 15:00", "2026-12-20 13:00"]),
        }
    )
    monkeypatch.setattr(fastf1, "get_event_schedule", lambda *a, **k: sched)
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    assert list(batch.completed_races(2026, now=now)["EventName"]) == ["Past GP"]
