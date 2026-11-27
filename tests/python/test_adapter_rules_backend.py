"""The backend "rules" of draft_adapter (bms_core/adapter_rules.py, RulesBackend; 2026-11-27).

A firmware made up for this test (the STM32 HAL application of test_adapter_board, which here also reads a command
the virtual gauge does not answer) is drafted through bms_core.adapter_ai.draft_adapter with the backend that
writes the draft from the platform's tables: nothing is sent and no consent is asked, one attempt, the record says
how the adapter was made, the draft builds and probes itself (the rows, a short run of the contract, the bus log
with the line of the firmware that defines the unanswered command). Two drafts of the same inputs are the same
bytes. A name the tables lack, a board logic that is not taken and a document end the draft or the call with what
is wrong. The command line drafts with --backend rules. The made-up adapter is approved by the test itself, and
the notes of a run name the tables. No real firmware and no model.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_rules as ar
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.cli import main
from test_adapter_board import BOARD, FIRMWARE

HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
pytestmark = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
TOOLCHAINS = [pytest.param("msvc", marks=pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found")), "clang"]

APP = FIRMWARE["Core/Src/app.c"]
FIRMWARE_ASOC = dict(FIRMWARE, **{"Core/Src/app.c": APP.replace(
    "#define CMD_SAFETY_STATUS 0x51U\n", "#define CMD_SAFETY_STATUS 0x51U\n#define CMD_ABSOLUTE_SOC 0x0EU\n").replace(
    "    HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin,",
    "    (void)HAL_I2C_Mem_Read(s_bus, GAUGE_ADDRESS, CMD_ABSOLUTE_SOC, I2C_MEMADD_SIZE_8BIT, rx, 3U, 10U);\n"
    "    HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin,")})


def _firmware(tmp: Path, files: dict = FIRMWARE_ASOC) -> Path:
    fw = tmp / "fw"
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    return fw


def _backend(fw: Path, tmp: Path, board: str = BOARD) -> ar.RulesBackend:
    return ar.RulesBackend(folder=fw, board=board, series_cells=4, charger_voltage_v=16.8, team_dir=tmp / "rows")


@pytest.mark.parametrize("toolchain", TOOLCHAINS)
def test_a_draft_from_the_tables_builds_sends_nothing_and_probes_itself(tmp_path, toolchain):
    fw = _firmware(tmp_path)
    record = aa.draft_adapter(fw, tmp_path / "work", _backend(fw, tmp_path), toolchain=toolchain)
    assert record["status"] == "draft_built", record["reason"]
    assert record["consent"] == {"given": False, "what": "nothing was sent: the draft was written on this PC"}
    assert record["note"] == aa.RULES_NOTE and record["backend"]["backend"] == "rules"
    assert len(record["attempts"]) == 1 and record["attempts"][0]["backend_info"]["model_calls"] == 0
    assert [f["path"] for f in record["draft"]["files"]] == ["sil_sdk.h", "stm32f4xx_hal.h", "sil_glue.h", "sil_stubs.c",
                                                            "sil_main.c", "sil_entry.c"]
    assert {p["name"] for p in record["draft"]["platform_parts"]} == {"virtual_gauge", "sim_mcu", "gauge_smbus"}
    assert record["draft"]["excluded_sources"] == ["Core/Src/main.c"]
    m = record["draft"]["mapping"]
    assert "board logic: MCU_Power_off := MCU.HOLD = Low" in m["assumptions"]
    assert "command HEARTBEAT: no input of this firmware in the board logic" in m["open_questions"]
    probes = record["probes"]
    assert probes.get("error") is None
    assert probes["table"]["probed"] == probes["table"]["passed"] >= 4
    assert all(c["ok"] for c in probes["system"]["checks"]), probes["system"]["checks"]
    asoc = [b for b in probes["bus"] if b["command"] == "0x0E"]
    assert asoc and asoc[0]["reads_refused"] > 0 and asoc[0]["places"] == ["Core/Src/app.c:5 CMD_ABSOLUTE_SOC"]
    assert probes["table"]["unanswered"] == ["0x0E"]
    approved = aa.approve(tmp_path / "work", by="tester of the made-up firmware")
    assert approved["approval"]["approved"]
    dll = Path(approved["build"]["dll_path"])
    assert aa.adapter_note(dll).startswith(aa.RULES_NOTE)
    report = aa.report_note({"dll": str(dll), "dll_sha256": approved["build"]["dll_sha256"], "sources": None})
    assert report.startswith("firmware behind a host adapter that the platform wrote from its tables and tester")


def test_two_drafts_of_the_same_inputs_are_the_same_bytes(tmp_path):
    fw = _firmware(tmp_path)
    a = aa.draft_adapter(fw, tmp_path / "a", _backend(fw, tmp_path), toolchain="clang")
    b = aa.draft_adapter(fw, tmp_path / "b", _backend(fw, tmp_path), toolchain="clang")
    assert [(f["path"], f["sha256"]) for f in a["draft"]["files"]] == [(f["path"], f["sha256"]) for f in b["draft"]["files"]]
    assert a["build"]["dll_sha256"] == b["build"]["dll_sha256"] and a["draft"]["mapping"] == b["draft"]["mapping"]


def test_a_name_the_tables_lack_ends_the_draft_and_names_it(tmp_path):
    files = dict(FIRMWARE, **{"Core/Src/app.c": APP.replace("void App_RequestShutdown(void)\n{\n",
                                                             "void App_RequestShutdown(void)\n{\n"
                                                             "    (void)HAL_UART_Transmit(NULL, NULL, 0U, 10U);\n")})
    fw = _firmware(tmp_path, files)
    record = aa.draft_adapter(fw, tmp_path / "work", _backend(fw, tmp_path), toolchain="clang")
    assert record["status"] == "backend_error"
    assert "function HAL_UART_Transmit" in record["reason"] and "page 2 shows them in red" in record["reason"]


def test_a_board_logic_that_is_not_taken_ends_the_draft_with_its_line(tmp_path):
    fw = _firmware(tmp_path)
    record = aa.draft_adapter(fw, tmp_path / "work", _backend(fw, tmp_path, "MCU_Power_off := MCU.HOLDX = Low"),
                              toolchain="clang")
    assert record["status"] == "backend_error"
    assert "the board logic of page 2 is not taken: line 1: MCU.HOLDX is no pin of the firmware" in record["reason"]


def test_a_backend_that_sends_nothing_needs_no_consent_and_takes_no_document(tmp_path):
    fw = _firmware(tmp_path)
    doc = {"name": "documents/sheet.txt", "text": "a data sheet", "kind": "text", "bytes": 12, "sha256": "0" * 64}
    with pytest.raises(aa.AdapterError, match="reads no document"):
        aa.draft_adapter(fw, tmp_path / "work", _backend(fw, tmp_path), documents=[doc], toolchain="clang")


def test_the_command_line_drafts_with_the_rules_backend(tmp_path, capsys):
    fw = _firmware(tmp_path)
    board = tmp_path / "board.txt"
    board.write_text(BOARD, encoding="utf-8")
    code = main(["adapter-draft", str(fw), "--backend", "rules", "--board", str(board), "--work", str(tmp_path / "work"),
                 "--toolchain", "clang", "--team-dir", str(tmp_path / "rows")])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "written on this PC from the platform's tables, nothing is sent" in out
    assert "probes before the approval:" in out and "the virtual gauge does not answer 0x0E" in out
    assert "adapter-approve" in out
