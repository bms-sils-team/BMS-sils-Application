"""Settings of a gauge IC as the DUT configuration of the platform: a TI data flash export (.gg.csv) read by code.

A pack with a gauge IC and a host MCU keeps its protection settings in the data flash of the gauge. The tools of the
manufacturer export that data flash as a text file ("Texas Instruments Data Flash File", .gg.csv): comment lines that
start with ``*`` and then one line per parameter, ``"Class","Subclass","Parameter","Value","Units"``. In the example
dut/examples/gauge_host_smbus the virtual gauge stands for the gauge IC, and the DUT configuration of the platform
(12 thresholds, 12 delays) plays the part of its data flash. This module turns the one into the other:

* :func:`read_gg` reads the file as it is (nothing is guessed: a line that is no comment and no five-field row is
  refused with its line number, and so is a parameter that is given twice);
* :func:`gauge_settings` maps the few settings the virtual gauge has (decision of the team lead of 2026-11-16: the
  parts the host firmware uses and the main thresholds, COV, CUV, OCC, OCD, with the temperature pair, not every
  parameter of the gauge) onto the slots of the DUT configuration, converts the units of the gauge (mV, mA, s, degC)
  into those of the contract (V, A, ticks, degC) and says for every slot where its value comes from;
* :func:`dut_params` writes the DUT configuration that ``--dut-params`` of the runners takes;
* :func:`differences` lists the slots that differ from another DUT configuration, in practice the one derived from
  the requirement set: a gauge whose data flash is not what the requirements ask for shows here before any run, and
  as FAIL in the runs.

No language model is involved: the mapping is the table :data:`MAPPING`, written for the parameter names of the
BQ41Z50 family (technical reference manual SLUUCP8A, chapter 2, first-level protections, and section 5.4.1, shutdown).
What the table does not map is reported, never silently used: the second protection level (OCC2, OCD2), the hardware
protections, the charge-direction temperature pair (OTC, UTC), the other temperature ranges of COV, permanent failure,
charging algorithm and gauging parameters. Slots of the DUT configuration that have no data flash row (the recovery
delays of COV, CUV, OT and UT: this gauge recovers without a delay of its own) keep the value of the base
configuration, and the result says so.

Four settings are constants of the example's headers and not part of the DUT configuration: the shutdown voltage and
the design capacity of the virtual gauge, and the two the host firmware depends on, the SMBus address it talks to and
the delay of the manual FET control. The file's values are read and compared with those constants, and a difference
is reported as not applied.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from pathlib import Path
from typing import Optional

SCHEMA = "bms_sils.gauge_settings/1"
FAMILY = "TI BQ41Z50 family (parameter names of SLUUCP8A)"
#: the slots of the DUT configuration, in the order of the contract (dut/interface/bms_dut_v2.h)
CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
THRESHOLD_SLOTS = tuple(f"{c} {kind}" for c in CHANNELS for kind in ("trip", "recovery"))
DELAY_SLOTS = tuple(f"{c} {kind} delay" for c in CHANNELS for kind in ("trip", "recovery"))
#: the protections whose recovery threshold lies above the trip threshold (the others recover below it)
RECOVERY_ABOVE_TRIP = ("CUV", "OCD", "UT")
#: constants of dut/examples/gauge_host_smbus/sim/virtual_gauge.h that a data flash also holds
VIRTUAL_GAUGE_CONSTANTS = {"shutdown_voltage_mv": 2700, "design_capacity_mah": 19440, "smbus_address": 0x16,
                           "mfc_delay_quarter_s": 0}

# slot -> (class, subclass, parameter, unit of the file, factor into the unit of the slot)
MAPPING = {
    "COV trip": ("Protections", "COV", "Threshold Standard Temp High", "mV", 1e-3),
    "COV recovery": ("Protections", "COV", "Recovery Standard Temp High", "mV", 1e-3),
    "COV trip delay": ("Protections", "COV", "Delay", "s", 1.0),
    "CUV trip": ("Protections", "CUV", "Threshold", "mV", 1e-3),
    "CUV recovery": ("Protections", "CUV", "Recovery", "mV", 1e-3),
    "CUV trip delay": ("Protections", "CUV", "Delay", "s", 1.0),
    "OCC trip": ("Protections", "OCC1", "Threshold", "mA", 1e-3),
    "OCC recovery": ("Protections", "OCC", "Recovery Threshold", "mA", 1e-3),
    "OCC trip delay": ("Protections", "OCC1", "Delay", "s", 1.0),
    "OCC recovery delay": ("Protections", "OCC", "Recovery Delay", "s", 1.0),
    "OCD trip": ("Protections", "OCD1", "Threshold", "mA", 1e-3),
    "OCD recovery": ("Protections", "OCD", "Recovery Threshold", "mA", 1e-3),
    "OCD trip delay": ("Protections", "OCD1", "Delay", "s", 1.0),
    "OCD recovery delay": ("Protections", "OCD", "Recovery Delay", "s", 1.0),
    "OT trip": ("Protections", "OTD", "Threshold", "degC", 1.0),
    "OT recovery": ("Protections", "OTD", "Recovery", "degC", 1.0),
    "OT trip delay": ("Protections", "OTD", "Delay", "s", 1.0),
    "UT trip": ("Protections", "UTD", "Threshold", "degC", 1.0),
    "UT recovery": ("Protections", "UTD", "Recovery", "degC", 1.0),
    "UT trip delay": ("Protections", "UTD", "Delay", "s", 1.0),
}
#: the constants of the virtual gauge and of the host firmware: name -> (class, subclass, parameter, unit of the file,
#: how the value is written). The SMBus address is the one the host talks to (hexadecimal digits in the file), the MFC
#: delay the time between the manual FET control command and the FETs switching (the virtual gauge acts in the same tick)
CONSTANT_ROWS = {"shutdown_voltage_mv": ("Power", "Shutdown", "Shutdown Voltage", "mV", "number"),
                 "design_capacity_mah": ("Gas Gauging", "Design", "Design Capacity mAh", "mAh", "number"),
                 "smbus_address": ("Settings", "SMBus", "Address", "-", "hex"),
                 "mfc_delay_quarter_s": ("Power", "Manual FET Control", "MFC Delay", "0.25s", "number")}
#: slots without a data flash row in this family: the gauge recovers these protections without a delay of its own
NO_ROW = ("COV recovery delay", "CUV recovery delay", "OT recovery delay", "UT recovery delay")
#: the other temperature ranges of COV, which the one COV slot cannot hold
COV_RANGES = ("Low Temp", "Standard Temp Low", "Standard Temp High", "High Temp", "Rec Temp")
#: subclasses of the class Protections that the virtual gauge has no counterpart for
NOT_MODELLED = {"OCC2": "second level of the charge over-current protection", "OCD2": "second level of the discharge over-current protection",
                "CUVC": "compensated cell under-voltage", "AOCD": "hardware over-current in discharge", "AOCC": "hardware over-current in charge",
                "AOLD": "hardware overload in discharge", "ASCC": "hardware short circuit in charge", "ASCD": "hardware short circuit in discharge",
                "OTC": "over-temperature in charge (one over-temperature setting serves both directions)",
                "UTC": "under-temperature in charge (one under-temperature setting serves both directions)",
                "OTF": "FET over-temperature", "DCOT": "discharge cut-off over-temperature", "HWD": "host watchdog",
                "PTO": "precharge timeout", "CTO": "charge timeout", "OC": "overcharge", "CHGV": "charging voltage",
                "CHGC": "charging current", "PCHGC": "precharging current"}
_DEGREE_UNITS = {"degc", "°c", "c"}


class GaugeFileError(ValueError):
    """The settings file cannot be used; ``str(e)`` is one English sentence."""


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def parse_gg(text: str) -> dict:
    """The rows of a data flash export given as text: {"comments": [...], "rows": [{class, subclass, name, value,
    unit, line}]}. GaugeFileError for a line that is neither a comment (``*``) nor five quoted fields, for an empty
    name, for a parameter given twice, and for a text without any row."""
    comments, rows, seen = [], [], {}
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        if line.lstrip().startswith("*"):
            comments.append(line.lstrip()[1:].strip())
            continue
        try:
            fields = next(csv.reader(io.StringIO(line)))
        except (csv.Error, StopIteration):
            fields = []
        if len(fields) != 5:
            raise GaugeFileError(f"line {number} is neither a comment (*) nor a row of five fields "
                                 f"(class, subclass, parameter, value, units): {line.strip()[:80]!r}")
        cls, subclass, name, value, unit = (f.strip() for f in fields)
        if not cls or not name:
            raise GaugeFileError(f"line {number} names no class or no parameter")
        key = (cls, subclass, name)
        if key in seen:
            raise GaugeFileError(f"line {number} gives {' / '.join(key)} again (first on line {seen[key]})")
        seen[key] = number
        rows.append({"class": cls, "subclass": subclass, "name": name, "value": value, "unit": unit, "line": number})
    if not rows:
        raise GaugeFileError("the file holds no parameter row (class, subclass, parameter, value, units)")
    return {"comments": comments, "rows": rows}


def read_gg(path) -> dict:
    """A data flash export read from ``path``: what :func:`parse_gg` returns plus ``file`` (its name) and ``sha256``
    (of its bytes). GaugeFileError when the file cannot be read or is no such export."""
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as e:
        raise GaugeFileError(f"{p} cannot be read ({e.strerror or e})") from None
    try:
        gg = parse_gg(_decode(raw))
    except GaugeFileError as e:
        raise GaugeFileError(f"{p.name}: {e}") from None
    return {**gg, "file": p.name, "sha256": hashlib.sha256(raw).hexdigest()}


def find_row(gg: dict, cls: str, subclass: str, name: str) -> Optional[dict]:
    """The row of a parameter, or None. Names compare without regard to case and to the space around them."""
    want = (cls.strip().lower(), subclass.strip().lower(), name.strip().lower())
    for row in gg["rows"]:
        if (row["class"].lower(), row["subclass"].lower(), row["name"].lower()) == want:
            return row
    return None


def _number(row: dict, unit: str, what: str) -> float:
    """The value of a row as a number, after checking that the file gives it in the unit the mapping expects."""
    given = row["unit"].strip().lower()
    expected = unit.lower()
    ok = given in _DEGREE_UNITS or (given.endswith("c") and len(given) == 2) if expected == "degc" else given == expected
    if not ok:
        raise GaugeFileError(f"{what} (line {row['line']}) is given in {row['unit']!r}, the mapping expects {unit}")
    try:
        value = float(row["value"])
    except ValueError:
        raise GaugeFileError(f"{what} (line {row['line']}) has the value {row['value']!r}, which is no number") from None
    if not math.isfinite(value):
        raise GaugeFileError(f"{what} (line {row['line']}) is not a finite number")
    return value


def _row_ref(row: dict) -> dict:
    return {k: row[k] for k in ("class", "subclass", "name", "value", "unit", "line")}


def gauge_settings(gg: dict, *, ts_s: float, base: dict) -> dict:
    """The DUT configuration a data flash export stands for.

    ``ts_s`` is the tick of the run (delays become ticks); ``base`` is a DUT configuration ({"thresholds": [12],
    "delays": [12]}), usually the one derived from the requirement set: a slot the file has no row for keeps its value.
    Returns {"thresholds", "delays", "items", "constants", "inconsistent", "notes", ...}: ``items`` holds one entry
    per slot with its value, its unit, ``source`` ("data flash" or "base") and the row it was read from; ``constants``
    the two settings of the virtual gauge that are constants of its header, with the value of the file and whether it
    is applied; ``inconsistent`` the protections whose recovery threshold lies on the wrong side of the trip threshold;
    ``notes`` all of that and what the mapping left out or rounded. GaugeFileError for a row in another unit than the mapping expects,
    a value that is no number, a delay that is not positive, or a base that is no DUT configuration."""
    if not (isinstance(ts_s, (int, float)) and ts_s > 0):
        raise GaugeFileError(f"the tick must be a positive time in seconds (it is {ts_s!r})")
    thresholds, delays = list(base.get("thresholds") or []), list(base.get("delays") or [])
    if len(thresholds) != 12 or len(delays) != 12:
        raise GaugeFileError("the base DUT configuration needs 12 thresholds and 12 delays")
    items, notes = [], []
    for index, slot in enumerate(THRESHOLD_SLOTS):
        cls, subclass, name, unit, factor = MAPPING[slot]
        row = find_row(gg, cls, subclass, name)
        slot_unit = "degC" if unit == "degC" else {"mV": "V", "mA": "A"}[unit]
        if row is None:
            items.append({"slot": slot, "value": float(thresholds[index]), "unit": slot_unit, "source": "base", "row": None,
                          "note": f"the file has no row {cls} / {subclass} / {name}"})
            continue
        value = _number(row, unit, f"{cls} / {subclass} / {name}") * factor
        thresholds[index] = round(value, 6)
        items.append({"slot": slot, "value": thresholds[index], "unit": slot_unit, "source": "data flash", "row": _row_ref(row),
                      "note": ""})
    for index, slot in enumerate(DELAY_SLOTS):
        if slot not in MAPPING:
            items.append({"slot": slot, "value": int(delays[index]), "unit": "ticks", "source": "base", "row": None,
                          "note": "this gauge has no recovery delay for the protection (it recovers without one)"})
            continue
        cls, subclass, name, unit, _factor = MAPPING[slot]
        row = find_row(gg, cls, subclass, name)
        if row is None:
            items.append({"slot": slot, "value": int(delays[index]), "unit": "ticks", "source": "base", "row": None,
                          "note": f"the file has no row {cls} / {subclass} / {name}"})
            continue
        seconds = _number(row, unit, f"{cls} / {subclass} / {name}")
        if seconds < 0:
            raise GaugeFileError(f"{cls} / {subclass} / {name} (line {row['line']}) is a negative delay")
        ticks = max(1, int(round(seconds / ts_s)))
        note = ""
        if abs(ticks * ts_s - seconds) > 1e-9:
            note = f"{seconds:g} s is not a whole number of ticks of {ts_s:g} s; the nearest (at least 1) is used"
            notes.append(f"{slot}: {note}")
        delays[index] = ticks
        items.append({"slot": slot, "value": ticks, "unit": "ticks", "source": "data flash", "row": _row_ref(row), "note": note})
    assert set(NO_ROW) == set(DELAY_SLOTS) - set(MAPPING)
    # the one COV slot takes the standard range; say so when the other temperature ranges of the file differ
    for kind, used in (("Threshold", MAPPING["COV trip"][2]), ("Recovery", MAPPING["COV recovery"][2])):
        values = {r: find_row(gg, "Protections", "COV", f"{kind} {r}") for r in COV_RANGES}
        other = sorted(r for r, row in values.items() if row is not None and values.get("Standard Temp High") is not None
                       and row["value"] != values["Standard Temp High"]["value"])
        if other:
            notes.append(f"COV {kind.lower()}: the file gives another value for the range(s) {', '.join(other)}; the "
                         f"one slot of the DUT configuration takes '{used}'")
    present = sorted({r["subclass"] for r in gg["rows"] if r["class"].lower() == "protections"} & set(NOT_MODELLED))
    if present:
        notes.append("not mapped (the virtual gauge has no counterpart): "
                     + "; ".join(f"{s} ({NOT_MODELLED[s]})" for s in present))
    constants = {}
    for key, (cls, subclass, name, unit, written) in CONSTANT_ROWS.items():
        row = find_row(gg, cls, subclass, name)
        in_header = VIRTUAL_GAUGE_CONSTANTS[key]
        if row is None:
            constants[key] = {"file": None, "virtual_gauge": in_header, "applied": False, "row": None,
                              "note": f"the file has no row {cls} / {subclass} / {name}"}
            continue
        if written == "hex":
            try:
                value = float(int(row["value"].strip().removeprefix("0x").removeprefix("0X"), 16))
            except ValueError:
                raise GaugeFileError(f"{cls} / {subclass} / {name} (line {row['line']}) has the value {row['value']!r}, which "
                                     "is no hexadecimal number") from None
        else:
            value = _number(row, unit, f"{cls} / {subclass} / {name}")
        same = abs(value - in_header) < 1e-9
        constants[key] = {"file": value, "virtual_gauge": in_header, "applied": same, "row": _row_ref(row),
                          "note": "" if same else "a constant of the virtual gauge's header: the value of the file is not applied"}
        if not same:
            shown = (f"0x{int(value):02X}", f"0x{in_header:02X}") if written == "hex" else (f"{value:g} {unit}", f"{in_header} {unit}")
            notes.append(f"{name}: the file says {shown[0]}, the virtual gauge has {shown[1]} as a constant of its "
                         "header (dut/examples/gauge_host_smbus/sim/virtual_gauge.h); the value of the file is not applied")
    # a recovery threshold on the wrong side of its trip threshold: firmware that checks its configuration (the
    # example does) answers such settings with its fail-safe in every tick, so say it before any run
    inconsistent = []
    for k, channel in enumerate(CHANNELS):
        trip, recovery = float(thresholds[2 * k]), float(thresholds[2 * k + 1])
        above = channel in RECOVERY_ABOVE_TRIP
        if (recovery <= trip) if above else (recovery >= trip):
            unit = items[2 * k]["unit"]
            inconsistent.append(f"{channel}: the recovery threshold {recovery:g} {unit} is not {'above' if above else 'below'} the "
                                f"trip threshold {trip:g} {unit}")
    notes += [f"inconsistent settings: {line} (firmware that checks its configuration answers with its fail-safe)"
              for line in inconsistent]
    mapped = sum(1 for i in items if i["source"] == "data flash")
    return {"schema": SCHEMA, "family": FAMILY, "file": gg.get("file"), "sha256": gg.get("sha256"), "ts_s": float(ts_s),
            "rows_in_file": len(gg["rows"]), "slots_from_file": mapped, "slots_from_base": len(items) - mapped,
            "thresholds": thresholds, "delays": [int(d) for d in delays], "items": items, "constants": constants,
            "inconsistent": inconsistent, "notes": notes}


def dut_params(settings: dict) -> dict:
    """The DUT configuration file of the runners (``--dut-params``) for these settings (DUT data: the firmware gets
    it, the oracle never reads it)."""
    return {"_comment": "DUT configuration read from a gauge data flash export by bms_core.gauge_gg (DUT data: the harness "
                        "passes it to the C code, the oracle NEVER reads it). Slot order: COV trip/rec, CUV trip/rec, OCC "
                        "trip/rec, OCD trip/rec, OT trip/rec, UT trip/rec; delays in ticks of ts_s.",
            "interface": "bms_dut_step_v2/v2", "thresholds": list(settings["thresholds"]), "delays": list(settings["delays"]),
            "ts_s": settings["ts_s"],
            "source": {"kind": "gauge data flash export", "file": settings.get("file"), "sha256": settings.get("sha256"),
                       "slots_from_file": settings["slots_from_file"], "slots_from_base": settings["slots_from_base"]}}


def differences(settings: dict, reference: dict) -> list:
    """The slots whose value differs from ``reference`` ({"thresholds": [12], "delays": [12]}), as
    [{slot, unit, value, reference, source}]: where the data flash is not what the reference (the requirement set)
    asks for. Thresholds compare within 1e-6, delays exactly."""
    out = []
    ref_thr, ref_dly = list(reference.get("thresholds") or []), list(reference.get("delays") or [])
    if len(ref_thr) != 12 or len(ref_dly) != 12:
        raise GaugeFileError("the reference DUT configuration needs 12 thresholds and 12 delays")
    by_slot = {i["slot"]: i for i in settings["items"]}
    for index, slot in enumerate(THRESHOLD_SLOTS):
        if abs(float(settings["thresholds"][index]) - float(ref_thr[index])) > 1e-6:
            out.append({"slot": slot, "unit": by_slot[slot]["unit"], "value": settings["thresholds"][index],
                        "reference": float(ref_thr[index]), "source": by_slot[slot]["source"]})
    for index, slot in enumerate(DELAY_SLOTS):
        if int(settings["delays"][index]) != int(ref_dly[index]):
            out.append({"slot": slot, "unit": "ticks", "value": int(settings["delays"][index]), "reference": int(ref_dly[index]),
                        "source": by_slot[slot]["source"]})
    return out
