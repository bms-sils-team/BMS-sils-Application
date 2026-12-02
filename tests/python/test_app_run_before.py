"""Page ⑤ before a run: what the queue will run, and a way to take a scenario out of the selection (asked for by the
lead on 2026-11-24), headless with Streamlit AppTest.

A scenario of the load tab could only be replaced by adding one with the same id, and on 2026-11-24 two were queued
by mistake. Page ⑤ now lists, above the button that queues, what the closed-loop queue will run, from what the page
already knows, and every scenario of the list has a button that takes it out of the selection.

Expectations:

* the list names the pack (Ns x Np and the state of charge it starts with), the DUT and whether it is built, the
  engine, and every selected closed-loop scenario with its id and its length; a scenario that was made to run until
  Stop says so, with the longest it runs;
* the notes are facts of the page: more than one scenario is selected; a scenario runs until Stop (and what that
  means with Live off); the DUT is not built. One scenario of a fixed length on a DUT that can run gets no note;
* "Take out" takes that scenario out of the selection and nothing else, and the queue then runs what is left;
* a scenario of the examples can be taken out too, and page ④ shows it as not chosen afterwards;
* without a closed-loop scenario the list says that none is selected;
* the jobs that have ended can be cleared from the list of the jobs under the button (asked for by the lead on
  2026-12-02: their rows stayed until the app was closed, also after the page was loaded again). The selection is not
  touched, and the next run is then listed alone.

No test starts MATLAB: closed-loop runs end in a list (the recorder of tests/python/test_app_live.py).
"""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core.scenarios import ScenarioSpec  # noqa: E402
from test_app_live import ADD, QUEUE, ROOT, _add_load, _button, _page, _start, _texts, _wait, recorder, ui_dir  # noqa: E402,F401

TEAM = "team firmware (your C sources and headers)"
HEAD = "**What the queue will run**"
CLEAR = "Clear the "                                    # "Clear the n finished job(s) from this list"


def _list(at) -> str:
    """The list above the queue button and its notes, as text."""
    marks = [str(m.value) for m in at.markdown]
    assert HEAD in marks
    return "\n".join(marks[marks.index(HEAD):])


def _two_loads() -> AppTest:
    """Page ⑤ with two runs of the load tab: one until Stop (the default), one of 120 s."""
    at = _add_load(_start(), "SCN-LOAD-FIRST-01")
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(120.0).run()
    at = _add_load(at, "SCN-LOAD-SECOND-01")
    return _page(at, "⑤ Run")


def test_the_list_names_the_pack_the_dut_the_engine_and_every_scenario_with_its_length(ui_dir, recorder):
    at = _two_loads()
    said = _list(at)
    assert "- Pack: 3S4P, start state of charge 99 %, 93 %, 90 % (group 1 first)" in said
    assert "- DUT: native v2 example: an example of the repository (the run compiles its sources)" in said
    assert "- Engine: MATLAB (Simulink with Simscape Battery)" in said
    assert "- Scenarios (2), one run each, in this order:" in said
    assert "`SCN-LOAD-FIRST-01` · until Stop, at the longest 3600 s (60 min)" in said
    assert "`SCN-LOAD-SECOND-01` · 120 s" in said
    assert said.index("SCN-LOAD-FIRST-01") < said.index("SCN-LOAD-SECOND-01")
    # the notes: what is a fact on this page, and nothing about a cause that is not known
    assert "- 2 scenarios are selected: the button queues 2 runs, one after the other." in said
    assert ("- `SCN-LOAD-FIRST-01` has no end of its own: it runs until Stop is pressed on this page, or for 3600 s (60 min) "
            "at the longest.") in said
    # ("... not chosen on page ① ..." until 2026-11-29: the choice is under this box now)
    assert "- Body diode check: not chosen (nothing is checked)" in said               # the line of 2026-11-24: the seventh
    assert said.count("\n- ") == 7 and "5S4P" not in said and "MATLAB fails" not in said
    assert [b.key for b in at.button if b.label == "Take out"] == ["run_take_out_SCN-LOAD-FIRST-01",
                                                                  "run_take_out_SCN-LOAD-SECOND-01"]

    at.checkbox(key="run_live").uncheck().run()             # without Live there is no Stop: the note says what follows
    said = _list(at)
    assert ("- `SCN-LOAD-FIRST-01` was made to run until Stop, and Live is off, so there is no Stop for it: it runs its whole "
            "3600 s (60 min).") in said
    at.radio(key="run_engine").set_value("Python engine (no MATLAB)").run()
    assert "- Engine: Python engine (no MATLAB), firmware DLL built with " in _list(at)


def test_take_out_removes_that_scenario_and_the_queue_runs_what_is_left(ui_dir, recorder):
    at = _two_loads()
    at.button(key="run_take_out_SCN-LOAD-FIRST-01").click().run()
    assert not at.exception, at.exception
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-SECOND-01"]
    said = _list(at)
    assert "- Scenarios (1), one run each, in this order:" in said and "`SCN-LOAD-SECOND-01` · 120 s" in said
    assert "SCN-LOAD-FIRST-01" not in said and "Notes:" not in said        # one run of a fixed length: nothing to note
    # since 2026-11-29 the page is the closed loop: the headings of its two columns ("Tier A (...)", "Closed loop (1
    # scenarios)") are gone, and the box above is what says how many runs there are
    assert not [h.value for h in at.subheader if h.value.startswith(("Closed loop (", "Tier A ("))]
    at.checkbox(key="run_live").uncheck().run()             # one call of the engine, which the recorder ends at once
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1 and recorder[0].get("returned") is True)
    assert [c["spec"].id for c in recorder] == ["SCN-LOAD-SECOND-01"]
    assert recorder[0]["spec"].stimulus["stop_time_s"] == 120.0

    at.button(key="run_take_out_SCN-LOAD-SECOND-01").click().run()
    assert not at.exception, at.exception
    assert at.session_state["selected_specs"] == []
    assert "- Scenarios: none. No closed-loop scenario is selected (page ④)." in _list(at)
    assert _button(at, QUEUE).disabled and not [b for b in at.button if b.label == "Take out"]
    _page(at, "④ Scenarios")                                # the load tab adds it again, as before
    _button(at, ADD).click().run()
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-SECOND-01"]


def test_a_scenario_of_the_examples_is_listed_with_its_own_length_and_can_be_taken_out(ui_dir, recorder):
    example = ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.session_state["selected_specs"] = [example]
    at.run()
    _page(at, "⑤ Run")
    said = _list(at)
    assert f"`SCN-COV-CL-301` · {float(example.stimulus['stop_time_s']):g} s" in said and "until Stop" not in said
    at.button(key="run_take_out_SCN-COV-CL-301").click().run()
    assert not at.exception, at.exception
    assert at.session_state["selected_specs"] == []
    _page(at, "④ Scenarios")                                # the table of the examples follows the selection
    assert at.session_state["selected_specs"] == []         # so page ④ does not choose it again by itself
    _page(at, "⑤ Run")
    assert "- Scenarios: none. No closed-loop scenario is selected (page ④)." in _list(at)


def test_a_dut_that_is_not_built_is_named_as_such(ui_dir, recorder):
    at = _add_load(_start(), "SCN-LOAD-FIRST-01")
    _page(at, "② Firmware (DUT)")
    at.radio(key="dut_radio").set_value(TEAM).run()
    _page(at, "⑤ Run")
    said = _list(at)
    assert "- DUT: team firmware (none attached): not built" in said
    assert "- The DUT is not built: no team firmware is attached: attach and build it on page ②." in said
    assert _button(at, QUEUE).disabled
    assert not _texts(at.exception)


def _jobs(at):
    """The table of the jobs of page ⑤ (None when the page shows none)."""
    return next((d.value for d in at.dataframe if list(d.value.columns)[:2] == ["job", "status"]), None)


def _when_no_job_runs(at):
    """The page again, until no job of its list waits or runs. The runner is one for the whole process: a job that a
    test before this one left running holds the worker until that job ends."""
    def ended() -> bool:
        at.run()
        table = _jobs(at)
        return table is None or not set(table["status"]) & {"QUEUED", "RUNNING"}
    _wait(ended, 120.0)
    assert not at.exception, at.exception
    return at


def test_the_ended_jobs_can_be_cleared_from_the_list_and_the_next_run_is_listed_alone(ui_dir, recorder):
    at = _two_loads()
    at.button(key="run_take_out_SCN-LOAD-FIRST-01").click().run()
    at.checkbox(key="run_live").uncheck().run()             # one call of the engine, which the recorder ends at once
    _button(at, QUEUE).click().run()
    _wait(lambda: len(recorder) == 1 and recorder[0].get("returned") is True)
    at = _when_no_job_runs(at)
    assert list(_jobs(at)["job"])[-1].startswith("SCN-LOAD-SECOND-01@") and list(_jobs(at)["status"])[-1] == "DONE"
    clear = next(b for b in at.button if b.label.startswith(CLEAR))     # how many it names depends on the tests before this one
    assert clear.label.endswith(" from this list") and clear.key == "jobs_clear"
    clear.click().run()
    assert not at.exception, at.exception
    assert _jobs(at) is None and not [b for b in at.button if b.label.startswith(CLEAR)]
    assert "no closed-loop jobs in this list (the runs before are on page ⑥)" in _texts(at.caption)
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-SECOND-01"]      # the selection is not touched

    _button(at, QUEUE).click().run()                        # the next run is listed alone
    _wait(lambda: len(recorder) == 2 and recorder[1].get("returned") is True)
    at = _when_no_job_runs(at)
    assert [job.split("@")[0] for job in _jobs(at)["job"]] == ["SCN-LOAD-SECOND-01"]
    assert [b.label for b in at.button if b.label.startswith(CLEAR)] == ["Clear the 1 finished job from this list"]
