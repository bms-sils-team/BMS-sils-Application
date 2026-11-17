"""Responses of the pack that a run declares (decision of the team lead, 2026-11-17: the rules are declared once for
the pack, on page 3 of the app, and they must hold for gauge ICs whose shutdown has other thresholds and times).

The requirement set says when a protection trips. What the pack does after a command from outside (a shutdown
request, a charger) or at a condition of its own (below a voltage for a time) is no row of it, so a run was judged up
to its first command and recorded after it. A run can now declare response rules: when this happens, these enables
are in this state within this time (bms_core/oracle/responses.py).

Expectations:

* a rule is checked when it is declared, and written in one form; YAML's unquoted on / off are read as the states;
* a command trigger is the tick in which the command takes the value of the rule, a condition trigger the tick in
  which a DUT input has been beyond its threshold for its time, as a trip qualifies;
* "off": from the answer of the DUT, at the latest from the deadline tick, the enable is expected off; "on": the rule
  that held it off ends, and an enable that is still off is not compared before the DUT turned it on, at most until
  the deadline;
* CHK-PACK-RESPONSE follows the trace, one per trigger: PASS in time, FAIL RESPONSE_LATE, INCONCLUSIVE
  RESPONSE_PENDING when the log ends first;
* from the answer of a rule that shuts the pack down, trip flags, status and mask are not compared, and the checks of
  the single requirements see the log before it;
* a command whose value a rule names does not end the judged part of a run; a command with a value no rule names
  does, as every command did before;
* a run that declares no rule is judged and recorded exactly as before.

The oracle tests use the hand-made logs and the two short rules of test_start_state.py (tick 0.1 s). The tests with
the shipped example need its DLL, the one with the gauge + host example MSVC. No MATLAB is needed.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import numpy as np
import pytest
import yaml

from bms_core import dut_build as db
from bms_core.cli import main
from bms_core.evidence.suite import evaluate_scenario
from bms_core.harness_a import DutConfig, DutDll
from bms_core.harness_a import run_sequence as run_sequence_here
from bms_core.harness_a.dll_runner import (COMMAND_COLUMNS, COMMAND_DEFAULT_OF, DEFAULT_DLL_V2, command_array, command_onset,
                                           given_commands)
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, evaluate_trip_requirement
from bms_core.oracle.applicability import responses_of, tier_a_conditions, tier_b_conditions
from bms_core.oracle.physical import evaluate_physical_cutoff
from bms_core.oracle.reference_model import compare_trace, reference_trace
from bms_core.oracle.responses import response_plan, response_rules, trigger_text, uncovered_commands
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec, Segment
from bms_core.tier_b import judge_tier_b_full, run_commands, run_tier_b, scenario_to_job
from test_start_state import CL_SCENARIO, OLD_CONDITION_KEYS, RULES, TS, _cuv_log, _log, _plant, _recovered_cov

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
EXAMPLE = ROOT / "dut" / "examples" / "gauge_host_smbus"
EXAMPLE_RULES = ROOT / "dut" / "responses" / "gauge_host_smbus_example.yaml"
EXAMPLE_SOURCES = ("firmware/gauge_drv.c", "firmware/host_app.c", "sim/sim_board.c", "sim/sim_command.c", "sim/sim_entry.c",
                   "sim/sim_report.c", "sim/sim_telemetry.c", "sim/virtual_gauge.c")
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
needs_msvc = pytest.mark.skipif(db.find_vcvars()[0] is None, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

DEFAULTS = {"shutdown_request": 0.0, "charger_present": 0.0, "button": 0.0, "charge_request": 1.0}
SHUT = {"id": "shutdown-request", "when": {"command": "shutdown_request", "value": 1},
        "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 0.5}
WAKE = {"id": "charger", "when": {"command": "charger_present", "value": 1},
        "then": {"charge_enable": "on", "discharge_enable": "on"}, "within_s": 1.0}
LOW_VOLTAGE = {"id": "low-voltage", "when": {"signal": "min_group_voltage_v", "operator": "<=", "threshold": 2.6, "for_s": 0.3},
               "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 0.2}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _from(n: int, tick: int, value: float = 1.0, before: float = 0.0) -> np.ndarray:
    """A command that has ``before`` up to ``tick`` and ``value`` from it on."""
    return np.where(np.arange(n) >= tick, value, before).astype(float)


def _off_from(log, tick: int, *, back_on: int | None = None):
    """The log of a DUT that turns both enables off at ``tick`` (and on again at ``back_on``)."""
    for name in ("charge_enable", "discharge_enable"):
        getattr(log, name)[tick: back_on] = 0
    return log


def _judge(log, rules, given, *, startup=None):
    plan = response_plan(log, response_rules(rules), given=given, defaults=DEFAULTS)
    ref = reference_trace(RULES, log)
    kw = {} if startup is None else {"startup": startup}
    return plan, compare_trace(ref, log, req_ids=["REQ-A"], responses=plan, **kw)


def _ids(checks) -> list[tuple]:
    return [(c.check_id, c.verdict, c.reason_code) for c in checks]


# ----------------------------------------------------------------------------- the form of a rule
def test_a_rule_is_checked_and_written_in_one_form():
    assert response_rules(None) == [] and response_rules([]) == []
    (rule,) = response_rules([{"id": "shutdown-request", "when": {"command": "shutdown_request"},
                               "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 2}])
    assert rule == {"id": "shutdown-request", "when": {"command": "shutdown_request", "value": 1.0},
                    "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 2.0}
    (rule,) = response_rules([{"id": "low", "when": {"signal": "min_group_voltage_v", "operator": "<=", "threshold": 2.3},
                               "then": {"discharge_enable": "off", "shut_down": False}, "within_s": 0}])
    assert rule == {"id": "low", "when": {"signal": "min_group_voltage_v", "operator": "<=", "threshold": 2.3, "for_s": 0.0},
                    "then": {"discharge_enable": "off"}, "within_s": 0.0}
    assert trigger_text(rule) == "min_group_voltage_v <= 2.3 for 0 s" and trigger_text(response_rules([SHUT])[0]) == "shutdown_request = 1"
    assert json.loads(json.dumps(response_rules([SHUT, WAKE, LOW_VOLTAGE]))) == response_rules([SHUT, WAKE, LOW_VOLTAGE])
    assert response_rules(response_rules([SHUT, WAKE, LOW_VOLTAGE])) == response_rules([SHUT, WAKE, LOW_VOLTAGE])


def test_yaml_reads_an_unquoted_on_or_off_as_a_state():
    """YAML 1.1 reads on / off / yes / no without quotes as true / false; in a rule and in the start condition they mean
    the state."""
    text = ("- id: charger\n  when: {command: charger_present, value: on}\n"
            "  then: {charge_enable: on, discharge_enable: off}\n  within_s: 5\n")
    raw = yaml.safe_load(text)
    assert raw[0]["then"] == {"charge_enable": True, "discharge_enable": False}          # what YAML made of it
    (rule,) = response_rules(raw)
    assert rule["then"] == {"charge_enable": "on", "discharge_enable": "off"} and rule["when"]["value"] == 1.0
    pack = yaml.safe_load("initial_fets: off\nstartup_s: 3\n")
    assert pack == {"initial_fets": False, "startup_s": 3}
    cond = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5, **pack}, {"mode": "synthetic"})
    assert (cond.initial_fets, cond.startup_s) == ("off", 3.0)


@pytest.mark.parametrize("rule, why", [
    ("shutdown", "must be a map with id, when, then and within_s"),
    ({**SHUT, "id": "Shutdown Request"}, "id must be a short name of lower-case letters, digits and hyphens"),
    ({**SHUT, "after": 1}, "unknown key 'after'"),
    ({**SHUT, "when": {}}, "when needs either a command"),
    ({**SHUT, "when": {"command": "shutdown_request", "signal": "pack_current_a"}}, "when needs either a command"),
    ({**SHUT, "when": {"command": "shutdown"}}, "'shutdown' is no command (the commands are"),
    ({**SHUT, "when": {"command": "shutdown_request", "value": "yes"}}, "when.value must be a number"),
    ({**SHUT, "when": {"command": "shutdown_request", "at": 3}}, "unknown key 'at'"),
    ({**LOW_VOLTAGE, "when": {"signal": "soc", "operator": "<=", "threshold": 1}}, "'soc' is no DUT input"),
    ({**LOW_VOLTAGE, "when": {"signal": "pack_current_a", "operator": "<", "threshold": 1}}, "operator must be '>=' or '<='"),
    ({**LOW_VOLTAGE, "when": {"signal": "pack_current_a", "operator": "<=", "threshold": "low"}}, "threshold must be a number"),
    ({**LOW_VOLTAGE, "when": {"signal": "pack_current_a", "operator": "<=", "threshold": 1, "for_s": -1}}, "for_s must be a number of seconds >= 0"),
    ({**SHUT, "then": {}}, "names no enable"),
    ({**SHUT, "then": {"charge_enable": "open"}}, "then.charge_enable must be 'on' or 'off'"),
    ({**SHUT, "then": {"charge_enable": "off", "fan": "on"}}, "unknown key 'fan'"),
    ({**SHUT, "then": {"charge_enable": "off", "shut_down": True}}, "shut_down is for a pack that opens both FETs"),
    ({**SHUT, "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": "yes"}}, "shut_down must be true or false"),
    ({**SHUT, "within_s": -1}, "within_s must be a number of seconds >= 0"),
    ({k: v for k, v in SHUT.items() if k != "within_s"}, "within_s must be a number of seconds >= 0"),
])
def test_a_rule_that_is_not_one_is_refused_with_its_name(rule, why):
    with pytest.raises(ValueError) as e:
        response_rules([rule], commands=db.COMMAND_NAMES)
    assert why in str(e.value) and str(e.value).startswith("responses[0]")


def test_a_list_of_rules_has_names_of_its_own():
    with pytest.raises(ValueError, match="'shutdown-request' is used twice"):
        response_rules([SHUT, SHUT])
    with pytest.raises(ValueError, match="must be a list of rules"):
        response_rules({"id": "x"})
    with pytest.raises(ValueError, match="at most 32"):
        response_rules([{**SHUT, "id": f"rule-{k}"} for k in range(33)])


# ----------------------------------------------------------------------------- "off": the system asks the pack to shut down
def test_a_pack_that_answers_a_shutdown_request_in_time_passes():
    log = _off_from(_log(30), 12)
    plan, checks = _judge(log, [SHUT], {"shutdown_request": _from(30, 10)})
    (event,) = plan["events"]
    assert (event["tick"], event["deadline_tick"], plan["shutdown_tick"]) == (10, 15, 12)
    assert {n: a["tick"] for n, a in event["answers"].items()} == {"charge_enable": 12, "discharge_enable": 12}
    assert [int(plan["held_off"][n].sum()) for n in ("charge_enable", "discharge_enable")] == [18, 18]      # ticks 12..29
    assert not plan["held_off"]["charge_enable"][11] and not plan["excused_off"]["charge_enable"].any()
    trace, answer = checks
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    assert trace.measured["declared_responses"] == {"triggers": 1, "shutdown_tick": 12,
                                                    "held_off_ticks": {"charge_enable": 18, "discharge_enable": 18}}
    assert "the pack is shut down from tick 12" in trace.reason
    assert answer.req_id == "REQ-A"
    assert answer.expected == {"rule": "shutdown-request", "when": "shutdown_request = 1", "trigger_tick": 10, "deadline_tick": 15,
                               "within_s": 0.5, "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}}
    assert answer.measured == {name: {"state": "answered", "want": "off", "tick": 12, "time_s": 1.2}
                               for name in ("charge_enable", "discharge_enable")}
    assert answer.reason == ("rule shutdown-request: shutdown_request = 1 at tick 10 (1 s), answer due within 0.5 s (tick 15): "
                             "charge_enable off from tick 12 (1.2 s); discharge_enable off from tick 12 (1.2 s)")
    # the same log without the rule: the FETs are off although no protection tripped
    (plain,) = compare_trace(reference_trace(RULES, log), log, req_ids=["REQ-A"])
    assert plain.verdict == FAIL and plain.reason == "36 mismatching samples on 30 defined ticks"
    assert "declared_responses" not in plain.measured


@pytest.mark.parametrize("off_at, verdict, code, mismatches, shutdown", [
    (10, PASS, "OK", 0, 10),                  # in the tick of the request
    (15, PASS, "OK", 0, 15),                  # on the deadline tick: in time
    (16, FAIL, "RESPONSE_LATE", 1, 15),       # one tick late: tick 15 is a mismatch
    (None, FAIL, "RESPONSE_LATE", 15, 15),    # never: ticks 15..29
])
def test_the_deadline_of_an_answer_is_judged_to_the_tick(off_at, verdict, code, mismatches, shutdown):
    log = _log(30) if off_at is None else _off_from(_log(30), off_at)
    plan, (trace, answer) = _judge(log, [SHUT], {"shutdown_request": _from(30, 10)})
    assert (answer.check_id, answer.verdict, answer.reason_code) == ("CHK-PACK-RESPONSE", verdict, code)
    assert trace.measured["charge_enable"] == trace.measured["discharge_enable"] == mismatches
    assert plan["shutdown_tick"] == shutdown
    if verdict == FAIL:
        state = answer.measured["charge_enable"]
        assert (state["state"], state["tick"], state["first_tick_after_the_deadline"]) == ("late", None, off_at)
        assert ("never in this log" if off_at is None else f"first at tick {off_at}") in answer.reason


def test_a_log_that_ends_before_the_deadline_leaves_the_answer_open():
    log = _log(14)                                                  # ticks 0..13, the deadline is tick 15
    plan, checks = _judge(log, [SHUT], {"shutdown_request": _from(14, 10)})
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-PACK-RESPONSE", INCONCLUSIVE, "RESPONSE_PENDING")]
    assert plan["shutdown_tick"] is None and not plan["held_off"]["charge_enable"].any()
    assert checks[1].measured["charge_enable"]["state"] == "pending" and "before the log ends" in checks[1].reason


def test_a_pack_that_connects_again_without_a_rule_is_a_mismatch():
    log = _off_from(_log(30), 12, back_on=20)                       # off on ticks 12..19, on again from tick 20
    _, (trace, answer) = _judge(log, [SHUT], {"shutdown_request": _from(30, 10)})
    assert answer.verdict == PASS                                   # it did answer in time
    assert (trace.verdict, trace.measured["charge_enable"], trace.measured["discharge_enable"]) == (FAIL, 10, 10)


def test_a_command_the_dut_was_not_given_triggers_nothing():
    log = _log(30)
    for given in (None, {}, {"button": _from(30, 10)}):
        plan = response_plan(log, response_rules([SHUT]), given=given, defaults=DEFAULTS)
        assert plan["events"] == [] and plan["shutdown_tick"] is None
        assert _ids(compare_trace(reference_trace(RULES, log), log, req_ids=["REQ-A"], responses=plan)) == \
            [("CHK-TRACE-REFMODEL", PASS, "OK")]
    assert response_plan(log, [], given={"shutdown_request": _from(30, 10)}, defaults=DEFAULTS) is None


def test_a_command_triggers_when_it_takes_the_value_not_while_it_keeps_it():
    rules = response_rules([{**WAKE, "when": {"command": "charge_request", "value": 1}}])
    n = 40
    # the default of charge_request is 1: a run that leaves it there takes the value nowhere
    assert response_plan(_log(n), rules, given={"charge_request": np.ones(n)}, defaults=DEFAULTS)["events"] == []
    series = np.ones(n)
    series[5:12] = 0                                                # 1 -> 0 at tick 5, back to 1 at tick 12
    series[20:22] = 0                                               # and once more: back to 1 at tick 22
    events = response_plan(_log(n), rules, given={"charge_request": series}, defaults=DEFAULTS)["events"]
    assert [e["tick"] for e in events] == [12, 22]
    # a command whose default is another value takes the value of the rule in the first tick
    first = response_plan(_log(n), response_rules([SHUT]), given={"shutdown_request": np.ones(n)}, defaults=DEFAULTS)
    assert [e["tick"] for e in first["events"]] == [0]


# ----------------------------------------------------------------------------- "on": a charger wakes the pack
def test_a_rule_that_turns_the_enables_on_ends_the_hold_and_waits_for_the_answer():
    n = 40
    log = _off_from(_log(n), 12, back_on=24)                        # shut down at tick 12, connected again at tick 24
    given = {"shutdown_request": _from(n, 10), "charger_present": _from(n, 20)}
    plan, checks = _judge(log, [SHUT, WAKE], given)
    assert [(e["rule"]["id"], e["tick"], e["deadline_tick"]) for e in plan["events"]] == [("shutdown-request", 10, 15), ("charger", 20, 30)]
    held, due = plan["held_off"]["charge_enable"], plan["excused_off"]["charge_enable"]
    assert list(np.flatnonzero(held)) == list(range(12, 20)) and list(np.flatnonzero(due)) == [20, 21, 22, 23]
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    assert checks[2].measured["charge_enable"] == {"state": "answered", "want": "on", "tick": 24, "time_s": 2.4}
    assert checks[2].expected["rule"] == "charger" and "charge_enable on from tick 24 (2.4 s)" in checks[2].reason


def test_a_pack_that_wakes_too_late_fails():
    n = 40
    log = _off_from(_log(n), 12, back_on=31)                        # the deadline of the wake rule is tick 30
    _, checks = _judge(log, [SHUT, WAKE], {"shutdown_request": _from(n, 10), "charger_present": _from(n, 20)})
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", FAIL, "TRACE_MISMATCH"), ("CHK-PACK-RESPONSE", PASS, "OK"),
                            ("CHK-PACK-RESPONSE", FAIL, "RESPONSE_LATE")]
    assert checks[0].measured["charge_enable"] == 1 and checks[0].measured["discharge_enable"] == 1       # tick 30
    assert checks[2].measured["charge_enable"]["first_tick_after_the_deadline"] == 31


def test_an_enable_to_turn_on_that_a_protection_holds_off_owes_nothing():
    """Over-voltage from tick 26: tripped from tick 28, so the charge enable stays off at the deadline of the wake rule."""
    n = 40
    vmax = [3.7] * 26 + [4.3] * 14
    log = _log(n, vmax=vmax)
    assert int(np.argmax(log.tripped["COV"])) == 28
    log.charge_enable[12:] = 0                                      # off at the shutdown, and then held off by the trip
    log.discharge_enable[12:24] = 0
    log.tripped["COV"][:] = 0                                       # the pack was shut down: it reports no trip ...
    log.fault_mask[:] = 0
    plan, checks = _judge(log, [SHUT, WAKE], {"shutdown_request": _from(n, 10), "charger_present": _from(n, 20)})
    wake = checks[2]
    assert wake.verdict == PASS and wake.measured["charge_enable"]["state"] == "held_off"
    assert wake.measured["discharge_enable"] == {"state": "answered", "want": "on", "tick": 24, "time_s": 2.4}
    assert "charge_enable held off at the deadline by a protection" in wake.reason
    assert checks[0].measured["tripped_COV"] == 0                   # ... and its trip flags are not compared after tick 12


# ----------------------------------------------------------------------------- a condition of the pack
def test_a_condition_triggers_when_it_has_held_for_its_time():
    """2.55 V from tick 8: at or below 2.6 V on ticks 8, 9 and 10, so the 0.3 s are complete in tick 10. The
    under-voltage rule of the trace (2.5 V) does not trip."""
    n = 30
    vmin = [3.7] * 8 + [2.55] * 22
    log = _off_from(_log(n, vmin=vmin), 11)
    assert not log.tripped["CUV"].any()
    plan, checks = _judge(log, [LOW_VOLTAGE], None)
    (event,) = plan["events"]
    assert (event["tick"], event["deadline_tick"], plan["shutdown_tick"]) == (10, 12, 11)
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    assert checks[1].expected["when"] == "min_group_voltage_v <= 2.6 for 0.3 s"
    # too late by one tick
    late = _off_from(_log(n, vmin=vmin), 13)
    assert _ids(_judge(late, [LOW_VOLTAGE], None)[1])[1] == ("CHK-PACK-RESPONSE", FAIL, "RESPONSE_LATE")


def test_a_condition_triggers_again_after_a_break_and_at_once_without_a_time():
    n = 40
    vmin = np.full(n, 3.7)
    vmin[8:15] = 2.55                                               # ticks 8..14: complete in tick 10
    vmin[20:] = 2.55                                                # ticks 20..: complete in tick 22
    vmin[30] = 3.7                                                  # a break of one tick: complete again in tick 33
    log = _log(n, vmin=vmin)
    rules = response_rules([{**LOW_VOLTAGE, "then": {"discharge_enable": "off"}}])
    assert [e["tick"] for e in response_plan(log, rules)["events"]] == [10, 22, 33]
    at_once = response_rules([{**LOW_VOLTAGE, "when": {**LOW_VOLTAGE["when"], "for_s": 0}, "then": {"discharge_enable": "off"}}])
    assert [e["tick"] for e in response_plan(log, at_once)["events"]] == [8, 20, 31]
    above = response_rules([{"id": "hot", "when": {"signal": "temperature_c", "operator": ">=", "threshold": 25.0, "for_s": 0.5},
                             "then": {"charge_enable": "off"}, "within_s": 1}])
    assert [e["tick"] for e in response_plan(log, above)["events"]] == [4]           # 25 degC from the first tick: tick 4


# ----------------------------------------------------------------------------- a pack that is shut down
def test_a_pack_that_is_shut_down_is_not_asked_for_its_trip_flags():
    """Over-voltage from tick 14 would trip at tick 16; the pack shut down at tick 12 and reports nothing."""
    n = 30
    vmax = [3.7] * 14 + [4.3] * 16
    log = _off_from(_log(n, vmax=vmax), 12)
    log.tripped["COV"][:] = 0
    log.fault_mask[:] = 0
    given = {"shutdown_request": _from(n, 10)}
    _, checks = _judge(log, [SHUT], given)
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    # the same answer of a pack that stays awake (no shut_down): the trip it did not report counts
    awake = {**SHUT, "then": {"charge_enable": "off", "discharge_enable": "off"}}
    plan, checks = _judge(log, [awake], given)
    assert plan["shutdown_tick"] is None
    assert checks[0].verdict == FAIL and checks[0].measured["tripped_COV"] == 14 and checks[0].measured["fault_mask_channel_bits"] == 14
    assert checks[0].measured["first_mismatch_COV"] == {"tick": 16, "expected": 1, "logged": 0}
    assert checks[1].verdict == PASS


def test_a_shutdown_before_the_connection_of_a_pack_that_starts_off_owes_no_connection():
    log = _log(30)
    log.charge_enable[:] = 0
    log.discharge_enable[:] = 0
    _, checks = _judge(log, [SHUT], {"shutdown_request": _from(30, 5)}, startup={"startup_s": 1.0})
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-STARTUP-CONNECT", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    connect = checks[1].measured["charge_enable"]
    assert (connect["state"], connect["held_off_by"]) == ("held_off", ["a declared response"])
    assert checks[2].measured["charge_enable"]["tick"] == 5         # it was off already in the tick of the request


# ----------------------------------------------------------------------------- commands nothing describes
def test_a_command_with_a_value_no_rule_names_ends_the_judged_part():
    n = 30
    log = {"cmd_charge_request": np.ones(n), "cmd_shutdown_request": _from(n, 10), "cmd_button": _from(n, 20)}
    given = given_commands(log)
    assert list(given) == ["charge_request", "shutdown_request", "button"]
    # without rules: the first command that leaves its default, as command_onset finds it
    assert uncovered_commands(given, COMMAND_DEFAULT_OF, []) == command_onset(log) == (10, ["shutdown_request", "button"])
    # a rule names the request: the button is the first command nothing describes
    assert uncovered_commands(given, COMMAND_DEFAULT_OF, response_rules([SHUT])) == (20, ["button"])
    both = response_rules([SHUT, {"id": "button", "when": {"command": "button"}, "then": {"charge_enable": "off"}, "within_s": 1}])
    assert uncovered_commands(given, COMMAND_DEFAULT_OF, both) is None
    # the request is taken back at tick 15: no rule names the value 0
    back = {**given, "shutdown_request": np.where((np.arange(n) >= 10) & (np.arange(n) < 15), 1.0, 0.0)}
    assert uncovered_commands(back, COMMAND_DEFAULT_OF, both) == (15, ["shutdown_request"])
    assert uncovered_commands(None, COMMAND_DEFAULT_OF, both) is None and given_commands({"t": np.arange(n)}) is None


# ----------------------------------------------------------------------------- the checks of a trip and of the plant
def test_an_enable_a_rule_holds_off_is_expected_off_while_tripped(rs):
    """Under-voltage of the shipped set trips at tick 59 and keeps the charge enable as it is. A rule turned the charge
    enable off at tick 45, after the button of the pack was pressed at tick 40."""
    req = oracle_view(rs.by_id("REQ-CUV-TRIP-01"))
    log = _cuv_log()
    log.charge_enable[:] = 1
    log.charge_enable[45:] = 0
    plain = {c.check_id: c for c in evaluate_trip_requirement(req, log, tier="A")}
    assert (plain["CHK-FET-CHARGE_ENABLE-DURING"].verdict, plain["CHK-FET-CHARGE_ENABLE-DURING"].reason_code) == (FAIL, "FET_MISMATCH")
    sleep = response_rules([{"id": "sleep", "when": {"command": "button"}, "then": {"charge_enable": "off"}, "within_s": 1.0}])
    plan = response_plan(log, sleep, given={"button": _from(len(log.t), 40)}, defaults=DEFAULTS)
    held = {c.check_id: c for c in evaluate_trip_requirement(req, log, tier="A", responses=plan)}
    assert held["CHK-FET-CHARGE_ENABLE-DURING"].verdict == PASS
    assert held["CHK-FET-CHARGE_ENABLE-DURING"].measured == {"charge_enable": [0],
                                                             "declared_responses": {"held_off_ticks": 61, "answer_due_ticks": 0}}
    assert held["CHK-TRIP-LATENCY"].to_dict() == plain["CHK-TRIP-LATENCY"].to_dict()
    # a head of the log takes the head of the plan
    head = {c.check_id: c for c in evaluate_trip_requirement(req, log.head(100), tier="A", responses=plan)}
    assert head["CHK-FET-CHARGE_ENABLE-DURING"].measured["declared_responses"]["held_off_ticks"] == 41


def test_a_recovery_while_a_rule_holds_the_fet_off_owes_no_current(rs):
    cov, act = oracle_view(rs.by_id("REQ-COV-TRIP-01")), oracle_view(rs.by_id("REQ-ACT-DELAY-01"))
    log = _recovered_cov(charge_from=0)                             # tripped on ticks 20..39
    log.charge_enable[30:] = 0                                      # a rule holds the charge FET off from tick 30
    plant = _plant(100, current_from_s=99.0)                        # a charge is requested and never flows again
    plain = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant)}
    assert (plain["CHK-PHYS-RESUME"].verdict, plain["CHK-PHYS-RESUME"].reason_code) == (FAIL, "CURRENT_NOT_RESUMED")
    sleep = response_rules([{"id": "sleep", "when": {"command": "button"}, "then": {"charge_enable": "off"}, "within_s": 1.0}])
    plan = response_plan(log, sleep, given={"button": _from(100, 30)}, defaults=DEFAULTS)
    held = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant, responses=plan)}
    assert (held["CHK-PHYS-RESUME"].verdict, held["CHK-PHYS-RESUME"].reason_code) == (INCONCLUSIVE, "PACK_HELD_OFF")
    assert held["CHK-PHYS-CUTOFF"].to_dict() == plain["CHK-PHYS-CUTOFF"].to_dict()


# ----------------------------------------------------------------------------- the conditions of a run
def test_a_run_declares_its_rules_with_its_conditions():
    plain = tier_a_conditions({"ns": 3, "np": 4, "temperature_c": 25.0})
    assert list(plain.to_dict()) == OLD_CONDITION_KEYS and responses_of(plain) == [] and responses_of(None) == []
    a = tier_a_conditions({"ns": 3, "responses": [SHUT], "source": "declared on the command line"})
    assert responses_of(a) == response_rules([SHUT]) and a.source["responses"] == "declared on the command line"
    assert list(a.to_dict()) == OLD_CONDITION_KEYS + ["responses"] and a.to_dict()["responses"] == response_rules([SHUT])
    stim = {"mode": "plant", "request": {"t": [0], "i_a": [1.0]}, "stop_time_s": 10, "ts_s": 0.1}
    b = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5, "responses": [SHUT, WAKE]}, stim,
                          source="job.json")
    assert [r["id"] for r in responses_of(b)] == ["shutdown-request", "charger"] and b.source["responses"] == "job.json pack.responses"
    # rules that cannot be read are recorded as not declared, never raised: the run is then judged as before
    bad = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5, "responses": [{"id": "x"}]}, stim)
    assert responses_of(bad) == [] and "not read: responses[0] (x).when" in bad.not_declared["responses"]


# ----------------------------------------------------------------------------- Tier A with the shipped example
class Answers:
    """The shipped v2 example behind a host that answers a shutdown request: ``after`` ticks after the request both
    enables go off and stay off. It takes the commands of a scenario and logs them, as a DUT with the command entry
    does. evaluate_scenario runs a DUT that says ``isolated`` through its own run_sequence."""

    isolated = True

    def __init__(self, after: int):
        self.dll, self.after = DutDll(DEFAULT_DLL_V2), after

    def run_sequence(self, cfg, stim, **kw):
        commands = kw.pop("commands", None)
        log = run_sequence_here(self.dll, cfg, stim, **kw)
        given = command_array(commands, len(log["t"]))
        for j, column in enumerate(COMMAND_COLUMNS):
            log[column] = given[:, j]
        asked = np.flatnonzero(log["cmd_shutdown_request"] == 1)
        if len(asked):
            woken = np.flatnonzero(log["cmd_charger_present"] == 1)          # a charger wakes the pack, as slowly as it shut down
            until = int(woken[0]) + self.after if len(woken) else None
            log["charge_enable"][int(asked[0]) + self.after: until] = 0
            log["discharge_enable"][int(asked[0]) + self.after: until] = 0
        return log


COOL = {"max_group_voltage_v": 4.0, "min_group_voltage_v": 3.9}


def _shutdown_scenario(*more: Segment) -> ScenarioSpec:
    """30 ticks of a healthy pack, then the shutdown request of the system for 60 ticks (the form of the scenario of
    the gauge + host example)."""
    return ScenarioSpec(id="SCN-TEST-SHUTDOWN", tier="A", verifies=["REQ-COV-TRIP-01"], expect="no_trip",
                        segments=[Segment(ticks=30, values=dict(COOL)),
                                  Segment(ticks=60, values=dict(COOL), commands={"shutdown_request": 1}), *more])


@pytest.fixture(scope="module")
def tier_a(rs):
    params = _json(PARAMS)
    return DutConfig.from_flat(params["thresholds"], params["delays"]), {r.id: oracle_view(r) for r in rs.requirements}


def _evaluate(dut, tier_a, rs, spec, conditions):
    cfg, req_by_id = tier_a
    return evaluate_scenario(dut, cfg, spec, req_by_id, rs, ts_s=rs.ts_s, conditions=conditions)


@needs_v2
def test_a_run_with_a_command_is_judged_after_it_when_a_rule_names_the_command(tier_a, rs):
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0}
    verdict, checks, log = _evaluate(Answers(2), tier_a, rs, _shutdown_scenario(), pack)
    assert verdict == INCONCLUSIVE and len(log["t"]) == 90
    assert _ids(checks) == [("CHK-COND-REACHED", PASS, "NOT_REACHED_BY_DESIGN"), ("CHK-TRACE-REFMODEL", PASS, "OK"),
                            ("CHK-COMMAND-RESPONSE", INCONCLUSIVE, "REQ_UNDEFINED")]
    assert checks[1].reason == "0 mismatching samples on 30 defined ticks"
    assert "the requirement set does not describe the answer to them, so these 60 ticks are recorded" in checks[2].reason

    verdict, checks, log = _evaluate(Answers(2), tier_a, rs, _shutdown_scenario(), {**pack, "responses": [SHUT]})
    assert verdict == PASS
    assert _ids(checks) == [("CHK-COND-REACHED", PASS, "NOT_REACHED_BY_DESIGN"), ("CHK-TRACE-REFMODEL", PASS, "OK"),
                            ("CHK-PACK-RESPONSE", PASS, "OK")]
    assert checks[1].reason.startswith("0 mismatching samples on 90 defined ticks; 1 trigger(s) of the declared responses")
    assert checks[2].measured["charge_enable"] == {"state": "answered", "want": "off", "tick": 32, "time_s": 3.2}
    assert checks[2].req_id == "REQ-COV-TRIP-01"

    # a host that answers after 0.7 s misses the 0.5 s of the rule
    verdict, checks, _ = _evaluate(Answers(7), tier_a, rs, _shutdown_scenario(), {**pack, "responses": [SHUT]})
    assert verdict == FAIL
    assert {(c.check_id, c.reason_code) for c in checks if c.verdict == FAIL} == {("CHK-TRACE-REFMODEL", "TRACE_MISMATCH"),
                                                                                  ("CHK-PACK-RESPONSE", "RESPONSE_LATE")}


@needs_v2
def test_a_charger_wakes_the_pack_and_the_run_is_judged_to_its_end(tier_a, rs):
    """Shutdown request from tick 30, a charger from tick 90: the host has both enables off on ticks 32..91."""
    spec = _shutdown_scenario(Segment(ticks=30, values=dict(COOL), commands={"shutdown_request": 1, "charger_present": 1}))
    conditions = {"ns": 3, "np": 4, "temperature_c": 25.0, "responses": [SHUT, WAKE]}
    verdict, checks, log = _evaluate(Answers(2), tier_a, rs, spec, conditions)
    assert list(np.flatnonzero(log["charge_enable"] == 0)) == list(range(32, 92))
    assert verdict == PASS and len(log["t"]) == 120
    assert _ids(checks) == [("CHK-COND-REACHED", PASS, "NOT_REACHED_BY_DESIGN"), ("CHK-TRACE-REFMODEL", PASS, "OK"),
                            ("CHK-PACK-RESPONSE", PASS, "OK"), ("CHK-PACK-RESPONSE", PASS, "OK")]
    trace, shut, wake = checks[1:]
    assert trace.measured["declared_responses"] == {"triggers": 2, "shutdown_tick": 32,
                                                    "held_off_ticks": {"charge_enable": 58, "discharge_enable": 58}}     # ticks 32..89
    assert (shut.expected["rule"], wake.expected["rule"]) == ("shutdown-request", "charger")
    assert wake.measured["discharge_enable"] == {"state": "answered", "want": "on", "tick": 92, "time_s": 9.2}
    # a host that needs 1.5 s to wake misses the 1.0 s of the rule
    verdict, checks, _ = _evaluate(Answers(15), tier_a, rs, spec, {**conditions, "responses": [{**SHUT, "within_s": 2.0}, WAKE]})
    assert verdict == FAIL and _ids(checks)[2:] == [("CHK-PACK-RESPONSE", PASS, "OK"), ("CHK-PACK-RESPONSE", FAIL, "RESPONSE_LATE")]
    # rules that nothing triggers: the trace says so, and no response check is made
    verdict, checks, _ = _evaluate(Answers(2), tier_a, rs, ScenarioSpec(
        id="SCN-TEST-QUIET", tier="A", verifies=["REQ-COV-TRIP-01"], expect="no_trip", segments=[Segment(ticks=40, values=dict(COOL))]),
        conditions)
    assert verdict == PASS and [c.check_id for c in checks] == ["CHK-COND-REACHED", "CHK-TRACE-REFMODEL"]
    assert checks[1].reason == ("0 mismatching samples on 40 defined ticks; no trigger of the declared responses of the pack "
                                "happened in this run")


@needs_v2
def test_a_second_command_that_no_rule_names_ends_the_judged_part(tier_a, rs):
    spec = _shutdown_scenario(Segment(ticks=20, values=dict(COOL), commands={"shutdown_request": 1, "button": 1}))
    conditions = {"ns": 3, "np": 4, "temperature_c": 25.0, "responses": [SHUT]}
    verdict, checks, log = _evaluate(Answers(2), tier_a, rs, spec, conditions)
    assert verdict == INCONCLUSIVE and len(log["t"]) == 110
    assert [c.check_id for c in checks] == ["CHK-COND-REACHED", "CHK-TRACE-REFMODEL", "CHK-PACK-RESPONSE", "CHK-COMMAND-RESPONSE"]
    assert checks[1].reason.startswith("0 mismatching samples on 90 defined ticks") and checks[2].verdict == PASS
    last = checks[3]
    assert last.measured == {"first_command_tick": 90, "ticks_judged": 90, "ticks_recorded_only": 20, "commands": ["button"]}
    assert "neither the requirement set nor a declared response of the pack describes (button)" in last.reason


@needs_v2
def test_the_shipped_example_without_rules_is_judged_as_before(tier_a, rs):
    from bms_core.scenarios import ScenarioSpec as Spec

    example = DutDll(DEFAULT_DLL_V2)
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0}
    generated = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
    for name in ("SCN-COV-THR-AT-01", "SCN-CUV-CYCLE-X3-01", "SCN-COV-SENS-DROPOUTMNAN-01"):
        spec = Spec.load(generated / f"{name}.yaml")
        verdict, checks, _ = _evaluate(example, tier_a, rs, spec, pack)
        # rules that nothing triggers change no check: the example has no command entry and trips no rule's condition
        v2, c2, _ = _evaluate(example, tier_a, rs, spec, {**pack, "responses": [SHUT, WAKE]})
        assert v2 == verdict and [(c.check_id, c.verdict, c.reason_code) for c in c2] == [(c.check_id, c.verdict, c.reason_code) for c in checks]
        assert not [c for c in c2 if c.check_id == "CHK-PACK-RESPONSE"]


@needs_msvc
def test_the_gauge_and_host_example_answers_its_shutdown_request_within_its_rule(tmp_path, capsys):
    """The host of the example opens both FETs in its third poll with the request: tick 32 of the shipped scenario."""
    built = db.build_dut([EXAMPLE / s for s in EXAMPLE_SOURCES], [EXAMPLE / "firmware", EXAMPLE / "sim"], tmp_path / "dll")
    assert built.ok, built.reason
    scenario = EXAMPLE / "scenarios" / "SCN-EXAMPLE-SHUTDOWN-REQUEST-01.yaml"

    def run(name: str, *more):
        out = tmp_path / name
        code = main(["run", str(scenario), "--reqset", str(M50T), "--dut-params", str(PARAMS), "--dll", str(built.dll),
                     "--out", str(out), *more])
        (folder,) = [p for p in out.iterdir() if p.is_dir()]
        return code, _json(folder / "run_record.json")

    code, plain = run("plain")
    assert code == 0 and plain["results"]["verdict"] == "INCONCLUSIVE"
    assert [c["check_id"] for c in plain["results"]["checks"]][-1] == "CHK-COMMAND-RESPONSE"
    assert "responses" not in plain["results"]["applicability"]["conditions"]
    code, ruled = run("ruled", "--responses", str(EXAMPLE_RULES))
    assert code == 0 and ruled["results"]["verdict"] == "PASS"
    answer = ruled["results"]["checks"][-1]
    assert (answer["check_id"], answer["verdict"]) == ("CHK-PACK-RESPONSE", "PASS")
    assert answer["measured"]["charge_enable"]["tick"] == answer["measured"]["discharge_enable"]["tick"] == 32
    assert ruled["results"]["applicability"]["conditions"]["responses"] == response_rules(yaml.safe_load(
        EXAMPLE_RULES.read_text(encoding="utf-8"))["responses"])
    tight = tmp_path / "tight.json"
    tight.write_text(json.dumps([{**SHUT, "within_s": 0.1}]), encoding="utf-8")
    code, late = run("late", "--responses", str(tight))
    assert code == 1 and late["results"]["verdict"] == "FAIL"
    assert late["results"]["checks"][-1]["reason_code"] == "RESPONSE_LATE"
    capsys.readouterr()


# ----------------------------------------------------------------------------- the command line
def test_the_command_line_reads_and_checks_a_file_of_rules(tmp_path, capsys):
    from argparse import Namespace

    from bms_core.cli import UsageError, _declared_conditions, _response_rules_arg, _with_start_condition

    assert _response_rules_arg(Namespace(responses=None)) == []
    assert _response_rules_arg(Namespace(responses=str(EXAMPLE_RULES))) == response_rules(
        [{**SHUT, "within_s": 0.5}])                                # the file of the example: a map with the key responses
    listed = tmp_path / "rules.json"
    listed.write_text(json.dumps([SHUT, WAKE]), encoding="utf-8")
    args = Namespace(ns=3, np=4, temperature=None, initial_fets=None, startup_s=None, lead_in_s=None, responses=str(listed))
    assert _declared_conditions(args) == {"ns": 3, "np": 4, "responses": response_rules([SHUT, WAKE]),
                                          "source": "declared on the command line"}
    spec = ScenarioSpec.load(CL_SCENARIO)
    ruled = _with_start_condition(spec, args)
    assert ruled.pack["responses"] == response_rules([SHUT, WAKE]) and "responses" not in spec.pack
    assert {k: v for k, v in ruled.pack.items() if k != "responses"} == spec.pack
    for text, why in (("[]", "holds no rule"), ("- id: Bad\n", "id must be a short name"), ("{", "cannot be read"),
                      (json.dumps([{**SHUT, "when": {"command": "shutdown"}}]), "is no command")):
        bad = tmp_path / "bad.yaml"
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(UsageError, match=why):
            _response_rules_arg(Namespace(responses=str(bad)))
    with pytest.raises(UsageError, match="file not found"):
        _response_rules_arg(Namespace(responses=str(tmp_path / "none.yaml")))
    scenario = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0" / "SCN-COV-THR-AT-01.yaml"
    assert main(["run", str(scenario), "--reqset", str(M50T), "--dut-params", str(PARAMS), "--out", str(tmp_path / "refused"),
                 "--responses", str(tmp_path / "none.yaml")]) == 2
    assert "file not found" in capsys.readouterr().err and not (tmp_path / "refused").exists()


# ----------------------------------------------------------------------------- the closed loop: job, judge, contracts
def _cl_spec(**pack) -> ScenarioSpec:
    spec = ScenarioSpec.load(CL_SCENARIO)
    spec.pack = {**spec.pack, **pack}
    return spec


def test_a_job_carries_the_rules_of_its_scenario_checked_and_in_one_form(rs):
    def job(**pack):
        return scenario_to_job(_cl_spec(**pack), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True)

    plain = job()
    assert json.dumps(plain, indent=2) == (RECORDED / "job.json").read_text(encoding="utf-8")     # the recorded job, byte for byte
    assert job(responses=[]) == plain and job(responses=None) == plain
    ruled = job(responses=[{"id": "shutdown-request", "when": {"command": "shutdown_request"},
                            "then": {"charge_enable": False, "discharge_enable": False, "shut_down": True}, "within_s": 2}, WAKE])
    assert ruled["pack"]["responses"] == response_rules([{**SHUT, "within_s": 2}, WAKE])
    assert {k: v for k, v in ruled["pack"].items() if k != "responses"} == plain["pack"]
    assert _errors("job/1/job.schema.json", ruled) == [] and _errors("job/1/job.schema.json", plain) == []
    assert _errors("job/1/job.schema.json", {**ruled, "pack": {**ruled["pack"], "responses": [{"id": "x"}]}})
    assert _errors("job/1/job.schema.json", {**ruled, "pack": {**ruled["pack"], "responses": []}})
    assert _errors("scenario/1/scenario.schema.json", _cl_spec(responses=[SHUT]).to_dict()) == []
    # an unquoted off of a scenario file reaches the job as the state
    assert job(initial_fets=False)["pack"]["initial_fets"] == "off"


@pytest.mark.parametrize("rules, why", [
    ("shutdown", "pack.responses must be a list of rules"),
    ([{**SHUT, "when": {"command": "shutdown"}}], "pack.responses[0] (shutdown-request).when.command 'shutdown' is no command"),
    ([{**SHUT, "within_s": None}], "pack.responses[0] (shutdown-request).within_s must be a number of seconds >= 0"),
])
def test_rules_the_closed_loop_cannot_use_are_refused_before_matlab(rs, tmp_path, monkeypatch, rules, why):
    import bms_core.adapters as adapters

    started = []
    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", lambda *a, **kw: started.append(a))
    with pytest.raises(ValueError) as e:
        scenario_to_job(_cl_spec(responses=rules), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    assert why in str(e.value) and str(e.value).startswith("SCN-COV-CL-301: ")
    rec = run_tier_b(_cl_spec(responses=rules), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False)
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["reason_code"]) == ("CHK-SCENARIO", "SCENARIO_INVALID") and why in check["reason"]
    assert started == []


def _recorded_run_with_a_shutdown(folder: Path, rs, *, request_tick: int, off_tick: int, rules) -> ScenarioSpec:
    """A run folder made of the recorded run of SCN-COV-CL-301 (121 ticks; over-voltage trips at tick 49 and turns the
    charge enable off): the DUT was given a shutdown request from ``request_tick`` and has both enables off from
    ``off_tick``. Returns the scenario of the run; the job of the folder carries ``rules``."""
    folder.mkdir(parents=True)
    for name in ("signals.csv", "plant.csv", "result.json"):
        shutil.copyfile(RECORDED / name, folder / name)
    lines = (folder / "signals.csv").read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    ce, de = header.index("charge_enable"), header.index("discharge_enable")
    rows = [line.split(",") for line in lines[1:]]
    for row in rows[off_tick:]:
        row[ce], row[de] = "0", "0"
    (folder / "signals.csv").write_text("\r\n".join([lines[0]] + [",".join(r) for r in rows]) + "\r\n", encoding="utf-8", newline="")
    names = list(db.COMMAND_NAMES)
    out = [",".join(["t"] + ["cmd_" + n for n in names])]
    for k, row in enumerate(rows):
        values = ["NaN" if d is None else repr(float(d)) for d in db.COMMAND_DEFAULTS]
        if k >= request_tick:
            values[names.index("shutdown_request")] = "1.0"
        out.append(",".join([row[0]] + values))
    (folder / "commands.csv").write_text("\r\n".join(out) + "\r\n", encoding="utf-8", newline="")
    spec = _cl_spec(**({"responses": rules} if rules else {}))
    spec.stimulus = {**spec.stimulus, "commands": {"t": [0.0, request_tick * 0.1], "values": {"shutdown_request": [0, 1]}}}
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return spec


def test_a_closed_loop_run_is_judged_after_a_command_when_a_rule_of_its_job_names_it(rs, tmp_path):
    plain_spec = _recorded_run_with_a_shutdown(tmp_path / "plain", rs, request_tick=80, off_tick=82, rules=None)
    verdict, plain, _ = judge_tier_b_full(plain_spec, rs, tmp_path / "plain")
    assert run_commands(tmp_path / "plain")["shutdown_request"][78:82].tolist() == [0.0, 0.0, 1.0, 1.0]
    assert verdict == "INCONCLUSIVE" and "CHK-COMMAND-RESPONSE" in [c.check_id for c in plain]      # as before: recorded after the request
    trace = next(c for c in plain if c.check_id == "CHK-TRACE-REFMODEL")
    assert trace.reason == "0 mismatching samples on 80 defined ticks"

    spec = _recorded_run_with_a_shutdown(tmp_path / "ruled", rs, request_tick=80, off_tick=82, rules=[SHUT])
    job = _json(tmp_path / "ruled" / "job.json")
    assert job["pack"]["responses"] == response_rules([SHUT]) and _errors("job/1/job.schema.json", job) == []
    verdict, checks, _ = judge_tier_b_full(spec, rs, tmp_path / "ruled")
    ids = [c.check_id for c in checks]
    assert "CHK-COMMAND-RESPONSE" not in ids and ids[ids.index("CHK-TRACE-REFMODEL") + 1] == "CHK-PACK-RESPONSE"
    trace = next(c for c in checks if c.check_id == "CHK-TRACE-REFMODEL")
    assert trace.verdict == PASS and trace.reason.startswith("0 mismatching samples on 121 defined ticks")
    answer = next(c for c in checks if c.check_id == "CHK-PACK-RESPONSE")
    assert (answer.verdict, answer.req_id) == (PASS, "REQ-COV-TRIP-01")
    # the charge enable was off already (over-voltage tripped at tick 49), the discharge enable answers at tick 82
    assert answer.measured["charge_enable"]["tick"] == 80 and answer.measured["discharge_enable"]["tick"] == 82
    assert trace.measured["declared_responses"]["shutdown_tick"] == 82
    # every other check is the one of the run without the rule: trip, FETs and current cut-off lie before the request
    others = [(c.check_id, c.req_id, c.verdict, c.reason_code) for c in checks if c.check_id not in ("CHK-PACK-RESPONSE", "CHK-TRACE-REFMODEL")]
    assert others == [(c.check_id, c.req_id, c.verdict, c.reason_code) for c in plain
                      if c.check_id not in ("CHK-COMMAND-RESPONSE", "CHK-TRACE-REFMODEL")]

    late_spec = _recorded_run_with_a_shutdown(tmp_path / "late", rs, request_tick=80, off_tick=90, rules=[SHUT])
    verdict, checks, _ = judge_tier_b_full(late_spec, rs, tmp_path / "late")
    assert verdict == "FAIL"
    answer = next(c for c in checks if c.check_id == "CHK-PACK-RESPONSE")
    assert (answer.verdict, answer.reason_code) == (FAIL, "RESPONSE_LATE") and answer.measured["charge_enable"]["state"] == "answered"
    assert answer.measured["discharge_enable"]["first_tick_after_the_deadline"] == 90


def test_the_contracts_know_the_response_check():
    registry = yaml.safe_load((CONTRACTS / "check_registry.yaml").read_text(encoding="utf-8"))
    entry = registry["checks"]["CHK-PACK-RESPONSE"]
    assert entry["status"] == "in force" and entry["reason_codes"] == {"OK": ["PASS"], "RESPONSE_LATE": ["FAIL"],
                                                                      "RESPONSE_PENDING": ["INCONCLUSIVE"], "REQ_UNDEFINED": ["INCONCLUSIVE"]}
    assert registry["checks"]["CHK-PHYS-RESUME"]["reason_codes"]["PACK_HELD_OFF"] == ["INCONCLUSIVE"]
    assert {"RESPONSE_LATE", "RESPONSE_PENDING", "PACK_HELD_OFF"} <= set(registry["reason_codes"])
    schema = _json(CONTRACTS / "job" / "1" / "job.schema.json")
    assert set(schema["$defs"]["response_rule"]["properties"]["when"]["oneOf"][0]["properties"]["command"]["enum"]) == set(db.COMMAND_NAMES)
