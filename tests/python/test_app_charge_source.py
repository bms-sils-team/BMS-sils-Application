"""The source of a closed-loop run on the pages: a load or a charger on page ④, the note of page ⑤ for the MATLAB engine
(sample approved by the lead on 2026-11-24), headless with Streamlit AppTest. Closed-loop runs end in a recorder.

Expectations:

* the load tab asks what asks the pack for current. "Load" is the choice it starts with, and its fields are the ones
  it had: every scenario the tab made before is made as before;
* a square load can brake in the rest of its period: the returned current is typed as a part of the load current, at
  most all of it, and the scenario carries it as a charge current of the request;
* "Charger (CC-CV)" makes a charge scenario: the request is the current setting from the start of the charge, the
  scenario declares the charger with its voltage per series group and its optional cut-off, and with the checkbox the
  command ``charger_present`` is 1 from the start of the charge;
* page ⑤ says before a run is queued that the MATLAB engine refuses a scenario with a charger, and says nothing with
  the Python engine or without such a scenario.
"""

from __future__ import annotations

from bms_core.scenarios import regeneration_ratio
from test_app_live import ADD, _button, _page, _start, _texts, recorder, ui_dir  # noqa: F401

CHARGER = "Charger (CC-CV)"
MATLAB_REFUSES = "The MATLAB engine does not model the charger and refuses such a run"


def test_the_load_tab_starts_with_a_load_and_its_fields_are_the_ones_it_had(ui_dir, recorder):  # noqa: F811
    at = _start()
    source = at.radio(key="load_source")
    assert source.label == "What asks the pack for current?" and list(source.options) == ["Load", CHARGER]
    assert source.value == "Load"
    assert at.selectbox(key="load_shape").value == "constant" and at.radio(key="load_direction").value == "discharge"
    assert "load_regen" not in [c.key for c in at.checkbox]              # only a square load can brake
    _button(at, ADD).click().run()
    (spec,) = at.session_state["selected_specs"]
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 3600.0, "request": {"t": [0.0], "i_a": [-25.0]}}
    assert spec.generator["family"] == "LOAD" and spec.title == "constant discharge load of page ④, until Stop"


def test_a_square_load_brakes_with_a_part_of_its_current_and_never_more_than_all_of_it(ui_dir, recorder):  # noqa: F811
    at = _start()
    at.selectbox(key="load_shape").set_value("square").run()
    at.number_input(key="load_level").set_value(20.0).run()
    at.checkbox(key="load_until_stop").uncheck().run()
    at.number_input(key="load_duration").set_value(60.0).run()
    assert at.checkbox(key="load_regen").value is False and at.number_input(key="load_base").value == 0.0
    at.checkbox(key="load_regen").check().run()
    assert not at.exception, at.exception
    slider = at.slider(key="load_regen_pct")
    assert (slider.min, slider.max, slider.value) == (0, 100, 30)        # more than the load draws cannot be asked
    assert "load_base" not in [n.key for n in at.number_input]           # the rest of the period is the braking
    assert "+6 A" in _texts(at.metric) and "The slider ends at 100 %: a drive returns at most the current it drew." in _texts(at.caption)
    at.text_input(key="load_id").set_value("SCN-LOAD-REGEN-01").run()
    _button(at, ADD).click().run()
    assert not at.exception, at.exception
    (spec,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-REGEN-01"]
    assert spec.stimulus["request"]["i_a"][:4] == [-20.0, 6.0, -20.0, 6.0] and spec.stimulus["request"]["t"][:3] == [0.0, 10.0, 20.0]
    assert "charger" not in spec.stimulus and regeneration_ratio(spec.stimulus["request"]) == 0.3
    assert spec.title == "square discharge load of page ④, regenerating"
    # all of it is the most
    at.slider(key="load_regen_pct").set_value(100).run()
    at.text_input(key="load_id").set_value("SCN-LOAD-REGEN-02").run()
    _button(at, ADD).click().run()
    (full,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-LOAD-REGEN-02"]
    assert full.stimulus["request"]["i_a"][:2] == [-20.0, 20.0] and regeneration_ratio(full.stimulus["request"]) == 1.0
    # a load that charges has nothing to return, and neither has another shape
    at.radio(key="load_direction").set_value("charge").run()
    assert "load_regen" not in [c.key for c in at.checkbox] and at.number_input(key="load_base").value == 0.0
    at.radio(key="load_direction").set_value("discharge").run()
    at.selectbox(key="load_shape").set_value("step").run()
    assert "load_regen" not in [c.key for c in at.checkbox]


def test_a_charger_makes_a_charge_scenario_with_its_voltage_its_cut_off_and_the_command(ui_dir, recorder):  # noqa: F811
    at = _start()
    at.radio(key="load_source").set_value(CHARGER).run()
    assert not at.exception, at.exception
    assert "load_shape" not in [s.key for s in at.selectbox]             # the fields of a load are gone
    current, volts = at.number_input(key="charge_current"), at.number_input(key="charge_group_voltage")
    assert current.label == "Charge current [A]" and current.value == 9.7 and volts.value == 4.2      # 0.5 C of 3S4P, 19.4 Ah
    assert at.number_input(key="charge_start").value == 2.0 and at.number_input(key="charge_cutoff").value == 0.0
    assert at.checkbox(key="charge_tell").value is True and at.text_input(key="charge_id").value == "SCN-CHARGE-CC-CV-01"
    captions = _texts(at.caption)
    assert "0.5 C of the pack of page ① (19.4 Ah)" in captions and "**12.60 V** at the terminals of the 3S pack of page ①" in captions
    assert "0: it stays at its voltage until the run ends" in captions
    assert "The command `charger_present` is 1 from the start of the charge." in captions
    assert "until the pack reaches 12.60 V at its terminals" in captions and "found by the run, not typed" in captions
    assert "With the charge FET open the charger gives 0 A." in captions
    assert "The MATLAB engine does not model the charger yet" in _texts(at.warning)
    # the set of page ③ trips over-voltage at 4.2 V per group: a charger that holds 4.2 V sits on that level, and the page
    # warns that such a charge ends in a COV trip (decision of 2026-11-24: a warning, never a refusal)
    assert ("The charger's voltage (4.20 V per group) is at or above the COV level of the requirement set (4.20 V): a charge "
            "that reaches this voltage will end in a COV trip. Lower the voltage, or use a requirement set whose COV level "
            "is above it.") in _texts(at.warning)
    at.checkbox(key="charge_until_stop").uncheck().run()
    at.number_input(key="charge_duration").set_value(600.0).run()
    _button(at, ADD).click().run()
    assert not at.exception, at.exception
    (spec,) = at.session_state["selected_specs"]
    assert (spec.id, spec.tier, spec.generator["family"], spec.generator["variant"]) == ("SCN-CHARGE-CC-CV-01", "B", "CHARGE", "cc-cv")
    assert spec.stimulus == {"mode": "plant", "stop_time_s": 600.0, "request": {"t": [0.0, 2.0], "i_a": [0.0, 9.7]},
                             "commands": {"t": [0.0, 2.0], "values": {"charger_present": [0.0, 1.0]}},
                             "charger": {"group_voltage_v": 4.2}}
    # the charge starts after 2 s without a request: the requirements of a discharge apply to those 2 s (they are
    # judged up to the tick at which the request leaves their range), the ones of a charge to the whole run
    assert spec.expect == "no_trip" and {"REQ-COV-TRIP-01", "REQ-OCC-TRIP-01", "REQ-OCD-TRIP-01"} <= set(spec.verifies)
    assert "SCN-CHARGE-CC-CV-01 is selected: page ⑤ runs it for 600 s." in _texts(at.success)
    # another voltage, a cut-off, a later start, and a firmware that is not told
    at.number_input(key="charge_group_voltage").set_value(4.1).run()
    at.number_input(key="charge_cutoff").set_value(0.5).run()
    at.number_input(key="charge_start").set_value(0.0).run()
    at.number_input(key="charge_current").set_value(4.0).run()
    at.checkbox(key="charge_tell").uncheck().run()
    at.text_input(key="charge_id").set_value("scn-charge-quiet-02").run()
    assert "**12.30 V** at the terminals of the 3S pack of page ①" in _texts(at.caption)
    assert "COV level" not in _texts(at.warning)                        # 4.1 V lies below the level of the set
    _button(at, ADD).click().run()
    (quiet,) = [s for s in at.session_state["selected_specs"] if s.id == "SCN-CHARGE-QUIET-02"]
    assert quiet.stimulus == {"mode": "plant", "stop_time_s": 600.0, "request": {"t": [0.0], "i_a": [4.0]},
                              "charger": {"group_voltage_v": 4.1, "cutoff_a": 0.5}}
    # a charge from the first tick: a requirement of a discharge never applies, and the page names it
    assert "REQ-COV-TRIP-01" in quiet.verifies and "REQ-OCD-TRIP-01" not in quiet.verifies
    assert "REQ-OCD-TRIP-01 (requested current 4 A outside" in _texts(at.caption)
    # settings that give no charge say why and add nothing
    at.number_input(key="charge_start").set_value(600.0).run()
    assert "No scenario from these settings: the charge starts at 600 s, when the run of 600 s is over." in _texts(at.error)
    assert ADD not in [b.label for b in at.button]
    # the choice of a load brings its fields back, with what was typed there
    at.radio(key="load_source").set_value("Load").run()
    assert not at.exception and at.selectbox(key="load_shape").value == "constant"


def test_page_5_says_that_the_matlab_engine_refuses_a_charger_before_a_run_is_queued(ui_dir, recorder):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()                                       # a load: nothing to say
    _page(at, "⑤ Run")
    assert MATLAB_REFUSES not in _texts(at.warning)
    _page(at, "④ Scenarios")
    at.radio(key="load_source").set_value(CHARGER).run()
    _button(at, ADD).click().run()
    assert not at.exception, at.exception
    _page(at, "⑤ Run")
    assert at.radio(key="run_engine").value.startswith("MATLAB")
    warnings = _texts(at.warning)
    assert "SCN-CHARGE-CC-CV-01: the scenario declares a charger (CC-CV)." in warnings and MATLAB_REFUSES in warnings
    assert "SCN-LOAD-CONSTANT-01" not in warnings.split(MATLAB_REFUSES)[0]
    python = next(o for o in at.radio(key="run_engine").options if o.startswith("Python"))
    at.radio(key="run_engine").set_value(python).run()
    assert not at.exception and MATLAB_REFUSES not in _texts(at.warning)
