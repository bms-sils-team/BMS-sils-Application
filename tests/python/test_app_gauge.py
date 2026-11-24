"""The data flash export of a gauge IC on page ③ (bms_core/gauge_gg.py), headless with Streamlit AppTest.

Expectations:

* nothing changes until a file is chosen; the test file of the example maps onto the configuration derived from the
  requirement set, slot by slot, and the page says that every slot equals it;
* "Use these settings" makes them the DUT configuration of the session, marked as coming from that file, and the run
  page then runs with it;
* an uploaded file whose CUV threshold is not the required one is shown with the slot that differs, and a file in
  another unit than the mapping expects is refused with the reason and changes nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
EXAMPLE = ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"
BASE = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
PAGE = "③ Requirements & thresholds"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _page3() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value(PAGE).run()
    assert not at.exception, at.exception
    return at


def test_the_test_file_of_the_example_is_the_recommended_configuration(ui_dir):
    at = _page3()
    assert "No file chosen." in _texts(at.caption)
    before = dict(at.session_state["dut_params"])
    assert before["thresholds"] == BASE["thresholds"] and "gauge_file" not in before
    at.checkbox(key="gauge_example").check().run()
    assert not at.exception, at.exception
    assert "m50t_3s4p_test.gg.csv: 32 rows, 20 of 24 slots from the file, 4 from REQSET-M50T-3S4P-V0." in _texts(at.caption)
    assert "Every slot equals the configuration derived from REQSET-M50T-3S4P-V0 at these conditions." in _texts(at.success)
    table = next(d.value for d in at.dataframe if "row of the file" in d.value.columns)
    assert len(table) == 24 and list(table["slot"])[:2] == ["COV trip", "COV recovery"]
    assert sorted(table[table["from"] == "base"]["slot"]) == ["COV recovery delay", "CUV recovery delay", "OT recovery delay",
                                                              "UT recovery delay"]
    assert at.session_state["dut_params"] == before                       # looking at a file changes nothing
    next(b for b in at.button if b.label == "Use these settings as the DUT configuration").click().run()
    assert not at.exception, at.exception
    now = at.session_state["dut_params"]
    assert now["thresholds"] == BASE["thresholds"] and now["delays"] == BASE["delays"]
    assert now["gauge_file"]["file"] == "m50t_3s4p_test.gg.csv" and now["gauge_file"]["slots_from_file"] == 20
    assert "edited_in_ui" in now
    saved = json.loads((ui_dir / "dut_params_ui.json").read_text(encoding="utf-8"))
    assert saved["gauge_file"] == now["gauge_file"]
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert "DUT config: edited in UI" in _texts(at.caption)


def _upload(at, text: str, name: str = "pack.gg.csv"):
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    at.file_uploader(key="gauge_file").set_value((name, text.encode("utf-8"), "text/csv")).run()
    assert not at.exception, at.exception
    return at


def test_an_uploaded_file_shows_the_slot_that_differs(ui_dir):
    text = EXAMPLE.read_text(encoding="utf-8").replace('"Protections","CUV","Threshold","2500","mV"',
                                                       '"Protections","CUV","Threshold","2600","mV"')
    at = _upload(_page3(), text)
    assert "1 slot(s) differ from the configuration derived from REQSET-M50T-3S4P-V0: CUV trip 2.6 V (requirement set 2.5)" \
        in _texts(at.warning)
    next(b for b in at.button if b.label == "Use these settings as the DUT configuration").click().run()
    assert at.session_state["dut_params"]["thresholds"][2] == 2.6
    assert at.session_state["dut_params"]["gauge_file"]["file"] == "pack.gg.csv"


def test_an_uploaded_file_with_inconsistent_or_unusable_settings(ui_dir):
    text = EXAMPLE.read_text(encoding="utf-8")
    at = _upload(_page3(), text.replace('"Protections","CUV","Threshold","2500","mV"', '"Protections","CUV","Threshold","2800","mV"'))
    assert "Inconsistent settings: CUV: the recovery threshold 2.7 V is not above the trip threshold 2.8 V" in _texts(at.error)
    before = dict(at.session_state["dut_params"])
    at = _upload(at, text.replace('"Protections","CUV","Threshold","2500","mV"', '"Protections","CUV","Threshold","2.5","V"'), "volts.gg.csv")
    assert "Not used: Protections / CUV / Threshold (line 10) is given in 'V', the mapping expects mV." in _texts(at.error)
    assert not [b for b in at.button if b.label == "Use these settings as the DUT configuration"]
    assert at.session_state["dut_params"] == before


def test_an_uploaded_file_with_a_recovery_by_a_current_in_the_other_direction(ui_dir):
    """The recovery thresholds of the two over-current protections as the manual of the family has them by default:
    no error, a warning for each that says what the virtual gauge and what the example firmware do with it, and the
    settings can be used as they are."""
    text = EXAMPLE.read_text(encoding="utf-8")
    for old, new in (('"Protections","OCC","Recovery Threshold","1000","mA"', '"Protections","OCC","Recovery Threshold","-200","mA"'),
                     ('"Protections","OCD","Recovery Threshold","-1000","mA"', '"Protections","OCD","Recovery Threshold","200","mA"')):
        assert old in text
        text = text.replace(old, new)
    at = _upload(_page3(), text)
    warnings = _texts(at.warning)
    assert "Recovery by a current in the other direction: OCC: the recovery threshold -0.2 A is a discharge current" in warnings
    assert "Recovery by a current in the other direction: OCD: the recovery threshold 0.2 A is a charge current" in warnings
    assert "The virtual gauge takes it, as the IC does; firmware with the configuration check of the example firmware answers it" in warnings
    assert "Inconsistent settings" not in _texts(at.error) and "current in the other direction" not in _texts(at.caption)
    next(b for b in at.button if b.label == "Use these settings as the DUT configuration").click().run()
    assert at.session_state["dut_params"]["thresholds"][4:8] == [12.22, -0.2, -26.19, 0.2]
