"""The way of the board current in the run picture (look agreed with the lead on 2026-11-24; bms_core/report/circuit.py).

A run that declares a board current (``pack.board_current_a``) has a tap from the + rail into the firmware box and
from its foot to the - rail. Expectations:

* not declared: a run without the declaration has the tap in grey, without a flow, with "0 mA" (since 2026-11-24;
  before that it had no tap), and its state says that nothing is declared;
* on: while the board draws, the tap carries small arrowheads and names "board" and the current in mA; the meter and
  "I pack" show what leaves the cells, and the box of the source and the way through the FETs the current of the FET
  path;
* off: when the firmware has let go of its supply the tap is grey, with "0 mA" and "MCU off" (a live view does not have
  the supply hold: "0 mA" alone);
* a board that draws through no FET is no current through a body diode: with the charge FET off and the discharge FET
  on, a pack current that is the board current alone lights no BODY DIODE lamp.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from bms_core.report.circuit import DARK, INK, SOFT, TAP_X, circuit_svg, live_view, load_run_view, state_at

SVG = "{http://www.w3.org/2000/svg}"
TS = 0.1
BOARD = {"board_current_a": 0.04}


def _rows(n: int, *, fet, board: float = 0.04, charge=None, discharge=None) -> dict:
    """The rows of a live log: the current of the FET path ``fet`` (n values) and a pack current that is it less the
    board current."""
    fet = np.asarray(fet, dtype=float)
    pack = fet - board
    return {"t": np.arange(n) * TS, "max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.69),
            "pack_current_a": pack, "temperature_c": np.full(n, 25.0),
            "charge_enable": np.ones(n) if charge is None else np.asarray(charge, dtype=float),
            "discharge_enable": np.ones(n) if discharge is None else np.asarray(discharge, dtype=float), "fault_mask": np.zeros(n),
            "v_group_1": np.full(n, 3.7), "v_group_2": np.full(n, 3.69), "v_group_3": np.full(n, 3.7), "i_pack_a": pack, "i_cmd_a": fet}


def _texts(svg: str) -> list:
    return [el.text or "" for el in ET.fromstring(svg).iter(f"{SVG}text")]


def _tap(svg: str) -> dict:
    """The tap of a picture: the stroke of its two lines (None: no tap), and whether a current runs along it."""
    root = ET.fromstring(svg)
    lines = [el.get("stroke") for el in root.iter(f"{SVG}line") if el.get("x1") == el.get("x2") == str(TAP_X)]
    return {"lines": lines, "flows": any(el.get("data-through") == "board" for el in root.iter(f"{SVG}path"))}


def test_a_run_without_a_board_current_has_the_tap_without_a_flow():
    """Since 2026-11-24 the tap is part of every picture (the lead asked for it): a run that declares no board current
    drew none, so its tap is grey, without a flow, and reads "0 mA". Until then such a run had no tap."""
    view = live_view(_rows(30, fet=np.full(30, -5.0), board=0.0), {"ns": 3, "np": 4})
    state = state_at(view, 20)
    assert state["board_current"] is None
    svg = circuit_svg(state)
    assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False}
    assert "board" in _texts(svg) and "0 mA" in _texts(svg) and "MCU off" not in _texts(svg)
    assert [t for t in _texts(svg) if t.endswith(" mA")] == ["0 mA"]
    assert not any("The board draws its current from the cells" in t for t in _texts(svg))
    # a state made by hand, as before this key: the same tap
    by_hand = {"t_s": 1.0, "ns": 3, "np": 4, "v_group": [3.7] * 3, "soc_group": [0.5] * 3, "i_pack_a": -5.0, "i_cmd_a": -5.0,
               "charge_enable": True, "discharge_enable": True, "trips": {}, "seen": {}}
    assert _tap(circuit_svg(by_hand)) == {"lines": [SOFT, SOFT], "flows": False}


def test_the_tap_carries_the_board_current_and_the_fets_the_current_of_the_fet_path():
    view = live_view(_rows(30, fet=np.full(30, -5.0)), {"ns": 3, "np": 4, **BOARD}, request={"t": [0.0], "i_a": [-5.0]})
    state = state_at(view, 20)
    assert abs(state["board_current"]["current_a"] - 0.04) < 1e-12 and state["board_current"]["hold"] is None
    svg = circuit_svg(state)
    texts = _texts(svg)
    assert _tap(svg) == {"lines": [INK, INK], "flows": True} and "board" in texts and "40 mA" in texts and "MCU off" not in texts
    assert "−5.04 A (discharge)" in texts and "−5.04" in texts          # the meter and "I pack": what leaves the cells
    assert "−5.00 A" in texts and "request −5.00 A" in texts            # the box of the source: the current of the FET path
    assert any("The board draws its current from the cells while the firmware holds its supply." in t for t in texts)
    # the discharge FET has cut the load: nothing passes the FETs, and the board still draws
    cut = live_view(_rows(30, fet=np.zeros(30), discharge=np.zeros(30)), {"ns": 3, "np": 4, **BOARD}, request={"t": [0.0], "i_a": [-5.0]})
    svg = circuit_svg(state_at(cut, 20))
    texts = _texts(svg)
    assert _tap(svg) == {"lines": [INK, INK], "flows": True} and "40 mA" in texts and "cut off by the DSG FET" in texts
    assert "−0.04 A (discharge)" in texts and "0.00 A" in texts and "request −5.00 A" in texts
    root = ET.fromstring(svg)
    assert [el.get("data-through") for el in root.iter(f"{SVG}path") if el.get("data-through")] == ["board"]   # no way through the FETs


def _finished(folder: Path, hold: list, drawn: list) -> Path:
    """A finished run whose firmware reports its supply hold and whose board draws ``drawn`` (A, per tick)."""
    n = len(hold)
    folder.mkdir(parents=True, exist_ok=True)
    head = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,trip_cov,trip_cuv,trip_occ,trip_ocd,"
            "trip_ot,trip_ut,charge_enable,discharge_enable,fault_mask,count_cov,count_cuv,count_occ,count_ocd,count_ot,count_ut")
    (folder / "signals.csv").write_text("\n".join([head] + [f"{k * TS:.1f},2.6,2.59,{-drawn[k]},25,0,0,1,0,0,0,0,1,0,2,0,0,0,0,0,0"
                                                           for k in range(n)]) + "\n", encoding="utf-8")
    (folder / "plant.csv").write_text("\n".join(["t,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a"] + [
        f"{j * TS / 2:.2f},2.6,2.59,2.6,{-drawn[min(j // 2, n - 1)]},0" for j in range(2 * n - 1)]) + "\n", encoding="utf-8")
    (folder / "telemetry.csv").write_text("\n".join(
        ["t,fw_max_group_voltage_v,fw_min_group_voltage_v,fw_pack_current_a,fw_temperature_c,fw_soc_pct,fw_status,fw_supply_hold,fw_spare"]
        + [f"{k * TS:.1f},2.6,2.59,{-drawn[k]},25,1,8,{hold[k]},NaN" for k in range(n)]) + "\n", encoding="utf-8")
    job = {"pack": {"ns": 3, "np": 4, "initial_soc": 0.002, **BOARD},
           "stimulus": {"mode": "plant", "ts_s": TS, "stop_time_s": (n - 1) * TS, "request": {"t": [0.0], "i_a": [-6.0]}}}
    (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return folder


def test_the_tap_is_grey_with_mcu_off_when_the_firmware_has_let_go_of_its_supply(tmp_path):
    hold = [1] * 20 + [0] * 20
    view = load_run_view(_finished(tmp_path / "run", hold, [0.04] * 21 + [0.0] * 19))
    assert view["board_declared"]
    drawing, off = state_at(view, 10), state_at(view, 30)
    assert abs(drawing["board_current"]["current_a"] - 0.04) < 1e-12 and drawing["board_current"]["hold"] is True
    assert off["board_current"] == {"current_a": 0.0, "hold": False}
    svg = circuit_svg(off)
    texts = _texts(svg)
    assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False} and "0 mA" in texts and "MCU off" in texts and "board" in texts
    assert "0.00 A (no current)" in texts
    on = circuit_svg(drawing)
    assert _tap(on) == {"lines": [INK, INK], "flows": True} and "40 mA" in _texts(on) and "MCU off" not in _texts(on)
    # a live view has no telemetry: a board that draws nothing is "0 mA", and nothing is said about the MCU
    quiet = live_view(_rows(30, fet=np.zeros(30), board=0.0), {"ns": 3, "np": 4, **BOARD})
    svg = circuit_svg(state_at(quiet, 20))
    assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False} and "0 mA" in _texts(svg) and "MCU off" not in _texts(svg)


def test_the_board_current_is_no_current_through_a_body_diode():
    """The charge FET is off (an over-voltage trip) and nothing is asked of the pack: the board alone draws. No FET
    carries that current, so no body diode does. Without the declaration the same pack current is a discharge through
    the diode of the charge FET, as before."""
    n = 60
    off = [1.0] * 10 + [0.0] * (n - 10)
    with_board = live_view(_rows(n, fet=np.zeros(n), charge=off), {"ns": 3, "np": 4, **BOARD})
    state = state_at(with_board, 50)
    assert state["diode"] is None and state["i_pack_a"] == -0.04
    lamp = next(el.get("fill") for el in ET.fromstring(circuit_svg(state)).iter(f"{SVG}circle") if el.get("data-lamp") == "BODY DIODE")
    assert lamp == DARK
    rows = _rows(n, fet=np.zeros(n), charge=off)
    rows["i_cmd_a"] = rows["i_pack_a"]                                   # a run without the key: one current
    without = live_view(rows, {"ns": 3, "np": 4})
    assert state_at(without, 50)["diode"]["fet"] == "charge" and abs(state_at(without, 50)["diode"]["current_a"] - 0.04) < 1e-12
