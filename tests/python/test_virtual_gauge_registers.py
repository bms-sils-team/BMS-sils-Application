"""The virtual gauge alone (dut/examples/gauge_host_smbus/sim/virtual_gauge.h/.c): the registers, flags and modes that
host firmware of this gauge family uses besides the three words and three blocks of the example host.

The gauge is a model of the gauge IC (TI BQ41Z50, technical reference manual SLUUCP8A), not firmware under test. The
platform compiles it into the example and hands it to drafted adapters of other host firmware, so what it answers is
tested here on its own: the two gauge files are built with a small wrapper (tests/unit/virtual_gauge_probe.c) into a
DLL per set of build constants, and the test steps the gauge and talks to it as a host and a board model would.
Expectations, every number worked out by hand from the description in virtual_gauge.h:

* the words Voltage, AverageCurrent, RemainingCapacity and FullChargeCapacity, and the blocks DAStatus1, DAStatus2,
  PFStatus and GaugingStatus, for a gauge of one to four cells in series (VGauge_SetSeriesCells, which stays over a
  power-on; before its first call the build constant VGAUGE_SERIES_CELLS holds);
* AverageCurrent is the mean of the Current register over the ticks of the last second;
* the PACK voltage of DAStatus1 is the stack while the DSG FET is on, and while the CHG FET lets a charger above the
  cells in; otherwise it is the bus voltage a board model set;
* permanent failure: SUV and SOV with their delays in a build that enables them and never in the default build, the
  manual key (in time, too late, in the wrong order), an injected failure, and the mode itself, which only a
  power-on ends;
* the flags of GaugingStatus: [FD] and [TD] by the state of charge, [FC] and [TC] by a valid charge termination with
  its two 40-s periods, by cell voltages in a build that enables those conditions, and the CHG FET that goes off with
  [TC] while FET Options [CHGFET] is set;
* shutdown by command: [SDM], the two times, a charger that keeps the gauge awake, a second command, the sealed
  gauge, the silent gauge in SHUTDOWN and the wake-up by the bus voltage with a full reset;
* what the gauge answered before it got these registers is unchanged: on long random sequences of pack values and
  of the commands it had, the three words, the three blocks (of DAStatus1 the two cell voltages it carried), the FET
  pins and the protection state are byte for byte those of the gauge files as they were (taken from the history of
  the repository, with the open-circuit voltages of today's table: the table is data of the cell the platform ships,
  which was stage S5 at that commit and is S7 since 2026-11-30, and it is no part of what the gauge got with its
  registers). A charge termination is the one thing that pack values alone change, and only the CHG FET.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64).
"""

from __future__ import annotations

import ctypes as C
import json
import re
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np
import pytest

from bms_core import dut_build as db

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "dut" / "examples" / "gauge_host_smbus" / "sim"
PROBE = ROOT / "tests" / "unit" / "virtual_gauge_probe.c"
#: the last commit of the two gauge files before they got these registers: their content at that commit is "the gauge
#: as it was" (a name like HEAD would point at the new files as soon as they are committed)
FIRST_GAUGE_COMMIT = "1e28935718839fd4d74be709b48a17b8a07db831"
HAVE_MSVC = db.find_vcvars()[0] is not None

#: the builds of the gauge: name -> the build constants it sets
BUILDS = {
    "default": (),
    "four_cells": ("/DVGAUGE_SERIES_CELLS=4",),
    "pf_checks": ("/DVGAUGE_PF_ENABLE=1",),
    "sealed": ("/DVGAUGE_SEALED=1",),
    "chgfet_clear": ("/DVGAUGE_FET_OPTIONS_CHGFET=0",),
    # SOC Flag Config A = 0x003D: [TD] set by voltage and by RSOC, cleared by RSOC; [TC] set and cleared by voltage.
    # SOC Flag Config B = 0x00B3: [FD] set and cleared by voltage; [FC] set by voltage, cleared by voltage and by RSOC.
    "voltage_flags": ("/DVGAUGE_SOC_FLAG_CONFIG_A=0x003D", "/DVGAUGE_SOC_FLAG_CONFIG_B=0x00B3"),
}
CELLS_AT_START = {name: (4 if name == "four_cells" else 3) for name in BUILDS}

# commands, words and bits of the manual (the test carries its own numbers, so that a wrong one in the model shows)
TEMPERATURE, VOLTAGE, CURRENT, AVERAGE_CURRENT, RSOC, REMAINING_CAPACITY, FULL_CHARGE_CAPACITY = 0x08, 0x09, 0x0A, 0x0B, 0x0D, 0x0F, 0x10
SAFETY_STATUS, PF_STATUS, OPERATION_STATUS, GAUGING_STATUS, DA_STATUS_1, DA_STATUS_2 = 0x51, 0x53, 0x54, 0x56, 0x71, 0x72
MAC_SHUTDOWN, MAC_MFC_ENABLE, MAC_MFC_FETS_OFF, MAC_EMSHUT_EXIT = 0x0010, 0x270C, 0x043D, 0x23A7
PF_KEY_1, PF_KEY_2 = 0x2857, 0x2A98
OP_DSG, OP_CHG, OP_EMSHUT, OP_SDV, OP_PF, OP_XDSG, OP_XCHG, OP_SDM = 1 << 1, 1 << 2, 1 << 6, 1 << 10, 1 << 12, 1 << 13, 1 << 14, 1 << 16
PF_SUV, PF_SOV, PF_FORCE = 1 << 0, 1 << 1, 1 << 25
FD, FC, TD, TC, DSG = 1 << 0, 1 << 1, 1 << 2, 1 << 3, 1 << 6
SAFETY_CUV = 1 << 0
FETS_ON = OP_CHG | OP_DSG
BAT_VOLTAGE, PACK_VOLTAGE = 4, 5                # the fifth and the sixth value of DAStatus1

#: the DUT configuration of the M50T requirement set: COV, CUV, OCC, OCD, OT, UT, each with trip and recovery
_PARAMS = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
M50T = (tuple(_PARAMS["thresholds"]), tuple(_PARAMS["delays"]))
#: protections that none of the values of these tests reaches, so that only the logic under test acts
WIDE = ((6.0, 5.9, 0.2, 0.3, 100.0, 90.0, -100.0, -90.0, 150.0, 140.0, -90.0, -80.0), (1,) * 12)
NAN = float("nan")
#: 19.44 A for 36 s is 1 % of the design capacity of 19440 mAh
ONE_PERCENT_A, ONE_PERCENT_MS = 19.44, 36000


class Gauge:
    """One build of the gauge behind the wrapper: what a host does (words, blocks, ManufacturerAccess), what a board
    model does (pins, the bus voltage, the cell count, an injected failure) and what the caller of the gauge keeps
    (the protection settings and the protection state, carried from tick to tick)."""

    def __init__(self, dll: Path, cells_at_start: int, first: bool = False):
        self.lib = C.CDLL(str(dll))
        self.cells_at_start, self.first, self.cells_were_set = cells_at_start, first, False
        lib = self.lib
        lib.vgp_set_settings.argtypes = [C.POINTER(C.c_float), C.POINTER(C.c_uint32)]
        lib.vgp_set_state.argtypes = [C.POINTER(C.c_uint32), C.POINTER(C.c_int32)]
        lib.vgp_get_state.argtypes = [C.POINTER(C.c_uint32), C.POINTER(C.c_int32)]
        lib.vgp_step.argtypes = [C.c_float, C.c_float, C.c_float, C.c_float, C.c_uint32, C.c_uint32]
        lib.vgp_read_word.argtypes = [C.c_uint8, C.POINTER(C.c_uint16)]
        lib.vgp_write_word.argtypes = [C.c_uint8, C.c_uint16]
        lib.vgp_read_block.argtypes = [C.c_uint8, C.POINTER(C.c_uint8), C.c_uint8, C.POINTER(C.c_uint8)]
        lib.vgp_record_bytes.argtypes = [C.c_uint32, C.c_uint32]
        lib.vgp_record_bytes.restype = C.c_uint32
        lib.vgp_record.argtypes = [C.POINTER(C.c_float), C.POINTER(C.c_uint16), C.c_uint32, C.c_uint32,
                                   C.POINTER(C.c_uint8), C.c_uint32, C.POINTER(C.c_uint8), C.c_uint32, C.POINTER(C.c_uint8)]
        for name in ("vgp_set_settings", "vgp_set_state", "vgp_get_state", "vgp_step", "vgp_record", "vgp_power_on"):
            getattr(lib, name).restype = None
        if not first:
            lib.vgp_set_series_cells.argtypes, lib.vgp_set_series_cells.restype = [C.c_uint32], None
            lib.vgp_set_bus_voltage.argtypes, lib.vgp_set_bus_voltage.restype = [C.c_float], None
            lib.vgp_inject_permanent_fail.argtypes, lib.vgp_inject_permanent_fail.restype = [C.c_uint32], None
            lib.vgp_operation_status.restype = C.c_uint32

    # -- the caller of the gauge
    def fresh(self, settings=WIDE) -> "Gauge":
        """A new run: power-on, the given protection settings, an empty protection state, and the cell count of the
        build if a test changed it."""
        self.lib.vgp_power_on()
        self.settings(settings)
        self.set_state([0] * 6, [0] * 6)
        if self.cells_were_set:
            self.set_series_cells(self.cells_at_start)
        return self

    def power_on(self) -> None:
        self.lib.vgp_power_on()

    def settings(self, settings) -> None:
        thresholds, delays = settings
        self.lib.vgp_set_settings((C.c_float * 12)(*thresholds), (C.c_uint32 * 12)(*delays))

    def set_state(self, count, tripped) -> None:
        self.lib.vgp_set_state((C.c_uint32 * 6)(*count), (C.c_int32 * 6)(*tripped))

    def state(self) -> tuple:
        """(delay counters, trip states) of the six protections as the gauge handed them out last."""
        count, tripped = (C.c_uint32 * 6)(), (C.c_int32 * 6)()
        self.lib.vgp_get_state(count, tripped)
        return list(count), list(tripped)

    def step(self, vmax: float, vmin: float, current: float = 0.0, temperature: float = 25.0, *, ticks: int = 1,
             period_ms: int = 100) -> None:
        self.lib.vgp_step(vmax, vmin, current, temperature, period_ms, ticks)

    # -- the host
    def word(self, command: int) -> Optional[int]:
        value = C.c_uint16(0xDEAD)
        return value.value if self.lib.vgp_read_word(command, C.byref(value)) == 0 else None

    def signed(self, command: int) -> Optional[int]:
        value = self.word(command)
        return None if value is None else value - 65536 if value >= 32768 else value

    def block(self, command: int, capacity: int = 32) -> Optional[bytes]:
        data, length = (C.c_uint8 * 64)(), C.c_uint8(0)
        if self.lib.vgp_read_block(command, data, capacity, C.byref(length)) != 0:
            return None
        return bytes(data[:length.value])

    def values(self, command: int) -> list:
        """A block as its values of two bytes, low byte first."""
        raw = self.block(command)
        assert raw is not None and len(raw) % 2 == 0, raw
        return [int.from_bytes(raw[k:k + 2], "little") for k in range(0, len(raw), 2)]

    def status(self, command: int) -> int:
        """A status block of four bytes as one number."""
        raw = self.block(command)
        assert raw is not None and len(raw) == 4, raw
        return int.from_bytes(raw, "little")

    def write(self, word: int) -> bool:
        """One word to ManufacturerAccess; True when the gauge acknowledged it."""
        return self.lib.vgp_write_word(0x00, word) == 0

    def emergency_fet_shutdown(self) -> None:
        assert self.write(MAC_MFC_ENABLE) and self.write(MAC_MFC_FETS_OFF)

    # -- the board
    def fets(self) -> tuple:
        """(charge FET pin, discharge FET pin)."""
        return self.lib.vgp_charge_fet_on(), self.lib.vgp_discharge_fet_on()

    def has_valid_data(self) -> int:
        return self.lib.vgp_has_valid_data()

    def set_series_cells(self, cells: int) -> None:
        self.cells_were_set = True
        self.lib.vgp_set_series_cells(cells)

    def set_bus_voltage(self, volts: float) -> None:
        self.lib.vgp_set_bus_voltage(volts)

    def inject_permanent_fail(self, bits: int) -> None:
        self.lib.vgp_inject_permanent_fail(bits)

    def operation_status(self) -> int:
        return self.lib.vgp_operation_status()

    def is_shut_down(self) -> int:
        return self.lib.vgp_is_shut_down()

    # -- a sequence of ticks
    def record(self, rows: np.ndarray, words, blocks, writes: Optional[np.ndarray] = None, period_ms: int = 100) -> dict:
        """Runs one tick per row (highest cell voltage, lowest cell voltage, current, temperature), then writes the up
        to two ManufacturerAccess words of ``writes`` for that tick (0: none) and notes what a host could read:
        {"word": {command: (acknowledged, value)}, "block": {command: (acknowledged, length, bytes (n, 32))},
        "charge", "discharge", "valid", "tripped" (n, 6), "count" (n, 6)}, every entry with one row per tick."""
        rows = np.ascontiguousarray(rows, dtype=np.float32)
        n = len(rows)
        size = self.lib.vgp_record_bytes(len(words), len(blocks))
        out = np.zeros((n, size), dtype=np.uint8)
        w = None if writes is None else np.ascontiguousarray(writes, dtype=np.uint16)
        self.lib.vgp_record(rows.ctypes.data_as(C.POINTER(C.c_float)),
                            None if w is None else w.ctypes.data_as(C.POINTER(C.c_uint16)), n, period_ms,
                            (C.c_uint8 * len(words))(*words), len(words), (C.c_uint8 * len(blocks))(*blocks), len(blocks),
                            out.ctypes.data_as(C.POINTER(C.c_uint8)))
        rec, at = {"word": {}, "block": {}}, 0
        for command in words:
            rec["word"][command] = (out[:, at], out[:, at + 1].astype(np.int64) | (out[:, at + 2].astype(np.int64) << 8))
            at += 3
        for command in blocks:
            rec["block"][command] = (out[:, at], out[:, at + 1], out[:, at + 2:at + 34])
            at += 34
        rec["charge"], rec["discharge"], rec["valid"] = out[:, at], out[:, at + 1], out[:, at + 2]
        rec["tripped"] = out[:, at + 3:at + 9]
        rec["count"] = out[:, at + 9:at + 33].copy().view("<u4")
        assert at + 33 == size
        return rec


def _build(name: str, out: Path, sources, include, flags):
    r = db.build_dut(sources, [include], out, name=name, entry="vgp_step", interface_header=None, def_file=None,
                     flags=[*db.DEFAULT_OPT_FLAGS, *flags])
    assert r.ok, (name, r.reason, r.log_tail)
    return r


@pytest.fixture(scope="module")
def builds(tmp_path_factory):
    """``builds(name)`` gives the build result of BUILDS[name]; a gauge is built when it is first asked for."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root, done = tmp_path_factory.mktemp("virtual_gauge"), {}

    def get(name: str):
        if name not in done:
            done[name] = _build(f"vgauge_{name}", root / name, [SIM / "virtual_gauge.c", PROBE], SIM, BUILDS[name])
        return done[name]

    return get


@pytest.fixture(scope="module")
def gauge(builds):
    """``gauge(name, settings)`` gives the gauge of BUILDS[name] in a new run (power-on, empty protection state)."""
    loaded = {}

    def get(name: str = "default", settings=WIDE) -> Gauge:
        if name not in loaded:
            loaded[name] = Gauge(builds(name).dll, CELLS_AT_START[name])
        return loaded[name].fresh(settings)

    return get


_OCV_MV = r"static const uint16_t OCV_MV\[OCV_POINTS\] = \{([^}]*)\};"
_OCV_SOC = r"static const uint16_t OCV_SOC_PERMILLE\[OCV_POINTS\] = \{([^}]*)\};"


def _with_the_voltages_of_todays_table(earlier: bytes) -> bytes:
    """The earlier gauge file with the 25 open-circuit voltages of today's file in its table, and nothing else of today.

    The table is data: the open-circuit voltages of the cell model the platform ships, which was stage S5 at
    FIRST_GAUGE_COMMIT and is S7 since 2026-11-30 (that the table is the shipped cell's is the test
    test_the_data_flash_of_the_virtual_gauge_is_the_shipped_cell of tests/python/test_dut_gauge_host_smbus.py). With the
    table of its commit the earlier gauge would answer the state of charge of another cell for the same cell voltage, and
    the comparison of the words would show the cell and not the code. The code that reads the table, the SOC points of
    the table and every other line are those of the commit."""
    old, new = earlier.decode("utf-8"), (SIM / "virtual_gauge.c").read_text(encoding="utf-8")
    (at,), (today,) = list(re.finditer(_OCV_MV, old)), list(re.finditer(_OCV_MV, new))        # one table in each file
    assert re.search(_OCV_SOC, old).group(1).split() == re.search(_OCV_SOC, new).group(1).split()     # the same SOC points
    assert len(re.findall(r"\d+U", at.group(1))) == len(re.findall(r"\d+U", today.group(1))) == 25
    return (old[:at.start(1)] + today.group(1) + old[at.end(1):]).encode("utf-8")


@pytest.fixture(scope="module")
def first_gauge(tmp_path_factory) -> Gauge:
    """The gauge as it was before it got these registers: its two files at FIRST_GAUGE_COMMIT, built with the wrapper.
    One thing of the .c file is today's: the open-circuit voltages of its table (_with_the_voltages_of_todays_table)."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root = tmp_path_factory.mktemp("virtual_gauge_first")
    for name in ("virtual_gauge.h", "virtual_gauge.c"):
        rel = f"dut/examples/gauge_host_smbus/sim/{name}"
        try:
            p = subprocess.run(["git", "-C", str(ROOT), "show", f"{FIRST_GAUGE_COMMIT}:{rel}"], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            pytest.skip(f"git could not be run to read the earlier gauge files ({e})")
        if p.returncode != 0:
            pytest.skip(f"the earlier gauge files are not in the history of this clone (commit {FIRST_GAUGE_COMMIT[:7]})")
        (root / name).write_bytes(_with_the_voltages_of_todays_table(p.stdout) if name == "virtual_gauge.c" else p.stdout)
    r = _build("vgauge_first", root / "out", [root / "virtual_gauge.c", PROBE], root, ("/DVGAUGE_PROBE_FIRST_GAUGE=1",))
    return Gauge(r.dll, 3, first=True)


def _cw(mv: int, ma: int) -> int:
    """A power register: mV times mA in cW (10 mW), rounded to the nearest count with a half away from zero, limited
    to the 16 bits of the register."""
    count = (abs(mv * ma) + 5000) // 10000
    return max(-32768, min(32767, count if mv * ma >= 0 else -count))


def _u16(value: int) -> int:
    return value & 0xFFFF


# ----------------------------------------------------------------------------- the builds and the header
def test_the_gauge_builds_alone_and_keeps_its_state_in_one_variable(builds):
    """The build record of the example lists the variables that keep state, and its test pins their number: everything
    the gauge got (the cell count, the bus voltage, flags, counters) lives in its one state variable."""
    for name in BUILDS:
        r = builds(name)
        assert r.status == "ok" and "/W4 /WX /TC" in r.record["flags"], (name, r.reason)
        for flag in BUILDS[name]:
            assert flag in r.record["flags"], (name, flag)
    state = builds("default").record["internal_state"]
    assert state["analysed"] is True
    assert sorted((o["source"], o["name"]) for o in state["objects"]) == [
        ("virtual_gauge.c", "s_gauge"), ("virtual_gauge_probe.c", "s_settings"), ("virtual_gauge_probe.c", "s_state")]


def test_every_data_flash_constant_of_the_header_has_a_default_that_a_build_can_replace():
    """Each constant of the data flash block is wrapped in #ifndef, so /DNAME=value sets it. The defaults are those of
    the manual, except the design capacity and the shutdown voltage, which are those of the example's pack."""
    text = db.strip_c_comments((SIM / "virtual_gauge.h").read_text(encoding="utf-8"))
    block = text[text.index("#ifndef VGAUGE_DESIGN_CAPACITY_MAH"):text.index("typedef struct")]
    wrapped = dict(re.findall(r"#ifndef (VGAUGE_\w+)\n#define \1 +(\S+)\n#endif", block))
    assert wrapped == {
        "VGAUGE_DESIGN_CAPACITY_MAH": "19440L", "VGAUGE_SHUTDOWN_VOLTAGE_MV": "2700U",
        "VGAUGE_SERIES_CELLS": "3U", "VGAUGE_SEALED": "0", "VGAUGE_PF_ENABLE": "0",
        "VGAUGE_SUV_THRESHOLD_MV": "2200U", "VGAUGE_SUV_DELAY_S": "5U",
        "VGAUGE_SOV_THRESHOLD_MV": "4500U", "VGAUGE_SOV_DELAY_S": "5U",
        "VGAUGE_MANUAL_PF_KEY_1": "0x2857U", "VGAUGE_MANUAL_PF_KEY_2": "0x2A98U",
        "VGAUGE_SOC_FLAG_CONFIG_A": "0x0C8CU", "VGAUGE_SOC_FLAG_CONFIG_B": "0x008CU",
        "VGAUGE_FD_SET_VOLTAGE_MV": "3000U", "VGAUGE_FD_CLEAR_VOLTAGE_MV": "3100U",
        "VGAUGE_FD_SET_RSOC_PCT": "0U", "VGAUGE_FD_CLEAR_RSOC_PCT": "5U",
        "VGAUGE_FC_SET_VOLTAGE_MV": "4200U", "VGAUGE_FC_CLEAR_VOLTAGE_MV": "4100U",
        "VGAUGE_FC_SET_RSOC_PCT": "100U", "VGAUGE_FC_CLEAR_RSOC_PCT": "95U",
        "VGAUGE_TD_SET_VOLTAGE_MV": "3200U", "VGAUGE_TD_CLEAR_VOLTAGE_MV": "3300U",
        "VGAUGE_TD_SET_RSOC_PCT": "6U", "VGAUGE_TD_CLEAR_RSOC_PCT": "8U",
        "VGAUGE_TC_SET_VOLTAGE_MV": "4200U", "VGAUGE_TC_CLEAR_VOLTAGE_MV": "4100U",
        "VGAUGE_TC_SET_RSOC_PCT": "100U", "VGAUGE_TC_CLEAR_RSOC_PCT": "95U",
        "VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA": "250", "VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV": "75U",
        "VGAUGE_CHARGE_TERM_CHARGING_VOLTAGE_MV": "4200U", "VGAUGE_FET_OPTIONS_CHGFET": "1",
        "VGAUGE_SHIP_FET_OFF_TIME_S": "10U", "VGAUGE_SHIP_DELAY_S": "20U",
        "VGAUGE_CHARGER_PRESENT_THRESHOLD_MV": "3000U"}
    assert len(re.findall(r"#define VGAUGE_\w+", block)) == len(wrapped)        # no constant of the block without #ifndef


# ----------------------------------------------------------------------------- words and blocks
def _half_a_second_at_rest_and_half_a_second_at_2_5_a(g: Gauge) -> None:
    """4.101 V and 3.722 V on the highest and the lowest cell, 25 degC: five ticks without current, five with -2.5 A.
    3722 mV at rest is 51.354 % in the table of the cell (13 mV above its point of 50 %, 3709 mV, of the 48 mV up to the
    point of 55 %); the mean of 4101 and 3722 is 3911.5, rounded 3912."""
    g.step(4.101, 3.722, 0.0, ticks=5)
    g.step(4.101, 3.722, -2.5, ticks=5)


def test_the_words_of_a_gauge_of_three_cells(gauge):
    g = gauge()
    _half_a_second_at_rest_and_half_a_second_at_2_5_a(g)
    assert g.word(TEMPERATURE) == 2982                              # 298.2 K
    assert g.word(VOLTAGE) == 4101 + 3722 + 3912 == 11735           # the sum of the three cells
    assert g.signed(CURRENT) == -2500
    assert g.signed(AVERAGE_CURRENT) == -1250                       # ten ticks in the last second, five of them at -2500 mA
    # -2500 mA for 0.5 s are 0.347 mAh of 19440 mAh, 18 ppm: 51.352 % of the design capacity
    assert g.word(RSOC) == 51
    assert g.word(REMAINING_CAPACITY) == 9983                       # 0.51352 x 19440 = 9982.9 mAh
    assert g.word(FULL_CHARGE_CAPACITY) == 19440
    for command in (0x00, 0x01, 0x0C, 0x0E, 0x11, 0x16, 0x53, 0x71):   # MaxError, AbsoluteStateOfCharge ...: not in the model
        assert g.word(command) is None, hex(command)


def test_da_status_1_of_a_gauge_of_three_cells(gauge):
    g = gauge()
    _half_a_second_at_rest_and_half_a_second_at_2_5_a(g)
    raw = g.block(DA_STATUS_1)
    assert len(raw) == 32
    assert g.values(DA_STATUS_1) == [
        4101, 3722, 3912, 0,                                        # cell voltages: highest, lowest, their mean, no cell 4
        11735,                                                      # BAT voltage: the sum
        11735,                                                      # PACK voltage: the same while the DSG FET is on
        _u16(-2500), _u16(-2500), _u16(-2500), 0,                   # cell currents: the pack current
        _u16(-1025), _u16(-931), _u16(-978), 0,                     # cell powers: -10.2525 W, -9.305 W, -9.78 W in cW
        _u16(-2934),                                                # power: 11.735 V x -2.5 A = -29.3375 W
        _u16(-1467)]                                                # average power: 11.735 V x -1.25 A = -14.66875 W
    assert raw[:4] == bytes([0x05, 0x10, 0x8A, 0x0E])               # 4101 and 3722, low byte first
    assert (_cw(4101, -2500), _cw(3722, -2500), _cw(3912, -2500), _cw(11735, -2500), _cw(11735, -1250)) == (-1025, -931, -978, -2934, -1467)
    assert g.block(DA_STATUS_1, capacity=4) == raw[:4] and g.block(DA_STATUS_1, capacity=13) == raw[:13]


def test_da_status_2_carries_the_temperature_eight_times_and_the_cell_voltages(gauge):
    g = gauge()
    _half_a_second_at_rest_and_half_a_second_at_2_5_a(g)
    assert len(g.block(DA_STATUS_2)) == 26                          # the 13 values the manual lists
    assert g.values(DA_STATUS_2) == [2982] * 8 + [0] + [4101, 3722, 3912, 0]
    g.step(4.101, 3.722, 0.0, -20.04)
    assert g.values(DA_STATUS_2)[:9] == [2531] * 8 + [0]            # 253.1 K; the user temperature stays 0
    assert g.block(DA_STATUS_2, capacity=6) == bytes([0xE3, 0x09] * 3)      # 2531 three times, low byte first


def test_the_number_of_cells_in_series_shapes_the_voltage_and_both_data_blocks(gauge):
    """The cell registers are derived when they are read, so one measurement shows all four gauges."""
    g = gauge()
    _half_a_second_at_rest_and_half_a_second_at_2_5_a(g)
    i = _u16(-2500)
    expected = {            # cells: Voltage, cell voltages, cell currents, cell powers, power, average power
        1: (4101, [4101, 0, 0, 0], [i, 0, 0, 0], [-1025, 0, 0, 0], -1025, -513),
        2: (7823, [4101, 3722, 0, 0], [i, i, 0, 0], [-1025, -931, 0, 0], -1956, -978),
        3: (11735, [4101, 3722, 3912, 0], [i, i, i, 0], [-1025, -931, -978, 0], -2934, -1467),
        4: (15647, [4101, 3722, 3912, 3912], [i, i, i, i], [-1025, -931, -978, -978], -3912, -1956)}
    for cells, (stack, voltages, currents, powers, power, average_power) in expected.items():
        g.set_series_cells(cells)
        assert g.word(VOLTAGE) == stack == sum(voltages), cells
        assert g.values(DA_STATUS_1) == (voltages + [stack, stack] + currents + [_u16(p) for p in powers]
                                         + [_u16(power), _u16(average_power)]), cells
        assert g.values(DA_STATUS_2) == [2982] * 8 + [0] + voltages, cells
        assert (power, average_power) == (_cw(stack, -2500), _cw(stack, -1250)), cells
    assert g.word(RSOC) == 51 and g.word(REMAINING_CAPACITY) == 9983    # the capacity is that of the pack, not of a cell


def test_the_cell_count_is_data_flash_it_stays_over_a_power_on_and_takes_one_to_four(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    assert g.word(VOLTAGE) == 4000 + 3900 + 3950                    # three cells, the build constant
    g.set_series_cells(2)
    assert g.word(VOLTAGE) == 4000 + 3900 == 7900
    for refused in (0, 5, 6, 255, 2 ** 32 - 1):
        g.set_series_cells(refused)
        assert g.word(VOLTAGE) == 7900 and g.values(DA_STATUS_1)[:4] == [4000, 3900, 0, 0], refused     # still two
    g.power_on()
    assert g.word(VOLTAGE) is None                                  # no measurement yet
    g.step(4.0, 3.9)
    assert g.word(VOLTAGE) == 7900 and g.values(DA_STATUS_1)[:4] == [4000, 3900, 0, 0]          # two cells after the power-on
    for cells, stack in ((1, 4000), (4, 15800), (3, 11850)):
        g.set_series_cells(cells)
        g.power_on()
        g.step(4.0, 3.9)
        assert g.word(VOLTAGE) == stack, cells


def test_a_build_with_four_cells_starts_with_four(gauge):
    g = gauge("four_cells")
    assert not g.cells_were_set                                     # the setter was never called on this build
    g.step(4.0, 3.9)
    assert g.word(VOLTAGE) == 15800 and g.values(DA_STATUS_1)[:6] == [4000, 3900, 3950, 3950, 15800, 15800]


def test_a_power_beyond_the_register_stays_at_its_limit(gauge):
    g = gauge()
    g.set_series_cells(4)
    g.step(4.2, 4.2, 30.0)                                          # 16.8 V x 30 A = 504 W = 50400 cW; a cell: 126 W
    assert g.values(DA_STATUS_1)[10:] == [12600] * 4 + [32767, 32767]
    g.step(4.2, 4.2, -30.0, ticks=10)                               # a second later the average is -30 A as well
    assert g.signed(AVERAGE_CURRENT) == -30000
    assert g.values(DA_STATUS_1)[10:] == [_u16(-12600)] * 4 + [_u16(-32768), _u16(-32768)]


def test_the_status_blocks_have_four_bytes_and_other_blocks_are_not_acknowledged(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    for command in (SAFETY_STATUS, PF_STATUS, OPERATION_STATUS, GAUGING_STATUS):
        assert len(g.block(command)) == 4 and len(g.block(command, capacity=3)) == 3, hex(command)
    assert g.status(PF_STATUS) == 0 and g.status(OPERATION_STATUS) == FETS_ON and g.status(GAUGING_STATUS) == DSG
    for command in (0x00, 0x09, 0x44, 0x50, 0x52, 0x55, 0x57, 0x70, 0x73):      # SafetyAlert, PFAlert, ChargingStatus ...
        assert g.block(command) is None, hex(command)
    g.fresh()
    assert g.block(PF_STATUS) is None and g.word(VOLTAGE) is None          # before the first measurement: nothing


# ----------------------------------------------------------------------------- AverageCurrent
def test_average_current_is_the_mean_of_the_last_second(gauge):
    g = gauge()
    g.step(4.0, 3.9, 0.0, ticks=20)
    assert g.signed(AVERAGE_CURRENT) == 0
    seen = []
    for _ in range(12):                                             # a step of the current to 1 A
        g.step(4.0, 3.9, 1.0)
        seen.append(g.signed(AVERAGE_CURRENT))
    assert seen == [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1000, 1000]     # ten ticks of 100 ms are a second
    assert g.signed(CURRENT) == 1000
    seen = []
    for _ in range(11):                                             # and back
        g.step(4.0, 3.9, 0.0)
        seen.append(g.signed(AVERAGE_CURRENT))
    assert seen == [900, 800, 700, 600, 500, 400, 300, 200, 100, 0, 0]
    g.step(4.0, 3.9, -0.333, ticks=3)
    assert g.signed(AVERAGE_CURRENT) == -100                        # -999 / 10 = -99.9, rounded


def test_average_current_starts_with_the_first_tick_and_leaves_out_ticks_without_a_measurement(gauge):
    g = gauge()
    g.step(4.0, 3.9, 2.0)
    assert g.signed(AVERAGE_CURRENT) == 2000                        # one tick so far
    g.step(4.0, 3.9, 1.0)
    assert g.signed(AVERAGE_CURRENT) == 1500
    g.step(4.0, 3.9, 1.0, ticks=10)
    assert g.signed(AVERAGE_CURRENT) == 1000
    g.step(NAN, 3.9, 0.0, ticks=5)                                  # 0.5 s without a measurement
    assert g.word(AVERAGE_CURRENT) is None
    g.step(4.0, 3.9, 0.0)
    # in the last second: this tick (0 mA) and the four ticks that ended 0.6, 0.7, 0.8 and 0.9 s ago (1000 mA each)
    assert g.signed(AVERAGE_CURRENT) == 800
    g.fresh()
    g.step(4.0, 3.9, 0.5)
    assert g.signed(AVERAGE_CURRENT) == 500                         # a power-on empties the second


def test_average_current_with_other_periods(gauge):
    g = gauge()
    g.step(4.0, 3.9, 0.0, ticks=8, period_ms=250)
    g.step(4.0, 3.9, 1.0, period_ms=250)
    assert g.signed(AVERAGE_CURRENT) == 250                         # four ticks of 250 ms ended in the last second
    g.step(4.0, 3.9, 1.0, ticks=3, period_ms=250)
    assert g.signed(AVERAGE_CURRENT) == 1000
    g.step(4.0, 3.9, 0.0, period_ms=1000)
    assert g.signed(AVERAGE_CURRENT) == 0                           # a tick of a second is the second
    g.fresh()
    g.step(4.0, 3.9, 0.0, ticks=100, period_ms=5)
    g.step(4.0, 3.9, 1.0, ticks=100, period_ms=5)
    assert g.signed(AVERAGE_CURRENT) == 1000                        # the gauge keeps 100 ticks: here half a second


# ----------------------------------------------------------------------------- the pack terminal
def test_the_pack_voltage_is_the_stack_through_a_path_that_is_on_and_the_bus_voltage_otherwise(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    assert g.values(DA_STATUS_1)[BAT_VOLTAGE] == 11850 and g.values(DA_STATUS_1)[PACK_VOLTAGE] == 11850
    g.set_bus_voltage(12.6)
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 11850             # a charger at the terminal, the FETs on: the stack shows
    g.emergency_fet_shutdown()
    assert g.fets() == (0, 0)
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 12600 and g.values(DA_STATUS_1)[BAT_VOLTAGE] == 11850
    g.set_bus_voltage(0.0)
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 0                 # nothing holds the terminal
    assert g.write(MAC_EMSHUT_EXIT) and g.values(DA_STATUS_1)[PACK_VOLTAGE] == 11850
    # the CHG FET alone off (an over-voltage threshold of 3.99 V with a delay of one tick opens it at once): the cells
    # still reach the terminal through the DSG FET, and a charger shows with its own voltage, as its current is blocked
    g.fresh(((3.99, 3.95) + WIDE[0][2:], WIDE[1]))
    g.step(4.0, 3.9)
    assert g.fets() == (0, 1) and g.values(DA_STATUS_1)[PACK_VOLTAGE] == 11850
    for volts, expected in ((5.0, 11850), (11.85, 11850), (11.851, 11851), (12.6, 12600), (0.0, 11850)):
        g.set_bus_voltage(volts)
        assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == expected, volts
    # the DSG FET alone off (an under-voltage threshold of 3.91 V): nothing feeds the terminal, a source below the cells
    # shows with its own voltage, and a charger above them is pulled to the cells through the CHG FET
    g.fresh((WIDE[0][:2] + (3.91, 3.95) + WIDE[0][4:], WIDE[1]))
    g.step(4.0, 3.9)
    assert g.fets() == (1, 0) and g.values(DA_STATUS_1)[PACK_VOLTAGE] == 0
    for volts, expected in ((5.0, 5000), (11.85, 11850), (11.851, 11850), (12.6, 11850), (0.0, 0)):
        g.set_bus_voltage(volts)
        assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == expected, volts
    assert g.values(DA_STATUS_1)[BAT_VOLTAGE] == 11850              # the BAT pin is at the cells whatever the FETs do


def test_the_bus_voltage_is_a_level_and_an_implausible_one_counts_as_zero(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    g.emergency_fet_shutdown()
    for volts, expected in ((12.6, 12600), (0.0006, 1), (0.0004, 0), (65.535, 65535), (100.0, 65535), (NAN, 0), (3.3, 3300),
                            (-1.0, 0), (float("inf"), 0), (3.3, 3300), (float("-inf"), 0)):
        g.set_bus_voltage(volts)
        assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == expected, volts
    g.set_bus_voltage(3.3)
    g.step(4.0, 3.9, ticks=30)
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 3300              # it stays until it is set again
    g.power_on()
    g.step(4.0, 3.9)
    g.emergency_fet_shutdown()
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 0                 # a power-on puts it back to 0


# ----------------------------------------------------------------------------- permanent failure
def test_suv_trips_when_the_lowest_cell_stays_at_or_below_2200_mv_for_5_s(gauge):
    g = gauge("pf_checks")
    g.step(3.0, 2.2, ticks=49)
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1) and g.status(OPERATION_STATUS) == FETS_ON | OP_SDV
    g.step(3.0, 2.2)                                                # the 50th tick: 5.0 s
    assert g.status(PF_STATUS) == PF_SUV
    assert g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG | OP_SDV
    g.fresh()
    g.step(3.0, 2.201, ticks=200)
    assert g.status(PF_STATUS) == 0                                 # 2201 mV is above the threshold
    g.fresh()
    g.step(3.0, 2.2, ticks=49)
    g.step(3.0, 2.201)                                              # one tick above it: the delay starts again
    g.step(3.0, 2.2, ticks=49)
    assert g.status(PF_STATUS) == 0
    g.step(3.0, 2.2)
    assert g.status(PF_STATUS) == PF_SUV
    g.fresh()
    g.step(3.0, 2.2, ticks=49)
    g.step(NAN, 2.2)                                                # one tick without a measurement: again
    g.step(3.0, 2.2, ticks=49)
    assert g.status(PF_STATUS) == 0
    g.step(3.0, 2.2)
    assert g.status(PF_STATUS) == PF_SUV


def test_sov_trips_when_the_highest_cell_stays_at_or_above_4500_mv_for_5_s(gauge):
    g = gauge("pf_checks")
    g.step(4.5, 3.9, ticks=49)
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1)
    g.step(4.5, 3.9)
    assert g.status(PF_STATUS) == PF_SOV and g.fets() == (0, 0)
    assert g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG
    g.fresh()
    g.step(4.499, 3.9, ticks=200)
    assert g.status(PF_STATUS) == 0
    g.fresh()
    g.step(4.6, 3.9, ticks=19, period_ms=250)                       # the delay is a time: 4.75 s
    assert g.status(PF_STATUS) == 0
    g.step(4.6, 3.9, period_ms=250)
    assert g.status(PF_STATUS) == PF_SOV
    g.step(4.6, 2.0, ticks=50)                                      # and under-voltage besides: the second flag is added
    assert g.status(PF_STATUS) == PF_SOV | PF_SUV


def test_without_the_enable_the_two_checks_never_trip(gauge):
    g = gauge()
    g.step(4.6, 2.0, ticks=600)                                     # a minute far beyond both thresholds
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1)
    assert g.status(OPERATION_STATUS) == FETS_ON | OP_SDV


def test_permanent_fail_mode_holds_both_fets_off_until_a_power_on_and_the_rest_goes_on_underneath(gauge):
    g = gauge("pf_checks", M50T)
    g.step(3.0, 2.2, ticks=50)              # SUV after 5 s; the under-voltage protection (2.5 V, 50 ticks) trips in the same tick
    assert g.status(PF_STATUS) == PF_SUV and g.status(SAFETY_STATUS) == SAFETY_CUV
    assert g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG | OP_SDV and g.fets() == (0, 0)
    g.step(4.0, 3.9, ticks=19)
    assert g.status(SAFETY_STATUS) == SAFETY_CUV
    g.step(4.0, 3.9)                                                # the protection recovers after its 20 ticks ...
    assert g.status(SAFETY_STATUS) == 0 and g.state() == ([0] * 6, [0] * 6)
    assert g.status(PF_STATUS) == PF_SUV and g.fets() == (0, 0)     # ... the permanent failure stays
    assert g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG
    g.emergency_fet_shutdown()                                      # the commands of the host still act
    assert g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG | OP_EMSHUT
    assert g.write(MAC_EMSHUT_EXIT) and g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG and g.fets() == (0, 0)
    g.step(4.0, 3.9, ticks=3000)                                    # five minutes later
    assert g.status(PF_STATUS) == PF_SUV and g.fets() == (0, 0) and g.word(VOLTAGE) == 11850
    g.power_on()
    g.step(4.0, 3.9)
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1) and g.status(OPERATION_STATUS) == FETS_ON


def test_the_manual_pf_key_needs_both_words_in_order_within_four_seconds(gauge):
    g = gauge()                                                     # the key acts in the default build too
    g.step(4.0, 3.9)
    assert g.write(PF_KEY_2) and g.status(PF_STATUS) == 0           # the second word alone
    assert g.write(PF_KEY_2) and g.write(PF_KEY_1)                  # the wrong order
    assert g.status(PF_STATUS) == 0
    g.step(4.0, 3.9, ticks=41)
    assert g.write(PF_KEY_2) and g.status(PF_STATUS) == 0           # 4.1 s after the first word: too late
    assert g.write(PF_KEY_1)
    g.step(4.0, 3.9, ticks=40)
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1)
    assert g.write(PF_KEY_2)                                        # 4.0 s after the first word
    assert g.status(PF_STATUS) == PF_FORCE == 0x02000000
    assert g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG
    g.fresh()
    g.step(4.0, 3.9)
    assert g.write(PF_KEY_1) and g.write(0x1234) and g.write(PF_KEY_2)     # another word in between does not break it
    assert g.status(PF_STATUS) == PF_FORCE


def test_an_injected_permanent_failure_is_added_to_the_status(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    g.inject_permanent_fail(1 << 4)                                 # SOT, a failure the model itself never finds
    assert g.status(PF_STATUS) == 1 << 4 and g.fets() == (0, 0)
    assert g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG
    g.inject_permanent_fail(1 << 17)                                # DFETF
    assert g.status(PF_STATUS) == (1 << 17) | (1 << 4)
    g.inject_permanent_fail(0)
    assert g.status(PF_STATUS) == (1 << 17) | (1 << 4)
    g.step(4.0, 3.9, ticks=100)
    assert g.status(PF_STATUS) == (1 << 17) | (1 << 4) and g.fets() == (0, 0)
    g.fresh()
    g.inject_permanent_fail(PF_SUV)                                 # before the first measurement
    g.step(4.0, 3.9)
    assert g.status(PF_STATUS) == PF_SUV and g.fets() == (0, 0)


# ----------------------------------------------------------------------------- the flags of GaugingStatus
def test_td_and_fd_follow_the_state_of_charge(gauge):
    """3199 mV at rest is 7.5 % in the table. 19.44 A for 36 s is 1 % of the 19440 mAh, so every tick below moves the
    state of charge by one percent: [TD] is set at 6 % and cleared at 8 %, [FD] is set at 0 % and cleared at 5 %."""
    g = gauge()
    seen = []
    for _ in range(9):                                              # the first measurement sets 7.5 %, shown as 8
        g.step(3.3, 3.199, -ONE_PERCENT_A, period_ms=ONE_PERCENT_MS)
        seen.append((g.word(RSOC), g.status(GAUGING_STATUS)))
    assert seen == [(8, DSG), (7, DSG), (6, TD | DSG), (5, TD | DSG), (4, TD | DSG), (3, TD | DSG), (2, TD | DSG),
                    (1, TD | DSG), (0, FD | TD | DSG)]
    assert g.word(REMAINING_CAPACITY) == 0
    seen = []
    for _ in range(8):                                              # charging: [DSG] is 0
        g.step(3.3, 3.199, ONE_PERCENT_A, period_ms=ONE_PERCENT_MS)
        seen.append((g.word(RSOC), g.status(GAUGING_STATUS)))
    assert seen == [(1, FD | TD), (2, FD | TD), (3, FD | TD), (4, FD | TD), (5, TD), (6, TD), (7, TD), (8, 0)]
    assert g.word(REMAINING_CAPACITY) == 1458                       # 7.5 % of 19440 mAh
    assert g.fets() == (1, 1) and g.status(OPERATION_STATUS) == FETS_ON     # these flags switch nothing
    g.step(3.3, 3.199, 0.0)
    assert g.status(GAUGING_STATUS) == DSG                          # at rest again


def _full(g: Gauge) -> None:
    """The first measurement, at rest on 4212 mV: above the last point of the table (4184 mV), which is 100 %."""
    g.step(4.212, 4.212, 0.0)


def _taper(g: Gauge, ticks: int, current: float = 0.1, vmax: float = 4.15, vmin: float = 4.14) -> None:
    """Ticks of a pack at the end of its charge: 100 mA of charge current, the highest cell at 4150 mV."""
    g.step(vmax, vmin, current, ticks=ticks)


def test_a_valid_charge_termination_takes_two_periods_of_40_s_and_sets_tc_and_fc(gauge):
    g = gauge()
    _full(g)
    _taper(g, 799)
    assert g.word(RSOC) == 100 and g.status(GAUGING_STATUS) == 0 and g.fets() == (1, 1)
    _taper(g, 1)                                                    # the 800th tick with these values: 80.0 s
    assert g.status(GAUGING_STATUS) == TC | FC
    # FET Options [CHGFET] is 1 in the default build: the CHG FET is off while [TC] is set
    assert g.fets() == (0, 1) and g.status(OPERATION_STATUS) == OP_XCHG | OP_DSG
    assert g.operation_status() == OP_XCHG | OP_DSG
    _taper(g, 2000)
    assert g.status(GAUGING_STATUS) == TC | FC and g.fets() == (0, 1)
    # both flags are cleared at 95 %
    g.step(4.15, 4.14, -ONE_PERCENT_A, ticks=4, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 96 and g.status(GAUGING_STATUS) == TC | FC | DSG and g.fets() == (0, 1)
    g.step(4.15, 4.14, -ONE_PERCENT_A, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 95 and g.status(GAUGING_STATUS) == DSG
    assert g.fets() == (1, 1) and g.status(OPERATION_STATUS) == FETS_ON


def test_without_chgfet_the_charge_fet_stays_on_at_tc(gauge):
    g = gauge("chgfet_clear")
    _full(g)
    _taper(g, 800)
    assert g.status(GAUGING_STATUS) == TC | FC
    assert g.fets() == (1, 1) and g.status(OPERATION_STATUS) == FETS_ON


@pytest.mark.parametrize("what, change, terminates", [
    ("23 mA: 0.2556 mAh in 40 s", {"current": 0.023}, True),
    ("20 mA: 0.2222 mAh in 40 s, not more than 0.25 mAh", {"current": 0.020}, False),
    ("249 mA", {"current": 0.249}, True),
    ("250 mA is not below the taper current", {"current": 0.25}, False),
    ("no charge current", {"current": 0.0}, False),
    ("a discharge current", {"current": -0.1}, False),
    ("4125 mV on the highest cell: 75 mV below the charging voltage", {"vmax": 4.125, "vmin": 4.125}, True),
    ("4124 mV on the highest cell", {"vmax": 4.124, "vmin": 4.124}, False),
])
def test_what_a_charge_termination_needs(gauge, what, change, terminates):
    g = gauge()
    _full(g)
    _taper(g, 799, **change)
    assert g.status(GAUGING_STATUS) & (TC | FC) == 0, what
    _taper(g, 1, **change)
    assert (g.status(GAUGING_STATUS) & (TC | FC) == TC | FC) is terminates, what
    _taper(g, 2000, **change)
    assert (g.status(GAUGING_STATUS) & (TC | FC) == TC | FC) is terminates, what


@pytest.mark.parametrize("what, interruption", [
    ("a tick without charge current", (4.15, 4.14, 0.0)),
    ("a tick with the highest cell at 4124 mV", (4.124, 4.124, 0.1)),
    ("a tick without a measurement", (NAN, 4.14, 0.1)),
])
def test_an_interruption_starts_the_two_periods_again(gauge, what, interruption):
    g = gauge()
    _full(g)
    _taper(g, 500)
    g.step(*interruption)
    _taper(g, 799)
    assert g.status(GAUGING_STATUS) == 0, what
    _taper(g, 1)
    assert g.status(GAUGING_STATUS) == TC | FC, what


def test_a_current_peak_keeps_the_average_above_the_taper_current_for_a_second(gauge):
    g = gauge()
    _full(g)
    _taper(g, 500)
    _taper(g, 1, current=2.0)                                       # nine ticks of 100 mA and one of 2 A: 290 mA
    assert g.signed(AVERAGE_CURRENT) == 290
    _taper(g, 9)
    assert g.signed(AVERAGE_CURRENT) == 290                         # the peak is still in the last second
    _taper(g, 1)
    assert g.signed(AVERAGE_CURRENT) == 100                         # the first tick that counts again
    _taper(g, 798)
    assert g.status(GAUGING_STATUS) == 0
    _taper(g, 1)
    assert g.status(GAUGING_STATUS) == TC | FC


def test_a_termination_sets_the_flags_from_96_percent_on(gauge):
    """The model does not move its state of charge to 100 % at a charge termination. A pack whose lowest cell reads
    4121 mV at the first measurement is at 95.74 %, shown as 96: above the 95 % at which both flags are cleared. One
    that reads 4110 mV is at 95.0 %: set and clear in the same tick is clear."""
    g = gauge()
    g.step(4.15, 4.121, 0.1, ticks=799)
    assert g.word(RSOC) == 96 and g.status(GAUGING_STATUS) == 0
    g.step(4.15, 4.121, 0.1)
    assert g.word(RSOC) == 96 and g.status(GAUGING_STATUS) == TC | FC and g.fets() == (0, 1)
    g.fresh()
    g.step(4.15, 4.110, 0.1, ticks=800)
    assert g.word(RSOC) == 95 and g.status(GAUGING_STATUS) == 0 and g.fets() == (1, 1)
    g.step(4.15, 4.110, 0.1, ticks=2000)
    assert g.word(RSOC) == 95 and g.status(GAUGING_STATUS) == 0 and g.fets() == (1, 1)


def test_flags_by_cell_voltage_and_the_state_of_charge_first_where_both_are_enabled(gauge):
    """A build whose SOC Flag Config words enable: [TC] set and cleared by voltage; [FD] set and cleared by voltage;
    [FC] set by voltage, cleared by voltage and by the state of charge (so only by the state of charge); [TD] set by
    voltage and by the state of charge (so only by the state of charge), cleared by the state of charge."""
    g = gauge("voltage_flags")
    g.step(4.212, 4.212)                                            # 100 % at rest, the highest cell above 4200 mV
    assert g.word(RSOC) == 100 and g.status(GAUGING_STATUS) == TC | FC | DSG
    assert g.fets() == (0, 1)                                       # [TC] with [CHGFET]
    g.step(4.1, 4.1)                                                # 4100 mV clears [TC]; for [FC] the voltage does not count
    assert g.status(GAUGING_STATUS) == FC | DSG and g.fets() == (1, 1)
    g.step(4.199, 4.0)
    assert g.status(GAUGING_STATUS) == FC | DSG
    g.step(4.2, 4.0)
    assert g.status(GAUGING_STATUS) == TC | FC | DSG
    g.step(4.2, 4.0, -ONE_PERCENT_A, ticks=4, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 96 and g.status(GAUGING_STATUS) == TC | FC | DSG
    g.step(4.2, 4.0, -ONE_PERCENT_A, period_ms=ONE_PERCENT_MS)      # 95 %: [FC] is cleared, whatever the voltage
    assert g.word(RSOC) == 95 and g.status(GAUGING_STATUS) == TC | DSG
    g.step(4.25, 4.0)
    assert g.status(GAUGING_STATUS) == TC | DSG                     # [FC]: set by the voltage and cleared by the 95 %: cleared
    g.step(3.3, 3.001)
    assert g.status(GAUGING_STATUS) == DSG
    g.step(3.3, 3.0)                                                # the lowest cell at 3000 mV sets [FD]
    assert g.status(GAUGING_STATUS) == FD | DSG
    g.step(3.3, 3.099)
    assert g.status(GAUGING_STATUS) == FD | DSG
    g.step(3.3, 3.1)                                                # and at 3100 mV it is cleared
    assert g.status(GAUGING_STATUS) == DSG
    # [TD]: the lowest cell at 3000 mV is below its set voltage of 3200 mV, but the state of charge decides: 6 %
    g.step(3.3, 3.0, -ONE_PERCENT_A, ticks=88, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 7 and g.status(GAUGING_STATUS) == FD | DSG
    g.step(3.3, 3.0, -ONE_PERCENT_A, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 6 and g.status(GAUGING_STATUS) == FD | TD | DSG
    # a charge termination sets nothing here: these words do not enable it, and 4150 mV is below the set voltage
    g.fresh()
    g.step(4.15, 4.15, 0.1, ticks=2400)                             # 4150 mV is 97.70 %; 100 mA for 240 s add 0.03 %
    assert g.word(RSOC) == 98 and g.status(GAUGING_STATUS) == 0 and g.fets() == (1, 1)


# ----------------------------------------------------------------------------- shutdown by command
def _silent_and_off(g: Gauge) -> bool:
    """The gauge in SHUTDOWN: no transfer is acknowledged, both FETs are off, and it says that it has no data."""
    return (g.is_shut_down() == 1 and g.has_valid_data() == 0 and g.fets() == (0, 0) and g.operation_status() == 0
            and all(g.word(c) is None for c in (TEMPERATURE, VOLTAGE, CURRENT, RSOC))
            and all(g.block(c) is None for c in (SAFETY_STATUS, PF_STATUS, OPERATION_STATUS, GAUGING_STATUS, DA_STATUS_1, DA_STATUS_2))
            and not any(g.write(w) for w in (MAC_EMSHUT_EXIT, MAC_SHUTDOWN, PF_KEY_1, 0x1234)))


def test_the_shutdown_command_sets_sdm_opens_the_fets_after_10_s_and_shuts_down_after_20_s(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    assert g.status(OPERATION_STATUS) == FETS_ON and g.is_shut_down() == 0
    assert g.write(MAC_SHUTDOWN)
    assert g.status(OPERATION_STATUS) == OP_SDM | FETS_ON           # at once
    g.step(4.0, 3.9, ticks=99)                                      # 9.9 s after the command
    assert g.fets() == (1, 1) and g.status(OPERATION_STATUS) == OP_SDM | FETS_ON
    g.step(4.0, 3.9)                                                # 10.0 s: Ship FET Off Time
    assert g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_SDM | OP_XDSG
    assert g.operation_status() == OP_SDM | OP_XDSG
    g.step(4.0, 3.9, ticks=99)                                      # 19.9 s
    assert g.is_shut_down() == 0 and g.has_valid_data() == 1 and g.word(VOLTAGE) == 11850
    assert g.state() == ([0] * 6, [0] * 6)
    g.step(4.0, 3.9)                                                # 20.0 s: Ship Delay
    assert _silent_and_off(g)
    assert g.state() == ([0] * 6, [1] * 6)                          # as in any tick without a measurement
    g.step(4.0, 3.9, ticks=3000)
    assert _silent_and_off(g) and g.state() == ([0] * 6, [1] * 6)   # and it stays there


def test_the_times_of_the_shutdown_run_on_while_the_gauge_cannot_measure(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN)
    g.step(4.0, 3.9, ticks=50)
    g.step(NAN, 3.9, ticks=100)                                     # 10 s without a measurement
    g.step(4.0, 3.9, ticks=49)                                      # 19.9 s after the command
    assert g.is_shut_down() == 0 and g.status(OPERATION_STATUS) == OP_SDM | OP_XDSG
    g.step(4.0, 3.9)
    assert _silent_and_off(g)


def test_a_charger_at_the_terminal_keeps_the_gauge_from_shutting_down(gauge):
    g = gauge()
    g.set_bus_voltage(3.0)                                          # at the Charger Present Threshold of 3000 mV: present
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN)
    g.step(4.0, 3.9, ticks=100)
    assert g.fets() == (0, 0)
    g.step(4.0, 3.9, ticks=400)                                     # 50 s after the command
    assert g.is_shut_down() == 0 and g.has_valid_data() == 1
    assert g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_SDM | OP_XDSG       # it stays as it is
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 3000              # and reports the charger as its PACK voltage
    g.set_bus_voltage(2.999)
    assert g.is_shut_down() == 0                                    # the gauge looks at the terminal in its next tick
    g.step(4.0, 3.9)
    assert _silent_and_off(g)


def test_a_second_command_ends_both_times_at_once(gauge):
    g = gauge()
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN)
    g.step(4.0, 3.9, ticks=5)
    assert g.fets() == (1, 1) and g.is_shut_down() == 0
    assert g.write(MAC_SHUTDOWN)                                    # acknowledged, and then the gauge is off
    assert _silent_and_off(g)
    # with a charger present the FETs go off at once and the gauge waits for the charger to go
    g.fresh()
    g.set_bus_voltage(12.6)
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN) and g.write(MAC_SHUTDOWN)
    assert g.is_shut_down() == 0 and g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_SDM | OP_XDSG
    g.step(4.0, 3.9, ticks=10)
    assert g.is_shut_down() == 0
    g.set_bus_voltage(0.0)
    g.step(4.0, 3.9)
    assert _silent_and_off(g)


def test_a_sealed_gauge_takes_the_command_only_twice_within_four_seconds_and_then_skips_both_times(gauge):
    g = gauge("sealed")
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN)
    assert g.status(OPERATION_STATUS) == FETS_ON                    # one command: no [SDM]
    g.step(4.0, 3.9, ticks=300)
    assert g.status(OPERATION_STATUS) == FETS_ON and g.is_shut_down() == 0      # and nothing follows
    assert g.write(MAC_SHUTDOWN)                                    # 30 s after the first: a first one again
    g.step(4.0, 3.9, ticks=41)
    assert g.write(MAC_SHUTDOWN)                                    # 4.1 s later: too late, a first one again
    assert g.status(OPERATION_STATUS) == FETS_ON and g.is_shut_down() == 0
    g.step(4.0, 3.9, ticks=40)
    assert g.write(MAC_SHUTDOWN)                                    # 4.0 s later: in time
    assert _silent_and_off(g)
    # with a charger present: [SDM], the FETs off at once, and SHUTDOWN in the first tick without the charger
    g.fresh()
    g.set_bus_voltage(5.0)
    g.step(4.0, 3.9)
    assert g.write(MAC_SHUTDOWN) and g.write(MAC_SHUTDOWN)
    assert g.is_shut_down() == 0 and g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_SDM | OP_XDSG
    g.set_bus_voltage(0.0)
    g.step(4.0, 3.9)
    assert _silent_and_off(g)


def test_a_charger_wakes_the_gauge_with_a_full_reset(gauge):
    g = gauge(settings=M50T)
    g.step(3.9, 3.722)                                              # 51.354 % at rest
    g.step(3.9, 3.722, -ONE_PERCENT_A, ticks=2, period_ms=ONE_PERCENT_MS)
    assert g.word(RSOC) == 49                                       # 49.354 %
    g.emergency_fet_shutdown()
    assert g.write(MAC_SHUTDOWN) and g.write(MAC_SHUTDOWN)
    assert _silent_and_off(g)
    g.set_bus_voltage(2.999)                                        # below the Charger Present Threshold
    g.step(3.9, 3.722, ticks=50)
    assert _silent_and_off(g) and g.state() == ([0] * 6, [1] * 6)
    g.set_bus_voltage(3.0)
    assert g.is_shut_down() == 1                                    # the gauge wakes in its next tick
    g.step(3.9, 3.722)
    assert g.is_shut_down() == 0 and g.has_valid_data() == 1
    # the state after a power-on: no [SDM], no emergency shutdown, the state of charge read from the voltage again;
    # and that tick already measured
    assert g.status(OPERATION_STATUS) == FETS_ON and g.fets() == (1, 1)
    assert g.word(RSOC) == 51 and g.word(VOLTAGE) == 3900 + 3722 + 3811
    # the protections start from an empty state, although the state handed in was "every protection tripped"
    assert g.state() == ([0] * 6, [0] * 6)
    # the bus voltage was kept
    g.emergency_fet_shutdown()
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 3000
    # for comparison, a tick without a measurement: the gauge goes on from the tripped state it handed out, and the
    # protections of the M50T settings need 10 to 50 ticks to recover
    g.fresh(M50T)
    g.step(3.9, 3.722)
    g.step(NAN, 3.722)
    g.step(3.9, 3.722)
    assert g.state()[1] == [1] * 6 and g.fets() == (0, 0)


def test_a_permanent_failure_outlives_the_shutdown_and_the_wake_up(gauge):
    """PFStatus is what the data flash of the IC keeps: the reset of a wake-up leaves it, only a power-on clears it."""
    g = gauge()
    g.step(4.0, 3.9)
    g.inject_permanent_fail(PF_SOV)
    assert g.write(MAC_SHUTDOWN) and g.write(MAC_SHUTDOWN)
    assert _silent_and_off(g)
    g.inject_permanent_fail(1 << 4)                                 # found while the gauge is off
    g.set_bus_voltage(12.6)
    g.step(4.0, 3.9)
    assert g.is_shut_down() == 0 and g.has_valid_data() == 1
    assert g.status(PF_STATUS) == PF_SOV | (1 << 4)
    assert g.fets() == (0, 0) and g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG       # no [SDM] any more
    assert g.values(DA_STATUS_1)[PACK_VOLTAGE] == 12600
    g.power_on()
    g.step(4.0, 3.9)
    assert g.status(PF_STATUS) == 0 and g.fets() == (1, 1)


def test_the_probe_of_the_operation_status_is_the_word_the_host_reads(gauge):
    g = gauge(settings=M50T)
    g.step(4.0, 3.9)
    assert g.operation_status() == g.status(OPERATION_STATUS) == FETS_ON
    g.step(4.0, 2.69)
    assert g.operation_status() == g.status(OPERATION_STATUS) == FETS_ON | OP_SDV
    g.emergency_fet_shutdown()
    assert g.operation_status() == g.status(OPERATION_STATUS) == OP_EMSHUT | OP_SDV
    assert g.write(MAC_EMSHUT_EXIT)
    g.step(4.25, 3.9, ticks=50)                                     # over-voltage: charging disabled by the protection
    assert g.operation_status() == g.status(OPERATION_STATUS) == OP_XCHG | OP_DSG
    g.inject_permanent_fail(PF_FORCE)
    assert g.operation_status() == g.status(OPERATION_STATUS) == OP_PF | OP_XCHG | OP_XDSG


# ----------------------------------------------------------------------------- what the gauge answered before
OLD_WORDS, OLD_BLOCKS = (TEMPERATURE, CURRENT, RSOC), (SAFETY_STATUS, OPERATION_STATUS, DA_STATUS_1)
NEW_WORDS = (VOLTAGE, AVERAGE_CURRENT, REMAINING_CAPACITY, FULL_CHARGE_CAPACITY)
NEW_BLOCKS = (PF_STATUS, GAUGING_STATUS, DA_STATUS_2)
ALL_WORDS, ALL_BLOCKS = OLD_WORDS + NEW_WORDS, OLD_BLOCKS + NEW_BLOCKS


def _random_run(rng: np.random.Generator, n: int) -> tuple:
    """Dwell segments around the trip and recovery thresholds of the M50T settings, with invalid samples in between,
    and the commands the gauge had before: the two words of the emergency FET shutdown (both, or one of them alone),
    the exit word and a word without a meaning. Returns (rows (n, 4), writes (n, 2))."""
    thr = np.asarray(M50T[0], dtype=np.float64).reshape(6, 2)
    levels_vmax = [thr[0, 0] - 0.15, thr[0, 1], thr[0, 0] - 1e-4, thr[0, 0], thr[0, 0] + 0.02, 4.6]
    levels_vmin = [thr[1, 0] + 0.6, thr[1, 1], thr[1, 0] + 1e-4, thr[1, 0], thr[1, 0] - 0.05, 2.699, 2.1]
    levels_i = [0.0, thr[2, 1], thr[2, 0], thr[2, 0] + 1.0, thr[3, 1], thr[3, 0], thr[3, 0] - 1.0, 0.5, -0.5, 0.1, -0.04,
                40.0, -38.5]
    levels_t = [25.0, thr[4, 1], thr[4, 0], thr[4, 0] + 2.0, thr[5, 1], thr[5, 0], thr[5, 0] - 2.0]
    rows: list = []
    while len(rows) < n:
        row = [rng.choice(levels_vmax), rng.choice(levels_vmin), rng.choice(levels_i), rng.choice(levels_t)]
        kind = int(rng.integers(0, 40))
        if kind == 0:
            row[int(rng.integers(0, 4))] = np.nan                   # no measurement
        elif kind == 1:
            row[0], row[1] = row[1] - 0.5, row[0]                   # max below min
        elif kind == 2:
            row[3] = float(rng.choice([-150.0, 250.0]))             # temperature out of range
        elif kind == 3:
            row[int(rng.integers(0, 2))] = -0.1                     # negative voltage
        elif kind == 4:
            row[int(rng.integers(0, 4))] = float(rng.choice([np.inf, -np.inf]))
        rows += [row] * int(rng.integers(1, 25 if kind <= 4 else 90))
    commands = [(MAC_MFC_ENABLE, MAC_MFC_FETS_OFF), (MAC_EMSHUT_EXIT, 0), (MAC_MFC_ENABLE, 0), (MAC_MFC_FETS_OFF, 0),
                (0x1234, 0), (MAC_EMSHUT_EXIT, 0)]
    writes = np.zeros((n, 2), dtype=np.uint16)
    for k in np.flatnonzero(rng.random(n) < 0.02):
        writes[k] = commands[int(rng.integers(0, len(commands)))]
    return np.asarray(rows[:n], dtype=np.float64), writes


def _same_as_before(new: dict, old: dict, what) -> None:
    """Everything the earlier gauge answered is byte for byte the same; of DAStatus1 the four bytes it carried."""
    for command in OLD_WORDS:
        for part in (0, 1):                                         # acknowledged, value
            assert np.array_equal(new["word"][command][part], old["word"][command][part]), (what, hex(command), part)
    for command in OLD_BLOCKS:
        ack_new, length_new, data_new = new["block"][command]
        ack_old, length_old, data_old = old["block"][command]
        assert np.array_equal(ack_new, ack_old) and np.array_equal(length_new, length_old), (what, hex(command))
        assert np.array_equal(data_new[:, :4], data_old[:, :4]), (what, hex(command))      # a status word; two cell voltages
        assert not data_old[:, 4:].any(), (what, hex(command))      # the earlier gauge carried nothing after them
    for name in ("charge", "discharge", "valid", "tripped", "count"):
        assert np.array_equal(new[name], old[name]), (what, name)


def _i16(values: np.ndarray) -> np.ndarray:
    return np.where(values >= 32768, values - 65536, values)


def _power_cw(mv: np.ndarray, ma: np.ndarray) -> np.ndarray:
    product = mv.astype(np.int64) * ma.astype(np.int64)
    return np.clip(np.sign(product) * ((np.abs(product) + 5000) // 10000), -32768, 32767)


def _last_ten(values: np.ndarray) -> np.ndarray:
    """For every tick the sum over that tick and the nine before it."""
    total = np.cumsum(values.astype(np.int64))
    return total - np.concatenate([np.zeros(10, dtype=np.int64), total[:-10]])


def _check_the_new_registers(rec: dict, what) -> None:
    """What a gauge of three cells adds, on every tick with a measurement, worked out from the registers it had before:
    Voltage, AverageCurrent (ticks of 100 ms: the last ten, as far as they had a measurement), DAStatus1 after its
    first four bytes and DAStatus2. In a tick without a measurement nothing is acknowledged."""
    valid = rec["valid"].astype(bool)
    assert valid.any() and (~valid).any(), what
    for command in ALL_WORDS:
        assert np.array_equal(rec["word"][command][0].astype(bool), valid), (what, hex(command))
    for command, length in ((SAFETY_STATUS, 4), (OPERATION_STATUS, 4), (DA_STATUS_1, 32), (PF_STATUS, 4), (GAUGING_STATUS, 4),
                            (DA_STATUS_2, 26)):
        assert np.array_equal(rec["block"][command][0].astype(bool), valid), (what, hex(command))
        assert set(rec["block"][command][1][valid].tolist()) == {length}, (what, hex(command))
    da1 = rec["block"][DA_STATUS_1][2].astype(np.int64)
    field = (da1[:, 0::2] | (da1[:, 1::2] << 8))[valid]             # the 16 values of every tick with a measurement
    cell_1, cell_2 = field[:, 0], field[:, 1]
    cell_3 = (cell_1 + cell_2 + 1) // 2
    stack, none = cell_1 + cell_2 + cell_3, np.zeros_like(cell_1)
    current_all = _i16(rec["word"][CURRENT][1])
    total, ticks = _last_ten(np.where(valid, current_all, 0)), np.maximum(_last_ten(valid), 1)
    average = (np.sign(total) * ((np.abs(total) + ticks // 2) // ticks))[valid]     # a half is rounded away from zero
    current = current_all[valid]
    assert np.array_equal(_i16(rec["word"][AVERAGE_CURRENT][1])[valid], average), what
    assert np.array_equal(rec["word"][VOLTAGE][1][valid], stack), what
    assert set(rec["word"][FULL_CHARGE_CAPACITY][1][valid].tolist()) == {19440}, what
    discharge_fet = rec["discharge"].astype(bool)[valid]            # no source at the terminal: the cells or nothing
    expected = np.column_stack([
        cell_1, cell_2, cell_3, none, stack, np.where(discharge_fet, stack, 0),
        current, current, current, none,
        _power_cw(cell_1, current), _power_cw(cell_2, current), _power_cw(cell_3, current), none,
        _power_cw(stack, current), _power_cw(stack, average)]) & 0xFFFF
    assert np.array_equal(field, expected), what
    da2 = rec["block"][DA_STATUS_2][2].astype(np.int64)
    temperature = rec["word"][TEMPERATURE][1][valid]
    assert np.array_equal((da2[:, 0:26:2] | (da2[:, 1:26:2] << 8))[valid],
                          np.column_stack([temperature] * 8 + [none, cell_1, cell_2, cell_3, none])), what
    assert not da2[:, 26:].any(), what
    # the default build finds no permanent failure, and these sequences reach no charge termination
    assert not rec["block"][PF_STATUS][2].any(), what
    gauging = rec["block"][GAUGING_STATUS][2].astype(np.int64)
    assert not gauging[:, 1:].any() and not (gauging[:, 0] & ~(FD | FC | TD | TC | DSG)).any(), what
    assert not (gauging[:, 0] & (TC | FC)).any(), what
    assert np.array_equal((gauging[:, 0][valid] & DSG) != 0, current <= 0), what


def test_on_random_sequences_the_gauge_answers_what_it_answered_before(gauge, first_gauge):
    """Pack values and the earlier commands alone, with the default data flash: the three words, the three blocks (of
    DAStatus1 the two cell voltages), the FET pins, the valid flag and the protection state are those of the earlier
    gauge in every tick. The sequences trip every protection, lose the measurement and enter and leave the emergency
    FET shutdown. None of them holds a full pack on a small charge current for 80 s, which is the one way in which
    pack values alone make the gauge of this build switch a FET that the earlier one left on (the next test)."""
    seen = {"invalid": 0, "tripped": 0, "emshut": 0, "sdv": 0}
    for seed in range(6):
        rows, writes = _random_run(np.random.default_rng(4100 + seed), 20000)
        new = gauge(settings=M50T).record(rows, ALL_WORDS, ALL_BLOCKS, writes)
        old = first_gauge.fresh(M50T).record(rows, ALL_WORDS, ALL_BLOCKS, writes)
        _same_as_before(new, old, seed)
        for command in NEW_WORDS:                                   # the earlier gauge answered none of the new ones
            assert not old["word"][command][0].any(), hex(command)
        for command in NEW_BLOCKS:
            assert not old["block"][command][0].any(), hex(command)
        _check_the_new_registers(new, seed)
        op = new["block"][OPERATION_STATUS][2].astype(np.int64)
        op = op[:, 0] | (op[:, 1] << 8) | (op[:, 2] << 16) | (op[:, 3] << 24)
        assert not (op & ~(OP_DSG | OP_CHG | OP_EMSHUT | OP_SDV | OP_XDSG | OP_XCHG)).any(), seed      # no bit it did not have
        seen["invalid"] += int(np.count_nonzero(new["valid"] == 0))
        seen["tripped"] += int(np.count_nonzero(new["tripped"].any(axis=1) & (new["valid"] == 1)))
        seen["emshut"] += int(np.count_nonzero(op & OP_EMSHUT))
        seen["sdv"] += int(np.count_nonzero(op & OP_SDV))
    assert all(count > 2000 for count in seen.values()), seen       # the sequences do reach these states


def test_a_charge_termination_is_the_one_thing_that_pack_values_alone_change(gauge, first_gauge):
    """A full pack on 100 mA for 100 s, then a discharge of 6 %. With FET Options [CHGFET] cleared every earlier output
    is that of the earlier gauge all the way. With the default, [CHGFET] set, the CHG FET pin and the bits [CHG] and
    [XCHG] of OperationStatus differ from the charge termination until [TC] is cleared at 95 %, and nothing else."""
    charge = np.array([[4.212, 4.212, 0.0, 25.0]] + [[4.15, 4.14, 0.1, 25.0]] * 1000)
    discharge = np.array([[4.15, 4.14, -ONE_PERCENT_A, 25.0]] * 6 + [[4.0, 3.9, 0.0, 25.0]] * 20)

    def run(g: Gauge) -> dict:
        a, b = g.record(charge, ALL_WORDS, ALL_BLOCKS), g.record(discharge, ALL_WORDS, ALL_BLOCKS, period_ms=ONE_PERCENT_MS)
        return {"word": {c: tuple(np.concatenate([a["word"][c][k], b["word"][c][k]]) for k in (0, 1)) for c in ALL_WORDS},
                "block": {c: tuple(np.concatenate([a["block"][c][k], b["block"][c][k]]) for k in (0, 1, 2)) for c in ALL_BLOCKS},
                **{name: np.concatenate([a[name], b[name]]) for name in ("charge", "discharge", "valid", "tripped", "count")}}

    old, new, cleared = run(first_gauge.fresh(M50T)), run(gauge("default", M50T)), run(gauge("chgfet_clear", M50T))
    _same_as_before(cleared, old, "[CHGFET] cleared")
    # the default: [TC] from the 800th tick of the taper on, through 99, 98, 97 and 96 %, cleared at 95 %
    terminated = (new["block"][GAUGING_STATUS][2][:, 0] & TC) != 0
    assert terminated.tolist() == [False] * 800 + [True] * 201 + [True] * 4 + [False] * 2 + [False] * 20
    assert new["word"][RSOC][1][1001:1007].tolist() == [99, 98, 97, 96, 95, 94]
    assert np.array_equal((cleared["block"][GAUGING_STATUS][2][:, 0] & TC) != 0, terminated)       # the flag itself is the same
    with pytest.raises(AssertionError):
        _same_as_before(new, old, "the comparison finds the difference")
    assert set(old["charge"].tolist()) == {1} and new["charge"].tolist() == (~terminated).astype(int).tolist()
    op, op_before = new["block"][OPERATION_STATUS][2].astype(np.int64), old["block"][OPERATION_STATUS][2].astype(np.int64)
    assert set(op_before[:, 0].tolist()) == {FETS_ON} and not op_before[:, 1:].any()
    assert (op[:, 0] | (op[:, 1] << 8)).tolist() == np.where(terminated, OP_XCHG | OP_DSG, FETS_ON).tolist()
    assert not op[:, 2:].any()
    # and apart from that pin and those two bits the default build is the earlier gauge as well
    new["charge"], new["block"][OPERATION_STATUS] = old["charge"], old["block"][OPERATION_STATUS]
    _same_as_before(new, old, "[CHGFET] set, apart from the charge FET")
