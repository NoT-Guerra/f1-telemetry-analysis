"""Build a report for every race of one or more seasons, resuming where it stopped.

    f1-batch --from 2021 --to 2026 --out reports

Each race goes to ``reports/<year>/<round>_<event>/`` (figures, CSVs and
``race_params.json``). Races already done are skipped, so the command can be run
again after an interruption, a rate limit or a new Grand Prix. Progress is kept in
``reports/status.csv`` and every race's key numbers are collected in
``reports/index.csv``.

Seasons other than 2021-2022 need an F1 TV login first:
``python -m fastf1 auth f1tv --authenticate`` (see README, Data access).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .report import build_report
from .session import enable_cache

STATUS_FIELDS = ["year", "round", "event", "status", "drivers", "message", "updated_utc"]
# A race is attempted only this long after its start, so timing data is complete.
RACE_SETTLE_TIME = timedelta(hours=6)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def completed_races(year: int, now: datetime | None = None) -> pd.DataFrame:
    """Rounds of ``year`` whose race started at least ``RACE_SETTLE_TIME`` ago."""
    import fastf1

    now = now or datetime.now(timezone.utc)
    sched = fastf1.get_event_schedule(year, include_testing=False)
    race_utc = pd.to_datetime(sched["Session5DateUtc"], utc=True, errors="coerce")
    fallback = pd.to_datetime(sched["EventDate"]).dt.tz_localize("UTC")
    race_utc = race_utc.fillna(fallback)
    done = sched[race_utc <= pd.Timestamp(now) - RACE_SETTLE_TIME]
    return done[["RoundNumber", "EventName"]].reset_index(drop=True)


def race_dir(out: Path, year: int, rnd: int, event: str) -> Path:
    return out / str(year) / f"{rnd:02d}_{_slug(event)}"


def read_status(path: Path) -> dict[tuple[int, int], dict]:
    if not path.exists():
        return {}
    with path.open(newline="") as f:
        return {(int(r["year"]), int(r["round"])): r for r in csv.DictReader(f)}


def write_status(path: Path, status: dict[tuple[int, int], dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=STATUS_FIELDS)
        w.writeheader()
        for key in sorted(status):
            w.writerow({k: status[key].get(k, "") for k in STATUS_FIELDS})
    tmp.replace(path)


def index_row(params: dict, year: int, rnd: int) -> dict:
    row = {
        "year": year,
        "round": rnd,
        "event": params["event"],
        "laps": params["total_laps"],
        "pit_loss_s": params.get("pit_loss_s"),
        "pit_loss_stops": params.get("pit_loss_stops"),
    }
    for comp in ("SOFT", "MEDIUM", "HARD"):
        c = params["compounds"].get(comp, {})
        row[f"{comp.lower()}_deg_s_per_lap"] = c.get("deg_s_per_lap")
        row[f"{comp.lower()}_base_lap_s"] = c.get("base_lap_s")
    q = params.get("quali_comparison") or {}
    if q:
        row["pole"], row["p2"] = q["drivers"]
        row["pole_gap_s"] = round(q["lap_time_s"][1] - q["lap_time_s"][0], 3)
    return row


def write_index(out: Path) -> Path:
    """Collect every ``race_params.json`` under ``out`` into ``index.csv``."""
    rows = []
    for p in sorted(out.glob("*/*/race_params.json")):
        year, rnd = int(p.parent.parent.name), int(p.parent.name.split("_")[0])
        rows.append(index_row(json.loads(p.read_text()), year, rnd))
    path = out / "index.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def _is_rate_limit(exc: Exception) -> bool:
    return "RateLimit" in type(exc).__name__


def _is_auth_or_missing(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}"
    return any(k in text for k in ("DataNotLoaded", "SessionNotAvailable", "401", "F1Auth"))


def run(
    years: list[int],
    out_dir: str | Path = "reports",
    cache_dir: str | Path | None = None,
    retry_failed: bool = False,
    pause_s: float = 2.0,
    now: datetime | None = None,
    builder=build_report,
    races=completed_races,
) -> dict[str, int]:
    """Process every completed race of ``years``. Returns counts by outcome."""
    out = Path(out_dir)
    status_path = out / "status.csv"
    status = read_status(status_path)
    counts = {"done": 0, "skipped": 0, "failed": 0, "no_data": 0}
    enable_cache(cache_dir)

    for year in years:
        for _, ev in races(year, now=now).iterrows():
            rnd, event = int(ev["RoundNumber"]), str(ev["EventName"])
            target = race_dir(out, year, rnd, event)
            prev = status.get((year, rnd), {})
            if (target / "race_params.json").exists():
                counts["skipped"] += 1
                continue
            if prev.get("status") in ("failed", "no_data") and not retry_failed:
                counts["skipped"] += 1
                continue

            print(f"[{year} R{rnd:02d}] {event} ...", flush=True)
            entry = {"year": year, "round": rnd, "event": event}
            try:
                result = builder(year, rnd, out_dir=target, cache_dir=cache_dir)
                q = result["params"].get("quali_comparison", {})
                entry.update(status="done", drivers=" ".join(q.get("drivers", [])), message="")
                counts["done"] += 1
            except Exception as exc:  # one bad race must not stop the season
                if _is_rate_limit(exc):
                    print("FastF1 rate limit reached: run the same command again later.")
                    write_status(status_path, status)
                    write_index(out)
                    return counts
                kind = "no_data" if _is_auth_or_missing(exc) else "failed"
                entry.update(status=kind, drivers="", message=f"{type(exc).__name__}: {exc}"[:300])
                counts[kind] += 1
                print(f"  {kind}: {entry['message']}")
                if kind == "failed":
                    traceback.print_exc()
            entry["updated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            status[(year, rnd)] = entry
            write_status(status_path, status)
            time.sleep(pause_s)

    write_index(out)
    return counts


def main(argv: list[str] | None = None) -> int:
    this_year = datetime.now(timezone.utc).year
    p = argparse.ArgumentParser(description="Report for every completed race, resumable")
    p.add_argument("--from", dest="first", type=int, default=2018, help="first season")
    p.add_argument("--to", dest="last", type=int, default=this_year, help="last season")
    p.add_argument("--out", default="reports", help="output directory")
    p.add_argument("--cache", default=None, help="FastF1 cache directory")
    p.add_argument(
        "--retry-failed", action="store_true", help="retry races that failed or had no data"
    )
    args = p.parse_args(argv)

    counts = run(
        list(range(args.first, args.last + 1)),
        out_dir=args.out,
        cache_dir=args.cache,
        retry_failed=args.retry_failed,
    )
    print(", ".join(f"{k}: {v}" for k, v in counts.items()))
    if counts["no_data"]:
        print(
            "Some races had no data. Seasons other than 2021-2022 need an F1 TV login:\n"
            "  python -m fastf1 auth f1tv --authenticate\n"
            "then run again with --retry-failed."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
