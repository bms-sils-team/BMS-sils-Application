"""The recovery advice on page ⑥ and the trial of another level (the lead's go-ahead of 2026-11-24 for the sample
recovery_advice_sample_v1), headless with Streamlit AppTest.

The closed loop is replaced by a writer of run folders: it makes the logs of a run in which 10 A pull the lowest cell to
its CUV level, the trip cuts the load and a charge of 4 A follows, with the outputs of a DUT that does what the
requirement set of the call says (the platform's reference model). So the run of the session's set does not recover,
and the run of a trial copy with a lower level does. The advice itself is the real one (bms_core/recovery.py).

Expectations:

* page ⑥ shows the card for a run in which a verified voltage protection tripped: the title, the three figures, the
  sentences on the body diode, the table with the present level first, the other side, the level to try and the
  button; and the body diode use of the run;
* a run in which nothing tripped and no diode carried current shows none of it;
* the button queues the same scenario once more: its DUT configuration has the level in the slot of the channel, its
  requirement set is the trial copy under the app's own folder, and the set of the session is the file it was;
* when that run is done, the two runs are next to each other; a value on the wrong side of the trip level is refused
  with a sentence and queues nothing;
* a trial whose closed loop stops with an error is said to have failed, with the error, and is not waited for.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import recovery  # noqa: E402
from bms_core.oracle.applicability import body_diode_of, tier_b_conditions  # noqa: E402
from bms_core.requirements import oracle_view  # noqa: E402
from bms_core.scenarios import ScenarioSpec  # noqa: E402
from test_recovery_advice import _dut, _inputs  # noqa: E402
from test_recovery_run import _write_run  # noqa: E402
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
REQ = "REQ-CUV-TRIP-01"
DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5}
N = 400
FAILING_LEVEL = 2.66          # the made closed loop stops with an error for a DUT configuration with this CUV recovery level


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


@pytest.fixture(autouse=True)
def fresh_runner():
    """The app keeps its job runner in Streamlit's shared resource cache, which outlives an AppTest. The card reads the
    jobs of the runner (the trials of a run, the other side over the runs of the session), so each test of this file
    starts with an empty runner and leaves none of its jobs behind for the tests after it."""
    import streamlit as st

    st.cache_resource.clear()
    yield
    st.cache_resource.clear()


def _made_inputs():
    """10 A hold the lowest cell at 2.45 V from tick 5; the shipped CUV (2.5 V, 50 ticks) trips on tick 54 and cuts the
    load; the cell returns to 2.58 V; from tick 80 a charge of 4 A raises it to 2.68 V, below the 2.7 V recovery level."""
    vmin = np.full(N, 2.60)
    vmin[5:55] = 2.45
    vmin[55:80] = 2.58
    vmin[80:] = np.linspace(2.59, 2.68, N - 80)
    current = np.zeros(N)
    current[0:55] = -10.0
    current[80:] = 4.0
    return vmin, current


@pytest.fixture
def writer(tmp_path, monkeypatch):
    """Closed-loop runs end in a made run folder, judged-run style: the logs of ``_made_inputs`` with the outputs of a DUT
    that follows the requirement set of the call, and the real advice file. The calls are kept."""
    import bms_core.run_ids
    import bms_core.tier_b

    calls: list = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        if dut_params["thresholds"][3] == FAILING_LEVEL:
            raise RuntimeError("the made closed loop stops for this level")
        vmin, current = _made_inputs()
        log = _dut(_inputs(N, vmin=vmin, current=current), [oracle_view(rs.by_id(REQ))])
        _write_run(Path(out_dir), log, current, rs_path=rs.path, verifies=spec.verifies, body_diode=(spec.pack or {}).get("body_diode"),
                   scenario_id=spec.id)
        cond = tier_b_conditions(json.loads((Path(out_dir) / "job.json").read_text(encoding="utf-8"))["pack"], spec.stimulus)
        recovery.run_advice(spec.verifies, rs, out_dir, diode=body_diode_of(cond), scenario_id=spec.id)
        calls.append({"spec": spec, "rs": rs, "params": dut_params, "out_dir": Path(out_dir), "kw": kw})
        return json.loads((Path(out_dir) / "run_record.json").read_text(encoding="utf-8"))

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", lambda root: tmp_path / "runs" / f"RUN-T-{len(calls)}")
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    return calls


def _scenario() -> ScenarioSpec:
    return ScenarioSpec.from_dict({
        "id": "SCN-ADVICE-UI-01", "title": "a load to CUV, then a charge", "tier": "B", "verifies": [REQ], "expect": "trip",
        "version": "1.0.0", "pack": {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": [[0.01] * 4] * 3, "temperature_c": 25.0,
                                     "body_diode": DIODE},
        "stimulus": {"mode": "plant", "stop_time_s": 40.0, "request": {"t": [0.0, 5.5, 8.0], "i_a": [-10.0, 0.0, 4.0]}},
        "segments": [], "faults": [], "generator": {"family": "CL", "variant": "ADVICE", "seed": 0}, "notes": ""})


def _wait(calls: list, count: int) -> None:
    deadline = time.time() + 90
    while len(calls) < count and time.time() < deadline:
        time.sleep(0.05)
    assert len(calls) == count, f"{len(calls)} closed-loop run(s) instead of {count}"


def _open(at, run: Path):
    _page(at, "⑥ Results")
    at.text_input(key="results_path").set_value(str(run)).run()
    _details(at)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not at.exception, at.exception
    return at


def _first_run(writer) -> tuple:
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [_scenario()]
    at.run()
    assert not at.exception, at.exception
    # the pack of a queued run: its FETs are back to back, with the placeholder diode of the fold of page ⑤ (the fold
    # was on page ① until 2026-11-29)
    _page(at, "⑤ Run")
    at.radio(key="pack_fet_arrangement").set_value("In series, back to back: one path with both FETs (their body diodes are checked)").run()
    assert not at.exception, at.exception
    _page(at, "⑤ Run")
    next(b for b in at.button if b.label == "Start").click().run()
    _wait(writer, 1)
    back = [b for b in at.button if b.label == "← Run settings"]       # Start opens the live view of page ⑤ (2026-12-03)
    if back:
        back[0].click().run()
    run = writer[0]["out_dir"]
    deadline, done = time.time() + 60, False         # the job is done when the runner has taken the record
    while not done and time.time() < deadline:
        at.run()
        table = next((d.value for d in at.dataframe if "job" in d.value.columns), None)
        done = table is not None and len(table) == 1 and list(table["run"]) == [run.name] and list(table["status"]) == ["DONE"]
        if not done:
            time.sleep(0.1)
    assert done, "the queued closed-loop run did not show as DONE on page ⑤"
    return _open(at, run), run


def test_page_6_shows_the_card_of_a_protection_that_tripped_and_did_not_recover(ui_dir, writer):
    at, run = _first_run(writer)
    doc = recovery.read_advice(run)
    (e,) = doc["advice"]
    assert not e["recovery"]["recovered"] and e["trip"]["tick"] == 54
    assert "Recovery advice" in _texts(at.subheader) and "Body diodes in this run" in _texts(at.subheader)
    assert f"**CUV did not recover in this run** · `{REQ}`" in _texts(at.markdown)
    figures = {m.label: m.value for m in at.metric}
    assert figures["recovery level"] == "2.700 V"
    assert figures["highest lowest-cell voltage after the trip"] == "2.680 V"
    assert figures["short of the recovery level by"] == "0.020 V"
    said = _texts(at.markdown)
    assert "While CUV was tripped the discharge FET was off, and 4.00 A of charge current passed its body diode for 32 s" in said
    assert "With the declared diode (1 V forward voltage, limit 2.5 W) that is 4.0 W at most and 128 J of heat" in said
    table = next(d.value for d in at.dataframe if "recovery level" in d.value.columns and "reached in this run" in d.value.columns)
    assert list(table.iloc[0]) == ["2.700 V (now)", "not reached", "at least 32 s", "at least 128 J"]
    assert table["recovery level"].iloc[1] == f"{e['highest_level_shown']:.3f} V (highest)" and "2.650 V" in list(table["recovery level"])
    assert f"A recovery level at or below {e['highest_level_shown']:.3f} V would have recovered in this run" in said
    # the other side: this run cut a load, so it shows what the cell returned to
    warned = _texts(at.warning)
    assert "The other side." in warned and "2.580 V after 10.00 A was cut by CUV" in warned
    assert f"(SCN-ADVICE-UI-01, {run.name})" in warned and "Keep the recovery level above it." in warned
    # the body diode use of the run
    assert "body diode of the discharge FET: 32 s in all, 32 s without a break, up to 4.00 A" in said
    # the level to try starts at the highest level that would have recovered (CUV), and the button is there for a run of this session
    level = at.number_input(key=f"recovery_trial_level_{run.name}_{REQ}")
    assert level.value == pytest.approx(e["highest_level_shown"]) and level.label == "Try a recovery level of [V]"
    assert [b.label for b in at.button if b.key == f"recovery_trial_run_{run.name}_{REQ}"] == ["Run this scenario again with it"]
    assert "No file is changed" in _texts(at.caption) and "Information, not a verdict" in _texts(at.caption)


def test_a_run_without_a_trip_and_without_diode_current_shows_none_of_it(ui_dir, tmp_path):
    from bms_core.requirements import load_requirement_set

    rs = load_requirement_set(M50T)
    quiet = _dut(_inputs(60, current=np.full(60, -3.0)), [oracle_view(rs.by_id(REQ))])
    run = _write_run(tmp_path / "RUN-QUIET", quiet, np.full(60, -3.0), rs_path=M50T, verifies=[REQ])
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _open(at, run)
    assert "SCN-MADE-01" in _texts(at.subheader)
    assert "Recovery advice" not in _texts(at.subheader) and "Body diodes in this run" not in _texts(at.subheader)
    assert not [b for b in at.button if b.label == "Run this scenario again with it"]
    assert not (run / "recovery_advice.json").exists()        # opening a folder writes nothing into it


def test_a_run_of_another_session_shows_the_card_without_the_button(ui_dir, tmp_path):
    """A run folder the app did not start in this session (an older run, a run of the command line): the advice is worked
    out from its logs, and the page says why it offers no trial."""
    from bms_core.requirements import load_requirement_set

    rs = load_requirement_set(M50T)
    vmin, current = _made_inputs()
    log = _dut(_inputs(N, vmin=vmin, current=current), [oracle_view(rs.by_id(REQ))])
    run = _write_run(tmp_path / "RUN-ELSEWHERE", log, current, rs_path=M50T, verifies=[REQ])
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _open(at, run)
    assert f"**CUV did not recover in this run** · `{REQ}`" in _texts(at.markdown)
    assert not [b for b in at.button if b.label == "Run this scenario again with it"]
    assert "A trial needs the scenario, the DUT and the requirement set of this run" in _texts(at.caption)
    assert "The run declares no body diode" in _texts(at.markdown)          # this folder's job declares none
    assert not (run / "recovery_advice.json").exists()


def test_the_button_queues_the_same_scenario_with_the_level_and_shows_both_runs(ui_dir, writer):
    before = hashlib.sha256(M50T.read_bytes()).hexdigest()
    at, run = _first_run(writer)
    key = f"{run.name}_{REQ}"
    at.number_input(key=f"recovery_trial_level_{key}").set_value(2.65).run()
    assert not at.exception, at.exception
    at.button(key=f"recovery_trial_run_{key}").click().run()
    assert not at.exception, at.exception
    assert "Queued: the same scenario with a recovery level of 2.65 V for REQ-CUV-TRIP-01" in _texts(at.success)
    _wait(writer, 2)
    first, second = writer
    # the same scenario, the same DUT; the level in the slot of CUV; the requirement set is the trial copy
    assert second["spec"].id == first["spec"].id and second["spec"].stimulus == first["spec"].stimulus
    assert second["spec"].pack == first["spec"].pack and not second["kw"].get("live")
    assert first["params"]["thresholds"][3] == 2.7 and second["params"]["thresholds"][3] == 2.65
    assert [a for k, (a, b) in enumerate(zip(first["params"]["thresholds"], second["params"]["thresholds"])) if a != b and k != 3] == []
    assert second["params"]["delays"] == first["params"]["delays"]
    assert first["rs"].id == "REQSET-M50T-3S4P-V0" and second["rs"].id == "REQSET-M50T-3S4P-V0-TRIAL-CUV-REC-2650MV"
    assert Path(second["rs"].path).parent == ui_dir / "trial" / run.name
    assert f"tried after run {run.name}" in second["rs"].meta["note"]
    assert hashlib.sha256(M50T.read_bytes()).hexdigest() == before           # the set of the session is the file it was
    # the trial run recovered, and the page puts the two next to each other
    (e2,) = recovery.read_advice(second["out_dir"])["advice"]
    assert e2["recovery"]["recovered"] and e2["recovery"]["level"] == 2.65
    (e1,) = recovery.read_advice(run)["advice"]
    assert e2["recovery"]["tick"] == next(r["recovery_tick"] for r in e1["levels"] if r["level"] == 2.65)
    deadline, rows = time.time() + 60, None
    while rows is None and time.time() < deadline:
        time.sleep(0.2)
        at.run()
        rows = next((d.value for d in at.dataframe if "run" in d.value.columns and "recovered at" in d.value.columns), None)
        if rows is not None and len(rows) < 2:
            rows = None
    assert rows is not None, "the trial run did not show up next to the first run"
    assert list(rows["run"]) == [f"{run.name} (this run)", f"{second['out_dir'].name} (trial)"]
    assert list(rows["recovery level"]) == ["2.700 V", "2.650 V"]
    assert list(rows["recovered at"]) == ["not in the run", f"{e2['recovery']['at_s']:g} s"]
    assert list(rows["current through the body diode"]) == ["32 s", f"{e2['diode']['conducting_s']:g} s"]
    assert "**This run and its trials**" in _texts(at.markdown)
    # the trial run on the page says that it is one
    _open(at, second["out_dir"])
    assert "This run is a trial: it was judged with REQSET-M50T-3S4P-V0-TRIAL-CUV-REC-2650MV" in _texts(at.caption)
    assert "**CUV recovered " in _texts(at.markdown)
    # a value on the wrong side of the trip level is refused with a sentence and queues nothing
    _open(at, run)
    at.number_input(key=f"recovery_trial_level_{key}").set_value(2.40).run()
    at.button(key=f"recovery_trial_run_{key}").click().run()
    assert not at.exception, at.exception
    assert "No trial was queued: a recovery level of REQ-CUV-TRIP-01 must be above its trip level 2.5 V, not 2.4 V." in _texts(at.error)
    time.sleep(0.5)
    assert len(writer) == 2


def test_a_trial_that_fails_is_said_with_its_error_and_is_not_waited_for(ui_dir, writer):
    at, run = _first_run(writer)
    key = f"{run.name}_{REQ}"
    at.number_input(key=f"recovery_trial_level_{key}").set_value(FAILING_LEVEL).run()
    at.button(key=f"recovery_trial_run_{key}").click().run()
    assert not at.exception, at.exception
    assert f"Queued: the same scenario with a recovery level of {FAILING_LEVEL:g} V" in _texts(at.success)
    deadline, said = time.time() + 60, ""
    while "did not run to its end" not in said and time.time() < deadline:
        time.sleep(0.2)
        at.run()
        assert not at.exception, at.exception
        said = _texts(at.caption)
    assert (f"the trial with {FAILING_LEVEL:g} V did not run to its end (failed: RuntimeError: the made closed loop stops for "
            "this level); page ⑤ lists the job.") in said
    assert "Open this page again to see it when it is done" not in said
    assert not [d for d in at.dataframe if "recovered at" in d.value.columns]       # no run to put next to the first one
    assert len(writer) == 1 and f"**CUV did not recover in this run** · `{REQ}`" in _texts(at.markdown)
