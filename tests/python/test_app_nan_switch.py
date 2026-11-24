"""Page ⑤: the switch NaN of the strip of fault switches is offered only for a DUT that reads its measurements itself
(agreed with the lead on 2026-11-24), headless with Streamlit AppTest. The engine is the stand-in of
tests/python/test_app_source_panel.py; the test writes the job file of the run as bms_core.tier_b.run_tier_b does
before an engine starts.

Why: NaN does not say which measurement of an IC fails or why, and what a gauge IC or an AFE does then would be an
assumption of the platform, not a function read from the documents of the chip. For such a DUT the fault of the strip
is COM BUS LOST.

Expectations:

* a DUT with a gauge IC (the shipped example, and team firmware that builds with the platform's virtual gauge): NaN is
  shown switched off with the sentence that says why, the note under the strip explains it, and COM BUS LOST is
  offered;
* a DUT with an AFE (the shipped example): NaN is switched off the same way; COM BUS LOST is switched off too, with
  its own sentence, because that structure has no bus fault entry yet;
* a DUT that reads its measurements itself (the native example): NaN is offered and no such note is shown;
* before the job file is there nothing is known about the DUT: NaN is offered, and the engine answers.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core.adapters.live import CHANGE_REQUEST
from test_app_live import ADD, _button, _start, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import _queued, _widget, held  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
NO_NAN = "not for a DUT with a gauge IC or an AFE"
NO_BUS = "not for this DUT: it has no bus fault entry"
WHY = "what the IC does then would be an assumption of the platform, not a function read from the documents of the chip"
NAN_MEANING = "the measurement is not valid (sensing)"


def _switch(at, name: str):
    return _widget(at.button, f"switch_{name}_")


def _job_file(call: dict, dut: dict) -> None:
    (call["out_dir"] / "job.json").write_text(json.dumps({"dut": dut}), encoding="utf-8")


def _descriptor(name: str) -> dict:
    desc = json.loads((ROOT / "dut" / name).read_text(encoding="utf-8"))
    return {"entry": desc["entry"], "sources": desc["sources"], "include_dirs": desc.get("include_dirs") or [],
            "command_entry": "bms_dut_command_v2"}


TEAM_WITH_THE_GAUGE = {"entry": "bms_dut_step_v2", "command_entry": "bms_dut_command_v2", "include_dirs": [],
                       "sources": ["C:/fw/src/app_main.c", "C:/fw/adapter_ai/adapter/bms_dut_entry.c",
                                   "C:/fw/adapter_ai/platform/virtual_gauge.c"]}


@pytest.mark.parametrize("dut,bus_offered", [(_descriptor("dut_gauge_host_smbus_example.json"), True),
                                             (TEAM_WITH_THE_GAUGE, False),          # its copy of the gauge is not on this PC
                                             (_descriptor("dut_afe_host_i2c_example.json"), False)])
def test_nan_is_switched_off_for_a_dut_with_an_ic(ui_dir, held, dut, bus_offered):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    assert not _switch(at, "no_data").disabled and NO_NAN not in _texts(at.caption)      # nothing is known yet
    _job_file(call, dut)
    at.run()
    assert not at.exception, at.exception
    nan = _switch(at, "no_data")
    assert nan.disabled and nan.label == "Switch on"
    said = _texts(at.caption)
    assert NO_NAN in said and NAN_MEANING not in said.replace("NaN: the measurement is not valid (sensing)", "")
    assert "NaN is offered only for a DUT that reads its measurements itself." in said and WHY in said
    assert "The fault of such a DUT in this strip is COM BUS LOST." in said
    assert _switch(at, "bus_lost").disabled is (not bus_offered) and (NO_BUS in said) is (not bus_offered)
    assert not any(_switch(at, n).disabled for n in ("host_lost", "button", "shutdown_request"))
    assert not (call["out_dir"] / CHANGE_REQUEST).exists()
    held.release()
    _wait(lambda: call.get("returned") is True)


def test_nan_stays_for_a_dut_that_reads_its_measurements_itself(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    native = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    _job_file(call, {"entry": native["entry"], "sources": native["sources"], "include_dirs": native.get("include_dirs") or []})
    at.run()
    assert not at.exception, at.exception
    assert not _switch(at, "no_data").disabled and NAN_MEANING in _texts(at.caption)
    assert NO_NAN not in _texts(at.caption) and "NaN is offered only for a DUT that reads" not in _texts(at.caption)
    _switch(at, "no_data").click().run()
    assert json.loads((call["out_dir"] / CHANGE_REQUEST).read_text(encoding="utf-8")) == {"seq": 1, "switch": {"name": "no_data", "on": True}}
    held.release()
    _wait(lambda: call.get("returned") is True)
