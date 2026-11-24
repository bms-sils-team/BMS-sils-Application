"""Fault-injection tab of page ④ (gap G10), headless with Streamlit AppTest.

The capability check of 2026-11-03 found that the tab truncated seconds to ticks (int), lost an applied fault when the
page reran, held one fault in practice, accepted a quantisation step of 0 (which becomes NaN, another fault) and had no
seed input. These tests pin the fixes: rounding, faults kept in the session, one fault per signal on several signals,
per-type validation, a noise seed, a list with remove buttons, and the faults in the closed-loop jobs queued on page ⑤
(the MATLAB runner is replaced by a recorder, so no MATLAB starts)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLES = ROOT / "scenarios" / "examples"
UNIT = {"max_group_voltage_v": "V", "min_group_voltage_v": "V", "pack_current_a": "A", "temperature_c": "°C"}


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _start(tmp_path, monkeypatch, *scenarios: str) -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [ScenarioSpec.load(EXAMPLES / f"{s}.yaml") for s in scenarios or ("SCN-COV-CL-301",)]
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    assert not at.exception, at.exception
    return at


def _apply(at: AppTest, ftype: str, signal: str, t0: float, t1: float, value=None, seed=None) -> AppTest:
    at.selectbox(key="fault_type").set_value(ftype)
    at.selectbox(key="fault_signal").set_value(signal)
    at.number_input(key="fault_from").set_value(t0)
    at.number_input(key="fault_to").set_value(t1)
    at.run()                                   # the value input depends on the type and the signal's unit
    assert not at.exception, at.exception
    if value is not None:
        at.number_input(key=f"fault_value_{ftype}_{UNIT[signal]}").set_value(value)
    if seed is not None:
        at.number_input(key="fault_seed").set_value(seed)
    next(b for b in at.button if b.label == "Apply fault").click().run()
    assert not at.exception, at.exception
    return at


def _selected_faults(at: AppTest) -> dict:
    table = at.dataframe[-1].value
    return dict(zip(table["id"], table["faults"]))


def test_seconds_become_ticks_by_rounding(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    _apply(at, "offset", "pack_current_a", 0.7, 2.3, value=10.0)
    f = at.session_state["ui_faults"]["pack_current_a"]
    assert int(0.7 / 0.1) == 6 and int(2.3 / 0.1) == 22         # what int() gave (the check: 1990 of 6001 inputs moved)
    assert (f["t0_tick"], f["t1_tick"]) == (7, 23)
    assert (f["t0_s"], f["t1_s"], f["value"]) == (0.7, 2.3, 10.0)
    assert "0.7 s -> tick 7, 2.3 s -> tick 23" in _texts(at.caption)
    assert "offset@pack_current_a [7..23]" in _selected_faults(at)["SCN-COV-CL-301"]


def test_applied_faults_survive_reruns_and_page_changes(tmp_path, monkeypatch):
    """K1 (ui_fault_persist.json): the fault was gone after one rerun of the same page."""
    at = _start(tmp_path, monkeypatch)
    _apply(at, "offset", "pack_current_a", 2.0, 10.0, value=10.0)
    at.run()
    at.run()
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert "offset +10 A on pack_current_a from 2 s to 10 s (ticks 20..100)" in _texts(at.caption)
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    assert not at.exception
    assert list(at.session_state["ui_faults"]) == ["pack_current_a"]
    assert "Applied sensor faults (1)" in _texts(at.markdown)
    assert "offset@pack_current_a [20..100]" in _selected_faults(at)["SCN-COV-CL-301"]
    assert "**Sensor faults:** offset@pack_current_a" in _texts(at.sidebar.markdown)


def test_one_fault_per_signal_on_several_signals(tmp_path, monkeypatch):
    """Several signals at once; a second fault on the same signal replaces the first (the harness injects one per
    signal), and a UI fault replaces a scenario's own fault on that signal (SCN-COV-CL-303 freezes vmax itself)."""
    at = _start(tmp_path, monkeypatch, "SCN-COV-CL-301", "SCN-COV-CL-303")
    _apply(at, "offset", "pack_current_a", 2.0, 10.0, value=10.0)
    _apply(at, "dropout_nan", "temperature_c", 1.0, 2.0)
    faults = _selected_faults(at)
    assert "frozen@max_group_voltage_v [20..300]" in faults["SCN-COV-CL-303"]       # its own fault, untouched so far
    _apply(at, "quantize", "max_group_voltage_v", 3.0, 6.0, value=0.05)
    assert set(at.session_state["ui_faults"]) == {"pack_current_a", "temperature_c", "max_group_voltage_v"}
    faults = _selected_faults(at)
    assert "frozen@max_group_voltage_v" not in faults["SCN-COV-CL-303"]
    for sid in ("SCN-COV-CL-301", "SCN-COV-CL-303"):
        assert "quantize@max_group_voltage_v [30..60]" in faults[sid] and "offset@pack_current_a [20..100]" in faults[sid]
        assert "dropout_nan@temperature_c [10..20]" in faults[sid]
    _apply(at, "noise", "pack_current_a", 4.0, 8.0, value=3.0, seed=5)
    ui = at.session_state["ui_faults"]
    assert len(ui) == 3 and ui["pack_current_a"]["type"] == "noise"
    assert "(replaces offset on pack_current_a)" in _texts(at.success)


@pytest.mark.parametrize("ftype, signal, t0, t1, value, message", [
    ("quantize", "max_group_voltage_v", 2.0, 10.0, 0.0, "the quantisation step must be greater than 0"),
    ("noise", "pack_current_a", 2.0, 10.0, 0.0, "the noise sigma must be greater than 0"),
    ("offset", "pack_current_a", 2.0, 10.0, 0.0, "an offset of 0 changes nothing"),
    ("frozen", "max_group_voltage_v", 5.0, 5.0, None, "'to' (5 s) must be later than 'from' (5 s)"),
    ("dropout_nan", "min_group_voltage_v", 6.0, 4.0, None, "'to' (4 s) must be later than 'from' (6 s)"),
    ("frozen", "max_group_voltage_v", 0.31, 0.34, None, "shorter than one tick of 0.1 s (ticks 3..3)"),
])
def test_invalid_faults_are_refused(tmp_path, monkeypatch, ftype, signal, t0, t1, value, message):
    """K1: a quantize step of 0 (the old default) became NaN, i.e. a NaN dropout, and 'to <= from' was ignored."""
    at = _start(tmp_path, monkeypatch)
    _apply(at, ftype, signal, t0, t1, value=value)
    assert message in _texts(at.error)
    assert at.session_state["ui_faults"] == {}


def test_noise_seed_is_kept_with_the_fault(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    _apply(at, "noise", "max_group_voltage_v", 2.0, 10.0, value=0.02, seed=7)
    f = at.session_state["ui_faults"]["max_group_voltage_v"]
    assert (f["type"], f["value"], f["seed"]) == ("noise", 0.02, 7)
    assert "noise sigma 0.02 V, seed 7 on max_group_voltage_v" in _texts(at.markdown)


def test_remove_buttons(tmp_path, monkeypatch):
    at = _start(tmp_path, monkeypatch)
    _apply(at, "offset", "pack_current_a", 2.0, 10.0, value=10.0)
    _apply(at, "frozen", "max_group_voltage_v", 2.0, 10.0)
    at.button(key="remove_fault_pack_current_a").click().run()
    assert not at.exception
    assert list(at.session_state["ui_faults"]) == ["max_group_voltage_v"]
    assert "offset@pack_current_a" not in _selected_faults(at)["SCN-COV-CL-301"]
    next(b for b in at.button if b.label == "Remove all faults").click().run()
    assert not at.exception
    assert at.session_state["ui_faults"] == {}
    assert "No sensor fault applied." in _texts(at.caption)


def test_queued_closed_loop_jobs_carry_the_faults(tmp_path, monkeypatch):
    """The applied faults go into every closed-loop job queued on page ⑤, as Fault entries with the rounded ticks and the
    seed, next to the pack section of page ①; MATLAB is replaced by a recorder."""
    import bms_core.run_ids
    import bms_core.tier_b
    from bms_core.scenarios import Fault

    calls: list[dict] = []

    def fake_run_tier_b(spec, rs, dut_desc, dut_params, *, out_dir, cancel=None, **kw):
        calls.append({"spec": spec, "dut_desc": dut_desc, "dut_params": dut_params, "out_dir": out_dir})
        return {"engine": {"engine_status": "ok"}, "results": {"verdict": "PASS", "checks": []}}

    def fake_new_run_dir(root):
        d = tmp_path / "runs" / f"RUN-TEST-{len(list((tmp_path / 'runs').glob('RUN-*'))) + 1:04d}"
        d.mkdir(parents=True)
        return d

    monkeypatch.setattr(bms_core.tier_b, "run_tier_b", fake_run_tier_b)
    monkeypatch.setattr(bms_core.run_ids, "new_run_dir", fake_new_run_dir)
    monkeypatch.setenv("BMS_MATLAB_EXE", sys.executable)     # the run page queues only when a MATLAB executable exists
    at = _start(tmp_path, monkeypatch, "SCN-COV-CL-301", "SCN-OCD-CL-302")
    _apply(at, "offset", "pack_current_a", 2.0, 10.0, value=10.0)
    _apply(at, "noise", "max_group_voltage_v", 0.7, 2.3, value=0.02, seed=7)
    at.sidebar.radio[0].set_value("⑤ Run").run()
    queue = next(b for b in at.button if b.label == "Queue closed-loop selection")
    assert not queue.disabled
    queue.click().run()
    assert not at.exception, at.exception
    deadline = time.time() + 60
    while len(calls) < 2 and time.time() < deadline:
        time.sleep(0.1)
    assert len(calls) == 2, calls
    params = at.session_state["dut_params"]
    want = [Fault("offset", "pack_current_a", 20, 100, value=10.0, seed=0),
            Fault("noise", "max_group_voltage_v", 7, 23, value=0.02, seed=7)]
    for c in calls:
        assert c["spec"].faults == want
        assert c["spec"].pack["ns"] == 3 and c["spec"].pack["np"] == 4
        assert c["dut_desc"] == json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
        assert c["dut_params"]["thresholds"] == params["thresholds"]
    assert sorted(c["spec"].id for c in calls) == ["SCN-COV-CL-301", "SCN-OCD-CL-302"]
