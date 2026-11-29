"""What a run is checked for besides its requirements is chosen on page ⑤ (asked for by the lead on 2026-11-29),
headless with Streamlit AppTest.

The fold "Body diodes and regeneration" stood on page ①, with the pack. It is on page ⑤ now, under the box "What the
queue will run" and above the fold of the engine: what a run is checked for is chosen where the run is started.
Decided by the lead on the same day: a pack with a charge path and a discharge path of their own is not checked for a
refused charge. Every path has one FET there, a load returns its current through the discharge path, which does not
block it, and the open charge FET refuses nothing.

Expectations:

* page ① has none of the inputs of the fold; page ⑤ has the fold above the one of the engine with every input under
  the key it had, and a new session has nothing chosen;
* what is chosen in the fold is in the title of the fold and in the two lines of the box above it after the same
  step, and it is still there after another page was shown;
* separate paths: the box of a load that regenerates is drawn empty and cannot be ticked, one line says why, and the
  pack section of a queued run has no ``regeneration`` although the box was ticked before. Back in series the box
  can be ticked again and starts empty, and its numbers are the ones that were typed;
* a selected load that returns current: with separate paths the box of page ⑤ says what the pack model does not
  simulate there, instead of where to tick.

What the inputs declare is in tests/python/test_app_body_diode.py, test_app_fet_arrangement.py and
test_app_regeneration.py; what the judge does with a run that declares separate paths is in
tests/python/test_refused_charge.py. MATLAB is replaced by the recorder of tests/python/test_app_body_diode.py.
"""

from __future__ import annotations

import pytest

from test_app_body_diode import PARALLEL, SERIES, _checks, _page, _queued_pack, _start, _texts, recorder, ui_dir  # noqa: F401
from test_app_regeneration import _with_a_load
from test_app_simple_pages import CHECK_KEYS, _folds, _keys

FOLD = "**Body diodes and regeneration**"
ENGINE = "**Engine and speed**"
HEAD = "**What the queue will run**"
REGEN_FIELDS = ("pack_regeneration_bus_capacitance_uf", "pack_regeneration_max_fet_voltage_v")
WHY_NOT = ("Not checked with a charge path and a discharge path of their own: a load returns its current through the "
           "discharge path, so the open charge FET refuses nothing. The pack model has one path and does not simulate that.")
MODEL_NOTE = ("- `SCN-LOAD-SINE-01` returns current to the pack in a part of the run. With separate charge and discharge "
              "paths that current comes back through the discharge path and charges the pack whatever the charge FET "
              "does. The pack model blocks it while the charge FET is off, and nothing checks it.")


def _box(at) -> str:
    marks = [str(m.value) for m in at.markdown]
    assert HEAD in marks
    return "\n".join(marks[marks.index(HEAD):])


def _titles(at) -> list:
    return [label for label in _folds(at) if label.startswith("**")]


def test_the_fold_is_on_page_5_above_the_engine_and_page_1_has_none_of_its_inputs(ui_dir):  # noqa: F811
    at = _start()                                                       # page ①
    assert not (CHECK_KEYS & _keys(at)) and not [t for t in _titles(at) if t.startswith(FOLD)]
    assert "Body diodes of the FETs" not in _texts(at.markdown) and "Regeneration into an open charge FET" not in _texts(at.markdown)
    _checks(at)                                                         # page ⑤
    titles = _titles(at)
    assert titles[0] == FOLD + " :gray[not checked]" and titles[1].startswith(ENGINE) and len(titles) == 2
    assert CHECK_KEYS <= _keys(at)
    assert at.radio(key="pack_fet_arrangement").value is None and at.checkbox(key="pack_regenerates").value is False
    assert "- Body diode check: not chosen (nothing is checked)" in _box(at) and "Refused charge check" not in _box(at)
    for word in ("fet_arrangement", "regenerates"):                     # the pack of the session is the one it was
        assert not at.session_state["pack"].get(word)


def test_what_is_chosen_is_in_the_title_and_in_the_box_after_the_same_step_and_stays(ui_dir):  # noqa: F811
    at = _checks(_start())
    at.radio(key="pack_fet_arrangement").set_value(SERIES).run()
    assert not at.exception, at.exception
    assert _titles(at)[0] == FOLD + " :gray[body diodes: limit 2.5 W · regeneration: not checked]"
    assert "- Body diode check: on, limit 2.5 W at 1 V (FETs in series, back to back)" in _box(at)
    at.checkbox(key="pack_regenerates").check().run()
    at.number_input(key="pack_regeneration_max_fet_voltage_v").set_value(60.0).run()
    assert not at.exception, at.exception
    title = FOLD + " :gray[body diodes: limit 2.5 W · regeneration: limit 60 V]"
    line = "- Refused charge check: on, limit 60 V across the open charge FET with 1000 µF at the terminals (a load that regenerates)"
    assert _titles(at)[0] == title and line in _box(at)
    box = _box(at)
    assert box.index("- Body diode check:") < box.index("- Refused charge check:") < box.index("- Scenarios (1)")
    # another page and back: the inputs are drawn from the pack of the session, which holds what was chosen
    _page(at, "① Pack & cell")
    assert (at.session_state["pack"]["fet_arrangement"], at.session_state["pack"]["regenerates"]) == ("series", True)
    _checks(at)
    assert _titles(at)[0] == title and line in _box(at)
    assert at.radio(key="pack_fet_arrangement").value == SERIES and at.checkbox(key="pack_regenerates").value is True
    assert at.number_input(key="pack_regeneration_max_fet_voltage_v").value == 60.0


def test_with_separate_paths_a_load_that_regenerates_cannot_be_declared(ui_dir, recorder):  # noqa: F811
    """Decided by the lead on 2026-11-29 (the same rule for a scenario file: tests/python/test_refused_charge.py)."""
    at = _checks(_start())
    at.checkbox(key="pack_regenerates").check().run()                    # no arrangement chosen: declared, as before
    at.number_input(key="pack_regeneration_bus_capacitance_uf").set_value(470.0).run()
    assert not at.exception, at.exception
    assert _queued_pack(at, recorder)["regeneration"] == {"bus_capacitance_f": 0.00047, "max_fet_voltage_v": 40.0}

    at.radio(key="pack_fet_arrangement").set_value(PARALLEL).run()
    assert not at.exception, at.exception
    with pytest.raises(KeyError):
        at.checkbox(key="pack_regenerates")                             # the box that can be ticked is not on the page
    locked = at.checkbox(key="pack_regenerates_separate")
    assert (locked.value, locked.disabled) == (False, True)
    assert locked.label == "The load regenerates and does not stop by itself: check what a refused charge current does"
    assert [at.number_input(key=k).disabled for k in REGEN_FIELDS] == [True, True]
    assert WHY_NOT in _texts(at.caption)
    assert _titles(at)[0] == FOLD + " :gray[body diodes: none in the current (separate paths) · regeneration: not checked]"
    assert "Refused charge check" not in _box(at)
    separate = _queued_pack(at, recorder)
    assert "regeneration" not in separate and separate["fet_arrangement"] == "parallel"
    assert at.session_state["pack"]["regenerates"] is False

    at.radio(key="pack_fet_arrangement").set_value(SERIES).run()         # one path again
    assert not at.exception, at.exception
    box = at.checkbox(key="pack_regenerates")
    assert (box.value, box.disabled) == (False, False)                  # it can be ticked, and it starts empty
    assert at.number_input(key="pack_regeneration_bus_capacitance_uf").value == 470.0      # the number that was typed
    box.check().run()
    series = _queued_pack(at, recorder)
    assert series["regeneration"] == {"bus_capacitance_f": 0.00047, "max_fet_voltage_v": 40.0}
    assert series["body_diode"]["max_power_w"] == 2.5 and "fet_arrangement" not in series


def test_a_load_that_returns_current_is_told_what_the_model_does_not_simulate_with_separate_paths(ui_dir):  # noqa: F811
    at = _with_a_load("sine")
    _checks(at)
    assert "tick the box under Body diodes and regeneration below." in _box(at)       # nothing chosen: where to tick
    at.radio(key="pack_fet_arrangement").set_value(PARALLEL).run()
    assert not at.exception, at.exception
    box = _box(at)
    assert MODEL_NOTE in box and "tick the box" not in box and "Refused charge check" not in box
    at.radio(key="pack_fet_arrangement").set_value(SERIES).run()
    at.checkbox(key="pack_regenerates").check().run()
    assert not at.exception, at.exception
    box = _box(at)
    assert "returns current to the pack" not in box and "- Refused charge check: on, limit 40 V" in box
