"""What the firmware did after a fault switch went on: the facts the panel of pages ⑤ and ⑥ shows
(bms_core/report/reaction.py; the panel of the sample the lead approved on 2026-11-24).

The function reads log rows and says what changed and when. Expectations, with the log rows made here:

* a reaction in the tick of the fault: both FET permissions off at 0.0 s, the pack current 0 one tick later, a pack
  state the firmware reports later; the summary names when the current path was opened and by which FET;
* a reaction some seconds later: the same, with that time;
* no reaction: both FETs as they were and the pack still gives its current: the summary says "No reaction so far" with
  the current and the time, and is of the kind the page shows as a warning;
* no current when the fault began: the summary says so;
* a switch that goes off again: the head names both times, the rows end with the switch going off;
* two switches in one run: each is read from the scenario (a NaN fault, a forced command) and gets its own facts;
* the same facts for a fault that was switched by hand and for one written into a scenario; a scenario fault on one
  input is named with that input;
* what is asked for: the fail-safe requirement of the set, or the response rules of the pack, or that nothing is.

No word of a verdict is produced: the lists and sentences are facts of the log.
"""

from __future__ import annotations

import numpy as np

from bms_core.report.reaction import NO_VERDICT, VERDICT_OF_THE_RUN, asked_for, reaction, switch_windows
from bms_core.scenarios import Fault, load_scenario, with_changes

TS = 0.1
NO_DATA_AT_8 = {"name": "no_data", "from_s": 8.0, "until_s": None, "inputs": []}


def _log(n: int = 400, *, current=-6.0, charge=None, discharge=None, invalid=None, trips=None, extra=None, fet=None,
         board: bool = False) -> dict:
    """The log rows of a run as the panel reads them (a view of bms_core/report/circuit.py): n ticks, both FET
    permissions on and a pack current of ``current`` unless given per tick."""
    def per_tick(value, default):
        return np.full(n, float(default)) if value is None else np.asarray(value, dtype=float)

    i = per_tick(current if not np.isscalar(current) else None, current if np.isscalar(current) else 0.0)
    return {"t": np.arange(n) * TS, "i_pack_a": i, "i_cmd_a": i if fet is None else np.asarray(fet, dtype=float),
            "charge_enable": per_tick(charge, 1.0), "discharge_enable": per_tick(discharge, 1.0),
            "trips": np.zeros((n, 6)) if trips is None else np.asarray(trips, dtype=float),
            "invalid": np.zeros(n, dtype=bool) if invalid is None else np.asarray(invalid, dtype=bool),
            "extra": extra or {}, "board_declared": board}


def _from(k: int, n: int = 400, before=1.0, after=0.0) -> list:
    return [before] * k + [after] * (n - k)


def _rows(found: dict) -> list:
    return [(round(r["after_s"], 3), r["what"]) for r in found["rows"]]


def test_a_reaction_in_the_tick_of_the_fault():
    n = 400
    current = _from(81, n, -6.0, 0.0)                       # the current of the tick of the fault had flowed already
    hold = np.array(_from(205, n, 1.0, 0.0))                # the firmware lets go of its supply 12.5 s after the fault
    log = _log(n, current=current, charge=_from(80, n), discharge=_from(80, n), invalid=_from(80, n, 0.0, 1.0),
               extra={"supply_hold": hold})
    found = reaction(log, NO_DATA_AT_8)
    assert found["head"] == "NaN from 8.0 s, while the pack gave 6.0 A"
    assert (found["name"], found["label"], found["from_s"], found["until_s"], found["current_a"]) == ("no_data", "NaN", 8.0, None, -6.0)
    assert _rows(found) == [(0.0, "CHG FET off"), (0.0, "DSG FET off"), (0.0, "the firmware reports no valid data (NO DATA)"),
                            (0.1, "the pack current is 0"), (12.5, "MCU OFF set")]
    assert found["summary"] == {"kind": "opened", "text": "The current path was opened 0.0 s after the fault: the DSG FET went "
                                                          "off (and the CHG FET too)."}
    assert round(found["after_s"], 3) == 31.9
    # the same log read a second after the fault: what had happened by then
    early = reaction(log, NO_DATA_AT_8, k_now=90)
    assert _rows(early) == _rows(found)[:4] and early["summary"] == found["summary"] and round(early["after_s"], 3) == 1.0
    # and before the run has reached the fault there is nothing to say
    assert reaction(log, NO_DATA_AT_8, k_now=79) is None


def test_a_reaction_some_seconds_after_the_fault():
    n = 400
    cuv = np.zeros((n, 6))
    cuv[110:, 1] = 1.0                                      # CUV trips 3.0 s after the fault and opens the discharge FET
    log = _log(n, current=_from(111, n, -6.0, 0.0), discharge=_from(110, n), trips=cuv)
    found = reaction(log, NO_DATA_AT_8)
    assert _rows(found) == [(3.0, "DSG FET off"), (3.0, "CUV set"), (3.1, "the pack current is 0")]
    assert found["summary"] == {"kind": "opened", "text": "The current path was opened 3.0 s after the fault: the DSG FET went off."}
    # read 2 s after the fault, before the trip: nothing has changed yet
    assert reaction(log, NO_DATA_AT_8, k_now=100)["summary"]["kind"] == "no_reaction"
    # a charge is cut by the charge FET
    charge = _log(n, current=_from(111, n, 4.0, 0.0), charge=_from(110, n))
    assert reaction(charge, NO_DATA_AT_8)["head"] == "NaN from 8.0 s, while the pack took 4.0 A"
    assert reaction(charge, NO_DATA_AT_8)["summary"]["text"] == "The current path was opened 3.0 s after the fault: the CHG FET went off."


def test_no_reaction_is_said_with_the_current_and_the_time():
    log = _log(1000, current=-10.0)
    found = reaction(log, NO_DATA_AT_8, k_now=980)
    assert found["rows"] == []
    assert found["summary"] == {"kind": "no_reaction", "text": "No reaction so far: both FETs are as they were and the pack gives "
                                                               "10.0 A, 90.0 s after the fault."}
    # a lamp that changes without a FET permission is a row, and still no reaction of the FETs
    told = _log(1000, current=-10.0, invalid=_from(80, 1000, 0.0, 1.0))
    found = reaction(told, NO_DATA_AT_8, k_now=980)
    assert _rows(found) == [(0.0, "the firmware reports no valid data (NO DATA)")] and found["summary"]["kind"] == "no_reaction"
    # the charge FET goes off and the pack goes on discharging: a FET changed, and the current still flows
    half = _log(1000, current=-10.0, charge=_from(100, 1000))
    found = reaction(half, NO_DATA_AT_8, k_now=980)
    assert found["summary"] == {"kind": "still_flows", "text": "The pack still gives 10.0 A 90.0 s after the fault; the CHG FET went "
                                                               "off 2.0 s after it."}


def test_no_current_when_the_fault_began():
    found = reaction(_log(200, current=0.0), NO_DATA_AT_8, k_now=130)
    assert found["head"] == "NaN from 8.0 s, while the pack carried no current" and found["rows"] == []
    assert found["summary"] == {"kind": "no_current", "text": "The pack carried no current when the fault began; both FET permissions "
                                                              "are as they were, 5.0 s after the fault."}
    off = reaction(_log(200, current=0.0, charge=_from(80, 200), discharge=_from(85, 200)), NO_DATA_AT_8, k_now=130)
    assert off["summary"]["text"] == ("The pack carried no current when the fault began; the CHG FET went off 0.0 s after it and "
                                      "the DSG FET went off 0.5 s after it.")
    # a board that draws from the cells is no current through the FETs: with one declared the FET path is read
    board = _log(200, current=-0.04, fet=np.zeros(200), board=True)
    assert reaction(board, NO_DATA_AT_8, k_now=130)["summary"]["kind"] == "no_current"
    assert reaction(_log(200, current=-0.04), NO_DATA_AT_8, k_now=130)["summary"]["kind"] == "no_reaction"


def test_a_switch_that_goes_off_again():
    n = 400
    window = {"name": "no_data", "from_s": 8.0, "until_s": 20.0, "inputs": []}
    # both FETs off while the data is not valid, and on again one second after it has come back
    fets = [1.0] * 80 + [0.0] * 130 + [1.0] * (n - 210)
    log = _log(n, current=[-6.0] * 81 + [0.0] * 130 + [-6.0] * (n - 211), charge=fets, discharge=fets,
               invalid=[0.0] * 80 + [1.0] * 120 + [0.0] * (n - 200))
    while_on = reaction(log, window, k_now=150)
    assert while_on["head"] == "NaN from 8.0 s, while the pack gave 6.0 A" and while_on["until_s"] is None
    found = reaction(log, window)
    assert found["head"] == "NaN from 8.0 s to 20.0 s, while the pack gave 6.0 A" and found["until_s"] == 20.0
    assert _rows(found) == [(0.0, "CHG FET off"), (0.0, "DSG FET off"), (0.0, "the firmware reports no valid data (NO DATA)"),
                            (0.1, "the pack current is 0"), (12.0, "the firmware has valid data again"), (12.0, "NaN switched off")]
    assert round(found["after_s"], 3) == 12.0 and found["summary"]["kind"] == "opened"      # read up to the tick it went off


def test_two_switches_in_one_run_are_read_from_its_scenario():
    """A scenario as the app records a run that was switched by hand: NaN from tick 80 to tick 200, HOST LOST from
    tick 250 on. The same windows come from the job form of that scenario."""
    spec = load_scenario("SCN-REACTION-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [-6.0]}, stop_time_s=40.0)
    ran = with_changes(spec, [{"tick": 80, "switch": {"name": "no_data", "on": True}},
                              {"tick": 200, "switch": {"name": "no_data", "on": False}},
                              {"tick": 250, "switch": {"name": "host_lost", "on": True}}], TS)
    windows = switch_windows(ran.faults, ran.stimulus.get("commands"), ts_s=TS)
    assert windows == [{"name": "no_data", "from_s": 8.0, "until_s": 20.0, "inputs": []},
                       {"name": "host_lost", "from_s": 24.95, "until_s": None, "inputs": []}]
    job_faults = [{"signal": s, "type": "nan_dropout", "t0_s": 80 * TS, "t1_s": 200 * TS, "value": 0.0} for s in ("vmax", "vmin", "i", "temp")]
    assert switch_windows(job_faults, ran.stimulus["commands"]) == windows
    n = 400
    fets = [1.0] * 80 + [0.0] * 120 + [1.0] * 60 + [0.0] * (n - 260)          # off for NaN; off again 1.0 s after HOST LOST
    log = _log(n, current=[-6.0] * 81 + [0.0] * 120 + [-6.0] * 60 + [0.0] * (n - 261), charge=fets, discharge=fets,
               invalid=[0.0] * 80 + [1.0] * 120 + [0.0] * (n - 200))
    first, second = (reaction(log, w) for w in windows)
    assert first["head"] == "NaN from 8.0 s to 20.0 s, while the pack gave 6.0 A"
    assert second["head"] == "HOST LOST from 25.0 s, while the pack gave 6.0 A"
    assert _rows(second) == [(1.0, "CHG FET off"), (1.0, "DSG FET off"), (1.1, "the pack current is 0")]
    assert second["summary"]["text"] == "The current path was opened 1.0 s after the fault: the DSG FET went off (and the CHG FET too)."
    assert reaction(log, windows[1], k_now=240) is None                 # the run has not reached the second switch yet


def test_a_fault_written_into_a_scenario_is_read_the_same_way():
    # one input alone is not valid, as a scenario file writes it: the head names it
    one = switch_windows([{"signal": "vmin", "type": "nan_dropout", "t0_s": 8.0, "t1_s": 30.0}], None)
    assert one == [{"name": "no_data", "from_s": 8.0, "until_s": 30.0, "inputs": ["the smallest group voltage"]}]
    found = reaction(_log(400, current=-10.0), one[0], k_now=180)
    assert found["head"] == "NaN on the smallest group voltage from 8.0 s, while the pack gave 10.0 A"
    assert found["summary"]["text"] == "No reaction so far: both FETs are as they were and the pack gives 10.0 A, 10.0 s after the fault."
    # the scenario form (ticks) and other fault types
    scenario = [Fault("dropout_nan", "pack_current_a", 80, 300), Fault("offset", "max_group_voltage_v", 10, 20, value=0.1)]
    assert switch_windows(scenario, None, ts_s=TS) == [{"name": "no_data", "from_s": 8.0, "until_s": 30.0, "inputs": ["the pack current"]}]
    assert switch_windows(scenario, None) == [] and switch_windows(None, None) == []
    # the commands of a scenario: a shutdown request from 12 s, a button that is pressed for two seconds
    commands = {"t": [0.0, 5.0, 7.0, 12.0], "values": {"button": [0.0, 1.0, 0.0, 0.0], "shutdown_request": [0.0, 0.0, 0.0, 1.0],
                                                        "heartbeat": [1.0, 1.0, 1.0, 1.0]}}
    assert switch_windows(None, commands) == [{"name": "button", "from_s": 5.0, "until_s": 7.0, "inputs": []},
                                               {"name": "shutdown_request", "from_s": 12.0, "until_s": None, "inputs": []}]


def test_what_is_asked_for_names_a_requirement_or_a_rule_that_exists():
    fail_safe = [("REQ-FS-INPUT-01", "Invalid input, configuration or state forces a fail-safe tick")]
    assert asked_for("no_data", fail_safe=fail_safe) == (
        "Asked for: REQ-FS-INPUT-01 (Invalid input, configuration or state forces a fail-safe tick). " + NO_VERDICT)
    assert asked_for("no_data") == "Asked for: this requirement set says nothing about an input that is not valid. " + NO_VERDICT
    rules = [{"id": "shutdown-request", "when": {"command": "shutdown_request", "value": 1},
              "then": {"charge_enable": "off", "discharge_enable": "off", "shut_down": True}, "within_s": 2.0},
             {"id": "charger", "when": {"command": "charger_present"}, "then": {"charge_enable": "on"}, "within_s": 1.0}]
    assert asked_for("shutdown_request", responses=rules) == (
        "Asked for by the response rules of the pack (page ①): shutdown-request: charge_enable off, discharge_enable off, "
        "shut_down True within 2 s. " + NO_VERDICT)
    for name, command, value in (("host_lost", "heartbeat", 0), ("button", "button", 1)):
        assert asked_for(name, responses=rules) == (
            f"Asked for: nothing. No response rule of the pack names the command {command} with the value {value}, so nothing asks "
            f"for a reaction and nothing judges it.")
    assert "nothing asks for a reaction" in asked_for("shutdown_request")
    # a run that has ended has a verdict: the sentence about it changes, nothing else
    assert asked_for("no_data", fail_safe=fail_safe, finished=True) == asked_for("no_data", fail_safe=fail_safe).replace(
        NO_VERDICT, VERDICT_OF_THE_RUN)
    assert NO_VERDICT == "No verdict while the run goes on: the verdict is that of the judged run on page ⑥."
