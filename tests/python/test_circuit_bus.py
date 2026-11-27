"""The picture of the closed loop while the bus between the host MCU and its IC is lost
(bms_core/report/circuit.py): a tag on the bus between the IC box and the host box.

Expectations:

* a view knows the times without the bus of its scenario (``stimulus.bus_lost``): a state of a tick in one of them
  says so, a state outside says no; an entry that cannot be read is left out;
* a view with such a time has an IC and a host: its picture has the two boxes (tests/python/test_circuit_ic_host.py),
  and in a tick of the time one tag "ERR" on the bus between them, with the words that no transfer is answered (until
  2026-11-24 the tag was "COM BUS LOST" inside the one firmware box); the picture of a tick outside has no tag, and
  the picture of a view without such a time is the one box it was;
* a saved run folder gives the same view from its job file.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import numpy as np

from bms_core.report.circuit import BLUE, BUS_LOST_TAG, circuit_svg, live_view, load_run_view, state_at
from test_circuit_source import SVG, _rows, _texts

IC_BOTTOM, HOST_TOP = 290 + 74, 392          # the bus runs between the IC box and the host box
BUS_X = 346                                  # the x of the bus line


def _tags(svg: str) -> list:
    return [el for el in ET.fromstring(svg).iter(f"{SVG}rect") if el.get("data-bus")]


def test_a_state_knows_whether_the_bus_is_lost_and_the_picture_tags_the_firmware_box():
    rows = _rows(100)
    # the times of a run whose bus was switched by hand lie half a tick before their ticks: ticks 41 to 80, and from 91
    view = live_view(rows, request={"t": [0.0], "i_a": [-5.0]}, bus_lost=[{"from_s": 4.05, "until_s": 8.05}, {"from_s": 9.05}])
    assert view["bus_lost"] == [(4.05, 8.05), (9.05, None)]
    lost = [k for k in range(100) if state_at(view, k)["bus_lost"]]
    assert lost == list(range(41, 81)) + list(range(91, 100))
    plain = live_view(rows, request={"t": [0.0], "i_a": [-5.0]})
    assert plain["bus_lost"] == [] and not any(state_at(plain, k)["bus_lost"] for k in range(100))
    # an entry that cannot be read is left out, and what is no list is no time at all
    odd = live_view(rows, bus_lost=[{"until_s": 3.0}, "x", {"from_s": "soon"}, {"from_s": 2.05, "until_s": None}, None])
    assert odd["bus_lost"] == [(2.05, None)] and live_view(rows, bus_lost={"from_s": 1.0})["bus_lost"] == []

    on, off = circuit_svg(state_at(view, 50)), circuit_svg(state_at(view, 85))
    (tag,) = _tags(on)
    assert tag.get("data-bus") == "lost" and tag.get("fill") == BLUE
    x, y, w, h = (float(tag.get(a)) for a in ("x", "y", "width", "height"))
    assert x < BUS_X < x + w and IC_BOTTOM < y and y + h < HOST_TOP      # on the bus, between the two boxes
    assert BUS_LOST_TAG == "ERR" and _texts(on).count("ERR") == 1
    assert "bus: no transfer is answered" in _texts(on) and "COM BUS LOST" not in _texts(on)
    assert _tags(off) == [] and "ERR" not in _texts(off) and "bus: no transfer is answered" not in _texts(off)
    assert "bus" in _texts(off) and "Host MCU firmware (DUT)" in _texts(off)     # the bus is there, without a mark
    # a view without a time without the bus has the one box it had
    same_tick = circuit_svg(state_at(plain, 50))
    assert _tags(same_tick) == [] and "BMS firmware (DUT)" in _texts(same_tick) and "Host MCU firmware (DUT)" not in _texts(same_tick)


def test_a_saved_run_gives_the_same_view_from_its_job_file(tmp_path):
    run = tmp_path / "RUN"
    run.mkdir()
    n = 60
    t = np.arange(n) * 0.1
    head = "t,max_group_voltage_v,min_group_voltage_v,pack_current_a,temperature_c,status,trip_cov,trip_cuv,trip_occ,trip_ocd,trip_ot,trip_ut,charge_enable,discharge_enable,fault_mask\n"
    (run / "signals.csv").write_text(head + "".join(f"{tk:.10g},3.7,3.6,-5,25,0,0,0,0,0,0,0,1,1,0\n" for tk in t), encoding="utf-8")
    (run / "plant.csv").write_text("t,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a\n"
                                   + "".join(f"{tk:.10g},3.6,3.7,3.65,-5,-5\n" for tk in t), encoding="utf-8")
    job = {"pack": {"ns": 3, "np": 4}, "stimulus": {"request": {"t": [0.0], "i_a": [-5.0]}, "bus_lost": [{"from_s": 2.05, "until_s": 4.05}]}}
    (run / "job.json").write_text(json.dumps(job), encoding="utf-8")
    view = load_run_view(run)
    assert view is not None and view["bus_lost"] == [(2.05, 4.05)]
    assert [k for k in range(n) if state_at(view, k)["bus_lost"]] == list(range(21, 41))
    assert len(_tags(circuit_svg(state_at(view, 30)))) == 1 and _tags(circuit_svg(state_at(view, 45))) == []
    # the same folder without the key: no time, no tag
    (run / "job.json").write_text(json.dumps({**job, "stimulus": {"request": job["stimulus"]["request"]}}), encoding="utf-8")
    assert load_run_view(run)["bus_lost"] == [] and _tags(circuit_svg(state_at(load_run_view(run), 30))) == []
