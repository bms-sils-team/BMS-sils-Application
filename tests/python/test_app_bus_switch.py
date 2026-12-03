"""Page ⑤: the switch COM BUS LOST of the strip of fault switches, and what the panel "What the firmware did about it"
says for it (asked for by the lead on 2026-11-24), headless with Streamlit AppTest. The engine is the stand-in of
tests/python/test_app_source_panel.py; the test plays its part of the exchange and writes the job file of the run as
bms_core.tier_b.run_tier_b does before an engine starts.

Expectations:

* the strip has five switches, COM BUS LOST after NaN, with the caption "the host MCU does not reach its IC (bus)";
* for a DUT with the bus fault entry (the gauge IC + host MCU example, whose simulation part is the platform's
  virtual gauge) the switch is offered: a click writes the request, the answer of the engine shows the state, the
  change is a row of "Changes of this run", and the panel names the switch, lists what the log shows, says that no
  requirement of the set covers a lost bus, and says once what a lost bus is;
* for a DUT without the entry (the native example) the switch is shown switched off, with the sentence that says why;
* page ⑥ shows the panel of a saved run whose scenario has a time without the bus.
"""

from __future__ import annotations

import json
from pathlib import Path

from bms_core.adapters.live import CHANGE_REQUEST, LIVE_CSV
from bms_core.report.reaction import BUS_LOST_NOTE
from test_app_diode_caption import _finished_run
from test_app_live import ADD, APP, AppTest, _button, _page, _start, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import _answer, _queued, _table, _widget, held  # noqa: F401
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

ROOT = Path(__file__).resolve().parents[2]
SMBUS = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
TITLE = "**What the firmware did about it**"
NO_BUS = "not for this DUT: it has no bus fault entry"
MEANING = "the host MCU does not reach its IC (bus)"
ASKED = "Asked for: nothing. No requirement of this requirement set covers a lost bus between the host MCU and its IC."
INVALID = 1 << 31                    # the fail-safe output of the firmware in the fault mask
ORDER = ("no_data", "bus_lost", "host_lost", "button", "shutdown_request")


def _switch(at, name: str):
    return _widget(at.button, f"switch_{name}_")


def _job_file(call: dict, descriptor: Path, **entries) -> None:
    """The job file of the run folder with the DUT of a descriptor, as run_tier_b writes it before the engine starts."""
    desc = json.loads(descriptor.read_text(encoding="utf-8"))
    dut = {"entry": desc["entry"], "sources": desc["sources"], "include_dirs": desc.get("include_dirs") or [], **entries}
    (call["out_dir"] / "job.json").write_text(json.dumps({"dut": dut}), encoding="utf-8")


def _log(call, rows: list) -> None:
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("".join(f"{t},3.9,3.8,{i},25,{ce},{de},{mask},3.8,3.85,3.9,{i},{i}\n" for t, i, ce, de, mask in rows))


def _panel_rows(at) -> list:
    frame = next(t.value for t in at.table if list(t.value.columns) == ["what happened"])
    return list(zip(frame.index, frame["what happened"]))


def test_the_bus_switch_is_offered_for_a_dut_with_the_virtual_gauge_and_the_panel_names_it(ui_dir, held, tmp_path):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    _job_file(call, SMBUS, command_entry="bms_dut_command_v2", telemetry_entry="bms_dut_telemetry_v2")
    at.run()
    assert not at.exception, at.exception
    said = _texts(at.markdown)
    labels = [said.index(f"**{label}**") for label in ("NaN", "COM BUS LOST", "HOST LOST", "BUTTON", "SHUTDOWN REQ")]
    assert labels == sorted(labels)                                     # five switches, COM BUS LOST after NaN
    assert [_switch(at, n).label for n in ORDER] == ["Switch on"] * 5
    # a DUT with a gauge IC: COM BUS LOST is its fault of this strip, and NaN is switched off (tests/python/test_app_nan_switch.py)
    assert [_switch(at, n).disabled for n in ORDER] == [True, False, False, False, False]
    assert MEANING in _texts(at.caption) and NO_BUS not in _texts(at.caption)
    assert "COM BUS LOST: the host MCU does not reach its IC." in _texts(at.caption)      # the note under the strip
    assert "the IC itself goes on measuring and protecting" in _texts(at.caption)
    assert TITLE not in said
    request = call["out_dir"] / CHANGE_REQUEST

    _switch(at, "bus_lost").click().run()
    assert not at.exception, at.exception
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 1, "switch": {"name": "bus_lost", "on": True}}
    at.run()
    assert "waits for the engine" in _texts(at.caption) and all(_switch(at, n).disabled for n in ORDER)
    assert _table(at)[1:] == [("…", "COM BUS LOST on (waiting for the engine)", "you")]
    _answer(call, seq=1, accepted=True, tick=41, t_s=4.1, switch={"name": "bus_lost", "on": True})
    # the log of a firmware whose polls fail: it reports no valid data, and the FETs are as the IC holds them
    _log(call, [(4.1, -25, 1, 1, INVALID), (4.6, -25, 1, 1, INVALID), (5.1, -25, 1, 1, INVALID)])
    at.run()
    assert not at.exception, at.exception
    assert "ON since 4.1 s" in _texts(at.caption) and _switch(at, "bus_lost").label == "Switch off"
    assert _table(at)[1:] == [("4.1", "COM BUS LOST on", "you")] and "**Changes of this run** · 1 made by hand" in _texts(at.markdown)
    assert TITLE in _texts(at.markdown) and "**COM BUS LOST from 4.1 s**, while the pack gave 25.0 A" in _texts(at.markdown)
    assert _panel_rows(at) == [("0.0 s", "the firmware reports no valid data (NO DATA)")]
    assert "No reaction so far: both FETs are as they were and the pack gives 25.0 A, 1.0 s after the fault." in _texts(at.warning)
    assert ASKED + " No verdict while the run goes on: the verdict is that of the judged run on page ⑥." in _texts(at.caption)
    assert BUS_LOST_NOTE in _texts(at.caption) and "cannot switch its FETs" in BUS_LOST_NOTE

    _switch(at, "bus_lost").click().run()
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 2, "switch": {"name": "bus_lost", "on": False}}
    _answer(call, seq=2, accepted=True, tick=81, t_s=8.1, switch={"name": "bus_lost", "on": False})
    _log(call, [(8.1, -25, 1, 1, 0), (9.1, -25, 1, 1, 0)])
    at.run()
    assert not at.exception, at.exception
    assert _switch(at, "bus_lost").label == "Switch on" and "ON since 4.1 s" not in _texts(at.caption)
    assert _table(at)[2] == ("8.1", "COM BUS LOST off", "you")
    assert "**COM BUS LOST from 4.1 s to 8.1 s**, while the pack gave 25.0 A" in _texts(at.markdown)
    assert _panel_rows(at)[-2:] == [("4.0 s", "the firmware has valid data again"), ("4.0 s", "COM BUS LOST switched off")]
    held.release()
    _wait(lambda: call.get("returned") is True)

    # page ⑥: a saved run whose scenario has a time without the bus, read from its logs
    run = _finished_run(tmp_path / "RUN-20261110-0009", diode_current=True, pack={})
    record = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    record["scenario"]["stimulus"] = {**(record["scenario"].get("stimulus") or {}), "bus_lost": [{"from_s": 2.0}]}
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    page = AppTest.from_file(str(APP), default_timeout=180)
    page.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    page.run()
    _page(page, "⑥ Results")
    page.text_input(key="results_path").set_value(str(run)).run()
    _details(page)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not page.exception, page.exception
    assert TITLE in _texts(page.markdown) and "**COM BUS LOST from 2.0 s**, while the pack gave 5.0 A" in _texts(page.markdown)
    assert ASKED + " The verdict is that of the judged run: the table of its checks." in _texts(page.caption)
    assert BUS_LOST_NOTE in _texts(page.caption)


def test_the_bus_switch_is_shown_switched_off_with_a_sentence_for_a_dut_without_a_bus(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    # before the job file is there nothing is known about the DUT: every switch is offered, and the engine answers
    assert not any(_switch(at, n).disabled for n in ORDER) and NO_BUS not in _texts(at.caption)
    _job_file(call, NATIVE)                                             # the native example: no bus, and no command entry
    at.run()
    assert not at.exception, at.exception
    bus = _switch(at, "bus_lost")
    assert bus.disabled and bus.label == "Switch on"
    assert NO_BUS in _texts(at.caption) and MEANING not in _texts(at.caption)      # the sentence stands where the meaning stood
    assert not _switch(at, "no_data").disabled                          # NaN needs no entry
    assert all(_switch(at, n).disabled for n in ("host_lost", "button", "shutdown_request"))
    assert _texts(at.caption).count("no command entry in this firmware") == 3
    assert not (call["out_dir"] / CHANGE_REQUEST).exists()
    held.release()
    _wait(lambda: call.get("returned") is True)
