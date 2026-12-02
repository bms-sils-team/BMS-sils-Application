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

Part 3 of the page for a copy the tables take (2026-12-02, asked for by the lead: the draft from the tables reads
nothing of part 3, and the grey examples of its empty fields looked like values read from the firmware): the part
starts folded, its head says "for a draft by a language model only" and its first line says why. A field that is
filled is still counted in the head. A copy with a name the tables lack has part 3 as it was, until a row of the
team fills the name; if a field of the form is filled by then, the part stays open. With an AFE chosen as the
structure, part 3 is as it was: the tables have no part for an AFE.
"""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

from bms_core import dut_build_clang as dbc  # noqa: E402
from test_adapter_board import FIRMWARE  # noqa: E402
from test_app_adapter import APP, TEAM, _button, _fold_part, _heads, _part_is_open, _texts, msvc, ui  # noqa: E402,F401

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


def test_the_probes_say_in_one_line_which_values_the_firmware_has_and_fold_the_rest(tmp_path, ui, msvc, monkeypatch):
    """The telemetry of a draft from the tables on the page (2026-11-28, the sample the lead approved that day: one
    line, the table behind a fold). The made-up firmware of test_adapter_telemetry reads two cells of DAStatus1 and
    the temperature, and neither the current nor the state of charge; the pack of page 1 has three cells in series."""
    from test_adapter_telemetry import DIRECT_FW
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "1")
    at = _attached(tmp_path, DIRECT_FW)
    _board(at, "MCU.HOLD = Low", "rise(Cmd.BUTTON)", "MCU.KEY := NOT Cmd.BUTTON")
    _button(at, "Draft with the platform rules").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record.get("reason")
    texts = _texts(at.markdown)
    assert "**Firmware values in a run**: – cell voltages · – current · ✓ temperature · – state of charge" in texts
    assert [e.label for e in at.expander if "gauge" in e.label] == ["What your firmware read from the gauge"]
    assert "| Cell voltages | DAStatus1 `0x71` · 140 read(s) | no value: too few bytes read | 3.7 V |" in texts
    assert "| Current | Current `0x0A` · not read | no value | -40 to 0 A |" in texts
    assert ("| Temperature | Temperature `0x08` · 70 read(s); DAStatus2 `0x72` · 70 through `0x44` | 25.05 degC | "
            "25 degC |") in texts
    assert "| State of charge | RelativeStateOfCharge `0x0D` · not read | no value | — |" in texts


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


def _table_code(at) -> str:
    """The lines the frame table gives the board logic, as page ② shows them ("" while it gives none)."""
    return next((c.value for c in at.code if "CAN." in c.value and ":=" in c.value), "")


def test_the_frame_table_fills_from_the_scan_and_gives_lines_for_the_rows_in_use(tmp_path, ui, msvc, monkeypatch):
    from test_adapter_frames import FRAME_FIRMWARE
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "1")
    at = _attached(tmp_path, FRAME_FIRMWARE)
    s = _sha12(at)
    shown = _texts(at.markdown)
    assert "**Frame table** · values of your pack in the frames your firmware gets" in shown
    assert ("- receives `0x100` (Core/Src/app.c:116): bytes 0-1 little signed → `s_current_ma`, byte 2 → "
            "`s_temperature_c`, byte 3 bits 0-3 → a counter (`counter`), byte 4 compared with `crc8_j1850(...)`") in shown
    assert "- sends `0x200` (Core/Src/app.c:141): byte 0 bit 0 ← `heard`, byte 0 bit 1 ← `heard, s_tripped`" in shown
    # what the scan found is in the cells, and it is no line of the board logic before a person ticks Use
    value = {k: at.text_input(key=f"ft_v_Current_A_{k}_{s}").value for k in ("id", "where", "factor", "offset")}
    assert value == {"id": "0x100", "where": "bytes 0-1 little signed", "factor": "100", "offset": "0"}
    assert at.text_input(key=f"ft_v_Temperature_C_offset_{s}").value == "40"
    assert [at.text_input(key=f"ft_f_0x100_{k}_{s}").value for k in ("bytes", "counter", "checksum_byte", "checksum")] == [
        "5", "byte 3 bits 0-3", "byte 4", ""]
    assert "scan · Core/Src/app.c:89" in _texts(at.caption) and _table_code(at) == ""
    at.checkbox(key=f"ft_v_Current_A_use_{s}").check()
    at.text_input(key=f"ft_v_Current_A_where_{s}").set_value("bytes 0-1 signed").run()
    assert ("Not taken: `CAN.RX 0x100 bytes 0-1 signed := Pack.Current_A * 100`: bytes 0-1 is little or big (little: "
            "byte 0 is the least significant).") in _texts(at.error)
    assert "you" in [c.value for c in at.caption]                     # an edited row is the person's
    at.text_input(key=f"ft_v_Current_A_where_{s}").set_value("bytes 0-1 little signed")
    at.checkbox(key=f"ft_v_Temperature_C_use_{s}").check()
    at.text_input(key=f"ft_f_0x100_sent_{s}").set_value("every 100 ms while Cmd.HEARTBEAT")
    at.text_input(key=f"ft_f_0x100_checksum_{s}").set_value("crc8 0x1D init 0xFF xor 0xFF")
    for row, where in (("CHG_SWITCH", "byte 0 bit 0"), ("DSG_SWITCH", "byte 0 bit 1")):
        at.text_input(key=f"ft_s_{row}_id_{s}").set_value("0x200")
        at.text_input(key=f"ft_s_{row}_where_{s}").set_value(where)
        at.checkbox(key=f"ft_s_{row}_use_{s}").check()
    at.text_input(key=f"ft_s_MCU_Power_off_id_{s}").set_value("0x201")
    at.text_input(key=f"ft_s_MCU_Power_off_where_{s}").set_value("byte 0")
    at.text_input(key=f"ft_s_MCU_Power_off_is_{s}").set_value("0xA5")
    at.checkbox(key=f"ft_s_MCU_Power_off_use_{s}").check()
    at.selectbox(key=f"slot_shutdown_{s}").set_value("call App_RequestShutdown()").run()
    assert not at.exception, at.exception
    assert _table_code(at) == "\n".join([
        "CAN.RX 0x100 every 100 ms while Cmd.HEARTBEAT := 0, 0, 0, 0, 0",
        "CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100", "CAN.RX 0x100 byte 2 := Pack.Temperature_C + 40",
        "CAN.RX 0x100 byte 3 bits 0-3 := counter", "CAN.RX 0x100 byte 4 := crc8 0x1D init 0xFF xor 0xFF",
        "CHG_SWITCH := CAN.TX 0x200 byte 0 bit 0 = 1", "DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1 = 1",
        "MCU_Power_off := ... OR CAN.TX 0x201 byte 0 = 0xA5"])
    assert ("1 CAN line: 0x100 to FDCAN1, 5 bytes, every 100 ms while Cmd.HEARTBEAT, with 4 fields (Pack.Current_A, "
            "Pack.Temperature_C, a counter, crc8); CAN_ACK empty: a node always acknowledges; CAN_Power_off empty: the "
            "transceiver always has its supply. 3 signals of your firmware's frames: CHG_SWITCH, DSG_SWITCH, "
            "MCU_Power_off.") in _texts(at.success)
    _button(at, "Draft with the platform rules").click().run()
    assert not at.exception, at.exception
    record = at.session_state["team_fw"]["adapter"]["record"]
    assert record["status"] == "draft_built", record.get("reason")
    texts = _texts(at.markdown)
    assert "**What the lines of the frame table did**" in texts
    assert ("| `CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100` | 140 frames carried -40 to 0 A (raw -4000 "
            "to 0) |") in texts
    assert "| `DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1 = 1` | closed in 139 of 140 periods |" in texts
    assert "| `CAN.TX 0x201 byte 0 = 0xA5` | 0 all along: the firmware never sent 0x201 |" in texts


class FramesOnly:
    """The command line tool of this PC, replaced: it answers the request for the blanks of the frame table once (one
    of its cells at a place no frame has) and keeps what it got."""

    def __init__(self):
        self.asked = []

    def problem(self):
        return None

    def describe(self):
        return {"backend": "cli", "model": "canned"}

    def draft(self, system, prompt, schema):
        self.asked.append((system, prompt, schema))
        return ({"values": [],
                 "frames": [{"id": "0x100", "bytes": 5, "counter": "byte 3 bits 0-3",
                             "checksum": "byte 4 := crc8 0x1D init 0xFF xor 0xFF", "why": "crc8_j1850 of take_sensor"}],
                 "signals": [{"row": "DSG_SWITCH", "id": "0x200", "where": "byte 0 bit 1", "is": 1,
                              "why": "bit 1 of 0x200 while not tripped"},
                             {"row": "MCU_Power_off", "id": "0x201", "where": "byte 0", "is": 165, "why": "0xA5 of send_power"},
                             {"row": "CHG_SWITCH", "id": "0x200", "where": "byte 9 bit 0", "is": 1, "why": "a wrong place"}]},
                {"models": ["canned"]})


def test_a_model_fills_only_the_blanks_of_the_frame_table_and_they_count_once_ticked(tmp_path, ui, msvc, monkeypatch):
    from bms_core import adapter_ai as aa
    from test_adapter_frames import FRAME_FIRMWARE
    tool = FramesOnly()
    monkeypatch.setattr(aa, "backend_by_name", lambda name, model=None: tool if name == "cli" else None)
    monkeypatch.setenv("BMS_SILS_DRAFT_WAIT", "1")                   # the page waits for the thread of the request
    at = _attached(tmp_path, FRAME_FIRMWARE)
    s = _sha12(at)
    assert _button(at, "Ask a language model for the blanks").disabled          # not before the consent
    at.checkbox(key=f"ft_consent_{s}").check().run()
    _button(at, "Ask a language model for the blanks").click().run()
    assert not at.exception, at.exception
    assert len(tool.asked) == 1
    prompt = tool.asked[0][1]
    assert "- signal CHG_SWITCH" in prompt and "- value Current_A" not in prompt     # the scan filled that row
    assert "crc8_j1850" in prompt and "static uint8_t crc8_j1850(const uint8_t *data, uint32_t n)" in prompt
    assert [at.text_input(key=f"ft_s_DSG_SWITCH_{k}_{s}").value for k in ("id", "where", "is")] == ["0x200", "byte 0 bit 1", "1"]
    assert at.text_input(key=f"ft_s_MCU_Power_off_is_{s}").value == "165"
    assert at.text_input(key=f"ft_f_0x100_checksum_{s}").value == "crc8 0x1D init 0xFF xor 0xFF"
    assert at.text_input(key=f"ft_s_CHG_SWITCH_id_{s}").value == ""
    assert ("The language model filled the rows 0x100, DSG_SWITCH, MCU_Power_off. They count only when you tick Use. Left "
            "out: signal CHG_SWITCH: 'byte 9 bit 0' = 1: a classic CAN frame has the bytes 0 to 7, not 9.") in _texts(at.success)
    assert "model · bit 1 of 0x200 while not tripped" in _texts(at.caption)
    assert "DSG_SWITCH" not in _table_code(at)                       # not before a person ticks Use
    at.checkbox(key=f"ft_s_DSG_SWITCH_use_{s}").check().run()
    assert "DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1 = 1" in _table_code(at)


def test_firmware_without_can_gets_no_frame_table(tmp_path, ui, msvc):
    at = _attached(tmp_path)
    assert "Frame table" not in _texts(at.markdown) and not [c for c in at.checkbox if str(c.key or "").startswith("ft_")]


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


# ------------------------------------------------------------------------------- part 3 of a copy the tables take
IC = "3 · IC"
FOR_A_MODEL = "for a draft by a language model only"
NOT_READ = "The draft from the platform's tables (part 4) does not read this part"


def _ic_part(at):
    """The fold of part 3 as the page draws it: one of its two folds, by the state of the page."""
    (part,) = [e for e in at.expander if (e.key or "").startswith("fold_part_fw_3")]
    return part


def test_part_3_of_a_copy_the_tables_take_starts_folded_and_says_what_it_is_for(tmp_path, ui, msvc):
    at = _attached(tmp_path)
    assert ":green[none]" in _texts(at.markdown)                    # every name of the copy has a row of the tables
    part = _ic_part(at)
    assert part.key == "fold_part_fw_3_tables" and not part.proto.expanded
    assert _heads(at)[IC] == FOR_A_MODEL and NOT_READ in _texts(at.caption)
    assert all(_part_is_open(at, f"fold_part_fw_{n}") for n in "124")       # the other parts start open, as before
    # folded, the part is drawn as before: with a structure it has its form, and nothing of the form is filled
    at.radio(key="fw_structure").set_value("gauge").run()
    assert not at.exception, at.exception
    assert at.text_input(key="fw_form_bus_address").value == "" and _heads(at)[IC] == FOR_A_MODEL
    assert not _ic_part(at).proto.expanded

    # opened by its head, it stays open after another page, and a filled field is counted in the head
    _fold_part(at, "fold_part_fw_3_tables", opened=True)
    at.text_input(key="fw_form_bus_address").set_value("0x0B").run()
    assert not at.exception, at.exception
    assert _heads(at)[IC] == "1 of 5 fields filled · " + FOR_A_MODEL
    at.sidebar.radio[0].set_value("① Pack & cell").run()
    at.sidebar.radio[0].set_value("② Firmware (DUT)").run()
    assert not at.exception, at.exception
    assert _ic_part(at).key == "fold_part_fw_3_tables" and _ic_part(at).proto.expanded
    assert at.text_input(key="fw_form_bus_address").value == "0x0B"

    # an AFE is not drafted from the tables: its part 3 is the one it was
    at.radio(key="fw_structure").set_value("afe").run()
    assert not at.exception, at.exception
    assert _ic_part(at).key == "fold_part_fw_3" and _ic_part(at).proto.expanded
    assert _heads(at)[IC] == "1 of 7 fields filled" and NOT_READ not in _texts(at.caption)


def test_part_3_is_as_it_was_while_a_name_has_no_row_and_stays_open_when_its_form_is_in_use(tmp_path, ui, msvc):
    files = dict(FIRMWARE, **{"Core/Src/app.c": APP_C.replace(
        "void App_RequestShutdown(void)\n{\n",
        "void App_RequestShutdown(void)\n{\n    HAL_GPIO_WritePin_Ex(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);\n")})
    at = _attached(tmp_path, files)
    assert ":red[`HAL_GPIO_WritePin_Ex`]" in _texts(at.markdown)
    # a name the tables lack: no draft from the tables yet, and part 3 is the part it was
    assert _ic_part(at).key == "fold_part_fw_3" and _ic_part(at).proto.expanded
    assert _heads(at)[IC] == "choose the structure first" and NOT_READ not in _texts(at.caption)
    at.radio(key="fw_structure").set_value("gauge").run()
    at.text_input(key="fw_form_chg_state").set_value("command 0x54, bit 2").run()
    assert _heads(at)[IC] == "1 of 5 fields filled"

    # a row of the team fills the name: the tables take the copy now. The form is in use, so the part does not fold
    s = _sha12(at)
    at.text_input(key=f"redby_{s}").set_value("tester of the made-up firmware")
    at.text_input(key=f"redproto_{s}_HAL_GPIO_WritePin_Ex").set_value(
        "void HAL_GPIO_WritePin_Ex(GPIO_TypeDef *port, uint16_t mask, GPIO_PinState state)")
    at.selectbox(key=f"redkind_{s}_HAL_GPIO_WritePin_Ex").set_value("writes a pin").run()
    _button(at, "Keep this row in the team table").click().run()
    assert not at.exception, at.exception
    assert ":red[`HAL_GPIO_WritePin_Ex`]" not in _texts(at.markdown)
    assert _ic_part(at).key == "fold_part_fw_3_tables" and _ic_part(at).proto.expanded
    assert _heads(at)[IC] == "1 of 5 fields filled · " + FOR_A_MODEL and NOT_READ in _texts(at.caption)
    assert at.text_input(key="fw_form_chg_state").value == "command 0x54, bit 2"
