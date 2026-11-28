"""The frame table of the board logic (2026-11-28): measured values of the pack in the frames the board sends to the
firmware, the frames of the firmware read back as signals, and the switches in series with the FETs of the virtual
gauge (bms_core/adapter_board.py, bms_core/adapter_rules.py; docs/ai_adapter.md, "The frame table").

The firmware is made up for these tests: an STM32G0 application with a gauge IC and FDCAN1 that hears a CAN current
sensor (frame 0x100: the current in 10 mA, the temperature, a counter and a CRC-8 that it checks), keeps the FETs of its
gauge on while it hears the sensor, closes a contactor node over CAN (frame 0x200, bit 0 the charge path, bit 1 the
discharge path), opens the discharge path itself after three frames below -50 A, and asks a power node to cut its
supply (frame 0x201, byte 0 = 0xA5) when the board calls App_RequestShutdown(). No real firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_board as ab
from bms_core import adapter_rules as ar
from test_adapter_can_serial import MAIN_C, MAIN_H, TOOLCHAINS, _firmware, needs_clang
from test_adapter_sim_parts import _free

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
#include "main.h"

void App_Init(I2C_HandleTypeDef *bus, FDCAN_HandleTypeDef *can);
void App_Run(void);
void App_RequestShutdown(void);
#endif
"""

APP_C = """\
#include "app.h"

#define GAUGE_ADDRESS 0x16U
#define CMD_MANUFACTURER_ACCESS 0x00U
#define MAC_MFC_ENABLE 0x270CU
#define MAC_MFC_FETS_OFF 0x043DU
#define MAC_EMSHUT_EXIT 0x23A7U
#define SENSOR_ID 0x100U
#define CONTACTOR_ID 0x200U
#define SENSOR_TIMEOUT_MS 500U
#define TRIP_MA (-50000L)
#define TRIP_FRAMES 3U

static I2C_HandleTypeDef *s_bus;
static FDCAN_HandleTypeDef *s_can;
static uint32_t s_sensor_frames;
static uint32_t s_last_sensor_ms;
static uint8_t s_last_counter;
static int32_t s_current_ma;
static int32_t s_temperature_c;
static uint32_t s_over;
static int s_tripped;
static int s_output_on;
static int s_shutdown;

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

/* CRC-8 SAE J1850: polynomial 0x1D, init 0xFF, final xor 0xFF */
static uint8_t crc8_j1850(const uint8_t *data, uint32_t n)
{
    uint8_t crc = 0xFFU;
    uint32_t i;
    uint32_t b;

    for (i = 0U; i < n; i++) {
        crc ^= data[i];
        for (b = 0U; b < 8U; b++) {
            if ((crc & 0x80U) != 0U) {
                crc = (uint8_t)((uint8_t)(crc << 1) ^ 0x1DU);
            } else {
                crc = (uint8_t)(crc << 1);
            }
        }
    }
    return (uint8_t)(crc ^ 0xFFU);
}

void App_Init(I2C_HandleTypeDef *bus, FDCAN_HandleTypeDef *can)
{
    s_bus = bus;
    s_can = can;
    s_sensor_frames = 0U;
    s_over = 0U;
    s_tripped = 0;
    s_shutdown = 0;
    output(0);
}

static void take_sensor(const uint8_t data[8])
{
    uint8_t counter = (uint8_t)(data[3] & 0x0FU);

    if (crc8_j1850(data, 4U) != data[4]) {
        return;
    }
    if ((s_sensor_frames != 0U) && (counter != (uint8_t)((s_last_counter + 1U) & 0x0FU))) {
        s_last_counter = counter;
        return;
    }
    s_last_counter = counter;
    s_current_ma = 10L * (int32_t)(int16_t)((uint16_t)data[0] | (uint16_t)((uint16_t)data[1] << 8));
    s_temperature_c = (int32_t)data[2] - 40;
    s_sensor_frames++;
    s_last_sensor_ms = HAL_GetTick();
    if (s_current_ma < TRIP_MA) {
        s_over++;
        if (s_over >= TRIP_FRAMES) {
            s_tripped = 1;
        }
    } else {
        s_over = 0U;
    }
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
        switch (header.Identifier) {
        case SENSOR_ID:
            if ((header.IdType == FDCAN_STANDARD_ID) && (header.DataLength == FDCAN_DLC_BYTES_5)) {
                take_sensor(data);
            }
            break;
        default:
            break;
        }
    }
}

static int sensor_heard(void)
{
    return ((s_sensor_frames != 0U) && ((HAL_GetTick() - s_last_sensor_ms) <= SENSOR_TIMEOUT_MS)) ? 1 : 0;
}

static void send_contactor(void)
{
    FDCAN_TxHeaderTypeDef header;
    uint8_t data[8] = {0};
    int heard = sensor_heard();

    if (HAL_FDCAN_GetTxFifoFreeLevel(s_can) == 0U) {
        return;
    }
    header.Identifier = CONTACTOR_ID;
    header.IdType = FDCAN_STANDARD_ID;
    header.TxFrameType = FDCAN_DATA_FRAME;
    header.DataLength = FDCAN_DLC_BYTES_1;
    header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    header.BitRateSwitch = FDCAN_BRS_OFF;
    header.FDFormat = FDCAN_CLASSIC_CAN;
    header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    header.MessageMarker = 0U;
    data[0] = (uint8_t)((heard != 0) ? 0x01U : 0x00U);
    data[0] = (uint8_t)(data[0] | (((heard != 0) && (s_tripped == 0)) ? 0x02U : 0x00U));
    (void)HAL_FDCAN_AddMessageToTxFifoQ(s_can, &header, data);
}

static void send_power(void)
{
    FDCAN_TxHeaderTypeDef header;
    uint8_t data[8] = {0};

    if ((s_shutdown == 0) || (HAL_FDCAN_GetTxFifoFreeLevel(s_can) == 0U)) {
        return;
    }
    header.Identifier = 0x201U;
    header.IdType = FDCAN_STANDARD_ID;
    header.TxFrameType = FDCAN_DATA_FRAME;
    header.DataLength = FDCAN_DLC_BYTES_1;
    header.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    header.BitRateSwitch = FDCAN_BRS_OFF;
    header.FDFormat = FDCAN_CLASSIC_CAN;
    header.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    header.MessageMarker = 0U;
    data[0] = 0xA5U;
    (void)HAL_FDCAN_AddMessageToTxFifoQ(s_can, &header, data);
}

void App_RequestShutdown(void)
{
    s_shutdown = 1;
}

void App_Run(void)
{
    int heard = sensor_heard();

    if (heard != s_output_on) {
        output(heard);
    }
    send_contactor();
    send_power();
}
"""

FRAME_FIRMWARE = {"Core/Inc/main.h": MAIN_H, "Core/Inc/app.h": APP_H, "Core/Src/app.c": APP_C, "Core/Src/main.c": MAIN_C}
SENSOR = """\
CAN.RX 0x100 every 100 ms while Cmd.HEARTBEAT := 0, 0, 0, 0, 0
CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 100
CAN.RX 0x100 byte 2 := Pack.Temperature_C + 40
CAN.RX 0x100 byte 3 bits 0-3 := counter
CAN.RX 0x100 byte 4 := crc8 0x1D init 0xFF xor 0xFF
"""
NODES = """\
SHUTDOWN_REQUEST := call App_RequestShutdown()
CHG_SWITCH := CAN.TX 0x200 byte 0 bit 0
DSG_SWITCH := CAN.TX 0x200 byte 0 bit 1
MCU_Power_off := CAN.TX 0x201 byte 0 = 0xA5
"""
FRAME_BOARD = SENSOR + NODES


#: made-up firmware for the scan of frames: identifiers in an if/else if, a value in big-endian order, an extended
#: frame whose bit is set in a helper (one call deep, read) that hands on to another helper (two calls deep, not read)
SCAN_FIRMWARE = {
    "Core/Inc/main.h": MAIN_H,
    "Core/Inc/scan.h": "#ifndef SCAN_H\n#define SCAN_H\n#include \"main.h\"\n\nvoid Scan_Receive(void);\nvoid Scan_Send(void);\n#endif\n",
    "Core/Src/scan.c": """\
#include "scan.h"

#define CURRENT_ID 0x0CF00400U

extern FDCAN_HandleTypeDef hfdcan1;
static uint16_t s_vmax_mv;
static int16_t s_ipack_ca;
static uint8_t s_dsg_on;
static uint8_t s_flags;

static void fill_more(uint8_t *p)
{
    p[1] = s_flags;
}

static void fill_status(uint8_t *out)
{
    out[0] = (uint8_t)((s_dsg_on != 0U) ? 0x02U : 0x00U);
    fill_more(out);
}

void Scan_Receive(void)
{
    FDCAN_RxHeaderTypeDef rx;
    uint8_t d[8];

    if (HAL_FDCAN_GetRxMessage(&hfdcan1, FDCAN_RX_FIFO0, &rx, d) != HAL_OK) {
        return;
    }
    if (rx.Identifier == 0x321U) {
        s_vmax_mv = (uint16_t)(((uint16_t)d[0] << 8) | d[1]);
    } else if (rx.Identifier == CURRENT_ID) {
        s_ipack_ca = (int16_t)(d[2] | (d[3] << 8));
    }
}

void Scan_Send(void)
{
    FDCAN_TxHeaderTypeDef tx;
    uint8_t d[8] = {0};

    tx.Identifier = 0x18FF02A0U;
    tx.IdType = FDCAN_EXTENDED_ID;
    tx.TxFrameType = FDCAN_DATA_FRAME;
    tx.DataLength = FDCAN_DLC_BYTES_2;
    tx.ErrorStateIndicator = FDCAN_ESI_ACTIVE;
    tx.BitRateSwitch = FDCAN_BRS_OFF;
    tx.FDFormat = FDCAN_CLASSIC_CAN;
    tx.TxEventFifoControl = FDCAN_NO_TX_EVENTS;
    tx.MessageMarker = 0U;
    fill_status(d);
    (void)HAL_FDCAN_AddMessageToTxFifoQ(&hfdcan1, &tx, d);
}
""",
    "Core/Src/main.c": """\
#include "main.h"
#include "scan.h"

FDCAN_HandleTypeDef hfdcan1;

int main(void)
{
    HAL_Init();
    hfdcan1.Instance = FDCAN1;
    (void)HAL_FDCAN_Init(&hfdcan1);
    (void)HAL_FDCAN_Start(&hfdcan1);
    while (1) {
        Scan_Receive();
        Scan_Send();
    }
}

void Error_Handler(void)
{
    while (1) {
    }
}
""",
}


#: made-up firmware for the scan of frames with helpers: a send function that takes the identifier, the bytes and the
#: length (its callers give them: one call up), and a handler of received frames that takes the header and the bytes
HELPER_FIRMWARE = {
    "Core/Inc/main.h": MAIN_H,
    "Core/Inc/scan.h": "#ifndef SCAN_H\n#define SCAN_H\n#include \"main.h\"\n\nvoid Scan_Receive(void);\nvoid Scan_Send(void);\n#endif\n",
    "Core/Src/scan.c": """\
#include "scan.h"

#define POWER_ID 0x0F0U

typedef struct {
    uint8_t flags;
} Status;

extern FDCAN_HandleTypeDef hfdcan1;
static int16_t s_pack_temp_c;
static uint8_t s_contactor_cmd;
static Status g_status;

static HAL_StatusTypeDef tx_std(uint16_t id, const uint8_t *bytes, uint32_t len)
{
    FDCAN_TxHeaderTypeDef h = {0};

    h.Identifier = id;
    h.IdType = FDCAN_STANDARD_ID;
    h.TxFrameType = FDCAN_DATA_FRAME;
    h.DataLength = len;
    h.FDFormat = FDCAN_CLASSIC_CAN;
    return HAL_FDCAN_AddMessageToTxFifoQ(&hfdcan1, &h, bytes);
}

static void on_frame(const FDCAN_RxHeaderTypeDef *h, const uint8_t *b)
{
    if (h->Identifier == 0x0C1U) {
        s_pack_temp_c = (int16_t)((int16_t)b[0] - 40);
    }
}

void Scan_Receive(void)
{
    FDCAN_RxHeaderTypeDef rx;
    uint8_t rx_data[8];

    while (HAL_FDCAN_GetRxMessage(&hfdcan1, FDCAN_RX_FIFO0, &rx, rx_data) == HAL_OK) {
        on_frame(&rx, rx_data);
    }
}

void Scan_Send(void)
{
    uint8_t d[8] = {0};
    uint8_t p[8] = {0};

    d[0] = (uint8_t)((s_contactor_cmd != 0U) ? 0x01U : 0x00U);
    d[1] = g_status.flags;
    (void)tx_std(0x18AU, d, FDCAN_DLC_BYTES_2);
    p[0] = 0xA5U;
    (void)tx_std(POWER_ID, p, FDCAN_DLC_BYTES_1);
}
""",
    "Core/Src/main.c": SCAN_FIRMWARE["Core/Src/main.c"],
}


def _scan(tmp_path: Path, files: dict) -> dict:
    from bms_core import adapter_surface
    from bms_core import dut_build_clang as dbc
    fw = _firmware(tmp_path, files)
    texts = ar.firmware_texts(fw)
    clang = dbc.find_clang()
    found = adapter_surface.scan_copy(fw, texts, clang=clang)
    res = ar.resolve(found["needs"], ar.choose_table(found["needs"]["missing_headers"]))
    assert not res.red, res.red
    return ar.frame_scan(res, texts, fw, clang=clang, left_out=[o["path"] for o in found["left_out"]])


def _board(text: str, **kw) -> ab.Board:
    return ab.parse_board(text, pins={"HOLD": (0, 1)}, pins_spec={"port_pin": r"P([A-K])(\d+)"},
                          functions=["App_RequestShutdown"], **kw)


def _crc8_j1850(data: bytes) -> int:
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1D) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ 0xFF


class Pack:
    """Steps of the contract of a built DUT with chosen pack values and the thresholds of a made-up requirement set
    (the over-current in discharge trips the virtual gauge at -26 A after 5 periods)."""

    def __init__(self, lib):
        self.lib = lib
        self.F12, self.U12, self.U6, self.I6 = ctypes.c_float * 12, ctypes.c_uint32 * 12, ctypes.c_uint32 * 6, ctypes.c_int32 * 6
        lib.bms_dut_step_v2.argtypes = ([ctypes.c_float] * 4 + [self.F12, self.U12, self.U6, self.I6, self.U6, self.I6]
                                        + [ctypes.POINTER(ctypes.c_int32)] * 2 + [ctypes.POINTER(ctypes.c_uint32)])
        lib.bms_dut_command_v2.argtypes = [ctypes.c_float * 16]
        lib.bms_dut_telemetry_v2.argtypes = [ctypes.c_float * 8]
        self.thresholds = self.F12(4.25, 4.15, 2.5, 2.8, 12.0, 1.0, -26.0, -1.0, 55.0, 50.0, -20.0, -15.0)
        self.delays = self.U12(*([5] * 12))
        self.count, self.tripped = self.U6(), self.I6()
        self.commands = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0] + [0.0] * 9

    def reset(self) -> "Pack":
        """A power-on of the board, with the state of the contract (counters, trips) from the start again."""
        self.lib.bms_dut_reset_v2()
        self.count, self.tripped = self.U6(), self.I6()
        self.commands = [1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0] + [0.0] * 9
        return self

    def command(self, **values) -> None:
        names = list(ab.COMMANDS)
        for k, v in values.items():
            self.commands[names.index(k)] = float(v)
        self.lib.bms_dut_command_v2((ctypes.c_float * 16)(*self.commands))

    def step(self, current: float = 0.0) -> tuple:
        chg, dsg, mask = ctypes.c_int32(), ctypes.c_int32(), ctypes.c_uint32()
        count_out, tripped_out = self.U6(), self.I6()
        rc = self.lib.bms_dut_step_v2(3.7, 3.6, current, 25.0, self.thresholds, self.delays, self.count, self.tripped,
                                      count_out, tripped_out, ctypes.byref(chg), ctypes.byref(dsg), ctypes.byref(mask))
        self.count, self.tripped = count_out, tripped_out
        return rc, chg.value, dsg.value

    def supplied(self) -> bool:
        values = (ctypes.c_float * 8)()
        self.lib.bms_dut_telemetry_v2(values)
        return values[6] == 1.0


# --------------------------------------------------------------------------------------------- the language
def test_fields_of_a_frame_carry_values_counters_checksums_and_conditions():
    b = _board("chg := Cmd.CHARGE_REQUEST\n" + SENSOR + "CAN.RX 0x101 on rise(Cmd.FAULT_RESET) := 0, 0, 0, 0\n"
               "CAN.RX 0x101 bytes 0-1 big := Pack.Voltage_V * 100\nCAN.RX 0x101 byte 2 bit 5 := chg\n"
               "CAN.RX 0x101 byte 2 bits 0-3 signed := -3\nCAN.RX 0x101 byte 3 := sum8\n")
    sensor, other = b.frames
    kinds = [(fd["kind"], fd["first"], fd["length"], fd["big"], fd["signed"]) for fd in sensor["fields"]]
    assert kinds == [("value", 0, 16, False, True), ("value", 16, 8, False, False), ("counter", 24, 4, False, False),
                     ("checksum", 32, 8, False, False)]
    current = sensor["fields"][0]
    assert (current["value"], current["factor"], current["offset"]) == ("Current_A", 100.0, 0.0)
    assert (sensor["fields"][1]["value"], sensor["fields"][1]["offset"]) == ("Temperature_C", 40.0)
    assert (sensor["fields"][3]["algo"], sensor["fields"][3]["poly"], sensor["fields"][3]["init"],
            sensor["fields"][3]["xor"]) == ("crc8", 0x1D, 0xFF, 0xFF)
    voltage, bit, const, checksum = other["fields"]
    assert (voltage["kind"], voltage["big"], voltage["first"], voltage["length"]) == ("value", True, 0, 16)
    assert bit["kind"] == "condition" and bit["tree"] == ("cmd", "CHARGE_REQUEST") and bit["first"] == 21
    assert (const["kind"], const["raw"], const["signed"]) == ("const", -3, True) and checksum["algo"] == "sum8"
    assert [(k, fd["value"]) for k, fd in b.value_fields] == [(0, "Current_A"), (0, "Temperature_C"), (1, "Voltage_V")]
    divided = _board("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 := Pack.MaxCell_V / 0.02 - 100\n").frames[0]
    assert divided["fields"][0]["factor"] == pytest.approx(50.0) and divided["fields"][0]["offset"] == -100.0


def test_signals_of_the_frames_of_the_firmware_and_the_switches():
    b = _board(NODES + "seen := CAN.TX 0x200 byte 0 bit 1 AND NOT CAN2.TX 0x18FF0001 extended byte 7 bits 4-5 = 2\n"
               "MCU_Wake := rise(Cmd.BUTTON) OR seen\n")
    assert b.tx_frames == [(0, 0x200, False), (0, 0x201, False), (1, 0x18FF0001, True)]
    assert [(s["frame"], s["byte"], s["first"], s["length"], s["equals"]) for s in b.signals] == [
        (0, 0, 0, 1, 1), (0, 0, 1, 1, 1), (1, 0, 0, 8, 0xA5), (2, 7, 4, 2, 2)]
    assert b.switches == {"CHG_SWITCH": ("tx", 0, "CAN.TX 0x200 byte 0 bit 0"),
                          "DSG_SWITCH": ("tx", 1, "CAN.TX 0x200 byte 0 bit 1")}
    assert b.slots["MCU_Power_off"] == ("tx", 2, "CAN.TX 0x201 byte 0 = 0xA5") and b.uses_can
    assert ab._text_of(b.names["seen"]) == "(CAN.TX 0x200 byte 0 bit 1 AND NOT CAN2.TX 0x18FF0001 extended byte 7 bits 4-5 = 2)"
    plain = _board("DSG_SWITCH := MCU.HOLD = High\n")
    assert plain.switches == {"DSG_SWITCH": ("pin", "HOLD", (0, 1))} and not plain.uses_can and not plain.signals


@pytest.mark.parametrize("text, words", [
    ("CAN.RX 0x100 byte 0 := 1", "no CAN.RX line sends the frame 0x100"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 1 := 1", "beyond the 1 byte"),
    ("CAN.RX 0x100 every 100 ms := 7, 0\nCAN.RX 0x100 byte 0 := 1", "byte 0 of the frame 0x100 is given by its CAN.RX line"),
    ("CAN.RX 0x100 every 100 ms := 0, 0\nCAN.RX 0x100 bytes 0-1 little := 1\nCAN.RX 0x100 byte 1 bit 3 := 1",
     "bit 3 of byte 1 of the frame 0x100 is given twice"),
    ("CAN.RX 0x100 every 100 ms := 0, 0\nCAN.RX 0x100 bytes 0-1 := Pack.Current_A", "little or big"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 := Pack.Current_A > 1", "a measured value never stands"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 := Pack.Power_W", "Pack.Power_W is no measured value"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 := 300", "8 bit\\(s\\) do not hold"),
    ("CAN.RX 0x100 every 100 ms := 0, 0\nCAN.RX 0x100 byte 0 bits 0-3 := crc8 0x1D", "a checksum is one whole byte"),
    ("CAN.RX 0x100 every 100 ms := 0, 0\nCAN.RX 0x100 byte 0 := xor8\nCAN.RX 0x100 byte 1 := sum8", "has one checksum"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 signed := Cmd.BUTTON", "never a signed value"),
    ("CAN.RX 0x100 every 100 ms := 0\nCAN.RX 0x100 byte 0 := Cmd.BUTTON < 1", "it compares nothing"),
    ("CAN.RX 0x100 every 100 ms := 0, 0, 0, 0, 0, 0\nCAN.RX 0x100 bytes 0-4 little := 1", "2 to 4 bytes"),
    ("MCU_Power_off := Pack.Current_A", "Pack.Current_A is a measured value of the pack"),
    ("MCU_Power_off := CAN.TX 0x201 byte 0", "gives a number: write = <value>"),
    ("MCU_Power_off := CAN.TX 0x201 byte 0 bits 0-1 = 4", "2 bit\\(s\\) hold 0 to 3"),
    ("MCU_Power_off := CAN.TX 0x201", "a signal of a frame of the firmware is"),
    ("CAN.TX 0x201 byte 0 bit 0 := 1", "the board reads it and sets nothing"),
    ("DSG_SWITCH := 1\nDSG_SWITCH := 0", "set twice"),
])
def test_a_line_of_the_frame_table_that_is_not_taken_says_why(text, words):
    with pytest.raises(ab.BoardError, match=words):
        _board(text)


def test_an_entry_without_the_lines_of_the_table_holds_none_of_their_code():
    plain = ab.entry_file(_board("CAN.RX 0x123 every 100 ms := 1\n"), series_cells=4, charger_voltage_v=16.8,
                          can=True)["content"]
    for word in ("s_values", "sil_put", "sil_tx_", "SilBoard_", "s_switch", "sil_board_clear", "float.h"):
        assert word not in plain
    with pytest.raises(ab.BoardError, match="uses no CAN controller"):
        ab.entry_file(_board(NODES), series_cells=4, charger_voltage_v=16.8)
    pins_only = ab.entry_file(_board("DSG_SWITCH := MCU.HOLD = High\n"), series_cells=4, charger_voltage_v=16.8)["content"]
    assert "*discharge_enable_out = ((VGauge_DischargeFetOn() != 0) && (dsg_switch != 0)) ? 1 : 0;" in pins_only
    assert "*charge_enable_out = VGauge_ChargeFetOn();" in pins_only and "SimCan" not in pins_only


@pytest.mark.parametrize("cells, stack", [(1, "vmax;"), (2, "vmax + vmin;"), (3, "vmax + vmin + 0.5f * (vmax + vmin);"),
                                          (4, "vmax + vmin + 1.0f * (vmax + vmin);")])
def test_the_entry_gives_the_stack_voltage_as_the_virtual_gauge_does(cells, stack):
    board = _board("CAN.RX 0x100 every 100 ms := 0, 0\nCAN.RX 0x100 bytes 0-1 little := Pack.Voltage_V * 100\n")
    entry = ab.entry_file(board, series_cells=cells, charger_voltage_v=16.8, can=True)["content"]
    assert f"    s_values[3] = {stack}\n" in entry


def test_the_code_of_the_table_compares_no_contract_input():
    entry = ab.entry_file(_board(FRAME_BOARD), series_cells=4, charger_voltage_v=16.8, can=True,
                          shutdown_header="Core/Inc/app.h")
    items = aa.review_items([dict(entry, path=ab.ENTRY_NAME)])
    assert [i["text"][:20] for i in items] == ["if (thresholds == NU"]     # the NULL check, as without the table
    text = entry["content"]
    assert "    sil_values_take(max_group_voltage_v, min_group_voltage_v, pack_current_a, temperature_c);\n" in text
    assert "s_frame_data[0][4] = sil_crc8(s_frame_data[0], 5U, 4U, 0x1DU, 0xFFU, 0xFFU);" in text
    assert "FET permissions = the FET pins of the virtual gauge, each AND its switch" in text


# --------------------------------------------------------------------------------------------- the scan of frames
@needs_clang
def test_the_scan_finds_the_frames_of_the_firmware_and_suggests_rows(tmp_path):
    scan = _scan(tmp_path, FRAME_FIRMWARE)
    assert scan["read"] == ["Core/Src/app.c"] and scan["failed"] == []
    got = {(f["direction"], f["id"]): f for f in scan["frames"]}
    assert set(got) == {("receives", 0x100), ("sends", 0x200), ("sends", 0x201)}
    sensor = got[("receives", 0x100)]
    assert sensor["where"] == "Core/Src/app.c:116"                    # case SENSOR_ID, then take_sensor(data)
    current, temperature = sensor["fields"]
    assert (current["bytes"], current["order"], current["signed"], current["variable"], current["where"]) == (
        [0, 1], "little", True, "s_current_ma", "Core/Src/app.c:89")
    assert current["suggest"] == {"row": "Current_A", "factor": 100.0, "offset": 0.0}     # mA = 10 * raw
    assert (temperature["bytes"], temperature["variable"], temperature["suggest"]) == (
        [2], "s_temperature_c", {"row": "Temperature_C", "factor": 1.0, "offset": 40.0})  # degC = raw - 40
    assert (sensor["counter"]["first"], sensor["counter"]["length"], sensor["counter"]["variable"]) == (24, 4, "counter")
    assert (sensor["checksum"]["byte"], sensor["checksum"]["function"], sensor["checksum"]["where"]) == (
        4, "crc8_j1850", "Core/Src/app.c:81")
    contactor = got[("sends", 0x200)]
    assert (contactor["dlc"], contactor["extended"], contactor["where"]) == (1, False, "Core/Src/app.c:141")
    assert [(f["kind"], f["first"], f["variable"], f["suggest"]) for f in contactor["fields"]] == [
        ("bit", 0, "heard", None), ("bit", 1, "heard, s_tripped", None)]       # the names say nothing of the board
    power = got[("sends", 0x201)]
    assert [(f["kind"], f["value"], f["where"]) for f in power["fields"]] == [("constant", 0xA5, "Core/Src/app.c:172")]


@needs_clang
def test_the_scan_reads_ifs_both_byte_orders_and_one_call_deep(tmp_path):
    from test_adapter_can_serial import CAN_FIRMWARE
    scan = _scan(tmp_path / "a", SCAN_FIRMWARE)
    got = {(f["direction"], f["id"]): f for f in scan["frames"]}
    assert set(got) == {("receives", 0x321), ("receives", 0x0CF00400), ("sends", 0x18FF02A0)}
    vmax = got[("receives", 0x321)]["fields"][0]
    assert (vmax["bytes"], vmax["order"], vmax["signed"], vmax["suggest"]) == (
        [0, 1], "big", False, {"row": "MaxCell_V", "factor": 1000.0, "offset": 0.0})
    current = got[("receives", 0x0CF00400)]["fields"][0]
    assert (current["bytes"], current["order"], current["signed"], current["suggest"]) == (
        [2, 3], "little", True, {"row": "Current_A", "factor": 100.0, "offset": 0.0})   # centi-amperes
    status = got[("sends", 0x18FF02A0)]
    assert (status["extended"], status["dlc"]) == (True, 2)
    # the bit of fill_status (one call deep) is read; byte 1 of fill_more (two calls deep) is not
    assert [(f["kind"], f["first"], f["variable"], f["suggest"]) for f in status["fields"]] == [
        ("bit", 1, "s_dsg_on", {"row": "DSG_SWITCH"})]
    plain = _scan(tmp_path / "b", CAN_FIRMWARE)
    got = {(f["direction"], f["id"]): f for f in plain["frames"]}
    assert set(got) == {("receives", 0x123), ("sends", 0x100)}               # the bytes of the I2C words are no frame
    assert [(f["kind"], f["variable"]) for f in got[("receives", 0x123)]["fields"]] == [("flag", "s_host_ok")]
    assert [f["variable"] for f in got[("sends", 0x100)]["fields"]] == ["s_passes", "s_output_on"]


@needs_clang
def test_the_scan_reads_a_send_helper_one_call_up_and_a_handler_of_received_frames(tmp_path):
    scan = _scan(tmp_path, HELPER_FIRMWARE)
    got = {(f["direction"], f["id"]): f for f in scan["frames"]}
    assert set(got) == {("sends", 0x18A), ("sends", 0x0F0), ("receives", 0x0C1)}
    status, power = got[("sends", 0x18A)], got[("sends", 0x0F0)]
    # the identifier, the length and the bytes come from the callers of tx_std
    assert (status["dlc"], status["via"], status["where"]) == (2, "tx_std()", "Core/Src/scan.c:50")
    assert [(f["kind"], f["first"], f["variable"]) for f in status["fields"]] == [("bit", 0, "s_contactor_cmd"),
                                                                                  ("value", 8, "g_status.flags")]
    assert (power["dlc"], [(f["kind"], f["value"]) for f in power["fields"]]) == (1, [("constant", 0xA5)])
    # the header and the bytes are handed to on_frame together: its comparison splits the frames
    temperature = got[("receives", 0x0C1)]
    assert temperature["where"] == "Core/Src/scan.c:28"
    # (int16_t)b[0] - 40: a byte made wider, no signed field of 8 bits
    assert [(f["bytes"], f["signed"], f["variable"], f["suggest"]) for f in temperature["fields"]] == [
        ([0], False, "s_pack_temp_c", {"row": "Temperature_C", "factor": 1.0, "offset": 40.0})]


def test_the_scan_waits_for_a_resolution_without_red_names():
    table = ar.load_table("stm32_hal")
    needs = {"missing_headers": ["stm32g0xx_hal.h"], "functions": [
        {"name": "HAL_FDCAN_AddMessageToTxFifoQ", "calls": 1, "where": []}, {"name": "HAL_CAN_AddTxMessage", "calls": 1, "where": []}]}
    res = ar.resolve(needs, table)
    assert res.red and ar.frame_arguments(res)[0] == {"HAL_FDCAN_AddMessageToTxFifoQ": (1, 2)}
    assert ar.frame_scan(res, {}, ".", clang=None)["frames"] == []


# --------------------------------------------------------------------------------------------- whole drafts
@needs_clang
@pytest.mark.parametrize("toolchain", TOOLCHAINS)
def test_a_firmware_that_hears_a_can_sensor_and_drives_a_contactor(tmp_path, toolchain):
    fw = _firmware(tmp_path, FRAME_FIRMWARE)
    backend = ar.RulesBackend(folder=fw, board=FRAME_BOARD, series_cells=4, charger_voltage_v=16.8,
                              team_dir=tmp_path / "rows")
    record = aa.draft_adapter(fw, tmp_path / "work", backend, toolchain=toolchain)
    assert record["status"] == "draft_built", record["reason"]
    probes = record["probes"]
    assert probes.get("error") is None and all(c["ok"] for c in probes["system"]["checks"]), probes
    frames = probes["frames"]
    # the last frame of the sensor in the probe (at rest): 0 A, 25 degC, the counter of the 140th frame, its CRC-8
    sensor = next(e for e in frames["can"] if (e["direction"], e["id"]) == ("board", "0x100"))
    last = bytes([0x00, 0x00, 25 + 40, 139 % 16])
    assert sensor["frames"] == 140 and sensor["bytes"] == " ".join(f"{b:02X}" for b in last + bytes([_crc8_j1850(last)]))
    current, temperature = frames["fields"]
    assert (current["sent"], current["low"], current["high"], current["raw_low"], current["clamped"]) == (140, -40.0, 0.0,
                                                                                                         -4000, 0)
    assert (temperature["low"], temperature["high"], frames["held"][0]["held"]) == (25.0, 25.0, 0)
    assert [(s["signal"], s["periods_on"], s["changes"], s["seen"]) for s in frames["signals"]] == [
        ("CAN.TX 0x200 byte 0 bit 0", 139, 1, True), ("CAN.TX 0x200 byte 0 bit 1", 139, 1, True),
        ("CAN.TX 0x201 byte 0 = 0xA5", 0, 0, False)]
    assert [(w["slot"], w["periods_closed"], w["periods"]) for w in frames["switches"]] == [("CHG_SWITCH", 139, 140),
                                                                                             ("DSG_SWITCH", 139, 140)]
    assert frames["notices"] == ["the firmware sent no frame 0x201 on CAN controller 0, which CAN.TX 0x201 byte 0 = 0xA5 "
                                 "reads: it stayed 0"]
    approved = aa.approve(tmp_path / "work", by="tester of the made-up firmware")
    lib = ctypes.CDLL(str(Path(approved["build"]["dll_path"])))
    try:
        pack = Pack(lib).reset()
        pack.command(HEARTBEAT=0)                           # no sensor on the bus: gauge FETs off, contactor open
        assert [pack.step() for _ in range(4)] == [(0, 0, 0)] * 4
        pack.command(HEARTBEAT=1)                           # the sensor sends 0x100 in every period
        # the firmware turns its gauge on and closes the contactor; its frame goes out on the next bus tick
        assert [pack.step() for _ in range(4)] == [(0, 0, 0)] + [(0, 1, 1)] * 3
        # its own over-current: the third frame below -50 A opens the discharge path, one period later on the board
        assert [pack.step(-60.0) for _ in range(6)] == [(0, 1, 1)] * 3 + [(0, 1, 0)] * 3
        pack = Pack(lib).reset()
        assert [pack.step() for _ in range(4)][-1] == (0, 1, 1)
        # -40 A is not its over-current: the contactor stays closed, the virtual gauge cuts after its 5 periods
        assert [pack.step(-40.0) for _ in range(6)] == [(0, 1, 1)] * 4 + [(0, 1, 0)] * 2
        # the power node: the frame that App_RequestShutdown() asks for takes the supply two periods after the command
        pack.command(SHUTDOWN_REQUEST=1)
        assert [(pack.step(), pack.supplied())[1] for _ in range(3)] == [True, True, False]
    finally:
        _free(lib)


@needs_clang
def test_the_firmware_takes_the_sensor_only_with_the_right_checksum_and_counter(tmp_path):
    fw = _firmware(tmp_path, FRAME_FIRMWARE)
    seen = {}
    for name, board in (("checksum", FRAME_BOARD.replace("crc8 0x1D init 0xFF xor 0xFF", "0")),
                        ("counter", FRAME_BOARD.replace("byte 3 bits 0-3 := counter", "byte 3 bits 0-3 := 0"))):
        backend = ar.RulesBackend(folder=fw, board=board, series_cells=4, charger_voltage_v=16.8, team_dir=tmp_path / "rows")
        record = aa.draft_adapter(fw, tmp_path / f"work_{name}", backend, toolchain="clang")
        assert record["status"] == "draft_built", record["reason"]
        lib = ctypes.CDLL(record["build"]["dll_path"])      # the build of the draft: nothing is approved
        try:
            pack = Pack(lib).reset()
            seen[name] = [pack.step()[1:] for _ in range(10)]
        finally:
            _free(lib)
    assert seen["checksum"] == [(0, 0)] * 10                 # a wrong checksum: the firmware never takes the sensor
    # a counter that stands still: the first frame only, until the 500 ms of the firmware have passed
    assert seen["counter"] == [(0, 0)] + [(1, 1)] * 5 + [(0, 0)] * 4


@needs_clang
def test_the_command_line_shows_what_the_lines_of_the_table_did(tmp_path, capsys):
    from bms_core.cli import main
    fw = _firmware(tmp_path, FRAME_FIRMWARE)
    board = tmp_path / "board.txt"
    board.write_text(FRAME_BOARD.replace("Pack.Current_A * 100", "Pack.Current_A * 1000"), encoding="utf-8")
    code = main(["adapter-draft", str(fw), "--backend", "rules", "--board", str(board), "--work", str(tmp_path / "work"),
                 "--toolchain", "clang", "--team-dir", str(tmp_path / "rows")])
    out = capsys.readouterr().out
    assert code == 0, out
    # -40 A in mA does not fit 16 signed bits: the 20 frames of the pulse carry the end of the range
    assert ("field CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 1000: 140 frame(s) carried Pack.Current_A "
            "from -32.768 to 0 (raw -32768 to 0), 20 kept in range") in out
    assert ("note: the field 'CAN.RX 0x100 bytes 0-1 little signed := Pack.Current_A * 1000' was kept in the range of its "
            "16 bit(s) in 20 of the 140 frame(s) that went") in out
    assert "signal CAN.TX 0x201 byte 0 = 0xA5: 1 in 0 of 140 period(s), 0 change(s); the firmware never sent the frame" in out
    assert "CHG_SWITCH := CAN.TX 0x200 byte 0 bit 0: closed in 139 of 140 period(s)" in out
