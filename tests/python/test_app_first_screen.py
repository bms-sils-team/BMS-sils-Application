"""What pages ② and ③ show before anything is opened (app/streamlit_app.py), headless with Streamlit AppTest.

The host MCU adapter and the gauge settings file were there, but out of sight: the adapter appeared only after team
firmware was chosen and a folder attached, at the end of a long page, and the gauge settings were a folded line at the
end of page ③. Expectations:

* page ② says at once what can be the DUT: a shipped example, C sources with the entry, or MCU firmware that gets a
  drafted adapter and a gauge settings file; the long note about DUT problems is folded, not gone;
* with team firmware chosen and nothing attached, the adapter section is named with what it is for;
* an attached copy has three tabs. A copy that will not build as it is (a vendor header, no entry) gets the tab of
  the adapter first and one sentence that says why; a copy with the entry gets the build first;
* page ③ shows the gauge settings as a part of its own, open, with the file inputs. Since 2026-12-02 (asked for by
  the lead) the sections of page ③ are parts behind folds whose heads say what is in use: the requirement set, the
  DUT configuration, the gauge settings and the responses of the pack. Before, they were headings one under the
  other, with a line of links to them at the top of the page; that line is gone;
* a part of page ③ that was folded is still folded after another page, and what a button of a part says is on the
  page also when the page runs once more for the heads;
* the side bar names the gauge settings file that is in use;
* a gauge settings file that was put to use is kept on this PC and offered again in a later session, the last one
  first; the test file of the example, which is always there, is not kept.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from test_app_adapter import (TEAM, _attached, _button, _fold_part, _heads, _part_is_open, _team_folder,  # noqa: E402,F401
                              _texts, ui)
from test_app_gauge import EXAMPLE, _page3, _upload, ui_dir  # noqa: E402,F401
from test_app_gauge_flash import EXPORT, USE  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
V2_EXAMPLE = ROOT / "dut" / "examples" / "protection_v2" / "bms_protection_v2.c"


def _page2() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    return at


def _tab_labels(at) -> list:
    return [t.label for t in at.tabs]


# ------------------------------------------------------------------------------------------- page ②
def test_page_2_says_what_can_be_the_dut(ui):
    at = _page2()
    titles = _texts(at.markdown)
    for title in ("A shipped example", "Your C sources", "MCU firmware (vendor HAL, gauge IC)"):
        assert f"**{title}**" in titles, title
    said = _texts(at.caption)
    assert "a language model drafts a host adapter, you read and approve it" in said
    assert "A gauge settings file (.gg.csv) sets its gauge on page ③." in said
    assert [e for e in at.expander if e.label == "How a DUT build or interface problem is recorded"]
    assert "A DUT build or interface problem is never a PASS or a FAIL." in _texts(at.info)
    assert not _tab_labels(at)                                       # an example needs no tabs


def test_team_firmware_names_the_adapter_before_a_folder_is_attached(ui):
    at = _page2()
    at.radio(key="dut_radio").set_value(TEAM).run()
    assert not at.exception, at.exception
    assert "No team firmware attached yet." in _texts(at.info)
    assert "Host MCU adapter" in _texts(at.subheader)
    assert ("Attach its folder above; the page then fills the simulation slots and offers the draft of an adapter, from "
            "the platform's tables or by a language model, its mapping and the approval") in _texts(at.caption)
    assert [e for e in at.expander if e.label == "What is copied and how it is built"]
    assert not _tab_labels(at) and not [b for b in at.button if b.label.startswith("Draft an adapter")]


def test_a_copy_that_does_not_build_as_it_is_gets_the_adapter_first(tmp_path, ui):
    at = _attached(tmp_path)                                         # the v2 example behind an include of a vendor header
    assert _tab_labels(at) == ["Host MCU adapter", "Build as it is", "Copied files"]
    said = _texts(at.info)
    assert "This copy does not look like firmware that builds on a PC as it is (" in said and "MCU headers" in said
    assert 'The tab "Host MCU adapter" drafts what is missing' in said
    # everything of the three parts is on the page: the selection and the build, the adapter, the files
    assert _button(at, "Build for Tier A (MSVC)") is not None and _button(at, "Draft an adapter") is not None
    assert [e for e in at.expander if e.label == "Descriptor of this selection"]
    assert "Host MCU adapter" in _texts(at.subheader)


def test_a_copy_with_the_entry_gets_the_build_first(tmp_path, ui):
    root = tmp_path / "team_plain"
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Src" / "team_bms_protect.c").write_text(V2_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    at = _attached(tmp_path, root)
    assert _tab_labels(at) == ["Build as it is", "Host MCU adapter", "Copied files"]
    assert "does not look like firmware that builds on a PC as it is" not in _texts(at.info)


def test_a_copy_without_the_entry_says_so(tmp_path, ui):
    root = tmp_path / "team_no_entry"
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Src" / "app.c").write_text("int app_poll(void)\n{\n    return 0;\n}\n", encoding="ascii")
    at = _attached(tmp_path, root)
    assert _tab_labels(at)[0] == "Host MCU adapter"
    assert "`bms_dut_step_v2` is not defined in its sources" in _texts(at.info)


# ------------------------------------------------------------------------------------------- page ③
PARTS_3 = {"Requirement set": "fold_part_req_set", "DUT configuration": "fold_part_req_dut",
           "Gauge IC settings (.gg.csv)": "fold_part_req_gauge", "Responses of the pack": "fold_part_req_responses"}


def test_page_3_shows_the_gauge_part_open_with_its_inputs(ui_dir):
    at = _page3()
    assert _heads(at) == {"Requirement set": "REQSET-M50T-3S4P-V0 · 16 requirements",
                          "DUT configuration": "recommended for Np 4 at 25 °C",
                          "Gauge IC settings (.gg.csv)": "no file in use", "Responses of the pack": "no rule"}
    assert list(_heads(at)) == list(PARTS_3) and all(_part_is_open(at, key) for key in PARTS_3.values())
    assert not [m for m in at.markdown if str(m.value).startswith("On this page")]   # the heads are the way through the page
    assert not [h for h in at.subheader if str(h.value).startswith(tuple(PARTS_3))]  # a part has its head, no heading besides
    assert at.checkbox(key="gauge_example").value is False and "No file chosen." in _texts(at.caption)
    assert not [e for e in at.expander if e.label.startswith("Settings of a gauge IC")]
    assert [e for e in at.expander if e.label == "What is read from the file"]
    assert not [w for w in at.sidebar.markdown if "Gauge settings" in str(w.value)]
    at.checkbox(key="gauge_example").check().run()
    _button(at, USE).click().run()
    assert not at.exception, at.exception
    assert "**Gauge settings:** m50t_3s4p_test.gg.csv" in _texts(at.sidebar.markdown)
    heads = _heads(at)                                                               # in the same step as the button
    assert heads["Gauge IC settings (.gg.csv)"] == "in use: m50t_3s4p_test.gg.csv"
    assert heads["DUT configuration"] == "from the gauge file m50t_3s4p_test.gg.csv"


def test_a_folded_part_of_page_3_stays_folded_and_a_button_of_a_part_still_says_what_it_did(ui_dir):
    at = _page3()
    _fold_part(at, "fold_part_req_set")
    _fold_part(at, "fold_part_req_responses")
    assert not at.exception, at.exception
    assert [_part_is_open(at, key) for key in PARTS_3.values()] == [False, True, True, False]
    assert at.selectbox(key="reqset_select").value == "REQSET-M50T-3S4P-V0.yaml"      # folded, a part is drawn as before
    at.sidebar.radio[0].set_value("① Pack & cell").run()
    at.sidebar.radio[0].set_value("③ Requirements & thresholds").run()
    assert not at.exception, at.exception
    assert [_part_is_open(at, key) for key in PARTS_3.values()] == [False, True, True, False]
    # saving changes what the head of the part says, so the page runs once more: what the button said is still there
    _button(at, "Save as DUT configuration").click().run()
    assert not at.exception, at.exception
    assert "saved " in _texts(at.success) and "dut_params_ui.json" in _texts(at.success)
    assert (ui_dir / "dut_params_ui.json").is_file()
    assert _heads(at)["DUT configuration"].startswith("edited in UI (")
    at.checkbox(key="gauge_example").check().run()                    # a later step: the sentence is not said again
    assert "saved " not in _texts(at.success)


def test_a_gauge_file_that_was_used_is_offered_again_in_a_later_session(ui_dir):
    at = _page3()
    assert not [s for s in at.selectbox if s.key == "gauge_recent"]             # nothing was used on this PC yet
    at.checkbox(key="gauge_example").check().run()
    _button(at, USE).click().run()
    assert not (ui_dir / "gauge_files").exists(), "the test file of the example is always there and is not kept"
    at.checkbox(key="gauge_example").uncheck().run()
    at = _upload(at, EXPORT, "pack.gg.csv")
    _button(at, USE).click().run()
    assert not at.exception, at.exception
    used = at.session_state["gauge_flash"]
    kept = json.loads((ui_dir / "gauge_files" / "recent.json").read_text(encoding="utf-8"))
    assert [(k["name"], k["sha256"]) for k in kept] == [("pack.gg.csv", used["sha256"])]
    assert (ui_dir / "gauge_files" / kept[0]["file"]).read_bytes() == EXPORT.encode("utf-8")

    later = _page3()                                                           # a new session of the app, without the file
    box = later.selectbox(key="gauge_recent")
    assert box.label == "Or a file that was used on this PC before" and box.options[0] == "(none)" and len(box.options) == 2
    assert box.options[1].startswith("pack.gg.csv · used ") and box.options[1].endswith(used["sha256"][:12])
    assert "No file chosen." in _texts(later.caption) and later.session_state["gauge_flash"] is None
    box.set_value(box.options[1]).run()
    assert not later.exception, later.exception
    assert "Data flash of the virtual gauge: 11 of 33 values from the file." in _texts(later.markdown)
    _button(later, USE).click().run()
    again = later.session_state["gauge_flash"]
    assert (again["name"], again["sha256"], again["text"]) == ("pack.gg.csv", used["sha256"], EXPORT)

    # another file comes first, and a file that is used again moves back to the head of the list
    other = EXAMPLE.read_text(encoding="utf-8")
    later.selectbox(key="gauge_recent").set_value("(none)").run()
    later = _upload(later, other, "other.gg.csv")
    _button(later, USE).click().run()
    names = [k["name"] for k in json.loads((ui_dir / "gauge_files" / "recent.json").read_text(encoding="utf-8"))]
    assert names == ["other.gg.csv", "pack.gg.csv"]
    third = _page3()
    options = third.selectbox(key="gauge_recent").options
    assert [o.split(" · ")[0] for o in options] == ["(none)", "other.gg.csv", "pack.gg.csv"]
    third.selectbox(key="gauge_recent").set_value(options[2]).run()
    _button(third, USE).click().run()
    names = [k["name"] for k in json.loads((ui_dir / "gauge_files" / "recent.json").read_text(encoding="utf-8"))]
    assert names == ["pack.gg.csv", "other.gg.csv"] and len(list((ui_dir / "gauge_files").glob("*.gg.csv"))) == 2
