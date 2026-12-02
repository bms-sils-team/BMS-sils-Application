"""A scenario file with sensor faults, after page ④ lost its tab "Fault injection".

The tab and the form behind it were removed on 2026-11-24 at the lead's request. The seven tests that walked the form
(tests/python/test_app_faults.py) were deleted with it, with the lead's approval. The form added faults to every
closed-loop run that page ⑤ queued; what a scenario carries itself (the ``faults`` of its file) was never part of the
form and stays as it was.

The scenario of these tests is the shipped file scenarios/examples/SCN-COV-CL-303.yaml: the sensor of the largest
group voltage is frozen from tick 20 (2 s) to the end of the run, while the pack is charged past the COV threshold.

Expectations:

* the file loads with its fault;
* page ④ has three tabs, none of them the form, and no widget of the form; the table of the selection names the
  fault of the file;
* the run that page ⑤ queues has exactly the fault of the file, and a scenario without faults has none;
* a session that still holds values of the removed fields, and faults the form had applied, opens every page; the
  faults of the form are in no queued run, and pages ④ and ⑤ say which ones were dropped;
* the file runs on the Python engine and is judged, on the pack of the file (3S4P) and on a 5S4P pack: the firmware
  reads the frozen value from tick 20 on while the real voltage of the log rises past it, it does not trip, and the
  record has the checks the notes of the scenario describe.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import Fault, ScenarioSpec
from bms_core.tier_b import run_tier_b

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLES = ROOT / "scenarios" / "examples"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE_DESC = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
NATIVE = "native v2 example (dut/examples/protection_v2)"
WITH_FAULT, WITHOUT = "SCN-COV-CL-303", "SCN-COV-CL-301"
ITS_FAULT = Fault("frozen", "max_group_voltage_v", 20, 300)
PAGES = ("① Pack & cell", "② Firmware (DUT)", "③ Requirements & thresholds", "④ Scenarios", "⑤ Run", "⑥ Results", "⑦ Report")
P4, P5 = PAGES[3], PAGES[4]
# since 2026-11-29 page ④ has no tabs: the form of a load is the page, and the example files and the generated families
# stand behind this fold at its end
FIXED_FOLD = "**Fixed scenarios and the instant requirement check**"
FORM_NOTE = "the form that page ④ had"           # the start of what pages ④ and ⑤ say about faults of the removed form
needs_msvc = pytest.mark.skipif(db.find_vcvars()[0] is None, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


def _session(tmp_path, monkeypatch, **state) -> AppTest:
    """A session with the native example as its DUT and the two shipped scenarios selected, plus ``state``."""
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = NATIVE
    at.session_state["selected_specs"] = [ScenarioSpec.load(EXAMPLES / f"{s}.yaml") for s in (WITHOUT, WITH_FAULT)]
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


@pytest.fixture
def queued(tmp_path, monkeypatch):
    """Closed-loop runs end in a list instead of an engine: ``queued(at)`` goes to page ⑤, queues the selection and
    returns the scenarios as the runner got them, by their ids."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append(spec)
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    def fake_new_run_dir(root):
        d = tmp_path / "runs" / f"RUN-TEST-{len(list((tmp_path / 'runs').glob('RUN-*'))) + 1:04d}"
        d.mkdir(parents=True)
        return d

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", fake_new_run_dir)
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists

    def queue(at) -> dict:
        _page(at, P5)
        button = next(b for b in at.button if b.label == "Start")
        assert not button.disabled
        button.click().run()
        assert not at.exception, at.exception
        deadline = time.time() + 60
        while len(calls) < 2 and time.time() < deadline:
            time.sleep(0.1)
        assert sorted(s.id for s in calls) == [WITHOUT, WITH_FAULT], calls
        back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
        if back:
            back[0].click().run()
        return {s.id: s for s in calls}

    return queue


def _selection(at) -> dict:
    """The table of the selection on page ④: the faults of every selected scenario, by its id."""
    table = next(d.value for d in at.dataframe if "faults" in d.value.columns)
    return {row["id"]: (row["faults"], row["fault notes"]) for _, row in table.iterrows()}


def test_the_file_loads_with_its_fault():
    assert ScenarioSpec.load(EXAMPLES / f"{WITH_FAULT}.yaml").faults == [ITS_FAULT]
    assert ScenarioSpec.load(EXAMPLES / f"{WITHOUT}.yaml").faults == []


def test_page_4_has_no_fault_form_and_the_queued_run_has_the_fault_of_the_file(tmp_path, monkeypatch, queued):
    at = _page(_session(tmp_path, monkeypatch), P4)
    assert not at.tabs
    assert [e.label for e in at.expander if e.label.startswith(FIXED_FOLD)] == [FIXED_FOLD + " :gray[2 example(s) selected]"]
    keys = [str(w.key) for kind in (at.selectbox, at.number_input, at.button) for w in kind if w.key]
    assert not [k for k in keys if k.startswith(("fault_", "remove_fault_"))]
    assert not {"Apply fault", "Remove all faults"} & {b.label for b in at.button}
    assert _selection(at) == {WITHOUT: ("", ""), WITH_FAULT: ("frozen@max_group_voltage_v [20..300]", "")}
    assert FORM_NOTE not in _texts(at.warning)                           # nothing of a form was ever in this session
    specs = queued(at)
    assert specs[WITH_FAULT].faults == [ITS_FAULT] and specs[WITHOUT].faults == []
    assert "sensor faults (page ④)" not in _texts(at.caption) and FORM_NOTE not in _texts(at.warning)


def test_a_session_with_values_of_the_removed_form_still_opens(tmp_path, monkeypatch, queued):
    applied = {"pack_current_a": {"type": "offset", "signal": "pack_current_a", "t0_s": 1.0, "t1_s": 2.0, "t0_tick": 10,
                                  "t1_tick": 20, "value": 3.0, "seed": 1},
               "temperature_c": {"type": "noise", "signal": "temperature_c", "t0_s": 0.5, "t1_s": 4.0, "t0_tick": 5,
                                 "t1_tick": 40, "value": 0.5, "seed": 7}}
    at = _session(tmp_path, monkeypatch, ui_faults=applied, fault_type="frozen", fault_signal="pack_current_a",
                  fault_from=3.0, fault_to=7.0, fault_seed=5)
    for page in PAGES:
        _page(at, page)
        assert "ui_faults" not in at.session_state                       # the faults of the form are let go
        said = [w.value for w in at.warning if FORM_NOTE in w.value]
        assert len(said) == (1 if page in (P4, P5) else 0), page          # and the two pages of a run say so
        for text in said:
            assert "(noise@temperature_c, offset@pack_current_a)" in text and "in no run that is queued" in text
    assert "Sensor faults" not in _texts(at.sidebar.markdown)
    assert _selection(_page(at, P4)) == {WITHOUT: ("", ""), WITH_FAULT: ("frozen@max_group_voltage_v [20..300]", "")}
    specs = queued(at)
    assert specs[WITH_FAULT].faults == [ITS_FAULT] and specs[WITHOUT].faults == []


@needs_msvc
@pytest.mark.parametrize("ns", [3, 5], ids=["the pack of the file (3S4P)", "a 5S4P pack"])
def test_the_file_runs_and_is_judged(tmp_path, monkeypatch, ns):
    import bms_core.pyengine.adapter as adapter

    in_a_child = adapter.run_job_python                                   # here the engine runs in this process
    monkeypatch.setattr(adapter, "run_job_python", lambda *a, **kw: in_a_child(*a, **{**kw, "in_process": True}))
    spec = ScenarioSpec.load(EXAMPLES / f"{WITH_FAULT}.yaml")
    if ns != 3:
        spec.id = f"{WITH_FAULT}-{ns}S4P"
        spec.pack = dict(spec.pack, ns=ns, initial_soc=[[0.95] * 4, [0.93] * 4] + [[0.90] * 4] * (ns - 2))
    out = tmp_path / "RUN-FILE-FAULT"
    rec = run_tier_b(spec, load_requirement_set(M50T), json.loads(NATIVE_DESC.read_text(encoding="utf-8")),
                     json.loads(PARAMS.read_text(encoding="utf-8")), out_dir=out, coverage=False, adapter="python")
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    job = json.loads((out / "job.json").read_text(encoding="utf-8"))
    assert job["pack"]["ns"] == ns and job["pack"]["np"] == 4
    assert [(f["signal"], f["type"], f["t0_s"], f["t1_s"]) for f in job["faults"]] == [("vmax", "frozen", 2.0, 30.0)]

    with (out / "signals.csv").open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    seen = [float(r["max_group_voltage_v"]) for r in rows]
    assert len(seen) == 300 and seen[18] < seen[19]                       # the reading follows the pack up to tick 19,
    assert set(seen[20:]) == {seen[19]}                                   # and holds that value from tick 20 to the end
    assert seen[19] == pytest.approx(4.19286, abs=1e-5)                   # the value the notes of the scenario give
    with (out / "plant.csv").open(newline="") as fh:
        plant = list(csv.DictReader(fh))
    groups = [k for k in plant[0] if k.startswith("v_group_")]
    assert len(groups) == ns
    real = [max(float(r[g]) for g in groups) for r in plant]
    assert real[-1] == pytest.approx(4.2145, abs=1e-4) and real[-1] > 4.20 > seen[-1]    # the real voltage went past COV
    assert {r["trip_cov"] for r in rows} == {"0"}                         # which the firmware could not see: no trip

    # judged as the notes of the scenario say: the trip requirement PASS, because the firmware never saw the condition;
    # the bound on the real voltage not judged, because the plant table of the file is not validated
    checks = rec["results"]["checks"]
    trip = {c["check_id"]: (c["verdict"], c["reason_code"]) for c in checks if c["req_id"] == "REQ-COV-TRIP-01"}
    bound = {c["check_id"]: (c["verdict"], c["reason_code"]) for c in checks if c["req_id"] == "REQ-COV-SAFE-01"}
    assert trip["CHK-COND-REACHED"] == ("PASS", "NOT_REACHED_BY_DESIGN") and {v for v, _ in trip.values()} == {"PASS"}
    assert bound and set(bound.values()) == {("INCONCLUSIVE", "PLANT_UNVALIDATED")}
    assert len(trip) + len(bound) == len(checks) and rec["results"]["verdict"] == "INCONCLUSIVE"
