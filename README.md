# F1 Telemetry Analysis

[![CI](https://github.com/NoT-Guerra/f1-telemetry-analysis/actions/workflows/ci.yml/badge.svg)](https://github.com/NoT-Guerra/f1-telemetry-analysis/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![FastF1](https://img.shields.io/badge/data-FastF1-red)
![License](https://img.shields.io/badge/license-MIT-green)

Race-engineer style analysis of Formula 1 sessions, built on the official timing
feed through [FastF1](https://github.com/theOehrly/Fast-F1).

The project answers the questions a performance or strategy engineer asks after a
session:

| Question | Module | Output |
|---|---|---|
| Where does one driver find lap time over another? | `telemetry` | speed, throttle, brake and gear traces on a common distance grid, cumulative gap, sector and mini-sector deltas |
| How fast does each compound degrade? | `tyres` | clean-lap filter, fuel correction, degradation per compound (s/lap) |
| What does a pit stop cost? | `pitstops` | time lost per stop, SC/VSC stops flagged, typical green-flag pit loss |
| What should a strategy model use? | `report` | `race_params.json` with base pace, degradation, fuel model and pit loss |

The numbers in `race_params.json` feed the companion project
[race-strategy-simulator](https://github.com/NoT-Guerra/race-strategy-simulator).

## Example: Bahrain Grand Prix 2022, LEC vs VER

### Qualifying lap comparison
![Telemetry comparison](docs/figures/telemetry_comparison.png)

Both fastest laps are resampled every 5 m of lap distance. The second panel is the
time Verstappen is behind Leclerc at each point of the lap: where the line rises
Leclerc is gaining, where it falls Verstappen is gaining. Verstappen had the higher
top speed (322 vs 318 km/h) and won sector 1 by 0.145 s; Leclerc took 0.37 s back
in two braking zones, at about 3.3 km and in the last braking zone of the lap, and
took pole by 0.123 s.

![Mini-sector map](docs/figures/minisector_map.png)

### Tyre degradation

![Tyre degradation](docs/figures/tyre_degradation.png)

Each dot is a clean lap, shown as time lost against its own stint's new-tyre pace
after removing the fuel effect, so faster and slower cars can share one plot.

| Compound | Degradation | Std. error | Stints |
|---|---|---|---|
| Soft | +0.179 s/lap | 0.006 | 47 |
| Medium | +0.129 s/lap | 0.006 | 23 |
| Hard | +0.142 s/lap | 0.015 | 7 |

The soft starts about 0.9 s quicker than the medium and loses 0.05 s/lap more, so it
is still ahead after a 15-lap stint, which is why most teams ran three soft stints.

### Race pace and pit stops

![Race pace](docs/figures/race_pace.png)
![Pit loss](docs/figures/pit_loss.png)

Median pit loss: **23.1 s** over 31 representative stops. Stops disturbed by the
late Safety Car, a yellow flag or a slow stop are listed in `pit_stops.csv` with the
reason but not used.

The full walkthrough, written as a post-session debrief, is in
[`notebooks/race_engineer_report.ipynb`](notebooks/race_engineer_report.ipynb).

## Method

**Lap comparison.** FastF1 car data is sampled in time (about 4 Hz), at different
instants for each car. Both laps are interpolated onto the same distance grid
(continuous channels linearly, gear/brake/DRS by nearest sample) and the gap is
`t_B(d) - t_A(d)`. Mini-sectors split the lap into equal-length segments and
compare the time spent in each one.

**Clean laps.** Lap 1, in-laps, out-laps, laps run under Safety Car, VSC or red
flag (track status 4/5/6/7), deleted laps and laps slower than 107 % of the
driver's median are discarded.

**Fuel correction.** A car gets lighter as it burns fuel, which hides tyre wear.
Lap times are corrected with a linear model,
`t_corrected = t - k * fuel(lap)`, with `fuel(lap)` falling linearly from the
starting load to zero (defaults: 100 kg until 2025 and 70 kg from 2026, when the
regulations limit fuel energy; `k = 0.03 s/kg`; all configurable). These are public
ballpark figures: 0.03 s/kg is the usual rule of thumb for the time cost of fuel mass.
[race-strategy-simulator](https://github.com/NoT-Guerra/race-strategy-simulator) uses the
same model, so the empty-tank pace measured here can be fed to it without a bias.

**Degradation.** For each compound, lap time is regressed on tyre age with a
common slope and a separate intercept for every driver stint (a fixed-effects
model). The pace difference between cars therefore does not bias the slope. The
standard error of the slope is reported with it. The pace on a new tyre is the median
of the stint intercepts.

This matters in practice: stint length is correlated with car pace and strategy, so
a single regression over all laps of a compound mixes the two. On Bahrain 2022 a
pooled fit (measured with the simulator's lap filter) gives 0.097 / 0.158 / 0.106 s/lap
for soft / medium / hard (the soft
looking like the most durable tyre), while the fixed-effects fit gives
0.179 / 0.129 / 0.142 s/lap. [race-strategy-simulator](https://github.com/NoT-Guerra/race-strategy-simulator)
uses the same estimator when it calibrates from raw laps, so both projects agree.

**Pit loss.** For each stop, `(in-lap + out-lap) - 2 x reference lap`, where the
reference is the median of the driver's green-flag laps within five laps of the
stop. This includes the pit-lane speed limit, stationary time and the cold-tyre
out-lap. Only representative stops enter the typical value: no SC/VSC on the lap
before, during or after the stop, no yellow flag on the in/out lap, not lap 1, and a
normal pit-lane time. With fewer than three such stops `pit_loss_s` is `null` and
`pit_lane_s` (median pit-lane time) is the fallback.

## Getting started

```bash
git clone https://github.com/NoT-Guerra/f1-telemetry-analysis.git
cd f1-telemetry-analysis
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev,dashboard]"
```

The first load of a race downloads around 100 MB from the F1 timing feed into
`cache/`; later runs read from disk.

### Command line report

```bash
f1-report --year 2022 --event Bahrain --drivers LEC VER --out output
```

```text
Written:
  output/telemetry_comparison.png
  output/minisector_map.png
  output/tyre_degradation.png
  output/race_pace.png
  output/pit_loss.png
  output/race_params.json
```

`--event` takes a name, a location or a round number, and `--quali-session` selects
another session for the lap comparison (e.g. `SQ`). See [Data access](#data-access)
for which seasons can be downloaded.

### Every race, automatically

```bash
f1-batch --from 2021 --to 2026 --out reports
```

Builds the full report for every completed race, comparing the two front-row
qualifiers, into `reports/<year>/<round>_<event>/`. It is resumable: races already
done are skipped, so the same command can be re-run after an interruption, after
FastF1's hourly rate limit, or after the next Grand Prix. `reports/status.csv`
tracks each race (`done`, `failed`, `no_data`; retry them with `--retry-failed`),
and `reports/index.csv` collects pit loss, degradation per compound and pole gap of
every race in one table.

### Notebook

```bash
jupyter lab notebooks/race_engineer_report.ipynb
```

### Dashboard

```bash
streamlit run app/streamlit_app.py
```

Pick season, Grand Prix and two drivers in the sidebar; the fuel model can be
tuned live and the degradation fit updates with it.

### As a library

```python
from f1_telemetry.session import load_session
from f1_telemetry.telemetry import compare_laps, minisector_deltas

q = load_session(2022, "Bahrain", "Q")
cmp = compare_laps(
    q.laps.pick_drivers("LEC").pick_fastest(), q.laps.pick_drivers("VER").pick_fastest()
)
print(cmp.final_delta)  # 0.123 s, positive = VER slower
print(minisector_deltas(cmp).head())
```

## Project structure

```text
src/f1_telemetry/
  session.py     FastF1 loading with an on-disk cache
  telemetry.py   distance resampling, gap trace, sector / mini-sector deltas, braking zones
  tyres.py       clean laps, fuel model, stint and per-compound degradation
  pitstops.py    stop detection and pit loss
  plots.py       matplotlib figures shared by CLI, notebook and dashboard
  report.py      end-to-end pipeline and race_params.json
  cli.py         f1-report command
  batch.py       f1-batch: every completed race, resumable
app/streamlit_app.py
notebooks/race_engineer_report.ipynb
tests/           synthetic data with known answers, no network needed
```

## Tests

```bash
pytest
```

The tests never hit the network. They build FastF1-shaped data where the answer is
known in closed form (a car exactly 1 % slower, compounds with a set degradation,
stops with a set time loss, a Safety Car on a given lap) and check that the
analysis recovers it. CI runs lint and tests on Python 3.10 and 3.12.

The **Generate report** workflow (Actions tab, *Run workflow*) downloads a real
session, regenerates `docs/figures` and the executed notebook, and pushes them to a
`report/...` branch for review.

## Limitations

* The fuel model is linear and uses public ballpark figures; teams know the real
  fuel loads and sensitivities.
* Degradation is modelled as linear in tyre age. Cliff behaviour and track
  evolution are not separated from tyre wear.
* Car data is around 4 Hz, so very short events (a brake lock-up, a gear change)
  are smoothed.

## Data access

Timing and telemetry come from the official F1 live-timing feed through FastF1.
Since October 2026 the feed's archive answers only authenticated requests
([FastF1 issue #978](https://github.com/theOehrly/Fast-F1/issues/978)):

* **2021 and 2022** load without an account, from FastF1's public mirror. The
  example in this README and the notebook use 2022 for this reason.
* **Other seasons** need an F1 TV login. Authenticate once with
  `python -m fastf1 auth f1tv --authenticate` (see the
  [FastF1 docs](https://docs.fastf1.dev/api_reference/accounts_auth.html)); every
  part of this project then works unchanged on any session since 2018.

Downloaded sessions stay in `cache/`, so the network is only needed once per session.

This project is unofficial and not associated with Formula 1 or the FIA.

## License

MIT
