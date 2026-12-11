"""Interactive version of the report.

Run with:  streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import fastf1
import pandas as pd
import streamlit as st

from f1_telemetry import plots
from f1_telemetry.pitstops import pit_stops, typical_pit_loss
from f1_telemetry.session import load_session
from f1_telemetry.telemetry import compare_laps, minisector_deltas, sector_deltas
from f1_telemetry.tyres import FuelModel, add_fuel_corrected, clean_laps, degradation_by_compound

st.set_page_config(page_title="F1 telemetry analysis", layout="wide")
st.title("F1 telemetry analysis")


@st.cache_data(show_spinner=False)
def schedule(year: int) -> list[str]:
    sched = fastf1.get_event_schedule(year, include_testing=False)
    return list(sched["EventName"])


@st.cache_resource(show_spinner="Loading session from the F1 timing feed...")
def session(year: int, event: str, kind: str):
    return load_session(year, event, kind)


with st.sidebar:
    year = st.number_input("Season", min_value=2018, max_value=2030, value=2022)
    events = schedule(int(year))
    default = next((i for i, e in enumerate(events) if "Bahrain" in e), 0)
    event = st.selectbox("Grand Prix", events, index=default)
    kind = st.selectbox("Session for lap comparison", ["Q", "R", "S", "SQ", "FP1", "FP2", "FP3"])
    st.divider()
    st.caption("Fuel model")
    start_fuel = st.slider("Fuel at start [kg]", 60.0, 110.0, 100.0, 1.0)
    s_per_kg = st.slider("Lap time per kg [s]", 0.015, 0.045, 0.03, 0.001)

tab_lap, tab_tyres, tab_pits = st.tabs(["Lap comparison", "Tyre degradation", "Pit stops"])

with tab_lap:
    ses = session(int(year), event, kind)
    drivers = sorted(ses.laps["Driver"].dropna().unique())
    c1, c2 = st.columns(2)
    a = c1.selectbox("Driver A", drivers, index=0)
    b = c2.selectbox("Driver B", drivers, index=min(1, len(drivers) - 1))
    lap_a = ses.laps.pick_drivers(a).pick_fastest()
    lap_b = ses.laps.pick_drivers(b).pick_fastest()
    if lap_a is None or lap_b is None or pd.isna(lap_a["LapTime"]) or pd.isna(lap_b["LapTime"]):
        st.warning("One of the drivers has no timed lap in this session.")
    else:
        cmp = compare_laps(lap_a, lap_b)
        m1, m2, m3 = st.columns(3)
        m1.metric(a, f"{cmp.lap_time_a:.3f} s")
        m2.metric(b, f"{cmp.lap_time_b:.3f} s", f"{cmp.final_delta:+.3f} s", delta_color="inverse")
        m3.metric("Faster", a if cmp.final_delta >= 0 else b)
        st.pyplot(plots.telemetry_comparison(cmp))
        left, right = st.columns([3, 2])
        minis = minisector_deltas(cmp)
        left.pyplot(plots.minisector_map(lap_a.get_telemetry(), minis, a, b))
        right.subheader("Sector deltas")
        right.dataframe(sector_deltas(lap_a, lap_b), hide_index=True)

with tab_tyres:
    race = session(int(year), event, "R")
    total = int(race.laps["LapNumber"].max())
    fuel = FuelModel(start_fuel, s_per_kg)
    clean = add_fuel_corrected(clean_laps(race.laps), total, fuel)
    deg = degradation_by_compound(clean)
    st.dataframe(deg, hide_index=True)
    st.pyplot(plots.degradation_plot(clean, deg))
    picks = st.multiselect("Race pace of", sorted(clean["Driver"].unique()), max_selections=2)
    if picks:
        st.pyplot(plots.race_pace_plot(clean, picks))

with tab_pits:
    race = session(int(year), event, "R")
    stops = pit_stops(race.laps)
    if stops.empty:
        st.info("No pit stops detected.")
    else:
        loss = typical_pit_loss(stops)
        st.metric("Typical green-flag pit loss", f"{loss:.1f} s")
        st.pyplot(plots.pit_loss_plot(stops, loss))
        st.dataframe(stops, hide_index=True)
