"""TI MSPM0 DriverLib from the tables (2026-12-01): the table dut/adapter_tables/mspm0_driverlib.yaml, the I2C steps of
the platform part sim_i2c, the steps of an M_CAN in sim_can, and what the vocabulary needed for them (the i2c_* and the
new can_* operations, sets of can_tx_free and can_rx_level, sil_levels, a call before of pin_events and can_events, the
handler of timer_start, the defines of a table, a function named through a macro, a local of a type without a suffix);
bms_core/adapter_rules.py, bms_core/adapter_surface.py, docs/ai_adapter.md.

The firmware is made up for these tests: an MSPM0 application on DriverLib with a configuration file in the form
SysConfig writes. It keeps its milliseconds in SysTick_Handler; in every pass it reads the gauge's Voltage word with
its PEC, writes a word with its PEC, reads DAStatus1 through ManufacturerBlockAccess (36 bytes, longer than the FIFO)
and writes 12 bytes at once (longer than the FIFO); it sends a status frame 0x100 with its milliseconds and what went
well, hears a host (frame 0x123, byte 0 = 1) in its CAN interrupt handler, which it names through a macro as SysConfig
does, and a key on PA17 in GROUP1_IRQHandler. It keeps the output on while the host allows it and the key was not
pressed. No real firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_rules as ar
from bms_core import adapter_surface as asf
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from test_adapter_can_serial import Contract
from test_adapter_sim_parts import _free

HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
TOOLCHAINS = [pytest.param("msvc", marks=pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found")), "clang"]

CONFIG_H = """\
#ifndef APP_CONFIG_H
#define APP_CONFIG_H
#include <ti/devices/msp/msp.h>
#include <ti/driverlib/driverlib.h>

#define CPUCLK_FREQ                 32000000
#define BUS_INST                    I2C0
#define CAN_INST                    CANFD0
#define CAN_INST_IRQHandler         CANFD0_IRQHandler
#define CAN_INST_INT_IRQN           (CANFD0_INT_IRQn)
#define PINS_PORT                   (GPIOA)
#define PINS_INT_IRQN               (GPIOA_INT_IRQn)
#define PIN_HOLD                    (DL_GPIO_PIN_7)
#define PIN_HOLD_IOMUX              (IOMUX_PINCM14)
#define PIN_KEY                     (DL_GPIO_PIN_17)
#define PIN_KEY_IIDX                (DL_GPIO_IIDX_DIO17)
#define PIN_KEY_IOMUX               (IOMUX_PINCM39)

void board_init(void);
#endif
"""

CONFIG_C = """\
#include "app_config.h"

static const DL_I2C_ClockConfig k_bus_clock = {.clockSel = DL_I2C_CLOCK_BUSCLK, .divideRatio = DL_I2C_CLOCK_DIVIDE_1};
static const DL_MCAN_ClockConfig k_can_clock = {.clockSel = DL_MCAN_FCLK_HFCLK, .divider = DL_MCAN_FCLK_DIV_1};
static const DL_MCAN_InitParams k_can_init = {.fdMode = false, .brsEnable = false, .txpEnable = false, .efbi = false,
    .pxhddisable = true, .darEnable = false, .wkupReqEnable = false, .autoWkupEnable = false, .emulationEnable = true,
    .tdcEnable = false, .wdcPreload = 255, .tdcConfig.tdcf = 10, .tdcConfig.tdco = 6};
static const DL_MCAN_ConfigParams k_can_config = {.monEnable = false, .asmEnable = false, .tsPrescalar = 15,
    .tsSelect = 0, .timeoutSelect = DL_MCAN_TIMEOUT_SELECT_CONT, .timeoutPreload = 65535, .timeoutCntEnable = false,
    .filterConfig.rrfs = true, .filterConfig.rrfe = true, .filterConfig.anfe = 2, .filterConfig.anfs = 0};
static const DL_MCAN_MsgRAMConfigParams k_can_ram = {.txBufNum = 0, .txFIFOSize = 3, .rxFIFO0size = 3,
    .rxFIFO1size = 0, .txBufElemSize = DL_MCAN_ELEM_SIZE_8BYTES, .rxFIFO0ElemSize = DL_MCAN_ELEM_SIZE_8BYTES};
static const DL_MCAN_BitTimingParams k_can_bits = {.nomRatePrescalar = 3, .nomTimeSeg1 = 12, .nomTimeSeg2 = 1};

void board_init(void)
{
    DL_GPIO_reset(GPIOA);
    DL_I2C_reset(BUS_INST);
    DL_MCAN_reset(CAN_INST);
    DL_GPIO_enablePower(GPIOA);
    DL_I2C_enablePower(BUS_INST);
    DL_MCAN_enablePower(CAN_INST);
    delay_cycles(16);

    DL_GPIO_initDigitalOutput(PIN_HOLD_IOMUX);
    DL_GPIO_initDigitalInputFeatures(PIN_KEY_IOMUX, DL_GPIO_INVERSION_DISABLE, DL_GPIO_RESISTOR_NONE,
        DL_GPIO_HYSTERESIS_DISABLE, DL_GPIO_WAKEUP_DISABLE);
    DL_GPIO_setPins(PINS_PORT, PIN_HOLD);
    DL_GPIO_enableOutput(PINS_PORT, PIN_HOLD);
    DL_GPIO_setUpperPinsPolarity(PINS_PORT, DL_GPIO_PIN_17_EDGE_FALL);
    DL_GPIO_clearInterruptStatus(PINS_PORT, PIN_KEY);
    DL_GPIO_enableInterrupt(PINS_PORT, PIN_KEY);

    while ((DL_SYSCTL_getClockStatus() & DL_SYSCTL_CLK_STATUS_HFCLK_GOOD) == 0U) {
    }

    DL_I2C_setClockConfig(BUS_INST, &k_bus_clock);
    DL_I2C_resetControllerTransfer(BUS_INST);
    DL_I2C_setTimerPeriod(BUS_INST, 31);
    DL_I2C_enableController(BUS_INST);

    DL_SYSTICK_config(CPUCLK_FREQ / 1000U);

    DL_MCAN_enableModuleClock(CAN_INST);
    DL_MCAN_setClockConfig(CAN_INST, &k_can_clock);
    while (DL_MCAN_isMemInitDone(CAN_INST) == false) {
    }
    DL_MCAN_setOpMode(CAN_INST, DL_MCAN_OPERATION_MODE_SW_INIT);
    while (DL_MCAN_getOpMode(CAN_INST) != DL_MCAN_OPERATION_MODE_SW_INIT) {
    }
    (void)DL_MCAN_init(CAN_INST, &k_can_init);
    (void)DL_MCAN_config(CAN_INST, &k_can_config);
    (void)DL_MCAN_setBitTime(CAN_INST, &k_can_bits);
    (void)DL_MCAN_msgRAMConfig(CAN_INST, &k_can_ram);
    DL_MCAN_setOpMode(CAN_INST, DL_MCAN_OPERATION_MODE_NORMAL);
    while (DL_MCAN_getOpMode(CAN_INST) != DL_MCAN_OPERATION_MODE_NORMAL) {
    }
    DL_MCAN_enableIntr(CAN_INST, DL_MCAN_INTERRUPT_RF0N, true);
    DL_MCAN_selectIntrLine(CAN_INST, DL_MCAN_INTR_MASK_ALL, DL_MCAN_INTR_LINE_NUM_1);
    DL_MCAN_enableIntrLine(CAN_INST, DL_MCAN_INTR_LINE_NUM_1, true);
    DL_MCAN_clearInterruptStatus(CAN_INST, DL_MCAN_MSP_INTERRUPT_LINE1);
    DL_MCAN_enableInterrupt(CAN_INST, DL_MCAN_MSP_INTERRUPT_LINE1);
}
"""

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>

void app_init(void);
void app_run(void);
#endif
"""

APP_C = """\
#include <string.h>
#include "app_config.h"
#include "app.h"

#define GAUGE_ADDRESS     0x0BU
#define CMD_ACCESS        0x00U
#define CMD_VOLTAGE       0x09U
#define CMD_BLOCK         0x44U
#define MAC_MFC_ENABLE    0x270CU
#define MAC_MFC_FETS_OFF  0x043DU
#define MAC_EMSHUT_EXIT   0x23A7U
#define HOST_ID           0x123U
#define STATUS_ID         0x100U
#define WAIT_LIMIT        1000U

static volatile uint32_t s_ms;
static volatile uint32_t s_host_frames;
static volatile uint32_t s_host_pass;
static volatile uint8_t s_host_ok;
static volatile uint8_t s_key;
static uint32_t s_passes;
static int s_output;

void SysTick_Handler(void)
{
    s_ms++;
}

static uint8_t crc8(uint8_t crc, const uint8_t *bytes, uint32_t n)
{
    uint32_t i;
    uint32_t bit;

    for (i = 0U; i < n; ++i) {
        crc = (uint8_t)(crc ^ bytes[i]);
        for (bit = 0U; bit < 8U; ++bit) {
            crc = (uint8_t)(((crc & 0x80U) != 0U) ? (((uint32_t)crc << 1) ^ 0x07U) : ((uint32_t)crc << 1));
        }
    }
    return crc;
}

static void bus_release(void)
{
    DL_I2C_startControllerTransferAdvanced(BUS_INST, 0U, DL_I2C_CONTROLLER_DIRECTION_TX, 0U,
        DL_I2C_CONTROLLER_START_DISABLE, DL_I2C_CONTROLLER_STOP_ENABLE, DL_I2C_CONTROLLER_ACK_DISABLE);
    DL_I2C_flushControllerTXFIFO(BUS_INST);
    DL_I2C_flushControllerRXFIFO(BUS_INST);
}

static int bus_done(void)
{
    uint32_t n;

    for (n = 0U; n < WAIT_LIMIT; ++n) {
        if ((DL_I2C_getControllerStatus(BUS_INST) & DL_I2C_CONTROLLER_STATUS_BUSY) == 0U) {
            return ((DL_I2C_getControllerStatus(BUS_INST) & DL_I2C_CONTROLLER_STATUS_ERROR) == 0U) ? 0 : -1;
        }
    }
    return -1;
}

static int bus_write(uint8_t command, const uint8_t *data, uint16_t size)
{
    uint8_t frame[24];
    uint16_t total = (uint16_t)(size + 1U);
    uint16_t sent;
    uint32_t n;

    frame[0] = command;
    memcpy(&frame[1], data, size);
    DL_I2C_flushControllerTXFIFO(BUS_INST);
    sent = DL_I2C_fillControllerTXFIFO(BUS_INST, frame, total);
    DL_I2C_startControllerTransfer(BUS_INST, GAUGE_ADDRESS, DL_I2C_CONTROLLER_DIRECTION_TX, total);
    for (n = 0U; (sent < total) && (n < WAIT_LIMIT); ++n) {
        sent = (uint16_t)(sent + DL_I2C_fillControllerTXFIFO(BUS_INST, &frame[sent], (uint16_t)(total - sent)));
    }
    if ((sent < total) || (bus_done() != 0)) {
        bus_release();
        return -1;
    }
    return 0;
}

static int bus_read(uint8_t command, uint8_t *data, uint16_t size)
{
    uint16_t got = 0U;
    uint32_t n;

    DL_I2C_flushControllerTXFIFO(BUS_INST);
    DL_I2C_flushControllerRXFIFO(BUS_INST);
    (void)DL_I2C_fillControllerTXFIFO(BUS_INST, &command, 1U);
    DL_I2C_startControllerTransferAdvanced(BUS_INST, GAUGE_ADDRESS, DL_I2C_CONTROLLER_DIRECTION_TX, 1U,
        DL_I2C_CONTROLLER_START_ENABLE, DL_I2C_CONTROLLER_STOP_DISABLE, DL_I2C_CONTROLLER_ACK_DISABLE);
    if (bus_done() != 0) {
        bus_release();
        return -1;
    }
    DL_I2C_startControllerTransferAdvanced(BUS_INST, GAUGE_ADDRESS, DL_I2C_CONTROLLER_DIRECTION_RX, size,
        DL_I2C_CONTROLLER_START_ENABLE, DL_I2C_CONTROLLER_STOP_ENABLE, DL_I2C_CONTROLLER_ACK_DISABLE);
    for (n = 0U; (got < size) && (n < WAIT_LIMIT); ++n) {
        if (DL_I2C_isControllerRXFIFOEmpty(BUS_INST) == false) {
            data[got] = DL_I2C_receiveControllerData(BUS_INST);
            got++;
        } else if ((DL_I2C_getControllerStatus(BUS_INST) & DL_I2C_CONTROLLER_STATUS_ERROR) != 0U) {
            break;
        }
    }
    if (got < size) {
        bus_release();
        return -1;
    }
    return 0;
}

static int write_word(uint8_t command, uint16_t word)
{
    uint8_t head[4];
    uint8_t data[3];

    data[0] = (uint8_t)(word & 0xFFU);
    data[1] = (uint8_t)(word >> 8);
    head[0] = 0x16U;
    head[1] = command;
    head[2] = data[0];
    head[3] = data[1];
    data[2] = crc8(0U, head, 4U);
    return bus_write(command, data, 3U);
}

static int read_word_checked(uint8_t command)
{
    uint8_t rx[3];
    uint8_t head[5];

    if (bus_read(command, rx, 3U) != 0) {
        return -1;
    }
    head[0] = 0x16U;
    head[1] = command;
    head[2] = 0x17U;
    head[3] = rx[0];
    head[4] = rx[1];
    return (crc8(0U, head, 5U) == rx[2]) ? 0 : -1;
}

static int read_block_checked(void)
{
    uint8_t select[4];
    uint8_t head[3];
    uint8_t rx[36];

    select[0] = 2U;
    select[1] = 0x71U;
    select[2] = 0x00U;
    head[0] = 0x16U;
    head[1] = CMD_BLOCK;
    select[3] = crc8(crc8(0U, head, 2U), select, 3U);
    if ((bus_write(CMD_BLOCK, select, 4U) != 0) || (bus_read(CMD_BLOCK, rx, 36U) != 0)) {
        return -1;
    }
    if ((rx[0] != 34U) || (rx[1] != 0x71U) || (rx[2] != 0x00U)) {
        return -1;
    }
    head[2] = 0x17U;
    return (crc8(crc8(0U, head, 3U), rx, 35U) == rx[35]) ? 0 : -1;
}

static int write_long(void)
{
    uint8_t data[11];
    uint8_t head[4];

    memset(data, 0xAA, sizeof(data));
    data[0] = 0U;
    data[1] = 0U;
    head[0] = 0x16U;
    head[1] = CMD_ACCESS;
    head[2] = 0U;
    head[3] = 0U;
    data[2] = crc8(0U, head, 4U);
    return bus_write(CMD_ACCESS, data, 11U);
}

static void output(int on)
{
    if (on != 0) {
        (void)write_word(CMD_ACCESS, MAC_EMSHUT_EXIT);
    } else {
        (void)write_word(CMD_ACCESS, MAC_MFC_ENABLE);
        (void)write_word(CMD_ACCESS, MAC_MFC_FETS_OFF);
    }
    s_output = on;
}

static void can_send(uint32_t id, const uint8_t *bytes, uint32_t size)
{
    DL_MCAN_TxFIFOStatus fifo;
    DL_MCAN_TxBufElement element;

    DL_MCAN_getTxFIFOQueStatus(CAN_INST, &fifo);
    if (fifo.freeLvl == 0U) {
        return;
    }
    memset(&element, 0, sizeof(element));
    element.id = id << 18;
    element.dlc = size;
    memcpy(element.data, bytes, size);
    DL_MCAN_writeMsgRam(CAN_INST, DL_MCAN_MEM_TYPE_FIFO, fifo.putIdx, &element);
    (void)DL_MCAN_TXBufAddReq(CAN_INST, fifo.putIdx);
}

void CAN_INST_IRQHandler(void)
{
    uint32_t flags;
    DL_MCAN_RxFIFOStatus fifo;
    DL_MCAN_RxBufElement element;

    if (DL_MCAN_getPendingInterrupt(CAN_INST) != DL_MCAN_IIDX_LINE1) {
        return;
    }
    flags = DL_MCAN_getIntrStatus(CAN_INST);
    DL_MCAN_clearIntrStatus(CAN_INST, flags, DL_MCAN_INTR_SRC_MCAN_LINE_1);
    if ((flags & DL_MCAN_INTERRUPT_RF0N) == 0U) {
        return;
    }
    fifo.num = DL_MCAN_RX_FIFO_NUM_0;
    DL_MCAN_getRxFIFOStatus(CAN_INST, &fifo);
    while (fifo.fillLvl > 0U) {
        DL_MCAN_readMsgRam(CAN_INST, DL_MCAN_MEM_TYPE_FIFO, 0U, fifo.num, &element);
        if (DL_MCAN_writeRxFIFOAck(CAN_INST, fifo.num, fifo.getIdx) != 0) {
            break;
        }
        if ((element.xtd == 0U) && (((element.id >> 18) & 0x7FFU) == HOST_ID) && (element.dlc >= 1U)) {
            s_host_frames++;
            s_host_ok = element.data[0];
            s_host_pass = s_passes;
        }
        DL_MCAN_getRxFIFOStatus(CAN_INST, &fifo);
    }
}

void GROUP1_IRQHandler(void)
{
    if (DL_Interrupt_getPendingGroup(DL_INTERRUPT_GROUP_1) != DL_INTERRUPT_GROUP1_IIDX_GPIOA) {
        return;
    }
    if (DL_GPIO_getPendingInterrupt(PINS_PORT) == PIN_KEY_IIDX) {
        s_key = 1U;
    }
}

void app_init(void)
{
    s_passes = 0U;
    s_host_frames = 0U;
    s_host_ok = 0U;
    s_key = 0U;
    output(0);
}

void app_run(void)
{
    uint8_t status[8];
    uint8_t checks = 0U;
    uint32_t now = s_ms;
    int allowed;

    s_passes++;
    if (read_word_checked(CMD_VOLTAGE) == 0) {
        checks |= 1U;
    }
    if (write_word(CMD_ACCESS, 0x0000U) == 0) {
        checks |= 2U;
    }
    if (read_block_checked() == 0) {
        checks |= 4U;
    }
    if (write_long() == 0) {
        checks |= 8U;
    }
    allowed = ((s_key == 0U) && (s_host_frames != 0U) && (s_host_ok == 1U) && ((s_passes - s_host_pass) <= 3U)) ? 1 : 0;
    if (allowed != s_output) {
        output(allowed);
    }
    status[0] = (uint8_t)(now & 0xFFU);
    status[1] = (uint8_t)((now >> 8) & 0xFFU);
    status[2] = (uint8_t)((now >> 16) & 0xFFU);
    status[3] = (uint8_t)((now >> 24) & 0xFFU);
    status[4] = checks;
    status[5] = (uint8_t)(s_host_frames & 0xFFU);
    status[6] = s_key;
    status[7] = (uint8_t)s_output;
    can_send(STATUS_ID, status, 8U);
}
"""

MAIN_C = """\
#include "app_config.h"
#include "app.h"

int main(void)
{
    board_init();
    NVIC_ClearPendingIRQ(PINS_INT_IRQN);
    NVIC_EnableIRQ(PINS_INT_IRQN);
    NVIC_EnableIRQ(CAN_INST_INT_IRQN);
    app_init();
    while (1) {
        app_run();
        delay_cycles(CPUCLK_FREQ / 100U);
    }
}
"""

FIRMWARE = {"app_config.h": CONFIG_H, "app_config.c": CONFIG_C, "source/app.h": APP_H, "source/app.c": APP_C,
            "main.c": MAIN_C}
BOARD = """\
MCU.PA17 := NOT Cmd.BUTTON
CAN.RX 0x123 every 100 ms while Cmd.HEARTBEAT := 1
CAN_ACK := Cmd.HEARTBEAT
"""


def _firmware(tmp: Path, files: dict) -> Path:
    fw = tmp / "fw"
    for rel, text in files.items():
        (fw / rel).parent.mkdir(parents=True, exist_ok=True)
        (fw / rel).write_text(text, encoding="ascii", newline="\n")
    return fw


def _draft(tmp: Path, files: dict, board: str, toolchain: str = "clang") -> dict:
    fw = _firmware(tmp, files)
    backend = ar.RulesBackend(folder=fw, board=board, series_cells=4, charger_voltage_v=16.8, team_dir=tmp / "rows")
    record = aa.draft_adapter(fw, tmp / "work", backend, toolchain=toolchain)
    assert record["status"] == "draft_built", record["reason"]
    return record


def _status(record: dict) -> dict:
    return next(e for e in record["probes"]["frames"]["can"] if (e["direction"], e["id"]) == ("sent", "0x100"))


def _needs(functions=(), identifiers=(), types=()) -> dict:
    return {"missing_headers": ["ti/driverlib/driverlib.h", "ti/devices/msp/msp.h"],
            "functions": [{"name": n, "calls": 1, "where": []} for n in functions],
            "types": [{"name": n, "uses": 1, "where": []} for n in types],
            "identifiers": [{"name": n, "uses": 1, "where": []} for n in identifiers], "members": []}


# --------------------------------------------------------------------------------------------- the table
def test_the_table_stands_in_for_driverlib_and_every_can_row_brings_the_helper_of_its_events():
    table = ar.load_table("mspm0_driverlib")
    assert ar.choose_table(["ti/devices/msp/msp.h", "ti/driverlib/driverlib.h", "ti/driverlib/m0p/dl_core.h"]).sdk == \
        "mspm0_driverlib"
    assert [d["name"] for d in table.defines] == ["CPUCLK_FREQ"] and "SIL_DEFINE_CPUCLK_FREQ" in table.names
    steps = next(h for h in table.helpers if h["id"] == "mcan_steps")
    can_rows = {n for n, r in table.rows.items() if r.get("op") in ar.CAN_OPS}
    assert can_rows and can_rows <= set(steps["for"])          # the call before of can_events is always there
    assert "SilDl_McanRaised" in ar.declared_names(steps["text"])
    events = next(h for h in table.helpers if h["id"] == "gpio_interrupts")
    assert table.pin_events[0]["helper"] == "gpio_interrupts" and "SilDl_GpioEdge" in ar.declared_names(events["text"])
    assert {r["op"] for r in table.rows.values() if r.get("op", "").startswith("i2c_")} == set(ar.I2C_OPS)


def test_the_new_operations_are_checked_like_the_others():
    table = ar.load_table("mspm0_driverlib")
    put = table.rows["DL_I2C_fillControllerTXFIFO"]
    assert "lacks depth" in ar.check_row({k: v for k, v in put.items() if k != "depth"}, table)
    assert "names SimI2c_Status" in ar.check_row(dict(put, depth="SimI2c_Status(0U)"), table)
    assert "names thresholds" in ar.check_row(dict(put, size="thresholds[0]"), table)
    stage = table.rows["DL_MCAN_writeMsgRam"]
    assert ar.check_row(stage, table) is None
    assert "names sil_count" in ar.check_row(dict(stage, buffer="sil_count"), table)
    value = dict(stage, prototype=stage["prototype"].replace("void DL_MCAN_writeMsgRam", "int32_t DL_MCAN_writeMsgRam"))
    assert "gives no value (returns)" in ar.check_row(value, table)
    assert "no value for when one fails" in ar.check_row(dict(value, returns="(sil_staged != 0U) ? 0 : -1"), table)
    assert ar.check_row(dict(value, returns="(sil_staged != 0U) ? 0 : -1", error="-1"), table) is None
    status = table.rows["DL_MCAN_getProtocolStatus"]                # a void row needs no ok
    assert ar.check_row(status, table) is None and "ok" not in status
    tick = table.rows["DL_SYSTICK_config"]
    assert "names VGauge_Step" in ar.check_row(dict(tick, handler="VGauge_Step"), table)
    assert "no name of a function" in ar.check_row(dict(tick, handler="SysTick_Handler()"), table)
    assert "lacks trampoline or handler" in ar.check_row({k: v for k, v in tick.items() if k != "handler"}, table)
    stm = ar.load_table("stm32_hal")
    assert ar.check_row(stm.rows["HAL_FDCAN_GetTxFifoFreeLevel"], stm) is None
    free = {k: v for k, v in stm.rows["HAL_FDCAN_GetTxFifoFreeLevel"].items() if k != "returns"}
    assert "lacks returns or sets" in ar.check_row(free, stm)


def test_the_stand_ins_of_the_steps():
    table = ar.load_table("mspm0_driverlib")
    stub = ar._stub(table.rows["DL_MCAN_writeMsgRam"])
    assert "sil_put = SimCan_TxPutIndex((uint32_t)(mcan->sil_controller));" in stub
    assert "(void)SimCan_Stage((uint32_t)(mcan->sil_controller), (uint32_t)(" in stub and "sil_staged" not in stub
    commit = table.rows["DL_MCAN_TXBufAddReq"]                     # the result of DriverLib: 0 below 32
    assert "(void)SimCan_Commit((uint32_t)(mcan->sil_controller), (uint32_t)(bufNum));" in ar._stub(commit)
    assert "sil_committed = (SimCan_Commit(" in ar._stub(dict(commit, returns="(sil_committed != 0U) ? 0 : -1"))
    assert "(void)SimCan_Ack(" in ar._stub(table.rows["DL_MCAN_writeRxFIFOAck"])
    peek = ar._stub(table.rows["DL_MCAN_readMsgRam"])
    assert "if (SimCan_Peek((uint32_t)(mcan->sil_controller), (uint32_t)(fifoNum), &sil_frame) != 0) {" in peek
    assert "sil_found" not in peek
    flags = ar._stub(table.rows["DL_MCAN_getIntrStatus"])
    assert "sil_flags = SimCan_Flags(" in flags and "sil_tx_done = SimCan_FlagsTxBuffers(" in flags
    assert "SimCan_FlagsClear(" in ar._stub(table.rows["DL_MCAN_clearIntrStatus"])
    level = ar._stub(table.rows["DL_MCAN_getRxFIFOStatus"])
    assert "sil_get = SimCan_RxGetIndex(" in level and "sil_put = SimCan_RxPutIndex(" in level
    put = ar._stub(table.rows["DL_I2C_fillControllerTXFIFO"])
    assert "sil_count = SimI2c_TxPut((uint32_t)(i2c->sil_bus), (const uint8_t *)(buffer), (uint32_t)(count), " \
           "(uint32_t)(SIL_DL_I2C_FIFO_BYTES));" in put
    assert "SimI2c_TxFlush(" in ar._stub(table.rows["DL_I2C_flushControllerTXFIFO"])
    pins = ar._stub(table.rows["DL_GPIO_readPins"])
    assert "sil_levels |= (1UL << sil_pin);" in pins and "sil_level " not in pins
    assert "sil_timer_SysTick_Handler" in ar._stub(table.rows["DL_SYSTICK_config"])
    # the rows of before write what they wrote
    stm = ar.load_table("stm32_hal")
    assert ar._stub(stm.rows["HAL_FDCAN_GetTxFifoFreeLevel"]).endswith(
        "    uint32_t sil_count;\n    if (!(hfdcan != NULL) || !(hfdcan->Instance != NULL)) {\n        return 0U;\n    }\n"
        "    sil_count = SimCan_TxFree((uint32_t)(hfdcan->Instance->sil_controller));\n    return sil_count;\n}\n")
    assert "int sil_level = 0;" in ar._stub(stm.rows["HAL_GPIO_ReadPin"])
    assert ar.draft_parts([{"op": "i2c_status"}, {"op": "can_peek"}]) == [
        "virtual_gauge", "sim_mcu", "gauge_smbus", "sim_i2c", "sim_can"]


def test_a_function_named_through_a_macro_counts_as_defined():
    texts = {"config.h": "#define CAN_ISR   CANFD0_IRQHandler   /* the vector */\n#define NOT_A_FUNCTION (GPIOA)\n",
             "app.c": "void CAN_ISR(void)\n{\n}\n"}
    names = ar.firmware_function_names(texts)
    assert {"CAN_ISR", "CANFD0_IRQHandler"} <= names and "GPIOA" not in names
    assert "CANFD0_IRQHandler" not in ar.firmware_function_names({"config.h": texts["config.h"]})
    assert "CANFD0_IRQHandler" not in ar.defined_functions(texts)       # what the HAL tables read stays as it was


def test_a_call_before_an_event_is_one_call_of_a_helper_of_the_table():
    table = ar.load_table("mspm0_driverlib")
    pin = dict(table.pin_events[0])
    assert ar._check_pin_event(pin, table) is None
    assert "needs the helper" in ar._check_pin_event({k: v for k, v in pin.items() if k != "helper"}, table)
    assert "calls no function of the helper" in ar._check_pin_event(dict(pin, before="SilDl_McanRaised(port)"), table)
    assert "names VGauge_" in ar._check_pin_event(dict(pin, before="SilDl_GpioEdge(VGauge_Step, pin, edge)"), table)
    assert "names flags" in ar._check_pin_event(dict(pin, before="SilDl_GpioEdge(port, pin, flags)"), table)
    assert "has the key 'after'" in ar._check_pin_event(dict(pin, after="x"), table)
    for other in ("stm32_hal", "cyhal"):                       # the entries of the other tables are still taken
        t = ar.load_table(other)
        assert all(ar._check_pin_event(e, t) is None for e in t.pin_events)
    can = dict(table.can_events[0])
    assert ar._check_can_event(can, table) is None
    assert "is not one call" in ar._check_can_event(dict(can, before="x = 1"), table)
    assert "calls no function of a helper" in ar._check_can_event(dict(can, before="CANFD0_IRQHandler()"), table)


def test_the_cpu_clock_comes_from_the_firmware_or_from_the_default_with_a_note():
    table = ar.load_table("mspm0_driverlib")
    res = ar.resolve(_needs(["DL_SYSTICK_config"]), table)
    assert not res.red
    given = {"config.h": "/* clocks */\n#define CPUCLK_FREQ   (80000000U)  // 80 MHz\n",
             "main.c": "void SysTick_Handler(void)\n{\n}\n"}
    defines = ar.firmware_defines(res, given)
    assert [(d["name"], d["value"], d["where"]) for d in defines] == [("CPUCLK_FREQ", 80000000, "config.h:2")]
    files = {f["path"]: f["content"] for f in ar.standin_files(res, given)}
    assert "#define SIL_DEFINE_CPUCLK_FREQ 80000000UL  /* CPUCLK_FREQ of config.h:2 */" in files[ar.SDK_HEADER]
    assert "static void sil_timer_SysTick_Handler(void *argument, uint32_t event)" in files[ar.STUBS_FILE]
    assert "    SysTick_Handler();\n" in files[ar.STUBS_FILE]
    notes = ar.draft_notes(res, given)
    assert notes["summary"] == "" and notes["open_questions"] == []
    assert any(a.startswith("CPUCLK_FREQ = 80000000 as config.h:2 defines it") for a in notes["assumptions"])
    missing = {"main.c": "int main(void)\n{\n    return 0;\n}\n"}
    files = {f["path"]: f["content"] for f in ar.standin_files(res, missing)}
    assert ("#define SIL_DEFINE_CPUCLK_FREQ 32000000UL  /* CPUCLK_FREQ is not a whole number in the firmware's files: "
            "the default of the table */") in files[ar.SDK_HEADER]
    assert "    SysTick_Handler();\n" not in files[ar.STUBS_FILE]    # the firmware defines no SysTick_Handler
    notes = ar.draft_notes(res, missing)
    assert "do not give CPUCLK_FREQ as a whole number: the stand-ins use 32000000" in notes["summary"]
    assert any("CPUCLK_FREQ is not a whole number" in q for q in notes["open_questions"])
    assert any("calls nothing: the firmware defines no SysTick_Handler" in q for q in notes["open_questions"])
    assert ar.firmware_defines(res, {"c.h": "#define CPUCLK_FREQ 0x2000000\n"})[0]["value"] == 0x2000000
    assert ar.firmware_defines(res, {"c.h": "#define CPUCLK_FREQ (SYSOSC / 2U)\n"})[0]["where"] is None
    assert ar.firmware_defines(ar.resolve(_needs(["delay_cycles"]), table), given) == []    # no row reads it


def test_page_2_lists_the_vectors_of_the_firmware_the_platform_calls():
    table = ar.load_table("mspm0_driverlib")
    res = ar.resolve(_needs(["DL_SYSTICK_config", "DL_GPIO_setUpperPinsPolarity", "DL_GPIO_enableInterrupt",
                             "DL_MCAN_getIntrStatus", "DL_MCAN_getPendingInterrupt", "NVIC_EnableIRQ"]), table)
    texts = {"config.h": "#define CAN_ISR CANFD0_IRQHandler\n",
             "app.c": "void SysTick_Handler(void)\n{\n}\nvoid CAN_ISR(void)\n{\n}\nvoid GROUP1_IRQHandler(void)\n{\n}\n"}
    slots = {(s["slot"], s["function"]) for s in ar.simulation_slots(res, texts)}
    assert {("Virtual_timer_callback", "SysTick_Handler"), ("Virtual_pin_event", "GROUP1_IRQHandler"),
            ("Virtual_can_event", "CANFD0_IRQHandler"), ("Virtual_can_event", "DL_MCAN_getIntrStatus"),
            ("Virtual_can_event", "DL_MCAN_getPendingInterrupt"), ("Virtual_pin_event", "DL_GPIO_enableInterrupt"),
            ("Virtual_pin_event", "NVIC_EnableIRQ"), ("Virtual_timer_callback", "DL_SYSTICK_config")} <= slots
    stubs = {f["path"]: f["content"] for f in ar.standin_files(res, texts)}[ar.STUBS_FILE]
    assert "    if ((SilDl_GpioEdge(port, pin, edge)) == 0) {\n        return;\n    }\n    GROUP1_IRQHandler();\n" in stubs
    assert "    if ((SilDl_McanRaised(handle)) == 0) {\n        return;\n    }\n" in stubs
    assert "        CANFD0_IRQHandler();\n" in stubs


def test_a_drafted_header_may_be_as_deep_as_the_path_the_firmware_includes():
    from test_adapter_ai import _fw_files, _with_file
    firmware = _fw_files("broken_hal") + [{"path": "app_config.h", "text": "#include <ti/devices/msp/msp.h>\n"}]
    assert aa.check_draft(_with_file(path="ti/devices/msp/msp.h", content="#define SIL_X 1\n"), firmware) is None
    assert "is not accepted" in aa.check_draft(_with_file(path="ti/devices/other/x.h", content="#define SIL_X 1\n"),
                                               firmware)
    assert "is not accepted" in aa.check_draft(_with_file(path="ti/devices/msp/msp.c"), firmware)


@needs_clang
def test_a_local_of_a_vendor_type_without_a_suffix_is_a_type_and_not_a_red_name(tmp_path):
    (tmp_path / "app.c").write_text(
        "#include <stdint.h>\n#include \"vendor.h\"\n\nuint32_t f(void)\n{\n    uint32_t a = 1U;\n"
        "    Vendor_Element e;\n    Vendor_Status *p = 0;\n    e.id = a;\n    (void)p;\n    return e.id + VENDOR_ONE;\n}\n",
        encoding="ascii", newline="\n")
    needs = asf.library_needs(tmp_path, ["app.c"])
    assert [t["name"] for t in needs["types"]] == ["Vendor_Element", "Vendor_Status"]
    assert [i["name"] for i in needs["identifiers"]] == ["VENDOR_ONE"]
    assert {(m["type"], m["member"]) for m in needs["members"]} == {("Vendor_Element", "id")}


# --------------------------------------------------------------------------------------------- whole drafts
@needs_clang
@pytest.mark.parametrize("toolchain", TOOLCHAINS)
def test_a_driverlib_firmware_from_the_tables_reads_the_gauge_talks_can_and_hears_its_key(tmp_path, toolchain):
    record = _draft(tmp_path, FIRMWARE, BOARD, toolchain)
    assert {p["name"] for p in record["draft"]["platform_parts"]} == {"virtual_gauge", "sim_mcu", "gauge_smbus", "sim_i2c",
                                                                       "sim_can"}
    names = [f["path"] for f in record["draft"]["files"]]
    assert names[:3] == ["sil_sdk.h", "ti/devices/msp/msp.h", "ti/driverlib/driverlib.h"]
    sdk = (tmp_path / "work" / aa.ADAPTER_DIR / "sil_sdk.h").read_text(encoding="ascii")
    assert "#define SIL_DEFINE_CPUCLK_FREQ 32000000UL  /* CPUCLK_FREQ of app_config.h:6 */" in sdk
    assert not any("CPUCLK_FREQ" in q for q in record["draft"]["mapping"]["open_questions"])
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 30, \
        [r for r in probes["rows"] if not r["ok"]]
    assert all(c["ok"] for c in probes["system"]["checks"]), probes["system"]["checks"]
    assert probes["bus"] == []                                  # the gauge answered every transfer
    status = _status(record)
    data = bytes.fromhex(status["bytes"])
    assert status["frames"] >= 130 and status["dlc"] == 8 and status["min_gap_ms"] == status["max_gap_ms"] == 100
    # the 1 ms tick: the firmware's milliseconds go on by 100 in each period of 100 ms
    assert int.from_bytes(data[:4], "little") == (status["frames"] - 1) * 100
    assert data[4] == 0x0F                                      # word, PEC, block through 0x44 and 12 bytes went well
    assert data[5] == (status["frames"] % 256) and data[6] == 0 and data[7] == 1
    host = next(e for e in probes["frames"]["can"] if (e["direction"], e["id"]) == ("board", "0x123"))
    assert host["frames"] == 140 and host["dropped"] == 0
    assert probes["frames"]["notices"] == [] and probes["frames"]["can_started"] == [0]
    approved = aa.approve(tmp_path / "work", by="tester of the made-up firmware")
    lib = ctypes.CDLL(str(Path(approved["build"]["dll_path"])))
    contract = Contract(lib)
    try:
        contract.command(HEARTBEAT=0)                          # no host on the bus
        lib.bms_dut_reset_v2()
        contract.command(HEARTBEAT=0)
        quiet = [contract.step() for _ in range(4)]
        assert quiet[-1] == (0, 0, 0)                          # the firmware keeps the FETs off
        contract.command(HEARTBEAT=1)                          # the host's frames come in through the interrupt
        heard = [contract.step() for _ in range(3)]
        assert heard[-1] == (0, 1, 1)
        contract.command(BUTTON=1)                             # PA17 falls: GROUP1_IRQHandler hears the key
        pressed = [contract.step() for _ in range(3)]
        assert pressed[-1] == (0, 0, 0)
        contract.command(BUTTON=0)                             # the key is latched until a restart
        assert [contract.step() for _ in range(3)][-1] == (0, 0, 0)
    finally:
        _free(lib)


@needs_clang
def test_without_cpuclk_freq_the_default_is_taken_and_the_draft_says_so(tmp_path):
    files = dict(FIRMWARE)
    files["app_config.h"] = CONFIG_H.replace("#define CPUCLK_FREQ                 32000000\n", "")
    files["app_config.c"] = CONFIG_C.replace("DL_SYSTICK_config(CPUCLK_FREQ / 1000U);", "DL_SYSTICK_config(32000U);")
    files["main.c"] = MAIN_C.replace("delay_cycles(CPUCLK_FREQ / 100U);", "delay_cycles(320000U);")
    record = _draft(tmp_path, files, BOARD)
    assert "do not give CPUCLK_FREQ as a whole number: the stand-ins use 32000000, the default of the table." in \
        record["draft"]["summary"]
    assert any("CPUCLK_FREQ is not a whole number" in q for q in record["draft"]["mapping"]["open_questions"])
    status = _status(record)
    assert status["min_gap_ms"] == status["max_gap_ms"] == 100
    assert int.from_bytes(bytes.fromhex(status["bytes"])[:4], "little") == (status["frames"] - 1) * 100
