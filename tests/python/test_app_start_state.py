"""The state of the FETs at the start on page ① (decision of the team lead, 2026-11-17), headless with Streamlit AppTest.

Page ① holds the initial state of the pack. It now also says in which state the two FETs are when a run starts: on (the
pack is connected from the first tick, as every run before) or off (the pack connects by itself), and for off the time
by which it has connected. bms_core judges with it (tests/python/test_start_state.py); this file is about the page.

Expectations:

* the first pack starts connected: the pack section of a queued closed-loop run and the conditions of a Tier A suite
  have no key of the start condition, so a run that is queued without a change is the run it was;
* with Off, a queued closed-loop run gets ``initial_fets`` "off" and ``startup_s`` in its pack section, and a Tier A
  suite gets both as run conditions and begins every scenario with the lead-in;
* the time is asked for only for Off (the field is there, disabled, for On: nothing above other inputs appears or
  goes), and page ⑤ names the start condition of the pack it uses;
* back to On, the pack section is the first one again.

MATLAB is replaced by a recorder. The Tier A test needs the built example DLLs.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
needs_builtin_dlls = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="the built-in DUT DLLs are not built (tools/build_dut_dll.ps1)")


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


def test_the_first_pack_starts_connected_and_its_runs_are_the_ones_they_were(ui_dir, recorder):
    at = _start()
    assert "**FETs at the start** :gray[on from the first tick]" in [e.label for e in at.expander]   # a fold since 2026-11-29
    assert at.radio(key="pack_initial_fets").value == "on"
    deadline = at.number_input(key="pack_startup_s")
    assert deadline.disabled and deadline.value == 5.0
    assert "Both FETs conduct from the first tick" in _texts(at.caption)
    pack = _queued_pack(at, recorder)
    assert "initial_fets" not in pack and "startup_s" not in pack
    assert sorted(pack) == ["cell_stage", "deviation", "initial_soc", "np", "ns", "temperature_c"]
    assert "FETs off at the start" not in _texts(at.caption)


def test_a_pack_that_starts_off_goes_to_the_closed_loop_with_its_deadline(ui_dir, recorder):
    at = _start()
    at.radio(key="pack_initial_fets").set_value("off").run()
    assert not at.exception, at.exception
    deadline = at.number_input(key="pack_startup_s")
    assert not deadline.disabled and deadline.value == 5.0
    assert "CHK-STARTUP-CONNECT" in _texts(at.caption) and "at most for 5 s" in _texts(at.caption)
    first = _queued_pack(at, recorder)
    assert (first["initial_fets"], first["startup_s"]) == ("off", 5.0)
    assert "FETs off at the start (connected by 5 s)" in _texts(at.caption)             # page ⑤ names the pack it uses

    _page(at, "① Pack & cell")
    at.number_input(key="pack_startup_s").set_value(3.0).run()
    assert "at most for 3 s" in _texts(at.caption)
    assert _queued_pack(at, recorder)["startup_s"] == 3.0

    _page(at, "① Pack & cell")
    at.radio(key="pack_initial_fets").set_value("on").run()
    again = _queued_pack(at, recorder)
    assert "initial_fets" not in again and "startup_s" not in again
    assert again == {k: v for k, v in first.items() if k not in ("initial_fets", "startup_s")}


@needs_builtin_dlls
def test_a_tier_a_suite_of_the_app_declares_the_start_condition_of_page_1(ui_dir):
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "④ Scenarios")
    at.multiselect[0].set_value(["THR"]).run()
    next(b for b in at.button if b.label.startswith("Generate")).click().run()
    n = len(at.session_state["selected_specs"])
    assert n == 30

    def suite() -> dict:
        _page(at, "⑤ Run")
        next(b for b in at.button if b.label == "Run Tier A selection").click().run()
        assert not at.exception, at.exception
        return json.loads(Path(at.session_state["suite_results"][-1]["path"]).read_text(encoding="utf-8"))

    plain = suite()
    assert not {"initial_fets", "startup_s", "lead_in_s"} & set(plain["run_conditions"])
    assert plain["counts"] == {"PASS": n}

    _page(at, "① Pack & cell")
    at.radio(key="pack_initial_fets").set_value("off").run()
    at.number_input(key="pack_startup_s").set_value(2.0).run()
    off = suite()
    conditions = off["run_conditions"]
    assert (conditions["initial_fets"], conditions["startup_s"], conditions["lead_in_s"]) == ("off", 2.0, 2.0)
    assert conditions["source"]["initial_fets"] == "UI pack page"
    assert off["counts"] == {"PASS": n}                               # the example is connected from its first tick
    assert [r["ticks"] for r in off["results"]] == [r["ticks"] + 20 for r in plain["results"]]      # the lead-in of 2 s
    assert [r["scenario_sha256"] for r in off["results"]] == [r["scenario_sha256"] for r in plain["results"]]
    assert all("CHK-STARTUP-CONNECT" in [c["check_id"] for c in r["checks"]] for r in off["results"])
    assert not any("CHK-STARTUP-CONNECT" in [c["check_id"] for c in r["checks"]] for r in plain["results"])
    side = json.loads((Path(at.session_state["suite_results"][-1]["path"]).parent / "ui_suite.json").read_text(encoding="utf-8"))
    assert (side["conditions"]["initial_fets"], side["conditions"]["startup_s"]) == ("off", 2.0)
