"""End-to-end report: figures plus a JSON of race parameters.

The JSON (``race_params.json``) is the hand-off to the race strategy simulator:
base lap time, degradation per compound, fuel model and typical pit loss, all
measured from a real race.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import plots
from .pitstops import pit_stops, typical_pit_loss
from .session import load_session
from .telemetry import compare_laps, minisector_deltas, sector_deltas
from .tyres import FuelModel, add_fuel_corrected, clean_laps, degradation_by_compound


def race_parameters(race, fuel: FuelModel | None = None) -> dict:
    """Measure strategy-relevant parameters from a loaded race session."""
    fuel = fuel or FuelModel.for_season(int(race.event["EventDate"].year))
    laps = race.laps
    total = int(laps["LapNumber"].max())
    clean = add_fuel_corrected(clean_laps(laps), total, fuel)
    deg = degradation_by_compound(clean)
    stops = pit_stops(laps)
    loss = typical_pit_loss(stops)
    return {
        "event": str(race.event["EventName"]),
        "year": int(race.event["EventDate"].year),
        "total_laps": total,
        "fuel_model": asdict(fuel),
        "pit_loss_s": None if np.isnan(loss) else round(loss, 2),
        "pit_loss_stops": int(stops["Representative"].sum()) if not stops.empty else 0,
        # median entry-to-exit time in the pit lane: a fallback when pit_loss_s is null
        "pit_lane_s": None
        if stops.empty
        else round(
            float(
                stops.loc[~stops["UnderNeutralisation"], "PitLaneS"].median()
                if (~stops["UnderNeutralisation"]).any()
                else stops["PitLaneS"].median()
            ),
            2,
        ),
        "compounds": {
            r["Compound"]: {
                "base_lap_s": round(r["BaseLapS"], 3),
                "deg_s_per_lap": round(r["DegSPerLap"], 4),
                "deg_std_err": round(r["DegStdErr"], 4),
                "stints": int(r["Stints"]),
            }
            for _, r in deg.iterrows()
        },
        "_tables": {"clean": clean, "deg": deg, "stops": stops},
    }


def front_row(quali) -> tuple[str, str]:
    """Codes of the two best-classified drivers of a session (pole and P2).

    Uses the official classification when present, else the fastest valid laps.
    """
    res = getattr(quali, "results", None)
    if res is not None and len(res) >= 2 and res["Position"].notna().sum() >= 2:
        ranked = res.dropna(subset=["Position"]).sort_values("Position")
        return ranked["Abbreviation"].iloc[0], ranked["Abbreviation"].iloc[1]
    laps = quali.laps.dropna(subset=["LapTime"])
    if "Deleted" in laps:
        laps = laps[~laps["Deleted"].fillna(False).astype(bool)]
    best = laps.groupby("Driver")["LapTime"].min().sort_values()
    if len(best) < 2:
        raise ValueError("fewer than two drivers set a lap time")
    return best.index[0], best.index[1]


def build_report(
    year: int,
    event: str | int,
    driver_a: str | None = None,
    driver_b: str | None = None,
    out_dir: str | Path = "output",
    quali_session: str = "Q",
    cache_dir: str | Path | None = None,
) -> dict:
    """Load qualifying + race, write every figure and ``race_params.json`` to ``out_dir``.

    Without ``driver_a``/``driver_b`` the two fastest qualifiers are compared.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}

    def save(fig, name):
        path = out / name
        fig.savefig(path)
        plots.plt.close(fig)
        written[name] = str(path)

    quali = load_session(year, event, quali_session, cache_dir=cache_dir)
    if driver_a is None or driver_b is None:
        driver_a, driver_b = front_row(quali)
    lap_a = quali.laps.pick_drivers(driver_a).pick_fastest()
    lap_b = quali.laps.pick_drivers(driver_b).pick_fastest()
    cmp = compare_laps(lap_a, lap_b)
    minis = minisector_deltas(cmp)
    name = f"{quali.event['EventName']} {year}"
    save(plots.telemetry_comparison(cmp), "telemetry_comparison.png")
    tel = lap_a.get_telemetry()  # merged car + position data, has X, Y and Distance
    if {"X", "Y", "Distance"} <= set(tel.columns):
        save(
            plots.minisector_map(
                tel, minis, driver_a, driver_b, title=f"Mini-sector dominance, {name} qualifying"
            ),
            "minisector_map.png",
        )
    sectors = sector_deltas(lap_a, lap_b)
    sectors.to_csv(out / "sector_deltas.csv", index=False)

    race = load_session(year, event, "R", cache_dir=cache_dir)
    params = race_parameters(race)
    tables = params.pop("_tables")
    if not tables["deg"].empty:  # e.g. a rain race run behind the Safety Car has none
        save(
            plots.degradation_plot(
                tables["clean"], tables["deg"], title=f"Tyre degradation by compound, {name}"
            ),
            "tyre_degradation.png",
        )
    if not tables["clean"].empty:
        save(
            plots.race_pace_plot(
                tables["clean"],
                [driver_a, driver_b],
                title=f"Race pace, {name} (clean laps, marker = compound)",
            ),
            "race_pace.png",
        )
    if not tables["stops"].empty:
        save(
            plots.pit_loss_plot(
                tables["stops"],
                params["pit_loss_s"] or float("nan"),
                title=f"Pit-stop time loss, {name}",
            ),
            "pit_loss.png",
        )
        tables["stops"].to_csv(out / "pit_stops.csv", index=False)
    tables["deg"].to_csv(out / "degradation.csv", index=False)

    params["quali_comparison"] = {
        "drivers": [driver_a, driver_b],
        "lap_time_s": [round(cmp.lap_time_a, 3), round(cmp.lap_time_b, 3)],
        "sector_delta_s": {r["Sector"]: round(r["Delta"], 3) for _, r in sectors.iterrows()},
    }
    (out / "race_params.json").write_text(json.dumps(params, indent=2))
    written["race_params.json"] = str(out / "race_params.json")
    return {
        "params": params,
        "files": written,
        "sectors": sectors,
        "minisectors": minis,
        "stops": tables["stops"],
        "deg": tables["deg"],
    }


def summary_text(params: dict) -> str:
    """Short plain-text debrief, printed by the CLI."""
    lines = [f"{params['event']} {params['year']} - {params['total_laps']} laps"]
    if params.get("pit_loss_s") is not None:
        lines.append(
            f"Typical pit loss: {params['pit_loss_s']:.1f} s "
            f"({params.get('pit_loss_stops')} representative stops)"
        )
    for comp, c in params["compounds"].items():
        lines.append(
            f"{comp:<6} deg {c['deg_s_per_lap']:+.3f} s/lap "
            f"(+/- {c['deg_std_err']:.3f}), base {c['base_lap_s']:.2f} s, "
            f"{c['stints']} stints"
        )
    q = params.get("quali_comparison")
    if q:
        a, b = q["drivers"]
        gap = q["lap_time_s"][1] - q["lap_time_s"][0]
        lines.append(
            f"Quali: {b} {gap:+.3f} s to {a} | sectors "
            + ", ".join(f"{k} {v:+.3f}" for k, v in q["sector_delta_s"].items())
        )
    return "\n".join(lines)


__all__ = ["build_report", "race_parameters", "summary_text"]
