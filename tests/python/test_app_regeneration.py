"""A load that regenerates, in the app (asked for by the lead on 2026-11-24), headless with Streamlit AppTest. Its
inputs stood on page ① until 2026-11-29 and are on page ⑤ since, in the fold "Body diodes and regeneration" (asked
for by the lead: where a run is started), so these tests go to that page and expect what they expected. What the
box does with separate charge and discharge paths is in tests/python/test_app_run_checks.py.

With the charge FET off, a charge current has no way into the pack. A charger then stops; a load that regenerates goes
on, and the voltage at the pack terminals climbs. Page ① asks whether the load of the pack is such a source and, if
so, for the capacitance at the pack terminals and the voltage the open charge FET takes, typed by the person.
bms_core judges with it (tests/python/test_refused_charge.py); this file is about the page.

Expectations:

* the first pack does not declare it: the box is empty, the two fields are there and disabled, and the pack section
  of a queued closed-loop run has no key of it, so a run that is queued without a change is the run it was;
* with the box ticked, a queued closed-loop run gets ``regeneration`` with the capacitance in farads and the voltage
  in its pack section, the page says how soon a refused 10 A reach the limit, and page ⑤ names the declaration of the
  pack it uses;
* it stands next to the body diode limit: with both boxes ticked a run gets both keys;
* with the box empty again, the pack section is the first one again.

MATLAB is replaced by a recorder.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
FIELDS = ("pack_regeneration_bus_capacitance_uf", "pack_regeneration_max_fet_voltage_v")


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


@pytest.fixture
def recorder(tmp_path, monkeypatch):
    """Closed-loop runs end in a list instead of MATLAB: the scenarios as the runner got them."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append(spec)
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: Path(str(tmp_path / "runs" / f"RUN-{len(calls)}")))
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    return calls


def _start() -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    assert not at.exception, at.exception
    return _page(at, "⑤ Run")                    # the page of the fold since 2026-11-29 (page ① before)


def _queued_pack(at, calls) -> dict:
    _page(at, "⑤ Run")
    queue = next(b for b in at.button if b.label == "Start")
    before = len(calls)
    queue.click().run()
    deadline = time.time() + 60
    while len(calls) == before and time.time() < deadline:
        time.sleep(0.05)
    assert len(calls) == before + 1
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    return calls[-1].pack


def test_the_first_pack_declares_no_load_that_regenerates_and_its_runs_are_the_ones_they_were(ui_dir, recorder):
    at = _start()
    assert "Regeneration into an open charge FET" in _texts(at.markdown)               # inside a fold since 2026-11-29
    assert at.checkbox(key="pack_regenerates").value is False
    assert [at.number_input(key=k).disabled for k in FIELDS] == [True, True]
    assert [at.number_input(key=k).value for k in FIELDS] == [1000.0, 40.0]            # placeholders, no data of a load or a FET
    assert "Not checked. Tick the box for a load that can push current back into the pack" in _texts(at.caption)
    pack = _queued_pack(at, recorder)
    assert sorted(pack) == ["cell_stage", "deviation", "initial_soc", "np", "ns", "temperature_c"]
    assert "regenerating load" not in _texts(at.caption)


def test_a_load_that_regenerates_goes_to_the_closed_loop_with_the_two_numbers_of_the_estimate(ui_dir, recorder):
    at = _start()
    at.checkbox(key="pack_regenerates").set_value(True).run()
    assert not at.exception, at.exception
    assert [at.number_input(key=k).disabled for k in FIELDS] == [False, False]
    assert "at 1000 µF a refused 10 A is 40 V above the pack after 4 ms" in _texts(at.caption)
    assert "CHK-REFUSED-CHARGE" in _texts(at.caption)
    first = _queued_pack(at, recorder)
    assert first["regeneration"] == {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}
    assert "regenerating load (1000 µF at the terminals, 40 V across the open charge FET)" in _texts(at.caption)   # page ⑤

    _page(at, "⑤ Run")
    at.number_input(key="pack_regeneration_bus_capacitance_uf").set_value(470.0).run()
    at.number_input(key="pack_regeneration_max_fet_voltage_v").set_value(60.0).run()
    at.radio(key="pack_fet_arrangement").set_value("In series, back to back: one path with both FETs (their body diodes are checked)").run()                    # and the body diode limit next to it
    assert not at.exception, at.exception
    assert "at 470 µF a refused 10 A is 60 V above the pack after 2.82 ms" in _texts(at.caption)
    second = _queued_pack(at, recorder)
    assert second["regeneration"] == {"bus_capacitance_f": 0.00047, "max_fet_voltage_v": 60.0}
    assert second["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert "regenerating load (470 µF at the terminals, 60 V across the open charge FET)" in _texts(at.caption)

    _page(at, "⑤ Run")
    at.checkbox(key="pack_regenerates").set_value(False).run()
    at.radio(key="pack_fet_arrangement").set_value("In parallel: a charge path and a discharge path of their own (no body diode carries the pack current)").run()                  # a choice cannot be emptied again
    again = _queued_pack(at, recorder)
    assert "regeneration" not in again and "body_diode" not in again
    assert again == {**{k: v for k, v in first.items() if k != "regeneration"}, "fet_arrangement": "parallel"}


# ----------------------------------------------------------------------------- a load that returns current (2026-11-29)
# (the two texts named page ① until 2026-11-29: the box that turns the check on is under the box of page ⑤ now)
REFUSED_NOTE = ("- `SCN-LOAD-SINE-01` returns current to the pack in a part of the run, and nothing says that the load "
                "regenerates: what that current does when the charge FET is off is not checked. To have it checked, tick "
                "the box under Body diodes and regeneration below.")
REFUSED_LINE = ("- Refused charge check: on, limit 40 V across the open charge FET with 1000 µF at the terminals (a load that "
                "regenerates)")


def _with_a_load(shape: str) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.run()
    assert not at.exception, at.exception
    _page(at, "④ Scenarios")
    if shape != "constant":
        at.selectbox(key="load_shape").set_value(shape).run()
        at.number_input(key="load_level").set_value(10.0).run()         # a sine of 10 A around 0 A: it charges in every period
    at.button(key="load_add").click().run()
    assert not at.exception, at.exception
    return at


def test_page_5_says_before_a_run_when_a_load_that_returns_current_is_not_checked(ui_dir):
    """Asked for by the lead on 2026-11-29. A load whose request has a charging part returns current, and with the
    charge FET off that current has nowhere to go. The check for it is on only when the load is declared, so the
    box of page ⑤ says it when a selected load returns current and nothing is declared. With the declaration the box
    names the check and its limit, and a queue with neither reads as before."""
    at = _with_a_load("sine")
    _page(at, "⑤ Run")
    said = _texts(at.markdown)
    assert REFUSED_NOTE in said and "Refused charge check" not in said
    at.checkbox(key="pack_regenerates").set_value(True).run()         # in the fold under the box, on this page
    assert not at.exception, at.exception
    said = _texts(at.markdown)
    assert REFUSED_LINE in said and "returns current to the pack" not in said
    assert said.index("- Body diode check:") < said.index("- Refused charge check:") < said.index("- Scenarios (1)")
    # a load that only draws current, and nothing declared: neither the line nor the note
    at = _with_a_load("constant")
    _page(at, "⑤ Run")
    said = _texts(at.markdown)
    assert "- Body diode check: not chosen (nothing is checked)" in said
    assert "Refused charge check" not in said and "returns current to the pack" not in said


def test_page_6_and_the_report_tell_the_charge_the_open_charge_fet_refused(tmp_path, monkeypatch):
    """The run folder of a load that returned current while the charge FET was off says so (recovery_advice.json,
    refused_charge_use), also when the run declared no load that regenerates. Page ⑥ and the report show the line."""
    from bms_core import recovery
    from bms_core.report import build_report
    from bms_core.requirements import load_requirement_set
    from test_recovery_run import _braking_load, _write_run

    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    m50t = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
    log, current, schedule = _braking_load()
    run = _write_run(tmp_path / "RUN-BRAKES", log, current, rs_path=m50t, verifies=["REQ-CUV-TRIP-01"])
    assert recovery.run_advice(["REQ-CUV-TRIP-01"], load_requirement_set(m50t), run, scenario_id="SCN-MADE-01",
                               schedule=schedule) == "recovery_advice.json"
    line = ("charge FET off while the load asked to charge: 2.9 s in all, 2 s without a break, up to 4.00 A (11.6 A s that "
            "found no way into the pack; first at 3.1 s).")
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.run()
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    assert "Charge the open charge FET refused" in _texts(at.subheader)
    said = _texts(at.markdown)
    assert line in said and "The run declares no load that regenerates, so nothing judges it" in said
    assert "Information, not a verdict: a load that returns current asked to charge while the charge FET was off." in _texts(at.caption)
    build_report(out=tmp_path / "report.html", runs=[run])
    assert line in (tmp_path / "report.html").read_text(encoding="utf-8")
