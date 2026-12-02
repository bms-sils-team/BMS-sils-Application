"""The response rules of the pack on page ③ (decision of the team lead, 2026-11-17), headless with Streamlit AppTest.

What a pack does after a command from outside or at a condition of its own is declared once for the pack, on the
page of the requirements: when this happens, these FETs are in this state within this time. bms_core judges with the
rules (tests/python/test_pack_responses.py); this file is about the page.

Expectations:

* a pack has no rule at first: the pack section of a queued closed-loop run and the conditions of a Tier A suite have
  no key for rules, so a run that is queued without a change is the run it was;
* the form adds a rule for a command or for a condition of the pack (signal, threshold, time), checked by the same
  code that judges with it; a rule that is not one is refused with the reason and adds nothing;
* a second rule with a name the pack already has is refused in the words of the page (since 2026-12-02, asked for by
  the lead: until then the page showed the sentence of the check, which names the place in the list);
* the rules are a part of page ③ behind a fold (since 2026-12-02); its head says how many rules the pack has, in the
  same step in which one is added, and what "Add rule" said is still on the page then;
* the rules go to the pack section of every queued closed-loop run and to the conditions of every Tier A suite, and
  page ⑤ says how many there are;
* a rule can be removed, and without rules the pack section is the first one again.

MATLAB is replaced by a recorder. The Tier A test needs the built example DLLs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from test_app_start_state import APP, _page, _queued_pack, _start, _texts, needs_builtin_dlls, recorder, ui_dir  # noqa: E402,F401

PAGE = "③ Requirements & thresholds"
SHUTDOWN = {"id": "shutdown-request", "when": {"command": "shutdown_request", "value": 1.0},
            "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 2.0}


def _button(at, label: str):
    return next(b for b in at.button if b.label == label)


def _part(at):
    """The part of page ③ that holds the rules: its fold, whose label is its head."""
    return next(e for e in at.expander if e.key == "fold_part_req_responses")


def test_a_pack_has_no_rule_at_first_and_its_runs_are_the_ones_they_were(ui_dir, recorder):
    at = _start()
    _page(at, PAGE)
    assert _part(at).label == "**Responses of the pack** :gray[no rule]" and _part(at).proto.expanded
    assert "What the pack does after a command from outside or at a condition of its own" in _texts(at.caption)
    assert "No rule: a run is judged up to its first command from outside" in _texts(at.caption)
    assert at.text_input(key="response_id").value == "shutdown-request" and at.radio(key="response_kind").value == "command"
    assert at.selectbox(key="response_command").value == "shutdown_request" and not at.selectbox(key="response_command").disabled
    assert at.selectbox(key="response_signal").disabled and at.number_input(key="response_for").disabled
    pack = _queued_pack(at, recorder)
    assert "responses" not in pack
    assert "response rule" not in _texts(at.caption)


def test_a_rule_for_a_command_goes_to_every_closed_loop_run(ui_dir, recorder):
    at = _start()
    _page(at, PAGE)
    _button(at, "Add rule").click().run()
    assert not at.exception, at.exception
    assert at.session_state["pack"]["responses"] == [SHUTDOWN]
    assert "Added: shutdown-request: when shutdown_request = 1, then charge FET off, discharge FET off within 2 s; the pack shuts down" \
        in _texts(at.success)
    assert "Rules of this pack (1)" in _texts(at.markdown)
    assert _part(at).label == "**Responses of the pack** :gray[1 rule]"         # the head counts it in the same step
    pack = _queued_pack(at, recorder)
    assert pack["responses"] == [SHUTDOWN]
    assert "1 response rule of page ③" in _texts(at.caption)                    # page ⑤ names the pack it uses

    # the same name again: refused in the words of the page, nothing is added
    _page(at, PAGE)
    assert "Added:" not in _texts(at.success)                                   # said in the step of the button only
    _button(at, "Add rule").click().run()
    said = _texts(at.error)
    assert "Rule not added: this pack has a rule named `shutdown-request` already (in the list below)." in said
    assert "Give the new rule another name, or remove that rule first." in said
    assert "responses[" not in said and "used twice" not in said                # not the sentence of the check
    assert at.session_state["pack"]["responses"] == [SHUTDOWN]
    assert _part(at).label == "**Responses of the pack** :gray[1 rule]"

    # removed: the pack section is the first one again
    _button(at, "Remove").click().run()
    assert at.session_state["pack"]["responses"] == []
    assert _part(at).label == "**Responses of the pack** :gray[no rule]"
    again = _queued_pack(at, recorder)
    assert "responses" not in again and again == {k: v for k, v in pack.items() if k != "responses"}


def test_a_rule_for_a_condition_of_the_pack_has_a_threshold_and_a_time(ui_dir, recorder):
    at = _start()
    _page(at, PAGE)
    at.radio(key="response_kind").set_value("condition").run()
    assert at.selectbox(key="response_command").disabled and not at.selectbox(key="response_signal").disabled
    at.text_input(key="response_id").set_value("low-voltage").run()
    at.number_input(key="response_threshold").set_value(2.4).run()
    at.number_input(key="response_for").set_value(10.0).run()
    at.number_input(key="response_within").set_value(1.0).run()
    _button(at, "Add rule").click().run()
    assert not at.exception, at.exception
    (rule,) = at.session_state["pack"]["responses"]
    assert rule == {"id": "low-voltage", "when": {"signal": "min_group_voltage_v", "operator": "<=", "threshold": 2.4, "for_s": 10.0},
                    "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 1.0}
    assert ("Added: low-voltage: when min_group_voltage_v <= 2.4 for 10 s, then charge FET off, discharge FET off within 1 s; "
            "the pack shuts down") in _texts(at.success)

    # a rule that turns one FET on is no shutdown: refused while the box is ticked, taken without it
    at.text_input(key="response_id").set_value("charger").run()
    at.radio(key="response_kind").set_value("command").run()
    at.selectbox(key="response_command").set_value("charger_present").run()
    at.selectbox(key="response_charge").set_value("on").run()
    at.selectbox(key="response_discharge").set_value("not part of the rule").run()
    _button(at, "Add rule").click().run()
    assert "shut_down is for a pack that opens both FETs" in _texts(at.error) and len(at.session_state["pack"]["responses"]) == 1
    at.checkbox(key="response_shut_down").uncheck().run()
    _button(at, "Add rule").click().run()
    assert [r["id"] for r in at.session_state["pack"]["responses"]] == ["low-voltage", "charger"]
    assert _part(at).label == "**Responses of the pack** :gray[2 rules]"
    assert at.session_state["pack"]["responses"][1]["then"] == {"charge_enable": "on"}
    assert [r["id"] for r in _queued_pack(at, recorder)["responses"]] == ["low-voltage", "charger"]

    # a name that is no name
    _page(at, PAGE)
    at.text_input(key="response_id").set_value("Charger Two").run()
    _button(at, "Add rule").click().run()
    assert "id must be a short name of lower-case letters, digits and hyphens" in _texts(at.error)
    _button(at, "Remove all rules").click().run()
    assert at.session_state["pack"]["responses"] == []


@needs_builtin_dlls
def test_a_tier_a_suite_of_the_app_declares_the_rules_of_page_3(ui_dir):
    at = AppTest.from_file(str(APP), default_timeout=300)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    _page(at, "④ Scenarios")
    at.multiselect[0].set_value(["THR"]).run()
    next(b for b in at.button if b.label.startswith("Generate")).click().run()
    n = len(at.session_state["selected_specs"])

    def suite() -> dict:
        _page(at, "⑤ Run")
        _button(at, "Run Tier A selection").click().run()
        assert not at.exception, at.exception
        return json.loads(Path(at.session_state["suite_results"][-1]["path"]).read_text(encoding="utf-8"))

    plain = suite()
    assert "responses" not in plain["run_conditions"] and plain["counts"] == {"PASS": n}
    _page(at, PAGE)
    _button(at, "Add rule").click().run()
    ruled = suite()
    assert ruled["run_conditions"]["responses"] == [SHUTDOWN]
    assert ruled["run_conditions"]["source"]["responses"] == "UI pack page"
    # the example is given no command and trips no condition of the rule: every verdict and every check is the one it was
    assert ruled["counts"] == plain["counts"]
    assert [[c["check_id"] for c in r["checks"]] for r in ruled["results"]] == [[c["check_id"] for c in r["checks"]] for r in plain["results"]]
