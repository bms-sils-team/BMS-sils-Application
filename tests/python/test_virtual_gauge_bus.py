"""The lost bus of the virtual gauge and the fault entry of the platform for it (dut/interface/bms_dut_v2_bus.h,
dut/examples/gauge_host_smbus/sim/virtual_gauge.h "A lost bus", bms_core/dut_build.py FAULT_ENTRIES).

COM BUS LOST means: the host MCU does not reach its IC. Every bus transfer fails, a read and a write alike, so nothing
the host writes arrives. The IC itself goes on: its measurement stays valid, it protects and its FET pins follow its
own decisions. That is the difference to a measurement that is not valid (NaN), where the gauge cannot protect and
holds both FETs off.

Pass criteria, set before the first run:

* while the bus is lost a read of a word, a write of a word and a read of a block are not acknowledged and leave what
  the caller handed in untouched; a two-word command written meanwhile has no effect, and the same words act once the
  bus is back;
* while the bus is lost the gauge still has a valid measurement, a protection still trips after its delay and opens
  its FET, and it recovers by itself; after the bus is back the registers answer and show what happened meanwhile;
* the entry of the platform sets the same level as the call of the board model; a power-on gives the bus back;
* the builder exports the entry of a DUT with the virtual gauge and names it in the record (also when the gauge is
  compiled through a file that includes it, as a build with the data flash of a gauge does); a DUT without a bus has
  no such entry and no such block; the tables of the optional entries are as they were.

The gauge is built alone, with an export file that lists its own functions, so the test calls the gauge and nothing
in between. Builds need MSVC x64 (found with vswhere or BMS_VCVARS64).
"""

from __future__ import annotations

import ctypes as C
import json
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core.pyengine import stepper

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "examples" / "gauge_host_smbus"
SIM = EXAMPLE / "sim"
INTERFACE = ROOT / "dut" / "interface"
SMBUS = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

ENTRY = "bms_dut_bus_lost_v2"
OK, NO_ACKNOWLEDGE = 0, 1
# commands, words and bits of the manual (the test carries its own numbers, so that a wrong one in the model shows)
MANUFACTURER_ACCESS, VOLTAGE, CURRENT, SAFETY_STATUS, OPERATION_STATUS = 0x00, 0x09, 0x0A, 0x51, 0x54
MAC_MFC_ENABLE, MAC_MFC_FETS_OFF, MAC_EMSHUT_EXIT = 0x270C, 0x043D, 0x23A7
SAFETY_OCD1, OP_EMSHUT = 1 << 4, 1 << 6
COV, CUV, OCC, OCD, OT, UT = range(6)
#: protections that the values of these tests do not reach, except the over-current in discharge: it trips at or
#: below -10 A held for 3 ticks and recovers at or above -1 A held for 3 ticks
PROTECTIONS = ((6.0, 5.9, 1, 1), (0.2, 0.3, 1, 1), (100.0, 90.0, 1, 1), (-10.0, -1.0, 3, 3), (150.0, 140.0, 1, 1),
               (-90.0, -80.0, 1, 1))
GAUGE_EXPORTS = ("VGauge_PowerOn", "VGauge_Step", "VGauge_ReadWord", "VGauge_WriteWord", "VGauge_ReadBlock",
                 "VGauge_HasValidData", "VGauge_ChargeFetOn", "VGauge_DischargeFetOn", "VGauge_SetBusLost", ENTRY)


class Setting(C.Structure):
    _fields_ = [("trip", C.c_float), ("recovery", C.c_float), ("trip_ticks", C.c_uint32), ("recovery_ticks", C.c_uint32)]


class Settings(C.Structure):
    _fields_ = [("protection", Setting * 6)]


class State(C.Structure):
    _fields_ = [("count", C.c_uint32 * 6), ("tripped", C.c_int32 * 6)]


class PackValues(C.Structure):
    _fields_ = [("max_cell_voltage_v", C.c_float), ("min_cell_voltage_v", C.c_float), ("current_a", C.c_float),
                ("temperature_c", C.c_float)]


class Gauge:
    """The virtual gauge alone: what a host does (words, blocks), what a board model does (the pins, the bus) and what
    the caller of the gauge keeps (the protection state, carried from tick to tick)."""

    def __init__(self, dll: Path):
        lib = self.lib = C.CDLL(str(dll))
        lib.VGauge_PowerOn.argtypes, lib.VGauge_PowerOn.restype = [], None
        lib.VGauge_Step.argtypes = [C.POINTER(Settings), C.POINTER(PackValues), C.POINTER(State), C.POINTER(State), C.c_uint32]
        lib.VGauge_Step.restype = None
        lib.VGauge_ReadWord.argtypes = [C.c_uint8, C.POINTER(C.c_uint16)]
        lib.VGauge_WriteWord.argtypes = [C.c_uint8, C.c_uint16]
        lib.VGauge_ReadBlock.argtypes = [C.c_uint8, C.POINTER(C.c_uint8), C.c_uint8, C.POINTER(C.c_uint8)]
        lib.VGauge_SetBusLost.argtypes, lib.VGauge_SetBusLost.restype = [C.c_int], None
        getattr(lib, ENTRY).argtypes, getattr(lib, ENTRY).restype = [C.c_int32], None
        self.settings = Settings()
        for i, (trip, recovery, trip_ticks, recovery_ticks) in enumerate(PROTECTIONS):
            self.settings.protection[i] = Setting(trip, recovery, trip_ticks, recovery_ticks)
        self.state = State()

    def fresh(self) -> "Gauge":
        self.lib.VGauge_PowerOn()
        self.state = State()
        return self

    def step(self, amps: float = 0.0, ticks: int = 1, volts: float = 3.7) -> None:
        for _ in range(ticks):
            pack, out = PackValues(volts, volts, amps, 25.0), State()
            self.lib.VGauge_Step(C.byref(self.settings), C.byref(pack), C.byref(self.state), C.byref(out), 100)
            self.state = out

    def read_word(self, command: int, before: int = 0xBEEF) -> tuple:
        value = C.c_uint16(before)
        return self.lib.VGauge_ReadWord(command, C.byref(value)), value.value

    def write_word(self, command: int, value: int) -> int:
        return self.lib.VGauge_WriteWord(command, value)

    def read_block(self, command: int) -> tuple:
        data, length = (C.c_uint8 * 32)(*([0xEE] * 32)), C.c_uint8(77)
        rc = self.lib.VGauge_ReadBlock(command, data, 32, C.byref(length))
        return rc, length.value, bytes(data)

    def status(self, command: int) -> int:
        rc, length, data = self.read_block(command)
        assert (rc, length) == (OK, 4)
        return int.from_bytes(data[:4], "little")

    def bus_lost(self, lost: bool, by_entry: bool = False) -> None:
        (getattr(self.lib, ENTRY) if by_entry else self.lib.VGauge_SetBusLost)(1 if lost else 0)

    @property
    def fets(self) -> tuple:
        return self.lib.VGauge_ChargeFetOn(), self.lib.VGauge_DischargeFetOn()

    @property
    def valid(self) -> int:
        return self.lib.VGauge_HasValidData()


@pytest.fixture(scope="module")
def gauge(tmp_path_factory) -> Gauge:
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root = tmp_path_factory.mktemp("virtual_gauge_bus")
    exports = root / "vgauge_bus.def"
    exports.write_text("LIBRARY vgauge_bus\nEXPORTS\n" + "".join(f"    {name}\n" for name in GAUGE_EXPORTS), encoding="ascii")
    r = db.build_dut([SIM / "virtual_gauge.c"], [SIM], root / "out", name="vgauge_bus", entry="VGauge_Step",
                     interface_header=None, def_file=exports)
    assert r.ok, (r.reason, r.log_tail)
    assert r.record["bus"] == {"entry": ENTRY} and set(GAUGE_EXPORTS) <= set(r.record["dll"]["exports"])
    return Gauge(r.dll)


# ----------------------------------------------------------------------------- the gauge
def test_while_the_bus_is_lost_no_transfer_is_acknowledged_and_nothing_written_arrives(gauge):
    g = gauge.fresh()
    g.step(ticks=3)
    assert g.read_word(VOLTAGE) == (OK, 11100) and g.status(SAFETY_STATUS) == 0 and g.fets == (1, 1)
    assert g.write_word(MANUFACTURER_ACCESS, MAC_EMSHUT_EXIT) == OK

    g.bus_lost(True)
    assert g.read_word(VOLTAGE) == (NO_ACKNOWLEDGE, 0xBEEF)                # the caller's value is not touched
    assert g.read_word(CURRENT) == (NO_ACKNOWLEDGE, 0xBEEF)
    assert g.read_block(SAFETY_STATUS) == (NO_ACKNOWLEDGE, 77, bytes([0xEE] * 32))
    assert g.read_block(OPERATION_STATUS)[0] == NO_ACKNOWLEDGE
    # the two words that switch both FETs off (emergency FET shutdown): neither arrives
    assert g.write_word(MANUFACTURER_ACCESS, MAC_MFC_ENABLE) == NO_ACKNOWLEDGE
    assert g.write_word(MANUFACTURER_ACCESS, MAC_MFC_FETS_OFF) == NO_ACKNOWLEDGE
    g.step(ticks=5)
    assert g.valid == 1 and g.fets == (1, 1)                              # the gauge measures and holds its FETs on
    assert g.read_word(VOLTAGE)[0] == NO_ACKNOWLEDGE                      # in every tick, not only the first

    g.bus_lost(False)
    assert g.read_word(VOLTAGE) == (OK, 11100)
    assert g.status(OPERATION_STATUS) & OP_EMSHUT == 0                    # nothing of the two words was kept
    assert g.write_word(MANUFACTURER_ACCESS, MAC_MFC_FETS_OFF) == OK and g.fets == (1, 1)   # the second word alone: no effect
    # with the bus there, the same two words do act
    assert g.write_word(MANUFACTURER_ACCESS, MAC_MFC_ENABLE) == OK and g.write_word(MANUFACTURER_ACCESS, MAC_MFC_FETS_OFF) == OK
    assert g.fets == (0, 0) and g.status(OPERATION_STATUS) & OP_EMSHUT
    assert g.write_word(MANUFACTURER_ACCESS, MAC_EMSHUT_EXIT) == OK and g.fets == (1, 1)


def test_the_gauge_still_protects_while_the_bus_is_lost(gauge):
    g = gauge.fresh()
    g.step(ticks=3)
    g.bus_lost(True)
    g.step(amps=-15.0, ticks=2)                                           # over-current in discharge, delay 3 ticks
    assert g.state.tripped[OCD] == 0 and g.fets == (1, 1)
    g.step(amps=-15.0)
    assert g.state.tripped[OCD] == 1 and g.fets == (1, 0) and g.valid == 1    # the gauge opened its discharge FET
    assert [g.state.tripped[i] for i in (COV, CUV, OCC, OT, UT)] == [0] * 5
    assert g.read_block(SAFETY_STATUS)[0] == NO_ACKNOWLEDGE and g.read_word(CURRENT)[0] == NO_ACKNOWLEDGE   # and the host cannot see it

    g.bus_lost(False)                                                     # the bus is back: the registers show what happened
    assert g.status(SAFETY_STATUS) == SAFETY_OCD1 and g.read_word(CURRENT) == (OK, (-15000) & 0xFFFF)

    g.bus_lost(True)                                                      # and the gauge recovers by itself, unseen again
    g.step(amps=0.0, ticks=2)
    assert g.state.tripped[OCD] == 1 and g.fets == (1, 0)
    g.step(amps=0.0)
    assert g.state.tripped[OCD] == 0 and g.fets == (1, 1)
    g.bus_lost(False)
    assert g.status(SAFETY_STATUS) == 0


def test_the_entry_of_the_platform_sets_the_same_level_and_a_power_on_gives_the_bus_back(gauge):
    g = gauge.fresh()
    g.step(ticks=2)
    g.bus_lost(True, by_entry=True)
    assert g.read_word(VOLTAGE)[0] == NO_ACKNOWLEDGE and g.write_word(MANUFACTURER_ACCESS, MAC_EMSHUT_EXIT) == NO_ACKNOWLEDGE
    g.bus_lost(False, by_entry=True)
    assert g.read_word(VOLTAGE) == (OK, 11100)
    getattr(g.lib, ENTRY)(7)                                              # any value that is not 0 takes the bus away
    assert g.read_word(VOLTAGE)[0] == NO_ACKNOWLEDGE
    g.bus_lost(False)                                                     # the entry and the call of a board model: one level
    assert g.read_word(VOLTAGE) == (OK, 11100)

    g.bus_lost(True)
    g.fresh()                                                             # a power-on: the bus is there again
    g.step()
    assert g.read_word(VOLTAGE) == (OK, 11100)


# ----------------------------------------------------------------------------- the entry and the builder
def test_the_fault_entry_has_a_table_of_its_own_and_the_optional_entries_are_as_they_were():
    assert list(db.OPTIONAL_ENTRIES) == ["reset", "command", "telemetry", "report"]
    assert list(db.FAULT_ENTRIES) == ["bus"] and db.FAULT_ENTRIES["bus"]["symbol"] == db.BUS_ENTRY == stepper.BUS_ENTRY == ENTRY
    entry = db.FAULT_ENTRIES["bus"]
    assert entry["form"] == f"void {ENTRY}(int32_t lost)" and entry["header"] == INTERFACE / "bms_dut_v2_bus.h"
    header = entry["header"].read_text(encoding="utf-8")
    assert f"void {ENTRY}(int32_t lost);" in header and "#ifndef BMS_DUT_V2_BUS_H" in header
    assert "bms_dut_v2.h" not in header                                   # an entry of its own: the contract header is not touched
    assert f"void {ENTRY}(int32_t lost);" in (SIM / "virtual_gauge.h").read_text(encoding="utf-8")
    assert tuple(int(x) for x in db.BUILDER_VERSION.split(".")) >= (1, 6, 0)


def test_what_the_sources_say_about_the_entry_without_a_build(tmp_path):
    smbus, native = (json.loads(p.read_text(encoding="utf-8")) for p in (SMBUS, NATIVE))
    assert db.fault_entries_defined([ROOT / s for s in smbus["sources"]], [ROOT / d for d in smbus["include_dirs"]]) == ["bus"]
    assert db.fault_entries_defined([ROOT / s for s in native["sources"]], [ROOT / d for d in native.get("include_dirs") or []]) == []
    # a file that compiles the gauge by including it, as the data flash file of a build does (bms_core.gauge_gg)
    flash = tmp_path / "gauge_flash.c"
    flash.write_text('#define VGAUGE_DESIGN_CAPACITY_MAH 10000L\n#include "virtual_gauge.c"\n', encoding="ascii")
    assert db.fault_entries_defined([flash], [SIM]) == ["bus"] and db.fault_entries_defined([flash], []) == []
    # a mention in a comment or a call is no definition, and another form is none either
    for text in (f"/* void {ENTRY}(int32_t lost) {{ }} */\n", f"void f(void) {{ {ENTRY}(1); }}\n", f"void {ENTRY}(void) {{ }}\n"):
        other = tmp_path / "other.c"
        other.write_text(text, encoding="ascii")
        assert db.fault_entries_defined([other]) == [], text
    assert db.fault_entries_defined([tmp_path / "missing.c"]) == []


@needs_msvc
def test_the_builder_exports_the_entry_of_a_dut_with_the_virtual_gauge_and_names_it_in_the_record(tmp_path):
    smbus, native = (json.loads(p.read_text(encoding="utf-8")) for p in (SMBUS, NATIVE))
    sources, includes = [ROOT / s for s in smbus["sources"]], [ROOT / d for d in smbus["include_dirs"]]
    r = db.build_dut(sources, includes, tmp_path / "example")
    assert r.ok, (r.reason, r.log_tail)
    assert r.record["bus"] == {"entry": ENTRY} and ENTRY in r.record["dll"]["exports"] and ENTRY in db.pe_info(r.dll)[1]
    listed = Path(r.record["def_file"]["path"]).read_text(encoding="ascii").split("EXPORTS", 1)[1].split()
    assert listed[0] == "bms_dut_step_v2" and listed[-1] == ENTRY and r.record["def_file"]["generated"] is True
    assert r.record["builder"]["version"] == db.BUILDER_VERSION
    fw = stepper.Firmware(r.dll, entry=smbus["entry"], thresholds=[0.0] * 12, delays=[1] * 12)
    assert fw.has_bus
    fw.bus_lost(True)
    fw.bus_lost(False)

    # the gauge compiled through a file that includes it: the entry is found in the included file
    flash = tmp_path / "gauge_flash.c"
    flash.write_text('#define VGAUGE_DESIGN_CAPACITY_MAH 10000L\n#include "virtual_gauge.c"\n', encoding="ascii")
    through = [flash if s.name == "virtual_gauge.c" else s for s in sources]
    assert flash in through
    r2 = db.build_dut(through, includes, tmp_path / "flash")
    assert r2.ok, (r2.reason, r2.log_tail)
    assert r2.record["bus"] == {"entry": ENTRY} and ENTRY in r2.record["dll"]["exports"]

    # a DUT without a bus: no entry, no block, and the engine finds none
    r3 = db.build_dut([ROOT / s for s in native["sources"]], [ROOT / d for d in native.get("include_dirs") or []], tmp_path / "native")
    assert r3.ok, (r3.reason, r3.log_tail)
    assert "bus" not in r3.record and ENTRY not in r3.record["dll"]["exports"]
    plain = stepper.Firmware(r3.dll, entry=native["entry"], thresholds=[0.0] * 12, delays=[1] * 12)
    assert not plain.has_bus
    plain.bus_lost(True)                                                  # nothing to call: no error


@needs_msvc
def test_an_entry_in_another_form_or_with_file_scope_is_an_interface_failure(tmp_path):
    native = json.loads(NATIVE.read_text(encoding="utf-8"))
    sources, includes = [ROOT / s for s in native["sources"]], [ROOT / d for d in native.get("include_dirs") or []]
    other_form = f"int g_bus_calls;\n\nvoid {ENTRY}(void)\n{{\n    g_bus_calls += 1;\n}}\n"
    file_scope = (f"#include <stdint.h>\n\nstatic int32_t s_lost;\n\nstatic void {ENTRY}(int32_t lost)\n{{\n    s_lost = lost;\n}}\n\n"
                  f"int32_t use_it(int32_t lost)\n{{\n    {ENTRY}(lost);\n    return s_lost;\n}}\n")
    for name, text, why in (
            ("other_form", other_form, f"the bus fault entry must be defined as 'void {ENTRY}(int32_t lost)' (bms_dut_v2_bus.h)"),
            ("file_scope", file_scope, f"{ENTRY} is defined static (file scope only), so the platform cannot call it")):
        extra = tmp_path / f"{name}.c"
        extra.write_text(text, encoding="ascii")
        r = db.build_dut([*sources, extra], includes, tmp_path / name)
        assert r.status == "interface_failed" and not r.ok and why in r.reason, (name, r.status, r.reason)
        assert r.dll is None or not Path(r.dll).exists()
