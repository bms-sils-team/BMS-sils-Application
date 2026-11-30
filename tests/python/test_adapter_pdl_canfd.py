"""The CAN FD block of the Infineon PDL in the table "cyhal" (2026-12-01): the rows of cy_canfd, the helper that does
what the PDL does in one call (Cy_CANFD_Init, Cy_CANFD_IrqHandler), the transmit buffers a firmware chooses (sim_can's
SimCan_SendAt) and the vocabulary the rows needed (can_call, can_tx_pending, buffer, returns of can_status,
sil_result, count_from); bms_core/adapter_rules.py, dut/adapter_tables/cyhal.yaml, docs/ai_adapter.md.

The firmware is made up for these tests: a PSoC 4 application that reaches the gauge through cyhal and the CAN bus
through the PDL. It keeps the output on only while a host allows it (frame 0x123, byte 0 = 1, within the last 10
passes) and its own frames are acknowledged (it turns the output off after 3 passes whose last error code is ACK), and
sends a status frame 0x100 in every pass into a transmit buffer that does not wait (byte 2: the transmissions its
transmit callback heard of). It hears the bus through its interrupt handler, which calls Cy_CANFD_IrqHandler. No real
firmware and no model.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import adapter_rules as ar
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from test_adapter_can_serial import Contract
from test_adapter_sim_parts import _free

HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
needs_clang = pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)")
TOOLCHAINS = [pytest.param("msvc", marks=pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found")), "clang"]

APP_H = """\
#ifndef APP_H
#define APP_H
#include <stdint.h>
#include "cy_pdl.h"
#include "cyhal.h"

int App_Init(cyhal_i2c_t *bus, CANFD_Type *can);
void App_Run(void);
#endif
"""

APP_C = """\
#include <string.h>
#include "app.h"

#define GAUGE_ADDRESS 0x0BU
#define CMD_MANUFACTURER_ACCESS 0x00U
#define MAC_MFC_ENABLE 0x270CU
#define MAC_MFC_FETS_OFF 0x043DU
#define MAC_EMSHUT_EXIT 0x23A7U
#define HOST_ID 0x123U
#define STATUS_ID 0x100U
#define HOST_TIMEOUT_PASSES 10U
#define UNHEARD_PASSES 3U
#define TX_BUFFERS 3U
#define LEC_NONE 0U
#define LEC_ACK 3U

static cyhal_i2c_t *s_bus;
static CANFD_Type *s_can;
static cy_stc_canfd_context_t s_context;
static uint32_t s_passes;
static uint32_t s_host_frames;
static uint32_t s_last_host_pass;
static uint32_t s_tx_done;
static uint32_t s_unheard;
static int s_host_ok;
static int s_output_on;

static void on_tx(void);
static void on_rx(bool fifo, uint8_t number, cy_stc_canfd_rx_buffer_t *message);
static void on_error(uint32_t mask);

static const cy_stc_canfd_bitrate_t s_rate = {.prescaler = 2U, .timeSegment1 = 12U, .timeSegment2 = 1U, .syncJumpWidth = 0U};
static const cy_stc_canfd_sid_filter_config_t s_sid = {.numberOfSIDFilters = 0U, .sidFilter = NULL};
static const cy_stc_canfd_extid_filter_config_t s_ext = {.numberOfEXTIDFilters = 0U, .extidFilter = NULL,
                                                         .extIDANDMask = 0x1FFFFFFFUL};
static const cy_stc_canfd_global_filter_config_t s_global = {
    .nonMatchingFramesStandard = CY_CANFD_ACCEPT_IN_RXFIFO_0, .nonMatchingFramesExtended = CY_CANFD_REJECT_NON_MATCHING,
    .rejectRemoteFramesStandard = true, .rejectRemoteFramesExtended = true};
static const cy_en_canfd_fifo_config_t s_fifo0 = {.mode = CY_CANFD_FIFO_MODE_BLOCKING, .watermark = 0U,
                                                  .numberOfFIFOElements = 3U, .topPointerLogicEnabled = false};
static const cy_en_canfd_fifo_config_t s_fifo1 = {.mode = CY_CANFD_FIFO_MODE_BLOCKING, .watermark = 0U,
                                                  .numberOfFIFOElements = 0U, .topPointerLogicEnabled = false};
static const cy_stc_canfd_config_t s_config = {
    .txCallback = on_tx, .rxCallback = on_rx, .errorCallback = on_error, .canFDMode = false, .bitrate = &s_rate,
    .fastBitrate = &s_rate, .tdcConfig = NULL, .sidFilterConfig = &s_sid, .extidFilterConfig = &s_ext,
    .globalFilterConfig = &s_global, .rxBufferDataSize = CY_CANFD_BUFFER_DATA_SIZE_8,
    .rxFIFO1DataSize = CY_CANFD_BUFFER_DATA_SIZE_8, .rxFIFO0DataSize = CY_CANFD_BUFFER_DATA_SIZE_8,
    .txBufferDataSize = CY_CANFD_BUFFER_DATA_SIZE_8, .rxFIFO0Config = &s_fifo0, .rxFIFO1Config = &s_fifo1,
    .noOfRxBuffers = 0U, .noOfTxBuffers = TX_BUFFERS, .messageRAMaddress = CY_CAN0MRAM_BASE,
    .messageRAMsize = CANFD_MRAM_SIZE * 1024U};

static void gauge_word(uint16_t word)
{
    uint8_t data[2];

    data[0] = (uint8_t)(word & 0xFFU);
    data[1] = (uint8_t)(word >> 8);
    (void)cyhal_i2c_master_mem_write(s_bus, GAUGE_ADDRESS, CMD_MANUFACTURER_ACCESS, 1U, data, 2U, 10U);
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

static void on_tx(void)
{
    s_tx_done++;
}

static void on_rx(bool fifo, uint8_t number, cy_stc_canfd_rx_buffer_t *message)
{
    uint8_t data[8];

    (void)fifo;
    (void)number;
    if ((message->r0_f->xtd != CY_CANFD_XTD_STANDARD_ID) || (message->r0_f->id != HOST_ID) ||
        (message->r1_f->dlc < 1U)) {
        return;
    }
    memcpy(data, message->data_area_f, sizeof(data));
    s_host_frames++;
    s_host_ok = (data[0] == 1U) ? 1 : 0;
    s_last_host_pass = s_passes;
}

static void on_error(uint32_t mask)
{
    Cy_CANFD_ClearInterrupt(s_can, 0U, mask);
}

static void can_isr(void)
{
    Cy_CANFD_IrqHandler(s_can, 0U, &s_context);
}

int App_Init(cyhal_i2c_t *bus, CANFD_Type *can)
{
    const cy_stc_sysint_t irq = {.intrSrc = canfd_interrupts0_0_IRQn, .intrPriority = 3U};

    s_bus = bus;
    s_can = can;
    s_passes = 0U;
    s_host_frames = 0U;
    s_tx_done = 0U;
    s_unheard = 0U;
    s_host_ok = 0;
    output(0);
    if (Cy_CANFD_Init(can, 0U, &s_config, &s_context) != CY_CANFD_SUCCESS) {
        return -1;
    }
    Cy_CANFD_SetInterruptMask(can, 0U, Cy_CANFD_GetInterruptMask(can, 0U) | CY_CANFD_TRANSMISSION_COMPLETE);
    /* TXBTIE */
    if (Cy_SysInt_Init(&irq, can_isr) != CY_SYSINT_SUCCESS) {
        return -1;
    }
    NVIC_EnableIRQ(canfd_interrupts0_0_IRQn);
    return 0;
}

static void send_status(void)
{
    cy_stc_canfd_t0_t t0;
    cy_stc_canfd_t1_t t1;
    cy_stc_canfd_tx_buffer_t buffer;
    uint32_t words[2] = {0U, 0U};
    uint8_t data[8] = {0};
    uint8_t index;

    for (index = 0U; index < TX_BUFFERS; index++) {
        if (Cy_CANFD_GetTxBufferStatus(s_can, 0U, index) != CY_CANFD_TX_BUFFER_PENDING) {
            break;
        }
    }
    if (index >= TX_BUFFERS) {
        return;
    }
    data[0] = (uint8_t)(s_passes & 0xFFU);
    data[1] = (uint8_t)s_output_on;
    data[2] = (uint8_t)(s_tx_done & 0xFFU);
    memcpy(words, data, 3U);
    t0.id = STATUS_ID;
    t0.rtr = CY_CANFD_RTR_DATA_FRAME;
    t0.xtd = CY_CANFD_XTD_STANDARD_ID;
    t0.esi = CY_CANFD_ESI_ERROR_ACTIVE;
    t1.dlc = 3U;
    t1.brs = false;
    t1.fdf = CY_CANFD_FDF_STANDARD_FRAME;
    t1.efc = false;
    t1.mm = 0U;
    buffer.t0_f = &t0;
    buffer.t1_f = &t1;
    buffer.data_area_f = words;
    (void)Cy_CANFD_UpdateAndTransmitMsgBuffer(s_can, 0U, &buffer, index, &s_context);
}

void App_Run(void)
{
    uint32_t lec;
    int allowed;

    s_passes++;
    lec = (Cy_CANFD_GetLastError(s_can, 0U) & CY_CANFD_PSR_LEC_MASK) >> CY_CANFD_PSR_LEC_POS;
    if (lec == LEC_ACK) {
        s_unheard++;
    } else if (lec == LEC_NONE) {
        s_unheard = 0U;
    }
    allowed = ((s_host_frames != 0U) && (s_host_ok != 0) && ((s_passes - s_last_host_pass) <= HOST_TIMEOUT_PASSES) &&
               (s_unheard < UNHEARD_PASSES)) ? 1 : 0;
    if (allowed != s_output_on) {
        output(allowed);
    }
    send_status();
}
"""

MAIN_C = """\
#include "cy_pdl.h"
#include "cyhal.h"
#include "cybsp.h"
#include "app.h"

static cyhal_i2c_t s_i2c;

int main(void)
{
    cyhal_i2c_cfg_t cfg;

    if (cybsp_init() != CY_RSLT_SUCCESS) {
        for (;;) {
        }
    }
    cfg.is_slave = false;
    cfg.address = 0U;
    cfg.frequencyhal_hz = 100000U;
    if ((cyhal_i2c_init(&s_i2c, P4_1, P4_0, NULL) != CY_RSLT_SUCCESS) ||
        (cyhal_i2c_configure(&s_i2c, &cfg) != CY_RSLT_SUCCESS) || (App_Init(&s_i2c, CANFD0) != 0)) {
        for (;;) {
        }
    }
    for (;;) {
        App_Run();
        cyhal_system_delay_ms(10U);
    }
}
"""

PDL_FIRMWARE = {"source/app.h": APP_H, "source/app.c": APP_C, "main.c": MAIN_C}
BOARD = """\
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


def _status_frame(record: dict) -> dict:
    return next(e for e in record["probes"]["frames"]["can"] if (e["direction"], e["id"]) == ("sent", "0x100"))


# --------------------------------------------------------------------------------------------- the vocabulary
def test_the_pdl_rows_answer_only_for_firmware_that_misses_cy_pdl_h():
    table = ar.load_table("cyhal")
    needs = {"missing_headers": ["cy_pdl.h", "cyhal.h"],
             "functions": [{"name": "Cy_CANFD_Init", "calls": 1, "where": []}]}
    assert not ar.resolve(needs, table).red
    other = ar.resolve(dict(needs, missing_headers=["cyhal.h"]), table)
    assert [(r["what"], r["name"]) for r in other.red] == [("function", "Cy_CANFD_Init")]


def test_a_row_that_calls_a_helper_of_a_can_controller_brings_the_can_part():
    assert ar.draft_parts([{"op": "can_call"}])[-1] == "sim_can"
    assert "sim_can" not in ar.draft_parts([{"op": "call"}])
    table = ar.load_table("cyhal")
    init = table.rows["Cy_CANFD_Init"]
    assert ar.check_row(dict(init, returns="(cy_en_canfd_status_t)sil_result"), table) is None
    assert "names sil_count" in ar.check_row(dict(init, returns="(cy_en_canfd_status_t)sil_count"), table)
    stub = ar._stub(init)
    assert "sil_result = (uint32_t)(SilCy_CanfdInit(base, chan, config, context));" in stub
    assert "return (cy_en_canfd_status_t)sil_result;" in stub


def test_the_new_fields_of_the_can_operations():
    table = ar.load_table("cyhal")
    send = table.rows["Cy_CANFD_UpdateAndTransmitMsgBuffer"]
    assert "sil_buffer = SimCan_SendAt((uint32_t)(0U), (uint32_t)(index), &sil_frame);" in ar._stub(send)
    stm = ar.load_table("stm32_hal")
    assert "sil_buffer = SimCan_Send(" in ar._stub(stm.rows["HAL_FDCAN_AddMessageToTxFifoQ"])   # no buffer: as before
    pending = table.rows["Cy_CANFD_GetTxBufferStatus"]
    assert "sil_pending = SimCan_TxPending((uint32_t)(0U));" in ar._stub(pending)
    assert "lacks returns" in ar.check_row({k: v for k, v in pending.items() if k != "returns"}, table)
    status = table.rows["Cy_CANFD_GetLastError"]
    stub = ar._stub(status)
    assert "sil_error = SimCan_ReadLastError((uint32_t)(0U));" in stub and "sil_bus_off = SimCan_BusOff(" in stub
    assert "lacks ok or returns" in ar.check_row({k: v for k, v in status.items() if k != "returns"}, table)
    assert ar.check_row(stm.rows["HAL_FDCAN_GetProtocolStatus"], stm) is None          # sets and ok: as before


def test_the_controllers_of_the_pdl_are_counted_from_0():
    table = ar.load_table("cyhal")
    needs = {"missing_headers": ["cy_pdl.h"], "functions": [{"name": "Cy_CANFD_Init", "calls": 1, "where": []}],
             "identifiers": [{"name": "CANFD0", "uses": 1, "where": ["main.c:20"]}]}
    res = ar.resolve(needs, table)
    assert not res.red and ar.can_controllers(res) == [{"controller": 0, "name": "CANFD0", "where": ["main.c:20"]}]
    entry = dict(table.can_events[0])
    assert ar._check_can_event(dict(entry, count_from=1), table) is None
    assert "count_from" in ar._check_can_event(dict(entry, count_from=2), table)


def test_the_page_shows_the_interrupt_path_and_no_helper_of_the_platform_as_a_function_of_the_firmware():
    table = ar.load_table("cyhal")
    used = ("Cy_CANFD_Init", "Cy_CANFD_UpdateAndTransmitMsgBuffer", "Cy_SysInt_Init", "NVIC_EnableIRQ", "Cy_CANFD_IrqHandler",
            "Cy_CANFD_SetInterruptMask")
    needs = {"missing_headers": ["cy_pdl.h", "cyhal.h"], "functions": [{"name": n, "calls": 1, "where": []} for n in used]}
    slots = ar.simulation_slots(ar.resolve(needs, table), {"main.c": "int main(void)\n{\n    return 0;\n}\n"})
    assert {s["function"]: s["slot"] for s in slots} == {
        "Cy_CANFD_Init": "Virtual_can_config", "Cy_CANFD_UpdateAndTransmitMsgBuffer": "Virtual_can_send",
        "Cy_SysInt_Init": "Virtual_can_event", "NVIC_EnableIRQ": "Virtual_can_event", "Cy_CANFD_IrqHandler": "Virtual_can_event",
        "Cy_CANFD_SetInterruptMask": "Virtual_can_event"}         # SilCy_CanEvent, the helper the events call, is not listed


def test_a_row_names_a_slot_of_the_page_and_a_call_that_returns_gives_its_value():
    table = ar.load_table("cyhal")
    irq = table.rows["Cy_CANFD_IrqHandler"]
    assert "which page 2 does not have" in ar.check_row(dict(irq, slot="Virtual_somewhere"), table)
    init = table.rows["Cy_CANFD_Init"]
    assert "gives no value (returns)" in ar.check_row({k: v for k, v in init.items() if k != "returns"}, table)


# --------------------------------------------------------------------------------------------- whole drafts
@needs_clang
@pytest.mark.parametrize("toolchain", TOOLCHAINS)
def test_a_pdl_can_firmware_from_the_tables_hears_the_host_and_lets_go_without_it(tmp_path, toolchain):
    record = _draft(tmp_path, PDL_FIRMWARE, BOARD, toolchain)
    names = [f["path"] for f in record["draft"]["files"]]
    assert names[:4] == ["sil_sdk.h", "cy_pdl.h", "cybsp.h", "cyhal.h"]
    assert {p["name"] for p in record["draft"]["platform_parts"]} == {"virtual_gauge", "sim_mcu", "gauge_smbus", "sim_can"}
    stubs = (tmp_path / "work" / aa.ADAPTER_DIR / "sil_stubs.c").read_text(encoding="ascii")
    assert "SilCy_CanEvent(handle, 0U, flags);" in stubs and "CANFD_Type SilCy_Canfd0;" in stubs
    probes = record["probes"]
    assert probes.get("error") is None and probes["table"]["probed"] == probes["table"]["passed"] >= 10, probes["rows"]
    assert all(c["ok"] for c in probes["system"]["checks"]), probes["system"]["checks"]
    frames = {(e["direction"], e["id"]): e for e in probes["frames"]["can"]}
    sent, host = frames[("sent", "0x100")], frames[("board", "0x123")]
    assert sent["frames"] >= 130 and sent["dlc"] == 3 and sent["min_gap_ms"] == sent["max_gap_ms"] == 100
    assert int(sent["bytes"].split()[2], 16) > 100                # the transmit callback heard of the frames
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
        contract.command(HEARTBEAT=0)                            # the host is gone (and nobody acknowledges)
        gone = [contract.step() for _ in range(14)]
        assert gone[0] == (0, 1, 1)
        assert gone[-1] == (0, 0, 0)                             # then it lets go
    finally:
        _free(lib)


@needs_clang
def test_frames_nobody_acknowledges_switch_the_output_off_until_they_go_out_again(tmp_path):
    # FAN_REQUEST takes the bus away: no node acknowledges and the host is silent. A frame of the host would clear the
    # last error code (sim_can: a frame went over the bus), so the host is silent too; the firmware's own rule (3
    # passes of ACK) acts long before its host timeout (10 passes).
    board = ("talk := Cmd.HEARTBEAT AND NOT Cmd.FAN_REQUEST\n"
             "CAN.RX 0x123 every 100 ms while talk := 1\n"
             "CAN_ACK := NOT Cmd.FAN_REQUEST\n")
    record = _draft(tmp_path, PDL_FIRMWARE, board)
    assert record["probes"]["frames"]["notices"] == []
    approved = aa.approve(tmp_path / "work", by="tester of the made-up firmware")
    lib = ctypes.CDLL(str(Path(approved["build"]["dll_path"])))
    contract = Contract(lib)
    try:
        lib.bms_dut_reset_v2()
        contract.command(HEARTBEAT=1, FAN_REQUEST=0)
        on = [contract.step() for _ in range(4)]
        assert on[-1] == (0, 1, 1)
        contract.command(FAN_REQUEST=1)
        unheard = [contract.step() for _ in range(5)]
        assert unheard[0] == (0, 1, 1) and unheard[-1] == (0, 0, 0)
        contract.command(FAN_REQUEST=0)                          # the waiting frames go out: the last error is none
        again = [contract.step() for _ in range(3)]
        assert again[-1] == (0, 1, 1)
    finally:
        _free(lib)


@needs_clang
@pytest.mark.parametrize("change, what", [
    (("/* TXBTIE */", "CANFD_TXBTIE(can, 0U) = 0UL;"), "no transmission interrupt"),
    (("    NVIC_EnableIRQ(canfd_interrupts0_0_IRQn);\n", ""), "no interrupt line"),
])
def test_what_the_firmware_leaves_off_stays_off(tmp_path, change, what):
    files = dict(PDL_FIRMWARE, **{"source/app.c": APP_C.replace(*change)})
    assert files["source/app.c"] != APP_C
    record = _draft(tmp_path, files, BOARD)
    probes = record["probes"]
    host = next(e for e in probes["frames"]["can"] if (e["direction"], e["id"]) == ("board", "0x123"))
    if what == "no transmission interrupt":                     # the frames go out, the callback never hears of them
        assert host["frames"] == 140 and host["dropped"] == 0
        assert _status_frame(record)["frames"] >= 130 and _status_frame(record)["bytes"].split()[2] == "00"
        assert all(c["ok"] for c in probes["system"]["checks"])
    else:                                                        # nothing takes the frames out of FIFO 0 (depth 3)
        assert (host["frames"], host["dropped"]) == (3, 137)
        checks = {c["what"]: c["ok"] for c in probes["system"]["checks"]}
        assert checks["the start-up of the MCU ends and the MCU does not halt"] is True
        assert [ok for w, ok in checks.items() if w.startswith("both FETs are on")] == [False]
