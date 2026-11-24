"""The box of the picture that says what asks the pack for current (bms_core/report/circuit.py, sample of 2026-11-24).

A charge used to read "Charger" with "16.8 V set (4.2 V x Ns)", whatever the scenario declared: a voltage that never
limited anything. Now the box says what the run has. Expectations:

* a declared charger (``stimulus.charger``, CC-CV) reads "Charger" with the lamps CC and CV, the pack current, its
  current setting and its voltage limit (the voltage per series group times the number of groups);
* CC and CV are decided from the logged pack current and the request, and for a real run of the charger with the
  shipped pack model they are the phases the engine counted;
* a load reads "Load", with the lamps DRIVE and BRAKE only when the scenario returns current, and a braking load
  names what it returns as a part of the largest current it draws;
* a charge request of a scenario that declares no charger and never discharges reads "Charge current" / "source" and
  "no voltage limit";
* a view without the request of its scenario, and a state made by hand, are drawn from the request alone.

The run of the charger builds the shipped native example with MSVC x64 and is skipped without it.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.pyengine.adapter import run_job_python
from bms_core.pyengine.cells import load_cell
from bms_core.report.circuit import CHARGE, DISCHARGE, charger_phase, circuit_svg, live_view, load_run_view, state_at
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import charge_scenario
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
SVG = "{http://www.w3.org/2000/svg}"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
CHARGER = {"kind": "charger", "set_a": 9.8, "group_voltage_v": 4.2, "limit_v": 16.8, "cutoff_a": None}


def _texts(svg: str) -> list[str]:
    return [el.text or "" for el in ET.fromstring(svg).iter(f"{SVG}text")]


def _lamps(svg: str) -> dict:
    """The lamps of the source box: name -> (lit, fill)."""
    return {el.get("data-lamp"): (el.get("data-on") == "1", el.get("fill")) for el in ET.fromstring(svg).iter(f"{SVG}rect")
            if el.get("data-lamp") in ("CC", "CV", "DRIVE", "BRAKE")}


def _box(svg: str) -> str:
    return next(el.get("data-source") for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("data-source"))


def _state(**over) -> dict:
    s = {"t_s": 10.0, "ns": 4, "np": 4, "v_group": [3.98] * 4, "soc_group": [0.6] * 4, "i_pack_a": 0.0, "i_cmd_a": 0.0,
         "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
    s.update(over)
    return s


def test_the_phase_of_a_charger_is_read_from_the_pack_current_and_the_request():
    assert charger_phase(9.8, 9.8, True) == "cc" and charger_phase(9.8, 9.7999, True) == "cc"     # the logs round
    assert charger_phase(9.8, 3.21, True) == "cv" and charger_phase(9.8, 9.79, True) == "cv"
    assert charger_phase(9.8, 0.0, True) == "cv"                 # nothing with the FET on and no cut-off: at its limit
    assert charger_phase(9.8, 0.0, True, cutoff_a=0.5) == "stopped"
    assert charger_phase(9.8, 0.0, False) == "refused" and charger_phase(9.8, 0.0, False, cutoff_a=0.5) == "refused"
    assert charger_phase(9.8, 9.8, False) == "cc"                # the FET permission acts one tick later


def test_a_declared_charger_shows_its_phase_its_setting_and_its_limit():
    cc = circuit_svg(_state(i_pack_a=9.8, i_cmd_a=9.8, request_a=9.8, source=CHARGER))
    texts = _texts(cc)
    assert _box(cc) == "charger" and "Charger" in texts and "9.80 A" in texts
    assert "set 9.80 A" in texts and "limit 16.80 V" in texts and "15.920 V at the terminals" in texts
    assert _lamps(cc) == {"CC": (True, CHARGE), "CV": (False, "#ffffff")}
    assert not any("V set" in t for t in texts) and "no voltage limit" not in texts
    cv = circuit_svg(_state(i_pack_a=3.21, i_cmd_a=3.21, request_a=9.8, v_group=[4.2] * 4, source=CHARGER))
    texts = _texts(cv)
    assert "3.21 A" in texts and "set 9.80 A" in texts and "16.80 V held" in texts and "limit 16.80 V" not in texts
    assert _lamps(cv) == {"CC": (False, "#ffffff"), "CV": (True, CHARGE)}
    # with a cut-off the charger ends its charge: neither lamp, and the box says where it stopped
    done = circuit_svg(_state(request_a=9.8, v_group=[4.2] * 4, source={**CHARGER, "cutoff_a": 0.5}))
    assert "stopped at 0.5 A" in _texts(done) and _lamps(done) == {"CC": (False, "#ffffff"), "CV": (False, "#ffffff")}
    # the open charge FET refuses a charger, which then gives nothing by itself: no word about a bus that rises
    off = circuit_svg(_state(request_a=9.8, charge_enable=False, trips={"COV": True}, source=CHARGER))
    texts = _texts(off)
    assert "refused by the CHG FET" in texts and "limit 16.80 V" in texts and not any(_lamps(off)[n][0] for n in ("CC", "CV"))
    assert any(t.startswith("The open CHG FET refuses the charge current. A charger stops by itself") for t in texts)
    assert not any("has no bus" in t for t in texts)


def test_a_load_has_drive_and_brake_only_when_it_returns_current():
    plain = circuit_svg(_state(i_pack_a=-20.0, i_cmd_a=-20.0, request_a=-20.0,
                               source={"kind": "load", "regenerates": False, "braking": False, "load_a": 20.0}))
    texts = _texts(plain)
    assert _box(plain) == "load" and "Load" in texts and "request −20.00 A" in texts and "current source" in texts
    assert _lamps(plain) == {} and "DRIVE" not in texts
    source = {"kind": "load", "regenerates": True, "braking": False, "load_a": 20.0}
    drive = circuit_svg(_state(i_pack_a=-20.0, i_cmd_a=-20.0, request_a=-20.0, source=source))
    assert _lamps(drive) == {"DRIVE": (True, DISCHARGE), "BRAKE": (False, "#ffffff")}
    assert "−20.00 A" in _texts(drive) and "current source" in _texts(drive)
    brake = circuit_svg(_state(i_pack_a=6.0, i_cmd_a=6.0, request_a=6.0, source={**source, "braking": True}))
    texts = _texts(brake)
    assert _lamps(brake) == {"DRIVE": (False, "#ffffff"), "BRAKE": (True, CHARGE)}
    assert "Load" in texts and "request 6.00 A" in texts and "returned: 30 %" in texts and "of 20 A drawn" in texts
    assert "no voltage limit" not in texts and "Charger" not in texts
    # a braking load that the open charge FET refuses is the source that cannot stop: the picture says so
    refused = _texts(circuit_svg(_state(request_a=6.0, charge_enable=False, source={**source, "braking": True})))
    assert "refused by the CHG FET" in refused and any("The pack model has no bus" in t for t in refused)


def test_a_charge_without_a_charger_is_a_current_source_without_a_voltage_limit():
    svg = circuit_svg(_state(i_pack_a=4.0, i_cmd_a=4.0, request_a=4.0, source={"kind": "charge_source"}))
    texts = _texts(svg)
    assert _box(svg) == "charge_source" and "Charge current" in texts and "source" in texts and "Charger" not in texts
    assert "4.00 A" in texts and "request 4.00 A" in texts and "no voltage limit" in texts and _lamps(svg) == {}
    assert "15.920 V at the terminals" in texts and not any("V set" in t for t in texts)
    # a state made by hand has the request alone: a charge request is then that current source, a discharge a load
    by_hand = circuit_svg(_state(i_pack_a=4.0, i_cmd_a=4.0))
    assert _box(by_hand) == "charge_source" and "no voltage limit" in _texts(by_hand)
    assert _box(circuit_svg(_state(i_pack_a=-4.0, i_cmd_a=-4.0))) == "load"
    none = circuit_svg(_state())
    assert _box(none) == "none" and "No request" in _texts(none) and "request 0.00 A" in _texts(none)


def _rows(n: int = 6) -> dict:
    return {"t": np.arange(n) * 0.1, "max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.6),
            "pack_current_a": np.zeros(n), "temperature_c": np.full(n, 25.0), "charge_enable": np.ones(n),
            "discharge_enable": np.ones(n), "fault_mask": np.zeros(n), "v_group_1": np.full(n, 3.6), "v_group_2": np.full(n, 3.7),
            "v_group_3": np.full(n, 3.65), "i_pack_a": np.zeros(n), "i_cmd_a": np.zeros(n)}


def test_the_view_knows_what_asks_for_current_in_every_tick():
    rows = _rows()
    request = {"t": [0.0, 0.2, 0.4], "i_a": [0.0, 9.8, -5.0]}
    with_charger = live_view(rows, request=request, charger={"group_voltage_v": 4.2, "cutoff_a": 0.3})
    assert state_at(with_charger, 0)["source"] == {"kind": "none"}
    assert state_at(with_charger, 2)["source"] == {"kind": "charger", "set_a": 9.8, "group_voltage_v": 4.2,
                                                    "limit_v": pytest.approx(12.6), "cutoff_a": 0.3}        # 3 groups
    # the charge part is the charger's: the load of this scenario returns nothing itself
    assert state_at(with_charger, 5)["source"] == {"kind": "load", "regenerates": False, "braking": False, "load_a": 5.0}
    # without a charger the same request is a load that regenerates, and more than it draws at that
    regen = live_view(rows, request=request)
    assert state_at(regen, 2)["source"] == {"kind": "load", "regenerates": True, "braking": True, "load_a": 5.0}
    assert state_at(regen, 5)["source"] == {"kind": "load", "regenerates": True, "braking": False, "load_a": 5.0}
    assert "returned: 196 %" in _texts(circuit_svg(state_at(regen, 2)))             # the picture says what the file asks
    # a scenario that only charges, without a charger: a current source
    assert state_at(live_view(rows, request={"t": [0.0], "i_a": [4.0]}), 3)["source"] == {"kind": "charge_source"}
    # a declaration that cannot be read is no charger for the picture (the writer of the job refuses it before a run)
    for bad in ({"group_voltage_v": "high"}, {"cutoff_a": 1.0}, {"group_voltage_v": -4.2}, [4.2], "4.2"):
        assert state_at(live_view(rows, request={"t": [0.0], "i_a": [4.0]}, charger=bad), 3)["source"] == {"kind": "charge_source"}
    # a view that does not know the request of its scenario has no source, and the picture reads the pack current
    assert state_at(live_view(rows), 3)["source"] is None
    assert _box(circuit_svg(state_at(live_view(rows), 3))) == "none"


def test_chargers_that_come_and_go_are_the_source_only_in_their_time():
    """The scenario of a run whose source was changed by hand (job/1, fourth addition of 2026-11-24): a load that
    brakes, nothing from tick 11, a charger from tick 21 to tick 30, a load from tick 31. The breakpoints of the
    changes lie half a tick before their tick."""
    rows = _rows(40)
    request = {"t": [0.0, 0.5, 1.0, 1.05, 2.05, 3.05], "i_a": [-20.0, 6.0, -20.0, 0.0, 9.8, -5.0]}
    view = live_view(rows, request=request, charger=[{"group_voltage_v": 4.2, "from_s": 2.05, "until_s": 3.05}])
    braking = {"kind": "load", "regenerates": True, "braking": True, "load_a": 20.0}
    assert state_at(view, 6)["source"] == braking                    # its own braking: no charger is there yet
    assert state_at(view, 10)["source"] == {**braking, "braking": False}
    assert state_at(view, 11)["source"] == state_at(view, 20)["source"] == {"kind": "none"}
    charger = {"kind": "charger", "set_a": 9.8, "group_voltage_v": 4.2, "limit_v": pytest.approx(12.6), "cutoff_a": None}
    assert state_at(view, 21)["source"] == state_at(view, 30)["source"] == charger
    assert state_at(view, 31)["source"] == {**braking, "braking": False}
    assert _box(circuit_svg(state_at(view, 25))) == "charger" and _box(circuit_svg(state_at(view, 15))) == "none"
    # two chargers one after the other; an entry that cannot be read is left out and the others stay
    two = live_view(rows, request={"t": [0.0], "i_a": [4.0]},
                    charger=[{"group_voltage_v": 4.2, "until_s": 1.0}, {"group_voltage_v": "x", "from_s": 1.0, "until_s": 2.0},
                             {"group_voltage_v": 4.1, "cutoff_a": 0.5, "from_s": 2.0}])
    assert state_at(two, 9)["source"]["group_voltage_v"] == 4.2 and state_at(two, 10)["source"] == {"kind": "charge_source"}
    assert state_at(two, 20)["source"] == {"kind": "charger", "set_a": 4.0, "group_voltage_v": 4.1,
                                            "limit_v": pytest.approx(12.3), "cutoff_a": 0.5}
    # one object with a time is a charger for that part of the run
    part = live_view(rows, request={"t": [0.0], "i_a": [4.0]}, charger={"group_voltage_v": 4.2, "from_s": 1.5})
    assert state_at(part, 14)["source"] == {"kind": "charge_source"} and state_at(part, 15)["source"]["kind"] == "charger"


@needs_msvc
def test_cc_and_cv_of_a_run_of_the_charger_are_the_phases_the_engine_counted(tmp_path):
    """3S4P at 50 % with 8 A and a setting 70 mV per group above the open-circuit voltage (the run of
    test_pyengine_charger.py): constant current first, the voltage limit later. The picture decides the phase of
    every tick from plant.csv and the request, and that is the phase the engine counted."""
    cell = load_cell("S5")
    col = int(np.argmin(np.abs(np.asarray(cell.temp_bp_k, float) - 298.15)))
    setting = round(float(np.interp(0.5, np.asarray(cell.soc_bp, float), np.asarray(cell.ocv_v, float)[:, col])) + 0.070, 6)
    spec = charge_scenario("SCN-CHARGE-PICTURE-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=8.0,
                           stop_time_s=60.0, ts_s=0.1, group_voltage_v=setting)
    spec.pack = {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.5}
    rs = load_requirement_set(M50T)
    job = scenario_to_job(spec, json.loads(NATIVE.read_text(encoding="utf-8")), json.loads(PARAMS.read_text(encoding="utf-8")),
                          ts_s=rs.ts_s, coverage=False)
    (tmp_path / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    res = run_job_python(tmp_path / "job.json", tmp_path, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    facts = res["kernel"]["charger"]
    first = int(round(facts["first_voltage_limited_s"] / 0.1))
    assert 100 < first < 590, "the run must hold both phases"
    view = load_run_view(tmp_path)
    states = [state_at(view, k) for k in range(len(view["t"]))]
    assert all(s["source"] == {"kind": "charger", "set_a": 8.0, "group_voltage_v": setting, "limit_v": pytest.approx(3 * setting),
                               "cutoff_a": None} for s in states)
    phases = [charger_phase(8.0, s["i_pack_a"], s["charge_enable"]) for s in states]
    assert phases == ["cc"] * first + ["cv"] * (len(states) - first)
    assert (phases.count("cc"), phases.count("cv")) == (facts["ticks"]["current_limited"], facts["ticks"]["voltage_limited"])
    before, after = circuit_svg(states[first - 1]), circuit_svg(states[first + 50])
    assert _lamps(before) == {"CC": (True, CHARGE), "CV": (False, "#ffffff")}
    assert _lamps(after) == {"CC": (False, "#ffffff"), "CV": (True, CHARGE)}
    assert "set 8.00 A" in _texts(before) and f"limit {3 * setting:.2f} V" in _texts(before)
    assert f"{3 * setting:.2f} V held" in _texts(after) and f"{states[first + 50]['i_pack_a']:.2f} A" in _texts(after)
    # the terminals of the picture are at the pack voltage, which in the voltage-limited phase is the setting
    assert f"{3 * setting:.3f} V at the terminals" in _texts(after)
