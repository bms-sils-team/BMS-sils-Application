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
    assert texts.count("OFF") == 1 and texts.count("ON") == 1                    # the charge FET is open, the other closed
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
    # both FETs on: no body diode carries the current; a charger shows its nominal set voltage, 4.2 V per series group
    texts = _texts(circuit_svg({**s, "charge_enable": True, "i_pack_a": 5.0, "i_cmd_a": 5.0, "trips": {}}))
    assert not any(t.startswith("body diode") for t in texts) and "Charger" in texts and "16.8 V set (4.2 V × Ns)" in texts
    # a charge current through the discharge FET that is off
    texts = _texts(circuit_svg({**s, "charge_enable": True, "discharge_enable": False, "i_pack_a": 3.0, "i_cmd_a": 3.0}))
    assert "body diode: 3.00 A" in texts
    # no current: nothing to carry
    texts = _texts(circuit_svg({**s, "i_pack_a": 0.0, "i_cmd_a": 0.0}))
    assert not any(t.startswith("body diode") for t in texts)


def test_the_picture_is_one_svg_of_its_size_for_a_few_and_for_many_groups():
    from bms_core.report.circuit import HEIGHT, WIDTH
    for ns in (1, 4, 16):
        s = {"t_s": 1.0, "ns": ns, "np": 2, "v_group": [3.7] * ns, "soc_group": [0.5] * ns, "i_pack_a": 0.0, "i_cmd_a": 0.0,
             "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
        root = ET.fromstring(circuit_svg(s))
        assert (root.get("width"), root.get("height")) == (str(WIDTH), str(HEIGHT))
        assert sum(1 for el in root.iter(f"{SVG}text") if (el.text or "").startswith("G")) == ns


def test_a_charge_request_that_the_open_charge_fet_refuses_is_named_with_what_the_pack_model_leaves_out():
    """After an over-voltage trip the charge FET is off. A source that still asks to charge (a regenerating load)
    gets no current in the pack model, which has no bus: the picture must say that the request is refused and that a
    real bus voltage would rise, instead of showing a quiet pack."""
    s = {"t_s": 60.0, "ns": 4, "np": 4, "v_group": [4.18] * 4, "soc_group": [0.99] * 4, "i_pack_a": 0.0, "i_cmd_a": 0.0,
         "request_a": 7.29, "charge_enable": False, "discharge_enable": True, "trips": {"COV": True}, "seen": {}}
    texts = _texts(circuit_svg(s))
    assert "Charger" in texts and "request 7.29 A" in texts and "refused by the CHG FET" in texts
    assert "0.00 A (no current)" in texts and not any(t.startswith("body diode") for t in texts)
    assert any(t.startswith("The open CHG FET refuses the charge current. The pack model has no bus") for t in texts)
    # with the charge FET on the same request is a charger at its set voltage, and nothing is said about a bus
    texts = _texts(circuit_svg({**s, "charge_enable": True, "i_pack_a": 7.29, "i_cmd_a": 7.29, "trips": {}}))
    assert "16.8 V set (4.2 V × Ns)" in texts and "refused by the CHG FET" not in texts
    assert not any(t.startswith("The open CHG FET refuses") for t in texts)


# ------------------------------------------------------------------------------------- colour and a current that moves
def _state(**over) -> dict:
    s = {"t_s": 10.0, "ns": 4, "np": 4, "v_group": [4.0] * 4, "soc_group": [0.5] * 4, "i_pack_a": 0.0, "i_cmd_a": 0.0,
         "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
    s.update(over)
    return s


def test_a_cell_bar_is_lit_to_the_state_of_charge_green_then_amber_then_red():
    """The bar of a series group has twenty lamps. A lamp is lit when the state of charge reaches the middle of its
    part of the scale; the lamps are green, the two from 85 % amber and the last one, from 95 %, red."""
    from bms_core.report.circuit import AMBER_FROM, CRIT, DARK, GOOD, RED_FROM, SEGMENTS, WARN, lamp_colour, lit_lamps

    assert (SEGMENTS, AMBER_FROM, RED_FROM) == (20, 17, 19)
    assert [lit_lamps(x) for x in (0.0, 0.02, 0.03, 0.5, 0.874, 0.875, 0.96, 0.98, 1.0, 1.2, -0.1)] == [0, 0, 1, 10, 17, 18, 19, 20, 20, 20, 0]
    assert lit_lamps(None) == 0 and lit_lamps(float("nan")) == 0
    assert [lamp_colour(k) for k in (0, 16, 17, 18, 19)] == [GOOD, GOOD, WARN, WARN, CRIT]
    root = ET.fromstring(circuit_svg(_state(soc_group=[0.5, 0.875, 0.99, 0.02])))
    lamps = [el for el in root.iter(f"{SVG}rect") if "cell-lamp" in (el.get("class") or "").split()]
    assert len(lamps) == 4 * SEGMENTS
    by_group = {g: [el for el in lamps if el.get("data-group") == str(g)] for g in (1, 2, 3, 4)}
    lit = {g: [el for el in els if "lit" in el.get("class").split()] for g, els in by_group.items()}
    assert {g: len(v) for g, v in lit.items()} == {1: 10, 2: 18, 3: 20, 4: 0}
    assert {el.get("fill") for el in lit[1]} == {GOOD}
    assert sorted(el.get("fill") for el in lit[2]) == sorted([GOOD] * 17 + [WARN])
    assert sorted(el.get("fill") for el in lit[3]) == sorted([GOOD] * 17 + [WARN] * 2 + [CRIT])
    assert {el.get("fill") for el in by_group[4]} == {DARK}                       # an empty cell: every lamp dark
    # without a counted state of charge the bars stay dark and the panel says why
    svg = circuit_svg(_state(soc_group=None))
    assert not [el for el in ET.fromstring(svg).iter(f"{SVG}rect") if "lit" in (el.get("class") or "").split()]
    assert "the state of charge is not counted: the bars stay dark" in _texts(svg)


def test_the_pack_current_moves_as_dots_in_its_direction_and_stands_still_without_one():
    """Blue into the pack, orange out of it, no dots without a current; around a FET that is off the way is its body
    diode; more current is faster; and the dots stand where the time of the tick puts them."""
    from bms_core.report.circuit import BLUE, DOT_PITCH, ORANGE, flow_of

    def flows(svg: str) -> list:
        return [el for el in ET.fromstring(svg).iter(f"{SVG}path") if "flow" in (el.get("class") or "").split()]

    out = flows(circuit_svg(_state(i_pack_a=-20.0, i_cmd_a=-20.0)))
    assert len(out) == 1 and out[0].get("class") == "flow" and out[0].get("stroke") == ORANGE
    assert out[0].get("data-through") == "fets"
    into = flows(circuit_svg(_state(i_pack_a=5.0, i_cmd_a=5.0)))
    assert len(into) == 1 and into[0].get("class") == "flow flow-back" and into[0].get("stroke") == BLUE
    assert flows(circuit_svg(_state())) == [] and flows(circuit_svg(_state(i_pack_a=0.004))) == []
    over_chg = flows(circuit_svg(_state(i_pack_a=-10.0, charge_enable=False)))[0]
    over_dsg = flows(circuit_svg(_state(i_pack_a=3.0, discharge_enable=False)))[0]
    assert over_chg.get("data-through") == "charge-diode" and over_dsg.get("data-through") == "discharge-diode"
    assert len({out[0].get("d"), over_chg.get("d"), over_dsg.get("d")}) == 3      # three different ways
    assert flow_of(0.0, 1.0) is None and flow_of(-0.004, 1.0) is None
    slow, fast, most = flow_of(-5.0, 0.0), flow_of(-20.0, 0.0), flow_of(-500.0, 0.0)
    assert (slow["period_s"], fast["period_s"], most["period_s"]) == (pytest.approx(1.2), pytest.approx(0.3), pytest.approx(0.3))
    assert flow_of(-1.0, 0.0)["period_s"] == pytest.approx(2.4)
    assert slow["direction"] == "discharge" and flow_of(5.0, 0.0)["direction"] == "charge"
    a, b = flow_of(-5.0, 10.0), flow_of(-5.0, 10.1)                               # one tick later: a twelfth of the pitch on
    assert (a["offset"] - b["offset"]) % DOT_PITCH == pytest.approx(DOT_PITCH * 0.1 / 1.2, abs=0.02)
    assert flow_of(5.0, 10.1)["offset"] == pytest.approx(-b["offset"], abs=0.011)  # the other direction, the other way
    one = flows(circuit_svg(_state(t_s=10.1, i_pack_a=-5.0)))[0]
    assert float(one.get("stroke-dashoffset")) == b["offset"] and "animation-duration:1.200s" in one.get("style")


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
