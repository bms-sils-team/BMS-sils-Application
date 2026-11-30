"""The platform part "virtual_afe" of a drafted adapter (bms_core/adapter_ai.py PLATFORM_PARTS, rules 11 and 14;
dut/parts/virtual_afe).

Firmware of a pack with an analog front end decides the protections itself and switches the FETs by writing to the
IC. The platform's virtual gauge is the wrong part for it, because the gauge decides and switches by itself. The
virtual AFE measures and obeys: it holds the measurement of each control period, the two FET requests its host wrote
and a new-measurement flag. It decides nothing and has no register map; the register front of the firmware's IC is
drafted on top of it. A draft builds with one of the two IC parts, never with both (the MCU-side parts of
2026-11-27, tests/python/test_adapter_sim_parts.py, may come with either).

No model is called and no firmware of a third party is used: the firmware and the IC are the made-up ones of the
part's own example (dut/parts/virtual_afe/example), with one line added that an MCU compiler lets pass and /W4 /WX
does not. The builds need MSVC.
"""

from __future__ import annotations

import ctypes
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build as db
from bms_core import tier_b
from bms_core.harness_a import DutConfig, DutDll, run_sequence

ROOT = Path(__file__).resolve().parents[2]
PART = ROOT / "dut" / "parts" / "virtual_afe"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")

API = ("VAfeCore_PowerOn", "VAfeCore_SetSeriesCells", "VAfeCore_SeriesCells", "VAfeCore_SetMeasurementPeriod",
       "VAfeCore_Measure", "VAfeCore_MeasurementValid", "VAfeCore_CellVoltageV", "VAfeCore_HighestCellVoltageV",
       "VAfeCore_LowestCellVoltageV", "VAfeCore_MeanCellVoltageV", "VAfeCore_StackVoltageV", "VAfeCore_CurrentA",
       "VAfeCore_TemperatureC", "VAfeCore_SetChargeFet", "VAfeCore_SetDischargeFet", "VAfeCore_ChargeFetOn",
       "VAfeCore_DischargeFetOn", "VAfeCore_NewMeasurement", "VAfeCore_ClearNewMeasurement", "VAfeCore_AlertPin",
       "VAfeCore_TimeMs", "VAfeCore_GetState", "VAfeCore_SetState")
# a helper of the made-up firmware with a conversion that an MCU compiler lets pass (MSVC C4244 at /W4)
FW_EXTRA = """
/* Not used by the protections. */
unsigned char Fw_Percent(float cell_v)
{
    unsigned char percent = (cell_v - 3.0f) * 100.0f;

    return percent;
}
"""
REGISTERS = [
    {"register": "0x00", "name": "STATUS", "kind": "status", "access": "read/write",
     "answered_from": "bit 0 DATA_READY: VAfeCore_NewMeasurement, cleared by a 1 written to it; bits 1 and 2 read 0",
     "source": "the comment of example_board.c"},
    {"register": "0x01", "name": "FET_CTRL", "kind": "control", "access": "read/write",
     "answered_from": "VAfeCore_SetChargeFet and VAfeCore_SetDischargeFet", "source": "the comment of example_board.c"},
    {"register": "0x10", "name": "CELL1", "kind": "measurement", "access": "read",
     "answered_from": "VAfeCore_CellVoltageV(1), 0.4 mV per count", "source": "the comment of example_board.c"},
]


class State(ctypes.Structure):
    _fields_ = [("valid", ctypes.c_int32), ("max_v", ctypes.c_float), ("min_v", ctypes.c_float),
                ("current_a", ctypes.c_float), ("temperature_c", ctypes.c_float), ("charge_on", ctypes.c_int32),
                ("discharge_on", ctypes.c_int32), ("new_measurement", ctypes.c_int32), ("since_ms", ctypes.c_uint32),
                ("time_ms", ctypes.c_uint32)]


class Canned:
    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def problem(self):
        return None

    def describe(self):
        return {"backend": "canned", "model": "none", "effort": None, "account": "none"}

    def draft(self, system, prompt, schema):
        self.prompts.append(prompt)
        return self.answers.pop(0), {"seconds": 0.0}


def _firmware(tmp_path: Path, extra: str = FW_EXTRA) -> Path:
    fw = tmp_path / "fw"
    fw.mkdir(parents=True)
    shutil.copyfile(PART / "example" / "example_fw.h", fw / "example_fw.h")
    text = (PART / "example" / "example_fw.c").read_text(encoding="ascii")
    (fw / "example_fw.c").write_text(text + extra, encoding="ascii", newline="\n")
    return fw


def _draft(**over) -> dict:
    item = {"contract": "x", "firmware": "y", "how": "z"}
    draft = {
        "summary": "The firmware reads an invented AFE over I2C and decides over- and under-voltage itself; the adapter "
                   "builds with the platform's virtual AFE and adds the register front of that IC.",
        "mapping": {"step": "VAfeCore_Measure, then Fw_Poll.", "inputs": [item], "outputs": [item], "configuration": [item],
                    "state": "The state of the firmware and of the part; the reset entry powers both on.",
                    "stand_ins": [], "excluded_sources": [], "gauge_registers": [dict(r) for r in REGISTERS],
                    "gauge_settings": [], "assumptions": [],
                    "open_questions": ["STATUS bits 1 and 2 (comparators of the IC) read 0: not modelled"]},
        "files": [{"path": "sils/xm4_board.c", "purpose": "the register front, the board functions and the contract entry",
                   "content": (PART / "example" / "example_board.c").read_text(encoding="ascii")}],
        "platform_parts": ["virtual_afe"],
    }
    draft.update(over)
    return draft


# --------------------------------------------------------------------------------------------- the request, the check
def test_the_request_offers_both_parts_and_says_which_fits(tmp_path):
    prompt = aa.build_prompt(_firmware(tmp_path), None)
    rules = " ".join(aa.RULES.split())
    assert sorted(aa.PLATFORM_PARTS) == ["gauge_smbus", "sim_can", "sim_i2c", "sim_mcu", "sim_serial", "virtual_afe",
                                         "virtual_gauge"]
    assert sorted(n for n, p in aa.PLATFORM_PARTS.items() if p["kind"] == "ic") == ["virtual_afe", "virtual_gauge"]
    assert aa.DRAFT_SCHEMA["properties"]["platform_parts"]["items"]["enum"] == ["gauge_smbus", "sim_can", "sim_i2c", "sim_mcu",
                                                                                "sim_serial", "virtual_afe", "virtual_gauge"]
    for name in ("virtual_gauge", "virtual_afe"):
        part = aa.PLATFORM_PARTS[name]
        assert f'Platform part "{name}" ({part["title"]}): {part["about"]}' in prompt
        header = next(f for f in part["files"] if f.endswith(".h"))
        assert (ROOT / header).read_text(encoding="utf-8").rstrip() in prompt
        assert (ROOT / part["example"]).read_text(encoding="utf-8").rstrip() in prompt
        assert f"(an example, not for this firmware; {part['example_note']}):" in prompt
        assert all((ROOT / f).is_file() for f in part["files"])
    # the source of a part is not sent: an adapter builds with it, it does not copy it
    assert "----- BEGIN virtual_afe_core.c -----" not in prompt and "static VAfeCoreState s;" not in prompt
    # rule 11: one part at most, and who decides the protections says which
    assert "There are two parts for that IC, and an adapter builds with one of them at most." in rules
    assert ("the firmware reads a gauge IC and leaves the channel protections and the FETs to that IC: "
            '"virtual_gauge"') in rules
    assert ("the firmware reads the measurements of an analog front end (AFE, a battery monitor IC), compares them with "
            'its own limits and switches the FETs by writing to that IC: "virtual_afe"') in rules
    assert 'The part "virtual_gauge". When the firmware reads a gauge IC over SMBus or I2C' in rules
    assert 'The part "virtual_afe". When the firmware reads cell voltages, a current or a temperature from an AFE' in rules
    assert ("It decides nothing: it has no threshold, no delay and no protection, and the protections that such an IC has "
            "in hardware are not modelled.") in rules
    assert "Without such an IC in the firmware, name neither of the two." in rules
    # rule 14: the register front of an AFE translates, and a protection bit of the IC is never computed
    assert "The register front of an AFE." in rules
    assert ("the part models no protection of the IC, and the adapter computes no such bit from a measurement, a "
            "threshold or a count") in rules
    assert "Without a document for the AFE, write no register front from memory" in rules
    about = aa.PLATFORM_PARTS["virtual_afe"]["about"]
    assert "It decides nothing" in about and "the protections that such an IC has in hardware are not modelled" in about
    header = (PART / "virtual_afe_core.h").read_text(encoding="ascii")
    for call in API:
        assert f"{call}(" in header, call
    for call in ("VAfeCore_Measure", "VAfeCore_SetSeriesCells", "VAfeCore_SetMeasurementPeriod", "VAfeCore_SetChargeFet",
                 "VAfeCore_SetDischargeFet", "VAfeCore_ChargeFetOn", "VAfeCore_DischargeFetOn", "VAfeCore_NewMeasurement",
                 "VAfeCore_ClearNewMeasurement", "VAfeCore_AlertPin", "VAfeCore_MeasurementValid"):
        assert call in rules, call
    said = " ".join(header.replace(" * ", " ").split())
    assert "The part measures and obeys. It decides nothing:" in said
    assert "(over-voltage, under-voltage, over-current, short circuit) are NOT modelled" in said


def test_a_draft_builds_with_one_part_and_a_status_register_needs_one(tmp_path):
    fw = aa.collect_sources(_firmware(tmp_path))
    assert aa.check_draft(_draft(), fw) is None
    both = aa.check_draft(_draft(platform_parts=["virtual_gauge", "virtual_afe"]), fw)
    assert both.startswith('The answer names the platform parts "virtual_afe" and "virtual_gauge"; an adapter builds '
                           "with one part at most (rule 11)")
    # a status register (the data-ready bit, the FET bits) needs the state of a part behind it
    alone = aa.check_draft(_draft(platform_parts=[]), fw)
    assert 'does not build with the platform part "virtual_gauge" (for a gauge IC) or "virtual_afe"' in alone
    assert "(rules 11 and 14)" in alone
    measuring = _draft(platform_parts=[])
    measuring["mapping"]["gauge_registers"] = [r for r in REGISTERS if r["kind"] != "status"]
    assert aa.check_draft(measuring, fw) is None
    # the files of the part are the platform's: a draft adds none with their names
    own = _draft()
    own["files"].append({"path": "sils/virtual_afe_core.c", "purpose": "a part of my own", "content": "int my_own_part;\n"})
    assert "is that of a file of the platform part 'virtual_afe', which the platform adds itself (rule 11)" in aa.check_draft(own, fw)
    clash = fw + [{"path": "drivers/virtual_afe_core.h", "kind": "h", "bytes": 1, "sha256": "0", "text": ""}]
    assert "cannot be built with this firmware: the firmware has a file named virtual_afe_core.h too" in aa.check_draft(_draft(), clash)
    assert aa.platform_part_names(_draft()) == ["virtual_afe"]


# --------------------------------------------------------------------------------------------- the part itself
@pytest.fixture(scope="module")
def part(tmp_path_factory):
    """The two files of the part as a DLL of their own, so that a test can call the part directly."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("afe_part")
    exports = tmp / "vafe_core.def"
    exports.write_text("LIBRARY vafe_core\nEXPORTS\n" + "".join(f"    {name}\n" for name in API), encoding="ascii", newline="\n")
    built = db.build_dut([PART / "virtual_afe_core.c"], [PART], tmp / "out", name="vafe_core", entry="VAfeCore_Measure",
                         interface_header=None, def_file=exports)
    assert built.ok, built.reason
    lib = ctypes.CDLL(str(built.dll))
    lib.VAfeCore_Measure.argtypes = [ctypes.c_float] * 4 + [ctypes.c_uint32]
    for name in ("VAfeCore_PowerOn", "VAfeCore_Measure", "VAfeCore_SetSeriesCells", "VAfeCore_SetMeasurementPeriod",
                 "VAfeCore_SetChargeFet", "VAfeCore_SetDischargeFet", "VAfeCore_ClearNewMeasurement", "VAfeCore_GetState",
                 "VAfeCore_SetState"):
        getattr(lib, name).restype = None
    for name in ("VAfeCore_CellVoltageV", "VAfeCore_HighestCellVoltageV", "VAfeCore_LowestCellVoltageV",
                 "VAfeCore_MeanCellVoltageV", "VAfeCore_StackVoltageV", "VAfeCore_CurrentA", "VAfeCore_TemperatureC"):
        getattr(lib, name).restype = ctypes.c_float
    lib.VAfeCore_CellVoltageV.argtypes = [ctypes.c_uint32]
    lib.VAfeCore_SetSeriesCells.argtypes = lib.VAfeCore_SetMeasurementPeriod.argtypes = [ctypes.c_uint32]
    lib.VAfeCore_SeriesCells.restype = lib.VAfeCore_TimeMs.restype = ctypes.c_uint32
    lib.VAfeCore_GetState.argtypes = lib.VAfeCore_SetState.argtypes = [ctypes.POINTER(State)]
    yield lib
    handle = lib._handle
    del lib
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
    kernel32.FreeLibrary(handle)


def _fresh(lib, cells: int = 3, period_ms: int = 0) -> None:
    lib.VAfeCore_SetSeriesCells(cells)
    lib.VAfeCore_SetMeasurementPeriod(period_ms)
    lib.VAfeCore_PowerOn()


def test_the_part_holds_one_measurement_in_si_units(part):
    _fresh(part)
    assert part.VAfeCore_SeriesCells() == 3 and part.VAfeCore_MeasurementValid() == 0
    assert [part.VAfeCore_CellVoltageV(c) for c in (1, 2, 3)] == [0.0, 0.0, 0.0] and part.VAfeCore_StackVoltageV() == 0.0
    part.VAfeCore_Measure(4.1, 3.9, -2.5, 25.0, 100)
    f = np.float32
    assert part.VAfeCore_MeasurementValid() == 1 and part.VAfeCore_TimeMs() == 100
    # cell 1 the highest, cell 2 the lowest, every further cell their mean, a cell the pack does not have 0
    assert [part.VAfeCore_CellVoltageV(c) for c in (0, 1, 2, 3, 4)] == [0.0, f(4.1), f(3.9), f(4.0), 0.0]
    assert (part.VAfeCore_HighestCellVoltageV(), part.VAfeCore_LowestCellVoltageV(), part.VAfeCore_MeanCellVoltageV()) == \
        (f(4.1), f(3.9), f(4.0))
    assert part.VAfeCore_StackVoltageV() == pytest.approx(12.0, abs=1e-5)
    assert part.VAfeCore_CurrentA() == f(-2.5) and part.VAfeCore_TemperatureC() == f(25.0)
    for cells, stack in ((4, 16.0), (2, 8.0), (1, 4.1), (32, 128.0)):
        part.VAfeCore_SetSeriesCells(cells)
        assert part.VAfeCore_SeriesCells() == cells and part.VAfeCore_StackVoltageV() == pytest.approx(stack, abs=1e-4)
    for ignored in (0, 33, 1000):                       # another number is not taken
        part.VAfeCore_SetSeriesCells(ignored)
        assert part.VAfeCore_SeriesCells() == 32
    assert part.VAfeCore_CellVoltageV(32) == f(4.0) and part.VAfeCore_CellVoltageV(33) == 0.0


def test_a_measurement_that_is_not_valid_is_not_held_and_changes_no_fet(part):
    _fresh(part)
    part.VAfeCore_Measure(4.0, 3.8, 1.0, 20.0, 100)
    part.VAfeCore_SetChargeFet(1)
    part.VAfeCore_SetDischargeFet(1)
    part.VAfeCore_ClearNewMeasurement()
    for bad in ((math.nan, 3.8, 1.0, 20.0), (4.0, math.inf, 1.0, 20.0), (4.0, 3.8, math.nan, 20.0), (4.0, 3.8, 1.0, math.nan),
                (-0.1, -0.2, 1.0, 20.0), (3.7, 3.8, 1.0, 20.0), (4.0, 3.8, 1.0, 200.5), (4.0, 3.8, 1.0, -100.5)):
        part.VAfeCore_Measure(*bad, 100)
        assert part.VAfeCore_MeasurementValid() == 0, bad
        assert (part.VAfeCore_HighestCellVoltageV(), part.VAfeCore_CurrentA()) == (np.float32(4.0), np.float32(1.0)), bad
        assert part.VAfeCore_NewMeasurement() == 0 and part.VAfeCore_AlertPin() == 0, bad
        # the part decides nothing: the FET requests stay what the host wrote
        assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (1, 1), bad
    for edge in ((4.0, 3.8, 1.0, 200.0), (4.0, 3.8, 1.0, -100.0), (0.0, 0.0, 0.0, 0.0), (9.9, 9.9, 500.0, 25.0)):
        part.VAfeCore_Measure(*edge, 100)
        assert part.VAfeCore_MeasurementValid() == 1, edge     # no limit of a protection: 9.9 V is a measurement
    assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (1, 1)


def test_the_fet_pins_are_the_requests_of_the_host(part):
    _fresh(part)
    assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (0, 0)      # off after a power-on
    part.VAfeCore_SetChargeFet(1)
    assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (1, 0)
    part.VAfeCore_SetDischargeFet(7)                                                 # another value than 0 is on
    part.VAfeCore_SetChargeFet(0)
    assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (0, 1)
    part.VAfeCore_Measure(9.9, 0.1, 900.0, 150.0, 100)                               # no measurement changes them
    assert (part.VAfeCore_ChargeFetOn(), part.VAfeCore_DischargeFetOn()) == (0, 1)


def test_the_new_measurement_flag_follows_the_period_of_the_ic_and_the_host_clears_it(part):
    _fresh(part, period_ms=0)                           # 0: every control period
    assert part.VAfeCore_NewMeasurement() == 0
    part.VAfeCore_Measure(4.0, 3.8, 0.0, 25.0, 100)
    assert part.VAfeCore_NewMeasurement() == 1 and part.VAfeCore_AlertPin() == 1
    part.VAfeCore_Measure(4.0, 3.8, 0.0, 25.0, 100)     # it stays set until the host clears it
    assert part.VAfeCore_NewMeasurement() == 1
    part.VAfeCore_ClearNewMeasurement()
    assert part.VAfeCore_NewMeasurement() == 0 and part.VAfeCore_AlertPin() == 0
    _fresh(part, period_ms=250)                         # an IC that converts every 250 ms, a control period of 100 ms
    set_on = []
    for tick in range(1, 13):
        part.VAfeCore_Measure(4.0, 3.8, 0.0, 25.0, 100)
        if part.VAfeCore_NewMeasurement():
            set_on.append(tick)
            part.VAfeCore_ClearNewMeasurement()
    assert set_on == [3, 5, 8, 10]                      # at or after 250, 500, 750 and 1000 ms: the time left over counts
    _fresh(part, period_ms=250)
    for _ in range(4):                                  # no valid measurement for 400 ms: no flag, the time counts
        part.VAfeCore_Measure(math.nan, 3.8, 0.0, 25.0, 100)
    assert part.VAfeCore_NewMeasurement() == 0 and part.VAfeCore_TimeMs() == 400
    part.VAfeCore_Measure(4.0, 3.8, 0.0, 25.0, 100)     # the first valid one after the end of a period sets it
    assert part.VAfeCore_NewMeasurement() == 1


def test_a_power_on_resets_the_state_and_keeps_the_wiring_and_the_state_can_be_put_back(part):
    _fresh(part, cells=4, period_ms=250)
    part.VAfeCore_Measure(4.0, 3.8, 2.0, 30.0, 300)
    part.VAfeCore_SetChargeFet(1)
    kept = State()
    part.VAfeCore_GetState(ctypes.byref(kept))
    assert (kept.valid, kept.charge_on, kept.discharge_on, kept.new_measurement, kept.since_ms, kept.time_ms) == (1, 1, 0, 1, 50, 300)
    assert (kept.max_v, kept.min_v, kept.current_a, kept.temperature_c) == tuple(np.float32(x) for x in (4.0, 3.8, 2.0, 30.0))
    part.VAfeCore_PowerOn()
    assert part.VAfeCore_SeriesCells() == 4             # the wiring of the board stays
    assert (part.VAfeCore_MeasurementValid(), part.VAfeCore_ChargeFetOn(), part.VAfeCore_NewMeasurement(), part.VAfeCore_TimeMs()) == (0, 0, 0, 0)
    assert part.VAfeCore_StackVoltageV() == 0.0
    part.VAfeCore_Measure(4.0, 3.8, 0.0, 25.0, 100)     # and so does the period: no flag after 100 ms of 250
    assert part.VAfeCore_NewMeasurement() == 0
    part.VAfeCore_SetState(ctypes.byref(kept))          # an adapter that ran the start-up of its firmware again
    after = State()
    part.VAfeCore_GetState(ctypes.byref(after))
    assert bytes(after) == bytes(kept) and part.VAfeCore_ChargeFetOn() == 1 and part.VAfeCore_AlertPin() == 1
    part.VAfeCore_GetState(None)                        # no pointer: nothing happens
    part.VAfeCore_SetState(None)
    assert part.VAfeCore_TimeMs() == 300


def test_the_part_holds_no_threshold_and_no_delay():
    """What a reader can check in the text: the part compares a measured value only with the bounds of a valid input,
    takes no threshold and no delay, and assigns a FET request only in its two setters and in the power-on (an
    adapter that puts a kept state back copies the whole state)."""
    source = (PART / "virtual_afe_core.c").read_text(encoding="ascii")
    code = aa._without_comments(source)
    for word in ("threshold", "delay", "trip", "recovery", "protect"):
        assert word not in code.lower(), word
    writes = [ln.strip() for ln in code.splitlines() if "charge_on =" in ln or "discharge_on =" in ln]
    assert writes == ["s.charge_on = 0;", "s.discharge_on = 0;", "s.charge_on = (on != 0) ? 1 : 0;",
                      "s.discharge_on = (on != 0) ? 1 : 0;"]
    assert "#pragma" not in source and source.isascii() and "\r" not in source
    board = (PART / "example" / "example_board.c").read_text(encoding="ascii")
    assert aa.check_draft(_draft(), []) is None and "This file holds no protection logic." in board
    # the scan for lines to read first finds the check of the pointers of the contract and nothing else
    items = aa.review_items([{"path": "sils/xm4_board.c", "content": board}])
    assert [it["text"] for it in items] == ["if (thresholds == NULL || delays == NULL || count_in == NULL ||"]


# --------------------------------------------------------------------------------------------- a draft with the part
@pytest.fixture(scope="module")
def drafted(tmp_path_factory):
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("afe_draft")
    fw = _firmware(tmp)
    record = aa.draft_adapter(fw, tmp / "work", Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built", record["reason"]
    return fw, tmp / "work", record


@needs_msvc
def test_the_part_is_copied_and_compiled_and_the_firmware_is_built_as_it_is(drafted):
    fw, work, record = drafted
    # alone the firmware stays under the platform rule: its own warning stops the build
    plain = record["firmware"]["plain_build"]
    assert plain["status"] == "build_failed" and "example_fw.c" in plain["reason"] and "C4244" in plain["reason"]
    (part,) = record["draft"]["platform_parts"]
    assert part["name"] == "virtual_afe" and [f["path"] for f in part["files"]] == ["virtual_afe_core.h", "virtual_afe_core.c"]
    for f in part["files"]:
        data = (work / "platform" / f["path"]).read_bytes()
        assert data == (ROOT / f["from"]).read_bytes() and f["sha256"] == aa._sha256(data)
    assert aa.uses_virtual_afe(record) and not aa.uses_virtual_gauge(record)
    sources = [Path(s).as_posix() for s in record["build"]["sources"]]
    assert sources[0].endswith("fw/example_fw.c") and sources[-1].endswith("work/platform/virtual_afe_core.c")
    # with its adapter the firmware is compiled as it is: its warning is counted, in the build record and in the record
    build_record = json.loads((work / "draft_build" / "build_record.json").read_text(encoding="utf-8"))
    block = build_record["warn_only"]
    assert block["folder"] == fw.as_posix() and block["sources"] == [(fw / "example_fw.c").as_posix()]
    assert block["warnings"] == 1 and block["by_code"] == {"C4244": 1}
    kept = record["build"]["firmware_warnings"]
    assert kept["warnings"] == 1 and kept["by_code"] == {"C4244": 1} and kept["read_first"] == {}
    assert kept["by_file"] == [{"path": (fw / "example_fw.c").as_posix(), "warnings": 1, "by_code": {"C4244": 1}}]
    assert kept["note"] == aa.firmware_warnings_note(record) == db.warn_only_note(build_record)
    assert kept["note"].startswith("The firmware's own files gave 1 compiler warning (C4244 x1; example_fw.c 1).")
    assert aa.own_folder(fw, work) == fw and aa.own_folder(fw, fw / "work") is None
    assert aa.changes_since_draft(work) == []


@needs_msvc
def test_a_drafted_file_with_a_warning_still_gives_no_draft(tmp_path):
    board = (PART / "example" / "example_board.c").read_text(encoding="ascii")
    warned = board.replace("    return VAfeCore_AlertPin();\n", "    unsigned char level = VAfeCore_AlertPin() * 1.0;\n\n    return level;\n")
    assert warned != board
    files = [{"path": "sils/xm4_board.c", "purpose": "the board", "content": warned}]
    record = aa.draft_adapter(_firmware(tmp_path), tmp_path / "work", Canned([_draft(files=files)]), consent=True, max_attempts=1)
    assert record["status"] == "no_draft" and record["build"] is None
    assert "xm4_board.c" in record["reason"] and "(treated as error)" in record["reason"]


@needs_msvc
def test_the_approved_build_runs_the_firmware_and_the_closed_loop_builds_it_the_same_way(drafted, tmp_path, monkeypatch, capsys):
    _fw, work, _record = drafted
    record, built = aa.approve_build(work, "a person", out_dir=tmp_path / "build")
    assert record["status"] == "approved" and built.ok
    assert record["build"]["firmware_warnings"]["warnings"] == 1 and built.record["warn_only"]["warnings"] == 1
    # the firmware decides: over-voltage for three conversions switches the charge FET off through the IC
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    cov, cov_ticks = params["thresholds"][0], params["delays"][0]
    rows = [[cov - 0.3, cov - 0.4, 0.0, 25.0]] * 3 + [[cov + 0.01, cov - 0.4, 1.0, 25.0]] * (cov_ticks + 2)
    log = run_sequence(DutDll(built.dll, entry="step", interface="v2"), cfg, np.asarray(rows, dtype=np.float64))
    assert list(log["charge_enable"][:3]) == [1, 1, 1] and list(log["discharge_enable"]) == [1] * len(rows)
    first_off = int(np.argmin(log["charge_enable"]))
    assert first_off == 3 + cov_ticks - 1 and list(log["charge_enable"][first_off:]) == [0] * (len(rows) - first_off)
    assert int(log["fault_mask"][first_off]) == 1 and int(log["trip_cov"][first_off]) == 1
    assert int(log["trip_occ"].max()) == 0 and int(log["trip_ot"].max()) == 0      # channels this firmware does not have
    # the closed loop: the descriptor carries no word of the rule; the adapter record vouches for the firmware folder
    desc = json.loads((tmp_path / "build" / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert sorted(desc) == ["_comment", "entry", "include_dirs", "name", "sources"]
    folder = aa.warn_only_folder(desc["sources"])
    assert folder == record["firmware"]["folder"] == tier_b.adapter_firmware_folder(desc["sources"])
    monkeypatch.setattr(tier_b, "_HOST_CHECKS", {})
    pf = tier_b.preflight_dut(desc, params=params)
    assert pf.problem is None and pf.host_build["status"] == "ok", pf.host_build
    assert pf.host_build["record"]["warn_only"]["warnings"] == 1 and pf.interface_verified is True
    # a report and the command line say what was built with what
    reported = aa.report_note({"dll": str(built.dll), "dll_sha256": record["build"]["dll_sha256"], "sources": None})
    assert "platform parts virtual_afe; a register front of 3 register(s) of an AFE" in reported
    assert "1 compiler warning(s) in the firmware's own files, which the build of an adapter counts and does not refuse" in reported
    from bms_core.cli import _print_adapter_record, _print_internal_state_note
    capsys.readouterr()
    _print_adapter_record(record, work)
    _print_internal_state_note(built.record, "host")
    out = capsys.readouterr().out
    assert "The virtual AFE measures and obeys" in out and "are not modelled" in out
    assert "register front of an AFE (rule 14): 3 register(s); read each against the document it names" in out
    assert out.count("The firmware's own files gave 1 compiler warning (C4244 x1; example_fw.c 1).") == 2
    # a gauge export has nothing to act on in this adapter
    with pytest.raises(aa.AdapterError, match="does not build with the virtual gauge of the platform"):
        aa.gauge_build(work, lambda header: {})


@needs_msvc
def test_firmware_without_a_warning_keeps_the_record_keys_it_had(tmp_path):
    record = aa.draft_adapter(_firmware(tmp_path, extra=""), tmp_path / "work", Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built", record["reason"]
    assert list(record["build"]) == ["status", "dll", "dll_sha256", "dll_path", "sources", "include_dirs", "folder",
                                     "internal_state"]
    assert aa.firmware_warnings_note(record) is None
    assert "The virtual AFE measures and obeys" in aa.parts_note(record) and aa.register_front_of(record) == "an AFE"
    assert aa.parts_note({"draft": {"platform_parts": []}}) is None and aa.register_front_of(None) == "a gauge IC"
