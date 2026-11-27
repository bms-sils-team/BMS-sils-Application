"""The panel "What the firmware did about it" for COM BUS LOST (bms_core/report/reaction.py): pure functions over
log rows, no file, no compiler.

A lost bus is a fault of another kind than NaN: the firmware cannot read its IC and cannot switch the FETs of the IC,
and the IC goes on protecting. The panel says what the log shows, as for every switch, and adds one sentence about
what the fault is. Expectations, each worked out by hand from the rows handed in:

* the times of ``stimulus.bus_lost`` are windows of the panel, in the order of time, next to NaN and the commands;
* for the log of the shipped gauge IC + host MCU example (the firmware reports no valid data while its polls fail,
  lets go of its supply after 3 s and runs no more): the head line, the rows with their times, the summary by the
  rule of the module, and the note; NO DATA going off in a tick in which the firmware runs no more is said as that;
* NO DATA that ends while the bus is still lost is never said as valid data: a log that does not know whether the
  MCU runs (a run that goes on) and one that knows it runs say that the firmware reports NO DATA no more; NO DATA
  that ends in the tick the bus is back is valid data again;
* the same log under a NaN window keeps the wording it had, and has no note;
* a protection of the IC that opens its FET while the bus is lost is a row, and the summary names when the current
  path was opened;
* "Asked for": no requirement of a requirement set covers a lost bus, for a run that goes on and for one that ended.
"""

from __future__ import annotations

import numpy as np

from bms_core.report.reaction import (BUS_LOST_NO_REPORT, BUS_LOST_NO_REPORT_YET, BUS_LOST_NOTE, MCU_OFF_NO_REPORT, NO_VERDICT,
                                      SWITCH_LABELS, VERDICT_OF_THE_RUN, asked_for, reaction, switch_windows)
from bms_core.scenarios import load_scenario, with_changes
from test_reaction_panel import TS, _from, _log, _rows

LOST_AT_4 = {"name": "bus_lost", "from_s": 4.05, "until_s": None, "inputs": []}    # half a tick before tick 41


def _gauge_example_log(n: int = 200, **kw) -> dict:
    """The bus is lost from tick 41. The firmware of the example reports no valid data in the ticks 41 to 70, lets go
    of its supply in tick 70 (3 s after its last valid poll, that of tick 40) and runs no more from tick 71."""
    invalid = [0.0] * 41 + [1.0] * 30 + [0.0] * (n - 71)
    return _log(n, invalid=invalid, extra={"supply_hold": np.array(_from(70, n, 1.0, 0.0))}, **kw)


def test_the_times_without_the_bus_are_windows_of_the_panel():
    assert list(SWITCH_LABELS)[:2] == ["no_data", "bus_lost"] and SWITCH_LABELS["bus_lost"] == "COM BUS LOST"
    assert switch_windows(None, None, bus_lost=None) == [] and switch_windows(None, None, bus_lost=[]) == []
    windows = switch_windows(None, None, bus_lost=[{"from_s": 12.05}, {"from_s": 4.05, "until_s": 8.05}, "no object", {"until_s": 3.0}])
    assert windows == [{"name": "bus_lost", "from_s": 4.05, "until_s": 8.05, "inputs": []},
                       {"name": "bus_lost", "from_s": 12.05, "until_s": None, "inputs": []}]
    # next to NaN and a command, in the order of time and then of the strip
    nan = [{"signal": s, "type": "nan_dropout", "t0_s": 4.05, "t1_s": 30.0} for s in ("vmax", "vmin", "i", "temp")]
    commands = {"t": [0.0, 2.0], "values": {"button": [0.0, 1.0]}}
    assert [(w["name"], w["from_s"]) for w in switch_windows(nan, commands, bus_lost=[{"from_s": 4.05}])] == [
        ("button", 2.0), ("no_data", 4.05), ("bus_lost", 4.05)]
    # the scenario of a run whose bus was switched by hand
    spec = load_scenario("SCN-BUS-PANEL-01", verifies=["REQ-OCD-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [-5.0]}, stop_time_s=30.0, title="a load")
    ran = with_changes(spec, [{"tick": 41, "switch": {"name": "bus_lost", "on": True}},
                              {"tick": 81, "switch": {"name": "bus_lost", "on": False}}], TS)
    assert switch_windows(ran.faults, ran.stimulus.get("commands"), ts_s=TS, bus_lost=ran.stimulus.get("bus_lost")) == [
        {"name": "bus_lost", "from_s": 4.05, "until_s": 8.05, "inputs": []}]


def test_what_the_log_of_the_gauge_example_shows_while_the_bus_is_lost():
    log = _gauge_example_log(current=-5.0)
    found = reaction(log, LOST_AT_4)
    assert found["head"] == "COM BUS LOST from 4.1 s, while the pack gave 5.0 A"
    assert (found["name"], found["label"], round(found["from_s"], 9), found["until_s"], found["current_a"]) == (
        "bus_lost", "COM BUS LOST", 4.1, None, -5.0)
    assert _rows(found) == [(0.0, "the firmware reports no valid data (NO DATA)"), (2.9, "MCU OFF set"), (3.0, MCU_OFF_NO_REPORT)]
    assert MCU_OFF_NO_REPORT == "the firmware runs no more (MCU OFF), so it reports NO DATA no more; the status is that of the IC"
    # the FETs are as the IC holds them and the load goes on: the rule of the module, and the note says what the fault is
    assert found["summary"] == {"kind": "no_reaction", "text": "No reaction so far: both FETs are as they were and the pack "
                                                               "gives 5.0 A, 15.8 s after the fault."}
    assert found["note"] == BUS_LOST_NOTE and "cannot read the IC and cannot switch its FETs" in BUS_LOST_NOTE
    # read one second after the fault
    early = reaction(log, LOST_AT_4, k_now=51)
    assert _rows(early) == [(0.0, "the firmware reports no valid data (NO DATA)")] and round(early["after_s"], 3) == 1.0
    assert reaction(log, LOST_AT_4, k_now=40) is None                    # the run has not reached the switch yet
    # the bus is back at tick 121 (the firmware had let go of its supply, so nothing changes then)
    back = reaction(log, {**LOST_AT_4, "until_s": 12.05})
    assert back["head"] == "COM BUS LOST from 4.1 s to 12.1 s, while the pack gave 5.0 A" and round(back["until_s"], 9) == 12.1
    assert _rows(back)[-1] == (8.0, "COM BUS LOST switched off") and len(_rows(back)) == 4


def test_no_data_that_ends_while_the_bus_is_still_lost_is_not_valid_data():
    n = 200
    invalid = [0.0] * 41 + [1.0] * 30 + [0.0] * (n - 71)
    # a run that goes on: its log has no lamp MCU OFF
    live = reaction(_log(n, current=-5.0, invalid=invalid), LOST_AT_4)
    assert _rows(live) == [(0.0, "the firmware reports no valid data (NO DATA)"), (3.0, BUS_LOST_NO_REPORT_YET)]
    assert BUS_LOST_NO_REPORT == "the firmware reports NO DATA no more, while the bus is still lost"
    assert BUS_LOST_NO_REPORT_YET.startswith(BUS_LOST_NO_REPORT + " (") and "the lamp MCU OFF says it after the run" in BUS_LOST_NO_REPORT_YET
    # a log that knows the MCU still runs
    runs = reaction(_log(n, current=-5.0, invalid=invalid, extra={"supply_hold": np.ones(n)}), LOST_AT_4)
    assert _rows(runs) == [(0.0, "the firmware reports no valid data (NO DATA)"), (3.0, BUS_LOST_NO_REPORT)]
    # the firmware reports no valid data until the bus is back at tick 71: then it has valid data again
    back = reaction(_log(n, current=-5.0, invalid=invalid), {**LOST_AT_4, "until_s": 7.05})
    assert _rows(back) == [(0.0, "the firmware reports no valid data (NO DATA)"), (3.0, "the firmware has valid data again"),
                           (3.0, "COM BUS LOST switched off")]


def test_the_same_log_under_nan_keeps_its_wording_and_has_no_note():
    found = reaction(_gauge_example_log(current=-5.0), {"name": "no_data", "from_s": 4.05, "until_s": None, "inputs": []})
    assert _rows(found) == [(0.0, "the firmware reports no valid data (NO DATA)"), (2.9, "MCU OFF set"),
                            (3.0, "the firmware has valid data again")]
    assert "note" not in found and found["head"] == "NaN from 4.1 s, while the pack gave 5.0 A"


def test_a_protection_of_the_ic_that_opens_its_fet_while_the_bus_is_lost():
    """An over-current in discharge: the IC opens its discharge FET in tick 50, 0.9 s after the bus was lost. The
    firmware reports nothing of it, but the trip flag is in the log from that tick, and the panel reads the log (the
    status board holds its lamp at the last state it had with valid data; that rule is the board's)."""
    n = 200
    trips = np.zeros((n, 6))
    trips[50:, 3] = 1.0
    log = _gauge_example_log(n, current=_from(51, n, -40.0, 0.0), discharge=_from(50, n), trips=trips)
    found = reaction(log, LOST_AT_4)
    assert found["head"] == "COM BUS LOST from 4.1 s, while the pack gave 40.0 A"
    assert _rows(found) == [(0.0, "the firmware reports no valid data (NO DATA)"), (0.9, "DSG FET off"), (0.9, "OCD set"),
                            (1.0, "the pack current is 0"), (2.9, "MCU OFF set"), (3.0, MCU_OFF_NO_REPORT)]
    assert found["summary"] == {"kind": "opened", "text": "The current path was opened 0.9 s after the fault: the DSG FET went off."}
    assert found["note"] == BUS_LOST_NOTE


def test_no_requirement_covers_a_lost_bus():
    said = "Asked for: nothing. No requirement of this requirement set covers a lost bus between the host MCU and its IC."
    assert asked_for("bus_lost") == f"{said} {NO_VERDICT}"
    assert asked_for("bus_lost", finished=True) == f"{said} {VERDICT_OF_THE_RUN}"
    # whatever the session has: the fail-safe requirements are about an input that is not valid, the rules about commands
    assert asked_for("bus_lost", fail_safe=[("REQ-FS-INPUT-01", "Invalid input")], responses=[
        {"id": "RSP-1", "when": {"command": "button", "value": 1}, "then": {"fets": "off"}, "within_s": 2}]) == f"{said} {NO_VERDICT}"
