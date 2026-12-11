"""Matplotlib figures for the report, notebook and dashboard.

Every function returns a ``matplotlib.figure.Figure`` and never calls ``plt.show``,
so the same code works in a notebook, a script or Streamlit.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import LineCollection

from .telemetry import LapComparison

# Driver A / driver B: first two slots of a colour-blind-checked categorical palette.
DRIVER_COLORS = ("#257de0", "#f47230")
# Compound colours follow the convention every F1 viewer knows (red / yellow / white),
# with the hard tyre in grey so it stays visible on a white background.
COMPOUND_COLORS = {
    "SOFT": "#ec4647",
    "MEDIUM": "#f2a600",
    "HARD": "#8c8c8c",
    "INTERMEDIATE": "#008a17",
    "WET": "#257de0",
}
TEXT = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e6e6e6"


def apply_style() -> None:
    """Quiet, report-like matplotlib defaults."""
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "savefig.dpi": 150,
            "savefig.bbox": "tight",
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.labelcolor": TEXT_SECONDARY,
            "axes.edgecolor": GRID,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "xtick.color": TEXT_SECONDARY,
            "ytick.color": TEXT_SECONDARY,
            "legend.frameon": False,
            "lines.linewidth": 1.6,
        }
    )


apply_style()


def telemetry_comparison(cmp: LapComparison, title: str | None = None) -> plt.Figure:
    """Stacked speed / delta / throttle / brake / gear traces against lap distance."""
    a, b = cmp.driver_a, cmp.driver_b
    tr = cmp.traces
    d = tr["Distance"]
    panels = [("Speed", "Speed\n[km/h]", 3.0), ("Delta", f"Gap {b} to {a}\n[s]", 1.4)]
    panels += [("Throttle", "Throttle\n[%]", 1.2), ("Brake", "Brake", 0.7), ("nGear", "Gear", 1.0)]
    fig, axes = plt.subplots(
        len(panels),
        1,
        figsize=(12, 9),
        sharex=True,
        gridspec_kw={"height_ratios": [p[2] for p in panels], "hspace": 0.12},
    )
    for ax, (ch, label, _) in zip(axes, panels, strict=True):
        ax.set_ylabel(label, rotation=0, ha="right", va="center")
        if ch == "Delta":
            ax.axhline(0, color=TEXT_SECONDARY, lw=0.8)
            ax.plot(d, tr["Delta"], color=TEXT)
            ax.fill_between(
                d, 0, tr["Delta"], where=tr["Delta"] > 0, color=DRIVER_COLORS[0], alpha=0.15, lw=0
            )
            ax.fill_between(
                d, 0, tr["Delta"], where=tr["Delta"] < 0, color=DRIVER_COLORS[1], alpha=0.15, lw=0
            )
            continue
        for drv, color in zip((a, b), DRIVER_COLORS, strict=True):
            col = f"{ch}_{drv}"
            if col not in tr:
                continue
            style = {"drawstyle": "steps-post"} if ch in ("nGear", "Brake") else {}
            ax.plot(d, tr[col], color=color, label=drv, **style)
        if ch == "Brake":
            ax.set_yticks([0, 1], ["off", "on"])
    axes[0].legend(loc="lower right", ncols=2)
    axes[-1].set_xlabel("Distance [m]")
    gap = cmp.final_delta
    faster = a if gap >= 0 else b
    fig.suptitle(
        title or f"{a} vs {b}: fastest laps, {faster} quicker by {abs(gap):.3f} s",
        x=0.125,
        ha="left",
        fontweight="bold",
        fontsize=13,
    )
    return fig


def minisector_map(
    pos: pd.DataFrame, minis: pd.DataFrame, driver_a: str, driver_b: str, title: str | None = None
) -> plt.Figure:
    """Track map coloured by which driver is faster in each mini-sector.

    ``pos`` needs ``X``, ``Y`` and ``Distance`` (from one lap's telemetry).
    """
    x, y, dist = (pos[c].to_numpy(dtype=float) for c in ("X", "Y", "Distance"))
    sector = np.clip(np.searchsorted(minis["End"].to_numpy(), dist), 0, len(minis) - 1)
    faster_a = (minis["Faster"].to_numpy() == driver_a)[sector]

    points = np.column_stack([x, y]).reshape(-1, 1, 2)
    segs = np.concatenate([points[:-1], points[1:]], axis=1)
    colors = np.where(faster_a[:-1], DRIVER_COLORS[0], DRIVER_COLORS[1])

    fig, ax = plt.subplots(figsize=(7, 7))
    ax.add_collection(LineCollection(segs, colors=colors, linewidths=5, capstyle="round"))
    ax.autoscale()
    ax.set_aspect("equal")
    ax.axis("off")
    ax.plot(x[0], y[0], "o", color=TEXT, ms=6)
    ax.annotate(
        "start/finish",
        (x[0], y[0]),
        xytext=(8, 8),
        textcoords="offset points",
        color=TEXT_SECONDARY,
    )
    n_a = int((minis["Faster"] == driver_a).sum())
    for drv, color, n in (
        (driver_a, DRIVER_COLORS[0], n_a),
        (driver_b, DRIVER_COLORS[1], len(minis) - n_a),
    ):
        ax.plot([], [], color=color, lw=5, label=f"{drv} faster ({n} of {len(minis)})")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.02), ncols=2)
    ax.set_title(title or "Mini-sector dominance")
    return fig


def degradation_plot(laps: pd.DataFrame, deg: pd.DataFrame, title: str | None = None) -> plt.Figure:
    """Lap time lost against a new tyre vs tyre age, one panel per compound.

    Each lap is shown relative to its own stint's fitted new-tyre pace, so the gap
    between fast and slow cars is removed and only the wear trend is left.
    """
    compounds = list(deg["Compound"]) if not deg.empty else sorted(laps["Compound"].unique())
    fig, axes = plt.subplots(
        1, len(compounds), figsize=(4.2 * len(compounds), 4.2), sharey=True, squeeze=False
    )
    value = "FuelCorrectedS" if "FuelCorrectedS" in laps else "LapTimeS"
    shown = []
    for ax, comp in zip(axes[0], compounds, strict=True):
        sub = laps[laps["Compound"] == comp]
        color = COMPOUND_COLORS.get(comp, TEXT_SECONDARY)
        row = deg[deg["Compound"] == comp]
        slope = float(row["DegSPerLap"].iloc[0]) if not row.empty else 0.0
        g = sub.groupby(["Driver", "Stint"])
        intercept = g[value].transform("mean") - slope * g["TyreLife"].transform("mean")
        resid = sub[value] - intercept
        shown.append(resid.to_numpy())
        ax.scatter(sub["TyreLife"], resid, s=10, color=color, alpha=0.5, lw=0)
        if not row.empty:
            r = row.iloc[0]
            xs = np.array([0, sub["TyreLife"].max()])
            ax.plot(xs, r["DegSPerLap"] * xs, color=TEXT, lw=2)
            ax.text(
                0.03,
                0.95,
                f"{r['DegSPerLap']:+.3f} s/lap\n{int(r['Stints'])} stints, {int(r['Laps'])} laps",
                transform=ax.transAxes,
                va="top",
                color=TEXT,
            )
        ax.axhline(0, color=TEXT_SECONDARY, lw=0.8)
        ax.set_title(comp.capitalize(), color=TEXT)
        ax.set_xlabel("Tyre age [laps]")
    axes[0][0].set_ylabel("Time lost vs new tyre [s]\n(fuel-corrected)")
    values = np.concatenate(shown).astype(float) if shown else np.array([])
    values = values[np.isfinite(values)]
    if len(values):  # clip the few traffic-affected laps so the trend stays readable
        lo, hi = np.percentile(values, [1, 99])
        axes[0][0].set_ylim(lo - 0.5, hi + 0.5)
    fig.suptitle(
        title or "Tyre degradation by compound", x=0.07, ha="left", fontweight="bold", fontsize=13
    )
    fig.tight_layout()
    return fig


def race_pace_plot(laps: pd.DataFrame, drivers: list[str], title: str | None = None) -> plt.Figure:
    """Lap-by-lap race pace: one line per driver, marker fill shows the compound."""
    fig, ax = plt.subplots(figsize=(12, 4.5))
    for drv, color in zip(drivers, DRIVER_COLORS, strict=False):
        sub = laps[laps["Driver"] == drv].sort_values("LapNumber")
        # break the line where laps were removed (pit stops, SC) instead of bridging them
        gaps = sub["LapNumber"].diff().fillna(1) > 1
        for _, seg in sub.groupby(gaps.cumsum()):
            ax.plot(seg["LapNumber"], seg["LapTimeS"], color=color, lw=1.8)
        ax.scatter(
            sub["LapNumber"],
            sub["LapTimeS"],
            s=22,
            zorder=3,
            lw=1.2,
            edgecolors=color,
            c=[COMPOUND_COLORS.get(c, TEXT_SECONDARY) for c in sub["Compound"]],
        )
        ax.plot([], [], color=color, lw=1.8, label=drv)
    for comp in [c for c in COMPOUND_COLORS if c in set(laps["Compound"])]:
        ax.scatter([], [], s=30, color=COMPOUND_COLORS[comp], label=comp.capitalize())
    ax.set_xlabel("Lap")
    ax.set_ylabel("Lap time [s]")
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax.set_title(title or "Race pace (clean laps, marker = compound)")
    return fig


def pit_loss_plot(stops: pd.DataFrame, typical: float, title: str | None = None) -> plt.Figure:
    """Distribution of representative pit losses, with the median used for strategy.

    Stops made under SC/VSC are much cheaper relative to the field (everyone is
    slow) and inflate the 'loss vs normal laps' number, so they are counted but
    not plotted.
    """
    mask = stops["Representative"] if "Representative" in stops else ~stops["UnderNeutralisation"]
    green = stops.loc[mask, "PitLossS"].dropna()
    n_other = int(len(stops) - len(green))
    fig, ax = plt.subplots(figsize=(8, 4))
    if len(green):
        bins = np.arange(np.floor(green.min()), np.ceil(green.max()) + 1, 0.5)
        ax.hist(green, bins=bins, color=DRIVER_COLORS[0], edgecolor="white", linewidth=2)
    ax.set_axisbelow(True)
    top = ax.get_ylim()[1] * 1.15
    ax.set_ylim(0, top)
    if np.isfinite(typical):
        ax.axvline(typical, color=TEXT, lw=1.2, ls="--")
        ax.text(typical, top, f"  median {typical:.1f} s", color=TEXT, va="top")
    ax.set_xlabel("Time lost vs two normal laps [s]")
    ax.set_ylabel("Stops")
    ax.grid(axis="x", visible=False)
    note = f"{len(green)} representative stops"
    if n_other:
        note += f"; {n_other} not shown (SC/VSC, yellow flag, lap 1, slow stop)"
    ax.text(1.0, -0.2, note, transform=ax.transAxes, ha="right", color=TEXT_SECONDARY)
    ax.set_title(title or "Pit-stop time loss")
    return fig
