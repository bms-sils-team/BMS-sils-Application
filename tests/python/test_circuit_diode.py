"""The heat warning of the run picture for a current through a body diode (sample approved by the lead on 2026-11-24,
diode_hazard_sample_v1; bms_core/report/circuit.py).

A FET that is off while the other one is on carries the pack current through its body diode, which drops its forward
voltage and heats. Expectations, fixed before the first picture:

* without such a current the lamp BODY DIODE of the status board is dark and no FET is framed; the legend has the entry
  "a hazard" in every picture;
* with one, the lamp is on with the current and the time it has flowed without a break, the FET whose diode carries
  it has a dashed frame, and under its name stands the tag "! body diode <current> A · <time> s";
* the marks are in the hazard colour only while the power (declared forward voltage times the current) is above the
  declared limit; with no declared diode, or within the limit, they are in the colour of a pack state, and without a
  declaration the lamp says that the heat is not known;
* the frame is on the charge FET for a discharge and on the discharge FET for a charge;
* the marks are the same for a pack of 1, 4 and 96 series groups, and the tag covers no other text;
* which ticks count is the rule of the judge (bms_core/oracle/body_diode.py: the enables of the tick before): on a
  made log the picture and CHK-BODY-DIODE give the same times, tick for tick;
* a finished run and a live view read the declared diode from the pack of the run, and a run in which a diode carried
  a current without a declaration gets the sentence that says where to declare it.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from bms_core.oracle.body_diode import body_diode_check, body_diode_limit
from bms_core.oracle.checks import SignalLog
from bms_core.report.circuit import (CHG_X, DARK, DIODE_ADVICE, DSG_X, HAZARD, RAIL, WARN, circuit_svg, diode_advice,
                                     live_view, load_run_view, state_at)

SVG = "{http://www.w3.org/2000/svg}"
TS = 0.1
DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5}


def _rows(n: int, *, charge=None, discharge=None, current=None, ns: int = 3) -> dict:
    """The rows of a live log of n ticks: both enables on and no current unless given."""
    current = np.zeros(n) if current is None else np.asarray(current, dtype=float)
    rows = {"t": np.arange(n) * TS, "max_group_voltage_v": np.full(n, 4.15), "min_group_voltage_v": np.full(n, 4.14),
            "pack_current_a": current, "temperature_c": np.full(n, 25.0),
            "charge_enable": np.ones(n) if charge is None else np.asarray(charge, dtype=float),
            "discharge_enable": np.ones(n) if discharge is None else np.asarray(discharge, dtype=float),
            "fault_mask": np.zeros(n), "i_pack_a": current, "i_cmd_a": current}
    rows.update({f"v_group_{k + 1}": np.full(n, 4.15) for k in range(ns)})
    return rows


def _view(n: int = 200, *, pack: dict | None = None, ns: int = 3, **rows):
    return live_view(_rows(n, ns=ns, **rows), {"ns": ns, "np": 4, **(pack or {})})


def _after_an_overvoltage_trip(n: int = 200, amps: float = -9.82, **kw):
    """The charge FET goes off at tick 10 and the pack goes on discharging: the current of the ticks 11.. passes the
    body diode of the charge FET."""
    return _view(n, charge=[1.0] * 10 + [0.0] * (n - 10), current=np.full(n, amps), **kw)


def _texts(svg: str) -> list:
    return [el.text or "" for el in ET.fromstring(svg).iter(f"{SVG}text")]


def _marks(svg: str) -> dict:
    """The marks of a diode current in a picture: the lamp (fill, hazard), the frame (the FET, stroke, x) and the tag
    (fill, x, y, width, height); a key is missing when the picture has no such mark."""
    out = {}
    root = ET.fromstring(svg)
    for el in root.iter(f"{SVG}circle"):
        if el.get("data-lamp") == "BODY DIODE":
            out["lamp"] = (el.get("fill"), el.get("data-hazard"))
        if el.get("data-legend") == "hazard":
            out["legend"] = el.get("fill")
    for el in root.iter(f"{SVG}rect"):
        if el.get("data-diode") == "frame":
            out["frame"] = (el.get("data-fet"), el.get("stroke"), float(el.get("x")))
        if el.get("data-diode") == "tag":
            out["tag"] = (el.get("fill"), float(el.get("x")), float(el.get("y")), float(el.get("width")), float(el.get("height")))
    return out


# ----------------------------------------------------------------------------- no diode current
def test_without_a_diode_current_the_lamp_is_dark_and_no_fet_is_framed():
    quiet = _view(50, current=np.full(50, -8.0))                                   # both FETs on: the channel carries it
    refused = _view(50, charge=[1.0] * 10 + [0.0] * 40)                            # the charge FET off and no current
    cut_off = _view(50, discharge=[1.0] * 10 + [0.0] * 40)
    for view in (quiet, refused, cut_off):
        for k in (0, 10, 11, 49):
            state = state_at(view, k)
            assert state["diode"] is None
            svg = circuit_svg(state)
            assert _marks(svg) == {"lamp": (DARK, None), "legend": HAZARD}
            texts = _texts(svg)
            assert "BODY DIODE" in texts and "a hazard" in texts and not any("body diode" in t for t in texts)
            assert "heat not known" not in texts
    assert diode_advice(quiet) is None and diode_advice(refused) is None and diode_advice(None) is None


# ----------------------------------------------------------------------------- the current and its time
def test_the_lamp_and_the_tag_name_the_current_and_the_time_without_a_break():
    view = _after_an_overvoltage_trip()
    # tick 10: the charge FET has just gone off; its current flowed with both FETs on (the enables of tick 9)
    assert state_at(view, 10)["diode"] is None and not state_at(view, 10)["charge_enable"]
    first = state_at(view, 11)["diode"]
    assert first == {"fet": "charge", "current_a": 9.82, "for_s": pytest.approx(0.1)}
    state = state_at(view, 150)
    assert state["diode"] == {"fet": "charge", "current_a": 9.82, "for_s": pytest.approx(14.0)}
    svg = circuit_svg(state)
    texts = _texts(svg)
    assert "! body diode 9.82 A · 14.0 s" in texts and "9.82 A for 14.0 s" in texts and "heat not known" in texts
    assert "BODY DIODE" in texts and "!" in texts and not any(t.startswith("body diode:") for t in texts)
    # a break starts the time again: no current in the ticks 60..69
    current = np.full(200, -9.82)
    current[60:70] = 0.0
    broken = _view(200, charge=[1.0] * 10 + [0.0] * 190, current=current)
    assert state_at(broken, 59)["diode"]["for_s"] == pytest.approx(4.9) and state_at(broken, 65)["diode"] is None
    assert state_at(broken, 80)["diode"]["for_s"] == pytest.approx(1.1)
    assert "! body diode 9.82 A · 1.1 s" in _texts(circuit_svg(state_at(broken, 80)))
    # the charge FET comes on again at tick 120: its tick still carried the current through the diode, the next does not
    back = _view(200, charge=[1.0] * 10 + [0.0] * 110 + [1.0] * 80, current=np.full(200, -9.82))
    assert state_at(back, 120)["diode"]["for_s"] == pytest.approx(11.0) and state_at(back, 121)["diode"] is None


def test_a_state_made_by_hand_has_the_marks_without_a_time():
    state = {"t_s": 30.0, "ns": 4, "np": 4, "v_group": [4.15] * 4, "soc_group": [0.99] * 4, "i_pack_a": -5.78, "i_cmd_a": -5.78,
             "charge_enable": False, "discharge_enable": True, "trips": {"COV": True}, "seen": {}}
    svg = circuit_svg(state)
    assert "! body diode 5.78 A" in _texts(svg) and "5.78 A" in _texts(svg) and "heat not known" in _texts(svg)
    assert _marks(svg)["frame"][0] == "CHG FET" and _marks(svg)["lamp"] == (WARN, "0")
    assert "frame" not in _marks(circuit_svg({**state, "diode": None}))            # a state that says there is none


# ----------------------------------------------------------------------------- the colour
def test_the_hazard_colour_is_only_for_a_power_above_a_declared_limit():
    over = circuit_svg(state_at(_after_an_overvoltage_trip(pack={"body_diode": DIODE}), 150))        # 9.82 W against 2.5 W
    assert _marks(over)["lamp"] == (HAZARD, "1") and _marks(over)["frame"][1] == HAZARD and _marks(over)["tag"][0] == HAZARD
    # above the declared limit the lamp says FAIL with the time the limit was exceeded (the first tick through the diode)
    assert "FAIL at 1.1 s" in _texts(over) and "9.8 W > limit 2.5 W" in _texts(over) and "heat not known" not in _texts(over)
    within = circuit_svg(state_at(_after_an_overvoltage_trip(pack={"body_diode": {**DIODE, "max_power_w": 20.0}}), 150))
    assert _marks(within)["lamp"] == (WARN, "0") and _marks(within)["frame"][1] == WARN and _marks(within)["tag"][0] == WARN
    assert "9.8 W · limit 20 W" in _texts(within) and "! body diode 9.82 A · 14.0 s" in _texts(within)
    unknown = circuit_svg(state_at(_after_an_overvoltage_trip(), 150))
    assert _marks(unknown)["lamp"] == (WARN, "0") and _marks(unknown)["frame"][1] == WARN and "heat not known" in _texts(unknown)
    # exactly the limit is not above it
    at_the_limit = state_at(_after_an_overvoltage_trip(amps=-2.5, pack={"body_diode": DIODE}), 150)["diode"]
    assert (at_the_limit["power_w"], at_the_limit["limit_w"], at_the_limit["hazard"]) == (2.5, 2.5, False)
    assert state_at(_after_an_overvoltage_trip(amps=-2.51, pack={"body_diode": DIODE}), 150)["diode"]["hazard"] is True
    # a declaration that cannot be read is no declaration
    odd = _after_an_overvoltage_trip(pack={"body_diode": {"forward_voltage_v": "1"}})
    assert "limit_w" not in state_at(odd, 150)["diode"]
    # the legend entry has the hazard colour in every picture
    assert _marks(over)["legend"] == _marks(within)["legend"] == _marks(unknown)["legend"] == HAZARD


# ----------------------------------------------------------------------------- which FET
def test_the_frame_is_on_the_fet_whose_diode_carries_the_current():
    discharge = circuit_svg(state_at(_after_an_overvoltage_trip(), 150))
    assert _marks(discharge)["frame"] == ("CHG FET", WARN, CHG_X - 47) and _marks(discharge)["tag"][1:3] == (CHG_X - 47, RAIL + 61)
    n = 200
    charge = _view(n, discharge=[1.0] * 10 + [0.0] * (n - 10), current=np.full(n, 3.0))     # charged through the discharge FET
    state = state_at(charge, 150)
    assert state["diode"] == {"fet": "discharge", "current_a": 3.0, "for_s": pytest.approx(14.0)}
    svg = circuit_svg(state)
    assert _marks(svg)["frame"] == ("DSG FET", WARN, DSG_X - 47) and _marks(svg)["tag"][1:3] == (DSG_X - 47, RAIL + 61)
    assert "! body diode 3.00 A · 14.0 s" in _texts(svg)
    # the direction the open FET blocks is no diode current: a charge with the charge FET off, a discharge with the other
    assert state_at(_view(n, charge=[0.0] * n, current=np.full(n, 3.0)), 150)["diode"] is None
    assert state_at(_view(n, discharge=[0.0] * n, current=np.full(n, -3.0)), 150)["diode"] is None
    assert state_at(_view(n, charge=[0.0] * n, discharge=[0.0] * n, current=np.full(n, -3.0)), 150)["diode"] is None


# ----------------------------------------------------------------------------- every pack size
def _text_boxes(svg: str) -> list:
    """(text, x0, y0, x1, y1) of every text of a picture, each box rather too large: 0.62 of the font size per
    character, from one font size above the baseline to a third below it."""
    boxes = []
    for el in ET.fromstring(svg).iter(f"{SVG}text"):
        said = "".join(el.itertext())
        size = float(el.get("font-size") or 13)
        x, y = float(el.get("x")), float(el.get("y"))
        width = 0.62 * size * len(said)
        left = x - {"start": 0.0, "middle": width / 2.0, "end": width}[el.get("text-anchor") or "start"]
        boxes.append((said, left, y - size, left + width, y + size / 3.0))
    return boxes


@pytest.mark.parametrize("direction", ["discharge", "charge"])
def test_the_marks_are_the_same_for_every_pack_size_and_the_tag_covers_no_other_text(direction):
    n, seen = 4000, []
    for ns in (1, 4, 96):
        if direction == "discharge":
            view = _view(n, ns=ns, charge=[1.0] * 10 + [0.0] * (n - 10), current=np.full(n, -123.45), pack={"body_diode": DIODE})
        else:
            view = _view(n, ns=ns, discharge=[1.0] * 10 + [0.0] * (n - 10), current=np.full(n, 123.45), pack={"body_diode": DIODE})
        state = {**state_at(view, n - 1), "bus_capacitance_f": 0.00047}         # the long numbers and every typed label
        svg = circuit_svg(state, wire_mohm=12.5, pchg_ohm=47.0, pdsg_ohm=100.0)
        marks = _marks(svg)
        assert f"! body diode 123.45 A · {(n - 11) * TS:.1f} s" in _texts(svg) and f"Pack {ns}S4P" in _texts(svg)
        _, x, y, width, height = marks["tag"]
        covered = [said for said, x0, y0, x1, y1 in _text_boxes(svg)
                   if not said.startswith("! body diode") and x0 < x + width and x1 > x and y0 < y + height and y1 > y]
        assert covered == [], (ns, covered)
        # its own text is 165.0 px wide in Segoe UI Bold at 11.5 px (measured with PIL on 2026-11-24) and sits in its middle
        (own,) = [el for el in ET.fromstring(svg).iter(f"{SVG}text") if (el.text or "").startswith("! body diode")]
        assert width >= 165.0 + 10.0 and float(own.get("x")) == pytest.approx(x + width / 2.0) and own.get("text-anchor") == "middle"
        seen.append(marks)
    assert seen[0] == seen[1] == seen[2]


# ----------------------------------------------------------------------------- the picture and the judge
def test_the_picture_counts_the_ticks_the_judge_counts():
    """A made log with the charge FET off twice, the discharge FET off once, a tick of the direction the open FET
    blocks, currents below the residual level and the limit crossed for a part of the time."""
    n = 400
    charge, discharge, current = np.ones(n), np.ones(n), np.zeros(n)
    charge[20:120] = 0.0
    current[20:90] = -2.0                     # within 2.5 W
    current[90:130] = -6.0                    # above it, and still flowing in the ticks after the FET is on again
    charge[200:260] = 0.0
    current[200:260] = -0.004                 # below the residual current: no current
    current[230:240] = 4.0                    # a charge with the charge FET off: not this diode
    discharge[300:360] = 0.0
    current[301:350] = 3.0                    # a charge through the diode of the discharge FET
    view = live_view(_rows(n, charge=charge, discharge=discharge, current=current), {"ns": 3, "np": 4, "body_diode": DIODE})
    log = SignalLog(t=np.arange(n) * TS, ts_s=TS, signals={"pack_current_a": current}, tripped={}, charge_enable=charge,
                    discharge_enable=discharge, status=np.zeros(n), fault_mask=np.zeros(n))
    judged = body_diode_check(log, {"t": np.arange(n) * TS, "i_pack_a": current}, body_diode_limit(DIODE), "REQ-A").measured["by_fet"]
    states = [state_at(view, k)["diode"] for k in range(n)]
    for fet in ("charge", "discharge"):
        mine = [d for d in states if d and d["fet"] == fet]
        assert len(mine) * TS == pytest.approx(judged[fet]["conducting_s"]) and len(mine) > 0
        assert max(d["for_s"] for d in mine) == pytest.approx(judged[fet]["longest_stretch_s"])
        assert sum(1 for d in mine if d["hazard"]) * TS == pytest.approx(judged[fet]["over_limit_s"])
        assert max(d["current_a"] for d in mine) == pytest.approx(judged[fet]["peak_current_a"])
    assert judged["charge"]["conducting_s"] == pytest.approx(10.0) and judged["discharge"]["conducting_s"] == pytest.approx(4.9)


# ----------------------------------------------------------------------------- the declared diode of a run
def _run_folder(folder: Path, pack: dict, n: int = 60) -> Path:
    """A finished run of n ticks whose charge FET is off from tick 10 on while the pack discharges with 5 A."""
    folder.mkdir(parents=True, exist_ok=True)
    head = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,trip_cov,trip_cuv,trip_occ,trip_ocd,"
            "trip_ot,trip_ut,charge_enable,discharge_enable,fault_mask,count_cov,count_cuv,count_occ,count_ocd,count_ot,count_ut")
    lines = [head] + [f"{k * TS:.1f},4.15,4.14,-5,25,0,{int(k >= 10)},0,0,0,0,0,{int(k < 10)},1,{int(k >= 10)},0,0,0,0,0,0" for k in range(n)]
    (folder / "signals.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plant = ["t,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a"] + [f"{k * TS / 2:.2f},4.15,4.14,4.15,-5,-5" for k in range(2 * n - 1)]
    (folder / "plant.csv").write_text("\n".join(plant) + "\n", encoding="utf-8")
    job = {"pack": {"ns": 3, "np": 4, "initial_soc": 0.9, **pack}, "stimulus": {"mode": "plant", "ts_s": TS, "stop_time_s": (n - 1) * TS,
                                                                           "request": {"t": [0.0], "i_a": [-5.0]}}}
    (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return folder


def test_a_finished_run_reads_the_declared_diode_and_says_where_to_declare_one(tmp_path):
    declared = load_run_view(_run_folder(tmp_path / "declared", {"body_diode": {**DIODE, "for_s": 0.0}}))
    state = state_at(declared, 50)
    assert state["diode"] == {"fet": "charge", "current_a": 5.0, "for_s": pytest.approx(4.0), "power_w": 5.0, "limit_w": 2.5,
                              "hazard": True}
    texts = _texts(circuit_svg(state))
    assert "! body diode 5.00 A · 4.0 s" in texts and "FAIL at 1.1 s" in texts and "5.0 W > limit 2.5 W" in texts
    assert diode_advice(declared) is None                                          # it is declared: nothing to say
    plain = load_run_view(_run_folder(tmp_path / "plain", {}))
    assert "limit_w" not in state_at(plain, 50)["diode"] and "heat not known" in _texts(circuit_svg(state_at(plain, 50)))
    # ("... on page ① ..." until 2026-11-29: the inputs of the diode moved to page ⑤, where a run is started)
    assert diode_advice(plain) == DIODE_ADVICE == ("Declare the diode on page ⑤ (forward voltage, the power it takes) to see "
                                                  "its heat and have it judged.")
    # the sentence is about the run, not about the moment that is shown
    assert state_at(plain, 5)["diode"] is None and diode_advice(plain) == DIODE_ADVICE
