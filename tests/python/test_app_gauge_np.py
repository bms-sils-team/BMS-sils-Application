"""Page ③ for a pack whose parallel count the requirement set does not cover: the settings file of the gauge supplies
the DUT configuration (2026-11-27; core: tests/python/test_gauge_np.py), headless with Streamlit AppTest.

Expectations:

* without a file such a pack is blocked as before, with the reason per channel, and the message now names the way
  out; the section "Gauge IC settings (.gg.csv)" is offered all the same;
* the test file of the example at Np 2: every slot the set states equals it, the over-current settings come from the
  file alone and the page says that no requirement judges them, and the capacity of the file (a 4P pack) is named as
  not that of this pack;
* "Use these settings" makes them the DUT configuration of this pack: page ⑤ is no longer blocked, and its box says
  which channels are not judged;
* a pack the set covers reads as before: no such line on page ⑤, no such sentence on page ③.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
BASE = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
NATIVE = "native v2 example (dut/examples/protection_v2)"
HEAD = "**What the queue will run**"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def _page(at, page: str):
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, f"{page}: {at.exception}"
    return at


def _box(at) -> str:
    marks = [str(m.value) for m in at.markdown]
    assert HEAD in marks
    return "\n".join(marks[marks.index(HEAD):])


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _start(np_cells: int) -> AppTest:
    from bms_core.scenarios import ScenarioSpec

    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = NATIVE
    at.session_state["selected_specs"] = [ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml")]
    at.run()
    assert not at.exception, at.exception
    next(n for n in at.number_input if n.label == "Np (parallel cells)").set_value(np_cells).run()
    assert not at.exception, at.exception
    return at


def test_the_gauge_file_supplies_the_configuration_of_a_pack_the_set_does_not_cover(ui_dir):
    at = _page(_start(2), "③ Requirements & thresholds")
    blocked = _texts(at.warning)
    assert "Runs are blocked" in blocked and "no OCC trip requirement applies at Np 2, 25 °C" in blocked
    assert "A pack with a gauge IC can take its configuration from the settings file of the gauge instead" in blocked
    assert at.session_state["dut_params"] is None
    assert "No file chosen." in _texts(at.caption)                          # the section is offered without a configuration
    at.checkbox(key="gauge_example").check().run()
    assert not at.exception, at.exception
    assert "m50t_3s4p_test.gg.csv: 32 rows, 20 of 24 slots from the file, 4 from REQSET-M50T-3S4P-V0." in _texts(at.caption)
    info = _texts(at.info)
    assert "REQSET-M50T-3S4P-V0 states no single OCC and no single OCD trip requirement for Np 2 at 25 °C." in info
    assert "no requirement judges those channels at these conditions" in info and "NOT_APPLICABLE" in info
    assert "Every slot that REQSET-M50T-3S4P-V0 states at these conditions equals the configuration derived from it." in _texts(at.success)
    assert "Capacity: A pack with 2 cells in parallel of 4.86 Ah has 9720 mAh, within the largest Design Capacity" in _texts(at.caption)
    assert "Check that the export belongs to this pack." in _texts(at.warning)       # the test file is that of a 4P pack
    assert at.session_state["dut_params"] is None                          # looking at a file changes nothing
    next(b for b in at.button if b.label == "Use these settings as the DUT configuration").click().run()
    assert not at.exception, at.exception
    now = at.session_state["dut_params"]
    assert now["thresholds"] == BASE["thresholds"] and now["delays"] == BASE["delays"] and None not in now["thresholds"]
    assert now["gauge_file"]["channels_without_requirement"] == ["OCC", "OCD"] and "missing" not in now
    assert now["derived_from"]["np"] == 2 and sorted(now["derived_from"]["requirements"]) == ["COV", "CUV", "OT", "UT"]
    note = at.session_state["dut_params_note"]                             # no longer "none can be derived"
    assert note.startswith("DUT configuration from the gauge file m50t_3s4p_test.gg.csv for Np 2 at 25 °C")
    assert "those channels run with the settings of the file and without a verdict" in note
    assert "Runs are blocked" not in _texts(at.warning) and note in _texts(at.info)
    saved = json.loads((ui_dir / "dut_params_ui.json").read_text(encoding="utf-8"))
    assert saved["gauge_file"] == now["gauge_file"]

    _page(at, "⑤ Run")
    assert "Runs are blocked" not in _texts(at.error)
    assert at.session_state["dut_params"] == now                           # the configuration stays with this pack
    box = _box(at)
    assert ("- Not judged for this pack: OCC, OCD (REQSET-M50T-3S4P-V0 has no trip requirement for them at Np 2, 25 °C; "
            "the DUT runs with its own settings there)") in box


def test_without_a_file_such_a_pack_stays_blocked(ui_dir):
    at = _page(_start(3), "⑤ Run")
    errors = _texts(at.error)
    assert "Runs are blocked" in errors and "no OCD trip requirement applies at Np 3, 25 °C" in errors
    assert next(b for b in at.button if b.label == "Queue closed-loop selection").disabled


def test_a_pack_the_set_covers_reads_as_before(ui_dir):
    at = _page(_start(4), "③ Requirements & thresholds")
    at.checkbox(key="gauge_example").check().run()
    assert not at.exception, at.exception
    assert "Every slot equals the configuration derived from REQSET-M50T-3S4P-V0 at these conditions." in _texts(at.success)
    assert "states no single" not in _texts(at.info)
    assert "Check that the export belongs to this pack." not in _texts(at.warning)
    _page(at, "⑤ Run")
    assert "Not judged for this pack" not in _box(at)
