"""The tap of the board current is part of every picture (bms_core/report/circuit.py; asked for by the lead on
2026-11-24: "at 0 mA only the current does not flow, and with a discharge current it flows there").

Decision for a run that declares no board current (an older run, a run of the MATLAB engine, the default run of the
app): it has the tap too. The simulation of such a run drew nothing for the board, and that is what the picture says:
a grey line without a flow and "0 mA". It does not say that a current was declared: the note under the picture about
the board current is only for a run that declares one, and the current of the FET path of such a run is its pack
current, as before.

Expectations:

* a run without the declaration: the two lines of the tap in grey, "board" and "0 mA", no flow along it, no note; the
  current through the FETs and the meter are the pack current, also while the pack discharges; for 3S4P, 2S2P and
  5S4P, in a live view and for a saved run folder;
* a declared current of 0: the same picture, and the note of a declared board;
* a declared current above 0: the tap carries it, as before;
* a DUT with an IC: the tap enters above the IC box and leaves under the host box.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from bms_core.report.circuit import INK, SOFT, TAP_X, circuit_svg, live_view, load_run_view, state_at
from test_circuit_board import SVG, _tap, _texts
from test_circuit_diode import _rows

ROOT = Path(__file__).resolve().parents[2]
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NOTE = "The board draws its current from the cells while the firmware holds its supply."
GAUGE = {"sources": ["dut/examples/gauge_host_smbus/sim/virtual_gauge.c"], "telemetry_entry": "bms_dut_telemetry_v2"}


def _tap_lines(svg: str) -> list:
    return sorted((float(el.get("y1")), float(el.get("y2"))) for el in ET.fromstring(svg).iter(f"{SVG}line")
                  if el.get("x1") == el.get("x2") == str(TAP_X))


@pytest.mark.parametrize("ns,np_cells", [(3, 4), (2, 2), (5, 4)])
def test_a_run_that_declares_no_board_current_has_the_tap_without_a_flow(ns, np_cells):
    view = live_view(_rows(60, ns=ns, current=np.full(60, -5.0)), {"ns": ns, "np": np_cells}, request={"t": [0.0], "i_a": [-5.0]})
    state = state_at(view, 30)
    assert state["board_current"] is None and view["board_declared"] is False
    svg = circuit_svg(state)
    texts = _texts(svg)
    assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False} and _tap_lines(svg) == [(150.0, 290.0), (410.0, 570.0)]
    assert "board" in texts and [t for t in texts if t.endswith(" mA")] == ["0 mA"] and "MCU off" not in texts
    assert not any(NOTE in t for t in texts) and f"Pack {ns}S{np_cells}P" in texts
    # nothing of the current changes: the meter, "I pack" and the box of the load read the pack current
    assert texts.count("−5.00") >= 2 and "−5.00 A" in texts


def test_a_saved_run_of_before_the_key_has_the_tap_too():
    view = load_run_view(RECORDED)
    assert view is not None and view["board_declared"] is False
    for k in (0, len(view["t"]) // 2, len(view["t"]) - 1):
        svg = circuit_svg(state_at(view, k))
        assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False} and "0 mA" in _texts(svg) and "board" in _texts(svg)
        assert not any(NOTE in t for t in _texts(svg))


def test_a_declared_current_of_zero_and_one_above_it():
    rows = _rows(60, current=np.full(60, -5.0))
    zero = live_view(rows, {"ns": 3, "np": 4, "board_current_a": 0.0}, request={"t": [0.0], "i_a": [-5.0]})
    state = state_at(zero, 30)
    assert state["board_current"] == {"current_a": 0.0, "hold": None}
    svg = circuit_svg(state)
    assert _tap(svg) == {"lines": [SOFT, SOFT], "flows": False} and "0 mA" in _texts(svg) and any(NOTE in t for t in _texts(svg))
    rows["i_pack_a"] = rows["i_cmd_a"] - 0.04                          # the cells give 40 mA more than passes the FETs
    drawing = live_view(rows, {"ns": 3, "np": 4, "board_current_a": 0.04}, request={"t": [0.0], "i_a": [-5.0]})
    svg = circuit_svg(state_at(drawing, 30))
    assert _tap(svg) == {"lines": [INK, INK], "flows": True} and "40 mA" in _texts(svg) and "0 mA" not in _texts(svg)


def test_the_tap_of_a_dut_with_an_ic_leaves_under_the_host_box():
    view = live_view(_rows(60, current=np.full(60, -5.0)), {"ns": 3, "np": 4}, dut=GAUGE)
    svg = circuit_svg(state_at(view, 30))
    assert _tap_lines(svg) == [(150.0, 290.0), (466.0, 570.0)] and _tap(svg)["lines"] == [SOFT, SOFT]
    assert "0 mA" in _texts(svg) and "Gauge IC (virtual)" in _texts(svg)
