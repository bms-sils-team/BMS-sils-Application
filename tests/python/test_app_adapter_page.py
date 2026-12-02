"""The four parts of the team firmware page (page ②, asked for by the lead on 2026-11-24), headless with Streamlit AppTest.

The page for MCU firmware was one long column in which the firmware, the MCU library and the gauge IC were mixed. It
now has four numbered parts: 1 Structure, 2 Host MCU and 3 IC side by side, 4 Check and build. bms_core/adapter_intake.py
holds the scan and the lines of the form (tests/python/test_adapter_intake.py); this file is about the page. No test
calls a model: where a draft is made, the backend is a canned answer.

Since 2026-12-02 (asked for by the lead, after a first use of the standalone bundle) each part stands behind a fold
whose head says where the part stands, so that a part that is done can be folded away. Before, a row of four boxes
above the parts said where each stood, and the parts could not be folded; the boxes are gone.

Expectations:

* with team firmware chosen and nothing attached, the four parts are named, the head of each part says where it
  stands, every part is open, and the structure is one choice of two that starts with none chosen;
* an attached copy gets, in part 2, the vendor library its headers name, when it runs, and the table of the library
  functions it calls, sorted by name and said to be a scan by name; a function no rule places can be sorted by hand;
* part 3 asks nothing before a structure is chosen; with one it shows the cells in series of page ① and the fields of
  that structure, and an AFE gets the two fields of how the firmware switches the FETs and no protection of the IC;
* what was chosen, typed and sorted by hand goes into the request as lines of the notes, in front of what the person
  typed below the form, and the page shows those lines before the draft is asked for; a draft without any of it is
  asked as before (tests/python/test_app_adapter.py holds that);
* the choice and the answers are still there after another page was opened;
* a part that was folded is still folded after another page and the others are still open; what a folded part holds
  is there and counts as before;
* what a copy said is on the page in the step that made the copy, also though the page runs once more for the heads,
  and not in a later step.
"""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import adapter_ai as aa  # noqa: E402
from test_adapter_intake import ST_GAUGE, ST_HEADER, ST_MAIN  # noqa: E402
from test_app_adapter import (TEAM, Canned, _attached, _button, _draft, _fold_part, _heads, _part_is_open,  # noqa: E402,F401
                              _sha12, _texts, msvc, ui)

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "streamlit_app.py"
PARTS = ("1 · Structure", "2 · Host MCU", "3 · IC", "4 · Check and build")       # the page draws the names in capitals
PART_KEYS = tuple(f"fold_part_fw_{number}" for number in "1234")
GAUGE_LINE = "structure: Gauge IC + Host MCU (the IC measures, protects and switches the FETs; the MCU reads it and sends commands)"


def _mcu_folder(base: Path) -> Path:
    """A made-up firmware in the style of an STM32 project: it names the vendor header and does not build on a PC."""
    root = base / "mcu_fw"
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Inc").mkdir(parents=True)
    (root / "Core" / "Src" / "main.c").write_text(ST_MAIN, encoding="ascii")
    (root / "Core" / "Src" / "app_gauge.c").write_text(ST_GAUGE, encoding="ascii")
    (root / "Core" / "Inc" / "app_gauge.h").write_text(ST_HEADER, encoding="ascii")
    return root


def test_team_firmware_names_its_four_parts_before_a_folder_is_attached(ui):
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.radio(key="dut_radio").set_value(TEAM).run()
    assert not at.exception, at.exception
    assert _heads(at) == dict(zip(PARTS, ("choose one of the two", "attach the firmware", "waits for the firmware",
                                          "waits for the firmware")))
    assert all(_part_is_open(at, key) for key in PART_KEYS)                         # nothing is folded at first
    said = _texts(at.caption)
    for about in ("Which electronics the firmware runs in.", "What your firmware asks of the MCU library.",
                  "What your firmware and the gauge IC or AFE say to each other.",
                  "The draft of the adapter, your approval and the builds."):
        assert about in said, about                                                 # the first line inside each part
    assert not [m for m in at.markdown if str(m.value) in {f"**{part}**" for part in PARTS}]    # the row of boxes is gone
    structure = at.radio(key="fw_structure")
    assert structure.value is None and list(structure.options) == ["Gauge IC + Host MCU", "AFE + Host MCU"]
    assert structure.label == "Structure of the pack electronics (one of the two)"
    assert "Attach the firmware in part 2 first." in said
    assert "No team firmware attached yet." in _texts(at.info)
    assert not [t for t in at.text_input if (t.key or "").startswith("fw_form_")]


def test_an_attached_copy_gets_the_library_the_schedule_and_the_table_of_a_scan_by_name(tmp_path, ui):
    at = _attached(tmp_path, _mcu_folder(tmp_path))
    shown = _texts(at.markdown)
    assert "**Library found:** STM32 HAL (from `stm32g0xx_hal.h`)" in shown
    assert ("**When it runs:** one call of the contract entry is one control period of 100 ms (the tick of the requirement "
            "set, page ③). `main()` (Core/Src/main.c:26) calls `HAL_Init()`, `SystemClock_Config()`, `board_init()`, "
            "`App_Gauge_Init()` before its loop and `App_Gauge_Poll()`, `HAL_IWDG_Refresh()`, `HAL_Delay()` in it.") in shown
    table = next(str(m.value) for m in at.markdown if str(m.value).startswith("| Operation | Found in your firmware | State |"))
    assert "**Bus" + chr(0xA0) + "read**" in table and "not" + chr(0xA0) + "used" in table      # a narrow cell stays on one line
    rows = table.replace(chr(0xA0), " ").split("\n")
    assert rows[2] == "| **Bus read** | `HAL_I2C_Mem_Read` ×2 | found |"
    assert rows[3] == "| **Bus write** | `HAL_I2C_Mem_Write` | found |"
    assert "| **SPI transfer** | — | not used |" in rows and "| **Analog read** | — | not used |" in rows
    assert "| **Event** | `HAL_GPIO_EXTI_Falling_Callback`, `SysTick_Handler` | found |" in rows
    assert "| **Not sorted** | `BSP_Board_Rev`, `HAL_IncTick` | 2 to sort |" in rows
    quiet = next(r for r in rows if r.startswith("| **No effect** |"))
    assert "`HAL_FDCAN_AddMessageToTxFifoQ`" not in quiet and quiet.endswith("| listed |") and "and 1 more" in quiet
    assert "| **Bus (CAN, serial)** | `HAL_FDCAN_AddMessageToTxFifoQ` | found |" in rows       # since 2026-11-28
    said = _texts(at.caption)
    assert "A scan by name of the 3 copied file(s), made without a language model" in said
    assert "CAN and UART functions are \"Bus (CAN, serial)\": the platform parts sim_can and sim_serial take them" in said
    assert "The draft of the adapter does not use this table; it reads the sources itself." in said
    assert "provided by the compiler of this PC (C library): `memset`." in said
    assert [e for e in at.expander if e.label == "Every function of the table with its places (18)"]
    heads = _heads(at)
    assert list(heads) == list(PARTS)
    assert heads["2 · Host MCU"] == "16 library function(s) sorted by name, 2 not sorted"
    assert heads["3 · IC"] == "choose the structure first" and heads["4 · Check and build"] == "no draft and no build yet"
    # a function no rule placed can be sorted by hand; the choice is counted in the head of the part
    pick = at.selectbox(key=f"fw_sort_{_sha12(at)}_BSP_Board_Rev")
    assert pick.value == "not sorted" and "No effect" in list(pick.options) and "Not sorted" not in list(pick.options)
    pick.set_value("No effect").run()
    assert not at.exception, at.exception
    assert _heads(at)["2 · Host MCU"] == "16 library function(s) sorted by name, 1 not sorted"


def test_the_form_of_the_ic_asks_nothing_before_a_structure_is_chosen_and_then_the_fields_of_that_structure(tmp_path, ui):
    at = _attached(tmp_path, _mcu_folder(tmp_path))
    assert "Choose the structure in part 1." in _texts(at.caption)
    assert not [t for t in at.text_input if (t.key or "").startswith("fw_form_")] and not [m for m in at.multiselect if "fw_form" in (m.key or "")]
    assert at.text_area(key=f"adapter_notes_{_sha12(at)}").label == "Notes for the draft (optional)"     # the notes are there as before

    at.radio(key="fw_structure").set_value("gauge").run()
    assert not at.exception, at.exception
    assert "**Cells in series:** 3 (the pack of page ①; not asked again)" in _texts(at.markdown)
    keys = [t.key for t in at.text_input if (t.key or "").startswith("fw_form_")]
    assert keys == ["fw_form_bus_address", "fw_form_chg_state", "fw_form_dsg_state", "fw_form_all_off", "fw_form_all_off_then"]
    assert at.text_input(key="fw_form_chg_state").label == "CHG FET state: where the firmware reads it (command and bit)"
    assert at.multiselect(key="fw_form_protections_gauge").value == ["COV", "CUV", "OCC", "OCD", "OT", "UT"]
    heads = _heads(at)
    assert heads["1 · Structure"] == "Gauge IC + Host MCU" and heads["3 · IC"] == "0 of 5 fields filled"
    at.text_input(key="fw_form_bus_address").set_value("0x0B").run()
    assert _heads(at)["3 · IC"] == "1 of 5 fields filled"

    at.radio(key="fw_structure").set_value("afe").run()
    assert not at.exception, at.exception
    keys = [t.key for t in at.text_input if (t.key or "").startswith("fw_form_")]
    assert keys == ["fw_form_bus_address", "fw_form_chg_state", "fw_form_dsg_state", "fw_form_chg_switch", "fw_form_dsg_switch",
                    "fw_form_all_off", "fw_form_all_off_then"]
    assert at.multiselect(key="fw_form_protections_afe").value == []                 # an AFE leaves the protections to the firmware
    assert at.text_input(key="fw_form_bus_address").value == "0x0B"                   # what was typed stays
    heads = _heads(at)
    assert heads["1 · Structure"] == "AFE + Host MCU" and heads["3 · IC"] == "1 of 7 fields filled"


def test_the_form_goes_into_the_request_as_lines_of_the_notes_in_front_of_what_was_typed(tmp_path, ui, msvc, monkeypatch):
    backend = Canned([_draft()])
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: backend)
    at = _attached(tmp_path)                                         # the v2 example behind an include of a vendor header
    at.radio(key="fw_structure").set_value("gauge").run()
    at.text_input(key="fw_form_bus_address").set_value(" 0x0B ").run()
    at.text_input(key="fw_form_chg_state").set_value("command 0x54, bit 2").run()
    at.text_input(key="fw_form_all_off").set_value("0x0010 written to command 0x00").run()
    at.multiselect(key="fw_form_protections_gauge").set_value(["COV", "CUV"]).run()
    typed = "A charger holds 12.6 V at the pack terminal while it is present."
    at.text_area(key=f"adapter_notes_{_sha12(at)}").set_value(typed + "\n").run()
    assert not at.exception, at.exception
    lines = [GAUGE_LINE, "cells in series: 3", "bus address of the IC: 0x0B", "CHG FET state is read from: command 0x54, bit 2",
             "command that turns every FET off: 0x0010 written to command 0x00", "protections done by the IC: COV, CUV",
             "protections done by the firmware: OCC, OCD, OT, UT"]
    expected = "\n".join(lines) + "\n\n" + typed
    label = "What the draft is asked with from parts 1 to 3 (7 line(s) of the form and what you typed)"
    assert [e for e in at.expander if e.label == label]
    assert expected in [str(c.value) for c in at.code]                               # shown before anything is sent
    assert backend.prompts == []

    at.checkbox(key=f"adapter_consent_{_sha12(at)}").check().run()
    _button(at, "Draft an adapter").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built" and record["requester_notes"]["text"] == expected
    assert f"----- BEGIN requester_notes.txt -----\n{expected}\n----- END requester_notes.txt -----" in backend.prompts[0]
    assert _heads(at)["4 · Check and build"] == "a draft built: read it, then approve it"


def test_the_choice_and_the_answers_are_still_there_after_another_page(tmp_path, ui):
    at = _attached(tmp_path, _mcu_folder(tmp_path))
    at.radio(key="fw_structure").set_value("gauge").run()
    at.text_input(key="fw_form_dsg_state").set_value("command 0x54, bit 1").run()
    at.multiselect(key="fw_form_protections_gauge").set_value(["COV", "CUV", "OCC", "OCD"]).run()
    at.selectbox(key=f"fw_sort_{_sha12(at)}_HAL_IncTick").set_value("Time").run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("① Pack & cell").run()
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    assert at.radio(key="fw_structure").value == "gauge"
    assert at.text_input(key="fw_form_dsg_state").value == "command 0x54, bit 1"
    assert at.multiselect(key="fw_form_protections_gauge").value == ["COV", "CUV", "OCC", "OCD"]
    assert at.selectbox(key=f"fw_sort_{_sha12(at)}_HAL_IncTick").value == "Time"
    assert _heads(at)["3 · IC"] == "1 of 5 fields filled"


def test_a_folded_part_stays_folded_after_another_page_and_counts_as_before(tmp_path, ui):
    at = _attached(tmp_path, _mcu_folder(tmp_path))
    at.radio(key="fw_structure").set_value("gauge").run()
    at.text_input(key="fw_form_bus_address").set_value("0x0B").run()
    assert all(_part_is_open(at, key) for key in PART_KEYS)
    _fold_part(at, "fold_part_fw_1")
    _fold_part(at, "fold_part_fw_3")
    assert not at.exception, at.exception
    assert [_part_is_open(at, key) for key in PART_KEYS] == [False, True, False, True]
    # folded, a part is drawn and counted as before: its inputs hold their values, its head says where it stands, and
    # the lines of the form still go to the request
    form_lines = "What the draft is asked with from parts 1 to 3 (5 line(s) of the form)"
    assert at.radio(key="fw_structure").value == "gauge" and at.text_input(key="fw_form_bus_address").value == "0x0B"
    assert _heads(at)["1 · Structure"] == "Gauge IC + Host MCU" and _heads(at)["3 · IC"] == "1 of 5 fields filled"
    assert [e for e in at.expander if e.label == form_lines]

    at.sidebar.radio[0].set_value("① Pack & cell").run()
    assert not [e for e in at.expander if (e.key or "").startswith("fold_part_fw_")]      # another page: the parts are not drawn
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    assert [_part_is_open(at, key) for key in PART_KEYS] == [False, True, False, True]
    assert at.text_input(key="fw_form_bus_address").value == "0x0B" and [e for e in at.expander if e.label == form_lines]

    _fold_part(at, "fold_part_fw_1", opened=True)                    # opened again by its head
    assert [_part_is_open(at, key) for key in PART_KEYS] == [True, True, False, True]


def test_what_a_copy_said_is_on_the_page_in_the_step_of_the_copy_only(tmp_path, ui):
    at = _attached(tmp_path, _mcu_folder(tmp_path))
    # the copy changed where three parts stand, so the page ran once more for their heads: the sentence is still there
    assert "Copied 3 file(s)" in _texts(at.success)
    assert _heads(at)["2 · Host MCU"] == "16 library function(s) sorted by name, 2 not sorted"
    at.radio(key="fw_structure").set_value("gauge").run()
    assert not at.exception, at.exception
    assert "Copied 3 file(s)" not in _texts(at.success)
