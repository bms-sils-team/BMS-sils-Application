"""The body diode limit of the app (asked for by the lead on 2026-11-24), headless with Streamlit AppTest. Its inputs
stood on page ① until 2026-11-29 and are on page ⑤ since, in the fold "Body diodes and regeneration" (asked for by
the lead: where a run is started); what they declare is what it was, so these tests go to that page and expect
what they expected.

A pack whose charge FET and discharge FET are back to back can carry a current through the body diode of the FET that
is off. Page ① asks whether the pack is built that way and, if so, what a body diode takes: the forward voltage, the
largest power and for how long the power may be above it, typed by the person from the data sheet of the FET.
bms_core judges with it (tests/python/test_body_diode.py); this file is about the page.

Expectations:

* the first pack does not declare it: the box is empty, the three fields are there and disabled, and the pack section
  of a queued closed-loop run has no key of it, so a run that is queued without a change is the run it was;
* with the box ticked, a queued closed-loop run gets ``body_diode`` with the three numbers in its pack section, the
  page says which current the limit is, and page ⑤ names the limit of the pack it uses;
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
FIELDS = ("pack_body_diode_forward_voltage_v", "pack_body_diode_max_power_w", "pack_body_diode_for_s")
# the two options of the choice that took the place of the box "Back to back" on 2026-11-24
SERIES = "In series, back to back: one path with both FETs (their body diodes are checked)"
PARALLEL = "In parallel: a charge path and a discharge path of their own (no body diode carries the pack current)"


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


def _checks(at):
    """To the page with the fold "Body diodes and regeneration": page ⑤ since 2026-11-29 (page ① before)."""
    return _page(at, "⑤ Run")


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


def test_the_first_pack_declares_no_body_diode_limit_and_its_runs_are_the_ones_they_were(ui_dir, recorder):
    at = _checks(_start())
    assert "Body diodes of the FETs" in _texts(at.markdown)                            # inside its fold since 2026-11-29
    assert "**Body diodes and regeneration** :gray[not checked]" in [e.label for e in at.expander]
    assert at.radio(key="pack_fet_arrangement").value is None                          # nothing is chosen for a new pack
    assert [at.number_input(key=k).disabled for k in FIELDS] == [True, True, True]
    assert [at.number_input(key=k).value for k in FIELDS] == [1.0, 2.5, 0.0]           # placeholders, no data of a FET
    assert "Not chosen: nothing is checked." in _texts(at.caption)
    pack = _queued_pack(at, recorder)
    assert sorted(pack) == ["cell_stage", "deviation", "initial_soc", "np", "ns", "temperature_c"]
    assert "body diode limit" not in _texts(at.caption)


def test_a_pack_that_is_back_to_back_goes_to_the_closed_loop_with_what_its_body_diode_takes(ui_dir, recorder):
    at = _checks(_start())
    at.radio(key="pack_fet_arrangement").set_value(SERIES).run()
    assert not at.exception, at.exception
    assert [at.number_input(key=k).disabled for k in FIELDS] == [False, False, False]
    assert "at 1 V the limit of 2.5 W is 2.50 A" in _texts(at.caption) and "CHK-BODY-DIODE" in _texts(at.caption)
    first = _queued_pack(at, recorder)
    assert first["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert "body diode limit 2.5 W at 1 V" in _texts(at.caption)                        # page ⑤ names the pack it uses

    _checks(at)
    at.number_input(key="pack_body_diode_forward_voltage_v").set_value(0.8).run()
    at.number_input(key="pack_body_diode_max_power_w").set_value(4.0).run()
    at.number_input(key="pack_body_diode_for_s").set_value(2.0).run()
    assert not at.exception, at.exception
    assert "at 0.8 V the limit of 4 W is 5.00 A" in _texts(at.caption) and "for longer than 2 s" in _texts(at.caption)
    second = _queued_pack(at, recorder)
    assert second["body_diode"] == {"forward_voltage_v": 0.8, "max_power_w": 4.0, "for_s": 2.0}
    assert "body diode limit 4 W at 0.8 V for longer than 2 s" in _texts(at.caption)

    _checks(at)
    at.radio(key="pack_fet_arrangement").set_value(PARALLEL).run()     # a choice cannot be emptied again: the other option
    again = _queued_pack(at, recorder)
    assert "body_diode" not in again
    assert again == {**{k: v for k, v in first.items() if k != "body_diode"}, "fet_arrangement": "parallel"}
