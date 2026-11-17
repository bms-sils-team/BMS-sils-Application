"""The data flash of the virtual gauge on pages ③ and ② (bms_core/gauge_gg.py: flash_constants;
bms_core/adapter_ai.py: gauge_build), headless with Streamlit AppTest. No test calls a model.

A gauge export holds more than the thresholds and delays of the DUT configuration: the flags, the charge termination,
the permanent failures, the shutdown by command, the cell count and the capacity are build constants of the virtual
gauge. Expectations:

* page ③ shows them next to the slots of the DUT configuration, each with the row of the file or the value of the
  gauge's header, and says when the cell count of the file is not the one of the pack of page ①;
* a row the gauge cannot take refuses the whole file, as a row of the DUT configuration in another unit does;
* "Use these settings" also keeps the export for the builds with a virtual gauge, the page says which export is in
  use, and "Stop using" ends it;
* an approved adapter that builds with the virtual gauge of the platform is built again with the data flash, in
  either order (the export first or the approval first): pages ② and ⑤ name the export, the adapter and its
  approval stay as they are, and after "Stop using" the runs use the approved build again;
* an adapter without the virtual gauge keeps its approved build.

The builds need MSVC x64; without it those tests are skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

from bms_core import adapter_ai as aa  # noqa: E402
from test_adapter_platform_parts import _draft as _gauge_draft  # noqa: E402
from test_adapter_platform_parts import _firmware  # noqa: E402
from test_app_adapter import Canned, _attached, _button, _draft, _sha12, _team_folder, _texts, msvc, ui  # noqa: E402,F401
from test_app_gauge import EXAMPLE, PAGE, _page3, _upload, ui_dir  # noqa: E402,F401
from test_gauge_flash import DEFINES, ROWS, TOP  # noqa: E402

EXPORT = TOP + "".join(f'"{c}","{s}","{n}","{v}","{u}"\n' for c, s, n, v, u in ROWS)
USE = "Use these settings as the DUT configuration"
STOP = "Stop using the data flash of this file"


def _flash_table(at):
    return next(d.value for d in at.dataframe if "constant" in d.value.columns)


# ------------------------------------------------------------------------------------------- page ③ alone
def test_the_page_shows_the_values_of_the_gauge_with_where_each_comes_from(ui_dir):
    at = _page3()
    assert not [d for d in at.dataframe if "constant" in d.value.columns]            # nothing before a file is chosen
    at.checkbox(key="gauge_example").check().run()
    assert not at.exception, at.exception
    assert "Data flash of the virtual gauge: 2 of 33 values from the file." in _texts(at.markdown)
    table = _flash_table(at)
    assert len(table) == 33 and list(table["constant"])[:3] == ["VGAUGE_DESIGN_CAPACITY_MAH", "VGAUGE_SHUTDOWN_VOLTAGE_MV",
                                                                "VGAUGE_SERIES_CELLS"]
    assert sorted(table[table["from"] == "data flash"]["constant"]) == ["VGAUGE_DESIGN_CAPACITY_MAH", "VGAUGE_SHUTDOWN_VOLTAGE_MV"]
    row = table[table["constant"] == "VGAUGE_SHUTDOWN_VOLTAGE_MV"].iloc[0]
    assert (row["value"], row["unit"], row["header"]) == ("2700", "mV", "2700")
    assert row["row of the file"] == "line 8: Shutdown / Shutdown Voltage = 2700 mV"
    word = table[table["constant"] == "VGAUGE_SOC_FLAG_CONFIG_A"].iloc[0]
    assert (word["value"], word["from"], word["row of the file"]) == ("0x0C8C", "header", "")
    assert not [w for w in _texts(at.warning).splitlines() if "cells in series" in w]
    assert at.session_state["gauge_flash"] is None and "Data flash in use" not in _texts(at.info)


def test_using_the_settings_keeps_the_export_for_the_builds_and_stop_ends_it(ui_dir):
    at = _page3()
    at.checkbox(key="gauge_example").check().run()
    _button(at, USE).click().run()
    assert not at.exception, at.exception
    used = at.session_state["gauge_flash"]
    assert (used["name"], used["from_file"], used["items"]) == ("m50t_3s4p_test.gg.csv", 2, 33)
    assert used["text"] == EXAMPLE.read_text(encoding="utf-8") and used["sha256"] == at.session_state["dut_params"]["gauge_file"]["sha256"]
    shown = _texts(at.info)
    assert "Data flash in use: m50t_3s4p_test.gg.csv (2 of 33 values of the virtual gauge from the file)." in shown
    assert "No build uses it yet: it acts in an adapter of page ② that builds with the virtual gauge of the platform" in shown
    _button(at, STOP).click().run()
    assert not at.exception, at.exception
    assert at.session_state["gauge_flash"] is None and "Data flash in use" not in _texts(at.info)
    assert at.session_state["dut_params"]["gauge_file"]["file"] == "m50t_3s4p_test.gg.csv"      # the DUT configuration stays


def test_an_uploaded_export_shows_its_values_and_a_cell_count_that_is_not_the_packs(ui_dir):
    at = _upload(_page3(), EXAMPLE.read_text(encoding="utf-8").rstrip("\n") + "\n" + "".join(
        f'"{c}","{s}","{n}","{v}","{u}"\n' for c, s, n, v, u in ROWS if n != "Design Capacity mAh"))
    assert "Data flash of the virtual gauge: 12 of 33 values from the file." in _texts(at.markdown)
    table = _flash_table(at)
    values = dict(zip(table["constant"], table["value"]))
    assert values["VGAUGE_SERIES_CELLS"] == "4" and values["VGAUGE_SHIP_DELAY_S"] == "5" and values["VGAUGE_PF_ENABLE"] == "1"
    pf = table[table["constant"] == "VGAUGE_PF_ENABLE"].iloc[0]["row of the file"]
    assert "Manufacturing / Mfg Status init = 0058 hex" in pf and "Permanent Failure / Enabled PF A = 03 hex" in pf
    assert ("The file sets the gauge to 4 cells in series (DA Configuration), the pack of page ① has 3." in _texts(at.warning))


def test_a_row_the_gauge_cannot_take_refuses_the_file(ui_dir):
    at = _page3()
    before = dict(at.session_state["dut_params"])
    text = EXAMPLE.read_text(encoding="utf-8").rstrip("\n")
    at = _upload(at, text + '\n"Power","Ship","Delay","255","s"\n', "long.gg.csv")
    line = len(text.split("\n")) + 1
    assert (f"Not used: Power / Ship / Delay (line {line}) is 255 s, outside the range of the parameter (0 to 254 s)."
            in _texts(at.error))
    assert not [b for b in at.button if b.label == USE]
    assert at.session_state["dut_params"] == before and at.session_state["gauge_flash"] is None


# ------------------------------------------------------------------------------------------- with an approved adapter
def _approved(tmp_path, monkeypatch, draft=None, folder: Path | None = None):
    """Page ② with a team copy whose drafted adapter (a prepared answer) is approved by a person."""
    backend = Canned([draft or _gauge_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, folder or _firmware(tmp_path))
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    assert at.session_state["team_fw"]["adapter"]["record"]["status"] == "draft_built", at.session_state["team_fw"]["adapter"]
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    return at


def _use_export(at, text: str = EXPORT, name: str = "pack.gg.csv"):
    at.sidebar.radio[0].set_value(PAGE).run()
    at = _upload(at, text, name)
    _button(at, USE).click().run()
    assert not at.exception, at.exception
    return at


def test_an_approved_adapter_with_the_virtual_gauge_is_built_again_with_the_data_flash(tmp_path, ui, msvc, monkeypatch):
    at = _approved(tmp_path, monkeypatch)
    fw = at.session_state["team_fw"]
    approved = dict(fw["build"])
    assert approved["dll"] == fw["approved_build"]["dll"] and "gauge_flash" not in approved
    assert approved["adapter"]["approved_by"] == "Kim Lead" and Path(approved["dll"]).parent.name.startswith("adapter-")
    record_before = (Path(fw["folder"]) / "adapter_ai" / aa.RECORD_NAME).read_bytes()

    at = _use_export(at)
    fw = at.session_state["team_fw"]
    b = fw["build"]
    assert b["status"] == "ok" and b["gauge_flash"]["file"] == "pack.gg.csv"
    assert (b["gauge_flash"]["from_file"], b["gauge_flash"]["from_header"]) == (11, 22)
    assert b["adapter"]["approved_by"] == "Kim Lead" and fw["approved_build"]["dll"] == approved["dll"]
    dll = Path(b["dll"])
    assert dll.is_file() and dll.parent.name.startswith("build_gauge_") and dll.parent.parent == Path(fw["folder"]) / "adapter_ai"
    assert aa.adapter_of(dll)["matches_dll"] is True and aa.adapter_of(dll)["gauge_flash"]["defines"] == DEFINES
    assert Path(b["descriptor"]["sources"][-1]).name == "virtual_gauge_flash.c" and b["descriptor"]["include_dirs"][-1] == "dut/interface"
    assert not any(Path(s).name == "virtual_gauge.c" for s in b["descriptor"]["sources"])
    assert (Path(fw["folder"]) / "adapter_ai" / aa.RECORD_NAME).read_bytes() == record_before, "the approval is not written again"
    assert "Data flash in use: pack.gg.csv (11 of 33 values of the virtual gauge from the file). The adapter build of page ② is " \
           "built with it." in _texts(at.info)

    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    shown = _texts(at.info)
    assert "The runs use the build with the adapter approved by Kim Lead" in shown
    assert "Its virtual gauge is built with the data flash of pack.gg.csv (page ③): 11 value(s) from the file, 22 of the gauge's header." in shown
    at.sidebar.radio[0].set_value("④ Scenarios").run()
    _button(at, "Generate from the requirement set").click().run()
    at.sidebar.radio[0].set_value("⑤ Run").run()
    assert not at.exception, at.exception
    assert "approved by Kim Lead" in _texts(at.info)
    assert ("The virtual gauge of this build takes 11 value(s) of its data flash from the gauge export pack.gg.csv; the build "
            "was made with them after the approval of the adapter.") in _texts(at.info)
    assert "The virtual gauge of this DUT is built with the data flash of pack.gg.csv: 11 value(s) from the file" in _texts(at.caption)
    assert not [w for w in at.warning if "No run is started" in str(w.value) or "cannot judge" in str(w.value)]

    at.sidebar.radio[0].set_value(PAGE).run()
    _button(at, STOP).click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    assert fw["build"]["dll"] == approved["dll"] and "gauge_flash" not in fw["build"] and at.session_state["gauge_flash"] is None


def test_an_export_in_use_before_the_approval_is_in_the_build_from_the_approval_on(tmp_path, ui, msvc, monkeypatch):
    backend = Canned([_gauge_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path, _firmware(tmp_path))
    at = _use_export(at)
    assert "No build uses it yet" in _texts(at.info) and at.session_state["team_fw"]["build"] is None
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    at.text_input(key=f"adapter_by_{_sha12(at)}").set_value("Kim Lead").run()
    _button(at, "Approve and build with the adapter").click().run()
    assert not at.exception, at.exception
    fw = at.session_state["team_fw"]
    assert fw["build"]["gauge_flash"]["file"] == "pack.gg.csv" and "gauge_flash" not in fw["approved_build"]
    assert Path(fw["build"]["dll"]).parent.name.startswith("build_gauge_") and fw["adapter"]["record"]["status"] == "approved"
    assert json.loads((Path(fw["build"]["dll"]).parent / aa.GAUGE_FLASH_RECORD).read_text(encoding="utf-8"))["defines"] == DEFINES
    assert "Its virtual gauge is built with the data flash of pack.gg.csv" in _texts(at.info)


def test_an_adapter_without_the_virtual_gauge_keeps_its_approved_build(tmp_path, ui, msvc, monkeypatch):
    at = _approved(tmp_path, monkeypatch, draft=_draft(), folder=_team_folder(tmp_path))
    approved = dict(at.session_state["team_fw"]["build"])
    at = _use_export(at)
    fw = at.session_state["team_fw"]
    assert fw["build"]["dll"] == approved["dll"] and "gauge_flash" not in fw["build"] and "gauge_flash_error" not in fw
    assert at.session_state["gauge_flash"]["name"] == "pack.gg.csv"
    assert "No build uses it yet" in _texts(at.info)
