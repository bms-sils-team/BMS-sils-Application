"""The platform parts "sim_mcu" and "gauge_smbus" (dut/parts/, 2026-11-27): the MCU side and the bus bytes of the
virtual gauge that a host adapter builds with (docs/ai_adapter.md, "Platform parts").

Each part is built as a DLL of its own, with a small test file that exports what a test calls, with MSVC and with the
bundled clang (each compiler skips when it is absent), under the warnings-as-errors flags of the platform. No firmware
and no model is involved: the expectations are what the headers of the parts say.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build as db
from bms_core import dut_build_clang as dbc
from bms_core.cli import main
from test_adapter_platform_parts import ENTRY_SOURCE, HAL_STAND_IN, PARAMS, REQSET, SCENARIOS, Canned, _draft, _firmware

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "dut" / "parts" / "sim_mcu"
SMBUS = ROOT / "dut" / "parts" / "gauge_smbus"
GAUGE = ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim"
HAVE_MSVC = db.find_vcvars()[0] is not None
HAVE_CLANG = dbc.find_clang() is not None
COMPILERS = [pytest.param("msvc", marks=pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")),
             pytest.param("clang", marks=pytest.mark.skipif(not HAVE_CLANG, reason="the clang compiler of llvm-mingw is absent (set BMS_CLANG_ROOT)"))]

SIM_HELPER = """\
#include <stddef.h>
#include <stdint.h>
#include "sim_mcu.h"

#define T_RECORDS 128U

static uint32_t s_calls[4];
static uint32_t s_times[T_RECORDS];
static uint32_t s_ids[T_RECORDS];
static uint32_t s_record_count;
static uint32_t s_events[T_RECORDS][3];
static uint32_t s_event_count;
static uint32_t s_before_halt;
static uint32_t s_after_halt;
static uint32_t s_runs;

static void timer_callback(void *argument, uint32_t event)
{
    uint32_t id = (uint32_t)(uintptr_t)argument;
    s_calls[id & 3U] += 1U;
    if (s_record_count < T_RECORDS) {
        s_times[s_record_count] = (uint32_t)SimMcu_TimeUs();
        s_ids[s_record_count] = event;
        s_record_count++;
    }
}

static void halting_timer_callback(void *argument, uint32_t event)
{
    (void)argument;
    (void)event;
    s_before_halt += 1U;
    SimMcu_Halt();
    s_after_halt += 1U;
}

static void pin_handler(uint32_t port, uint32_t pin, uint32_t edge, void *argument)
{
    (void)argument;
    if (s_event_count < T_RECORDS) {
        s_events[s_event_count][0] = port;
        s_events[s_event_count][1] = pin;
        s_events[s_event_count][2] = edge;
        s_event_count++;
    }
    if ((port == 0U) && (pin == 1U)) {
        SimMcu_PinWrite(0U, 2U, 1);
    }
}

static void counting_code(void)
{
    s_runs += 1U;
}

static void halting_code(void)
{
    s_before_halt += 1U;
    SimMcu_Halt();
    s_after_halt += 1U;
}

static void inner_halting_code(void)
{
    SimMcu_Halt();
}

static void outer_code(void)
{
    s_before_halt += 1U;
    (void)SimMcu_Run(inner_halting_code);
    s_after_halt += 1U;
}

int T_RunNested(void) { return SimMcu_Run(outer_code); }

void T_Clear(void)
{
    uint32_t i;
    for (i = 0U; i < 4U; ++i) {
        s_calls[i] = 0U;
    }
    s_record_count = 0U;
    s_event_count = 0U;
    s_before_halt = 0U;
    s_after_halt = 0U;
    s_runs = 0U;
}

int T_StartTimer(uint32_t period_us, uint32_t id)
{
    return SimMcu_TimerStart(period_us, timer_callback, (void *)(uintptr_t)id, id);
}

int T_StartHaltingTimer(uint32_t period_us)
{
    return SimMcu_TimerStart(period_us, halting_timer_callback, NULL, 0U);
}

uint32_t T_Calls(uint32_t id) { return s_calls[id & 3U]; }
uint32_t T_RecordCount(void) { return s_record_count; }
uint32_t T_RecordTime(uint32_t i) { return (i < T_RECORDS) ? s_times[i] : 0U; }
uint32_t T_RecordId(uint32_t i) { return (i < T_RECORDS) ? s_ids[i] : 0U; }
void T_InstallHandler(void) { SimMcu_SetPinEventHandler(pin_handler, NULL); }
uint32_t T_EventCount(void) { return s_event_count; }
uint32_t T_Event(uint32_t i, uint32_t field) { return ((i < T_RECORDS) && (field < 3U)) ? s_events[i][field] : 0U; }
int T_RunCounting(void) { return SimMcu_Run(counting_code); }
int T_RunHalting(void) { return SimMcu_Run(halting_code); }
uint32_t T_Runs(void) { return s_runs; }
uint32_t T_BeforeHalt(void) { return s_before_halt; }
uint32_t T_AfterHalt(void) { return s_after_halt; }
"""

SIM_EXPORTS = ["SimMcu_PowerOn", "SimMcu_McuReset", "SimMcu_PinConfigure", "SimMcu_PinEdges", "T_RunNested",
               "SimMcu_PinWrite", "SimMcu_PinDrive",
               "SimMcu_PinLevel", "SimMcu_PinIsOutput", "SimMcu_DeliverPinEvents", "SimMcu_EventsWaiting",
               "SimMcu_EventsLost", "SimMcu_TickMs", "SimMcu_TimeUs", "SimMcu_Advance", "SimMcu_TimerStop",
               "SimMcu_Halted", "T_Clear", "T_StartTimer", "T_StartHaltingTimer", "T_Calls", "T_RecordCount",
               "T_RecordTime", "T_RecordId", "T_InstallHandler", "T_EventCount", "T_Event", "T_RunCounting",
               "T_RunHalting", "T_Runs", "T_BeforeHalt", "T_AfterHalt"]

GAUGE_HELPER = """\
#include <stdint.h>
#include "virtual_gauge.h"
#include "gauge_smbus.h"

void T_GaugeOn(uint32_t cells)
{
    VGauge_SetSeriesCells(cells);
    VGauge_PowerOn();
    GaugeSmbus_Reset();
}

int T_GaugeStep(float max_v, float min_v, float current_a, float temperature_c)
{
    static const float trip[6] = {4.2f, 2.5f, 12.0f, -26.0f, 55.0f, -20.0f};
    static const float recovery[6] = {4.1f, 2.7f, 1.0f, -1.0f, 50.0f, -15.0f};
    VGaugeSettings settings;
    VGaugePackValues pack;
    VGaugeProtectionState state_in;
    VGaugeProtectionState state_out;
    uint32_t i;

    for (i = 0U; i < VGAUGE_PROTECTIONS; ++i) {
        settings.protection[i].trip = trip[i];
        settings.protection[i].recovery = recovery[i];
        settings.protection[i].trip_ticks = 10U;
        settings.protection[i].recovery_ticks = 10U;
        state_in.count[i] = 0U;
        state_in.tripped[i] = 0;
        state_out.count[i] = 0U;
        state_out.tripped[i] = 0;
    }
    pack.max_cell_voltage_v = max_v;
    pack.min_cell_voltage_v = min_v;
    pack.current_a = current_a;
    pack.temperature_c = temperature_c;
    VGauge_Step(&settings, &pack, &state_in, &state_out, 100U);
    return VGauge_HasValidData();
}
"""

GAUGE_EXPORTS = ["GaugeSmbus_Reset", "GaugeSmbus_Read", "GaugeSmbus_Write", "GaugeSmbus_Pec", "GaugeSmbus_LogClear",
                 "GaugeSmbus_LogCount", "GaugeSmbus_LogSubcommands", "GaugeSmbus_LogSubcommandCommand",
                 "GaugeSmbus_LogSubcommandValue", "GaugeSmbus_LogSubcommandCount", "GaugeSmbus_LogSubcommandsLost",
                 "GaugeSmbus_TapClear", "GaugeSmbus_TapSafetyStatus", "GaugeSmbus_TapWord", "GaugeSmbus_TapBlock",
                 "VGauge_ReadWord", "VGauge_ReadBlock", "VGauge_WriteWord", "VGauge_SetBusLost", "T_GaugeOn", "T_GaugeStep"]


def _build(compiler: str, tmp: Path, name: str, sources, include_dirs, exports):
    def_file = tmp / f"{name}.def"
    def_file.write_text(f"LIBRARY {name}\nEXPORTS\n" + "".join(f"    {e}\n" for e in exports), encoding="ascii", newline="\n")
    build = db.build_dut if compiler == "msvc" else dbc.build_dut_clang
    built = build(sources, include_dirs, tmp / f"out_{compiler}", name=name, entry=exports[-1], interface_header=None,
                  def_file=def_file)
    assert built.ok, f"{compiler}: {built.reason}\n{(built.record or {}).get('log_tail', '')}"
    return ctypes.CDLL(str(built.dll))


def _free(lib) -> None:
    handle = lib._handle
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
    kernel32.FreeLibrary(handle)


@pytest.fixture(scope="module", params=COMPILERS)
def sim(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(f"sim_mcu_{request.param}")
    (tmp / "sim_helper.c").write_text(SIM_HELPER, encoding="ascii", newline="\n")
    lib = _build(request.param, tmp, "sim_mcu_test", [SIM / "sim_mcu.c", tmp / "sim_helper.c"], [SIM, tmp], SIM_EXPORTS)
    for fn in ("SimMcu_PinConfigure",):
        getattr(lib, fn).argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    lib.SimMcu_PinEdges.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    for fn in ("SimMcu_PinWrite", "SimMcu_PinDrive"):
        getattr(lib, fn).argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
    for fn in ("SimMcu_PinLevel", "SimMcu_PinIsOutput"):
        getattr(lib, fn).argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    lib.SimMcu_TimeUs.restype = ctypes.c_uint64
    for fn in ("SimMcu_TickMs", "SimMcu_DeliverPinEvents", "SimMcu_EventsWaiting", "SimMcu_EventsLost", "T_Calls",
               "T_RecordCount", "T_RecordTime", "T_RecordId", "T_EventCount", "T_Event", "T_Runs", "T_BeforeHalt",
               "T_AfterHalt"):
        getattr(lib, fn).restype = ctypes.c_uint32
    lib.SimMcu_Advance.argtypes = [ctypes.c_uint32]
    lib.T_StartTimer.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    lib.T_StartHaltingTimer.argtypes = [ctypes.c_uint32]
    lib.T_Calls.argtypes = lib.T_RecordTime.argtypes = lib.T_RecordId.argtypes = [ctypes.c_uint32]
    lib.T_Event.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    yield lib
    _free(lib)


def _fresh(lib) -> None:
    lib.SimMcu_PowerOn()
    lib.T_Clear()
    lib.T_InstallHandler()


# --------------------------------------------------------------------------------------------- sim_mcu
def test_an_output_holds_what_the_firmware_writes_and_an_input_what_the_board_drives(sim):
    _fresh(sim)
    assert sim.SimMcu_PinLevel(0, 1) == 0 and sim.SimMcu_PinIsOutput(0, 1) == 0
    sim.SimMcu_PinWrite(0, 5, 1)                     # never configured: a write makes it an output
    assert sim.SimMcu_PinIsOutput(0, 5) == 1 and sim.SimMcu_PinLevel(0, 5) == 1
    sim.SimMcu_PinConfigure(0, 1, 0, 0)              # configured as an input
    sim.SimMcu_PinDrive(0, 1, 1)
    sim.SimMcu_PinWrite(0, 1, 0)                     # a write of the latch of an input changes nothing the board sees
    assert sim.SimMcu_PinLevel(0, 1) == 1 and sim.SimMcu_PinIsOutput(0, 1) == 0
    sim.SimMcu_PinEdges(0, 1, 2)                     # edges only: still an input
    assert sim.SimMcu_PinIsOutput(0, 1) == 0
    sim.SimMcu_PinDrive(0, 1, 0)
    assert sim.SimMcu_EventsWaiting() == 1
    assert sim.SimMcu_DeliverPinEvents() == 1
    sim.SimMcu_PinConfigure(0, 1, 1, 0)
    assert sim.SimMcu_PinIsOutput(0, 1) == 1 and sim.SimMcu_PinLevel(0, 1) == 0   # now the latch counts
    sim.SimMcu_PinWrite(0, 1, 1)
    assert sim.SimMcu_PinLevel(0, 1) == 1
    sim.SimMcu_PinWrite(15, 31, 1)                   # the last pin exists
    sim.SimMcu_PinConfigure(15, 31, 1, 0)
    assert sim.SimMcu_PinLevel(15, 31) == 1
    sim.SimMcu_PinWrite(16, 0, 1)                    # a pin that does not exist is ignored
    assert sim.SimMcu_PinLevel(16, 0) == 0 and sim.SimMcu_PinLevel(0, 32) == 0
    sim.SimMcu_McuReset()                            # every pin an input at 0 again
    assert sim.SimMcu_PinIsOutput(0, 1) == 0 and sim.SimMcu_PinLevel(0, 1) == 0 and sim.SimMcu_PinLevel(15, 31) == 0


def test_only_configured_edges_are_delivered_in_order_and_an_edge_the_handler_causes_waits(sim):
    _fresh(sim)
    sim.SimMcu_PinConfigure(0, 1, 0, 2)              # input, falling edge
    sim.SimMcu_PinConfigure(0, 2, 1, 1)              # output, rising edge
    sim.SimMcu_PinConfigure(0, 3, 0, 0)              # input, no edge
    sim.SimMcu_PinDrive(0, 1, 1)                     # rising: not configured
    sim.SimMcu_PinDrive(0, 3, 1)
    assert sim.SimMcu_EventsWaiting() == 0
    sim.SimMcu_PinDrive(0, 1, 0)                     # falling
    sim.SimMcu_PinDrive(0, 1, 0)                     # no change: no edge
    assert sim.SimMcu_EventsWaiting() == 1
    assert sim.SimMcu_DeliverPinEvents() == 1
    assert sim.T_EventCount() == 1 and [sim.T_Event(0, f) for f in range(3)] == [0, 1, 2]
    # the handler wrote pin 2 high (a rising edge of a configured output): it waits for the next delivery
    assert sim.SimMcu_EventsWaiting() == 1 and sim.T_EventCount() == 1
    assert sim.SimMcu_DeliverPinEvents() == 1 and [sim.T_Event(1, f) for f in range(3)] == [0, 2, 1]
    assert sim.SimMcu_DeliverPinEvents() == 0


def test_at_most_the_capacity_of_edges_waits_and_the_others_are_counted(sim):
    _fresh(sim)
    sim.SimMcu_PinConfigure(1, 0, 0, 3)
    for k in range(70):
        sim.SimMcu_PinDrive(1, 0, (k + 1) % 2)      # 70 edges
    assert sim.SimMcu_EventsWaiting() == 64 and sim.SimMcu_EventsLost() == 6
    sim.SimMcu_McuReset()                            # a reset drops the waiting edges and keeps the count of the lost
    assert sim.SimMcu_EventsWaiting() == 0 and sim.SimMcu_EventsLost() == 6
    sim.SimMcu_PowerOn()
    assert sim.SimMcu_EventsLost() == 0


def test_timers_fire_in_the_order_of_their_times_and_the_tick_counts_milliseconds(sim):
    _fresh(sim)
    assert sim.T_StartTimer(1000, 0) == 0            # every millisecond
    assert sim.T_StartTimer(25000, 1) == 1           # every 25 ms
    assert sim.T_StartTimer(25000, 2) == 2           # at the same times as timer 1: after it
    assert sim.T_StartTimer(0, 3) == -1              # no period
    sim.SimMcu_Advance(100)
    assert sim.SimMcu_TickMs() == 100 and sim.SimMcu_TimeUs() == 100000
    assert sim.T_Calls(0) == 100 and sim.T_Calls(1) == 4 and sim.T_Calls(2) == 4
    times = [sim.T_RecordTime(i) for i in range(sim.T_RecordCount())]
    ids = [sim.T_RecordId(i) for i in range(sim.T_RecordCount())]
    assert times == sorted(times) and times[0] == 1000 and times[-1] == 100000
    at_25 = [ids[i] for i, t in enumerate(times) if t == 25000]
    assert at_25 == [0, 1, 2]                        # equal times: in the order the timers were started
    sim.SimMcu_TimerStop(0)
    sim.SimMcu_Advance(50)
    assert sim.T_Calls(0) == 100 and sim.T_Calls(1) == 6 and sim.SimMcu_TickMs() == 150
    sim.SimMcu_McuReset()                            # time 0, no timer
    sim.SimMcu_Advance(100)
    assert sim.SimMcu_TickMs() == 100 and sim.T_Calls(1) == 6


def test_a_halt_returns_to_the_platform_and_no_firmware_code_runs_until_a_reset(sim):
    _fresh(sim)
    assert sim.T_RunCounting() == 0 and sim.T_Runs() == 1
    assert sim.T_RunHalting() == 1
    assert sim.T_BeforeHalt() == 1 and sim.T_AfterHalt() == 0      # the code after the halt did not run
    assert sim.SimMcu_Halted() == 1
    assert sim.T_RunCounting() == 1 and sim.T_Runs() == 1          # a halted MCU runs nothing
    sim.SimMcu_McuReset()
    assert sim.SimMcu_Halted() == 0 and sim.T_RunCounting() == 0 and sim.T_Runs() == 2
    # a halt inside an inner run ends the outer run too
    sim.T_Clear()
    assert sim.T_RunNested() == 1 and sim.T_BeforeHalt() == 1 and sim.T_AfterHalt() == 0
    sim.SimMcu_McuReset()
    assert sim.T_RunCounting() == 0
    # a timer callback that halts: the timers after it do not run
    sim.T_Clear()
    assert sim.T_StartHaltingTimer(10000) == 0
    assert sim.T_StartTimer(1000, 1) == 1
    sim.SimMcu_Advance(20)
    assert sim.T_BeforeHalt() == 1 and sim.T_AfterHalt() == 0 and sim.SimMcu_Halted() == 1
    assert sim.T_Calls(1) == 9                       # 1 .. 9 ms ran; at 10 ms the halting timer came first
    assert sim.SimMcu_TickMs() == 20                 # the time goes on


# --------------------------------------------------------------------------------------------- gauge_smbus
def _pec(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


@pytest.fixture(scope="module", params=COMPILERS)
def bus(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(f"gauge_smbus_{request.param}")
    (tmp / "gauge_helper.c").write_text(GAUGE_HELPER, encoding="ascii", newline="\n")
    lib = _build(request.param, tmp, "gauge_smbus_test",
                 [SMBUS / "gauge_smbus.c", GAUGE / "virtual_gauge.c", tmp / "gauge_helper.c"], [SMBUS, GAUGE, tmp],
                 GAUGE_EXPORTS)
    u8p = ctypes.POINTER(ctypes.c_uint8)
    lib.GaugeSmbus_Read.argtypes = [ctypes.c_uint8, ctypes.c_uint8, u8p, ctypes.c_uint32]
    lib.GaugeSmbus_Write.argtypes = [ctypes.c_uint8, ctypes.c_uint8, u8p, ctypes.c_uint32]
    lib.GaugeSmbus_Pec.argtypes = [ctypes.c_uint8, u8p, ctypes.c_uint32]
    lib.GaugeSmbus_Pec.restype = ctypes.c_uint8
    lib.VGauge_ReadWord.argtypes = [ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint16)]
    lib.VGauge_WriteWord.argtypes = [ctypes.c_uint8, ctypes.c_uint16]
    lib.VGauge_ReadBlock.argtypes = [ctypes.c_uint8, u8p, ctypes.c_uint8, u8p]
    lib.T_GaugeOn.argtypes = [ctypes.c_uint32]
    lib.T_GaugeStep.argtypes = [ctypes.c_float] * 4
    lib.GaugeSmbus_LogCount.argtypes = [ctypes.c_uint8, ctypes.c_uint32]
    for fn in ("GaugeSmbus_LogCount", "GaugeSmbus_LogSubcommands", "GaugeSmbus_LogSubcommandCount",
               "GaugeSmbus_LogSubcommandsLost"):
        getattr(lib, fn).restype = ctypes.c_uint32
    lib.GaugeSmbus_LogSubcommandCommand.argtypes = lib.GaugeSmbus_LogSubcommandValue.argtypes = [ctypes.c_uint32]
    lib.GaugeSmbus_LogSubcommandCommand.restype = ctypes.c_uint8
    lib.GaugeSmbus_LogSubcommandValue.restype = ctypes.c_uint16
    lib.GaugeSmbus_LogSubcommandCount.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    lib.GaugeSmbus_TapSafetyStatus.argtypes = [ctypes.POINTER(ctypes.c_uint32)]
    u32p = ctypes.POINTER(ctypes.c_uint32)
    lib.GaugeSmbus_TapWord.argtypes = [ctypes.c_uint8, ctypes.POINTER(ctypes.c_uint16), u32p]
    lib.GaugeSmbus_TapBlock.argtypes = [ctypes.c_uint8, u8p, ctypes.c_uint32, u32p, u32p]
    lib.VGauge_SetBusLost.argtypes = [ctypes.c_int]
    yield lib
    lib.VGauge_SetBusLost(0)
    _free(lib)


def _measuring(lib) -> None:
    lib.T_GaugeOn(4)
    assert lib.T_GaugeStep(3.71, 3.69, -2.0, 25.0) == 1


def _read(lib, command: int, size: int, address: int = 0x0B):
    buf = (ctypes.c_uint8 * size)()
    return lib.GaugeSmbus_Read(address, command, buf, size), bytes(buf)


def _write(lib, command: int, data: bytes, address: int = 0x0B) -> int:
    buf = (ctypes.c_uint8 * max(1, len(data)))(*data)
    return lib.GaugeSmbus_Write(address, command, buf, len(data))


def _block(lib, command: int) -> bytes:
    buf, length = (ctypes.c_uint8 * 32)(), ctypes.c_uint8(0)
    assert lib.VGauge_ReadBlock(command, buf, 32, ctypes.byref(length)) == 0
    return bytes(buf)[:length.value]


def test_a_word_read_is_the_gauges_word_low_byte_first_with_its_pec(bus):
    _measuring(bus)
    word = ctypes.c_uint16(0)
    assert bus.VGauge_ReadWord(0x09, ctypes.byref(word)) == 0          # Voltage
    ack, data = _read(bus, 0x09, 5)
    lo, hi = word.value & 0xFF, word.value >> 8
    assert ack == 0 and data[:2] == bytes([lo, hi])
    assert data[2] == _pec(bytes([0x16, 0x09, 0x17, lo, hi])) and data[3:] == b"\xff\xff"
    ack, data = _read(bus, 0x09, 2)                                    # without the PEC byte
    assert ack == 0 and data == bytes([lo, hi])
    assert _read(bus, 0x09, 3, address=0x0C)[0] == 1                    # another device
    assert bus.GaugeSmbus_Read(0x0B, 0x09, None, 3) == 1                # no buffer


def test_a_block_read_is_count_data_pec_and_block_access_selects_a_block_first(bus):
    _measuring(bus)
    status = _block(bus, 0x54)                                         # OperationStatus
    ack, data = _read(bus, 0x54, len(status) + 4)
    assert ack == 0 and data[0] == len(status) and data[1:1 + len(status)] == status
    assert data[1 + len(status)] == _pec(bytes([0x16, 0x54, 0x17, len(status)]) + status)
    assert data[2 + len(status):] == b"\xff\xff"
    assert _read(bus, 0x44, 8)[0] == 1                                 # nothing selected yet
    assert _write(bus, 0x44, bytes([2, 0x10, 0x00])) == 1              # not a block of the gauge
    assert _write(bus, 0x44, bytes([3, 0x71, 0x00])) == 1              # the count must be 2
    assert _write(bus, 0x44, bytes([2, 0x71, 0x00])) == 0              # DAStatus1
    cells = _block(bus, 0x71)
    ack, data = _read(bus, 0x44, 40)
    assert ack == 0 and data[:3] == bytes([len(cells) + 2, 0x71, 0x00]) and data[3:3 + len(cells)] == cells
    assert data[3 + len(cells)] == _pec(bytes([0x16, 0x44, 0x17, len(cells) + 2, 0x71, 0x00]) + cells)
    good = _pec(bytes([0x16, 0x44, 2, 0x72, 0x00]))
    assert _write(bus, 0x44, bytes([2, 0x72, 0x00, good ^ 0x01])) == 1  # a PEC that does not match
    assert _write(bus, 0x44, bytes([2, 0x72, 0x00, good])) == 0
    assert _read(bus, 0x44, 40)[1][1] == 0x72
    bus.GaugeSmbus_Reset()
    assert _read(bus, 0x44, 8)[0] == 1


def test_a_word_write_reaches_the_gauge_and_a_pec_that_does_not_match_is_refused(bus):
    for value in (0x0000, 0x0010):
        _measuring(bus)
        direct = bus.VGauge_WriteWord(0x00, value)                     # ManufacturerAccess, written directly
        _measuring(bus)
        lo, hi = value & 0xFF, value >> 8
        assert _write(bus, 0x00, bytes([lo, hi])) == direct
        _measuring(bus)
        pec = _pec(bytes([0x16, 0x00, lo, hi]))
        assert _write(bus, 0x00, bytes([lo, hi, pec])) == direct
        assert _write(bus, 0x00, bytes([lo, hi, pec ^ 0x80])) == 1
    assert _write(bus, 0x00, bytes([0x10])) == 1                       # one byte is no word


def test_the_bus_log_counts_what_the_firmware_asked_and_what_the_gauge_did_not_answer(bus):
    _measuring(bus)
    bus.GaugeSmbus_LogClear()
    for _ in range(3):
        assert _read(bus, 0x09, 3)[0] == 0                             # Voltage, answered
    assert _read(bus, 0x0E, 3)[0] == 1                                 # AbsoluteStateOfCharge: the gauge has no answer
    assert _write(bus, 0x44, bytes([2, 0x73, 0x00])) == 1              # GaugeStatus1 by block access: not a block of the gauge
    assert _write(bus, 0x44, bytes([2, 0x71, 0x00])) == 0
    assert _read(bus, 0x09, 3, address=0x0C)[0] == 1                   # another device: not counted for the gauge
    count = bus.GaugeSmbus_LogCount
    assert [count(0x09, k) for k in range(4)] == [3, 0, 0, 0]
    assert [count(0x0E, k) for k in range(4)] == [0, 1, 0, 0]
    assert [count(0x44, k) for k in range(4)] == [0, 0, 1, 1]
    subs = [(bus.GaugeSmbus_LogSubcommandCommand(i), bus.GaugeSmbus_LogSubcommandValue(i),
             bus.GaugeSmbus_LogSubcommandCount(i, 2), bus.GaugeSmbus_LogSubcommandCount(i, 3))
            for i in range(bus.GaugeSmbus_LogSubcommands())]
    assert subs == [(0x44, 0x0073, 0, 1), (0x44, 0x0071, 1, 0)] and bus.GaugeSmbus_LogSubcommandsLost() == 0
    bus.GaugeSmbus_LogClear()
    assert count(0x09, 0) == 0 and bus.GaugeSmbus_LogSubcommands() == 0


def test_the_tap_holds_the_last_read_of_safety_status(bus):
    _measuring(bus)
    bus.GaugeSmbus_TapClear()
    status = ctypes.c_uint32(0xDEAD)
    assert bus.GaugeSmbus_TapSafetyStatus(ctypes.byref(status)) == -1   # nothing read since the clear
    assert _read(bus, 0x09, 3)[0] == 0
    assert bus.GaugeSmbus_TapSafetyStatus(ctypes.byref(status)) == -1   # another command does not count
    ack, data = _read(bus, 0x51, 6)
    block = _block(bus, 0x51)
    assert ack == 0 and bus.GaugeSmbus_TapSafetyStatus(ctypes.byref(status)) == 1
    assert status.value == int.from_bytes(block[:4], "little")
    assert bus.T_GaugeStep(float("nan"), 3.69, -2.0, 25.0) == 0          # the gauge cannot measure: it answers nothing
    assert _read(bus, 0x51, 6)[0] == 1 and bus.GaugeSmbus_TapSafetyStatus(ctypes.byref(status)) == 0


# the tap of the measurement registers (2026-11-28): what the firmware last read, for the telemetry of an adapter
TAP_NONE, TAP_REFUSED, TAP_READ = -1, 0, 1


def _tap_word(lib, command: int) -> tuple:
    value, order = ctypes.c_uint16(0xBEEF), ctypes.c_uint32(0xDEAD)
    state = lib.GaugeSmbus_TapWord(command, ctypes.byref(value), ctypes.byref(order))
    return state, (value.value if state == TAP_READ else None), order.value


def _tap_block(lib, block: int, size: int = 32) -> tuple:
    data, length, order = (ctypes.c_uint8 * 32)(*([0xEE] * 32)), ctypes.c_uint32(0xDEAD), ctypes.c_uint32(0xDEAD)
    state = lib.GaugeSmbus_TapBlock(block, data, size, ctypes.byref(length), ctypes.byref(order))
    return state, bytes(data), length.value, order.value


def test_the_tap_holds_the_last_read_of_every_word_and_which_read_came_last(bus):
    _measuring(bus)                                                    # 3.71 and 3.69 V, -2 A, 25 degC
    bus.GaugeSmbus_TapClear()
    assert _tap_word(bus, 0x0A) == (TAP_NONE, None, 0)                 # nothing read since the clear
    word = ctypes.c_uint16(0)
    assert _read(bus, 0x0A, 3)[0] == 0 and bus.VGauge_ReadWord(0x0A, ctypes.byref(word)) == 0     # Current
    assert word.value == 0x10000 - 2000                                # -2000 mA as the 16 bits of the register
    assert _tap_word(bus, 0x0A) == (TAP_READ, word.value, 1)
    kelvin = ctypes.c_uint16(0)
    assert _read(bus, 0x08, 2)[0] == 0 and bus.VGauge_ReadWord(0x08, ctypes.byref(kelvin)) == 0   # Temperature, no PEC byte
    assert kelvin.value in (2981, 2982)                                # 25 degC in 0.1 K
    assert _tap_word(bus, 0x08) == (TAP_READ, kelvin.value, 2)         # the later read has the higher number
    assert _read(bus, 0x0A, 1)[0] == 0                                 # one byte is no word: the tap keeps the last one
    assert _tap_word(bus, 0x0A) == (TAP_READ, word.value, 1)
    assert _read(bus, 0x0A, 3, address=0x0C)[0] == 1                   # another device: not a read of the gauge
    assert _tap_word(bus, 0x0A) == (TAP_READ, word.value, 1)
    assert _read(bus, 0x0E, 3)[0] == 1                                 # AbsoluteStateOfCharge: the gauge has no answer
    assert _tap_word(bus, 0x0E) == (TAP_REFUSED, None, 3)
    assert _tap_word(bus, 0x0D) == (TAP_NONE, None, 0)                 # RelativeStateOfCharge was never asked for
    assert bus.GaugeSmbus_TapWord(0x08, None, None) == TAP_READ        # the state alone
    assert bus.T_GaugeStep(float("nan"), 3.69, -2.0, 25.0) == 0        # the gauge cannot measure: it answers nothing
    assert _read(bus, 0x0A, 3)[0] == 1
    assert _tap_word(bus, 0x0A) == (TAP_REFUSED, None, 4)              # the firmware did not get the current this time
    assert _tap_word(bus, 0x08) == (TAP_READ, kelvin.value, 2)         # and has not asked for the temperature again
    for command in (0x44, 0x51, 0x71):                                 # blocks and block access are no words
        assert _tap_word(bus, command)[0] == TAP_NONE
    bus.GaugeSmbus_TapClear()
    assert _tap_word(bus, 0x0A) == (TAP_NONE, None, 0) and _tap_word(bus, 0x0E) == (TAP_NONE, None, 0)


def test_the_tap_holds_the_two_blocks_directly_and_through_block_access_with_the_bytes_the_firmware_took(bus):
    _measuring(bus)
    bus.GaugeSmbus_TapClear()
    cells, temperatures = _block(bus, 0x71), _block(bus, 0x72)        # DAStatus1 (32 bytes), DAStatus2 (26 bytes)
    assert (len(cells), len(temperatures)) == (32, 26)
    assert int.from_bytes(cells[0:2], "little") == 3710 and int.from_bytes(cells[2:4], "little") == 3690
    assert _tap_block(bus, 0x71) == (TAP_NONE, bytes([0xEE] * 32), 0, 0)
    assert _read(bus, 0x71, 40)[0] == 0                                # the whole block, directly
    assert _tap_block(bus, 0x71) == (TAP_READ, cells, 32, 1)
    assert _read(bus, 0x71, 9)[0] == 0                                 # the count and the four cell voltages only
    state, data, length, order = _tap_block(bus, 0x71)
    assert (state, data[:8], data[8:], length, order) == (TAP_READ, cells[:8], bytes([0xEE] * 24), 8, 2)
    assert _read(bus, 0x71, 1)[0] == 0                                 # the count byte alone: a read of no data
    assert _tap_block(bus, 0x71)[2:] == (0, 3)
    assert _write(bus, 0x44, bytes([2, 0x72, 0x00])) == 0              # DAStatus2 through block access
    assert _tap_block(bus, 0x72)[0] == TAP_NONE                        # a selection is no read
    assert _read(bus, 0x44, 40)[0] == 0
    state, data, length, order = _tap_block(bus, 0x72)
    assert (state, data[:26], length, order) == (TAP_READ, temperatures, 26, 4)
    kelvin = ctypes.c_uint16(0)
    assert bus.VGauge_ReadWord(0x08, ctypes.byref(kelvin)) == 0
    assert int.from_bytes(data[10:12], "little") == kelvin.value       # the cell temperature is Temperature, 0.1 K
    assert _read(bus, 0x44, 15)[0] == 0                                # count, subcommand and 12 data bytes
    assert _tap_block(bus, 0x72)[2:] == (12, 5)
    state, data, length, _ = _tap_block(bus, 0x72, size=4)             # a small buffer takes what fits
    assert (state, data[:4], data[4:], length) == (TAP_READ, temperatures[:4], bytes([0xEE] * 28), 12)
    assert bus.GaugeSmbus_TapBlock(0x72, None, 0, None, None) == TAP_READ
    assert _read(bus, 0x54, 8)[0] == 0 and _tap_block(bus, 0x54) == (TAP_NONE, bytes([0xEE] * 32), 0, 0)
    assert _tap_block(bus, 0x51)[0] == TAP_NONE                        # SafetyStatus has its own tap
    bus.GaugeSmbus_TapClear()
    assert _tap_block(bus, 0x71)[0] == TAP_NONE and _tap_block(bus, 0x72)[0] == TAP_NONE


def test_a_register_the_firmware_asked_for_and_did_not_get_is_a_refused_read(bus):
    """A lost bus: every read the firmware tries is refused, also a block it asks for through block access, whose
    selection is refused before any read of 0x44 comes. The block that was selected before is not the one asked for."""
    _measuring(bus)
    bus.GaugeSmbus_TapClear()
    assert _write(bus, 0x44, bytes([2, 0x72, 0x00])) == 0 and _read(bus, 0x44, 40)[0] == 0    # DAStatus2, read
    assert _read(bus, 0x0A, 3)[0] == 0 and _read(bus, 0x71, 40)[0] == 0
    assert [_tap_block(bus, 0x72)[0], _tap_block(bus, 0x71)[0], _tap_word(bus, 0x0A)[0]] == [TAP_READ] * 3
    bus.VGauge_SetBusLost(1)
    try:
        assert _write(bus, 0x44, bytes([2, 0x71, 0x00])) == 1          # the firmware asks for DAStatus1: refused
        assert _tap_block(bus, 0x71)[0] == TAP_REFUSED
        assert _tap_block(bus, 0x72)[0] == TAP_READ                    # not asked for again: what it read stays
        order = _tap_block(bus, 0x71)[3]
        assert _read(bus, 0x44, 40)[0] == 1                            # and its read of 0x44 is refused too
        assert _tap_block(bus, 0x71)[0] == TAP_REFUSED and _tap_block(bus, 0x71)[3] == order + 1
        assert _tap_block(bus, 0x72)[0] == TAP_READ
        assert _read(bus, 0x72, 40)[0] == 1 and _tap_block(bus, 0x72)[0] == TAP_REFUSED          # directly
        assert _read(bus, 0x0A, 3)[0] == 1 and _tap_word(bus, 0x0A)[0] == TAP_REFUSED
    finally:
        bus.VGauge_SetBusLost(0)
    assert _write(bus, 0x44, bytes([2, 0x71, 0x00])) == 0 and _read(bus, 0x44, 40)[0] == 0    # the bus is back
    assert _tap_block(bus, 0x71)[:3] == (TAP_READ, _block(bus, 0x71), 32)
    assert _read(bus, 0x0A, 3)[0] == 0 and _tap_word(bus, 0x0A)[0] == TAP_READ
    bus.GaugeSmbus_TapClear()                                          # a clear also forgets which block was asked for
    bus.GaugeSmbus_Reset()
    assert _read(bus, 0x44, 40)[0] == 1                                # nothing selected: a refused read of no block
    assert _tap_block(bus, 0x71)[0] == TAP_NONE and _tap_block(bus, 0x72)[0] == TAP_NONE


# --------------------------------------------------------------------------------------------- in a draft
BUS_WITH_PARTS = """\
/* The bus of the board through the SMBus bytes of the platform (gauge_smbus). */
#include "stm32f4xx_hal.h"
#include "gauge_smbus.h"

I2C_HandleTypeDef hi2c1;

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                   uint8_t *data, uint16_t size, uint32_t timeout_ms)
{
    (void)bus;
    (void)command_size;
    (void)timeout_ms;
    if ((address & 1U) != 0U) {
        return HAL_ERROR;
    }
    return (GaugeSmbus_Read((uint8_t)(address >> 1), (uint8_t)command, data, size) == GAUGE_SMBUS_OK) ? HAL_OK : HAL_ERROR;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *bus, uint16_t address, uint16_t command, uint16_t command_size,
                                    uint8_t *data, uint16_t size, uint32_t timeout_ms)
{
    (void)bus;
    (void)command_size;
    (void)timeout_ms;
    if ((address & 1U) != 0U) {
        return HAL_ERROR;
    }
    return (GaugeSmbus_Write((uint8_t)(address >> 1), (uint8_t)command, data, size) == GAUGE_SMBUS_OK) ? HAL_OK : HAL_ERROR;
}
"""


def _entry_with_parts() -> str:
    """The entry of the test firmware's adapter with the firmware run through sim_mcu and the bus bytes reset."""
    entry = ENTRY_SOURCE
    for old, new in (('#include "virtual_gauge.h"\n', '#include "virtual_gauge.h"\n#include "sim_mcu.h"\n#include "gauge_smbus.h"\n'),
                     ("    VGauge_PowerOn();\n", "    VGauge_PowerOn();\n    GaugeSmbus_Reset();\n    SimMcu_PowerOn();\n"),
                     ("    App_Poll();\n", "    (void)SimMcu_Run(App_Poll);\n")):
        assert entry.count(old) == 1, old
        entry = entry.replace(old, new)
    return entry


def _parts_draft(parts) -> dict:
    return _draft(files=[{"path": "stand_ins/stm32f4xx_hal.h", "purpose": "stand-in for the vendor header", "content": HAL_STAND_IN},
                         {"path": "sils/sils_bus.c", "purpose": "the bus calls, through gauge_smbus", "content": BUS_WITH_PARTS},
                         {"path": "sils/sils_entry.c", "purpose": "the contract entry", "content": _entry_with_parts()}],
                  platform_parts=list(parts))


def test_a_draft_names_one_ic_part_at_most_and_the_mcu_parts_with_it(tmp_path):
    fw = aa.collect_sources(_firmware(tmp_path))
    assert aa.check_draft(_parts_draft(["virtual_gauge", "gauge_smbus", "sim_mcu"]), fw) is None
    assert aa.check_draft(_parts_draft(["sim_mcu"]), fw) is None                  # the MCU side alone
    alone = aa.check_draft(_parts_draft(["gauge_smbus", "sim_mcu"]), fw)
    assert alone == 'The answer names the platform part "gauge_smbus" without "virtual_gauge": it works only with that part (rule 11).'
    both = aa.check_draft(_parts_draft(["virtual_gauge", "virtual_afe", "sim_mcu"]), fw)
    assert both.startswith('The answer names the platform parts "virtual_afe" and "virtual_gauge"; an adapter builds with one '
                           "part at most (rule 11) for the IC next to the MCU")
    assert aa.ic_part_names(_parts_draft(["virtual_gauge", "gauge_smbus", "sim_mcu"])) == ["virtual_gauge"]
    # a status register needs an IC part behind it: the MCU side is no IC
    front = _parts_draft(["sim_mcu"])
    front["mapping"]["gauge_registers"] = [{"register": "0x51", "name": "SafetyStatus", "kind": "status", "access": "read",
                                            "answered_from": "the gauge", "source": "p. 1"}]
    assert "does not build with the platform part \"virtual_gauge\"" in aa.check_draft(front, fw)
    own = _parts_draft(["virtual_gauge", "sim_mcu"])
    own["files"].append({"path": "sils/sim_mcu.c", "purpose": "an MCU of my own", "content": "int mcu_of_my_own;\n"})
    assert "is that of a file of the platform part 'sim_mcu', which the platform adds itself (rule 11)" in aa.check_draft(own, fw)
    note = aa.parts_note({"draft": {"platform_parts": [{"name": "gauge_smbus"}, {"name": "sim_mcu"}, {"name": "virtual_gauge"}]}})
    assert "gauge_smbus, sim_mcu, virtual_gauge" in note and "framed by the platform (gauge_smbus)" in note
    assert "halts the MCU where the firmware would stop in an endless loop" in note


def test_the_request_offers_the_mcu_parts_with_their_headers(tmp_path):
    prompt = aa.build_prompt(_firmware(tmp_path), None)
    rules = " ".join(aa.RULES.split())
    for name in ("sim_mcu", "gauge_smbus"):
        part = aa.PLATFORM_PARTS[name]
        assert f'Platform part "{name}" ({part["title"]}): {part["about"]}' in prompt
        header = next(f for f in part["files"] if f.endswith(".h"))
        assert (ROOT / header).read_text(encoding="utf-8").rstrip() in prompt
        assert "----- BEGIN " + Path(next(f for f in part["files"] if f.endswith(".c"))).name not in prompt
    assert ('Five more parts are for the MCU side. They may be named with one of the two above, and "sim_mcu", "sim_can" '
            'and "sim_serial" also alone') in rules
    assert '"gauge_smbus", only with "virtual_gauge"' in rules
    assert "never by a change of a firmware file" in rules


@pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
def test_a_draft_with_the_mcu_parts_builds_and_runs_the_tier_a_suite_without_a_fail(tmp_path, capsys):
    fw = _firmware(tmp_path)
    record = aa.draft_adapter(fw, tmp_path / "work", Canned([_parts_draft(["virtual_gauge", "gauge_smbus", "sim_mcu"])]),
                              consent=True)
    assert record["status"] == "draft_built", record["reason"]
    parts = {p["name"]: [f["path"] for f in p["files"]] for p in record["draft"]["platform_parts"]}
    assert parts == {"gauge_smbus": ["gauge_smbus.h", "gauge_smbus.c"], "sim_mcu": ["sim_mcu.h", "sim_mcu.c"],
                     "virtual_gauge": ["virtual_gauge.h", "virtual_gauge.c"]}
    for name, files in parts.items():
        for f in files:
            assert (tmp_path / "work" / "platform" / f).read_bytes() == (ROOT / next(
                r for r in aa.PLATFORM_PARTS[name]["files"] if r.endswith(f))).read_bytes()
    approved, built = aa.approve_build(tmp_path / "work", "a person", out_dir=tmp_path / "build")
    assert approved["status"] == "approved" and built.ok
    capsys.readouterr()
    out = tmp_path / "suite.json"
    code = main(["suite", str(SCENARIOS), "--reqset", str(REQSET), "--dut-params", str(PARAMS), "--dll", str(built.dll),
                 "--out", str(out)])
    counts = __import__("json").loads(out.read_text(encoding="utf-8"))["counts"]
    assert code == 0 and counts.get("FAIL", 0) == 0 and counts["PASS"] >= 160, counts
