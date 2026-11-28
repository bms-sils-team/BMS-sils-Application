"""A load that regenerates on page ① (asked for by the lead on 2026-11-24), headless with Streamlit AppTest.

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
    return _page(at, "① Pack & cell")


def _queued_pack(at, calls) -> dict:
    _page(at, "⑤ Run")
    queue = next(b for b in at.button if b.label == "Queue closed-loop selection")
    before = len(calls)
    queue.click().run()
    deadline = time.time() + 60
    while len(calls) == before and time.time() < deadline:
        time.sleep(0.05)
    assert len(calls) == before + 1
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

    _page(at, "① Pack & cell")
    at.number_input(key="pack_regeneration_bus_capacitance_uf").set_value(470.0).run()
    at.number_input(key="pack_regeneration_max_fet_voltage_v").set_value(60.0).run()
    at.radio(key="pack_fet_arrangement").set_value("In series, back to back: one path with both FETs (their body diodes are checked)").run()                    # and the body diode limit next to it
    assert not at.exception, at.exception
    assert "at 470 µF a refused 10 A is 60 V above the pack after 2.82 ms" in _texts(at.caption)
    second = _queued_pack(at, recorder)
    assert second["regeneration"] == {"bus_capacitance_f": 0.00047, "max_fet_voltage_v": 60.0}
    assert second["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert "regenerating load (470 µF at the terminals, 60 V across the open charge FET)" in _texts(at.caption)

    _page(at, "① Pack & cell")
    at.checkbox(key="pack_regenerates").set_value(False).run()
    at.radio(key="pack_fet_arrangement").set_value("In parallel: a charge path and a discharge path of their own (no body diode carries the pack current)").run()                  # a choice cannot be emptied again
    again = _queued_pack(at, recorder)
    assert "regeneration" not in again and "body_diode" not in again
    assert again == {**{k: v for k, v in first.items() if k != "regeneration"}, "fet_arrangement": "parallel"}
