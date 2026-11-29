"""The data flash of the virtual gauge in a build (bms_core/gauge_gg.py: flash_constants, flash_source;
bms_core/adapter_ai.py: gauge_build; the commands gauge-config and adapter-gauge).

The thresholds and delays of the six protections reach the gauge with every tick, as the DUT configuration. Everything
else the virtual gauge has of a data flash (the flags FD, FC, TD and TC, the charge termination, the permanent failures
SUV and SOV, the shutdown by command, the cell count, the design capacity, the shutdown voltage) is a build constant of
its header. A data flash export of the gauge (.gg.csv) sets those through one written C file: it defines the constants
the export has a row for and includes virtual_gauge.c, and in the list of sources of a build it takes the place of
virtual_gauge.c. Neither the virtual gauge nor the contract nor the builder changes for it. Expectations:

* the table of the mapping and the header agree: every constant an export can set is a constant of the header, the
  header has no other constant except the three that no export row stands for, and the items come in its order;
* every row is read in the unit and inside the range the manual gives for its parameter (SLUUCP8A, chapter 17), a
  word in hexadecimal digits; anything else is refused with one sentence that names the line, never converted;
* a constant the file has no row for keeps the value of the header and the written file does not name it;
* the cell count is the two bits [CC1, CC0] of DA Configuration plus one, [CHGFET] is bit 5 of FET Options, and the
  one switch of the two permanent failure checks is 1 only when Mfg Status init [PF_EN] and both [SUV] and [SOV] of
  Enabled PF A are set; what the file sets besides and the gauge does not have is named;
* the written file is ASCII with LF, the same text for the same export and gauge, and no name of a file can end its
  comment;
* a gauge built with the written file does what the values say (the capacity and the cell count in its registers, the
  two times of the shutdown, the permanent failure, the flags, the CHG FET at a charge termination), and on a long
  random sequence it answers byte for byte as a gauge built with the same values as compiler definitions, and not as
  the gauge of the header;
* an approved adapter that builds with the virtual gauge is built again with the data flash: the record of the work
  folder and the approval stay, the build has its own record that names the data flash, and the firmware behind the
  contract entry sees the gauge of the file. An adapter that is not approved, has no virtual gauge or whose files
  changed is refused, and so is an export with a row that cannot be used. A new draft removes these builds;
* gauge-config writes the file with a descriptor of the shipped example that builds, and adapter-gauge builds an
  approved adapter with the data flash and ends with 2 for one that is not approved.

Builds need MSVC x64 (found with vswhere or BMS_VCVARS64).
"""

from __future__ import annotations

import ctypes as C
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from bms_core import adapter_ai as aa
from bms_core import dut_build as db
from bms_core import gauge_gg as g
from bms_core.cli import main
from test_adapter_platform_parts import Canned, _draft, _firmware
from test_virtual_gauge_registers import (DA_STATUS_1, FC, FETS_ON, FULL_CHARGE_CAPACITY, GAUGING_STATUS, M50T, MAC_SHUTDOWN,
                                          ONE_PERCENT_A, ONE_PERCENT_MS, OP_PF, OP_SDM, OP_XCHG, OP_XDSG, OPERATION_STATUS,
                                          PF_STATUS, PF_SUV, PROBE, REMAINING_CAPACITY, RSOC, SAFETY_STATUS, SIM, TC, TD, DSG,
                                          VOLTAGE, Gauge, _build)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
HEADER = ROOT / g.VIRTUAL_GAUGE_HEADER
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
TOP = ("* Texas Instruments Data Flash File\n"
       "* Field Order: Class name, Subclass name, Parameter name, Parameter Value, Display Units\n")
#: an export as the tool of the manufacturer writes its rows, with values that are not those of the header: 4 cells,
#: a pack of 9720 mAh, both permanent failure checks on with SUV at 3000 mV for 2 s, [TD] at 10 % and 12 %, a charge
#: termination below 150 mA, the CHG FET left on at [TC], and a shutdown that opens the FETs after 2 s and ends at 5 s
ROWS = (
    ("Settings", "Configuration", "FET Options", "0000", "hex"),
    ("Settings", "Configuration", "DA Configuration", "0013", "hex"),
    ("Settings", "Permanent Failure", "Enabled PF A", "03", "hex"),
    ("Settings", "Manufacturing", "Mfg Status init", "0058", "hex"),
    ("Advanced Charge Algorithm", "Termination Config", "Charge Term Taper Current", "150", "mA"),
    ("Power", "Ship", "FET Off Time", "2", "s"),
    ("Power", "Ship", "Delay", "5", "s"),
    ("Permanent Fail", "SUV", "Threshold", "3000", "mV"),
    ("Permanent Fail", "SUV", "Delay", "2", "s"),
    ("Gas Gauging", "Design", "Design Capacity mAh", "9720", "mAh"),
    ("Gas Gauging", "TD", "Set % RSOC Threshold", "10", "%"),
    ("Gas Gauging", "TD", "Clear % RSOC Threshold", "12", "%"),
)
#: what ROWS stand for, as the written file defines it
DEFINES = {
    "VGAUGE_DESIGN_CAPACITY_MAH": "9720L", "VGAUGE_SERIES_CELLS": "4U", "VGAUGE_PF_ENABLE": "1",
    "VGAUGE_SUV_THRESHOLD_MV": "3000U", "VGAUGE_SUV_DELAY_S": "2U",
    "VGAUGE_TD_SET_RSOC_PCT": "10U", "VGAUGE_TD_CLEAR_RSOC_PCT": "12U",
    "VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA": "150", "VGAUGE_FET_OPTIONS_CHGFET": "0",
    "VGAUGE_SHIP_FET_OFF_TIME_S": "2U", "VGAUGE_SHIP_DELAY_S": "5U",
}


def _gg(rows=ROWS, name: str = "pack.gg.csv") -> dict:
    """A parsed export with these rows (class, subclass, parameter, value, unit)."""
    text = TOP + "".join(f'"{c}","{s}","{n}","{v}","{u}"\n' for c, s, n, v, u in rows)
    return {**g.parse_gg(text), "file": name, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def _with(*changed) -> dict:
    """ROWS with rows replaced or added: _with(("Power", "Ship", "Delay", "300", "s"))."""
    keys = {r[:3] for r in changed}
    return _gg(tuple(r for r in ROWS if r[:3] not in keys) + tuple(changed))


def _item(flash: dict, constant: str) -> dict:
    return next(i for i in flash["items"] if i["constant"] == constant)


# ------------------------------------------------------------------------------------------- the mapping and the header
def test_the_mapping_and_the_header_name_the_same_constants():
    in_header = g.header_constants()
    mapped = set(g.FLASH_NUMBERS) | set(g.FLASH_FROM_WORDS)
    assert len(g.FLASH_NUMBERS) == 28 and len(g.FLASH_FROM_WORDS) == 5 and not set(g.FLASH_NUMBERS) & set(g.FLASH_FROM_WORDS)
    assert mapped | set(g.FLASH_NOT_IN_FILE) == set(in_header), "a constant of the header that no table knows, or the reverse"
    assert not mapped & set(g.FLASH_NOT_IN_FILE)
    flash = g.flash_constants(g.read_gg(EXAMPLE))
    assert [i["constant"] for i in flash["items"]] == [c for c in in_header if c in mapped]         # the order of the header
    assert in_header["VGAUGE_DESIGN_CAPACITY_MAH"] == {"literal": "19440L", "value": 19440, "suffix": "L", "hex": False}
    assert in_header["VGAUGE_SOC_FLAG_CONFIG_A"] == {"literal": "0x0C8CU", "value": 0x0C8C, "suffix": "U", "hex": True}
    # the words the constants are read from are the words the mapping reads
    assert {w for words, _what, _unit in g.FLASH_FROM_WORDS.values() for w in words} == set(g.FLASH_WORDS)


def test_the_test_file_of_the_example_leaves_the_gauge_of_the_header():
    flash = g.flash_constants(g.read_gg(EXAMPLE))
    assert flash["schema"] == "bms_sils.gauge_flash/1" and flash["file"] == "m50t_3s4p_test.gg.csv"
    assert flash["defines"] == {"VGAUGE_DESIGN_CAPACITY_MAH": "19440L", "VGAUGE_SHUTDOWN_VOLTAGE_MV": "2700U"}
    assert (flash["from_file"], flash["from_header"], flash["notes"]) == (2, 31, [])
    assert all(i["value"] == i["header"] for i in flash["items"])
    assert flash["header"] == g.VIRTUAL_GAUGE_HEADER and flash["not_in_file"] == list(g.FLASH_NOT_IN_FILE)
    assert flash["header_sha256"] == hashlib.sha256(HEADER.read_bytes()).hexdigest()
    assert flash["source_sha256"] == hashlib.sha256(HEADER.with_name("virtual_gauge.c").read_bytes()).hexdigest()


def test_the_rows_of_an_export_become_the_constants():
    flash = g.flash_constants(_gg())
    assert flash["defines"] == DEFINES and list(flash["defines"]) == [i["constant"] for i in flash["items"] if i["source"] == "data flash"]
    assert (flash["from_file"], flash["from_header"]) == (11, 22) and flash["notes"] == []
    cells = _item(flash, "VGAUGE_SERIES_CELLS")
    assert (cells["value"], cells["header"], cells["unit"], cells["source"]) == (4, 3, "cells", "data flash")
    assert cells["rows"] == [{"class": "Settings", "subclass": "Configuration", "name": "DA Configuration", "value": "0013",
                              "unit": "hex", "line": 4}]
    assert "VGauge_SetSeriesCells" in cells["note"]
    pf = _item(flash, "VGAUGE_PF_ENABLE")
    assert pf["value"] == 1 and [r["name"] for r in pf["rows"]] == ["Mfg Status init", "Enabled PF A"]
    taper = _item(flash, "VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA")
    assert (taper["value"], taper["header"], taper["unit"]) == (150, 250, "mA") and taper["rows"][0]["class"] == "Advanced Charge Algorithm"
    kept = _item(flash, "VGAUGE_SOV_THRESHOLD_MV")
    assert (kept["value"], kept["source"], kept["rows"], kept["note"]) == (4500, "header", [], "")


def test_the_words_of_the_flags_and_every_number_row_are_read():
    flags = (("Settings", "Configuration", "SOC Flag Config A", "0c23", "hex"),
             ("Settings", "Configuration", "SOC Flag Config B", "0x0023", "hex"))
    numbers = tuple((classes[-1], subclass, names[0], str(low + 1), unit)
                    for classes, subclass, names, unit, low, _high in g.FLASH_NUMBERS.values())
    flash = g.flash_constants(_gg(flags + numbers))
    assert flash["defines"]["VGAUGE_SOC_FLAG_CONFIG_A"] == "0x0C23U" and flash["defines"]["VGAUGE_SOC_FLAG_CONFIG_B"] == "0x0023U"
    assert _item(flash, "VGAUGE_SOC_FLAG_CONFIG_A")["value"] == 0x0C23 and _item(flash, "VGAUGE_SOC_FLAG_CONFIG_A")["unit"] == "hex"
    for constant, (_classes, _subclass, _names, _unit, low, _high) in g.FLASH_NUMBERS.items():
        assert _item(flash, constant)["value"] == low + 1, constant
    assert flash["from_file"] == 30
    # the class of the charging algorithm as the manual spells it, and the name of the status word as its chapter does
    manual = g.flash_constants(_gg((("Advanced Charging Algorithm", "Termination Config", "Charge Term Voltage Offset", "20", "mV"),
                                    ("Settings", "Manufacturing", "Manufacturing Status Init", "0000", "hex"))))
    assert manual["defines"] == {"VGAUGE_PF_ENABLE": "0", "VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV": "20U"}


@pytest.mark.parametrize("da, cells", [("0010", 1), ("0011", 2), ("0012", 3), ("c107", 4), ("FFFC", 1)])
def test_the_cell_count_is_two_bits_of_da_configuration(da, cells):
    flash = g.flash_constants(_gg((("Settings", "Configuration", "DA Configuration", da, "hex"),)))
    assert flash["defines"] == {"VGAUGE_SERIES_CELLS": f"{cells}U"}


@pytest.mark.parametrize("mfg, enabled, value, note", [
    ("0040", "03", 1, ""),
    ("0058", "ff", 1, ""),
    ("0000", "03", 0, ""),                              # [PF_EN] is 0: no check runs
    ("0040", "00", 0, ""),                              # neither check is enabled
    ("0040", "fc", 0, ""),                              # other checks only, which the gauge does not have
    ("0040", "01", 0, "the file enables SUV alone; the virtual gauge has one switch for both checks and leaves both off"),
    ("0040", "02", 0, "the file enables SOV alone; the virtual gauge has one switch for both checks and leaves both off"),
    ("0000", None, 0, ""),
    (None, "00", 0, ""),
    ("0040", None, None, "the file has Mfg Status init [PF_EN] but no row Enabled PF A: the value of the header stays"),
    (None, "03", None, "the file has Enabled PF A but no row Mfg Status init: the value of the header stays"),
    (None, None, None, ""),
])
def test_one_switch_stands_for_pf_en_and_the_two_checks(mfg, enabled, value, note):
    rows = ()
    if mfg is not None:
        rows += (("Settings", "Manufacturing", "Mfg Status init", mfg, "hex"),)
    if enabled is not None:
        rows += (("Settings", "Permanent Failure", "Enabled PF A", enabled, "hex"),)
    rows += (("Power", "Ship", "Delay", "20", "s"),)                # a file needs a row
    flash = g.flash_constants(_gg(rows))
    item = _item(flash, "VGAUGE_PF_ENABLE")
    if value is None:
        assert item["source"] == "header" and item["value"] == 0 and "VGAUGE_PF_ENABLE" not in flash["defines"]
    else:
        assert item["source"] == "data flash" and item["value"] == value and flash["defines"]["VGAUGE_PF_ENABLE"] == str(value)
    assert item["note"] == note
    assert [n for n in flash["notes"] if n.startswith("Permanent failure: ")] == ([f"Permanent failure: {note}"] if note else [])


def test_what_the_file_sets_and_the_gauge_does_not_have_is_named():
    flash = g.flash_constants(_with(("Settings", "Configuration", "FET Options", "003c", "hex"),
                                    ("Settings", "Permanent Failure", "Enabled PF A", "8f", "hex"),
                                    ("Power", "Ship", "FET Off Time", "6", "s")))
    assert flash["notes"] == [
        "FET Options: the virtual gauge has [CHGFET] only; the file also sets [CHGIN], [CHGSU], [OTFET]",
        "Enabled PF A: the virtual gauge has [SUV] and [SOV] only; the file also enables [QIM], [SOCD], [SOCC]",
        "Ship: FET Off Time (6 s) is longer than Delay (5 s); the manual asks for a Delay that is the longer one, and the "
        "gauge enters SHUTDOWN when Delay is over"]
    assert flash["defines"]["VGAUGE_FET_OPTIONS_CHGFET"] == "1" and flash["defines"]["VGAUGE_PF_ENABLE"] == "1"
    # the time of the header counts where the file has only one of the two rows
    alone = g.flash_constants(_gg((("Power", "Ship", "FET Off Time", "30", "s"),)))
    assert any(n.startswith("Ship: FET Off Time (30 s) is longer than Delay (20 s)") for n in alone["notes"])


@pytest.mark.parametrize("row, words", [
    (("Power", "Ship", "Delay", "3", "ms"), r"Power / Ship / Delay \(line 3\) is given in 'ms', the mapping expects s"),
    (("Power", "Ship", "Delay", "2.5", "s"), r"Power / Ship / Delay \(line 3\) has the value '2.5', which is no whole number"),
    (("Power", "Ship", "Delay", "soon", "s"), r"has the value 'soon', which is no number"),
    (("Power", "Ship", "Delay", "255", "s"), r"is 255 s, outside the range of the parameter \(0 to 254 s\)"),
    (("Power", "Ship", "FET Off Time", "-1", "s"), r"is -1 s, outside the range of the parameter \(0 to 127 s\)"),
    (("Gas Gauging", "Design", "Design Capacity mAh", "99", "mAh"), r"is 99 mAh, outside the range of the parameter \(100 to 32767 mAh\)"),
    (("Gas Gauging", "FD", "Set Voltage Threshold", "5001", "mV"), r"outside the range of the parameter \(0 to 5000 mV\)"),
    (("Gas Gauging", "TC", "Clear % RSOC Threshold", "101", "%"), r"outside the range of the parameter \(0 to 100 %\)"),
    (("Settings", "Configuration", "FET Options", "0x1g", "hex"), r"FET Options \(line 3\) has the value '0x1g', which is no hexadecimal number"),
    (("Settings", "Configuration", "FET Options", "0100", "hex"), r"is 0x100, outside the range of the parameter \(0 to 0xFF\)"),
    (("Settings", "Configuration", "SOC Flag Config A", "1000", "hex"), r"is 0x1000, outside the range of the parameter \(0 to 0xFFF\)"),
    (("Settings", "Configuration", "DA Configuration", "18", "mV"), r"is given in 'mV', the mapping expects a word in hexadecimal digits"),
    (("Settings", "Permanent Failure", "Enabled PF A", "-3", "hex"), r"which is no hexadecimal number"),
])
def test_a_row_that_is_not_what_the_manual_says_is_refused(row, words):
    with pytest.raises(g.GaugeFileError, match=words):
        g.flash_constants(_gg((row,)))


def test_a_header_that_cannot_serve_is_refused(tmp_path):
    with pytest.raises(g.GaugeFileError, match="the header of the virtual gauge .* cannot be read"):
        g.flash_constants(_gg(), header=tmp_path / "none.h")
    short = tmp_path / "virtual_gauge.h"
    short.write_text(HEADER.read_text(encoding="utf-8").replace("#ifndef VGAUGE_SHIP_DELAY_S", "#ifndef VGAUGE_SHIP_WAIT_S"),
                     encoding="utf-8")
    with pytest.raises(g.GaugeFileError, match="the header of the virtual gauge has no build constant VGAUGE_SHIP_DELAY_S"):
        g.flash_constants(_gg(), header=short)
    odd = tmp_path / "odd.h"
    odd.write_text("#ifndef VGAUGE_SHIP_DELAY_S\n#define VGAUGE_SHIP_DELAY_S  (20U)\n#endif\n", encoding="ascii")
    with pytest.raises(g.GaugeFileError, match=r"gives VGAUGE_SHIP_DELAY_S the value '\(20U\)', which is no whole number"):
        g.header_constants(odd)
    # a copy of the header is read as the one of the repository, and the result says which one it was
    copy = tmp_path / "copy" / "virtual_gauge.h"
    copy.parent.mkdir()
    shutil.copyfile(HEADER, copy)
    flash = g.flash_constants(_gg(), header=copy)
    assert flash["defines"] == DEFINES and flash["header"] == copy.as_posix() and flash["source_sha256"] is None


# ------------------------------------------------------------------------------------------- the written file
def test_the_written_file_defines_what_the_export_has_and_includes_the_gauge():
    flash = g.flash_constants(_gg())
    text = g.flash_source(flash)
    assert text == g.flash_source(g.flash_constants(_gg())), "the same export and gauge give the same text"
    assert text.isascii() and "\r" not in text and text.endswith('\n#include "virtual_gauge.c"\n')
    code = db.strip_c_comments(text)
    assert re.findall(r"^#define (\w+) (\S+)[ \t]*$", code, flags=re.MULTILINE) == list(DEFINES.items())
    assert code.count("#include") == 1 and code.count("/*") == 0
    assert "#define VGAUGE_SERIES_CELLS 4U  /* Settings / Configuration / DA Configuration = 0013 hex, line 4 */" in text
    assert ("#define VGAUGE_PF_ENABLE 1  /* Settings / Manufacturing / Mfg Status init = 0058 hex, line 6; "
            "Settings / Permanent Failure / Enabled PF A = 03 hex, line 5 */") in text
    assert f"data flash export pack.gg.csv\n * (SHA-256 {flash['sha256']})," in text
    assert f"virtual_gauge.h with the SHA-256 {flash['header_sha256']}" in text
    assert f"virtual_gauge.c with the SHA-256 {flash['source_sha256']}" in text
    # another export is another text, and a file without any of the rows is the gauge of the header
    assert g.flash_source(g.flash_constants(_with(("Power", "Ship", "Delay", "4", "s")))) != text
    # what a build that compiles a copy of the gauge is handed: both, for the header of that copy
    handed = g.build_file(_gg())(HEADER)
    assert handed == {"flash": g.flash_constants(_gg(), header=HEADER), "source": g.flash_source(g.flash_constants(_gg(), header=HEADER)),
                      "name": "virtual_gauge_flash.c", "replaces": "virtual_gauge.c"}
    assert g.build_file(_gg())()["source"] == text
    plain = g.flash_source(g.flash_constants(_gg((("Protections", "CUV", "Threshold", "2500", "mV"),))))
    assert "#define" not in plain and plain.endswith('\n#include "virtual_gauge.c"\n')
    assert db.strip_c_comments(plain).split()[0] == "#include" and db.strip_c_comments(plain).count("#") == 1


def test_no_name_can_end_the_comment_of_the_written_file():
    flash = g.flash_constants(_gg(name='evil */ #include "other.c" /* é.gg.csv'))
    text = g.flash_source(flash)
    assert text.isascii() and text.count("*/") == 1 + len(DEFINES)          # the head and one comment per definition
    assert db.strip_c_comments(text).count("#include") == 1
    assert "data flash export evil _/ _include _other.c_ /_ _.gg.csv\n" in text


# ------------------------------------------------------------------------------------------- a gauge built with it
@pytest.fixture(scope="module")
def gauges(tmp_path_factory):
    """``gauges(name)`` gives a gauge alone in a new run: "file" is built with the written file of ROWS in place of
    virtual_gauge.c, "definitions" from virtual_gauge.c with the same values as compiler definitions, "header" as it is."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    root, loaded = tmp_path_factory.mktemp("gauge_flash"), {}
    written = root / "src" / g.FLASH_SOURCE_NAME
    written.parent.mkdir()
    written.write_text(g.flash_source(g.flash_constants(_gg())), encoding="ascii", newline="\n")
    recipes = {"file": ([written, PROBE], ()),
               "definitions": ([SIM / "virtual_gauge.c", PROBE], tuple(f"/D{k}={v}" for k, v in DEFINES.items())),
               "header": ([SIM / "virtual_gauge.c", PROBE], ())}

    def get(name: str, settings=None) -> Gauge:
        if name not in loaded:
            sources, flags = recipes[name]
            r = _build(f"vgauge_{name}", root / name, sources, SIM, flags)
            loaded[name] = (Gauge(r.dll, 3 if name == "header" else 4), r)
        gauge = loaded[name][0]
        return gauge.fresh(*([settings] if settings is not None else []))

    get.result = lambda name: (get(name), loaded[name][1])[1]
    return get


def test_the_build_compiles_the_gauge_through_the_written_file(gauges):
    r = gauges.result("file")
    assert r.status == "ok" and "/W4 /WX /TC" in r.record["flags"]
    assert [Path(s["path"]).name for s in r.record["sources"]] == [g.FLASH_SOURCE_NAME, "virtual_gauge_probe.c"]
    included = {Path(h["path"]).name: h["sha256"] for h in r.record["included_headers"]}
    # the gauge is recorded with its content, as a file the build read
    assert included["virtual_gauge.c"] == hashlib.sha256((SIM / "virtual_gauge.c").read_bytes()).hexdigest()
    assert included["virtual_gauge.h"] == hashlib.sha256((SIM / "virtual_gauge.h").read_bytes()).hexdigest()
    state = r.record["internal_state"]
    assert sorted((o["source"], o["name"]) for o in state["objects"]) == [
        (g.FLASH_SOURCE_NAME, "s_gauge"), ("virtual_gauge_probe.c", "s_settings"), ("virtual_gauge_probe.c", "s_state")]


def test_the_registers_carry_the_capacity_and_the_cell_count_of_the_file(gauges):
    gauge = gauges("file")
    gauge.step(4.0, 3.9)
    assert gauge.word(FULL_CHARGE_CAPACITY) == 9720 and gauge.word(VOLTAGE) == 4000 + 3900 + 3950 + 3950
    assert gauge.values(DA_STATUS_1)[:4] == [4000, 3900, 3950, 3950]
    header = gauges("header")
    header.step(4.0, 3.9)
    assert header.word(FULL_CHARGE_CAPACITY) == 19440 and header.word(VOLTAGE) == 11850


def test_the_shutdown_opens_the_fets_after_2_s_and_ends_after_5_s(gauges):
    gauge = gauges("file")
    gauge.step(4.0, 3.9)
    assert gauge.write(MAC_SHUTDOWN) and gauge.status(OPERATION_STATUS) == OP_SDM | FETS_ON
    gauge.step(4.0, 3.9, ticks=19)                                  # 1.9 s after the command
    assert gauge.fets() == (1, 1)
    gauge.step(4.0, 3.9)                                            # 2.0 s: FET Off Time of the file
    assert gauge.fets() == (0, 0) and gauge.status(OPERATION_STATUS) == OP_SDM | OP_XDSG
    gauge.step(4.0, 3.9, ticks=29)                                  # 4.9 s
    assert gauge.is_shut_down() == 0
    gauge.step(4.0, 3.9)                                            # 5.0 s: Delay of the file
    assert gauge.is_shut_down() == 1 and gauge.has_valid_data() == 0 and gauge.word(VOLTAGE) is None
    header = gauges("header")
    header.step(4.0, 3.9)
    assert header.write(MAC_SHUTDOWN)
    header.step(4.0, 3.9, ticks=50)
    assert header.fets() == (1, 1) and header.is_shut_down() == 0   # the gauge of the header: 10 s and 20 s


def test_the_permanent_failure_of_the_file_trips_at_3000_mv_after_2_s(gauges):
    gauge = gauges("file")
    gauge.step(3.3, 3.0, ticks=19)
    assert gauge.status(PF_STATUS) == 0 and gauge.fets() == (1, 1)
    gauge.step(3.3, 3.0)                                            # the 20th tick: 2.0 s at the threshold of the file
    assert gauge.status(PF_STATUS) == PF_SUV and gauge.fets() == (0, 0)
    assert gauge.status(OPERATION_STATUS) & (OP_PF | OP_XCHG | OP_XDSG) == OP_PF | OP_XCHG | OP_XDSG
    gauge.fresh()
    gauge.step(3.3, 3.001, ticks=200)
    assert gauge.status(PF_STATUS) == 0                             # 3001 mV is above it
    header = gauges("header")
    header.step(3.3, 3.0, ticks=600)
    assert header.status(PF_STATUS) == 0 and header.fets() == (1, 1)        # the checks of the header are off


def test_the_flags_and_the_charge_fet_follow_the_file(gauges):
    """3199 mV at rest is 7.5 % in the table, below the 10 % of the file: [TD] is set from the first tick, and it is
    cleared at 12 %. The pack of the file has half the capacity of the header's, so 19.44 A for 18 s is 1 % of it.
    200 mA of charge current is no charge termination with a taper current of 150 mA, 100 mA is, and with
    [CHGFET] = 0 the CHG FET stays on at [TC]."""
    gauge = gauges("file")
    gauge.step(3.3, 3.199, 0.0)
    assert gauge.word(RSOC) == 8 and gauge.status(GAUGING_STATUS) == TD | DSG
    seen = []
    for _ in range(5):
        gauge.step(3.3, 3.199, ONE_PERCENT_A, period_ms=ONE_PERCENT_MS // 2)
        seen.append((gauge.word(RSOC), gauge.status(GAUGING_STATUS)))
    assert seen == [(9, TD), (10, TD), (11, TD), (12, 0), (13, 0)]
    assert gauge.word(REMAINING_CAPACITY) == 1215                   # 12.5 % of 9720 mAh
    gauge.fresh()
    gauge.step(4.212, 4.212, 0.0)
    gauge.step(4.15, 4.14, 0.2, ticks=2000)
    assert gauge.status(GAUGING_STATUS) == 0                        # 200 mA is not below 150 mA
    gauge.step(4.15, 4.14, 0.1, ticks=900)                          # two periods of 40 s once the average is below it
    assert gauge.status(GAUGING_STATUS) == TC | FC
    assert gauge.fets() == (1, 1) and gauge.status(OPERATION_STATUS) & OP_XCHG == 0
    header = gauges("header")
    header.step(4.212, 4.212, 0.0)
    header.step(4.15, 4.14, 0.2, ticks=900)                         # the gauge of the header: 200 mA is below 250 mA
    assert header.status(GAUGING_STATUS) == TC | FC and header.fets() == (0, 1)


def test_the_written_file_and_compiler_definitions_give_the_same_gauge(gauges):
    """On a long random sequence with shutdown commands the two builds answer byte for byte the same, and the gauge of
    the header does not: the values reach the gauge through the file as they would through /D."""
    rng = np.random.default_rng(20261117)
    n = 6000
    rows = np.column_stack([rng.uniform(2.8, 4.3, n), rng.uniform(2.6, 4.25, n), rng.uniform(-30.0, 12.0, n), rng.uniform(-5.0, 55.0, n)])
    rows[:, 0] = np.maximum(rows[:, 0], rows[:, 1])
    rows[500:1400] = (4.15, 4.14, 0.1, 25.0)                        # a pack at the end of its charge: a termination
    rows[1899] = (3.6, 3.5, 0.0, 25.0)
    rows[1900:1950] = (3.3, 2.95, -1.0, 25.0)                       # and a deep one: the permanent failure of the file
    writes = np.zeros((n, 2), dtype=np.uint16)
    writes[2000, 0] = MAC_SHUTDOWN
    words, blocks = (VOLTAGE, RSOC, REMAINING_CAPACITY, FULL_CHARGE_CAPACITY), (SAFETY_STATUS, PF_STATUS, OPERATION_STATUS,
                                                                               GAUGING_STATUS, DA_STATUS_1)
    recs = {name: gauges(name, M50T).record(rows, words, blocks, writes) for name in ("file", "definitions", "header")}

    def same(a, b) -> bool:
        return (all(np.array_equal(x, y) for c in words for x, y in zip(a["word"][c], b["word"][c]))
                and all(np.array_equal(x, y) for c in blocks for x, y in zip(a["block"][c], b["block"][c]))
                and all(np.array_equal(a[k], b[k]) for k in ("charge", "discharge", "valid", "tripped", "count")))

    assert same(recs["file"], recs["definitions"])
    assert not same(recs["file"], recs["header"])
    pf_file, pf_header = recs["file"]["block"][PF_STATUS][2][:, 0], recs["header"]["block"][PF_STATUS][2][:, 0]
    assert pf_file[1918] == 0 and pf_file[1919] == PF_SUV and not pf_header[:2000].any()           # the 20th tick at 2950 mV
    assert recs["file"]["valid"][:2050].all() and recs["file"]["valid"][2050:].sum() == 0          # SHUTDOWN after 5 s
    assert recs["header"]["valid"][:2200].all() and recs["header"]["valid"][2200:].sum() == 0      # and after 20 s


# ------------------------------------------------------------------------------------------- an approved adapter
@pytest.fixture(scope="module")
def approved(tmp_path_factory):
    """Firmware that reads the virtual gauge over a vendor bus call, with a prepared draft, approved by a person."""
    if not HAVE_MSVC:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    tmp = tmp_path_factory.mktemp("gauge_flash_adapter")
    fw = _firmware(tmp)
    record = aa.draft_adapter(fw, tmp / "work", Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built", record["reason"]
    record, built = aa.approve_build(tmp / "work", "a person")
    assert built.ok
    return tmp / "work", record, built


def _copy(work: Path, to: Path) -> Path:
    """A copy of an adapter work folder without the builds with a data flash that other tests made in it."""
    shutil.copytree(work, to, ignore=shutil.ignore_patterns("gauge_flash", "build_gauge_*"))
    return to


class Dut:
    """The contract entry of a DUT DLL, called tick by tick with the DUT configuration of the M50T requirement set.
    The DLL is loaded from a copy with a name of its own, so the build folder stays free and two builds of one name
    can be loaded side by side."""

    def __init__(self, dll: Path, copy: Path):
        shutil.copyfile(dll, copy)
        self.lib = C.CDLL(str(copy))
        self.lib.bms_dut_step_v2.restype = C.c_int
        self.lib.bms_dut_reset_v2.restype = None
        self.lib.bms_dut_reset_v2()
        self.count, self.tripped = [0] * 6, [0] * 6

    def step(self, vmax: float, vmin: float, current: float = 0.0, temperature: float = 25.0, ticks: int = 1) -> tuple:
        """(charge enable, discharge enable, fault mask) after ``ticks`` ticks of these values."""
        thresholds, delays = M50T
        chg, dsg, mask = C.c_int32(-1), C.c_int32(-1), C.c_uint32(0)
        for _ in range(ticks):
            count, tripped = (C.c_uint32 * 6)(), (C.c_int32 * 6)()
            self.lib.bms_dut_step_v2(C.c_float(vmax), C.c_float(vmin), C.c_float(current), C.c_float(temperature),
                                     (C.c_float * 12)(*thresholds), (C.c_uint32 * 12)(*delays),
                                     (C.c_uint32 * 6)(*self.count), (C.c_int32 * 6)(*self.tripped), count, tripped,
                                     C.byref(chg), C.byref(dsg), C.byref(mask))
            self.count, self.tripped = list(count), list(tripped)
        return chg.value, dsg.value, mask.value


@needs_msvc
def test_an_approved_adapter_is_built_again_with_the_data_flash(approved, tmp_path):
    work, record, first = approved
    before = (work / aa.RECORD_NAME).read_bytes()
    rec, built = aa.gauge_build(work, g.build_file(_gg()))
    assert built.ok and (work / aa.RECORD_NAME).read_bytes() == before, "the record of the work folder is not written"
    assert aa.changes_since_draft(work) == [] and aa.read_record(work)["build"]["dll_path"] == first.dll.as_posix()
    flash = rec["gauge_flash"]
    written = Path(flash["source"])
    text = written.read_bytes()
    assert written == work / "gauge_flash" / flash["source_sha256"][:12] / g.FLASH_SOURCE_NAME
    assert hashlib.sha256(text).hexdigest() == flash["source_sha256"] and built.dll.parent == work / f"build_gauge_{flash['source_sha256'][:12]}"
    assert flash["defines"] == DEFINES and (flash["file"], flash["from_file"], flash["from_header"]) == ("pack.gg.csv", 11, 22)
    # the file was written for the copies of the gauge this adapter builds with
    assert f"virtual_gauge.h with the SHA-256 {hashlib.sha256((work / 'platform' / 'virtual_gauge.h').read_bytes()).hexdigest()}".encode() in text
    # the record of this build: the same adapter and approval, its own DLL and sources, and the data flash
    assert rec["status"] == "approved" and rec["approval"] == record["approval"] and rec["draft"] == record["draft"]
    assert rec["build"]["dll_path"] == built.dll.as_posix() and rec["build"]["dll_sha256"] == hashlib.sha256(built.dll.read_bytes()).hexdigest()
    sources = rec["build"]["sources"]
    assert sources[-1] == written.as_posix() and not any(s.endswith("platform/virtual_gauge.c") for s in sources)
    assert sources[:-1] == record["build"]["sources"][:-1] and rec["build"]["include_dirs"] == record["build"]["include_dirs"]
    folder = built.dll.parent
    assert json.loads((folder / aa.RECORD_NAME).read_text(encoding="utf-8")) == rec
    assert json.loads((folder / aa.GAUGE_FLASH_RECORD).read_text(encoding="utf-8"))["defines"] == DEFINES
    desc = json.loads((folder / aa.DESCRIPTOR_NAME).read_text(encoding="utf-8"))
    assert desc["sources"] == sources and desc["entry"] == "bms_dut_step_v2" and "data flash of a gauge export" in desc["_comment"]
    assert "approved by a person" in aa.adapter_note(built.dll) and aa.descriptor_note(folder / aa.DESCRIPTOR_NAME) == aa.adapter_note(built.dll)
    # the note of a run says which export the gauge of this build has its data flash from; the approved build has none
    assert aa.adapter_note(built.dll).endswith("approved by a person) The virtual gauge of this build takes 11 value(s) of its data "
                                               "flash from the gauge export pack.gg.csv; the build was made with them after the "
                                               "approval of the adapter.")
    assert aa.adapter_note(first.dll).endswith("approved by a person)") and "data flash" not in aa.adapter_note(first.dll)
    assert [Path(s["path"]).name for s in built.record["sources"]][-1] == g.FLASH_SOURCE_NAME
    # the same export again is the same build folder, and another one lies next to it
    again, _ = aa.gauge_build(work, g.build_file(_gg()))
    assert again["build"]["folder"] == rec["build"]["folder"] and again["gauge_flash"]["source_sha256"] == flash["source_sha256"]
    other, other_built = aa.gauge_build(work, g.build_file(_with(("Power", "Ship", "Delay", "4", "s"))), out_dir=tmp_path / "other")
    assert other_built.dll.parent == tmp_path / "other" and other["gauge_flash"]["source_sha256"] != flash["source_sha256"]
    assert sorted(p.name for p in (work / "gauge_flash").iterdir()) == sorted(
        [flash["source_sha256"][:12], other["gauge_flash"]["source_sha256"][:12]])


@needs_msvc
def test_the_firmware_behind_the_entry_sees_the_gauge_of_the_file(approved, tmp_path):
    """The lowest cell at 2.9 V: no protection of the requirement set trips there. The permanent failure of the file
    (3000 mV for 2 s) does, in the gauge, and both FET permissions of the DUT go off; the approved build, with the
    gauge of the header, keeps them on."""
    work, _record, first = approved
    _rec, built = aa.gauge_build(work, g.build_file(_gg()), out_dir=tmp_path / "with_file")
    with_file, with_header = Dut(built.dll, tmp_path / "dut_with_file.dll"), Dut(first.dll, tmp_path / "dut_with_header.dll")
    assert with_file.step(3.3, 2.9, ticks=19) == (1, 1, 0) and with_header.step(3.3, 2.9, ticks=19) == (1, 1, 0)
    assert with_file.step(3.3, 2.9) == (0, 0, 0)                    # the 20th tick; no channel of the contract is tripped
    assert with_header.step(3.3, 2.9, ticks=300) == (1, 1, 0)


@needs_msvc
def test_what_cannot_be_built_with_a_data_flash_is_refused(approved, tmp_path):
    work, _record, _first = approved
    draft_only = _copy(work, tmp_path / "draft_only")
    record = json.loads((draft_only / aa.RECORD_NAME).read_text(encoding="utf-8"))
    record.update(status="draft_built", approval={"approved": False, "by": None, "utc": None})
    (draft_only / aa.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(aa.AdapterError, match="only an approved adapter is built with the data flash of a gauge"):
        aa.gauge_build(draft_only, g.build_file(_gg()))
    no_gauge = _copy(work, tmp_path / "no_gauge")
    record = json.loads((no_gauge / aa.RECORD_NAME).read_text(encoding="utf-8"))
    record["draft"]["platform_parts"] = []
    (no_gauge / aa.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    assert aa.uses_virtual_gauge(record) is False and aa.uses_virtual_gauge(aa.read_record(work)) is True
    assert aa.uses_virtual_gauge(None) is False
    with pytest.raises(aa.AdapterError, match="does not build with the virtual gauge of the platform"):
        aa.gauge_build(no_gauge, g.build_file(_gg()))
    changed = _copy(work, tmp_path / "changed")
    (changed / "adapter" / "sils" / "sils_bus.c").write_text("int another_bus;\n", encoding="ascii")
    with pytest.raises(aa.AdapterError, match="the adapter file sils/sils_bus.c is not the one that was drafted; draft the adapter again"):
        aa.gauge_build(changed, g.build_file(_gg()))
    bad = _copy(work, tmp_path / "bad_row")
    with pytest.raises(aa.AdapterError, match=r"is 255 s, outside the range of the parameter \(0 to 254 s\)"):
        aa.gauge_build(bad, g.build_file(_with(("Power", "Ship", "Delay", "255", "s"))))
    with pytest.raises(aa.AdapterError, match="the data flash file stands for other.c, the virtual gauge of this adapter is virtual_gauge.c"):
        aa.gauge_build(bad, lambda header: {**g.build_file(_gg())(header), "replaces": "other.c"})
    for folder in (draft_only, no_gauge, changed, bad):             # a refusal writes nothing
        assert not (folder / "gauge_flash").exists() and not list(folder.glob("build_gauge_*")), folder.name


@needs_msvc
def test_a_new_draft_removes_the_builds_with_a_data_flash(approved, tmp_path):
    work, _record, _first = approved
    copy = _copy(work, tmp_path / "work")
    fw = Path(aa.read_record(copy)["firmware"]["folder"])
    aa.gauge_build(copy, g.build_file(_gg()))
    assert (copy / "gauge_flash").is_dir() and list(copy.glob("build_gauge_*"))
    record = aa.draft_adapter(fw, copy, Canned([_draft()]), consent=True)
    assert record["status"] == "draft_built"
    assert not (copy / "gauge_flash").exists() and not list(copy.glob("build_gauge_*")) and not (copy / "build").exists()


# ------------------------------------------------------------------------------------------- the commands
def test_the_command_writes_the_data_flash_file_and_a_descriptor_of_the_example(tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["gauge-config", str(EXAMPLE), "--reqset", str(REQSET), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "data flash of the virtual gauge: 2 of 33 build constants from the file, 31 keep the value of the header" in printed
    assert "VGAUGE_SHUTDOWN_VOLTAGE_MV" in printed and "line 8: Shutdown Voltage = 2700 mV" in printed
    assert "in a build it takes the place of virtual_gauge.c" in printed and "adapter-gauge <work dir>" in printed
    flash = json.loads((out / "gauge_flash.json").read_text(encoding="utf-8"))
    written = out / g.FLASH_SOURCE_NAME
    assert written.read_text(encoding="ascii") == g.flash_source(flash) and b"\r" not in written.read_bytes()
    desc = json.loads((out / "dut_gauge_host_smbus_flash.json").read_text(encoding="utf-8"))
    example = json.loads((ROOT / "dut" / "dut_gauge_host_smbus_example.json").read_text(encoding="utf-8"))
    assert desc["sources"][:-1] == example["sources"][:-1] and Path(desc["sources"][-1]) == written.resolve()
    assert desc["include_dirs"] == example["include_dirs"] and desc["entry"] == example["entry"]
    assert "m50t_3s4p_test.gg.csv" in desc["name"]
    # a row the gauge cannot take stops the command before it writes anything
    bad = tmp_path / "bad.gg.csv"
    bad.write_text(EXAMPLE.read_text(encoding="utf-8").rstrip("\n") + '\n"Power","Ship","Delay","255","s"\n', encoding="utf-8")
    assert main(["gauge-config", str(bad), "--reqset", str(REQSET), "--out", str(tmp_path / "b")]) == 2
    assert "outside the range of the parameter (0 to 254 s)" in capsys.readouterr().err and not (tmp_path / "b").exists()


@needs_msvc
def test_the_example_builds_with_the_descriptor_of_the_command(tmp_path, capsys):
    """The export of ROWS as a file: the shipped example builds with the descriptor the command writes, both through
    the builder (Tier A) and through the pre-flight of the closed loop, and its build names the written file."""
    from bms_core import tier_b

    file = tmp_path / "pack.gg.csv"
    file.write_text(EXAMPLE.read_text(encoding="utf-8").rstrip("\n") + "\n"
                    + "".join(f'"{c}","{s}","{n}","{v}","{u}"\n' for c, s, n, v, u in ROWS if n != "Design Capacity mAh"),
                    encoding="utf-8")
    out = tmp_path / "out"
    assert main(["gauge-config", str(file), "--reqset", str(REQSET), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "12 of 33 build constants from the file" in printed and "(header: 20)" in printed
    desc = json.loads((out / "dut_gauge_host_smbus_flash.json").read_text(encoding="utf-8"))
    r = db.build_dut([ROOT / s for s in desc["sources"]], [ROOT / i for i in desc["include_dirs"]], tmp_path / "build")
    assert r.ok, (r.reason, r.log_tail)
    assert [Path(s["path"]).name for s in r.record["sources"]][-1] == g.FLASH_SOURCE_NAME
    assert "virtual_gauge.c" in {Path(h["path"]).name for h in r.record["included_headers"]}
    pf = tier_b.preflight_dut(desc)
    assert pf.problem is None and pf.interface_verified is True, pf.to_dict()


@needs_msvc
def test_the_command_builds_an_approved_adapter_with_the_data_flash(approved, tmp_path, capsys):
    work, _record, _first = approved
    file = tmp_path / "pack.gg.csv"
    file.write_text(TOP + "".join(f'"{c}","{s}","{n}","{v}","{u}"\n' for c, s, n, v, u in ROWS), encoding="utf-8")
    out = tmp_path / "build"
    assert main(["adapter-gauge", str(work), str(file), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "adapter built with the data flash of pack.gg.csv" in printed and str(out / "bms_dut_v2.dll") in printed
    assert "11 build constants of the virtual gauge from the file, 22 keep the value of the header" in printed
    assert "the adapter and its approval by a person are unchanged" in printed and "approved by a person" in printed
    assert "VGAUGE_SHIP_DELAY_S" in printed and f"--dut-desc {out / aa.DESCRIPTOR_NAME}" in printed
    assert (out / "bms_dut_v2.dll").is_file() and (out / aa.GAUGE_FLASH_RECORD).is_file()
    draft_only = _copy(work, tmp_path / "draft_only")
    record = json.loads((draft_only / aa.RECORD_NAME).read_text(encoding="utf-8"))
    record.update(status="draft_built", approval={"approved": False, "by": None, "utc": None})
    (draft_only / aa.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    assert main(["adapter-gauge", str(draft_only), str(file)]) == 2
    assert "only an approved adapter is built with the data flash of a gauge" in capsys.readouterr().err
    assert main(["adapter-gauge", str(work), str(tmp_path / "none.gg.csv")]) == 2
    assert "cannot be read" in capsys.readouterr().err
