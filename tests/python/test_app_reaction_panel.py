"""Pages ⑤ and ⑥: the panel "What the firmware did about it" (sample approved by the lead on 2026-11-24), headless
with Streamlit AppTest. The engine is the stand-in of tests/python/test_app_source_panel.py; the test writes the rows
an engine would log.

Expectations:

* a run without a fault switch has no such panel;
* after NaN went on and while nothing has changed, the panel says so as a warning, with the current and the time,
  names the switch and what the pack was doing, and says what the requirement set of the session asks for;
* once the log shows the reaction, the panel lists every change with the time after the fault and names when the
  current path was opened; the warning is gone;
* page ⑥ shows the panel of a saved run whose scenario carries a fault, read from its logs, with the sentence about the
  verdict of a run that has ended.
"""

from __future__ import annotations

import json

from bms_core.adapters.live import LIVE_CSV
from test_app_diode_caption import _finished_run
from test_app_live import ADD, APP, AppTest, _button, _page, _start, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import _answer, _queued, _widget, held  # noqa: F401
from test_app_live import _details  # noqa: E402  page ⑥ folds under its verdict summary

TITLE = "**What the firmware did about it**"
ASKED = ("Asked for: REQ-FS-INPUT-01 (Invalid input, configuration or state forces a fail-safe tick); REQ-FS-AFTER-01 (Behaviour "
         "after an invalid tick; left open in this set).")
INVALID = 1 << 31                    # the fail-safe output of the firmware in the fault mask


def _rows(at) -> list:
    """The rows of the panel: [(after, what happened)]."""
    frame = next(t.value for t in at.table if list(t.value.columns) == ["what happened"])
    return list(zip(frame.index, frame["what happened"]))


def _log(call, rows: list) -> None:
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("".join(f"{t},3.9,3.8,{i},25,{ce},{de},{mask},3.8,3.85,3.9,{i},{i}\n" for t, i, ce, de, mask in rows))


def test_the_panel_says_what_the_log_shows_after_a_switch_went_on(ui_dir, held, tmp_path):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    call = _queued(at, held)
    assert TITLE not in _texts(at.markdown)                           # no switch: nothing to say
    _widget(at.button, "switch_no_data_").click().run()
    _answer(call, seq=1, accepted=True, tick=41, t_s=4.1, switch={"name": "no_data", "on": True})
    _log(call, [(4.1, -25, 1, 1, 0), (4.6, -25, 1, 1, 0), (5.1, -25, 1, 1, 0)])       # one second on, and nothing has changed
    at.run()
    assert not at.exception, at.exception
    assert TITLE in _texts(at.markdown) and "**NaN from 4.1 s**, while the pack gave 25.0 A" in _texts(at.markdown)
    assert "No reaction so far: both FETs are as they were and the pack gives 25.0 A, 1.0 s after the fault." in _texts(at.warning)
    assert ASKED in _texts(at.caption) and "No verdict while the run goes on: the verdict is that of the judged run on page ⑥." in _texts(at.caption)
    assert not [t for t in at.table if list(t.value.columns) == ["what happened"]]                    # no change: no row
    # the firmware answers 5.0 s after the fault: both FETs off and its fail-safe output; the current is gone a tick later
    _log(call, [(9.0, -25, 1, 1, 0), (9.1, -25, 0, 0, INVALID), (9.2, 0, 0, 0, INVALID), (12.0, 0, 0, 0, INVALID)])
    at.run()
    assert not at.exception, at.exception
    assert _rows(at) == [("5.0 s", "CHG FET off"), ("5.0 s", "DSG FET off"), ("5.0 s", "the firmware reports no valid data (NO DATA)"),
                         ("5.1 s", "the pack current is 0")]
    assert "The current path was opened 5.0 s after the fault: the DSG FET went off (and the CHG FET too)." in _texts(at.info)
    assert "No reaction so far" not in _texts(at.warning) and "**NaN from 4.1 s**, while the pack gave 25.0 A" in _texts(at.markdown)
    held.release()
    _wait(lambda: call.get("returned") is True)
    # page ⑥: a saved run whose scenario has the fault written into it (one input, from 2.0 s), read from its logs
    run = _finished_run(tmp_path / "RUN-20261110-0009", diode_current=True, pack={})
    record = json.loads((run / "run_record.json").read_text(encoding="utf-8"))
    record["scenario"]["faults"] = [{"signal": "vmin", "type": "nan_dropout", "t0_s": 2.0, "t1_s": 30.0, "value": 0.0}]
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    page = AppTest.from_file(str(APP), default_timeout=180)
    page.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    page.run()
    _page(page, "⑥ Results")
    page.text_input(key="results_path").set_value(str(run)).run()
    _details(page)                       # page ⑥ folds what stands under the verdict summary (2026-12-03)
    assert not page.exception, page.exception
    assert TITLE in _texts(page.markdown)
    assert "**NaN on the smallest group voltage from 2.0 s**, while the pack gave 5.0 A" in _texts(page.markdown)
    assert ("0.0 s", "CHG FET off") in _rows(page)
    assert "The pack still gives 5.0 A " in _texts(page.info) and "the CHG FET went off 0.0 s after it." in _texts(page.info)
    assert ASKED + " The verdict is that of the judged run: the table of its checks." in _texts(page.caption)
    # the same run without the fault in its scenario has no panel
    record["scenario"]["faults"] = []
    (run / "run_record.json").write_text(json.dumps(record), encoding="utf-8")
    page.run()
    assert TITLE not in _texts(page.markdown)
