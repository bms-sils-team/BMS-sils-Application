"""The platform parts "sim_can" and "sim_serial" (dut/parts/, 2026-11-28): the CAN controllers and the serial ports of
the MCU that a host adapter builds with (docs/ai_adapter.md, "Platform parts").

Each part is built as a DLL of its own, with a small test file that exports what a test calls, with MSVC and with the
bundled clang (each compiler skips when it is absent), under the warnings-as-errors flags of the platform. No firmware
and no model is involved: the expectations are what the headers of the parts say.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from test_adapter_platform_parts import _firmware
from test_adapter_sim_parts import COMPILERS, _build, _free

ROOT = Path(__file__).resolve().parents[2]
CAN = ROOT / "dut" / "parts" / "sim_can"
SERIAL = ROOT / "dut" / "parts" / "sim_serial"

CAN_HELPER = """\
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "sim_can.h"

#define T_EVENTS 64U

static uint32_t s_events[T_EVENTS][4];
static uint32_t s_event_count;
static int s_echo;

static void handler(uint32_t controller, uint32_t event, uint32_t flags, void *handle, void *argument)
{
    SimCanFrame f;

    (void)argument;
    if (s_event_count < T_EVENTS) {
        s_events[s_event_count][0] = controller;
        s_events[s_event_count][1] = event;
        s_events[s_event_count][2] = flags;
        s_events[s_event_count][3] = (uint32_t)(uintptr_t)handle;
        s_event_count++;
    }
    if ((s_echo != 0) && (event == SIM_CAN_EVENT_RX_FIFO0)) {
        s_echo = 0;
        memset(&f, 0, sizeof(f));
        f.id = 0x7FFU;
        f.dlc = 1U;
        (void)SimCan_Deliver(controller, &f);
    }
}

void T_Fresh(void)
{
    SimCan_PowerOn();
    SimCan_SetEventHandler(handler, NULL);
    s_event_count = 0U;
    s_echo = 0;
}

void T_EchoOnce(void) { s_echo = 1; }
uint32_t T_EventCount(void) { return s_event_count; }
uint32_t T_Event(uint32_t i, uint32_t k) { return (i < T_EVENTS && k < 4U) ? s_events[i][k] : 0U; }
int T_StartTagged(uint32_t c, uint32_t tag) { return SimCan_Start(c, (void *)(uintptr_t)tag); }

static void fill(SimCanFrame *f, uint32_t id, int extended, int remote, uint32_t dlc, uint32_t first)
{
    uint32_t i;

    memset(f, 0, sizeof(*f));
    f->id = id;
    f->extended = extended;
    f->remote = remote;
    f->dlc = dlc;
    for (i = 0U; i < SIM_CAN_DATA_BYTES; ++i) {
        f->data[i] = (uint8_t)(first + i);
    }
}

int T_Send(uint32_t c, uint32_t id, int extended, uint32_t dlc, uint32_t first)
{
    SimCanFrame f;
    fill(&f, id, extended, 0, dlc, first);
    return SimCan_Send(c, &f);
}

int T_SendAt(uint32_t c, uint32_t buffer, uint32_t id, int extended, int remote, uint32_t dlc)
{
    SimCanFrame f;
    fill(&f, id, extended, remote, dlc, id & 0xFFU);
    return SimCan_SendAt(c, buffer, &f);
}

int T_Deliver(uint32_t c, uint32_t id, int extended, int remote, uint32_t dlc, uint32_t first)
{
    SimCanFrame f;
    fill(&f, id, extended, remote, dlc, first);
    return SimCan_Deliver(c, &f);
}

/* out: id, extended, remote, dlc, data[0], data[dlc - 1], filter */
int T_Receive(uint32_t c, uint32_t fifo, uint32_t *out)
{
    SimCanFrame f;
    if (SimCan_Receive(c, fifo, &f) == 0) {
        return 0;
    }
    out[0] = f.id;
    out[1] = (uint32_t)f.extended;
    out[2] = (uint32_t)f.remote;
    out[3] = f.dlc;
    out[4] = f.data[0];
    out[5] = (f.dlc > 0U) ? f.data[f.dlc - 1U] : 0U;
    out[6] = f.filter;
    return 1;
}
"""

CAN_EXPORTS = ["SimCan_PowerOn", "SimCan_McuReset", "SimCan_SetTimeMs", "SimCan_Configure", "SimCan_SetGlobalFilter",
               "SimCan_SetFilter", "SimCan_NotifyOn", "SimCan_NotifyOff", "SimCan_Stop", "SimCan_Started",
               "SimCan_TxFree", "SimCan_TxWaiting", "SimCan_RxLevel", "SimCan_LastError", "SimCan_ReadLastError",
               "SimCan_BusOff", "SimCan_BusTick", "SimCan_DeliverEvents", "SimCan_EventsWaiting", "SimCan_LogClear",
               "SimCan_LogEntries", "SimCan_LogController", "SimCan_LogDirection", "SimCan_LogId", "SimCan_LogExtended",
               "SimCan_LogFrames", "SimCan_LogRejected", "SimCan_LogDropped", "SimCan_LogFirstMs", "SimCan_LogLastMs",
               "SimCan_LogMinGapMs", "SimCan_LogMaxGapMs", "SimCan_LogDlc", "SimCan_LogByte", "SimCan_LogEntriesLost",
               "SimCan_LogUnacked", "T_EchoOnce", "T_EventCount", "T_Event", "T_StartTagged", "T_Send", "T_Deliver", "T_Receive", "T_Fresh",
               "SimCan_TxPending", "T_SendAt"]

SERIAL_HELPER = """\
#include <stddef.h>
#include <stdint.h>
#include "sim_serial.h"

uint32_t T_Write(uint32_t key, uint32_t first, uint32_t length)
{
    uint8_t bytes[64];
    uint32_t i;

    for (i = 0U; (i < length) && (i < 64U); ++i) {
        bytes[i] = (uint8_t)(first + i);
    }
    return SimSerial_Write(key, bytes, length);
}

uint32_t T_WriteNull(uint32_t key, uint32_t length) { return SimSerial_Write(key, NULL, length); }
"""

SERIAL_EXPORTS = ["SimSerial_PowerOn", "SimSerial_SetTimeMs", "SimSerial_LogClear", "SimSerial_LogChannels",
                  "SimSerial_LogKey", "SimSerial_LogWrites", "SimSerial_LogBytes", "SimSerial_LogLastMs",
                  "SimSerial_LogKept", "SimSerial_LogByte", "SimSerial_LogLost", "T_WriteNull", "T_Write"]

U32 = ctypes.c_uint32


@pytest.fixture(scope="module", params=COMPILERS)
def can(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(f"sim_can_{request.param}")
    (tmp / "can_helper.c").write_text(CAN_HELPER, encoding="ascii", newline="\n")
    lib = _build(request.param, tmp, "sim_can_test", [CAN / "sim_can.c", tmp / "can_helper.c"], [CAN, tmp], CAN_EXPORTS)
    for fn in CAN_EXPORTS:
        if fn.startswith(("SimCan_Log", "SimCan_Tx", "SimCan_Rx", "SimCan_LastError", "SimCan_ReadLastError",
                          "SimCan_DeliverEvents", "SimCan_EventsWaiting", "T_EventCount", "T_Event")):
            getattr(lib, fn).restype = U32
    lib.SimCan_LogExtended.restype = ctypes.c_int
    for fn in ("SimCan_LogController", "SimCan_LogDirection", "SimCan_LogId", "SimCan_LogExtended", "SimCan_LogFrames",
               "SimCan_LogRejected", "SimCan_LogDropped", "SimCan_LogFirstMs", "SimCan_LogLastMs", "SimCan_LogMinGapMs",
               "SimCan_LogMaxGapMs", "SimCan_LogDlc", "SimCan_TxFree", "SimCan_TxWaiting", "SimCan_LastError",
               "SimCan_ReadLastError", "SimCan_Stop", "SimCan_Started", "SimCan_BusOff", "SimCan_TxPending"):
        getattr(lib, fn).argtypes = [U32]
    lib.SimCan_LogByte.argtypes = lib.SimCan_RxLevel.argtypes = lib.T_Event.argtypes = [U32, U32]
    lib.SimCan_SetTimeMs.argtypes = [U32]
    lib.SimCan_Configure.argtypes = [U32, U32, U32, U32]
    lib.SimCan_SetGlobalFilter.argtypes = [U32, U32, U32, ctypes.c_int, ctypes.c_int]
    lib.SimCan_SetFilter.argtypes = [U32, ctypes.c_int, U32, U32, U32, U32, U32]
    lib.SimCan_NotifyOn.argtypes = [U32, U32, U32]
    lib.SimCan_NotifyOff.argtypes = [U32, U32]
    lib.SimCan_BusTick.argtypes = [U32, ctypes.c_int]
    lib.T_StartTagged.argtypes = [U32, U32]
    lib.T_Send.argtypes = [U32, U32, ctypes.c_int, U32, U32]
    lib.T_SendAt.argtypes = [U32, U32, U32, ctypes.c_int, ctypes.c_int, U32]
    lib.T_Deliver.argtypes = [U32, U32, ctypes.c_int, ctypes.c_int, U32, U32]
    lib.T_Receive.argtypes = [U32, U32, ctypes.POINTER(U32)]
    yield lib
    _free(lib)


@pytest.fixture(scope="module", params=COMPILERS)
def serial(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(f"sim_serial_{request.param}")
    (tmp / "serial_helper.c").write_text(SERIAL_HELPER, encoding="ascii", newline="\n")
    lib = _build(request.param, tmp, "sim_serial_test", [SERIAL / "sim_serial.c", tmp / "serial_helper.c"],
                 [SERIAL, tmp], SERIAL_EXPORTS)
    for fn in SERIAL_EXPORTS[3:]:
        getattr(lib, fn).restype = U32
    for fn in ("SimSerial_LogKey", "SimSerial_LogWrites", "SimSerial_LogBytes", "SimSerial_LogLastMs",
               "SimSerial_LogKept", "SimSerial_SetTimeMs"):
        getattr(lib, fn).argtypes = [U32]
    lib.SimSerial_LogByte.argtypes = [U32, U32]
    lib.T_Write.argtypes = [U32, U32, U32]
    lib.T_WriteNull.argtypes = [U32, U32]
    yield lib
    _free(lib)


SIM_CAN_TO_FIFO0, SIM_CAN_TO_FIFO1, SIM_CAN_REJECT, SIM_CAN_FILTER_OFF = 0, 1, 2, 3
RANGE, DUAL, MASK = 0, 1, 2
NOTIFY_RX0, NOTIFY_RX1, NOTIFY_TX = 1, 2, 4
EVENT_RX0, EVENT_RX1, EVENT_TX = 0, 1, 2
ERROR_NONE, ERROR_ACK, ERROR_NO_CHANGE = 0, 1, 2
DELIVERED, REJECTED, DROPPED = 0, 1, 2
SENT, BOARD = 0, 1
NO_FILTER = 0xFFFFFFFF


def _ready(lib, *, tx: int = 3, fifo0: int = 3, fifo1: int = 3, tag: int = 0x51) -> None:
    lib.T_Fresh()
    assert lib.SimCan_Configure(0, tx, fifo0, fifo1) == 0
    assert lib.T_StartTagged(0, tag) == 0


def _receive(lib, fifo: int):
    out = (U32 * 7)()
    if not lib.T_Receive(0, fifo, out):
        return None
    return {"id": out[0], "extended": out[1], "remote": out[2], "dlc": out[3], "first": out[4], "last": out[5],
            "filter": out[6]}


def _log(lib) -> list:
    return [{"controller": lib.SimCan_LogController(i), "direction": lib.SimCan_LogDirection(i), "id": lib.SimCan_LogId(i),
             "extended": lib.SimCan_LogExtended(i), "frames": lib.SimCan_LogFrames(i), "rejected": lib.SimCan_LogRejected(i),
             "dropped": lib.SimCan_LogDropped(i), "first": lib.SimCan_LogFirstMs(i), "last": lib.SimCan_LogLastMs(i),
             "min_gap": lib.SimCan_LogMinGapMs(i), "max_gap": lib.SimCan_LogMaxGapMs(i), "dlc": lib.SimCan_LogDlc(i),
             "bytes": [lib.SimCan_LogByte(i, k) for k in range(8)]}
            for i in range(lib.SimCan_LogEntries())]


# --------------------------------------------------------------------------------------------- the request
def test_the_request_offers_the_bus_parts_with_their_headers(tmp_path):
    prompt = aa.build_prompt(_firmware(tmp_path), None)
    for name in ("sim_can", "sim_serial"):
        part = aa.PLATFORM_PARTS[name]
        assert part["kind"] == "bus" and "needs" not in part and all((ROOT / f).is_file() for f in part["files"])
        assert f'Platform part "{name}" ({part["title"]}): {part["about"]}' in prompt
        header = next(f for f in part["files"] if f.endswith(".h"))
        assert (ROOT / header).read_text(encoding="utf-8").rstrip() in prompt
        assert "----- BEGIN " + Path(next(f for f in part["files"] if f.endswith(".c"))).name not in prompt
    rules = " ".join(aa.RULES.split())
    assert "the adapter runs SimCan_DeliverEvents inside SimMcu_Run, and its handler calls the firmware's callbacks" in rules
    assert "A stand-in of a transmit function calls SimSerial_Write; nothing is received." in rules


# --------------------------------------------------------------------------------------------- sim_can
def test_a_controller_needs_its_set_up_and_refuses_what_does_not_exist(can):
    can.T_Fresh()
    assert can.SimCan_Configure(4, 3, 3, 3) == -1                      # no fifth controller
    assert can.SimCan_Configure(0, 0, 3, 3) == -1 and can.SimCan_Configure(0, 33, 3, 3) == -1
    assert can.SimCan_Configure(0, 3, 65, 3) == -1
    assert can.T_StartTagged(0, 1) == -1                                # not configured
    assert can.SimCan_SetGlobalFilter(0, 0, 0, 0, 0) == -1 and can.SimCan_NotifyOn(0, 1, 0) == -1
    assert can.T_Send(0, 0x10, 0, 8, 0) == -1 and can.SimCan_TxFree(0) == 0
    assert can.SimCan_Configure(0, 3, 3, 3) == 0 and can.SimCan_TxFree(0) == 3
    assert can.T_Send(0, 0x10, 0, 8, 0) == -1                          # configured, not started
    assert can.T_StartTagged(0, 1) == 0 and can.SimCan_Started(0) == 1
    assert can.T_StartTagged(0, 1) == -1                                # already started
    assert can.SimCan_SetFilter(0, 0, 32, MASK, 0, 0, 0) == -1         # filters 0 .. 31
    assert can.SimCan_SetFilter(0, 0, 31, MASK, 0, 0, 0) == 0
    assert can.SimCan_SetFilter(0, 0, 0, 3, 0, 0, 0) == -1             # no fourth way to compare
    assert can.T_Send(0, 0x10, 0, 9, 0) == -1                          # at most 8 bytes


def test_frames_wait_in_the_transmit_buffers_until_the_bus_acknowledges(can):
    _ready(can)
    assert [can.T_Send(0, 0x10 + k, 0, 8, k) for k in range(3)] == [0, 1, 2]
    assert can.T_Send(0, 0x13, 0, 8, 0) == -1 and can.SimCan_TxFree(0) == 0 and can.SimCan_TxWaiting(0) == 3
    can.SimCan_BusTick(0, 0)                                           # nobody acknowledges
    assert can.SimCan_TxWaiting(0) == 3 and can.SimCan_LastError(0) == ERROR_ACK and can.SimCan_LogEntries() == 0
    assert can.SimCan_LogUnacked(0) == 1 and can.SimCan_LogUnacked(1) == 0
    assert can.SimCan_ReadLastError(0) == ERROR_ACK and can.SimCan_LastError(0) == ERROR_NO_CHANGE
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_TxWaiting(0) == 0 and can.SimCan_TxFree(0) == 3 and can.SimCan_LastError(0) == ERROR_NONE
    log = _log(can)
    assert [(e["direction"], e["id"], e["frames"], e["dlc"]) for e in log] == [(SENT, 0x10, 1, 8), (SENT, 0x11, 1, 8),
                                                                              (SENT, 0x12, 1, 8)]
    assert log[2]["bytes"] == [2, 3, 4, 5, 6, 7, 8, 9]
    # the buffers work as a FIFO: the next frame goes to the buffer after the last one used
    assert can.T_Send(0, 0x10, 0, 2, 0) == 0 and can.T_Send(0, 0x10, 0, 2, 0) == 1
    can.SimCan_BusTick(0, 1)
    assert can.T_Send(0, 0x10, 0, 2, 0) == 2 and can.T_Send(0, 0x10, 0, 2, 0) == 0
    assert can.SimCan_BusOff(0) == 0


def test_a_transmit_done_event_comes_only_for_the_buffers_whose_notification_is_on(can):
    _ready(can, tag=0x99)
    assert can.SimCan_NotifyOn(0, NOTIFY_TX, 0) == 0                    # the notification without a buffer (BufferIndexes 0)
    for k in range(3):
        can.T_Send(0, 0x20, 0, 8, k)
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_EventsWaiting() == 0 and can.SimCan_DeliverEvents() == 0
    assert can.SimCan_NotifyOn(0, NOTIFY_RX0, 0b111) == 0              # buffers without the transmit notification
    for k in range(3):
        can.T_Send(0, 0x20, 0, 8, k)
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_EventsWaiting() == 0
    assert can.SimCan_NotifyOn(0, NOTIFY_TX, 0b101) == 0
    for k in range(3):
        can.T_Send(0, 0x20, 0, 8, k)
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_DeliverEvents() == 1
    assert [can.T_Event(0, k) for k in range(4)] == [0, EVENT_TX, 0b101, 0x99]
    assert can.SimCan_NotifyOff(0, NOTIFY_TX) == 0                      # off clears the mask of the buffers too
    assert can.SimCan_NotifyOn(0, NOTIFY_TX, 0) == 0
    for k in range(3):
        can.T_Send(0, 0x20, 0, 8, k)
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_EventsWaiting() == 0


def test_frames_in_buffers_the_firmware_chooses_go_out_in_the_order_of_arbitration(can):
    _ready(can, tag=0x77)
    assert can.SimCan_NotifyOn(0, NOTIFY_TX, 0b011) == 0
    extended_100 = (0x100 << 18) | 5                                   # an extended identifier with the base 0x100
    assert can.T_SendAt(0, 0, 0x050, 0, 0, 9) == -1                    # at most 8 bytes, in a buffer that is free
    assert can.T_SendAt(0, 2, 0x300, 0, 0, 8) == 2
    assert can.T_SendAt(0, 0, extended_100, 1, 0, 2) == 0
    assert can.T_SendAt(0, 1, 0x100, 0, 0, 1) == 1
    assert can.T_SendAt(0, 2, 0x050, 0, 0, 1) == -1                    # buffer 2 still waits
    assert can.T_SendAt(0, 3, 0x050, 0, 0, 1) == -1                    # there is no buffer 3
    assert can.SimCan_TxPending(0) == 0b111 and can.SimCan_TxWaiting(0) == 3 and can.SimCan_TxFree(0) == 0
    can.SimCan_BusTick(0, 0)                                           # nobody acknowledges: they wait
    assert can.SimCan_TxPending(0) == 0b111 and can.SimCan_LastError(0) == ERROR_ACK and can.SimCan_LogEntries() == 0
    assert can.SimCan_LogUnacked(0) == 1
    can.SimCan_BusTick(0, 1)
    # the lower base identifier first; with the same base, the standard frame before the extended one
    assert [(e["id"], e["extended"], e["dlc"]) for e in _log(can)] == [(0x100, 0, 1), (extended_100, 1, 2), (0x300, 0, 8)]
    assert can.SimCan_TxPending(0) == 0 and can.SimCan_TxFree(0) == 3 and can.SimCan_LastError(0) == ERROR_NONE
    assert can.SimCan_DeliverEvents() == 1                             # one transmit-done event, for buffers 0 and 1
    assert [can.T_Event(0, k) for k in range(4)] == [0, EVENT_TX, 0b011, 0x77]
    # a remote frame after a data frame of the same identifier
    assert can.T_SendAt(0, 0, 0x200, 0, 1, 0) == 0 and can.T_SendAt(0, 1, 0x200, 0, 0, 1) == 1
    can.SimCan_LogClear()
    can.SimCan_BusTick(0, 1)
    assert can.SimCan_LogEntries() == 1 and can.SimCan_LogFrames(0) == 2 and can.SimCan_LogDlc(0) == 0


def test_a_controller_takes_frames_one_way_at_a_time_and_a_stop_drops_the_chosen_ones(can):
    _ready(can)
    assert can.T_Send(0, 0x10, 0, 1, 0) == 0
    assert can.T_SendAt(0, 1, 0x20, 0, 0, 1) == -1                     # frames wait in the order they were put
    can.SimCan_BusTick(0, 1)
    assert can.T_SendAt(0, 1, 0x20, 0, 0, 1) == 1
    assert can.T_Send(0, 0x10, 0, 1, 0) == -1                          # a frame waits in a chosen buffer
    assert can.SimCan_TxPending(0) == 0b010
    assert can.SimCan_Stop(0) == 0 and can.SimCan_TxPending(0) == 0 and can.SimCan_TxWaiting(0) == 0
    assert can.T_StartTagged(0, 1) == 0
    assert can.T_Send(0, 0x10, 0, 1, 0) == 0                           # a stop starts the FIFO at buffer 0 again
    assert can.SimCan_TxPending(0) == 0b001                            # a frame of the FIFO is pending as well
    can.SimCan_BusTick(0, 1)
    assert can.T_SendAt(0, 2, 0x20, 0, 0, 1) == 2
    can.SimCan_McuReset()
    assert can.SimCan_TxPending(0) == 0 and can.SimCan_Started(0) == 0


def test_the_filters_decide_in_the_order_of_their_index_and_the_global_rule_takes_the_rest(can):
    _ready(can)
    assert can.SimCan_SetGlobalFilter(0, SIM_CAN_TO_FIFO0, SIM_CAN_REJECT, 1, 0) == 0
    assert can.SimCan_SetFilter(0, 0, 0, MASK, 0x100, 0x700, SIM_CAN_TO_FIFO1) == 0      # 0x100 .. 0x1FF
    assert can.SimCan_SetFilter(0, 0, 1, RANGE, 0x150, 0x20F, SIM_CAN_REJECT) == 0       # 0x150: filter 0 first
    assert can.SimCan_SetFilter(0, 0, 2, DUAL, 0x300, 0x301, SIM_CAN_TO_FIFO0) == 0
    assert can.SimCan_SetFilter(0, 1, 0, MASK, 0x18FF0000, 0x1FFF0000, SIM_CAN_TO_FIFO1) == 0
    assert can.T_Deliver(0, 0x150, 0, 0, 2, 1) == DELIVERED
    assert can.T_Deliver(0, 0x205, 0, 0, 2, 1) == REJECTED
    assert can.T_Deliver(0, 0x301, 0, 0, 2, 1) == DELIVERED
    assert can.T_Deliver(0, 0x030, 0, 0, 8, 7) == DELIVERED                              # no filter: the global rule
    assert can.T_Deliver(0, 0x030, 0, 1, 0, 0) == REJECTED                               # remote standard frames rejected
    assert can.T_Deliver(0, 0x18FF50E5, 1, 0, 8, 0) == DELIVERED
    assert can.T_Deliver(0, 0x0CF00400, 1, 0, 8, 0) == REJECTED                          # extended, no filter
    assert can.SimCan_RxLevel(0, 0) == 2 and can.SimCan_RxLevel(0, 1) == 2
    assert _receive(can, 1) == {"id": 0x150, "extended": 0, "remote": 0, "dlc": 2, "first": 1, "last": 2, "filter": 0}
    assert _receive(can, 0)["filter"] == 2
    got = _receive(can, 0)
    assert (got["id"], got["dlc"], got["first"], got["last"], got["filter"]) == (0x030, 8, 7, 14, NO_FILTER)
    assert _receive(can, 1)["extended"] == 1
    assert _receive(can, 0) is None and can.SimCan_RxLevel(0, 0) == 0
    assert can.SimCan_SetFilter(0, 0, 0, MASK, 0, 0, SIM_CAN_FILTER_OFF) == 0           # a filter switched off
    assert can.T_Deliver(0, 0x150, 0, 0, 1, 0) == REJECTED                               # now filter 1 decides
    board = {e["id"]: e for e in _log(can) if e["direction"] == BOARD}
    assert (board[0x150]["frames"], board[0x150]["rejected"]) == (1, 1) and board[0x205]["rejected"] == 1


def test_a_full_fifo_drops_and_frames_before_a_delivery_make_one_event(can):
    _ready(can, tag=0x42)
    assert can.SimCan_NotifyOn(0, NOTIFY_RX0, 0) == 0
    assert [can.T_Deliver(0, 0x030, 0, 0, 8, k) for k in range(4)] == [DELIVERED] * 3 + [DROPPED]
    assert can.SimCan_EventsWaiting() == 1 and can.SimCan_DeliverEvents() == 1
    assert [can.T_Event(0, k) for k in range(4)] == [0, EVENT_RX0, 0, 0x42]
    entry = _log(can)[0]
    assert (entry["direction"], entry["frames"], entry["dropped"]) == (BOARD, 3, 1)
    assert can.T_Deliver(0, 0x031, 0, 0, 1, 0) == DROPPED and can.SimCan_EventsWaiting() == 0
    assert _receive(can, 0)["first"] == 0                                   # the oldest frame first


def test_an_event_the_handler_causes_waits_for_the_next_delivery(can):
    _ready(can)
    assert can.SimCan_NotifyOn(0, NOTIFY_RX0 | NOTIFY_RX1, 0) == 0
    can.T_EchoOnce()                                                        # the handler delivers one more frame
    assert can.T_Deliver(0, 0x030, 0, 0, 8, 0) == DELIVERED
    assert can.SimCan_DeliverEvents() == 1 and can.SimCan_EventsWaiting() == 1
    assert can.SimCan_DeliverEvents() == 1 and can.T_EventCount() == 2 and can.SimCan_EventsWaiting() == 0


def test_a_controller_that_is_not_started_or_stopped_takes_no_frame(can):
    can.T_Fresh()
    assert can.T_Deliver(0, 0x030, 0, 0, 8, 0) == DROPPED                   # not configured
    assert can.SimCan_Configure(0, 3, 3, 3) == 0
    assert can.T_Deliver(0, 0x030, 0, 0, 8, 0) == DROPPED                   # not started
    assert can.T_StartTagged(0, 1) == 0
    can.T_Send(0, 0x10, 0, 8, 0)
    can.T_Send(0, 0x11, 0, 8, 0)
    assert can.SimCan_Stop(0) == 0 and can.SimCan_TxWaiting(0) == 0 and can.SimCan_Stop(0) == -1
    can.SimCan_BusTick(0, 1)
    assert [e["direction"] for e in _log(can)] == [BOARD]                   # nothing was sent
    assert can.T_StartTagged(0, 1) == 0                                     # a stopped controller starts again


def test_an_mcu_reset_clears_the_controllers_and_keeps_the_log(can):
    _ready(can)
    can.T_Send(0, 0x10, 0, 8, 0)
    can.SimCan_BusTick(0, 1)
    can.T_Deliver(0, 0x030, 0, 0, 8, 0)
    can.SimCan_McuReset()
    assert can.SimCan_Started(0) == 0 and can.SimCan_TxFree(0) == 0 and can.SimCan_RxLevel(0, 0) == 0
    assert can.SimCan_LogEntries() == 2
    can.SimCan_PowerOn()
    assert can.SimCan_LogEntries() == 0


def test_the_log_keeps_times_gaps_and_the_bytes_of_the_last_frame(can):
    _ready(can)
    for now, first in ((0, 1), (100, 2), (300, 3), (400, 4)):
        can.SimCan_SetTimeMs(now)
        can.T_Send(0, 0x010, 0, 8, first)
        can.SimCan_BusTick(0, 1)
    entry = _log(can)[0]
    assert (entry["frames"], entry["first"], entry["last"], entry["min_gap"], entry["max_gap"]) == (4, 0, 400, 100, 200)
    assert entry["bytes"] == [4, 5, 6, 7, 8, 9, 10, 11]
    can.T_Send(0, 0x010, 0, 2, 9)
    can.SimCan_BusTick(0, 1)
    entry = _log(can)[0]
    assert (entry["dlc"], entry["bytes"]) == (2, [9, 10, 0, 0, 0, 0, 0, 0])
    _ready(can, tx=32)
    for k in range(70):
        assert can.T_Send(0, 0x100 + k, 0, 1, 0) >= 0
        can.SimCan_BusTick(0, 1)
    assert can.SimCan_LogEntries() == 64 and can.SimCan_LogEntriesLost() == 6
    assert can.SimCan_LogFrames(64) == 0 and can.SimCan_LogByte(0, 8) == 0             # nothing beyond the ends


# --------------------------------------------------------------------------------------------- sim_serial
def test_a_serial_port_keeps_its_writes_and_its_last_bytes(serial):
    serial.SimSerial_PowerOn()
    serial.SimSerial_SetTimeMs(500)
    assert serial.T_Write(0x40004400, 0x41, 3) == 3
    assert (serial.SimSerial_LogChannels(), serial.SimSerial_LogKey(0), serial.SimSerial_LogWrites(0),
            serial.SimSerial_LogBytes(0), serial.SimSerial_LogLastMs(0)) == (1, 0x40004400, 1, 3, 500)
    assert [serial.SimSerial_LogByte(0, k) for k in range(serial.SimSerial_LogKept(0))] == [0x41, 0x42, 0x43]
    serial.SimSerial_SetTimeMs(600)
    assert serial.T_Write(0x40004400, 0, 40) == 40
    assert (serial.SimSerial_LogWrites(0), serial.SimSerial_LogBytes(0), serial.SimSerial_LogKept(0)) == (2, 43, 32)
    assert [serial.SimSerial_LogByte(0, k) for k in range(32)] == list(range(8, 40))       # the last 32, oldest first
    assert serial.SimSerial_LogByte(0, 32) == 0 and serial.SimSerial_LogLastMs(0) == 600


def test_serial_ports_beyond_the_channels_are_counted_and_a_power_on_clears(serial):
    serial.SimSerial_PowerOn()
    for key in range(9):
        assert serial.T_Write(key, 0, 1) == 1
    assert serial.SimSerial_LogChannels() == 8 and serial.SimSerial_LogLost() == 1
    assert serial.T_WriteNull(0, 4) == 0 and serial.SimSerial_LogWrites(0) == 1          # no bytes, nothing taken
    assert serial.T_WriteNull(0, 0) == 0 and serial.SimSerial_LogWrites(0) == 2          # an empty write is a write
    serial.SimSerial_PowerOn()
    assert serial.SimSerial_LogChannels() == 0 and serial.SimSerial_LogLost() == 0
