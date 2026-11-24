"""A drafted adapter that builds with the platform's virtual AFE on page ② (dut/parts/virtual_afe), headless with
Streamlit AppTest.

No test calls a model: the backend of the page is replaced by the prepared answer of
tests/python/test_adapter_afe_part.py (made-up host firmware for an invented AFE, with one line an MCU compiler lets
pass). Expectations:

* the draft is shown as what it is: the virtual AFE measures and obeys, the protections of an AFE in hardware are not
  modelled, and its register table is the front of an AFE, not of a gauge IC;
* the page says the compiler warnings in the firmware's own files, which the build of an adapter counts instead of
  refusing, with the draft and with the approved build;
* the approved build is what the runs use, and the closed loop finds the firmware folder through the adapter record.

Builds need MSVC x64; without it these tests are skipped."""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

from bms_core import adapter_ai as aa  # noqa: E402
from bms_core import tier_b  # noqa: E402
from test_adapter_afe_part import _draft, _firmware  # noqa: E402
from test_app_adapter import Canned, _attached, _button, _sha12, _texts, msvc, ui  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[2]
WARNED = "The firmware's own files gave 1 compiler warning (C4244 x1; example_fw.c 1)."


def test_a_draft_with_the_virtual_afe_is_shown_as_what_it_is(tmp_path, ui, msvc, monkeypatch):  # noqa: F811
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, _firmware(tmp_path))
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    record = fw["adapter"]["record"]
    assert record["status"] == "draft_built", record["reason"]
    assert aa.uses_virtual_afe(record) and record["build"]["firmware_warnings"]["warnings"] == 1
    info = _texts(at.info)
    assert "Built with platform code, not with a model the adapter wrote: virtual_afe." in info
    assert "The virtual AFE measures and obeys" in info and "it decides nothing" in info
    assert "(over-voltage, under-voltage, over-current, short circuit) are not modelled" in info
    assert "The virtual gauge runs the six channel protections" not in info
    assert "**Register front of the AFE: 3 register(s)**" in _texts(at.markdown)
    assert "**Register front of the gauge IC" not in _texts(at.markdown)
    caption = _texts(at.caption)
    assert "The platform's virtual AFE has no register map." in caption
    assert "a bit that reports a protection of the IC itself reads as inactive" in caption
    # the caption asks to read every row against its document: the rows are on the page
    table = next(d.value for d in at.dataframe if "answered_from" in d.value.columns)
    assert list(table["register"]) == ["0x00", "0x01", "0x10"] and list(table["name"])[:2] == ["STATUS", "FET_CTRL"]
    assert "Gauge settings:" not in caption                    # nothing of a gauge applies to this adapter
    # the firmware's own warning is counted and said, with the draft
    assert WARNED in info and "they are counted and do not stop the build" in info

    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    b = fw["build"]
    assert b["status"] == "ok" and b["adapter"]["approved_by"] == "Kim Lead"
    assert b["record"]["warn_only"]["warnings"] == 1 and b["record"]["warn_only"]["by_code"] == {"C4244": 1}
    assert WARNED in _texts(at.info)
    # the descriptor the closed loop gets carries no word of the rule; the adapter record vouches for the folder
    assert "warn_only" not in b["descriptor"]
    sources = [Path(s) if Path(s).is_absolute() else ROOT / s for s in b["descriptor"]["sources"]]
    folder = tier_b.adapter_firmware_folder(sources)
    assert folder is not None and Path(folder) == Path(fw["adapter"]["record"]["firmware"]["folder"])
    assert any(Path(s).name == "virtual_afe_core.c" for s in b["descriptor"]["sources"])
