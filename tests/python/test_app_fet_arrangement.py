"""How the charge FET and the discharge FET are arranged, a choice of two that starts with neither chosen, and what
the box of page ⑤ says of it (asked for by the lead on 2026-11-24), headless with Streamlit AppTest. The choice
stood on page ① until 2026-11-29 and is on page ⑤ since (test_app_body_diode.py:_checks). MATLAB is replaced by the
recorder of tests/python/test_app_body_diode.py.

Expectations:

* a new pack has neither option chosen: a sentence above the choice says what choosing does and that until then
  nothing is checked, the three numbers are there and disabled, the pack section of a queued run has no key of it,
  and the box of page ⑤ says "not chosen";
* "in series, back to back" opens the three numbers (the limit starts with 2.5 W), the pack section gets
  ``body_diode`` and no ``fet_arrangement`` (the declaration it was while the page had a box), and the box of page ⑤
  says that the check is on, with the limit;
* "in parallel" disables the numbers, the pack section gets ``fet_arrangement`` "parallel" and no ``body_diode``,
  and the box of page ⑤ says that the check is off because the paths are parallel;
* a pack that was kept while the page had the box "Back to back": ticked is "in series", not ticked is not chosen;
* the same for a pack of another shape (2S2P).
"""

from __future__ import annotations

from test_app_body_diode import (APP, FIELDS, PARALLEL, SERIES, AppTest, _checks, _page, _queued_pack, _start, _texts,  # noqa: F401
                                 recorder, ui_dir)

KEY = "pack_fet_arrangement"
HEAD = "**What the queue will run**"
# (the three lines named "page ①" until 2026-11-29: the choice is on the page of the box now)
NOT_CHOSEN = "- Body diode check: not chosen (nothing is checked)"
CHECK_ON = "- Body diode check: on, limit 2.5 W at 1 V (FETs in series, back to back)"
CHECK_OFF = "- Body diode check: off (separate charge and discharge paths in parallel: no body diode carries the pack current)"


def _pack_caption(at) -> str:
    """What page ⑤ says of the pack its runs use (the caption inside the fold of the engine)."""
    return next(str(c.value) for c in at.caption if str(c.value).startswith("Closed-loop runs use the pack"))


def _box(at) -> str:
    marks = [str(m.value) for m in at.markdown]
    assert HEAD in marks
    return "\n".join(marks[marks.index(HEAD):])


def test_a_new_pack_has_neither_chosen_and_nothing_is_declared(ui_dir, recorder):  # noqa: F811
    at = _checks(_start())
    choice = at.radio(key=KEY)
    assert choice.value is None and list(choice.options) == [SERIES, PARALLEL]
    assert "Until one is chosen nothing is checked." in _texts(at.caption) and "Not chosen: nothing is checked." in _texts(at.caption)
    assert [at.number_input(key=k).disabled for k in FIELDS] == [True, True, True]
    assert [at.number_input(key=k).value for k in FIELDS] == [1.0, 2.5, 0.0]
    pack = _queued_pack(at, recorder)
    assert "body_diode" not in pack and "fet_arrangement" not in pack
    # (until 2026-11-29: no caption of page ⑤ named a body diode. The fold of the choice is on this page now, with its
    # own captions, so the line is held where it was meant: what the page says of the pack of its runs)
    assert NOT_CHOSEN in _box(at) and "body diode" not in _pack_caption(at)


def test_in_series_declares_the_limit_and_in_parallel_declares_the_paths(ui_dir, recorder):  # noqa: F811
    at = _checks(_start())
    at.radio(key=KEY).set_value(SERIES).run()
    assert not at.exception, at.exception
    assert [at.number_input(key=k).disabled for k in FIELDS] == [False, False, False]
    assert at.number_input(key="pack_body_diode_max_power_w").value == 2.5            # the limit a person starts with
    series = _queued_pack(at, recorder)
    assert series["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0} and "fet_arrangement" not in series
    assert CHECK_ON in _box(at) and NOT_CHOSEN not in _box(at)

    _checks(at)
    at.number_input(key="pack_body_diode_max_power_w").set_value(4.0).run()
    at.number_input(key="pack_body_diode_for_s").set_value(2.0).run()
    assert _queued_pack(at, recorder)["body_diode"]["max_power_w"] == 4.0
    assert "- Body diode check: on, limit 4 W at 1 V for longer than 2 s (FETs in series, back to back)" in _box(at)

    _checks(at)
    at.radio(key=KEY).set_value(PARALLEL).run()
    assert not at.exception, at.exception
    assert [at.number_input(key=k).disabled for k in FIELDS] == [True, True, True]
    assert "no body diode carries the pack current. The pictures and the results of a run then name no body diode" in _texts(at.caption)
    parallel = _queued_pack(at, recorder)
    assert parallel["fet_arrangement"] == "parallel" and "body_diode" not in parallel
    assert parallel == {**{k: v for k, v in series.items() if k != "body_diode"}, "fet_arrangement": "parallel"}
    assert CHECK_OFF in _box(at) and "charge and discharge paths in parallel (no body diode)" in _texts(at.caption)

    _checks(at)
    at.radio(key=KEY).set_value(SERIES).run()                           # and back: the numbers a person typed are still there
    again = _queued_pack(at, recorder)
    assert again["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 4.0, "for_s": 2.0} and "fet_arrangement" not in again


def test_a_pack_kept_with_the_box_of_before_is_read_once(ui_dir, recorder):  # noqa: F811
    first = _start()
    kept = {k: v for k, v in dict(first.session_state["pack"]).items() if k != "fet_arrangement"}
    for ticked, value in ((True, SERIES), (False, None)):
        at = AppTest.from_file(str(APP), default_timeout=180)
        at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
        at.session_state["pack"] = {**kept, "back_to_back": ticked}
        at.session_state["selected_specs"] = list(first.session_state["selected_specs"])
        at.run()
        assert not at.exception, at.exception
        _checks(at)
        assert at.radio(key=KEY).value == value, ticked
        assert "back_to_back" not in at.session_state["pack"] and at.session_state["pack"]["fet_arrangement"] == ("series" if ticked else None)
        pack = _queued_pack(at, recorder)
        assert ("body_diode" in pack) is ticked and "fet_arrangement" not in pack


def test_the_choice_does_not_depend_on_the_shape_of_the_pack(ui_dir, recorder):  # noqa: F811
    at = _start()
    at.number_input(key="pack_ns").set_value(2).run()
    at.number_input(key="pack_np").set_value(2).run()
    assert not at.exception, at.exception
    _checks(at)                                                       # the requirement set of the session is for another shape: no run is queued here
    at.radio(key=KEY).set_value(PARALLEL).run()
    assert at.session_state["pack"]["fet_arrangement"] == "parallel" and [at.number_input(key=k).disabled for k in FIELDS] == [True] * 3
    assert "- Pack: 2S2P" in _box(at) and CHECK_OFF in _box(at)
    assert "2S2P, cell stage" in _texts(at.caption) and "charge and discharge paths in parallel (no body diode)" in _texts(at.caption)
    at.radio(key=KEY).set_value(SERIES).run()
    assert "- Pack: 2S2P" in _box(at) and CHECK_ON in _box(at) and "body diode limit 2.5 W at 1 V" in _texts(at.caption)
