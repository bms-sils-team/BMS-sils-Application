"""A layout file of the layout editor of the pack repository and its thermal network on page ① (bms_core/pack_host.py,
bms_core/pack_thermal.py), headless with Streamlit AppTest.

Expectations:

* without a file the page says what the section is for and changes nothing;
* the layout file of the pack's size is read and checked, said to hold the contract, and drawn; a layout of another
  pack size or with a field the contract does not allow is refused with the reason;
* with its thermal network the page shows the steady state for the heat and the ambient it is given; a network of
  another layout is refused;
* none of it reaches the pack section of a run: a run does not use layout files yet.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
FIXTURES = ROOT / "tests" / "fixtures" / "pack_layout"


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


@pytest.fixture
def ui_dir(tmp_path, monkeypatch):
    d = tmp_path / "ui"
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(d))
    return d


def _page1() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("① Pack & cell").run()
    assert not at.exception, at.exception
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    return at


def _upload(at, key: str, name: str, data: bytes):
    at.file_uploader(key=key).set_value((name, data, "application/json")).run()
    assert not at.exception, at.exception
    return at


def _pack_of_the_page(at) -> dict:
    return json.loads(json.dumps(at.session_state["pack"]))


def test_a_layout_file_of_the_pack_is_read_checked_and_drawn(ui_dir, monkeypatch):
    from bms_core import pack_thermal

    drawn: list[tuple] = []
    real = pack_thermal.layout_file_png

    def layout_file_png(header, *, temperatures_c=None, title=""):
        drawn.append((header["ns"], header["np"], len(header["cells"]), temperatures_c))
        return real(header, temperatures_c=temperatures_c, title=title)

    monkeypatch.setattr(pack_thermal, "layout_file_png", layout_file_png)
    at = _page1()
    assert "Layout file of the layout editor (pack repository)" in _texts(at.markdown)
    assert "A run does not use them yet" in _texts(at.caption)
    before = _pack_of_the_page(at)
    name = "3s4p_grid.layout.json"
    _upload(at, "pack_layout_file", name, (FIXTURES / name).read_bytes())
    ok = _texts(at.success)
    assert f"{name}: 3S4P, 12 cells, 2 sensor(s); every rule of the layout contract holds. SHA-256 d26cb13c1b73..." in ok
    assert drawn and drawn[-1] == (3, 4, 12, None)                     # drawn by group: no thermal network given
    assert at.session_state["pack_layout_upload"] == {"layout": {"file": name, "sha256":
                                                                  "d26cb13c1b735199dc02e91bdfbe19e94d66ebd7657ef55b4fe6300ecef58991"},
                                                       "network": None}
    assert _pack_of_the_page(at) == before                              # the pack section of a run stays as it was


def test_a_thermal_network_shows_its_steady_state(ui_dir):
    at = _page1()
    _upload(at, "pack_layout_file", "3s4p_grid.layout.json", (FIXTURES / "3s4p_grid.layout.json").read_bytes())
    _upload(at, "pack_thermal_network_file", "3s4p_grid.thermal.json", (FIXTURES / "3s4p_grid.thermal.json").read_bytes())
    captions = _texts(at.caption)
    assert ("3s4p_grid.thermal.json: thermal mass 67.1472 J/K per cell, 29 heat path(s) between cells, base plate no, "
            "parameters priors. Steady state with 1 W in every cell at 25 °C: 34.1 to 38.7 °C.") in captions
    at.number_input(key="pack_layout_heat").set_value(2.0).run()
    assert "Steady state with 2 W in every cell at 25 °C: 43.1 to 52.4 °C." in _texts(at.caption)
    assert at.session_state["pack_layout_upload"]["network"]["file"] == "3s4p_grid.thermal.json"
    # the network of another layout is refused, with the layout it was computed for
    _upload(at, "pack_thermal_network_file", "4s3p_staggered.thermal.json", (FIXTURES / "4s3p_staggered.thermal.json").read_bytes())
    assert "Thermal network file: the thermal network is for 4S3P, the pack is 3S4P." in _texts(at.error)
    assert at.session_state["pack_layout_upload"]["network"] is None


def test_a_layout_of_another_pack_or_against_the_contract_is_refused(ui_dir):
    at = _page1()
    _upload(at, "pack_layout_file", "4s3p_staggered.layout.json", (FIXTURES / "4s3p_staggered.layout.json").read_bytes())
    errors = _texts(at.error)
    assert "Layout file: the layout is for 4S3P, the pack is 3S4P." in errors
    assert "pack_layout_upload" not in at.session_state
    header = json.loads((FIXTURES / "3s4p_grid.layout.json").read_text(encoding="utf-8"))
    header["cells"][0]["note"] = "x"
    _upload(at, "pack_layout_file", "odd.layout.json", (json.dumps(header, indent=2) + "\n").encode("utf-8"))
    assert "Layout file: cells/0: Additional properties are not allowed ('note' was unexpected)." in _texts(at.error)
    _upload(at, "pack_layout_file", "bom.layout.json", b"\xef\xbb\xbf{}")
    assert "Not read: bom.layout.json starts with a byte-order mark; a layout file is UTF-8 without one." in _texts(at.error)
