"""The panel "What the firmware did about it": the flags of a fail-safe output, and what the log shows after a switch
went off (bms_core/report/reaction.py). Pure functions over log rows; every number below is made for the test.

What a reader took wrongly before: a firmware that sets all six protection flags with its fail-safe output keeps them
for some seconds after the data is back. The panel read the lamps of the status board, which hold their last valid
state while the firmware gives no valid data, so the six flags showed as six rows at the time the data came back, as
if six protections had tripped then, and the panel stopped there.

Expectations, each worked out by hand from the rows handed in:

* the six flags of a fail-safe output are one row, in the tick the log has them; six flags cleared in one tick are
  one row; flags that change apart are rows of their own, and so is a flag that a real protection sets;
* for a switch that went off the panel goes on: the flags clearing, the FETs coming on, the current coming back, each
  with the time after the switch went off, until the pack is back as it was before the fault, and one sentence that
  says when that was;
* a pack that is not back by the end of the log says what still differs; a current in the other direction is not the
  current it had; a pack that carried no current is back without one;
* a switch that is still on, and one that went off in the last tick read, have no such part;
* the status board of the picture keeps its rule: its lamps hold their last valid state.
"""

from __future__ import annotations

import numpy as np

from bms_core.report.circuit import _board
from bms_core.report.reaction import FLAGS, _told, reaction
from test_reaction_panel import TS, _from, _log, _rows

NAN_8_TO_20 = {"name": "no_data", "from_s": 8.0, "until_s": 20.0, "inputs": []}


def _after(found: dict) -> list:
    return [(round(r["after_s"], 3), r["what"]) for r in found["after"]["rows"]]


def _fail_safe_log(n: int = 400, *, fets_back: int | None = 260, current_back: float = -6.0) -> dict:
    """NaN from tick 80 to tick 200. The firmware writes its fail-safe outputs in every tick without valid data: both
    FETs off and all six flags set. After the data is back the flags stay: OCC and OCD clear 1.0 s later, COV and CUV
    2.0 s later, OT and UT 5.0 s later; the FETs come on 6.0 s later (tick ``fets_back``) and the current a tick after."""
    trips = np.zeros((n, 6))
    trips[80:210, 2:4] = 1.0            # OCC, OCD
    trips[80:220, 0:2] = 1.0            # COV, CUV
    trips[80:250, 4:6] = 1.0            # OT, UT
    fets = [1.0] * 80 + [0.0] * (n - 80) if fets_back is None else [1.0] * 80 + [0.0] * (fets_back - 80) + [1.0] * (n - fets_back)
    current = [-6.0] * 81 + [0.0] * (n - 81)
    if fets_back is not None:
        current = [-6.0] * 81 + [0.0] * (fets_back + 1 - 81) + [current_back] * (n - fets_back - 1)
    return _log(n, current=current, charge=fets, discharge=fets, invalid=[0.0] * 80 + [1.0] * 120 + [0.0] * (n - 200), trips=trips)


def test_the_six_flags_of_a_fail_safe_output_are_one_row_in_the_tick_the_log_has_them():
    found = reaction(_fail_safe_log(), NAN_8_TO_20)
    assert found["head"] == "NaN from 8.0 s to 20.0 s, while the pack gave 6.0 A"
    assert _rows(found) == [(0.0, "CHG FET off"), (0.0, "DSG FET off"), (0.0, "the fail-safe outputs: all six protection flags set"),
                            (0.0, "the firmware reports no valid data (NO DATA)"), (0.1, "the pack current is 0"),
                            (12.0, "the firmware has valid data again"), (12.0, "NaN switched off")]
    assert found["summary"] == {"kind": "opened", "text": "The current path was opened 0.0 s after the fault: the DSG FET went "
                                                          "off (and the CHG FET too)."}
    # read while the fault is on: the same first rows, and nothing about six protections at the end
    early = reaction(_fail_safe_log(), NAN_8_TO_20, k_now=150)
    assert _rows(early)[2] == (0.0, "the fail-safe outputs: all six protection flags set") and len(_rows(early)) == 5
    assert "after" not in early


def test_after_the_switch_went_off_the_panel_goes_on_until_the_pack_is_back_as_it_was():
    found = reaction(_fail_safe_log(), NAN_8_TO_20)
    assert _after(found) == [(1.0, "OCC cleared"), (1.0, "OCD cleared"), (2.0, "COV cleared"), (2.0, "CUV cleared"),
                             (5.0, "OT cleared"), (5.0, "UT cleared"), (6.0, "CHG FET on"), (6.0, "DSG FET on"),
                             (6.1, "the pack gives 6.0 A again")]
    assert round(found["after"]["back_s"], 3) == 6.1
    assert found["after"]["text"] == "The pack is back as it was before the fault 6.1 s after the switch went off."
    # read 3.0 s after the switch went off: the rows so far, and what still differs
    part = reaction(_fail_safe_log(), NAN_8_TO_20, k_now=230)
    assert _after(part) == [(1.0, "OCC cleared"), (1.0, "OCD cleared"), (2.0, "COV cleared"), (2.0, "CUV cleared")]
    assert part["after"]["back_s"] is None
    assert part["after"]["text"] == ("3.0 s after the switch went off the pack is not back as it was before the fault: CHG FET off, "
                                     "DSG FET off, OT set, UT set, the pack carries no current.")
    # the main rows are those of the fault: they end with the tick the switch went off, whatever is read after it
    assert _rows(part) == _rows(found) and part["summary"] == found["summary"]


def test_a_pack_that_is_not_back_by_the_end_of_the_log_says_what_differs():
    stays_off = reaction(_fail_safe_log(fets_back=None), NAN_8_TO_20)
    assert _after(stays_off)[-2:] == [(5.0, "OT cleared"), (5.0, "UT cleared")] and stays_off["after"]["back_s"] is None
    assert stays_off["after"]["text"] == ("19.9 s after the switch went off the pack is not back as it was before the fault: CHG FET "
                                          "off, DSG FET off, the pack carries no current.")
    # a charge current where the pack gave a current before: on again, but not the current it had
    other = reaction(_fail_safe_log(current_back=4.0), NAN_8_TO_20)
    assert _after(other)[-1] == (6.1, "the pack takes 4.0 A") and other["after"]["back_s"] is None
    assert other["after"]["text"] == ("19.9 s after the switch went off the pack is not back as it was before the fault: the pack "
                                      "takes 4.0 A (it gave 6.0 A before the fault).")


def test_a_pack_without_a_current_and_a_switch_from_the_first_tick():
    n = 300
    quiet = reaction(_log(n, current=0.0, invalid=[0.0] * 80 + [1.0] * 120 + [0.0] * (n - 200)), NAN_8_TO_20)
    assert quiet["summary"]["kind"] == "no_current"
    assert quiet["after"] == {"rows": [], "back_s": 0.0, "text": "The pack was as it was before the fault in the tick the switch went off."}
    from_the_start = reaction(_log(n, current=-6.0, invalid=[1.0] * 50 + [0.0] * (n - 50)), {"name": "no_data", "from_s": 0.0, "until_s": 5.0, "inputs": []})
    assert from_the_start["after"]["back_s"] is None and from_the_start["after"]["rows"] == []
    assert from_the_start["after"]["text"] == ("The switch was on from the first tick of the run, so the log has no state before it to "
                                               "compare with.")
    # still on, and gone off in the last tick read: no such part
    assert "after" not in reaction(_log(n), {"name": "no_data", "from_s": 8.0, "until_s": None, "inputs": []})
    assert "after" not in reaction(_log(n), NAN_8_TO_20, k_now=200) and "after" in reaction(_log(n), NAN_8_TO_20, k_now=201)


def test_flags_that_change_together_and_apart():
    n = 60
    trips = np.zeros((n, 6))
    trips[10:20, :] = 1.0               # all six in one tick with valid data, and all six cleared in one tick
    trips[30:, 3] = 1.0                 # a real protection: one flag
    trips[40:, 0:2] = 1.0               # two more, in one tick: three are set, not six
    view = _log(n, trips=trips, invalid=[0.0] * 50 + [1.0] * 10)
    from bms_core.report.reaction import _lamps
    lamps = _lamps(view)
    assert _told(lamps, 0) == [] and _told(lamps, 5) == []
    assert _told(lamps, 10) == [(FLAGS, True, "all six protection flags set")]            # no fail-safe output: the data is valid
    assert _told(lamps, 20) == [(FLAGS, False, "all six protection flags cleared")]
    assert _told(lamps, 30) == [("OCD", True, "OCD set")]
    assert _told(lamps, 40) == [("COV", True, "COV set"), ("CUV", True, "CUV set")]
    # the firmware reports no valid data from tick 50; its flags stay as they were: nothing about flags, only NO DATA
    assert _told(lamps, 50) == [("NO DATA", True, "the firmware reports no valid data (NO DATA)")]
    # the other three set with the fail-safe output: all six are set now, told as the fail-safe outputs
    trips[50:, :] = 1.0
    assert _told(_lamps(_log(n, trips=trips, invalid=[0.0] * 50 + [1.0] * 10)), 50) == [
        (FLAGS, True, "the fail-safe outputs: all six protection flags set"), ("NO DATA", True, "the firmware reports no valid data (NO DATA)")]


def test_the_status_board_keeps_its_rule():
    """The lamps of the picture hold their last valid state while the firmware gives no valid data: the six flags of a
    fail-safe output light no protection lamp there, and the flags that stay after the data is back do."""
    view = _fail_safe_log()
    during, after = _board(view, 150), _board(view, 205)
    assert during["no_data"][0] is True and [c for c, (on, _since) in during["protection"].items() if on] == []
    assert after["no_data"][0] is False
    assert sorted(c for c, (on, _since) in after["protection"].items() if on) == ["COV", "CUV", "OCC", "OCD", "OT", "UT"]
    assert round(after["protection"]["OCD"][1], 9) == 20.0 and TS == 0.1          # set since the first tick with valid data
