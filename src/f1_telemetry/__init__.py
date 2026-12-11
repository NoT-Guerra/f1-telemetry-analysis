"""Race-engineer style analysis of Formula 1 timing and telemetry built on FastF1.

Modules
-------
session    Loading sessions with a persistent on-disk cache.
telemetry  Two-driver lap comparison: traces on a common distance grid,
           cumulative time delta, sector and mini-sector deltas.
tyres      Clean-lap filtering, fuel correction and tyre degradation models.
pitstops   Pit-stop detection and race time lost in the pit lane.
plots      Matplotlib figures used by the notebook, CLI and dashboard.
report     One-call pipeline that builds every figure plus a JSON of race parameters.
"""

__version__ = "0.1.0"
