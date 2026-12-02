"""Initial state of charge on page ① (decision of the team lead, 2026-11-16), headless with Streamlit AppTest.

Until 2026-11-16 the page had one text field, "Initial SOC per group (comma separated, cycled over Ns)", and the nine
tests of test_app_initial_soc.py pinned what happened when the number of values differed from Ns or the field was
empty (decision of 2026-11-10). The team lead replaced the field by a table: a state of charge of the pack with a
random difference between the series groups, an Override per group, and the rested cell voltage of every value. The
table has one value per group whatever is entered, so a count that differs from Ns and an empty field cannot occur
any more; the nine tests went with the field (the lead's instruction of 2026-11-16 to replace tests that a feature
needs replaced).

Expectations:

* the first pack starts as it always did: three groups with values of their own, 0.99, 0.93 and 0.90, and a queued
  closed-loop run gets exactly that pack section;
* a group without Override gets the value of the pack with a difference of rested voltage of at most the given
  millivolts; the same seed gives the same values, another seed other values, and a difference of 0 the value of the
  pack for every such group;
* a group with Override has the value that was entered, whatever the pack value is;
* a larger Ns adds groups filled from the pack value and keeps the groups that were there; a smaller Ns drops the
  last ones; no warning about a number of values appears on page ① or page ⑤;
* the page shows the rested voltage of every value (the OCV of the stage) and the difference between the highest and
  the lowest group;
* the values of the page are what a queued closed-loop job gets, to the last digit; MATLAB is replaced by a recorder.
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


def _socs(at) -> list[float]:
    return list(at.session_state["pack"]["initial_soc"])


def _rest_voltage(soc: float) -> float:
    from bms_core.generator_b import default_stage, load_stage_plant
    return float(load_stage_plant(default_stage(), temperature_c=25.0).ocv(float(soc), None))


def test_the_first_pack_starts_as_it_always_did(ui_dir, recorder):
    at = _start()
    # since 2026-11-29 the groups stand behind a fold whose title says what is in use; the value of the pack stands open
    assert "**State of charge of each group** :gray[G1 99 % · G2 93 % · G3 90 %]" in [e.label for e in at.expander]
    assert at.number_input(key="pack_soc_base").value == 93.0 and at.number_input(key="pack_soc_spread").value == 15.0
    assert at.number_input(key="pack_soc_seed").value == 1
    assert [at.checkbox(key=f"pack_soc_override_{k}").value for k in range(3)] == [True, True, True]
    assert [at.number_input(key=f"pack_soc_value_{k}").value for k in range(3)] == [99.0, 93.0, 90.0]
    assert _socs(at) == [0.99, 0.93, 0.9]
    assert not [w for w in at.text_input if w.key == "pack_soc"], "the comma separated field is gone"
    assert "In use: G1 99 %, G2 93 %, G3 90 %." in _texts(at.caption)
    pack = _queued_pack(at, recorder)
    assert pack["initial_soc"] == [[0.99] * 4, [0.93] * 4, [0.9] * 4]
    assert "initial SOC per group 0.99, 0.93, 0.9, deviation seed 1" in _texts(at.caption)        # page ⑤, as before
    assert "Initial SOC per group:" not in _texts(at.warning)      # no warning about a number of values (the example's
    #                                                                 own pack is still named as different, as before)


def test_a_group_without_override_gets_the_pack_value_with_a_small_random_difference(ui_dir, recorder):
    at = _start()
    for k in range(3):
        at.checkbox(key=f"pack_soc_override_{k}").uncheck().run()
    assert not at.exception
    first = _socs(at)
    base_v = _rest_voltage(0.93)
    volts = [_rest_voltage(s) for s in first]
    assert len(set(first)) == 3, f"three groups, three values: {first}"
    assert all(abs(v - base_v) <= 0.0155 for v in volts), [round(1000 * (v - base_v), 2) for v in volts]
    assert not [w for w in at.number_input if (w.key or "").startswith("pack_soc_value_")]
    # the same settings give the same pack; another seed another one; no difference gives the pack value
    at.number_input(key="pack_soc_seed").set_value(2).run()
    assert _socs(at) != first
    at.number_input(key="pack_soc_seed").set_value(1).run()
    assert _socs(at) == first
    at.number_input(key="pack_soc_spread").set_value(60.0).run()
    wide = _socs(at)
    assert max(abs(_rest_voltage(s) - base_v) for s in wide) > 0.015 and all(abs(_rest_voltage(s) - base_v) <= 0.0605 for s in wide)
    at.number_input(key="pack_soc_spread").set_value(0.0).run()
    assert _socs(at) == [0.93, 0.93, 0.93]
    at.number_input(key="pack_soc_base").set_value(50.0).run()
    assert _socs(at) == [0.5, 0.5, 0.5]
    assert _queued_pack(at, recorder)["initial_soc"] == [[0.5] * 4] * 3


def test_a_group_with_override_keeps_the_value_that_was_entered(ui_dir, recorder):
    at = _start()
    at.checkbox(key="pack_soc_override_0").uncheck().run()
    at.checkbox(key="pack_soc_override_2").uncheck().run()
    at.number_input(key="pack_soc_value_1").set_value(41.5).run()
    filled = _socs(at)
    assert filled[1] == 0.415 and filled[0] != 0.99 and filled[2] != 0.9
    at.number_input(key="pack_soc_base").set_value(20.0).run()
    at.number_input(key="pack_soc_seed").set_value(7).run()
    moved = _socs(at)
    assert moved[1] == 0.415 and moved[0] != filled[0] and moved[2] != filled[2]
    assert abs(_rest_voltage(moved[0]) - _rest_voltage(0.20)) <= 0.0155
    # Override on again starts at the value the group has at that moment
    at.checkbox(key="pack_soc_override_0").check().run()
    assert at.number_input(key="pack_soc_value_0").value == pytest.approx(100.0 * moved[0])
    pack = _queued_pack(at, recorder)
    assert [row[0] for row in pack["initial_soc"]] == pytest.approx(moved, abs=1e-12)
    assert all(len(set(row)) == 1 and len(row) == 4 for row in pack["initial_soc"])


def test_a_change_of_ns_adds_filled_groups_and_drops_the_last_ones_without_a_warning(ui_dir, recorder):
    at = _start()
    at.number_input(key="pack_ns").set_value(5).run()
    assert not at.exception
    five = _socs(at)
    assert five[:3] == [0.99, 0.93, 0.9] and len(five) == 5
    assert [at.checkbox(key=f"pack_soc_override_{k}").value for k in range(5)] == [True, True, True, False, False]
    assert all(abs(_rest_voltage(s) - _rest_voltage(0.93)) <= 0.0155 for s in five[3:]) and five[3] != five[4]
    assert not at.warning and not at.error
    pack = _queued_pack(at, recorder)
    assert pack["ns"] == 5 and [row[0] for row in pack["initial_soc"]] == five
    assert "Initial SOC per group:" not in _texts(at.warning) and "values for Ns" not in _texts(at.warning)
    _page(at, "① Pack & cell")
    at.number_input(key="pack_ns").set_value(2).run()
    assert _socs(at) == [0.99, 0.93] and not at.warning and not at.error
    at.number_input(key="pack_ns").set_value(4).run()
    assert _socs(at)[:3] == [0.99, 0.93, 0.9] and _socs(at)[3] == five[3], "the same seed fills group 4 as before"


def test_the_page_shows_the_rested_voltage_of_every_value(ui_dir, recorder):
    at = _start()
    shown = _texts(at.markdown)
    for soc in (0.99, 0.93, 0.9):
        assert f"**{_rest_voltage(soc):.3f}**" in shown, f"the rested voltage of {soc} must be shown"
    volts = [_rest_voltage(s) for s in (0.99, 0.93, 0.9)]
    assert f"Rested pack voltage {sum(volts):.3f} V; highest group minus lowest group {1000 * (max(volts) - min(volts)):.0f} mV" \
        in _texts(at.caption)
    assert _rest_voltage(0.99) > _rest_voltage(0.93) > _rest_voltage(0.9) > 3.9


@pytest.mark.parametrize("ns, np_cells", [(1, 1), (16, 8)])
def test_the_smallest_and_the_largest_pack(ui_dir, recorder, ns, np_cells):
    at = _start()
    at.number_input(key="pack_ns").set_value(ns).run()
    at.number_input(key="pack_np").set_value(np_cells).run()
    assert not at.exception, at.exception
    values = _socs(at)
    assert len(values) == ns and values[0] == 0.99 and all(0.0 <= s <= 1.0 for s in values)
    assert len([w for w in at.checkbox if (w.key or "").startswith("pack_soc_override_")]) == ns


def test_a_pack_of_an_older_session_keeps_its_values(ui_dir, recorder):
    """A session that was made before the table has a list of values and no values of the groups' own: the page takes
    the list (cycled over Ns, as it was) as the groups' values."""
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    pack = dict(at.session_state["pack"])
    for key in ("soc_set", "soc_base", "soc_spread_mv", "soc_seed"):
        pack.pop(key)
    pack["initial_soc"] = [0.8, 0.7]
    at.session_state["pack"] = pack
    _page(at, "⑤ Run")                                       # before page ① was open: the list, cycled over three groups
    assert "initial SOC per group 0.8, 0.7, 0.8" in _texts(at.caption)
    _page(at, "① Pack & cell")
    assert _socs(at) == [0.8, 0.7, 0.8] and [at.checkbox(key=f"pack_soc_override_{k}").value for k in range(3)] == [True] * 3
