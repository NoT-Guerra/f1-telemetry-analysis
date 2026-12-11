"""Thin wrapper around FastF1 session loading with a persistent cache."""

from __future__ import annotations

import os
from pathlib import Path

import fastf1

DEFAULT_CACHE_DIR = Path(os.environ.get("F1TA_CACHE_DIR", "cache"))


def enable_cache(cache_dir: str | os.PathLike | None = None) -> Path:
    """Enable the FastF1 HTTP cache, creating the directory if needed.

    The first load of a race downloads ~50-100 MB; every later load is read from disk.
    """
    path = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
    path.mkdir(parents=True, exist_ok=True)
    if hasattr(fastf1.Cache, "configure"):  # FastF1 >= 3.9
        fastf1.Cache.configure(cache_dir=str(path))
    else:
        fastf1.Cache.enable_cache(str(path))
    return path


def load_session(
    year: int,
    event: str | int,
    session: str = "R",
    *,
    telemetry: bool = True,
    weather: bool = False,
    messages: bool = True,
    cache_dir: str | os.PathLike | None = None,
):
    """Load a FastF1 session (laps and, optionally, car telemetry).

    Parameters
    ----------
    year:      Championship year, e.g. ``2025``.
    event:     Event name or location ("Monza", "Italian Grand Prix") or round number.
    session:   Session identifier: ``"FP1"``, ``"Q"``, ``"S"``, ``"R"`` ...
    telemetry: Load car data (speed, throttle, brake, gear). Needed for lap comparisons.
    messages:  Load race-control messages, used to flag SC/VSC laps.
    """
    enable_cache(cache_dir)
    ses = fastf1.get_session(year, event, session)
    ses.load(laps=True, telemetry=telemetry, weather=weather, messages=messages)
    return ses
