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
    hi, lo = int(np.argmax(s["v_group"])), int(np.argmin(s["v_group"]))             # the highest and the lowest group, by name
    assert f"V max · G{hi + 1}" in texts and f"{s['v_group'][hi]:.3f}" in texts
    assert f"V min · G{lo + 1}" in texts and f"{s['v_group'][lo]:.3f}" in texts
    assert f"{sum(s['v_group']):.3f}" in texts                                  # the pack voltage is the sum of the groups
    tripped = [c for c in CHANNELS if s["trips"][c]]
    assert tripped == ["COV"] and "tripped: COV" in texts
    assert not s["charge_enable"] and s["discharge_enable"]
    assert texts.count("OFF") == 1 and texts.count("ON") == 1                    # the charge FET is open, the other closed
    assert "nan" not in joined.lower() and "None" not in joined
    assert ("Charge current" in texts and "source" in texts) or "No request" in texts   # the run declares no charger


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
    assert "V max · G16" in texts and "V min · G1" in texts and "not counted" in texts and "tripped: OCC" in texts
    assert "2.00 A (charge)" in texts and "Charge current" in texts and "- V" in texts   # a value the firmware log lacks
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


# ------------------------------------------------------------------------------------------------- the status board
INVALID = 1 << 31                                          # BMS_DUT_V2_FAULT_INVALID: the fail-safe output


def _live_rows(masks, **columns) -> dict:
    n = len(masks)
    rows = {"t": np.arange(n) * 0.1, "max_group_voltage_v": np.full(n, 2.6), "min_group_voltage_v": np.full(n, 2.5),
            "pack_current_a": np.zeros(n), "temperature_c": np.full(n, 25.0), "charge_enable": np.zeros(n),
            "discharge_enable": np.zeros(n), "fault_mask": np.array(masks, dtype=float), "v_group_1": np.full(n, 2.5),
            "v_group_2": np.full(n, 2.6), "i_pack_a": np.zeros(n), "i_cmd_a": np.zeros(n)}
    rows.update({k: np.array(v, dtype=float) for k, v in columns.items()})
    return rows


def test_the_protection_lamps_hold_their_last_valid_state_while_the_firmware_gives_no_data():
    """The fail-safe output sets every trip flag: the board must not show six trips for it, but NO DATA and the
    protection state of the last valid tick, each with the time since which it is set."""
    cuv = 1 << CHANNELS.index("CUV")
    v = live_view(_live_rows([0, cuv, cuv, INVALID | 0x3F, INVALID | 0x3F, INVALID | 0x3F]), {"ns": 2, "np": 4})
    during, after = state_at(v, 2), state_at(v, -1)
    assert during["board"]["no_data"] == (False, None) and during["board"]["last_valid_t"] is None
    assert during["board"]["protection"] == {**{c: (False, None) for c in CHANNELS}, "CUV": (True, pytest.approx(0.1))}
    assert after["trips"] == {c: True for c in CHANNELS}                         # what the firmware gave is still what it gave
    assert after["board"]["no_data"] == (True, pytest.approx(0.3)) and after["board"]["last_valid_t"] == pytest.approx(0.2)
    assert after["board"]["protection"] == during["board"]["protection"]
    texts = _texts(circuit_svg(after))
    assert "tripped: CUV" in texts and "NO DATA" in texts and texts.count("SET since 0.1 s") == 1 and "SET since 0.3 s" in texts
    assert any(t.startswith("No valid data from the firmware") and "t = 0.2 s" in t for t in texts)
    # a run that never had a valid tick has no state to hold
    never = state_at(live_view(_live_rows([INVALID | 0x3F] * 3)), -1)
    assert never["board"]["no_data"] == (True, 0.0) and never["board"]["last_valid_t"] is None
    assert never["board"]["protection"] == {c: (False, None) for c in CHANNELS}
    assert "no protection channel tripped" in _texts(circuit_svg(never))
    # a fail-safe tick between two tripped ticks does not start the lamp again
    again = state_at(live_view(_live_rows([0, cuv, INVALID | 0x3F, cuv, cuv])), -1)
    assert again["board"]["protection"]["CUV"] == (True, pytest.approx(0.1)) and again["board"]["no_data"] == (False, None)


def test_a_live_view_has_the_commands_of_its_scenario_and_no_value_for_what_only_the_finished_run_logs():
    rows = _live_rows([0] * 6)
    plain = state_at(live_view(rows), -1)["board"]
    assert plain["live"] and all(state is None for _, state, _ in plain["pack_state"] + plain["outside"])
    assert "after the run" in _texts(circuit_svg(state_at(live_view(rows), -1)))
    schedule = {"t": [0.0, 0.3], "values": {"charger_present": [0.0, 1.0]}}
    board = state_at(live_view(rows, commands=schedule), -1)["board"]
    assert board["outside"] == [("CHARGER", True, pytest.approx(0.3)), ("SHUTDOWN REQ", False, None), ("HOST LOST", False, None),
                                ("BUTTON", False, None)]
    assert all(state is None for _, state, _ in board["pack_state"])            # live.csv has no telemetry and no report
    assert state_at(live_view(rows, commands={}), -1)["board"]["outside"] == [(n, False, None) for n in
                                                                              ("CHARGER", "SHUTDOWN REQ", "HOST LOST", "BUTTON")]
    # the request of the scenario is what the load asks, also while a FET cuts it off
    s = state_at(live_view(rows, request={"t": [0.0, 0.2], "i_a": [-12.0, -22.0]}), -1)
    assert s["request_a"] == -22.0 and s["i_cmd_a"] == 0.0
    texts = _texts(circuit_svg(s))
    assert "Load" in texts and "request −22.00 A" in texts and "cut off by the DSG FET" in texts
    assert state_at(live_view(rows), -1)["request_a"] is None


def test_the_lamps_of_a_finished_run_come_from_its_report_its_telemetry_and_its_commands(tmp_path):
    for name in ("signals.csv", "plant.csv", "job.json", "result.json"):
        shutil.copyfile(RECORDED / name, tmp_path / name)
    t = [row["t"] for row in _csv(RECORDED / "signals.csv")]
    n = len(t)
    assert all(state is None for _, state, _ in state_at(load_run_view(tmp_path), -1)["board"]["pack_state"])   # none of the three files
    assert "not reported" in _texts(circuit_svg(state_at(load_run_view(tmp_path), -1)))

    def write(name, columns):
        lines = ["t," + ",".join(columns)] + [f"{t[k]:g}," + ",".join(str(col[k]) for col in columns.values()) for k in range(n)]
        (tmp_path / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    write("report.csv", {"rpt_power_mode": [0] * 30 + [2] * 5 + ["NaN"] * (n - 35), "rpt_fault_pin": ["NaN"] * n})
    write("telemetry.csv", {"fw_status": [0] * 20 + [18] * (n - 20), "fw_supply_hold": [1] * 25 + [0] * (n - 25)})
    write("commands.csv", {"cmd_charger_present": [0] * n, "cmd_shutdown_request": [0] * 10 + [1] * (n - 10),
                           "cmd_heartbeat": [1] * 40 + [0] * (n - 40), "cmd_button": [0] * n})
    view = load_run_view(tmp_path)
    early, late = state_at(view, 5)["board"], state_at(view, n - 1)["board"]
    assert early["pack_state"] == [("SHUT DOWN", False, None), ("SLEEP", False, None), ("MCU OFF", False, None), ("FAULT PIN", None, None)]
    assert early["outside"] == [("CHARGER", False, None), ("SHUTDOWN REQ", False, None), ("HOST LOST", False, None), ("BUTTON", False, None)]
    assert early["status_word"] == 0 and late["status_word"] == 18 and not late["live"]
    # a value the firmware does not report any more holds its last one: the pack that reported "shut down" is shut down
    assert late["pack_state"] == [("SHUT DOWN", True, pytest.approx(t[30])), ("SLEEP", False, None),
                                  ("MCU OFF", True, pytest.approx(t[25])), ("FAULT PIN", None, None)]
    assert late["outside"] == [("CHARGER", False, None), ("SHUTDOWN REQ", True, pytest.approx(t[10])),
                               ("HOST LOST", True, pytest.approx(t[40])), ("BUTTON", False, None)]
    texts = _texts(circuit_svg(state_at(view, n - 1)))
    assert "SHUT DOWN" in texts and f"SET since {t[30]:.1f} s" in texts and "not reported" in texts and "status word 18" in texts
    assert "nan" not in " | ".join(texts).lower()


def test_a_fet_that_is_off_carries_the_current_through_its_body_diode_and_the_load_names_its_terminals():
    s = {"t_s": 30.0, "ns": 4, "np": 4, "v_group": [4.15, 4.16, 4.15, 4.16], "soc_group": [0.99] * 4, "i_pack_a": -5.78,
         "i_cmd_a": -5.78, "charge_enable": False, "discharge_enable": True, "trips": {"COV": True}, "seen": {}}
    texts = _texts(circuit_svg(s))
    assert "body diode: −5.78 A" in texts and "16.620 V at the terminals" in texts and "CHG FET" in texts and "DSG FET" in texts
    assert texts.count("OFF") == 1 and texts.count("ON") == 1 and "tripped: COV" in texts
    # both FETs on: no body diode carries the current; a charge without a declared charger is a current source with
    # no voltage limit, and the terminals are at the pack voltage (until 2026-11-24 the picture named 4.2 V per group)
    texts = _texts(circuit_svg({**s, "charge_enable": True, "i_pack_a": 5.0, "i_cmd_a": 5.0, "trips": {}}))
    assert not any(t.startswith("body diode") for t in texts) and "Charge current" in texts and "source" in texts
    assert "no voltage limit" in texts and "16.620 V at the terminals" in texts and not any("V set" in t for t in texts)
    # a charge current through the discharge FET that is off
    texts = _texts(circuit_svg({**s, "charge_enable": True, "discharge_enable": False, "i_pack_a": 3.0, "i_cmd_a": 3.0}))
    assert "body diode: 3.00 A" in texts
    # no current: nothing to carry
    texts = _texts(circuit_svg({**s, "i_pack_a": 0.0, "i_cmd_a": 0.0}))
    assert not any(t.startswith("body diode") for t in texts)


def test_the_picture_is_one_svg_of_its_size_for_a_few_and_for_many_groups():
    """The pack is drawn as one cell, so a pack of 96 groups is the same picture as one of four: the same size and
    the same number of elements."""
    from bms_core.report.circuit import HEIGHT, WIDTH
    counts = set()
    for ns in (1, 4, 16, 96):
        s = {"t_s": 1.0, "ns": ns, "np": 2, "v_group": [3.7] * ns, "soc_group": [0.5] * ns, "i_pack_a": -3.0, "i_cmd_a": -3.0,
             "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
        root = ET.fromstring(circuit_svg(s))
        assert (root.get("width"), root.get("height")) == (str(WIDTH), str(HEIGHT))
        assert f"Pack {ns}S2P" in [el.text for el in root.iter(f"{SVG}text")]
        counts.add(sum(1 for _ in root.iter()))
    assert len(counts) == 1


def test_a_charge_request_that_the_open_charge_fet_refuses_is_named_with_what_the_pack_model_leaves_out():
    """After an over-voltage trip the charge FET is off. A source that still asks to charge (a regenerating load)
    gets no current in the pack model, which has no bus: the picture must say that the request is refused and that a
    real bus voltage would rise, instead of showing a quiet pack."""
    s = {"t_s": 60.0, "ns": 4, "np": 4, "v_group": [4.18] * 4, "soc_group": [0.99] * 4, "i_pack_a": 0.0, "i_cmd_a": 0.0,
         "request_a": 7.29, "charge_enable": False, "discharge_enable": True, "trips": {"COV": True}, "seen": {}}
    texts = _texts(circuit_svg(s))
    assert "Charge current" in texts and "source" in texts and "request 7.29 A" in texts and "refused by the CHG FET" in texts
    assert "0.00 A (no current)" in texts and not any(t.startswith("body diode") for t in texts)
    assert any(t.startswith("The open CHG FET refuses the charge current. The pack model has no bus") for t in texts)
    # with the charge FET on the same request flows, from a source without a voltage limit, and nothing is said about a bus
    texts = _texts(circuit_svg({**s, "charge_enable": True, "i_pack_a": 7.29, "i_cmd_a": 7.29, "trips": {}}))
    assert "no voltage limit" in texts and "16.720 V at the terminals" in texts and "refused by the CHG FET" not in texts
    assert not any(t.startswith("The open CHG FET refuses") for t in texts)


# --------------------------------------------------------------------------- the pack, the current that moves, typed values
def _state(**over) -> dict:
    s = {"t_s": 10.0, "ns": 4, "np": 4, "v_group": [4.0] * 4, "soc_group": [0.5] * 4, "i_pack_a": 0.0, "i_cmd_a": 0.0,
         "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
    s.update(over)
    return s


def test_the_pack_is_one_cell_filled_to_the_mean_state_of_charge():
    """The pack is drawn as one can whatever the number of its groups, filled to the mean state of charge in colours
    that run from green at the foot to red at the top."""
    from bms_core.report.circuit import LEVEL_STOPS, level_of

    assert level_of([0.5, 0.7]) == pytest.approx(0.6) and level_of([1.2, 1.2]) == 1.0 and level_of([-0.1]) == 0.0
    assert level_of(None) is None and level_of([]) is None
    assert LEVEL_STOPS[0] == (0.0, "#0ca30c") and LEVEL_STOPS[-1] == (1.0, "#d03b3b") and len(LEVEL_STOPS) >= 6
    assert [o for o, _ in LEVEL_STOPS] == sorted(o for o, _ in LEVEL_STOPS)
    root = ET.fromstring(circuit_svg(_state(soc_group=[0.5, 0.7, 0.6, 0.6])))
    level = [el for el in root.iter(f"{SVG}rect") if el.get("class") == "pack-level"]
    assert len(level) == 1 and level[0].get("data-level") == "0.6000" and level[0].get("fill") == "url(#level)"
    stops = [el for el in root.iter(f"{SVG}stop") if el.get("stop-color") in {c for _, c in LEVEL_STOPS}]
    assert len(stops) == len(LEVEL_STOPS)
    half, full = (float([el for el in ET.fromstring(circuit_svg(_state(soc_group=[x] * 4))).iter(f"{SVG}rect")
                         if el.get("class") == "pack-level"][0].get("height")) for x in (0.5, 1.0))
    assert half < full                                                             # a fuller pack is filled higher
    # without a counted state of charge the can is empty and the field says why
    svg = circuit_svg(_state(soc_group=None))
    assert not [el for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("class") == "pack-level"]
    assert "not counted" in _texts(svg)


def _streams(svg: str, kind: str) -> list:
    return [el for el in ET.fromstring(svg).iter(f"{SVG}g") if el.get("data-stream") == kind]


def test_the_pack_current_runs_as_arrowheads_red_into_the_pack_and_blue_out_of_it():
    """Arrowheads run along the way of the current: blue out of the pack, red into it, none without a current; inside
    the pack one smaller stream per parallel cell; around a FET that is off the way is its body diode; more current
    is faster; and the arrowheads stand where the time of the tick puts them."""
    from bms_core.report.circuit import ARROW_PITCH, CHARGE, DISCHARGE, MAX_STREAMS, flow_of, stream_size

    assert (CHARGE, DISCHARGE) == ("#d42a2a", "#1763c7") and ARROW_PITCH == 18.0     # the style rules of the picture move by 18px
    out = circuit_svg(_state(i_pack_a=-20.0, i_cmd_a=-20.0))
    wires, cells = _streams(out, "wire"), _streams(out, "cell")
    assert len(cells) == 4 and len(wires) >= 8                                       # 4S4P: four streams inside the pack
    assert {el.get("data-move") for el in cells} == {"syn"}                          # a discharge runs up through the pack
    assert {"sxp", "syp", "sxn", "syn"} == {el.get("data-move") for el in wires}     # and once around the loop
    assert {el.findall(f"{SVG}g")[-1].find(f"{SVG}path").get("stroke") for el in wires + cells} == {DISCHARGE}
    into = circuit_svg(_state(i_pack_a=5.0, i_cmd_a=5.0))
    assert {el.get("data-move") for el in _streams(into, "cell")} == {"syp"}         # a charge runs down into it
    assert {el.findall(f"{SVG}g")[-1].find(f"{SVG}path").get("stroke") for el in _streams(into, "wire")} == {CHARGE}
    for still in (_state(), _state(i_pack_a=0.004)):
        assert _streams(circuit_svg(still), "wire") == [] and _streams(circuit_svg(still), "cell") == []
    # one stream per parallel cell, at most MAX_STREAMS, with smaller arrowheads the more cells share the current
    assert [len(_streams(circuit_svg(_state(i_pack_a=-20.0, np=n)), "cell")) for n in (1, 2, 8, 40)] == [1, 2, 8, MAX_STREAMS]
    sizes = [stream_size(n) for n in (1, 2, 4, 8, 40)]
    assert sizes[0][:2] == (1, 5.0) and [n for n, _, _ in sizes] == [1, 2, 4, 8, MAX_STREAMS]
    assert all(a[1] > b[1] and a[2] >= b[2] for a, b in zip(sizes, sizes[1:]))

    def through(svg: str) -> str:
        return next(el.get("data-through") for el in ET.fromstring(svg).iter(f"{SVG}path") if el.get("class") == "flow-light")

    assert through(out) == "fets"
    assert through(circuit_svg(_state(i_pack_a=-10.0, charge_enable=False))) == "charge-diode"
    assert through(circuit_svg(_state(i_pack_a=3.0, discharge_enable=False))) == "discharge-diode"
    assert flow_of(0.0, 1.0) is None and flow_of(-0.004, 1.0) is None
    slow, fast, most = flow_of(-5.0, 0.0), flow_of(-20.0, 0.0), flow_of(-500.0, 0.0)
    assert (slow["period_s"], fast["period_s"], most["period_s"]) == (pytest.approx(1.2), pytest.approx(0.3), pytest.approx(0.3))
    assert flow_of(-1.0, 0.0)["period_s"] == pytest.approx(2.4)
    assert (slow["direction"], slow["colour"]) == ("discharge", DISCHARGE) and (flow_of(5.0, 0.0)["direction"], flow_of(5.0, 0.0)["colour"]) == ("charge", CHARGE)
    a, b = flow_of(-5.0, 10.0), flow_of(-5.0, 10.1)                                  # one tick later: a twelfth of the pitch on
    assert (b["phase"] - a["phase"]) % 1.0 == pytest.approx(0.1 / 1.2, abs=2e-4)
    later = _streams(circuit_svg(_state(t_s=10.1, i_pack_a=-5.0)), "wire")
    right = next(el for el in later if el.get("data-move") == "sxp")                 # a piece of the + rail: to the right
    moved = right.findall(f"{SVG}g")[-1]
    assert moved.get("transform") == f"translate({b['phase'] * ARROW_PITCH:.2f} 0)"
    assert "animation-duration:1.200s" in moved.find(f"{SVG}path").get("style") and moved.find(f"{SVG}path").get("class") == "sxp"


def test_the_typed_values_of_the_picture_are_written_where_they_sit_and_the_wire_lowers_the_terminals():
    """The resistance of the wire and the resistors of the precharge and the predischarge path are typed by a person.
    The plant has none of them: the picture writes them, and with a wire it works out the voltage at the terminals."""
    s = _state(i_pack_a=-20.0, i_cmd_a=-20.0, request_a=-20.0)                       # 4 groups of 4.0 V: a pack of 16 V
    plain = _texts(circuit_svg(s))
    assert "16.000 V at the terminals" in plain and "R wire" not in plain and "PCHG" in plain and "PDSG" in plain
    assert not any(t.startswith("pack ") for t in plain)
    typed = _texts(circuit_svg(s, wire_mohm=5.0, pchg_ohm=100.0, pdsg_ohm=10.0))
    assert "R wire" in typed and "5 mΩ" in typed and "−0.100 V" in typed             # 20 A through 5 mOhm
    assert "15.900 V at the terminals" in typed and "pack 16.000 V − 0.100 V in the wire" in typed
    assert "PCHG  100 Ω" in typed and "PDSG  10 Ω" in typed and "PCHG" not in typed and "PDSG" not in typed
    charge = _texts(circuit_svg({**s, "i_pack_a": 4.0, "i_cmd_a": 4.0, "request_a": 4.0}, wire_mohm=5.0))
    assert "16.020 V at the terminals" in charge and "pack 16.000 V + 0.020 V in the wire" in charge   # a charge raises them
    off = _texts(circuit_svg({**s, "i_pack_a": 0.0, "i_cmd_a": 0.0, "discharge_enable": False}, wire_mohm=5.0))
    assert "cut off by the DSG FET" in off and not any(t.startswith("pack ") for t in off)
    assert "R wire" not in _texts(circuit_svg(s, wire_mohm=0.0)) and "R wire" not in _texts(circuit_svg(s, wire_mohm=-1.0))
    # the capacitance at the terminals is drawn when the state holds one, with the time constant of a typed PDSG resistor
    bus = _texts(circuit_svg({**s, "bus_capacitance_f": 0.001}, pdsg_ohm=10.0))
    assert "C bus" in bus and "1000 µF" in bus and "declared" in bus and "τ 10 ms" in bus
    assert "C bus" not in plain and "τ 10 ms" not in _texts(circuit_svg({**s, "bus_capacitance_f": 0.001}))


def test_a_run_that_declares_a_load_that_regenerates_gives_the_picture_its_capacitance(tmp_path):
    for name in ("signals.csv", "plant.csv", "job.json", "result.json"):
        shutil.copyfile(RECORDED / name, tmp_path / name)
    assert state_at(load_run_view(tmp_path), 0)["bus_capacitance_f"] is None      # the recorded run declares none
    job = json.loads((tmp_path / "job.json").read_text(encoding="utf-8"))
    job["pack"]["regeneration"] = {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert state_at(load_run_view(tmp_path), -1)["bus_capacitance_f"] == 0.001
    job["pack"]["regeneration"] = {"bus_capacitance_f": "many"}                   # not a number: no capacitance, no error
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    assert state_at(load_run_view(tmp_path), -1)["bus_capacitance_f"] is None
    rows = _live_rows([0] * 4)
    assert state_at(live_view(rows, {"ns": 2, "np": 4, "regeneration": {"bus_capacitance_f": 0.00047}}), -1)["bus_capacitance_f"] == 0.00047
    assert state_at(live_view(rows, {"ns": 2, "np": 4}), -1)["bus_capacitance_f"] is None


def test_a_set_lamp_has_the_colour_of_its_row_and_a_fet_that_is_on_a_green_lamp():
    from bms_core.report.circuit import BLUE, CRIT, DARK, GOOD, WARN

    board = {"no_data": (True, 0.3), "last_valid_t": 0.2, "protection": {**{c: (False, None) for c in CHANNELS}, "OCD": (True, 1.5)},
             "pack_state": [("SHUT DOWN", True, 2.0), ("SLEEP", False, None), ("MCU OFF", None, None), ("FAULT PIN", None, None)],
             "outside": [("CHARGER", True, 0.0), ("SHUTDOWN REQ", False, None), ("HOST LOST", False, None), ("BUTTON", False, None)],
             "status_word": 3, "live": False}
    svg = circuit_svg(_state(discharge_enable=False, board=board))
    fill = {el.get("data-lamp"): el.get("fill") for el in ET.fromstring(svg).iter(f"{SVG}circle") if el.get("data-lamp")}
    assert (fill["OCD"], fill["COV"]) == (CRIT, DARK)                             # a protection: red
    assert (fill["NO DATA"], fill["SHUT DOWN"], fill["SLEEP"]) == (WARN, WARN, DARK)   # a state of the pack: amber
    assert (fill["CHARGER"], fill["BUTTON"]) == (BLUE, DARK)                      # a command from outside: blue
    assert fill["MCU OFF"] == "none"                                              # not reported: a dashed ring
    assert (fill["CHG FET"], fill["DSG FET"]) == (GOOD, DARK)
    texts = _texts(svg)
    assert "SET since 1.5 s" in texts and "SET since 2.0 s" in texts and "tripped: OCD" in texts
