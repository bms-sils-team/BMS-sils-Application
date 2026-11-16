"""The closed loop at one moment as a picture (bms_core/report/circuit.py).

The picture must show the logged values of the tick it is asked for and nothing it made up: the tests compare the
view of a recorded closed-loop run with its signals.csv and plant.csv, and read the picture as XML."""

from __future__ import annotations

import csv
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from bms_core.report.circuit import CHANNELS, circuit_svg, first_change, live_view, load_run_view, state_at

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
SVG = "{http://www.w3.org/2000/svg}"


def _csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(fh)]


def _texts(svg: str) -> list[str]:
    root = ET.fromstring(svg)
    return [el.text or "" for el in root.iter(f"{SVG}text")]


@pytest.fixture(scope="module")
def view():
    v = load_run_view(RECORDED)
    assert v is not None
    return v


def test_the_view_of_a_recorded_run_is_its_logs_on_the_tick_grid(view):
    sig, plant = _csv(RECORDED / "signals.csv"), _csv(RECORDED / "plant.csv")
    job = json.loads((RECORDED / "job.json").read_text(encoding="utf-8"))
    assert len(view["t"]) == len(sig) and (view["ns"], view["np"]) == (job["pack"]["ns"], job["pack"]["np"])
    for k in (0, len(sig) // 2, len(sig) - 1):
        s = state_at(view, k)
        at = max(i for i, row in enumerate(plant) if row["t"] <= sig[k]["t"] + 1e-9)
        assert s["t_s"] == sig[k]["t"] and s["tick"] == k
        assert s["v_group"] == [plant[at][f"v_group_{g}"] for g in range(1, view["ns"] + 1)]
        assert s["i_pack_a"] == plant[at]["i_pack_a"] and s["i_cmd_a"] == plant[at]["i_cmd_a"]
        assert s["charge_enable"] == bool(sig[k]["charge_enable"]) and s["discharge_enable"] == bool(sig[k]["discharge_enable"])
        assert s["trips"] == {c: bool(sig[k][f"trip_{c.lower()}"]) for c in CHANNELS}
        assert s["seen"] == {n: sig[k][n] for n in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")}
        assert s["temp_max_c"] is None and s["temp_min_c"] is None            # this run has no heat model


def test_the_state_of_charge_is_counted_from_the_pack_current(view):
    job = json.loads((RECORDED / "job.json").read_text(encoding="utf-8"))
    result = json.loads((RECORDED / "result.json").read_text(encoding="utf-8"))
    plant = _csv(RECORDED / "plant.csv")
    first, last = state_at(view, 0), state_at(view, -1)
    start = [float(np.mean(row)) for row in job["pack"]["initial_soc"]]
    assert first["soc_group"] == pytest.approx(start, abs=1e-12)
    t = np.array([r["t"] for r in plant])
    i = np.array([r["i_pack_a"] for r in plant])
    charge = float(np.sum(0.5 * (i[1:] + i[:-1]) * np.diff(t))) / (result["cell_capacity_ah"] * job["pack"]["np"] * 3600.0)
    assert last["soc_group"] == pytest.approx([s + charge for s in start], abs=1e-9)
    assert charge > 0, "the recorded run charges the pack"


def test_the_first_change_is_the_first_tick_at_which_a_fet_or_a_trip_changes(view):
    sig = _csv(RECORDED / "signals.csv")
    flags = [tuple(row[n] for n in ("charge_enable", "discharge_enable", *(f"trip_{c.lower()}" for c in CHANNELS))) for row in sig]
    want = next(k for k in range(1, len(flags)) if flags[k] != flags[k - 1])
    assert first_change(view) == want
    still = {**view, "charge_enable": np.ones(5), "discharge_enable": np.ones(5), "trips": np.zeros((5, 6))}
    assert first_change(still) is None


def test_a_tick_outside_the_run_is_the_nearest_one_and_a_negative_one_counts_from_the_end(view):
    n = len(view["t"])
    assert state_at(view, n + 50)["tick"] == n - 1 and state_at(view, -1)["tick"] == n - 1
    assert state_at(view, -n - 7)["tick"] == 0 and state_at(view, -2)["tick"] == n - 2


def test_the_picture_says_what_the_state_holds(view):
    k = first_change(view) + 3
    s = state_at(view, k)
    svg = circuit_svg(s, title="SCN-COV-CL-301 · RUN-20261110-0001", note="running")
    assert svg.startswith("<svg ") and svg.endswith("</svg>")
    texts = _texts(svg)
    joined = " | ".join(texts)
    assert "SCN-COV-CL-301 · RUN-20261110-0001" in texts and f"running   t = {s['t_s']:.1f} s" in texts
    assert f"Pack {s['ns']}S{s['np']}P" in texts and "BMS firmware (DUT)" in texts
    for g, v in enumerate(s["v_group"], start=1):
        assert f"G{g}" in texts and f"{v:.3f} V" in texts
    assert f"{sum(s['v_group']):.3f}" in texts                                  # the pack voltage is the sum of the groups
    tripped = [c for c in CHANNELS if s["trips"][c]]
    assert tripped == ["COV"] and "tripped: COV" in texts
    assert not s["charge_enable"] and s["discharge_enable"]
    assert joined.count("OFF") == 1 and "ON" in texts                            # the charge FET is open, the other closed
    assert "nan" not in joined.lower() and "None" not in joined
    assert "Charger" in texts or "No request" in texts


def test_the_picture_of_a_discharge_names_the_load_and_the_direction():
    s = {"t_s": 12.5, "ns": 3, "np": 4, "v_group": [3.6, 3.61, 3.62], "soc_group": [0.5, 0.51, 0.52], "i_pack_a": -25.0,
         "i_cmd_a": -25.0, "charge_enable": True, "discharge_enable": True, "trips": {c: False for c in CHANNELS},
         "seen": {"max_group_voltage_v": 3.62, "min_group_voltage_v": 3.6, "pack_current_a": -25.0, "temperature_c": 44.0},
         "temp_max_c": 46.25, "temp_min_c": 45.5}
    texts = _texts(circuit_svg(s))
    assert "Load" in texts and "request −25.00 A" in texts and "−25.00 A (discharge)" in texts
    assert "no protection channel tripped" in texts and texts.count("ON") == 2 and "OFF" not in texts
    assert "T hottest cell [°C]" in texts and "46.3" in texts or "46.2" in texts
    assert "coldest cell 45.5" in texts and "51.0" in texts and "50.0 .. 52.0" in texts
    assert "Closed loop" in texts and "t = 12.5 s" in texts
    # no current: no direction, and a value that rounds to zero has no minus sign
    texts = _texts(circuit_svg({**s, "i_pack_a": -0.001, "i_cmd_a": 0.0}))
    assert "0.00 A (no current)" in texts and "No request" in texts and "request 0.00 A" in texts


def test_a_picture_without_state_of_charge_and_with_many_groups_is_still_a_picture():
    s = {"t_s": 0.0, "ns": 16, "np": 1, "v_group": [3.7 + 0.001 * k for k in range(16)], "soc_group": None, "i_pack_a": 2.0,
         "i_cmd_a": 2.0, "charge_enable": True, "discharge_enable": False, "trips": {"OCC": True}, "seen": {}}
    texts = _texts(circuit_svg(s))
    assert all(f"G{g}" in texts for g in range(1, 17)) and "not counted" in texts and "tripped: OCC" in texts
    assert "2.00 A (charge)" in texts and "Charger" in texts and "- V" in texts          # a value the firmware log lacks
    assert "T [°C]" in texts


def test_the_live_view_is_the_rows_written_so_far():
    n = 5
    rows = {"t": np.arange(n) * 0.1, "max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.6),
            "pack_current_a": np.full(n, -25.0), "temperature_c": np.full(n, 30.0), "charge_enable": np.ones(n),
            "discharge_enable": np.array([1, 1, 1, 0, 0.0]), "fault_mask": np.array([0, 0, 0, 8, 8.0]),
            "v_group_1": np.full(n, 3.6), "v_group_2": np.full(n, 3.7), "i_pack_a": np.array([-25, -25, -25, 0, 0.0]),
            "i_cmd_a": np.full(n, -25.0), "temp_cell_max_c": np.linspace(30, 31, n), "temp_cell_min_c": np.full(n, 29.5)}
    v = live_view(rows, {"ns": 2, "np": 4, "initial_soc": [0.8, 0.7]}, 5.0)
    last = state_at(v, -1)
    assert (last["ns"], last["np"], last["tick"]) == (2, 4, n - 1) and last["v_group"] == [3.6, 3.7]
    assert last["trips"] == {**{c: False for c in CHANNELS}, "OCD": True} and not last["discharge_enable"] and last["charge_enable"]
    assert last["temp_max_c"] == 31.0 and last["temp_min_c"] == 29.5
    charge = (-25.0 * 0.2 + 0.5 * -25.0 * 0.1) / (5.0 * 4 * 3600.0)             # trapezoid over the ticks
    assert last["soc_group"] == pytest.approx([0.8 + charge, 0.7 + charge], abs=1e-12)
    assert first_change(v) == 3
    assert state_at(live_view(rows), -1)["soc_group"] is None                    # no pack, no capacity: not counted
    assert live_view(None) is None and live_view({"t": np.array([])}) is None and live_view({"t": np.array([0.0])}) is None


def test_a_folder_without_closed_loop_logs_has_no_view(tmp_path):
    assert load_run_view(tmp_path) is None
    shutil.copyfile(RECORDED / "signals.csv", tmp_path / "signals.csv")
    assert load_run_view(tmp_path) is None                                       # a Tier A run has no plant.csv
    (tmp_path / "plant.csv").write_text("t,i_pack_a\n0,0\n", encoding="utf-8")
    assert load_run_view(tmp_path) is None                                       # no group voltage
    shutil.copyfile(RECORDED / "plant.csv", tmp_path / "plant.csv")
    v = load_run_view(tmp_path)                                                  # no job.json, no result.json: no SOC
    assert v is not None and state_at(v, 0)["soc_group"] is None and v["np"] == 1
