"""The platform part "sim_i2c" (dut/parts/sim_i2c, 2026-12-01): the I2C controllers of the MCU byte by byte, for the
stand-ins of a vendor library whose I2C calls are the steps of a transfer (docs/ai_adapter.md, "I2C step by step").

The part is built as a DLL with gauge_smbus and the virtual gauge, and a small test file that exports what a test
calls, with MSVC and with the bundled clang (each compiler skips when it is absent), under the warnings-as-errors
flags of the platform. No firmware and no model is involved: the expectations are what the header of the part says,
and the bytes on the bus are those gauge_smbus gives for the same transfer.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from test_adapter_sim_parts import COMPILERS, _build, _free

ROOT = Path(__file__).resolve().parents[2]
I2C = ROOT / "dut" / "parts" / "sim_i2c"
SMBUS = ROOT / "dut" / "parts" / "gauge_smbus"
GAUGE = ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim"

HELPER = """\
#include <stdint.h>
#include "virtual_gauge.h"
#include "gauge_smbus.h"
#include "sim_i2c.h"

void T_GaugeOn(void)
{
    VGauge_SetSeriesCells(4U);
    VGauge_PowerOn();
    GaugeSmbus_Reset();
    GaugeSmbus_LogClear();
}

int T_GaugeStep(void)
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
    pack.max_cell_voltage_v = 3.71f;
    pack.min_cell_voltage_v = 3.69f;
    pack.current_a = -2.0f;
    pack.temperature_c = 25.0f;
    VGauge_Step(&settings, &pack, &state_in, &state_out, 100U);
    return VGauge_HasValidData();
}

/* the bytes a read phase left, taken one by one */
uint32_t T_Take(uint32_t bus, uint8_t *out, uint32_t n)
{
    uint32_t i;

    for (i = 0U; i < n; ++i) {
        out[i] = SimI2c_RxGet(bus);
    }
    return SimI2c_RxLevel(bus);
}
"""

EXPORTS = ["SimI2c_PowerOn", "SimI2c_McuReset", "SimI2c_TxPut", "SimI2c_Start", "SimI2c_RxLevel", "SimI2c_RxGet",
           "SimI2c_Status", "SimI2c_TxFlush", "SimI2c_RxFlush", "GaugeSmbus_Read", "GaugeSmbus_Pec", "GaugeSmbus_LogCount",
           "T_Take", "T_GaugeStep", "T_GaugeOn"]
U32, U8 = ctypes.c_uint32, ctypes.c_uint8
BUSY, HELD, NACK_ADDRESS, NACK_DATA = 1, 2, 4, 8
WRITE_OK, WRITE_REFUSED, READ_OK, READ_REFUSED = 2, 3, 0, 1


@pytest.fixture(scope="module", params=COMPILERS)
def i2c(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp(f"sim_i2c_{request.param}")
    (tmp / "i2c_helper.c").write_text(HELPER, encoding="ascii", newline="\n")
    lib = _build(request.param, tmp, "sim_i2c_test",
                 [I2C / "sim_i2c.c", SMBUS / "gauge_smbus.c", GAUGE / "virtual_gauge.c", tmp / "i2c_helper.c"],
                 [I2C, SMBUS, GAUGE, tmp], EXPORTS)
    u8p = ctypes.POINTER(U8)
    lib.SimI2c_TxPut.argtypes = [U32, u8p, U32, U32]
    lib.SimI2c_TxPut.restype = U32
    lib.SimI2c_Start.argtypes = [U32, U32, ctypes.c_int, U32, ctypes.c_int, ctypes.c_int]
    for fn in ("SimI2c_RxLevel", "SimI2c_Status"):
        getattr(lib, fn).argtypes = [U32]
        getattr(lib, fn).restype = U32
    lib.SimI2c_RxGet.argtypes = [U32]
    lib.SimI2c_RxGet.restype = U8
    lib.SimI2c_TxFlush.argtypes = lib.SimI2c_RxFlush.argtypes = [U32]
    lib.GaugeSmbus_Read.argtypes = [U8, U8, u8p, U32]
    lib.GaugeSmbus_Pec.argtypes = [U8, u8p, U32]
    lib.GaugeSmbus_Pec.restype = U8
    lib.GaugeSmbus_LogCount.argtypes = [U8, U32]
    lib.GaugeSmbus_LogCount.restype = U32
    lib.T_Take.argtypes = [U32, u8p, U32]
    lib.T_Take.restype = U32
    yield lib
    _free(lib)


def _fresh(lib) -> None:
    lib.SimI2c_PowerOn()
    lib.T_GaugeOn()
    assert lib.T_GaugeStep() == 1


def _put(lib, data: bytes, depth: int = 8, bus: int = 0) -> int:
    buf = (U8 * max(1, len(data)))(*data)
    return lib.SimI2c_TxPut(bus, buf, len(data), depth)


def _take(lib, n: int, bus: int = 0) -> tuple:
    buf = (U8 * max(1, n))()
    left = lib.T_Take(bus, buf, n)
    return bytes(buf)[:n], left


def _reference(lib, command: int, size: int) -> bytes:
    buf = (U8 * size)()
    assert lib.GaugeSmbus_Read(0x0B, command, buf, size) == 0
    return bytes(buf)


def _pec(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


# --------------------------------------------------------------------------------------------- phases
def test_a_command_without_stop_is_kept_for_the_read_after_a_repeated_start(i2c):
    _fresh(i2c)
    reference = _reference(i2c, 0x09, 3)                     # Voltage: low byte, high byte, PEC
    assert _put(i2c, b"\x09") == 1
    assert i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0) == 0         # START, the command, no STOP
    assert i2c.SimI2c_Status(0) == HELD                       # the bus is held, the phase is done
    assert i2c.SimI2c_Start(0, 0x0B, 1, 3, 1, 1) == 0         # repeated START, 3 bytes, STOP
    assert i2c.SimI2c_Status(0) == 0 and i2c.SimI2c_RxLevel(0) == 3
    data, left = _take(i2c, 3)
    assert data == reference and left == 0
    assert _pec(bytes([0x16, 0x09, 0x17]) + data[:2]) == data[2]
    assert i2c.SimI2c_RxGet(0) == 0                            # nothing waits: 0
    # the command is used once: a second read without it is not acknowledged
    assert i2c.SimI2c_Start(0, 0x0B, 1, 3, 1, 1) == 0
    assert i2c.SimI2c_Status(0) == NACK_DATA and i2c.SimI2c_RxLevel(0) == 0


def test_a_block_longer_than_the_fifo_is_read_whole_through_block_access(i2c):
    _fresh(i2c)
    select = bytes([0x44, 2, 0x71, 0x00])
    select += bytes([_pec(bytes([0x16]) + select)])
    assert _put(i2c, select) == 5
    assert i2c.SimI2c_Start(0, 0x0B, 0, 5, 1, 1) == 0
    assert i2c.SimI2c_Status(0) == 0
    reference = _reference(i2c, 0x44, 36)                     # count, subcommand, 32 bytes of DAStatus1, PEC
    assert _put(i2c, b"\x44") == 1
    i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
    i2c.SimI2c_Start(0, 0x0B, 1, 36, 1, 1)
    assert i2c.SimI2c_RxLevel(0) == 36                        # the stand-in of an 8-byte FIFO clamps what it shows
    data, left = _take(i2c, 36)
    assert data == reference and left == 0 and data[0] == 34 and data[1:3] == b"\x71\x00"
    assert _pec(bytes([0x16, 0x44, 0x17]) + data[:35]) == data[35]


def test_a_write_longer_than_the_fifo_waits_busy_for_its_bytes(i2c):
    _fresh(i2c)
    frame = bytearray(12)                                     # ManufacturerAccess 0x0000 with its PEC, then 8 more bytes
    frame[3] = _pec(bytes([0x16, 0x00, 0x00, 0x00]))
    frame[4:] = b"\xAA" * 8
    before = i2c.GaugeSmbus_LogCount(0x00, WRITE_OK)
    assert _put(i2c, bytes(frame)) == 8                       # the FIFO takes 8
    assert _put(i2c, bytes(frame[8:])) == 0                   # and no more before the transfer starts
    i2c.SimI2c_Start(0, 0x0B, 0, 12, 1, 1)
    assert i2c.SimI2c_Status(0) == BUSY | HELD                # the phase waits for 4 bytes
    assert _put(i2c, bytes(frame[8:]) + b"\x55\x55", depth=8) == 4   # it takes what it lacks, no more
    assert i2c.SimI2c_Status(0) == 0
    assert i2c.GaugeSmbus_LogCount(0x00, WRITE_OK) == before + 1
    # a phase that waits takes at most a FIFO's depth per call
    _put(i2c, bytes(frame[:4]))
    i2c.SimI2c_Start(0, 0x0B, 0, 12, 1, 1)
    assert _put(i2c, bytes(frame[4:]), depth=4) == 4 and i2c.SimI2c_Status(0) == BUSY | HELD
    assert _put(i2c, bytes(frame[8:]), depth=4) == 4 and i2c.SimI2c_Status(0) == 0
    assert i2c.GaugeSmbus_LogCount(0x00, WRITE_OK) == before + 2


def test_a_word_with_a_pec_that_does_not_match_is_refused_and_the_bus_released(i2c):
    _fresh(i2c)
    before = i2c.GaugeSmbus_LogCount(0x00, WRITE_REFUSED)
    _put(i2c, bytes([0x00, 0x00, 0x00, 0x99]))
    i2c.SimI2c_Start(0, 0x0B, 0, 4, 1, 1)
    assert i2c.SimI2c_Status(0) == NACK_DATA                  # not acknowledged by the gauge; STOP: the bus is free
    assert i2c.GaugeSmbus_LogCount(0x00, WRITE_REFUSED) == before + 1
    i2c.SimI2c_Start(0, 0x0B, 0, 0, 1, 1)                      # the address alone: acknowledged
    assert i2c.SimI2c_Status(0) == 0


def test_another_address_and_a_read_without_a_command_are_not_acknowledged(i2c):
    _fresh(i2c)
    assert _put(i2c, b"\x09") == 1
    i2c.SimI2c_Start(0, 0x0C, 0, 1, 1, 0)                      # no device at 0x0C; no STOP: the bus stays held
    assert i2c.SimI2c_Status(0) == NACK_ADDRESS | HELD
    assert _put(i2c, b"\x00" * 8) == 7                         # the byte of the refused phase stays in the FIFO
    i2c.SimI2c_TxFlush(0)
    i2c.SimI2c_Start(0, 0x0B, 1, 2, 1, 1)                      # a read with no command kept
    assert i2c.SimI2c_Status(0) == NACK_DATA and i2c.SimI2c_RxLevel(0) == 0
    _put(i2c, b"\x09")
    i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
    i2c.SimI2c_Start(0, 0x0C, 1, 2, 1, 1)                      # the command was kept at 0x0B, not at 0x0C
    assert i2c.SimI2c_Status(0) == NACK_ADDRESS
    i2c.SimI2c_Start(0, 0x0B, 0, 2, 0, 1)                      # a phase that goes on without START: not modelled
    assert i2c.SimI2c_Status(0) == NACK_DATA
    _put(i2c, b"\x09")
    i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
    i2c.SimI2c_Start(0, 0x0B, 1, 65, 1, 1)                     # longer than the part keeps
    assert i2c.SimI2c_Status(0) == NACK_DATA and i2c.SimI2c_RxLevel(0) == 0


def test_a_stop_alone_drops_a_kept_command_and_a_waiting_write(i2c):
    _fresh(i2c)
    _put(i2c, b"\x09")
    i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
    i2c.SimI2c_Start(0, 0x00, 0, 0, 0, 1)                      # no START, no byte, STOP
    assert i2c.SimI2c_Status(0) == 0
    i2c.SimI2c_Start(0, 0x0B, 1, 3, 1, 1)                      # the command is gone
    assert i2c.SimI2c_Status(0) == NACK_DATA
    before = i2c.GaugeSmbus_LogCount(0x00, WRITE_OK) + i2c.GaugeSmbus_LogCount(0x00, WRITE_REFUSED)
    _put(i2c, b"\x00\x00")
    i2c.SimI2c_Start(0, 0x0B, 0, 3, 1, 1)
    assert i2c.SimI2c_Status(0) == BUSY | HELD
    i2c.SimI2c_Start(0, 0x00, 0, 0, 0, 1)
    assert i2c.SimI2c_Status(0) == 0
    assert _put(i2c, b"\x00") == 1                             # the byte goes to the FIFO, not to the dropped phase
    assert i2c.GaugeSmbus_LogCount(0x00, WRITE_OK) + i2c.GaugeSmbus_LogCount(0x00, WRITE_REFUSED) == before
    i2c.SimI2c_Start(0, 0x00, 0, 0, 0, 0)                      # neither START nor STOP: nothing
    assert i2c.SimI2c_Status(0) == 0
    _put(i2c, b"\x09")                                         # a new START drops a write that waits
    i2c.SimI2c_TxFlush(0)
    _put(i2c, b"\x00")
    i2c.SimI2c_Start(0, 0x0B, 0, 3, 1, 1)
    i2c.SimI2c_Start(0, 0x0B, 0, 0, 1, 1)
    assert i2c.SimI2c_Status(0) == 0


# --------------------------------------------------------------------------------------------- the rest
def test_the_fifo_takes_at_most_its_depth_and_flushes_and_resets_empty_it(i2c):
    _fresh(i2c)
    assert _put(i2c, b"\x01\x02\x03\x04\x05", depth=4) == 4
    assert _put(i2c, b"\x06", depth=4) == 0
    assert _put(i2c, b"\x06", depth=0) == 0
    i2c.SimI2c_TxFlush(0)
    assert _put(i2c, bytes(40), depth=99) == 32                # at most SIM_I2C_FIFO_BYTES_MAX
    i2c.SimI2c_TxFlush(0)
    _put(i2c, b"\x09")
    i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
    i2c.SimI2c_Start(0, 0x0B, 1, 3, 1, 1)
    assert i2c.SimI2c_RxLevel(0) == 3
    i2c.SimI2c_RxFlush(0)
    assert i2c.SimI2c_RxLevel(0) == 0
    # the buses are apart
    _put(i2c, b"\x09", bus=1)
    i2c.SimI2c_Start(1, 0x0B, 0, 1, 1, 0)
    assert i2c.SimI2c_Status(1) == HELD and i2c.SimI2c_Status(0) == 0
    # an MCU reset brings every bus back
    _put(i2c, b"\x01\x02")
    i2c.SimI2c_McuReset()
    assert i2c.SimI2c_Status(1) == 0 and i2c.SimI2c_RxLevel(0) == 0
    assert _put(i2c, bytes(8)) == 8                            # the FIFO was emptied
    i2c.SimI2c_Start(1, 0x0B, 1, 2, 1, 1)                      # and no command was kept
    assert i2c.SimI2c_Status(1) == NACK_DATA
    # a bus that does not exist
    assert i2c.SimI2c_Start(4, 0x0B, 0, 1, 1, 1) == -1
    assert _put(i2c, b"\x01", bus=4) == 0 and i2c.SimI2c_Status(4) == 0 and i2c.SimI2c_RxLevel(4) == 0
    assert i2c.SimI2c_RxGet(4) == 0


def test_received_bytes_wait_behind_those_not_taken(i2c):
    _fresh(i2c)
    first = _reference(i2c, 0x09, 3)
    second = _reference(i2c, 0x0A, 3)                          # Current
    for command in (0x09, 0x0A):
        _put(i2c, bytes([command]))
        i2c.SimI2c_Start(0, 0x0B, 0, 1, 1, 0)
        i2c.SimI2c_Start(0, 0x0B, 1, 3, 1, 1)
    assert i2c.SimI2c_RxLevel(0) == 6
    data, left = _take(i2c, 6)
    assert data == first + second and left == 0
