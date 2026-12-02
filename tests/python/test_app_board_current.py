"""Page ⑤: the board current of a closed-loop run, before the run and while it goes on (decision of the lead of
2026-11-24), headless with Streamlit AppTest. The engine is the stand-in of tests/python/test_app_source_panel.py.

Expectations:

* "Board current [mA]" starts at 0, and a run queued so has the pack it had (no key); a typed value goes into the pack
  of the queued scenario in amperes, and the page says what it means;
* with the MATLAB engine chosen and a board current typed the page warns before a run is queued that such a run is
  refused there;
* while a run in pieces of the Python engine goes on, the change panel has the field with the value the run has, and
  "Set the board current" writes the request; after the answer the change is a row of "Changes of this run", and the
  board current the run was queued with is a row of the scenario;
* the live picture of a run with a board current has the tap.
"""

from __future__ import annotations

import json

from bms_core.adapters.live import CHANGE_REQUEST, LIVE_CSV
from test_app_live import ADD, _button, _page, _start, _svg_pictures, _texts, _wait, ui_dir  # noqa: F401
from test_app_source_panel import MATLAB, PYTHON, _answer, _queued, _settings_again, _table, _widget, held  # noqa: F401

REFUSED_THERE = "The MATLAB engine does not draw it and refuses such a run"


def test_the_board_current_of_page_5_goes_into_the_pack_of_the_queued_run(ui_dir, held):  # noqa: F811
    at = _start()
    _button(at, ADD).click().run()
    _page(at, "⑤ Run")
    field = at.number_input(key="run_board_ma")
    assert field.label == "Board current [mA]" and field.value == 0.0 and REFUSED_THERE not in _texts(at.warning)
    call = _queued(at, held, engine=MATLAB)
    assert "board_current_a" not in call["spec"].pack                  # 0 declares nothing: the run it was
    next(b for b in at.button if b.label == "Stop").click().run()
    _wait(lambda: call.get("returned") is True)
    _wait(lambda: "Live: SCN-LOAD-CONSTANT-01" not in _texts(at.run().subheader), 30)
    _settings_again(at)
    at.number_input(key="run_board_ma").set_value(40.0).run()
    assert not at.exception, at.exception
    assert "The board draws 40 mA from the cells while the firmware holds its supply." in _texts(at.caption)
    assert REFUSED_THERE in _texts(at.warning)                         # the MATLAB engine is still chosen
    at.radio(key="run_engine").set_value(PYTHON).run()
    assert REFUSED_THERE not in _texts(at.warning)
    call = _queued(at, held)
    assert call["spec"].pack["board_current_a"] == 0.04 and call["kw"]["adapter"] == "python"
    # the run has its board current: the scenario row of the table, the field of the panel, the tap of the picture
    assert _table(at) == [("0.0", "Load · constant −25 A", "scenario"), ("0.0", "Board current · 40 mA", "scenario")]
    assert _widget(at.number_input, "source_board_ma_").value == 40.0
    (picture,) = _svg_pictures(at)
    assert ">board<" in picture and ">0 mA<" in picture                # the stand-in wrote one current: nothing is drawn yet
    request = call["out_dir"] / CHANGE_REQUEST
    _widget(at.number_input, "source_board_ma_").set_value(50.0).run()
    _widget(at.button, "source_board_apply_").click().run()
    assert not at.exception, at.exception
    assert json.loads(request.read_text(encoding="utf-8")) == {"seq": 1, "board_current_a": 0.05}
    at.run()
    assert _table(at)[2] == ("…", "Board current · 50 mA (waiting for the engine)", "you")
    _answer(call, seq=1, accepted=True, tick=61, t_s=6.1, board_current_a=0.05)
    with (call["out_dir"] / LIVE_CSV).open("a", encoding="utf-8") as fh:
        fh.write("6.1,3.9,3.8,-25.05,25,1,1,0,3.8,3.85,3.9,-25.05,-25\n")       # the pack gives the board its 50 mA too
    at.run()
    assert not at.exception, at.exception
    assert _table(at)[2] == ("6.1", "Board current · 50 mA", "you") and "**Changes of this run** · 1 made by hand" in _texts(at.markdown)
    (picture,) = _svg_pictures(at)
    assert ">50 mA<" in picture and 'data-through="board"' in picture
    assert _widget(at.number_input, "source_board_ma_").value == 50.0
    held.release()
    _wait(lambda: call.get("returned") is True)
