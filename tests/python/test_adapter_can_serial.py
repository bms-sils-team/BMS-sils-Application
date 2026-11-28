"""CAN and serial ports in adapters from the platform's tables (2026-11-28): the FDCAN and UART rows of the tables,
the CAN lines of the board logic, the entry that moves the CAN bus, and whole drafts (bms_core/adapter_rules.py,
bms_core/adapter_board.py; docs/ai_adapter.md).

The firmware is made up for these tests: an STM32G0 application that lets current flow only while a host on the CAN
bus allows it (frame 0x123, byte 0 = 1, at least once a second) and sends a status frame 0x100 in every pass (also as
an STM32G4 application on FDCAN3), and an application that sends three bytes on USART2 in every pass. No real firmware
and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_board as ab
from bms_core import adapter_rules as ar
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from test_adapter_sim_parts import _free

HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
TOOLCHAINS = [pytest.param("msvc", marks=pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found")), "clang"]

MAIN_H = """\
#ifndef MAIN_H
#define MAIN_H
#include "stm32g0xx_hal.h"

void Error_Handler(void);
#endif
"""

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
#include "main.h"

void App_Init(I2C_HandleTypeDef *bus, FDCAN_HandleTypeDef *can);
void App_Run(void);
uint32_t App_HostFrames(void);
uint32_t App_Sent(void);
int App_OutputOn(void);
#endif
"""

APP_C = """\
#include "app.h"

#define GAUGE_ADDRESS 0x16U
#define CMD_MANUFACTURER_ACCESS 0x00U
#define MAC_MFC_ENABLE 0x270CU
#define MAC_MFC_FETS_OFF 0x043DU
#define MAC_EMSHUT_EXIT 0x23A7U
#define HOST_ID 0x123U
#define STATUS_ID 0x100U
#define HOST_TIMEOUT_MS 1000U

static I2C_HandleTypeDef *s_bus;
static FDCAN_HandleTypeDef *s_can;
static uint32_t s_passes;
static uint32_t s_host_frames;
static uint32_t s_last_host_ms;
static uint32_t s_sent;
static int s_host_ok;
static int s_output_on;

static void gauge_word(uint16_t word)
{
    uint8_t data[2];

    data[0] = (uint8_t)(word & 0xFFU);
    data[1] = (uint8_t)(word >> 8);
    (void)HAL_I2C_Mem_Write(s_bus, GAUGE_ADDRESS, CMD_MANUFACTURER_ACCESS, I2C_MEMADD_SIZE_8BIT, data, 2U, 10U);
}

static void output(int on)
{
    if (on != 0) {
        gauge_word(MAC_EMSHUT_EXIT);
    } else {
        gauge_word(MAC_MFC_ENABLE);
        gauge_word(MAC_MFC_FETS_OFF);
    }
    s_output_on = on;
}

void App_Init(I2C_HandleTypeDef *bus, FDCAN_HandleTypeDef *can)
{
    s_bus = bus;
    s_can = can;
    s_passes = 0U;
    s_host_frames = 0U;
    s_host_ok = 0;
    output(0);
}

void HAL_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef *hfdcan, uint32_t RxFifo0ITs)
{
    FDCAN_RxHeaderTypeDef header;
    uint8_t data[8];

    if ((RxFifo0ITs & FDCAN_IT_RX_FIFO0_NEW_MESSAGE) == 0U) {
        return;
    }
    while (HAL_FDCAN_GetRxFifoFillLevel(hfdcan, FDCAN_RX_FIFO0) > 0U) {
        if (HAL_FDCAN_GetRxMessage(hfdcan, FDCAN_RX_FIFO0, &header, data) != HAL_OK) {
            break;
        }
        if ((header.IdType == FDCAN_STANDARD_ID) && (header.Identifier == HOST_ID) &&
            (header.DataLength >= FDCAN_DLC_BYTES_1)) {
            s_host_frames++;
            s_host_ok = (data[0] == 1U) ? 1 : 0;
            s_last_host_ms = HAL_GetTick();
        }
    }
}

static void send_status(void)
{
    FDCAN_TxHeaderTypeDef header;
    uint8_t data[8] = {0};

    if (HAL_FDCAN_GetTxFifoFreeLevel(s_can) == 0U) {
        return;
    }
    header.Identifier = STATUS_ID;
    header.IdType = FDCAN_STANDARD_ID;
    header.TxFrameType = FDCAN_DATA_FRAME;
    header.DataLength = FDCAN_DLC_BYTES_2;
    header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    header.BitRateSwitch = FDCAN_BRS_OFF;
    header.FDFormat = FDCAN_CLASSIC_CAN;
    header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    header.MessageMarker = 0U;
    data[0] = (uint8_t)(s_passes & 0xFFU);
    data[1] = (uint8_t)s_output_on;
    if (HAL_FDCAN_AddMessageToTxFifoQ(s_can, &header, data) == HAL_OK) {
        s_sent++;
    }
}

void App_Run(void)
{
    int allowed;

    s_passes++;
    allowed = ((s_host_frames != 0U) && (s_host_ok != 0) &&
               ((HAL_GetTick() - s_last_host_ms) <= HOST_TIMEOUT_MS)) ? 1 : 0;
    if (allowed != s_output_on) {
        output(allowed);
    }
    send_status();
}

uint32_t App_HostFrames(void) { return s_host_frames; }
uint32_t App_Sent(void) { return s_sent; }
int App_OutputOn(void) { return s_output_on; }
"""

MAIN_C = """\
#include "main.h"
#include "app.h"

I2C_HandleTypeDef hi2c1;
FDCAN_HandleTypeDef hfdcan1;

static void MX_FDCAN1_Init(void)
{
    hfdcan1.Instance = FDCAN1;
    hfdcan1.Init.ClockDivider = FDCAN_CLOCK_DIV1;
    hfdcan1.Init.FrameFormat = FDCAN_FRAME_CLASSIC;
    hfdcan1.Init.Mode = FDCAN_MODE_NORMAL;
    hfdcan1.Init.AutoRetransmission = ENABLE;
    hfdcan1.Init.TransmitPause = DISABLE;
    hfdcan1.Init.ProtocolException = DISABLE;
    hfdcan1.Init.NominalPrescaler = 2;
    hfdcan1.Init.NominalSyncJumpWidth = 1;
    hfdcan1.Init.NominalTimeSeg1 = 13;
    hfdcan1.Init.NominalTimeSeg2 = 2;
    hfdcan1.Init.StdFiltersNbr = 0;
    hfdcan1.Init.ExtFiltersNbr = 0;
    hfdcan1.Init.TxFifoQueueMode = FDCAN_TX_FIFO_OPERATION;
    if (HAL_FDCAN_Init(&hfdcan1) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_FDCAN_ConfigGlobalFilter(&hfdcan1, FDCAN_ACCEPT_IN_RX_FIFO0, FDCAN_REJECT, FDCAN_REJECT_REMOTE,
                                     FDCAN_REJECT_REMOTE) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_FDCAN_ActivateNotification(&hfdcan1, FDCAN_IT_RX_FIFO0_NEW_MESSAGE, 0U) != HAL_OK) {
        Error_Handler();
    }
    if (HAL_FDCAN_Start(&hfdcan1) != HAL_OK) {
        Error_Handler();
    }
}

int main(void)
{
    HAL_Init();
    hi2c1.Instance = I2C1;
    if (HAL_I2C_Init(&hi2c1) != HAL_OK) {
        Error_Handler();
    }
    MX_FDCAN1_Init();
    App_Init(&hi2c1, &hfdcan1);
    while (1) {
        App_Run();
        HAL_Delay(10);
    }
}

void Error_Handler(void)
{
    while (1) {
    }
}
"""

CAN_FIRMWARE = {"Core/Inc/main.h": MAIN_H, "Core/Inc/app.h": APP_H, "Core/Src/app.c": APP_C, "Core/Src/main.c": MAIN_C}
CAN_BOARD = """\
CAN.RX 0x123 every 100 ms while Cmd.HEARTBEAT := 1
CAN_ACK := Cmd.HEARTBEAT
"""

UART_FIRMWARE = {
    "Core/Inc/main.h": MAIN_H,
    "Core/Inc/report.h": """\
#ifndef REPORT_H
#define REPORT_H
#include "main.h"

void Report_Send(UART_HandleTypeDef *uart);
#endif
""",
    "Core/Src/report.c": """\
#include "report.h"

void Report_Send(UART_HandleTypeDef *uart)
{
    uint8_t text[3] = {0x41U, 0x42U, 0x43U};

    (void)HAL_UART_Transmit(uart, text, 3U, 10U);
}
""",
    "Core/Src/main.c": """\
#include "main.h"
#include "report.h"

UART_HandleTypeDef huart2;

int main(void)
{
    HAL_Init();
    huart2.Instance = USART2;
    huart2.Init.BaudRate = 115200;
    huart2.Init.WordLength = UART_WORDLENGTH_8B;
    huart2.Init.StopBits = UART_STOPBITS_1;
    huart2.Init.Parity = UART_PARITY_NONE;
    huart2.Init.Mode = UART_MODE_TX;
    huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
    huart2.Init.OverSampling = UART_OVERSAMPLING_16;
    if (HAL_UART_Init(&huart2) != HAL_OK) {
        Error_Handler();
    }
    while (1) {
        Report_Send(&huart2);
        HAL_Delay(100);
    }
}

void Error_Handler(void)
{
    while (1) {
    }
}
""",
}


CYHAL_UART_FIRMWARE = {
    "source/report.h": """\
#ifndef REPORT_H
#define REPORT_H
#include "cyhal.h"

void report_send(cyhal_uart_t *uart);
#endif
""",
    "source/report.c": """\
#include "report.h"

void report_send(cyhal_uart_t *uart)
{
    uint8_t text[2] = {0x10U, 0x20U};
    size_t length = 2U;

    (void)cyhal_uart_write(uart, text, &length);
    (void)cyhal_uart_putc(uart, 0x30U);
}
""",
    "main.c": """\
#include "cyhal.h"
#include "cybsp.h"
#include "report.h"

static cyhal_uart_t s_uart;

int main(void)
{
    cyhal_uart_cfg_t cfg;

    if (cybsp_init() != CY_RSLT_SUCCESS) {
        for (;;) {
        }
    }
    cfg.data_bits = 8U;
    cfg.stop_bits = 1U;
    cfg.parity = CYHAL_UART_PARITY_NONE;
    cfg.rx_buffer = NULL;
    cfg.rx_buffer_size = 0U;
    if (cyhal_uart_init(&s_uart, P5_1, P5_0, NC, NC, NULL, &cfg) != CY_RSLT_SUCCESS) {
        for (;;) {
        }
    }
    (void)cyhal_uart_set_baud(&s_uart, 115200U, NULL);
    for (;;) {
        report_send(&s_uart);
        cyhal_system_delay_ms(100U);
    }
}
""",
}


def _firmware(tmp: Path, files: dict) -> Path:
    fw = tmp / "fw"
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    return fw


def _board(text: str, **kw) -> ab.Board:
    return ab.parse_board(text, pins={"HOLD": (0, 1)}, pins_spec={"port_pin": r"P([A-K])(\d+)"}, **kw)


class Contract:
    """Steps of the contract of a built DUT with the thresholds of a made-up requirement set."""

    def __init__(self, lib):
        self.lib = lib
        self.F12, self.U12, self.U6, self.I6 = ctypes.c_float * 12, ctypes.c_uint32 * 12, ctypes.c_uint32 * 6, ctypes.c_int32 * 6
        lib.bms_dut_step_v2.argtypes = ([ctypes.c_float] * 4 + [self.F12, self.U12, self.U6, self.I6, self.U6, self.I6]
                                        + [ctypes.POINTER(ctypes.c_int32)] * 2 + [ctypes.POINTER(ctypes.c_uint32)])
        lib.bms_dut_command_v2.argtypes = [ctypes.c_float * 16]
        self.thresholds = self.F12(4.25, 4.15, 2.5, 2.8, 12.0, 1.0, -26.0, -1.0, 55.0, 50.0, -20.0, -15.0)
        self.delays = self.U12(*([5] * 12))
        self.count, self.tripped = self.U6(), self.I6()
        self.commands = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0] + [0.0] * 9

    def command(self, **values) -> None:
        names = list(ab.COMMANDS)
        for k, v in values.items():
            self.commands[names.index(k)] = float(v)
        self.lib.bms_dut_command_v2((ctypes.c_float * 16)(*self.commands))

    def step(self) -> tuple:
        chg, dsg, mask = ctypes.c_int32(), ctypes.c_int32(), ctypes.c_uint32()
        count_out, tripped_out = self.U6(), self.I6()
        rc = self.lib.bms_dut_step_v2(3.7, 3.7, 0.0, 25.0, self.thresholds, self.delays, self.count, self.tripped,
                                      count_out, tripped_out, ctypes.byref(chg), ctypes.byref(dsg), ctypes.byref(mask))
        self.count, self.tripped = count_out, tripped_out
        return rc, chg.value, dsg.value


# --------------------------------------------------------------------------------------------- the tables
def test_the_fdcan_rows_answer_only_for_the_stm32g0_and_the_stm32g4():
    table = ar.load_table("stm32_hal")
    assert {r["name"] for r in table.rows.values() if r.get("op", "").startswith("can_")} >= {
        "HAL_FDCAN_Init", "HAL_FDCAN_Start", "HAL_FDCAN_AddMessageToTxFifoQ", "HAL_FDCAN_GetRxMessage"}
    needs = {"missing_headers": ["stm32g0xx_hal.h"], "functions": [{"name": "HAL_FDCAN_Start", "calls": 1, "where": []}]}
    assert not ar.resolve(needs, table).red
    assert not ar.resolve(dict(needs, missing_headers=["stm32g4xx_hal.h"]), table).red     # the same FDCAN (2026-11-28)
    other = ar.resolve(dict(needs, missing_headers=["stm32h7xx_hal.h"]), table)
    assert [(r["what"], r["name"]) for r in other.red] == [("function", "HAL_FDCAN_Start")]
    assert "for firmware with a header like ^stm32g0 or ^stm32g4 only" in other.red[0]["why"]
    uart = {"missing_headers": ["stm32f4xx_hal.h"], "functions": [{"name": "HAL_UART_Transmit", "calls": 1, "where": []}]}
    assert not ar.resolve(uart, table).red                  # the UART rows answer on every family


def test_a_row_never_calls_the_bus_parts_itself():
    table = ar.load_table("stm32_hal")
    row = dict(table.rows["HAL_FDCAN_GetTxFifoFreeLevel"], returns="SimCan_TxFree(0U)", source="team")
    assert "names SimCan_TxFree" in ar.check_row(row, table)
    row = dict(table.rows["HAL_UART_Transmit"], key="SimSerial_LogKey(0U)", source="team")
    assert "names SimSerial_LogKey" in ar.check_row(row, table)
    row = dict(table.rows["HAL_FDCAN_AddMessageToTxFifoQ"], headers="^stm32g0", source="team")
    assert "headers is a list" in ar.check_row(row, table)
    entry = {"header": "^stm32g0", "rx_fifo0": "HAL_FDCAN_RxFifo0Callback(handle, thresholds)"}
    assert "names thresholds" in ar._check_can_event(entry, table)


def test_the_can_controllers_are_named_by_the_names_the_firmware_uses():
    table = ar.load_table("stm32_hal")
    needs = {"missing_headers": ["stm32g4xx_hal.h"], "functions": [{"name": "HAL_FDCAN_Start", "calls": 1, "where": []}],
             "identifiers": [{"name": "FDCAN3", "uses": 1, "where": ["Core/Src/main.c:12"]},
                             {"name": "FDCAN1", "uses": 2, "where": ["Core/Src/main.c:9", "Core/Src/main.c:40"]}]}
    res = ar.resolve(needs, table)
    assert not res.red and res.instances == {"fdcan_instance_object": ["FDCAN1"], "fdcan3_instance_object": ["FDCAN3"]}
    assert ar.can_controllers(res) == [
        {"controller": 0, "name": "FDCAN1", "where": ["Core/Src/main.c:9", "Core/Src/main.c:40"]},
        {"controller": 2, "name": "FDCAN3", "where": ["Core/Src/main.c:12"]}]
    assert ar.can_controllers(ar.resolve(dict(needs, missing_headers=["stm32h7xx_hal.h"]), table)) == []
    assert "has 0 groups" in ar._check_can_event({"header": "^stm32g0", "controllers": "^FDCAN[1-3]$"}, table)


def test_only_a_firmware_with_can_gets_the_can_files():
    assert ar.glue_text(False) == ar.GLUE_TEXT
    assert "void SilSdk_CanEvents(void);" in ar.glue_text(True) and "SilSdk_CanEvents" not in ar.GLUE_TEXT
    assert ar.draft_parts([{"op": "pin_write"}]) == ["virtual_gauge", "sim_mcu", "gauge_smbus"]
    assert ar.draft_parts([{"op": "can_send"}, {"op": "serial_write"}])[-2:] == ["sim_can", "sim_serial"]


# --------------------------------------------------------------------------------------------- the board
def test_can_lines_of_the_board_logic():
    b = _board("chg := Cmd.CHARGE_REQUEST AND NOT Cmd.DISCHARGE_REQUEST\n"
               "CAN.RX 0x030 every 100 ms while Cmd.HEARTBEAT := chg, NOT chg, 0, 0x7F, 255\n"
               "CAN2.RX 0x18FF50E5 extended on rise(Cmd.FAULT_RESET) := 1\n"
               "CAN_ACK := Cmd.HEARTBEAT\nCAN_Power_off := MCU.HOLD = Low\n")
    first, second = b.frames
    assert (first["controller"], first["id"], first["extended"], first["period_ms"]) == (0, 0x030, False, 100)
    assert first["when"] == ("cmd", "HEARTBEAT") and first["data"][2:] == [0, 0x7F, 255] and first["data"][0][0] == "and"
    assert (second["controller"], second["id"], second["extended"], second["on"][0]) == (1, 0x18FF50E5, True, "rise")
    assert b.can_ack == ("cmd", "HEARTBEAT") and b.can_power_off == ("not", ("pin", "HOLD", (0, 1))) and b.uses_can
    plain = _board("MCU_Power_off := MCU.HOLD = Low\n")
    assert not plain.uses_can and plain.can_ack == ("const", 1) and plain.can_power_off == ("const", 0)


@pytest.mark.parametrize("line, words", [
    ("CAN.RX 0x800 every 100 ms := 1", "is no 11-bit identifier"),
    ("CAN.RX 0x123 every 50 ms := 1", "a multiple of 100 ms"),
    ("CAN.RX 0x123 every 150 ms := 1", "a multiple of 100 ms"),
    ("CAN.RX 0x123 on Cmd.BUTTON := 1", "after on comes rise"),
    ("CAN.RX 0x123 every 100 ms := 1, 2, 3, 4, 5, 6, 7, 8, 9", "1 to 8 bytes"),
    ("CAN.RX 0x123 every 100 ms := 256", "more than 255"),
    ("CAN.RX 0x123 every 100 ms while Cmd.NOPE := 1", "Cmd.NOPE is no command"),
    ("CAN.RX 0x123 := 1", "a CAN line is"),
    ("CAN_ACK := Cmd.HEARTBEAT\nCAN_ACK := 1", "set twice"),
])
def test_a_can_line_that_is_not_taken_says_why(line, words):
    with pytest.raises(ab.BoardError, match=words):
        _board(line)


def test_a_board_with_can_lines_needs_firmware_with_a_can_controller():
    board = _board(CAN_BOARD)
    with pytest.raises(ab.BoardError, match="uses no CAN controller"):
        ab.entry_file(board, series_cells=4, charger_voltage_v=16.8)
    entry = ab.entry_file(board, series_cells=4, charger_voltage_v=16.8, can=True)["content"]
    assert '#include "sim_can.h"' in entry and "SimCan_PowerOn();" in entry and "sil_mcu_reset();" in entry
    assert "SimCan_BusTick(c, ((can_ack != 0) && (can_off == 0)) ? 1 : 0);" in entry
    assert "sil_frame_send(0U, 0x123UL, 0, 1U, s_frame_data[0]);" in entry and "s_frame_wait[0] = 100;" in entry
    assert "(void)SimMcu_Run(SilSdk_CanEvents);" in entry
    plain = ab.entry_file(_board(""), series_cells=4, charger_voltage_v=16.8)["content"]
    assert "SimCan" not in plain and "sim_can.h" not in plain and "SimSerial" not in plain and "s_time_ms" not in plain


# --------------------------------------------------------------------------------------------- whole drafts
@needs_clang
@pytest.mark.parametrize("toolchain", TOOLCHAINS)
def test_a_can_firmware_from_the_tables_hears_the_host_and_lets_go_without_it(tmp_path, toolchain):
    fw = _firmware(tmp_path, CAN_FIRMWARE)
    backend = ar.RulesBackend(folder=fw, board=CAN_BOARD, series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain=toolchain)
    assert record["status"] == "draft_built", record["reason"]
    names = [f["path"] for f in record["draft"]["files"]]
    assert names == ["sil_sdk.h", "stm32g0xx_hal.h", "sil_glue.h", "sil_stubs.c", "sil_main.c", "sil_entry.c"]
    assert {p["name"] for p in record["draft"]["platform_parts"]} == {"virtual_gauge", "sim_mcu", "gauge_smbus", "sim_can"}
    stubs = (tmp_path / "work" / aa.ADAPTER_DIR / "sil_stubs.c").read_text(encoding="ascii")
    assert "HAL_FDCAN_RxFifo0Callback((FDCAN_HandleTypeDef *)handle, FDCAN_IT_RX_FIFO0_NEW_MESSAGE);" in stubs
    assert "HAL_FDCAN_TxBufferCompleteCallback" not in stubs     # the firmware defines no such callback
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 7, probes["rows"]
    assert all(c["ok"] for c in probes["system"]["checks"]), probes["system"]["checks"]
    frames = {(e["direction"], e["id"]): e for e in probes["frames"]["can"]}
    sent, host = frames[("sent", "0x100")], frames[("board", "0x123")]
    assert sent["frames"] >= 130 and sent["dlc"] == 2 and sent["min_gap_ms"] == sent["max_gap_ms"] == 100
    assert host["frames"] == 140 and host["dropped"] == 0 and host["bytes"] == "01"
    assert probes["frames"]["notices"] == [] and probes["frames"]["can_started"] == [0]
    approved = aa.approve(tmp_path / "work", by="tester of the made-up firmware")
    lib = ctypes.CDLL(str(Path(approved["build"]["dll_path"])))
    contract = Contract(lib)
    try:
        contract.command(HEARTBEAT=0)                            # no host on the bus
        lib.bms_dut_reset_v2()
        contract.command(HEARTBEAT=0)
        quiet = [contract.step() for _ in range(5)]
        assert quiet[-1] == (0, 0, 0)                            # the firmware keeps the gauge in EMSHUT
        contract.command(HEARTBEAT=1)                            # the host allows: frame 0x123 [01] every period
        heard = [contract.step() for _ in range(3)]
        assert heard[-1] == (0, 1, 1)
        contract.command(HEARTBEAT=0)                            # the host is gone
        gone = [contract.step() for _ in range(14)]
        assert gone[8] == (0, 1, 1)                              # within the 1 s of the firmware
        assert gone[-1] == (0, 0, 0)                             # then it lets go
    finally:
        _free(lib)


@needs_clang
def test_an_stm32g4_firmware_on_fdcan3_takes_the_same_rows_and_the_third_controller(tmp_path):
    files = {rel: text.replace("stm32g0xx_hal.h", "stm32g4xx_hal.h").replace("hfdcan1.Instance = FDCAN1;",
                                                                             "hfdcan1.Instance = FDCAN3;")
             for rel, text in CAN_FIRMWARE.items()}
    fw = _firmware(tmp_path, files)
    backend = ar.RulesBackend(folder=fw, board=CAN_BOARD.replace("CAN.RX", "CAN3.RX"), series_cells=4,
                              charger_voltage_v=16.8, team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain="clang")
    assert record["status"] == "draft_built", record["reason"]
    assert [f["path"] for f in record["draft"]["files"]][:2] == ["sil_sdk.h", "stm32g4xx_hal.h"]
    sdk = (tmp_path / "work" / aa.ADAPTER_DIR / "sil_sdk.h").read_text(encoding="ascii")    # the declarations
    stubs = (tmp_path / "work" / aa.ADAPTER_DIR / "sil_stubs.c").read_text(encoding="ascii")
    assert "#define FDCAN3 (&SilStm32_Fdcan3)" in sdk and "FDCAN_GlobalTypeDef SilStm32_Fdcan3 = {2U};" in stubs
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 7, probes["rows"]
    assert all(c["ok"] for c in probes["system"]["checks"]), probes["system"]["checks"]
    frames = {(e["controller"], e["direction"], e["id"]): e for e in probes["frames"]["can"]}
    assert frames[(2, "board", "0x123")]["frames"] == 140 and frames[(2, "sent", "0x100")]["frames"] >= 130
    assert probes["frames"]["can_started"] == [2] and probes["frames"]["notices"] == []


@needs_clang
def test_a_uart_firmware_keeps_what_it_sends(tmp_path):
    fw = _firmware(tmp_path, UART_FIRMWARE)
    backend = ar.RulesBackend(folder=fw, board="", series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain="clang")
    assert record["status"] == "draft_built", record["reason"]
    assert {p["name"] for p in record["draft"]["platform_parts"]} == {"virtual_gauge", "sim_mcu", "gauge_smbus",
                                                                     "sim_serial"}
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 1, probes["rows"]
    port = probes["frames"]["serial"][0]
    assert (port["key"], port["bytes"] % 3) == (2, 0) and port["last"].endswith("41 42 43")
    assert port["writes"] >= 130 and "can" not in probes["frames"] and probes["frames"]["notices"] == []


@needs_clang
def test_the_command_line_shows_the_frames_of_the_probes(tmp_path, capsys):
    from bms_core.cli import main
    fw = _firmware(tmp_path, CAN_FIRMWARE)
    board = tmp_path / "board.txt"
    board.write_text(CAN_BOARD.replace("CAN_ACK := Cmd.HEARTBEAT", "CAN_ACK := 0"), encoding="utf-8")
    code = main(["adapter-draft", str(fw), "--backend", "rules", "--board", str(board), "--work", str(tmp_path / "work"),
                 "--toolchain", "clang", "--team-dir", str(tmp_path / "rows")])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "CAN 0 0x123: the board sent 140 frame(s), every 100 ms; last bytes 01" in out
    assert "CAN 0 0x100" not in out                              # nobody acknowledges: nothing goes out
    assert "note: the firmware started CAN controller 0 and sent no frame on it" in out
    # the first frame waits from the first pass on: every later period finds it unacknowledged
    assert "note: frames of CAN controller 0 waited without an acknowledge in 139 period(s)" in out


@needs_clang
def test_a_cyhal_uart_firmware_keeps_what_it_writes_and_puts(tmp_path):
    fw = _firmware(tmp_path, CYHAL_UART_FIRMWARE)
    backend = ar.RulesBackend(folder=fw, board="", series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain="clang")
    assert record["status"] == "draft_built", record["reason"]
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 2, probes["rows"]
    port = probes["frames"]["serial"][0]
    assert port["key"] == (5 << 8) | 1 and port["writes"] == 2 * port["bytes"] // 3 and port["last"].endswith("10 20 30")
