"""The picture of a DUT with a gauge IC or an AFE: an IC box and a host MCU firmware box with the bus between them
(bms_core/report/circuit.py; asked for by the lead on 2026-11-24 after the video of a lost bus: the one box showed
what the simulation gives the DUT, which is what the IC measures, so with the bus lost its values went on changing).

Expectations:

* the kind of IC is read from the sources of the DUT: the virtual gauge (also through its data flash file, and as the
  copy an adapter builds with), the virtual AFE, or none;
* a DUT with an IC: the IC box with its name, what it measures (the inputs of the DUT) and the words that it drives
  the FETs; the control lines of the FETs end at it; under it the bus with its name; under that the host box with
  the status word and the four values of the telemetry of the firmware. The terminals box stands below, and no two
  texts of the picture overlap. For 3S4P, 2S2P and 5S4P;
* while the bus is lost the bus carries the tag ERR and the words that no transfer is answered, every value of the
  host box reads "No data", and the IC box goes on with what it measures; after the bus is back the values are back;
* a firmware without a telemetry entry: a sentence in the host box and no value, nothing made up from the inputs; a
  run that goes on (its log has no telemetry): the sentence that the values come after the run, and "No data" while
  the bus is lost;
* a DUT without an IC has the one box it had, and its picture is the picture it was.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

from bms_core.report.circuit import (BLUE, BUS_LOST_TAG, HOST_LATER, HOST_SILENT, NO_DATA, circuit_svg, dut_ic, live_view,
                                     load_run_view, state_at)
from test_circuit_diode import SVG, TS, _rows, _text_boxes, _texts

ROOT = Path(__file__).resolve().parents[2]
GAUGE = {"sources": ["dut/examples/gauge_host_smbus/firmware/host_app.c", "dut/examples/gauge_host_smbus/sim/virtual_gauge.c"],
         "telemetry_entry": "bms_dut_telemetry_v2"}
AFE = {"sources": ["dut/examples/afe_host_i2c/firmware/host_app.c", "dut/examples/afe_host_i2c/sim/virtual_afe.c"],
       "telemetry_entry": "bms_dut_telemetry_v2"}
NATIVE = {"sources": ["dut/examples/protection_v2/protection_v2.c"]}
IC_BOX, HOST_BOX = (316.0, 290.0, 336.0, 74.0), (316.0, 392.0, 336.0, 74.0)        # x, y, width, height
SHAPES = [(3, 4), (2, 2), (5, 4)]


def _run(folder: Path, dut: dict, *, ns: int = 3, np_cells: int = 4, n: int = 120, bus_lost=None, telemetry: bool = True,
         current: float = -5.0) -> Path:
    """A finished run of n ticks: the inputs of the DUT 4.150 V, 4.140 V, the current and 25 degC; the firmware holds
    values that differ a little from them (4.151 V, 4.139 V, 0.02 A less, 24.9 degC) and the status word 3."""
    folder.mkdir(parents=True, exist_ok=True)
    head = ("t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,trip_cov,trip_cuv,trip_occ,trip_ocd,"
            "trip_ot,trip_ut,charge_enable,discharge_enable,fault_mask")
    (folder / "signals.csv").write_text("\n".join([head] + [f"{k * TS:.1f},4.15,4.14,{current},25,0,0,0,0,0,0,0,1,1,0" for k in range(n)]) + "\n",
                                        encoding="utf-8")
    groups = ",".join(f"v_group_{g + 1}" for g in range(ns))
    (folder / "plant.csv").write_text("\n".join([f"t,{groups},i_pack_a,i_cmd_a"] + [
        f"{k * TS:.1f}," + ",".join(["4.15"] + ["4.14"] * (ns - 1)) + f",{current},{current}" for k in range(n)]) + "\n", encoding="utf-8")
    if telemetry:
        (folder / "telemetry.csv").write_text("\n".join(
            ["t,fw_max_group_voltage_v,fw_min_group_voltage_v,fw_pack_current_a,fw_temperature_c,fw_soc_pct,fw_status,fw_supply_hold,fw_spare"]
            + [f"{k * TS:.1f},4.151,4.139,{current + 0.02},24.9,71,3,1,{k}" for k in range(n)]) + "\n", encoding="utf-8")
    stimulus = {"mode": "plant", "ts_s": TS, "stop_time_s": (n - 1) * TS, "request": {"t": [0.0], "i_a": [current]}}
    if bus_lost is not None:
        stimulus["bus_lost"] = bus_lost
    (folder / "job.json").write_text(json.dumps({"pack": {"ns": ns, "np": np_cells, "initial_soc": 0.9}, "dut": dut, "stimulus": stimulus}),
                                     encoding="utf-8")
    return folder


def _boxes(svg: str) -> dict:
    return {el.get("data-box"): tuple(float(el.get(a)) for a in ("x", "y", "width", "height"))
            for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("data-box")}


def _bus_tags(svg: str) -> list:
    return [el for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("data-bus")]


def _overlaps(svg: str) -> list:
    """Pairs of texts whose boxes overlap, where one of the two stands in the area of the two boxes, the bus and the
    terminals box (each box rather too large, tests/python/test_circuit_diode.py)."""
    boxes = [b for b in _text_boxes(svg) if b[0].strip()]

    def here(b) -> bool:
        return 300 <= b[1] <= 740 and 280 <= b[2] <= 550

    return [(a[0], b[0]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
            if (here(a) or here(b)) and a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]


# ----------------------------------------------------------------------------- which DUT has an IC
def test_the_kind_of_ic_is_read_from_the_sources_of_the_dut():
    descriptors = {name: json.loads((ROOT / "dut" / name).read_text(encoding="utf-8")) for name in (
        "dut_gauge_host_smbus_example.json", "dut_afe_host_i2c_example.json", "dut_v2_example.json", "dut_v1_as_v2.json")}
    assert [dut_ic(d) for d in descriptors.values()] == ["gauge", "afe", None, None]
    # the gauge compiled through its data flash file, and the copy an adapter of team firmware builds with
    assert dut_ic({"sources": ["C:/fw/src/app.c", "C:/fw/adapter_ai/build_gauge_0123/virtual_gauge_flash.c"]}) == "gauge"
    assert dut_ic({"sources": ["C:/fw/src/app.c", "C:\\fw\\adapter_ai\\platform\\VIRTUAL_GAUGE.C"]}) == "gauge"
    assert dut_ic({"sources": ["C:/fw/src/gauge.c", "C:/fw/src/virtual_gauge_notes.c"]}) is None
    assert [dut_ic(x) for x in (None, {}, {"sources": None}, "virtual_gauge.c")] == [None, None, None, None]


# ----------------------------------------------------------------------------- two boxes
@pytest.mark.parametrize("ns,np_cells", SHAPES)
@pytest.mark.parametrize("dut,name,bus", [(GAUGE, "Gauge IC (virtual)", "SMBus"), (AFE, "AFE IC (virtual)", "I2C")])
def test_a_dut_with_an_ic_has_an_ic_box_and_a_host_box_with_the_bus_between(tmp_path, dut, name, bus, ns, np_cells):
    view = load_run_view(_run(tmp_path / "run", dut, ns=ns, np_cells=np_cells))
    assert view["ic"] == dut_ic(dut) and view["telemetry"] is True
    state = state_at(view, 60)
    assert state["ic"] == dut_ic(dut) and state["host"] == {"reports": True, "values": {
        "fw_max_group_voltage_v": 4.151, "fw_min_group_voltage_v": 4.139, "fw_pack_current_a": pytest.approx(-4.98), "fw_temperature_c": 24.9}}
    svg = circuit_svg(state)
    texts = _texts(svg)
    assert _boxes(svg) == {"ic": IC_BOX, "host": HOST_BOX} and "BMS firmware (DUT)" not in texts
    assert name in texts and "measures · drives the FETs" in texts and "V, I, T" in texts and bus in texts
    assert "Host MCU firmware (DUT)" in texts and "status word 3" in texts and f"Pack {ns}S{np_cells}P" in texts
    # the IC: the inputs of the DUT; the host: what the firmware holds
    for label, value in (("V max", "4.150 V"), ("V min", "4.140 V"), ("I", "−5.00 A"), ("T", "25.0 °C"),
                         ("V max seen", "4.151 V"), ("V min seen", "4.139 V"), ("I seen", "−4.98 A"), ("T seen", "24.9 °C")):
        assert label in texts and value in texts, (label, value)
    assert NO_DATA not in texts and _bus_tags(svg) == [] and HOST_SILENT not in texts and HOST_LATER not in texts
    # the control lines of the FETs end at the IC, and the terminals box stands under the host box
    lines = [(float(el.get("x1")), float(el.get("y1")), float(el.get("x2")), float(el.get("y2"))) for el in ET.fromstring(svg).iter(f"{SVG}line")]
    assert (449.0, 212.0, 449.0, 290.0) in lines and (584.0, 212.0, 584.0, 290.0) in lines
    terminals = next(el for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("x") == "520" and el.get("height") == "46")
    assert float(terminals.get("y")) >= HOST_BOX[1] + HOST_BOX[3] + 8
    assert _overlaps(svg) == []


@pytest.mark.parametrize("ns,np_cells", SHAPES)
def test_while_the_bus_is_lost_the_host_has_no_data_and_the_ic_goes_on(tmp_path, ns, np_cells):
    folder = _run(tmp_path / "run", GAUGE, ns=ns, np_cells=np_cells, bus_lost=[{"from_s": 4.05, "until_s": 8.05}])    # ticks 41 to 80
    view = load_run_view(folder)
    lost, before, after = (circuit_svg(state_at(view, k)) for k in (60, 30, 100))
    (tag,) = _bus_tags(lost)
    assert tag.get("data-bus") == "lost" and tag.get("fill") == BLUE
    assert IC_BOX[1] + IC_BOX[3] < float(tag.get("y")) and float(tag.get("y")) + float(tag.get("height")) < HOST_BOX[1]     # on the bus
    texts = _texts(lost)
    assert BUS_LOST_TAG == "ERR" and texts.count("ERR") == 1 and "SMBus: no transfer is answered" in texts
    assert texts.count(NO_DATA) == 4 and NO_DATA == "No data"
    for gone in ("4.151 V", "4.139 V", "−4.98 A", "24.9 °C"):
        assert gone not in texts                                          # nothing the firmware held before is shown as held
    for label, value in (("V max", "4.150 V"), ("V min", "4.140 V"), ("I", "−5.00 A"), ("T", "25.0 °C")):
        assert label in texts and value in texts                          # the IC goes on measuring
    assert "status word 3" in texts and "Gauge IC (virtual)" in texts and _overlaps(lost) == []
    for svg in (before, after):
        assert _bus_tags(svg) == [] and NO_DATA not in _texts(svg) and "4.151 V" in _texts(svg) and "SMBus" in _texts(svg)
    assert _boxes(lost) == _boxes(before) == {"ic": IC_BOX, "host": HOST_BOX}


def test_a_firmware_without_telemetry_gets_a_sentence_and_no_value(tmp_path):
    silent = load_run_view(_run(tmp_path / "silent", {"sources": GAUGE["sources"]}, telemetry=False))
    assert silent["telemetry"] is False and state_at(silent, 60)["host"]["reports"] is False
    texts = _texts(circuit_svg(state_at(silent, 60)))
    assert HOST_SILENT in texts and "Host MCU firmware (DUT)" in texts and "V max seen" not in texts and NO_DATA not in texts
    assert "4.150 V" in texts and texts.count("4.150 V") == 1             # the IC has it; nothing of it is put into the host box
    assert _overlaps(circuit_svg(state_at(silent, 60))) == []
    # with the bus lost such a firmware has no data either, and that is known without a telemetry
    lost = load_run_view(_run(tmp_path / "lost", {"sources": GAUGE["sources"]}, telemetry=False, bus_lost=[{"from_s": 2.05}]))
    assert _texts(circuit_svg(state_at(lost, 60))).count(NO_DATA) == 4 and HOST_SILENT not in _texts(circuit_svg(state_at(lost, 60)))


def test_a_run_that_goes_on_shows_what_the_firmware_holds_after_the_run():
    rows = _rows(100, current=np.full(100, -5.0))
    going = live_view(rows, {"ns": 3, "np": 4}, dut=GAUGE, bus_lost=[{"from_s": 4.05, "until_s": 8.05}])
    assert going["ic"] == "gauge" and going["telemetry"] is None
    texts = _texts(circuit_svg(state_at(going, 20)))
    assert HOST_LATER in texts and "V max seen" not in texts and "Gauge IC (virtual)" in texts and "SMBus" in texts
    lost = _texts(circuit_svg(state_at(going, 60)))
    assert lost.count(NO_DATA) == 4 and "ERR" in lost and HOST_LATER not in lost
    silent = live_view(rows, {"ns": 3, "np": 4}, dut={"sources": GAUGE["sources"]})
    assert silent["telemetry"] is False and HOST_SILENT in _texts(circuit_svg(state_at(silent, 20)))
    # a view that knows a time without the bus and not its DUT: an IC of no named kind
    unnamed = live_view(rows, {"ns": 3, "np": 4}, bus_lost=[{"from_s": 4.05}])
    texts = _texts(circuit_svg(state_at(unnamed, 60)))
    assert state_at(unnamed, 60)["ic"] == "ic" and "IC" in texts and "bus: no transfer is answered" in texts and texts.count(NO_DATA) == 4


# ----------------------------------------------------------------------------- one box, as it was
@pytest.mark.parametrize("ns,np_cells", SHAPES)
def test_a_dut_without_an_ic_has_the_one_box_it_had(tmp_path, ns, np_cells):
    view = load_run_view(_run(tmp_path / "run", NATIVE, ns=ns, np_cells=np_cells))
    state = state_at(view, 60)
    assert view["ic"] is None and state["ic"] is None and state["host"] is None
    svg = circuit_svg(state)
    texts = _texts(svg)
    assert "BMS firmware (DUT)" in texts and "Host MCU firmware (DUT)" not in texts and _boxes(svg) == {} and _bus_tags(svg) == []
    for label, value in (("V max seen", "4.150 V"), ("V min seen", "4.140 V"), ("I seen", "−5.00 A"), ("T seen", "25.0 °C")):
        assert label in texts and value in texts
    terminals = next(el for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("x") == "520" and el.get("height") == "46")
    assert terminals.get("y") == "452"
    # the picture of a state that knows nothing of an IC (made before the key existed) is this picture
    assert circuit_svg({k: v for k, v in state.items() if k not in ("ic", "host")}) == svg
    live = live_view(_rows(50), {"ns": ns, "np": np_cells}, dut=NATIVE)
    assert live["ic"] is None and "BMS firmware (DUT)" in _texts(circuit_svg(state_at(live, 20)))
