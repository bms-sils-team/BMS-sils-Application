"""The pages of the app after the simplification of 2026-11-29, headless with Streamlit AppTest.

The feedback on the presentation of 2026-11-24 was that the pages hold too much text and too many inputs at once. The
lead approved a sample on 2026-11-29 with one condition: only the look changes, every function stays. So:

* what a person sets most often stands open, the rest stands behind a fold whose title says in one line what is set;
* every input of before is on the page with the key it had, open or behind a fold, and gives the pack what it gave;
* a value changed inside a fold is in the title of the fold after the same step, and the fold keeps its key.
"""

from __future__ import annotations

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


def _start(page: str = "① Pack & cell") -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    return _page(at, page)


def _folds(at) -> list[str]:
    return [e.label for e in at.expander]


def _keys(at) -> set:
    widgets = [*at.number_input, *at.selectbox, *at.checkbox, *at.radio, *at.text_input, *at.multiselect]
    return {w.key for w in widgets if w.key}


# ----------------------------------------------------------------------------- page 1
#: the inputs page ① had before the simplification, by key, for a new pack of 3S4P with the heat model off
PACK_KEYS = {"pack_ns", "pack_np", "pack_temperature", "pack_stage", "pack_soc_base", "pack_soc_spread", "pack_soc_seed",
             "pack_soc_override_0", "pack_soc_override_1", "pack_soc_override_2",
             "pack_soc_value_0", "pack_soc_value_1", "pack_soc_value_2",
             "pack_initial_fets", "pack_startup_s",
             "pack_seed", "pack_capacity_spread", "pack_r0_spread", "pack_rc_spread", "pack_tau_spread",
             "pack_topology", "pack_spacing", "pack_thermal_on"}
#: the inputs of the fold "Body diodes and regeneration": among the keys of page ① until 2026-11-29, on page ⑤ since
#: (asked for by the lead: what a run is checked for is chosen where the run is started)
CHECK_KEYS = {"pack_fet_arrangement", "pack_body_diode_forward_voltage_v", "pack_body_diode_max_power_w",
              "pack_body_diode_for_s", "pack_regenerates", "pack_regeneration_bus_capacitance_uf",
              "pack_regeneration_max_fet_voltage_v"}
#: and the ones the heat model adds when it is on
HEAT_KEYS = {"pack_cooling", "pack_temperature_source", "pack_h_own", "pack_ambient_same", "pack_ambient_profile_on"}


def test_page_1_shows_the_pack_open_and_the_rest_behind_folds_that_say_what_is_set(ui_dir):
    at = _start()
    assert _folds(at) == [
        "**The cells this gives** :gray[capacity of each cell -0.50 to +0.35 %]",
        "**Layout of the cells** :gray[square, gap 2 mm]",
        "**Layout file of the pack repository** :gray[none]",
        "**State of charge of each group** :gray[G1 99 % · G2 93 % · G3 90 %]",
        "**FETs at the start** :gray[on from the first tick]",
        "**Cell model** :gray[LG M50T, stage S7]",          # the shipped stage (S5 until 2026-11-30)
    ]                       # ("Body diodes and regeneration" was the sixth until 2026-11-29: it is on page ⑤)
    assert [e.value for e in at.subheader] == ["Differences between the cells", "Cell layout and heat model"]
    assert "3S4P · LG M50T cell model, stage S7 · 4.86 Ah per cell" in _texts(at.caption)
    # only the look changed: every input of before is on the page, with its key and the value a new pack had
    assert PACK_KEYS <= _keys(at) and not (HEAT_KEYS & _keys(at)) and not (CHECK_KEYS & _keys(at))
    pack = at.session_state["pack"]
    assert (pack["ns"], pack["np"], pack["temperature_c"], pack["cell_stage"]) == (3, 4, 25.0, "S7")
    assert pack["initial_soc"] == [0.99, 0.93, 0.9] and pack["thermal"]["thermal_model"] == "none"


def test_a_value_changed_inside_a_fold_is_in_its_title_after_the_same_step(ui_dir):
    at = _start()
    at.number_input(key="pack_soc_value_0").set_value(88.0).run()
    assert not at.exception, at.exception
    assert "**State of charge of each group** :gray[G1 88 % · G2 93 % · G3 90 %]" in _folds(at)
    assert at.session_state["pack"]["initial_soc"] == [0.88, 0.93, 0.9]
    at.radio(key="pack_initial_fets").set_value("off").run()
    at.number_input(key="pack_startup_s").set_value(3.0).run()
    assert "**FETs at the start** :gray[off, connected by 3 s]" in _folds(at)
    at.number_input(key="pack_spacing").set_value(3.0).run()
    assert "**Layout of the cells** :gray[square, gap 3 mm]" in _folds(at)
    # the fold "Body diodes and regeneration" is on page ⑤ since 2026-11-29: the same step there
    at.sidebar.radio[0].set_value("⑤ Run").run()
    at.radio(key="pack_fet_arrangement").set_value(
        "In series, back to back: one path with both FETs (their body diodes are checked)").run()
    at.checkbox(key="pack_regenerates").check().run()
    assert not at.exception, at.exception
    assert "**Body diodes and regeneration** :gray[body diodes: limit 2.5 W · regeneration: limit 40 V]" in _folds(at)


def test_the_heat_model_box_opens_the_layout_the_gap_and_the_cooling_and_folds_the_rest(ui_dir):
    at = _start()
    at.checkbox(key="pack_thermal_on").check().run()
    assert not at.exception, at.exception
    assert PACK_KEYS | HEAT_KEYS <= _keys(at)
    folds = _folds(at)
    assert "**More of the heat model** :gray[h 8 W/(m²·K) · ambient 25 °C]" in folds
    assert not [f for f in folds if f.startswith("**Layout of the cells**")]       # the layout stands open with the model
    at.checkbox(key="pack_h_own").check().run()
    at.number_input(key="pack_h").set_value(20.0).run()
    at.checkbox(key="pack_ambient_profile_on").check().run()
    assert not at.exception, at.exception
    assert "**More of the heat model** :gray[h 20 W/(m²·K) · air temperature changes during the run]" in _folds(at)
    assert at.session_state["pack"]["thermal"]["h_w_per_m2k"] == 20.0


def test_a_problem_inside_the_fold_of_the_heat_model_shows_outside_it(ui_dir):
    at = _start()
    at.checkbox(key="pack_thermal_on").check().run()
    at.checkbox(key="pack_ambient_profile_on").check().run()
    at.text_input(key="pack_ambient_profile").set_value("no numbers").run()
    assert not at.exception, at.exception
    assert "Air temperature:" in _texts(at.error)


def test_the_stage_of_the_cell_model_stands_behind_its_fold_and_the_page_follows_it(ui_dir):
    at = _start()
    stage = at.selectbox(key="pack_stage")
    assert stage.value == "S7" and "S3" in stage.options          # a session starts with the shipped stage
    stage.set_value("S3").run()
    assert not at.exception, at.exception
    assert "**Cell model** :gray[LG M50T, stage S3]" in _folds(at)
    assert "3S4P · LG M50T cell model, stage S3 ·" in _texts(at.caption)
    assert at.session_state["pack"]["cell_stage"] == "S3"


# ----------------------------------------------------------------------------- page 4
P4 = "④ Scenarios"
ADD = "Add this run to the selection"
FIXED = "**Fixed scenarios and the instant requirement check**"
#: the inputs the form of a load had before the simplification, by key, for its first state (a constant load)
LOAD_KEYS = {"load_source", "load_direction", "load_shape", "load_level", "load_until_stop", "load_cap_min", "load_expect",
             "load_cmd_count", "load_id", "scenario_families"}


def _button(at, label: str):
    return next(b for b in at.button if b.label == label)


def test_page_4_is_the_form_of_a_load_with_the_fixed_scenarios_behind_a_fold(ui_dir):
    at = _start(P4)
    assert not at.tabs
    assert _folds(at) == ["**More** :gray[until Stop · no trip expected]", FIXED + " :gray[none selected]"]
    assert LOAD_KEYS <= _keys(at)
    assert "Runs to make (0)" in _texts(at.subheader)
    # (until 2026-11-29: "... the first 30 s of at most 3600 s (60 min)", with one curve; the whole run has a strip now)
    assert ("Checks 4 requirement(s) · no trip expected · above the first 30 s, below the whole run: at most 3600 s (60 min)"
            in _texts(at.caption))
    # what the page said about the run before is still said, behind the fold
    said = _texts(at.caption)
    assert "Verifies 4 requirement(s): REQ-CUV-TRIP-01, REQ-OCD-TRIP-01, REQ-OT-TRIP-01, REQ-UT-TRIP-01; expectation no_trip" in said
    assert "A closed-loop run of your own: choose the current that the load or the charger asks of the pack" in said


def test_the_title_of_the_fold_of_a_load_follows_what_is_set_in_it(ui_dir):
    at = _start(P4)
    at.selectbox(key="load_shape").set_value("square").run()
    assert "**More** :gray[0.05 Hz · 50 % of the period · until Stop · no trip expected]" in _folds(at)
    at.checkbox(key="load_until_stop").uncheck().run()
    at.selectbox(key="load_expect").set_value("OCD").run()
    assert not at.exception, at.exception
    assert "**More** :gray[0.05 Hz · 50 % of the period · a length of its own · OCD trip expected]" in _folds(at)
    assert at.number_input(key="load_duration").value == 60.0           # the length took the place of the longest time


def _time_axes(at) -> list:
    """The titles of the time axes of the curves of a page, in the order of the page."""
    import json

    out = []
    for chart in at.get("vega_lite_chart"):
        spec = json.loads(chart.proto.spec)
        encoding = spec.get("encoding") or (spec.get("layer") or [{}])[0].get("encoding") or {}
        out.append((encoding.get("x") or {}).get("title"))
    return out


def test_the_curve_of_page_4_also_shows_the_whole_run(ui_dir):
    """Asked for by the lead on 2026-11-29. The curve of a load showed its first 30 s, or its first three periods, and
    nothing of the length of the run: a longest time above 60 minutes changed nothing one could see, and the time axis
    read as the limit. Under the first curve a strip now shows the whole run, in minutes from ten minutes on. The
    longest time still goes up to 240 minutes."""
    at = _start(P4)
    assert _time_axes(at) == ["t [s]", "whole run: t [min]"]            # until Stop, at the longest 60 min
    longest = at.number_input(key="load_cap_min")
    assert (longest.value, longest.max) == (60.0, 240.0)
    longest.set_value(240.0).run()
    assert not at.exception, at.exception
    assert _time_axes(at) == ["t [s]", "whole run: t [min]"]
    assert "above the first 30 s, below the whole run: at most 14400 s (240 min)" in _texts(at.caption)
    # a run with a length of its own: the strip is in seconds below ten minutes ...
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(120.0).run()
    assert not at.exception, at.exception
    assert _time_axes(at) == ["t [s]", "whole run: t [s]"]
    assert "above the first 30 s, below the whole run: 120 s" in _texts(at.caption)
    # ... and there is none when the first curve shows the run whole
    at.number_input(key="load_duration").set_value(20.0).run()
    assert not at.exception, at.exception
    assert _time_axes(at) == ["t [s]"] and "· the first 20 s of 20 s" in _texts(at.caption)
    # a sine of three periods in the first curve, and the band of the whole hour under it
    at.selectbox(key="load_shape").set_value("sine").run()
    at.checkbox(key="load_until_stop").check().run()
    assert not at.exception, at.exception
    assert _time_axes(at) == ["t [s]", "whole run: t [min]"]
    assert "above the first 60 s, below the whole run: at most 14400 s (240 min)" in _texts(at.caption)


def test_a_run_of_the_form_is_listed_and_its_button_takes_it_out(ui_dir):
    at = _start(P4)
    _button(at, ADD).click().run()
    assert not at.exception, at.exception
    assert "Runs to make (1)" in _texts(at.subheader)
    assert "constant discharge load of page ④, until Stop · at the longest 3600 s (60 min)" in _texts(at.markdown)
    assert [s.id for s in at.session_state["selected_specs"]] == ["SCN-LOAD-CONSTANT-01"]
    at.button(key="scn_remove_SCN-LOAD-CONSTANT-01").click().run()
    assert not at.exception, at.exception
    assert at.session_state["selected_specs"] == [] and "Runs to make (0)" in _texts(at.subheader)


def test_an_example_file_is_listed_too_and_taking_it_out_unticks_it_in_the_fold(ui_dir):
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    _page(at, P4)
    assert FIXED + " :gray[1 example(s) selected]" in _folds(at)
    assert "Runs to make (1)" in _texts(at.subheader)
    at.button(key="scn_remove_SCN-COV-CL-301").click().run()
    assert not at.exception, at.exception
    assert at.session_state["selected_specs"] == []                     # and the table of the fold does not tick it again
    assert FIXED + " :gray[none selected]" in _folds(at) and "Runs to make (0)" in _texts(at.subheader)
    _page(at, "① Pack & cell")
    _page(at, P4)
    assert at.session_state["selected_specs"] == []


def test_the_generated_families_of_the_instant_check_stand_in_the_fold(ui_dir):
    at = _start(P4)
    at.multiselect(key="scenario_families").set_value(["THR"]).run()
    _button(at, "Generate from the requirement set").click().run()
    assert not at.exception, at.exception
    made = at.session_state["selected_specs"]
    assert made and all(s.tier == "A" for s in made)
    assert FIXED + f" :gray[{len(made)} generated for the instant check (Tier A) selected]" in _folds(at)
    assert "Runs to make (0)" in _texts(at.subheader)
    assert f"And {len(made)} scenario(s) of the instant requirement check (Tier A), from the fold below" in _texts(at.caption)


def test_settings_that_give_no_run_say_so_outside_the_fold(ui_dir):
    at = _start(P4)
    at.selectbox(key="load_expect").set_value("COV").run()              # a discharge: no over-voltage requirement applies
    assert not at.exception, at.exception
    assert "No trip requirement of this choice applies to this run, so it could not be judged" in _texts(at.error)
    assert not [b for b in at.button if b.label == ADD]


def test_a_generated_scenario_with_the_id_of_an_example_file_is_not_replaced_by_the_file(ui_dir):
    """The generator makes SCN-COV-TIM-INTERRUPT-01, and scenarios/examples holds a file of that id which verifies
    another requirement. The table of the example files took the id alone for "this file is in use", so the next run
    of page ④ after a generation put the file in the place of the generated scenario. A file is in use when the
    selected scenario of its id is that file."""
    from bms_core.scenarios import ScenarioSpec

    twin = "SCN-COV-TIM-INTERRUPT-01"
    file = ScenarioSpec.load(ROOT / "scenarios" / "examples" / f"{twin}.yaml")
    at = _start(P4)
    at.multiselect(key="scenario_families").set_value(["TIM"]).run()
    _button(at, "Generate from the requirement set").click().run()
    made = {s.id: s.to_dict() for s in at.session_state["selected_specs"]}
    assert twin in made and made[twin] != file.to_dict()
    at.run()                                        # the page runs once more, as it does after any input on it
    at.run()
    assert not at.exception, at.exception
    assert {s.id: s.to_dict() for s in at.session_state["selected_specs"]} == made
    assert FIXED + f" :gray[{len(made)} generated for the instant check (Tier A) selected]" in _folds(at)


# ----------------------------------------------------------------------------- page 5
P5 = "⑤ Run"
ENGINE_FOLD = "**Engine and speed**"
TIER_A_FOLD = "**Instant requirement check (Tier A)**"
PYTHON = "Python engine (no MATLAB)"
#: the inputs page ⑤ had above its jobs before the simplification, by key (the MATLAB engine, nothing selected)
RUN_KEYS = {"run_engine", "run_board_ma", "run_live", "run_speed"}


def _fold_of(at, title: str):
    return next(e for e in at.expander if e.label.startswith(title))


def test_page_5_is_the_closed_loop_with_the_engine_behind_a_fold(ui_dir):
    at = _start(P5)
    assert [e.label for e in at.expander if e.label.startswith("**")] == [
        "**Body diodes and regeneration** :gray[not checked]",       # on this page since 2026-11-29, above the engine
        ENGINE_FOLD + " :gray[MATLAB · as fast as this PC simulates · board current 0 mA]"]
    assert RUN_KEYS | CHECK_KEYS <= _keys(at)
    assert "**What the queue will run**" in _texts(at.markdown)
    start = _button(at, "Start")
    assert start.disabled                                       # nothing is selected
    assert not [h.value for h in at.subheader if h.value.startswith(("Tier A (", "Closed loop ("))]
    assert not [b for b in at.button if b.label == "Run Tier A selection"]     # no scenario of the instant check is selected
    # what the page said about the engine and the pack is still said, inside the fold
    said = _texts(_fold_of(at, ENGINE_FOLD).caption)
    assert "engine: " in said and "Closed-loop runs use the pack of page ①: 3S4P" in said and "Model of these runs: " in said


def test_the_title_of_the_fold_of_the_engine_follows_what_is_set_in_it(ui_dir):
    at = _start(P5)
    at.radio(key="run_engine").set_value(PYTHON).run()
    at.selectbox(key="run_speed").set_value("real time (1 s per second)").run()
    at.number_input(key="run_board_ma").set_value(35.0).run()
    assert not at.exception, at.exception
    assert ENGINE_FOLD + " :gray[Python engine · real time (1 s per second) · board current 35 mA]" in _folds(at)
    at.checkbox(key="run_live").uncheck().run()
    assert ENGINE_FOLD + " :gray[Python engine · in one piece, no live picture · board current 35 mA]" in _folds(at)


def test_what_stops_a_run_is_said_outside_the_fold_of_the_engine(ui_dir):
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    _page(at, P5)
    at.number_input(key="run_board_ma").set_value(35.0).run()   # the MATLAB engine, which refuses a board current
    assert not at.exception, at.exception
    refused = "A board current is typed. The MATLAB engine does not draw it and refuses such a run"
    assert refused in _texts(at.warning) and refused not in _texts(_fold_of(at, ENGINE_FOLD).warning)
    pinned = "SCN-COV-CL-301 pins its own pack, which page ① replaces in a queued run"
    assert pinned in _texts(at.warning) and pinned not in _texts(_fold_of(at, ENGINE_FOLD).warning)


def test_the_instant_check_has_its_fold_on_page_5_when_scenarios_of_it_are_selected(ui_dir):
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-TIM-INTERRUPT-01.yaml")]
    at.run()
    _page(at, P5)
    assert TIER_A_FOLD + " :gray[1 scenario(s) selected]" in _folds(at)
    assert [b.label for b in _fold_of(at, TIER_A_FOLD).button] == ["Run Tier A selection"]


# ----------------------------------------------------------------------------- pages 2 and 3
def test_pages_2_and_3_say_their_paragraphs_in_the_help_of_a_heading(ui_dir):
    """The paragraph under a heading of pages ② and ③ is the help of that heading (the mark next to it): the page
    shows the headings and the inputs, and the words are one click away."""
    at = AppTest.from_file(str(APP), default_timeout=180)              # a new session: team firmware, none attached
    at.run()
    _page(at, "② Firmware (DUT)")
    assert "The DUT is the protection policy layer" in at.header[0].help
    helps = {h.value: h.help for h in at.subheader}
    assert "its .c and .h files are copied, and the copy is built here" in helps["Team firmware"]
    assert "The DUT is the protection policy layer" not in _texts(at.caption)
    # what a person must find before a folder is attached stays in the open (tests/python/test_app_first_screen.py)
    assert "Attach its folder above; the page then fills the simulation slots" in _texts(at.caption)
    _page(at, "③ Requirements & thresholds")
    # since 2026-12-02 the sections of page ③ are parts behind folds, and a fold has no help of its own: the paragraph
    # of a part is the help of the first line inside it
    helps = {c.value: c.help for c in at.caption if c.help}
    assert "This is DUT data: the oracle never reads it." in helps["Thresholds and delays handed to the firmware"]
    assert "The file is read by code; no model is involved." in helps["The data flash export of the gauge IC"]
    responses = helps["What the pack does after a command from outside or at a condition of its own"]
    assert "CHK-PACK-RESPONSE judges each answer" in responses
    assert "The requirement set says when a protection trips" not in _texts(at.caption)
    # and why the safety profile is not in the list (tests/python/test_app_reqset_list.py)
    assert "are not listed: they run as the tier-2 pass of the safety flow" in _texts(at.caption)
