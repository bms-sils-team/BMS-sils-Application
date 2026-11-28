"""The simulation slots of page ② and the draft from the platform's tables (2026-11-27), headless with Streamlit AppTest.

A firmware made up for this test (the STM32 HAL application of test_adapter_board) is attached on page ②. The slots
fill from the copy: every function of its library in the slot it fills, none in red. The board logic is typed slot
by slot and checked as it is typed: a wrong pin name is named with the pins of the firmware and the draft from the
tables is not offered; the right lines are taken. The draft from the tables then runs without a model and without
consent, and the page shows it with its probes. A function the tables lack is red and gets a row of the team table
with the suggestion of the platform row of the same types; after that the slots have no red name. No model is
asked. Needs the bundled clang (the scan) and MSVC (the builds of the app).

The CAN part (2026-11-28, the sample the lead approved that day): the made-up FDCAN application of
test_adapter_can_serial fills the slots of the CAN controllers one row each, the board logic asks for its CAN lines
and checks them as it does the other slots, and the probes of its draft show the frames of the bus. Firmware without
CAN gets the same slots empty and no CAN part.
"""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import dut_build_clang as dbc  # noqa: E402
from test_adapter_board import FIRMWARE  # noqa: E402
from test_app_adapter import APP, TEAM, _button, _texts, msvc, ui  # noqa: E402,F401

pytestmark = pytest.mark.skipif(dbc.find_clang() is None, reason="the clang compiler of llvm-mingw is absent")
APP_C = FIRMWARE["Core/Src/app.c"]


def _attached(tmp_path: Path, files: dict = FIRMWARE):
    folder = tmp_path / "fw"
    for rel, text in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text, encoding="ascii", newline="\n")
    at = AppTest.from_file(str(APP), default_timeout=600)
    at.session_state["selected_specs"] = []
    at.run()
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    at.radio(key="dut_radio").set_value(TEAM).run()
    at.text_input(key="fw_folder").set_value(str(folder)).run()
    _button(at, "Copy the .c and .h files of this folder").click().run()
    assert not at.exception, at.exception
    return at


def _sha12(at) -> str:
    return at.session_state["team_fw"]["content_sha256"][:12]


def _board(at, power_off: str, wake: str, inputs: str) -> None:
    s = _sha12(at)
    at.text_input(key=f"slot_power_off_{s}").set_value(power_off)
    at.text_input(key=f"slot_wake_{s}").set_value(wake)
    at.text_area(key=f"slot_inputs_{s}").set_value(inputs).run()


def test_the_slots_fill_from_the_copy_and_the_board_logic_is_checked_as_it_is_typed(tmp_path, ui, msvc):
    at = _attached(tmp_path)
    shown = _texts(at.markdown)
    assert "Simulation slots" in shown and "MCU library → simulation" in shown
    assert "void HAL_GPIO_WritePin(GPIO_TypeDef *GPIOx, uint16_t GPIO_Pin, GPIO_PinState PinState)" in shown
    assert "uint32_t HAL_GetTick(void)" in shown and ":green[none]" in shown
    _board(at, "MCU.HOLDX = Low", "rise(Cmd.BUTTON)", "MCU.KEY := NOT Cmd.BUTTON")
    assert "MCU.HOLDX is no pin of the firmware (its pin names: HOLD, KEY, LED)" in _texts(at.error)
    assert _button(at, "Draft with the platform rules").disabled
    _board(at, "MCU.HOLD = Low", "rise(Cmd.BUTTON)", "MCU.KEY := NOT Cmd.BUTTON")
    assert "Checked: " in _texts(at.success) and "the MCU supply is latched" in _texts(at.success)
    assert not _button(at, "Draft with the platform rules").disabled


def test_a_draft_from_the_tables_asks_no_consent_and_is_shown_with_its_probes(tmp_path, ui, msvc, monkeypatch):
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "1")
    at = _attached(tmp_path)
    _board(at, "MCU.HOLD = Low", "rise(Cmd.BUTTON)", "MCU.KEY := NOT Cmd.BUTTON")
    _button(at, "Draft with the platform rules").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record.get("reason")
    assert record["backend"]["backend"] == "rules" and record["consent"]["given"] is False
    texts = _texts(at.markdown)
    assert "Probes before the approval" in texts and "Assumptions of the draft" in texts
    assert "the start-up of the MCU ends and the MCU does not halt" in texts


def test_a_function_the_tables_lack_is_red_until_a_row_of_the_team_fills_it(tmp_path, ui, msvc):
    files = dict(FIRMWARE, **{"Core/Src/app.c": APP_C.replace(
        "void App_RequestShutdown(void)\n{\n",
        "void App_RequestShutdown(void)\n{\n    HAL_GPIO_WritePin_Ex(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);\n")})
    at = _attached(tmp_path, files)
    assert ":red[`HAL_GPIO_WritePin_Ex`]" in _texts(at.markdown)
    s = _sha12(at)
    at.text_input(key=f"redby_{s}").set_value("tester of the made-up firmware")
    at.text_input(key=f"redproto_{s}_HAL_GPIO_WritePin_Ex").set_value(
        "void HAL_GPIO_WritePin_Ex(GPIO_TypeDef *port, uint16_t mask, GPIO_PinState state)")
    at.selectbox(key=f"redkind_{s}_HAL_GPIO_WritePin_Ex").set_value("writes a pin").run()
    assert at.text_input(key=f"redfield_level_{s}_HAL_GPIO_WritePin_Ex_pin_write").value == "(state != GPIO_PIN_RESET)"
    _button(at, "Keep this row in the team table").click().run()
    assert not at.exception, at.exception
    assert ":red[`HAL_GPIO_WritePin_Ex`]" not in _texts(at.markdown)
    assert "team row, marked unsure" in _texts(at.markdown)
    assert (ui / "adapter_rows" / "stm32_hal.yaml").is_file()


BUS_SLOTS = ("Virtual_can_config", "Virtual_can_send", "Virtual_can_receive", "Virtual_can_event", "Virtual_serial_write")


def test_firmware_without_can_has_the_bus_slots_empty_and_no_can_part(tmp_path, ui, msvc):
    at = _attached(tmp_path)
    shown = _texts(at.markdown)
    for slot in BUS_SLOTS:
        assert f"| `{slot}` | not used by this firmware | — |" in shown
    assert not [t for t in at.text_area if t.key == f"slot_can_rx_{_sha12(at)}"]
    assert "CAN controllers" not in _texts(at.caption)


def test_the_can_part_of_the_slots_is_checked_as_typed_and_the_probes_show_the_frames(tmp_path, ui, msvc, monkeypatch):
    from test_adapter_can_serial import CAN_FIRMWARE
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "1")
    at = _attached(tmp_path, CAN_FIRMWARE)
    shown = _texts(at.markdown)
    # one row per slot of the bus, with the firmware's functions, their places and what the slot does
    assert ("| `Virtual_can_config` | `HAL_FDCAN_ActivateNotification`, `HAL_FDCAN_ConfigGlobalFilter`, `HAL_FDCAN_Init`, "
            "`HAL_FDCAN_Start` | Core/Src/main.c:") in shown
    assert "→ the platform part sim_can · the FDCAN of the STM32G0 and of the STM32G4" in shown
    assert ("| `Virtual_can_event` | `HAL_FDCAN_RxFifo0Callback` (defined by your firmware) | a new frame in receive FIFO 0 "
            "calls `HAL_FDCAN_RxFifo0Callback` |") in shown
    assert "| `Virtual_serial_write` | not used by this firmware | — |" in shown
    s = _sha12(at)
    assert "CAN controllers your firmware names: `FDCAN1` (Core/Src/main.c:9)." in _texts(at.caption)
    # a CAN line is checked as it is typed, with the reason of the platform
    at.text_area(key=f"slot_can_rx_{s}").set_value("CAN.RX 0x123 every 50 ms := 1").run()
    assert ("Not taken: `CAN.RX 0x123 every 50 ms := 1`: every 50 ms: a frame of the board goes at most once per control "
            "period, so its period is a multiple of 100 ms.") in _texts(at.error)
    assert _button(at, "Draft with the platform rules").disabled
    at.text_area(key=f"slot_can_rx_{s}").set_value("CAN.RX 0x123 every 100 ms while Cmd.HEARTBEAT := 1")
    at.text_input(key=f"slot_can_ack_{s}").set_value("Cmd.HEARTBEAT").run()
    assert ("1 CAN line: 0x123 to FDCAN1, 1 byte, every 100 ms while Cmd.HEARTBEAT; CAN_ACK given; CAN_Power_off empty: "
            "the transceiver always has its supply.") in _texts(at.success)
    # the draft from the tables, and the frames of its probe
    _button(at, "Draft with the platform rules").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record.get("reason")
    texts = _texts(at.markdown)
    assert "**Frames of the 14 s of the probe**" in texts
    assert "| FDCAN1 | `0x123` | the board (your CAN line) | 140 | 100 ms | `01` |" in texts
    assert "| FDCAN1 | `0x100` | the firmware |" in texts
    assert "Notes on the frames (information, no verdict): none." in _texts(at.caption)


BODY = ("uint32_t pin;\nif (port == NULL) {\n    return;\n}\nfor (pin = 0U; pin < 16U; ++pin) {\n"
        "    if ((((uint32_t)mask >> pin) & 1U) != 0U) {\n"
        "        SimMcu_PinWrite(port->sil_port, pin, (state != GPIO_PIN_RESET) ? 1 : 0);\n    }\n}")


class BodyOnly:
    """The command line tool of this PC, replaced: it answers the request for a body once and keeps what it got."""

    def __init__(self):
        self.asked = []

    def problem(self):
        return None

    def describe(self):
        return {"backend": "cli", "model": "canned"}

    def draft(self, system, prompt, schema):
        self.asked.append((system, prompt, schema))
        return {"body": BODY}, {"models": ["canned"]}


def test_a_body_a_model_wrote_counts_only_once_a_person_marked_it_right(tmp_path, ui, msvc, monkeypatch):
    from bms_core import adapter_ai as aa
    tool = BodyOnly()
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: tool if name == "cli" else None)
    files = dict(FIRMWARE, **{"Core/Src/app.c": APP_C.replace(
        "void App_RequestShutdown(void)\n{\n",
        "void App_RequestShutdown(void)\n{\n    HAL_GPIO_WritePin_Ex(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);\n")})
    at = _attached(tmp_path, files)
    s, name = _sha12(at), "HAL_GPIO_WritePin_Ex"
    at.text_input(key=f"redby_{s}").set_value("tester of the made-up firmware")
    at.text_input(key=f"redproto_{s}_{name}").set_value(
        "void HAL_GPIO_WritePin_Ex(GPIO_TypeDef *port, uint16_t mask, GPIO_PinState state)")
    at.selectbox(key=f"redkind_{s}_{name}").set_value("its C body (yours, or one a language model writes)").run()
    assert not [b for b in at.button if b.label == "Ask a language model for this body"]     # not before the consent
    at.checkbox(key=f"redconsent_{s}_{name}").check().run()
    _button(at, "Ask a language model for this body").click().run()
    assert len(tool.asked) == 1 and "HAL_GPIO_WritePin_Ex(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);" in tool.asked[0][1]
    assert at.text_area(key=f"redbody_{s}_{name}").value == BODY
    _button(at, "Keep this row in the team table").click().run()     # marked unsure: a body of a model does not count
    assert ":red[`HAL_GPIO_WritePin_Ex`]" in _texts(at.markdown)
    at.radio(key=f"redreview_{s}_{name}").set_value("right").run()
    _button(at, "Keep this row in the team table").click().run()
    assert not at.exception, at.exception
    assert ":red[`HAL_GPIO_WritePin_Ex`]" not in _texts(at.markdown)
    assert "team row, marked right" in _texts(at.markdown)
