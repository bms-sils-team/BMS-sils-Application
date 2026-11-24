"""Page ⑤: the panel "What the firmware did about it" for a firmware that writes its fail-safe outputs, and after the
switch went off (bms_core/report/reaction.py), headless with Streamlit AppTest. The engine is the stand-in of
tests/python/test_app_source_panel.py; the test writes the rows an engine would log, with numbers made for the test.

Expectations:

* the six protection flags a firmware sets with its fail-safe output are one row of the panel, in the tick of the
  fault, and not six rows at the time the data comes back;
* after the switch went off the panel has a second table, "after | what happened then" (the time after the switch
  went off), with the flags clearing, the FETs coming on and the current coming back, and one sentence that says when
  the pack was back as it was; while the pack is not back, the sentence names what still differs.
"""

from __future__ import annotations

from bms_core.adapters.live import LIVE_CSV
from test_app_live import ADD, _button, _start, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import _answer, _queued, _widget, held  # noqa: F401

INVALID = 1 << 31                    # the fail-safe output of the firmware in the fault mask
FAIL_SAFE = INVALID | 0x3F           # with all six channel bits, as the DUT contract names the outputs of such a tick


def _table(at, column: str) -> list:
    frame = next(t.value for t in at.table if list(t.value.columns) == [column])
    return list(zip(frame.index, frame[column]))


def _log(call, rows: list) -> None:
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("".join(f"{t},3.9,3.8,{i},25,{ce},{de},{mask},3.8,3.85,3.9,{i},{i}\n" for t, i, ce, de, mask in rows))


def test_the_panel_names_the_fail_safe_outputs_once_and_goes_on_after_the_switch_went_off(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    _widget(at.button, "switch_no_data_").click().run()
    _answer(call, seq=1, accepted=True, tick=41, t_s=4.1, switch={"name": "no_data", "on": True})
    # the firmware answers in the tick of the fault with its fail-safe outputs: both FETs off and all six flags
    _log(call, [(4.1, -25, 0, 0, FAIL_SAFE), (4.2, 0, 0, 0, FAIL_SAFE), (6.0, 0, 0, 0, FAIL_SAFE)])
    at.run()
    assert not at.exception, at.exception
    assert _table(at, "what happened") == [("0.0 s", "CHG FET off"), ("0.0 s", "DSG FET off"),
                                           ("0.0 s", "the fail-safe outputs: all six protection flags set"),
                                           ("0.0 s", "the firmware reports no valid data (NO DATA)"), ("0.1 s", "the pack current is 0")]
    assert "After NaN was switched off" not in _texts(at.markdown)       # the switch is still on
    assert not [t for t in at.table if list(t.value.columns) == ["what happened then"]]

    # NaN off at 8.1 s. The data is back and the flags stay: OCC and OCD clear 1.0 s later, the other four 2.0 s later
    _widget(at.button, "switch_no_data_").click().run()
    _answer(call, seq=2, accepted=True, tick=81, t_s=8.1, switch={"name": "no_data", "on": False})
    _log(call, [(8.0, 0, 0, 0, FAIL_SAFE), (8.1, 0, 0, 0, 0x3F), (9.1, 0, 0, 0, 0x33), (10.1, 0, 0, 0, 0)])
    at.run()
    assert not at.exception, at.exception
    assert "**NaN from 4.1 s to 8.1 s**, while the pack gave 25.0 A" in _texts(at.markdown)
    assert _table(at, "what happened")[-2:] == [("4.0 s", "the firmware has valid data again"), ("4.0 s", "NaN switched off")]
    assert len(_table(at, "what happened")) == 7                         # no six rows of protections at the time the data came back
    assert "After NaN was switched off" in _texts(at.markdown)
    assert _table(at, "what happened then") == [("1.0 s", "OCC cleared"), ("1.0 s", "OCD cleared"), ("2.0 s", "COV cleared"),
                                                ("2.0 s", "CUV cleared"), ("2.0 s", "OT cleared"), ("2.0 s", "UT cleared")]
    assert ("2.0 s after the switch went off the pack is not back as it was before the fault: CHG FET off, DSG FET off, the pack "
            "carries no current.") in _texts(at.caption)

    # the FETs come on 3.0 s after the switch went off and the current a tick later: the pack is back as it was
    _log(call, [(11.1, 0, 1, 1, 0), (11.2, -25, 1, 1, 0), (12.0, -25, 1, 1, 0)])
    at.run()
    assert not at.exception, at.exception
    assert _table(at, "what happened then")[-3:] == [("3.0 s", "CHG FET on"), ("3.0 s", "DSG FET on"), ("3.1 s", "the pack gives 25.0 A again")]
    assert "The pack is back as it was before the fault 3.1 s after the switch went off." in _texts(at.caption)
    assert "is not back as it was" not in _texts(at.caption)
    held.release()
    _wait(lambda: call.get("returned") is True)
