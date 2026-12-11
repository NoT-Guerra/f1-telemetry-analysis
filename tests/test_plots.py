import matplotlib

matplotlib.use("Agg")

from f1_telemetry import plots  # noqa: E402
from f1_telemetry.pitstops import pit_stops, typical_pit_loss  # noqa: E402
from f1_telemetry.telemetry import compare_telemetry, minisector_deltas  # noqa: E402
from f1_telemetry.tyres import (  # noqa: E402
    add_fuel_corrected,
    clean_laps,
    degradation_by_compound,
)

from conftest import TOTAL_LAPS  # noqa: E402


def test_all_figures_render(tmp_path, telemetry_pair, race_laps):
    fast, slow = telemetry_pair
    cmp = compare_telemetry(fast, slow, "FAS", "SLO")
    minis = minisector_deltas(cmp)
    clean = add_fuel_corrected(clean_laps(race_laps), TOTAL_LAPS)
    deg = degradation_by_compound(clean)
    stops = pit_stops(race_laps)
    figs = {
        "tel": plots.telemetry_comparison(cmp),
        "map": plots.minisector_map(fast, minis, "FAS", "SLO"),
        "deg": plots.degradation_plot(clean, deg),
        "pace": plots.race_pace_plot(clean, ["AAA", "BBB"]),
        "pit": plots.pit_loss_plot(stops, typical_pit_loss(stops)),
    }
    for name, fig in figs.items():
        path = tmp_path / f"{name}.png"
        fig.savefig(path)
        assert path.stat().st_size > 5000
        plots.plt.close(fig)
