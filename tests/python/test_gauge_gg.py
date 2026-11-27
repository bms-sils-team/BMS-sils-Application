"""Settings of a gauge IC as the DUT configuration (bms_core/gauge_gg.py).

Decision of the team lead of 2026-11-16: the data flash export of the gauge (.gg.csv) is read by code, and only the
parts the host firmware uses and the main thresholds (COV, CUV, OCC, OCD, with the temperature pair) are mapped onto
the settings of the virtual gauge, which are the DUT configuration of the platform. Expectations:

* the file is read as it is: comment lines, five quoted fields per row, a byte order mark, either line end and either
  of the two encodings such exports come in; a line that is neither, a parameter given twice and a file without rows
  are refused with one sentence that names the line;
* the test file of the example holds the settings of the demo pack: mapped, it is exactly the shipped DUT
  configuration (dut/dut_params_v2.json), with 20 slots from the file and 4 from the base, and no note;
* the units of the gauge become those of the contract: mV to V, mA to A (with their signs), seconds to ticks;
  a delay that is no whole number of ticks is rounded and named, and a delay of 0 s is one tick;
* a row in another unit than the mapping expects, or with a value that is no number, is refused, never converted;
* a slot the file has no row for keeps the value of the base and says so; the four recovery delays this gauge family
  has no parameter for always do;
* what the mapping leaves out is named: the other temperature ranges of COV when they differ, the protections the
  virtual gauge has no counterpart for, and a shutdown voltage or design capacity that is not the constant of the
  virtual gauge's header;
* the slots that differ from the configuration of the requirement set are listed with both values;
* the command writes the DUT configuration and the mapping, prints the differences and ends with 0, or with 2 for a
  file it cannot use; a Tier A suite run with a data flash whose CUV threshold is not the required one fails on the
  CUV scenarios and nowhere else;
* a recovery threshold on the wrong side of its trip threshold is named before any run: firmware that checks its
  configuration answers such settings with its fail-safe.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core import dut_build as db
from bms_core import gauge_gg as g
from bms_core.cli import main
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2, DutConfig, DutDll, TickStepper

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "dut" / "data_flash" / "m50t_3s4p_test.gg.csv"
REQSET = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIOS = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
BASE = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
HEADER = "* Texas Instruments Data Flash File\n* Field Order: Class name, Subclass name, Parameter name, Parameter Value, Display Units\n"
needs_v2_dll = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")


def _text(**changes) -> str:
    """The example file with rows replaced: _text(**{"Protections/CUV/Threshold": ("2800", "mV")}); None drops a row."""
    out = []
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("*"):
            out.append(line)
            continue
        cls, sub, name, _value, _unit = [f.strip('"') for f in line.split('","')]
        key = f"{cls}/{sub}/{name}"
        if key in changes:
            if changes[key] is None:
                continue
            value, unit = changes[key]
            line = f'"{cls}","{sub}","{name}","{value}","{unit}"'
        out.append(line)
    return "\n".join(out) + "\n"


def _settings(text: str, ts_s: float = 0.1, base: dict = BASE) -> dict:
    return g.gauge_settings(g.parse_gg(text), ts_s=ts_s, base=base)


def _item(settings: dict, slot: str) -> dict:
    return next(i for i in settings["items"] if i["slot"] == slot)


# ------------------------------------------------------------------------------------------- reading the file
def test_the_file_is_read_as_it_is(tmp_path):
    gg = g.read_gg(EXAMPLE)
    assert gg["file"] == "m50t_3s4p_test.gg.csv" and len(gg["sha256"]) == 64 and len(gg["rows"]) == 32
    assert gg["comments"][0] == "Texas Instruments Data Flash File" and len(gg["comments"]) == 7
    first = gg["rows"][0]
    assert first == {"class": "Power", "subclass": "Shutdown", "name": "Shutdown Voltage", "value": "2700", "unit": "mV", "line": 8}
    assert g.find_row(gg, "protections", " cuv ", "THRESHOLD")["value"] == "2500"
    assert g.find_row(gg, "Protections", "CUV", "Nothing") is None
    text = EXAMPLE.read_text(encoding="utf-8")
    for name, raw in (("bom.csv", b"\xef\xbb\xbf" + text.encode("utf-8")), ("crlf.csv", text.replace("\n", "\r\n").encode("utf-8")),
                      ("cp1252.csv", text.encode("cp1252"))):
        (tmp_path / name).write_bytes(raw)
        other = g.read_gg(tmp_path / name)
        assert other["rows"] == gg["rows"] and other["comments"] == gg["comments"], name


@pytest.mark.parametrize("text, words", [
    (HEADER, "holds no parameter row"),
    (HEADER + '"Protections","CUV","Threshold","2500"\n', "line 3 is neither a comment (*) nor a row of five fields"),
    (HEADER + "Protections CUV Threshold 2500 mV\n", "line 3 is neither a comment"),
    (HEADER + '"Protections","CUV","","2500","mV"\n', "line 3 names no class or no parameter"),
    (HEADER + '"Protections","CUV","Threshold","2500","mV"\n"Protections","CUV","Threshold","2600","mV"\n',
     "line 4 gives Protections / CUV / Threshold again (first on line 3)"),
])
def test_a_text_that_is_no_export_is_refused_with_its_line(text, words):
    with pytest.raises(g.GaugeFileError) as e:
        g.parse_gg(text)
    assert words in str(e.value)


def test_a_file_that_cannot_be_read_is_refused(tmp_path):
    with pytest.raises(g.GaugeFileError, match="cannot be read"):
        g.read_gg(tmp_path / "missing.gg.csv")
    (tmp_path / "bad.gg.csv").write_text(HEADER + "nonsense\n", encoding="utf-8")
    with pytest.raises(g.GaugeFileError, match=r"bad\.gg\.csv: line 3 is neither"):
        g.read_gg(tmp_path / "bad.gg.csv")


# ------------------------------------------------------------------------------------------- the mapping
def test_the_test_file_of_the_example_is_the_shipped_dut_configuration():
    s = g.gauge_settings(g.read_gg(EXAMPLE), ts_s=0.1, base=BASE)
    assert s["thresholds"] == BASE["thresholds"] and s["delays"] == BASE["delays"]
    assert s["slots_from_file"] == 20 and s["slots_from_base"] == 4 and s["notes"] == []
    assert [i["slot"] for i in s["items"]] == list(g.THRESHOLD_SLOTS) + list(g.DELAY_SLOTS)
    assert sorted(i["slot"] for i in s["items"] if i["source"] == "base") == sorted(g.NO_ROW)
    assert all(c["applied"] for c in s["constants"].values())
    assert s["constants"]["shutdown_voltage_mv"]["file"] == 2700 and s["constants"]["design_capacity_mah"]["file"] == 19440
    assert g.differences(s, BASE) == []
    assert s["schema"] == g.SCHEMA and s["rows_in_file"] == 32 and s["ts_s"] == 0.1
    assert s["constants"]["smbus_address"]["file"] == 0x16 and s["constants"]["mfc_delay_quarter_s"]["file"] == 0
    assert list(s["constants"]) == ["shutdown_voltage_mv", "design_capacity_mah", "smbus_address", "mfc_delay_quarter_s"]


def test_the_headers_of_the_example_hold_the_four_constants():
    example = ROOT / "dut" / "examples" / "gauge_host_smbus"
    header = (example / "sim" / "virtual_gauge.h").read_text(encoding="utf-8")
    assert f"#define VGAUGE_SHUTDOWN_VOLTAGE_MV  {g.VIRTUAL_GAUGE_CONSTANTS['shutdown_voltage_mv']}U" in header
    assert f"#define VGAUGE_DESIGN_CAPACITY_MAH  {g.VIRTUAL_GAUGE_CONSTANTS['design_capacity_mah']}L" in header
    address = f"0x{g.VIRTUAL_GAUGE_CONSTANTS['smbus_address']:02X}U"
    assert f"#define VGAUGE_SMBUS_ADDRESS    {address}" in header                 # the gauge answers at it
    assert f"#define GAUGE_SMBUS_ADDRESS     {address}" in (example / "firmware" / "gauge_drv.h").read_text(encoding="utf-8")
    assert "MFC Delay = 0" in header and g.VIRTUAL_GAUGE_CONSTANTS["mfc_delay_quarter_s"] == 0


def test_units_of_the_gauge_become_those_of_the_contract():
    s = _settings(_text(**{"Protections/CUV/Threshold": ("2800", "mV"), "Protections/OCD1/Threshold": ("-6000", "mA"),
                           "Protections/OCC/Recovery Threshold": ("-200", "mA"), "Protections/OTD/Threshold": ("60.5", "°C"),
                           "Protections/COV/Delay": ("2", "s")}))
    assert _item(s, "CUV trip")["value"] == 2.8 and _item(s, "CUV trip")["unit"] == "V"
    assert _item(s, "OCD trip")["value"] == -6.0 and _item(s, "OCC recovery")["value"] == -0.2
    assert _item(s, "OT trip")["value"] == 60.5 and _item(s, "OT trip")["unit"] == "degC"
    assert _item(s, "COV trip delay")["value"] == 20 and _item(s, "COV trip delay")["unit"] == "ticks"
    assert _item(s, "CUV trip")["row"] == {"class": "Protections", "subclass": "CUV", "name": "Threshold", "value": "2800",
                                            "unit": "mV", "line": 10}
    slow = _settings(_text(), ts_s=0.5)
    assert slow["delays"][0] == 10 and slow["delays"][4] == 4            # 5 s and 2 s in ticks of 0.5 s


def test_a_delay_that_is_no_whole_number_of_ticks_is_rounded_and_named():
    s = _settings(_text(**{"Protections/COV/Delay": ("0.26", "s"), "Protections/CUV/Delay": ("0", "s")}))
    assert _item(s, "COV trip delay")["value"] == 3 and "not a whole number of ticks" in _item(s, "COV trip delay")["note"]
    assert _item(s, "CUV trip delay")["value"] == 1                       # a delay of 0 s is one tick: the contract counts from 1
    assert any(n.startswith("COV trip delay: 0.26 s is not a whole number") for n in s["notes"])
    assert any(n.startswith("CUV trip delay: 0 s is not a whole number") for n in s["notes"])


@pytest.mark.parametrize("change, words", [
    ({"Protections/CUV/Threshold": ("2.5", "V")}, "Protections / CUV / Threshold (line 10) is given in 'V', the mapping expects mV"),
    ({"Protections/OCC1/Threshold": ("12", "A")}, "is given in 'A', the mapping expects mA"),
    ({"Protections/COV/Delay": ("5000", "ms")}, "is given in 'ms', the mapping expects s"),
    ({"Protections/OTD/Threshold": ("3282", "0.1 K")}, "the mapping expects degC"),
    ({"Protections/CUV/Threshold": ("low", "mV")}, "has the value 'low', which is no number"),
    ({"Protections/CUV/Delay": ("-1", "s")}, "is a negative delay"),
    ({"Power/Shutdown/Shutdown Voltage": ("2.7", "V")}, "the mapping expects mV"),
])
def test_a_row_in_another_unit_or_without_a_number_is_refused(change, words):
    with pytest.raises(g.GaugeFileError) as e:
        _settings(_text(**change))
    assert words in str(e.value)


def test_a_slot_without_a_row_keeps_the_base_and_says_so():
    base = {"thresholds": [float(k) for k in range(1, 13)], "delays": list(range(101, 113))}
    s = _settings(_text(**{"Protections/OCD1/Threshold": None, "Protections/OCD1/Delay": None}), base=base)
    assert _item(s, "OCD trip") == {"slot": "OCD trip", "value": 7.0, "unit": "A", "source": "base", "row": None,
                                    "note": "the file has no row Protections / OCD1 / Threshold"}
    assert _item(s, "OCD trip delay")["value"] == 107 and _item(s, "OCD trip delay")["source"] == "base"
    for slot in g.NO_ROW:                                                  # this gauge family has no parameter for them
        assert _item(s, slot)["source"] == "base" and "no recovery delay" in _item(s, slot)["note"]
    assert s["delays"][1] == 102 and s["delays"][3] == 104 and s["delays"][9] == 110 and s["delays"][11] == 112
    assert s["slots_from_file"] == 18 and s["slots_from_base"] == 6
    with pytest.raises(g.GaugeFileError, match="needs 12 thresholds and 12 delays"):
        _settings(_text(), base={"thresholds": [1.0], "delays": [1]})
    with pytest.raises(g.GaugeFileError, match="tick must be a positive time"):
        _settings(_text(), ts_s=0)


def test_what_the_mapping_leaves_out_is_named():
    text = _text(**{"Protections/COV/Threshold High Temp": ("4100", "mV"), "Power/Shutdown/Shutdown Voltage": ("2400", "mV"),
                    "Gas Gauging/Design/Design Capacity mAh": None})
    text += '"Protections","OCC2","Threshold","8000","mA"\n"Protections","OTC","Threshold","45.0","°C"\n'
    s = _settings(text)
    notes = "\n".join(s["notes"])
    assert "COV threshold: the file gives another value for the range(s) High Temp" in notes
    assert "the one slot of the DUT configuration takes 'Threshold Standard Temp High'" in notes
    assert "not mapped (the virtual gauge has no counterpart): OCC2 (second level of the charge over-current protection); OTC" in notes
    assert "Shutdown Voltage: the file says 2400 mV, the virtual gauge has 2700 mV as a constant of its header" in notes
    assert s["constants"]["shutdown_voltage_mv"] == {
        "file": 2400.0, "virtual_gauge": 2700, "applied": False,
        "row": {"class": "Power", "subclass": "Shutdown", "name": "Shutdown Voltage", "value": "2400", "unit": "mV", "line": 8},
        "note": "a build constant of the virtual gauge: the DUT configuration does not carry it, a build of the gauge with "
                "the data flash of the file does"}
    assert ("Shutdown Voltage: the file says 2400 mV, the virtual gauge has 2700 mV as a constant of its header "
            "(dut/examples/gauge_host_smbus/sim/virtual_gauge.h); the DUT configuration does not carry it, a build of the "
            "gauge with the data flash of the file does") in s["notes"]
    assert s["constants"]["design_capacity_mah"]["file"] is None and s["constants"]["design_capacity_mah"]["applied"] is False
    other = _settings(_text(**{"Settings/SMBus/Address": ("0x18", "-"), "Power/Manual FET Control/MFC Delay": ("4", "0.25s")}))
    assert other["constants"]["smbus_address"]["file"] == 0x18 and other["constants"]["smbus_address"]["applied"] is False
    # the two constants of the host firmware stay what its headers say: no build of the platform sets them
    assert other["constants"]["smbus_address"]["note"] == "a constant of the virtual gauge's header: the value of the file is not applied"
    assert all(n.endswith("; the value of the file is not applied") for n in other["notes"] if n.startswith(("Address:", "MFC Delay:")))
    assert any(n.startswith("Address: the file says 0x18, the virtual gauge has 0x16 as a constant") for n in other["notes"])
    assert any(n.startswith("MFC Delay: the file says 4 0.25s, the virtual gauge has 0 0.25s") for n in other["notes"])
    with pytest.raises(g.GaugeFileError, match="is no hexadecimal number"):
        _settings(_text(**{"Settings/SMBus/Address": ("sixteen", "-")}))
    assert s["thresholds"] == BASE["thresholds"]                          # none of it reaches the DUT configuration


def test_a_recovery_threshold_on_the_wrong_side_of_its_trip_threshold_is_named():
    assert _settings(_text())["inconsistent"] == []
    s = _settings(_text(**{"Protections/CUV/Threshold": ("2800", "mV"), "Protections/OTD/Recovery": ("55.0", "°C"),
                           "Protections/OCD/Recovery Threshold": ("-30000", "mA")}))
    assert s["inconsistent"] == ["CUV: the recovery threshold 2.7 V is not above the trip threshold 2.8 V",
                                 "OCD: the recovery threshold -30 A is not above the trip threshold -26.19 A",
                                 "OT: the recovery threshold 55 degC is not below the trip threshold 55 degC"]
    assert sum(n.startswith("inconsistent settings: ") and "fail-safe" in n for n in s["notes"]) == 3
    assert s["thresholds"][2] == 2.8                                    # the values are passed on as the file has them


#: the middle of a sentence about a threshold on the wrong side of 0
CHECKS = "the checks of the virtual gauge and of the example firmware take"
#: the second half of a sentence about a recovery threshold on the other side of 0
GAUGE_TAKES_IT = ("so a current in the other direction releases the protection. The virtual gauge takes it, as the IC does; "
                  "firmware with the configuration check of the example firmware answers it with its fail-safe")


def test_a_threshold_on_the_wrong_side_of_zero_is_named():
    """A cell voltage below 0 and the trip threshold of an over-current protection on the wrong side of 0 are what no
    configuration check of the C code takes: the settings name them before any run, next to what else is wrong."""
    s = _settings(_text(**{"Protections/CUV/Threshold": ("-100", "mV"), "Protections/OCD1/Threshold": ("5000", "mA")}))
    assert s["inconsistent"] == [f"CUV: the trip threshold -0.1 V is below 0; {CHECKS} a threshold of this protection at or above 0 only",
                                 "OCD: the recovery threshold -1 A is not above the trip threshold 5 A",
                                 f"OCD: the trip threshold 5 A is above 0; {CHECKS} the trip threshold of this protection at or below 0 only"]
    assert s["reverse_recovery"] == [] and (s["thresholds"][2], s["thresholds"][6]) == (-0.1, 5.0)    # passed on as the file has them
    assert sum(n.startswith("inconsistent settings: ") and "fail-safe" in n for n in s["notes"]) == 3
    # a temperature has either sign (the shipped under-temperature pair is below 0)
    shipped = _settings(_text())
    assert shipped["thresholds"][10:] == [-20.0, -15.0] and shipped["inconsistent"] == [] and shipped["reverse_recovery"] == []


def test_the_recovery_threshold_of_an_over_current_protection_on_the_other_side_of_zero_is_passed_on_and_said():
    """A gauge of this family releases an over-current protection on a current in the other direction: its manual
    gives -200 mA as the default of the recovery threshold of OCC and 200 mA as that of OCD (SLUUCP8A, 17.10.6.1 and
    17.10.9.1). The DUT configuration holds both as the file has them. The virtual gauge takes them, as the IC does;
    the example firmware keeps to the contract and does not. The settings say both and call nothing inconsistent."""
    s = _settings(_text(**{"Protections/OCC/Recovery Threshold": ("-200", "mA"),
                           "Protections/OCD/Recovery Threshold": ("200", "mA")}))
    assert s["inconsistent"] == []
    assert s["reverse_recovery"] == [f"OCC: the recovery threshold -0.2 A is a discharge current, {GAUGE_TAKES_IT}",
                                     f"OCD: the recovery threshold 0.2 A is a charge current, {GAUGE_TAKES_IT}"]
    assert [n for n in s["notes"] if n.startswith(g.REVERSE_RECOVERY_NOTE)] == [g.REVERSE_RECOVERY_NOTE + line
                                                                              for line in s["reverse_recovery"]]
    assert (s["thresholds"][5], s["thresholds"][7]) == (-0.2, 0.2)       # passed on as the file has them
    # a recovery threshold at 0 is on no other side
    at_zero = _settings(_text(**{"Protections/OCC/Recovery Threshold": ("0", "mA"),
                                 "Protections/OCD/Recovery Threshold": ("0", "mA")}))
    assert at_zero["inconsistent"] == [] and at_zero["reverse_recovery"] == []
    assert (at_zero["thresholds"][5], at_zero["thresholds"][7]) == (0.0, 0.0)


#: settings stepped through the C code: what is changed in the test file, by name
CONFIGURATIONS = {
    "as shipped": {},
    "current recoveries at 0": {"Protections/OCC/Recovery Threshold": ("0", "mA"), "Protections/OCD/Recovery Threshold": ("0", "mA")},
    "OCC recovery below 0": {"Protections/OCC/Recovery Threshold": ("-200", "mA")},
    "OCD recovery above 0": {"Protections/OCD/Recovery Threshold": ("200", "mA")},
    "both recoveries on the other side": {"Protections/OCC/Recovery Threshold": ("-200", "mA"),
                                          "Protections/OCD/Recovery Threshold": ("200", "mA")},
    "OCC trip below 0": {"Protections/OCC1/Threshold": ("-5000", "mA"), "Protections/OCC/Recovery Threshold": ("-6000", "mA")},
    "OCD trip above 0": {"Protections/OCD1/Threshold": ("5000", "mA"), "Protections/OCD/Recovery Threshold": ("6000", "mA")},
    "CUV trip below 0": {"Protections/CUV/Threshold": ("-100", "mV")},
    "CUV trip above its recovery": {"Protections/CUV/Threshold": ("2800", "mV")},
    "OT recovery at its trip": {"Protections/OTD/Recovery": ("55.0", "\u00b0C")},
    "OT pair below 0": {"Protections/OTD/Threshold": ("-5.0", "\u00b0C"), "Protections/OTD/Recovery": ("-10.0", "\u00b0C")},
    "UT pair above 0": {"Protections/UTD/Threshold": ("5.0", "\u00b0C"), "Protections/UTD/Recovery": ("10.0", "\u00b0C")},
}


def _first_tick(dll, settings: dict) -> int:
    """The status of the first tick of a pack at rest with these settings (-1: the fail-safe)."""
    return TickStepper(DutDll(dll), DutConfig.from_flat(settings["thresholds"], settings["delays"])).step(3.7, 3.7, 0.0, 25.0)


@needs_v2_dll
@pytest.mark.parametrize("name", list(CONFIGURATIONS))
def test_the_settings_say_what_the_example_firmware_refuses(name):
    """What the settings say before a run is the configuration check of the example firmware (config_is_valid in
    dut/examples/protection_v2/bms_protection_v2.c): it answers the inconsistent settings and a recovery threshold on
    the other side of 0 with the fail-safe from the first tick, and no other settings of this list."""
    s = _settings(_text(**CONFIGURATIONS[name]))
    status = _first_tick(DEFAULT_DLL_V2, s)
    assert (status == -1) == bool(s["inconsistent"] or s["reverse_recovery"]), (status, s["inconsistent"], s["reverse_recovery"])


@pytest.fixture(scope="module")
def gauge_example_dll(tmp_path_factory):
    """The shipped gauge example (host firmware, simulated board and the virtual gauge), built from its descriptor."""
    if db.find_vcvars()[0] is None:
        pytest.skip("MSVC x64 not found (vswhere / BMS_VCVARS64)")
    d = json.loads((ROOT / "dut" / "dut_gauge_host_smbus_example.json").read_text(encoding="utf-8"))
    built = db.build_dut([ROOT / s for s in d["sources"]], [ROOT / i for i in d["include_dirs"]],
                         tmp_path_factory.mktemp("gauge_example"))
    assert built.ok, built.reason
    return built.dll


@pytest.mark.parametrize("name", list(CONFIGURATIONS))
def test_the_settings_say_what_the_virtual_gauge_refuses(name, gauge_example_dll):
    """The virtual gauge (setting_is_valid in dut/examples/gauge_host_smbus/sim/virtual_gauge.c) answers the
    inconsistent settings with the fail-safe from the first tick and no other: a recovery threshold of an
    over-current protection on the other side of 0 is a setting that it takes, as its IC does."""
    s = _settings(_text(**CONFIGURATIONS[name]))
    status = _first_tick(gauge_example_dll, s)
    assert (status == -1) == bool(s["inconsistent"]), (status, s["inconsistent"], s["reverse_recovery"])


def test_the_slots_that_differ_from_the_requirement_set_are_listed():
    s = _settings(_text(**{"Protections/CUV/Threshold": ("2800", "mV"), "Protections/OCD1/Delay": ("3", "s")}))
    assert g.differences(s, BASE) == [
        {"slot": "CUV trip", "unit": "V", "value": 2.8, "reference": 2.5, "source": "data flash"},
        {"slot": "OCD trip delay", "unit": "ticks", "value": 30, "reference": 20, "source": "data flash"}]
    with pytest.raises(g.GaugeFileError, match="reference DUT configuration needs"):
        g.differences(s, {"thresholds": [], "delays": []})


def test_the_dut_configuration_file_of_the_settings():
    s = g.gauge_settings(g.read_gg(EXAMPLE), ts_s=0.1, base=BASE)
    params = g.dut_params(s)
    assert params["interface"] == "bms_dut_step_v2/v2" and params["thresholds"] == BASE["thresholds"] and params["delays"] == BASE["delays"]
    assert params["ts_s"] == 0.1 and params["source"]["file"] == "m50t_3s4p_test.gg.csv" and params["source"]["slots_from_file"] == 20
    assert "the oracle NEVER reads it" in params["_comment"] and json.loads(json.dumps(params)) == params


# ------------------------------------------------------------------------------------------- the command
def test_the_command_writes_the_configuration_and_the_mapping(tmp_path, capsys):
    out = tmp_path / "out"
    code = main(["gauge-config", str(EXAMPLE), "--reqset", str(REQSET), "--out", str(out)])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "20 of 24 slots from the file, 4 from REQSET-M50T-3S4P-V0" in printed
    assert "every slot equals the configuration derived from REQSET-M50T-3S4P-V0 at 25 degC, Np 4" in printed
    assert "line 10: Threshold = 2500 mV" in printed and "as in the example" in printed and "0x16 (example: 0x16)" in printed
    params = json.loads((out / "dut_params_gauge.json").read_text(encoding="utf-8"))
    assert params["thresholds"] == BASE["thresholds"] and params["delays"] == BASE["delays"]
    assert params["source"]["base"]["reqset"] == "REQSET-M50T-3S4P-V0" and params["source"]["base"]["np"] == 4
    record = json.loads((out / "gauge_settings.json").read_text(encoding="utf-8"))
    assert record["differences"] == [] and record["base"]["thresholds"] == BASE["thresholds"] and len(record["items"]) == 24


def test_the_command_names_what_differs_and_what_it_cannot_use(tmp_path, capsys):
    changed = tmp_path / "changed.gg.csv"
    changed.write_text(_text(**{"Protections/CUV/Threshold": ("2800", "mV")}), encoding="utf-8")
    assert main(["gauge-config", str(changed), "--reqset", str(REQSET), "--out", str(tmp_path / "a")]) == 0
    printed = capsys.readouterr().out
    assert "1 slot(s) differ from the configuration derived from REQSET-M50T-3S4P-V0" in printed
    assert "CUV trip" in printed and "requirement set: 2.5" in printed and "the runs judge the firmware" in printed
    bad = tmp_path / "bad.gg.csv"
    bad.write_text(_text(**{"Protections/CUV/Threshold": ("2.5", "V")}), encoding="utf-8")
    assert main(["gauge-config", str(bad), "--reqset", str(REQSET), "--out", str(tmp_path / "b")]) == 2
    assert "the mapping expects mV" in capsys.readouterr().err and not (tmp_path / "b").exists()
    assert main(["gauge-config", str(tmp_path / "none.gg.csv"), "--reqset", str(REQSET)]) == 2
    assert "cannot be read" in capsys.readouterr().err
    # until 2026-11-27 a pack the set has no over-current requirement for (Np 3) was refused here with "no DUT
    # configuration can be derived". The lead's decision of that day: a gauge has its settings whatever the set covers,
    # so the file supplies those channels (tests/python/test_gauge_np.py); refused is only a slot nobody holds
    assert main(["gauge-config", str(EXAMPLE), "--reqset", str(REQSET), "--np", "3", "--out", str(tmp_path / "c")]) == 0
    assert "no requirement judges that channel at these conditions" in capsys.readouterr().out
    lacking = tmp_path / "lacking.gg.csv"
    lacking.write_text(_text(**{"Protections/OCD1/Threshold": None}), encoding="utf-8")
    assert main(["gauge-config", str(lacking), "--reqset", str(REQSET), "--np", "3", "--out", str(tmp_path / "d")]) == 2
    assert "no value for OCD trip" in capsys.readouterr().err and not (tmp_path / "d").exists()


@needs_v2_dll
def test_a_data_flash_that_is_not_what_the_requirements_ask_fails_where_it_differs(tmp_path, capsys):
    """The CUV threshold of the data flash is 2.6 V instead of the required 2.5 V: the firmware then trips early, and
    the suite says so on the CUV scenarios; with the settings of the test file the counts are those of the reference."""
    changed = tmp_path / "changed.gg.csv"
    changed.write_text(_text(**{"Protections/CUV/Threshold": ("2600", "mV")}), encoding="utf-8")
    counts = {}
    for name, file in (("as_required", EXAMPLE), ("changed", changed)):
        assert main(["gauge-config", str(file), "--reqset", str(REQSET), "--out", str(tmp_path / name)]) == 0
        code = main(["suite", str(SCENARIOS), "--reqset", str(REQSET), "--dut-params", str(tmp_path / name / "dut_params_gauge.json"),
                     "--out", str(tmp_path / f"{name}.json")])
        counts[name] = (code, json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))["counts"])
    capsys.readouterr()
    assert counts["as_required"] == (0, {"PASS": 167, "INCONCLUSIVE": 7})
    code, changed_counts = counts["changed"]
    assert code == 1 and changed_counts == {"PASS": 163, "INCONCLUSIVE": 7, "FAIL": 4}
    rows = [json.loads(line) for line in (tmp_path / "changed.jsonl").read_text(encoding="utf-8").splitlines()]
    failed = [r for r in rows if r["verdict"] == "FAIL"]
    assert failed and all(any("CUV" in req for req in r["verifies"]) for r in failed), sorted({r["scenario_id"] for r in failed})
