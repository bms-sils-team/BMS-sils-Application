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
is reported: the DUT configuration cannot carry it.

The rest of the data flash that the virtual gauge has (dut/examples/gauge_host_smbus/sim/virtual_gauge.h: the flags
FD, FC, TD and TC, the charge termination, the permanent failures SUV and SOV, the shutdown by command, the cell
count, with the shutdown voltage and the design capacity) are build constants of its header. A build takes them from
the file through one more source file:

* :func:`flash_constants` maps the rows of the file onto those constants (the table :data:`FLASH_NUMBERS` and the
  words of :data:`FLASH_WORDS`), checks every value against the range the manual gives for it and says for every
  constant whether its value comes from the file or stays the one of the header;
* :func:`flash_source` writes the C file that defines the constants the file has a row for and then includes
  ``virtual_gauge.c``. In the list of sources of a build this file takes the place of ``virtual_gauge.c``; nothing of
  the virtual gauge, the contract or the builder changes for it;
* :func:`build_file` hands both to a build that compiles a copy of the gauge (an approved adapter:
  bms_core.adapter_ai.gauge_build), which does not read exports itself.

A gauge IC of another family has other parameter names, other units and another file format, and this module has
no table for it. Its settings come another way (since 2026-11-18): the request for an adapter draft carries the
export and the documents of the IC, the model lists what it read in ``mapping.gauge_settings`` (the slot, the value
in the unit of the contract, the parameter of the export, how the one becomes the other, the page that says so),
and a person compares the entries with the export and approves the adapter. :func:`drafted_settings` puts such
approved entries into the slots of the DUT configuration and turns seconds into ticks; :func:`drafted_dut_params`
writes the file. Both read no document and call no model.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "bms_sils.gauge_settings/1"
FAMILY = "TI BQ41Z50 family (parameter names of SLUUCP8A)"
#: the slots of the DUT configuration, in the order of the contract (dut/interface/bms_dut_v2.h)
CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
THRESHOLD_SLOTS = tuple(f"{c} {kind}" for c in CHANNELS for kind in ("trip", "recovery"))
DELAY_SLOTS = tuple(f"{c} {kind} delay" for c in CHANNELS for kind in ("trip", "recovery"))
#: the protections whose recovery threshold lies above the trip threshold (the others recover below it)
RECOVERY_ABOVE_TRIP = ("CUV", "OCD", "UT")
#: the side of 0 the trip threshold of a protection lies on: +1 at or above 0 (cell voltages, charge current), -1 at
#: or below 0 (discharge current); a temperature has either sign. It is the rule of the configuration checks in C:
#: PROTECTION_SIGN of the virtual gauge (dut/examples/gauge_host_smbus/sim/virtual_gauge.c) and CHANNEL_SIGN of the
#: example firmware (dut/examples/protection_v2/bms_protection_v2.c)
THRESHOLD_SIGN = {"COV": 1, "CUV": 1, "OCC": 1, "OCD": -1}
#: the protections whose recovery threshold has either sign for the virtual gauge (RECOVERY_HAS_THE_SIGN in
#: virtual_gauge.c, since 2026-11-18): an over-current protection, which its IC releases at or below (OCC) or at or
#: above (OCD) the recovery threshold, by default on a current in the other direction. The example firmware keeps
#: to the contract and takes the recovery threshold on the side of its trip threshold only
RECOVERY_EITHER_SIGN = ("OCC", "OCD")
#: how the note about a recovery threshold on the other side of 0 begins
REVERSE_RECOVERY_NOTE = "recovery by a current in the other direction: "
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
#: the two of CONSTANT_ROWS that are build constants of the virtual gauge: a build with the data flash of the file
#: (flash_constants, flash_source) sets them; the other two are constants of the host firmware
FLASH_BUILD_CONSTANTS = ("shutdown_voltage_mv", "design_capacity_mah")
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
    is applied; ``inconsistent`` what the configuration checks of the C code refuse in the thresholds (a recovery
    threshold on the wrong side of its trip threshold, a threshold on the wrong side of 0); ``reverse_recovery`` the
    over-current protections whose recovery threshold lies on the other side of 0, which the virtual gauge takes and
    the example firmware does not;
    ``notes`` all of that and what the mapping left out or rounded. GaugeFileError for a row in another unit than the mapping expects,
    a value that is no number, a delay that is not positive, or a base that is no DUT configuration.

    A slot of ``base`` may be None (addition of 2026-11-27; bms_core.dut_config.derive_partial_dut_config): the
    requirement set states nothing for that slot at the conditions of the pack, for example no over-current
    requirement for its parallel count. The export then has to hold the slot: the settings of a gauge IC do not depend
    on what a requirement set covers. ``slots_without_base`` lists those slots; a slot that neither the file nor the
    base holds is a GaugeFileError that names it."""
    if not (isinstance(ts_s, (int, float)) and ts_s > 0):
        raise GaugeFileError(f"the tick must be a positive time in seconds (it is {ts_s!r})")
    thresholds, delays = list(base.get("thresholds") or []), list(base.get("delays") or [])
    if len(thresholds) != 12 or len(delays) != 12:
        raise GaugeFileError("the base DUT configuration needs 12 thresholds and 12 delays")
    without_base = [slot for slot, value in zip(THRESHOLD_SLOTS + DELAY_SLOTS, thresholds + delays) if value is None]
    items, notes, unfilled = [], [], []
    for index, slot in enumerate(THRESHOLD_SLOTS):
        cls, subclass, name, unit, factor = MAPPING[slot]
        row = find_row(gg, cls, subclass, name)
        slot_unit = "degC" if unit == "degC" else {"mV": "V", "mA": "A"}[unit]
        if row is None:
            if thresholds[index] is None:
                unfilled.append(f"{slot} ({cls} / {subclass} / {name})")
                continue
            items.append({"slot": slot, "value": float(thresholds[index]), "unit": slot_unit, "source": "base", "row": None,
                          "note": f"the file has no row {cls} / {subclass} / {name}"})
            continue
        value = _number(row, unit, f"{cls} / {subclass} / {name}") * factor
        thresholds[index] = round(value, 6)
        items.append({"slot": slot, "value": thresholds[index], "unit": slot_unit, "source": "data flash", "row": _row_ref(row),
                      "note": ""})
    for index, slot in enumerate(DELAY_SLOTS):
        if slot not in MAPPING:
            if delays[index] is None:
                unfilled.append(f"{slot} (this gauge has no row for it)")
                continue
            items.append({"slot": slot, "value": int(delays[index]), "unit": "ticks", "source": "base", "row": None,
                          "note": "this gauge has no recovery delay for the protection (it recovers without one)"})
            continue
        cls, subclass, name, unit, _factor = MAPPING[slot]
        row = find_row(gg, cls, subclass, name)
        if row is None:
            if delays[index] is None:
                unfilled.append(f"{slot} ({cls} / {subclass} / {name})")
                continue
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
    if unfilled:
        raise GaugeFileError("no value for " + "; ".join(unfilled) + ": the file has no row for "
                             + ("it" if len(unfilled) == 1 else "them") + ", and the requirement set states nothing for "
                             + ("this slot" if len(unfilled) == 1 else "these slots") + " at the conditions of the pack")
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
        by_build = key in FLASH_BUILD_CONSTANTS
        constants[key] = {"file": value, "virtual_gauge": in_header, "applied": same, "row": _row_ref(row),
                          "note": "" if same else
                          ("a build constant of the virtual gauge: the DUT configuration does not carry it, a build of the "
                           "gauge with the data flash of the file does") if by_build else
                          "a constant of the virtual gauge's header: the value of the file is not applied"}
        if not same:
            shown = (f"0x{int(value):02X}", f"0x{in_header:02X}") if written == "hex" else (f"{value:g} {unit}", f"{in_header} {unit}")
            notes.append(f"{name}: the file says {shown[0]}, the virtual gauge has {shown[1]} as a constant of its "
                         "header (dut/examples/gauge_host_smbus/sim/virtual_gauge.h); "
                         + ("the DUT configuration does not carry it, a build of the gauge with the data flash of the file "
                            "does" if by_build else "the value of the file is not applied"))
    inconsistent, reverse = _inconsistent(thresholds, items), _reverse_recovery(thresholds, items)
    notes += [f"inconsistent settings: {line} (firmware that checks its configuration answers with its fail-safe)"
              for line in inconsistent]
    notes += [REVERSE_RECOVERY_NOTE + line for line in reverse]
    mapped = sum(1 for i in items if i["source"] == "data flash")
    return {"schema": SCHEMA, "family": FAMILY, "file": gg.get("file"), "sha256": gg.get("sha256"), "ts_s": float(ts_s),
            "rows_in_file": len(gg["rows"]), "slots_from_file": mapped, "slots_from_base": len(items) - mapped,
            "thresholds": thresholds, "delays": [int(d) for d in delays], "items": items, "constants": constants,
            "inconsistent": inconsistent, "reverse_recovery": reverse, "notes": notes, "slots_without_base": without_base}


def _inconsistent(thresholds, items) -> list:
    """What the configuration checks of the C code refuse in these thresholds, the one of the virtual gauge and the
    one of the example firmware alike, as sentences: a recovery threshold on the wrong side of its trip threshold,
    a threshold of a cell voltage below 0, and the trip threshold of an over-current protection on the wrong side of
    0 (THRESHOLD_SIGN). The virtual gauge and firmware that checks its configuration (the examples do) answer such
    settings with the fail-safe in every tick, so the settings say it before any run. The recovery threshold of an
    over-current protection on the other side of 0 is not in this list: :func:`_reverse_recovery`."""
    out = []
    for k, channel in enumerate(CHANNELS):
        trip, recovery = float(thresholds[2 * k]), float(thresholds[2 * k + 1])
        unit = items[2 * k]["unit"]
        above = channel in RECOVERY_ABOVE_TRIP
        if (recovery <= trip) if above else (recovery >= trip):
            out.append(f"{channel}: the recovery threshold {recovery:g} {unit} is not {'above' if above else 'below'} the "
                       f"trip threshold {trip:g} {unit}")
        sign = THRESHOLD_SIGN.get(channel, 0)
        either = channel in RECOVERY_EITHER_SIGN
        for kind, value in (("trip", trip), ("recovery", recovery)):
            if either and kind == "recovery":
                continue
            if (sign > 0 and value < 0) or (sign < 0 and value > 0):
                out.append(f"{channel}: the {kind} threshold {value:g} {unit} is {'below' if sign > 0 else 'above'} 0; the "
                           f"checks of the virtual gauge and of the example firmware take {'the trip' if either else 'a'} "
                           f"threshold of this protection at or {'above' if sign > 0 else 'below'} 0 only")
    return out


def _reverse_recovery(thresholds, items) -> list:
    """The over-current protections whose recovery threshold lies on the other side of 0, as sentences: the recovery
    threshold of OCC is then a discharge current and that of OCD a charge current, and a current in the other
    direction releases the protection. It is what an export holds whose gauge works that way (the defaults of the
    family of the virtual gauge: -200 mA and 200 mA). The virtual gauge takes such settings and recovers as the IC
    does; the example firmware keeps to the contract and answers them with its fail-safe in every tick. Which of
    the two a run meets depends on its DUT, so the settings say both."""
    out = []
    for k, channel in enumerate(CHANNELS):
        if channel not in RECOVERY_EITHER_SIGN:
            continue
        recovery, sign = float(thresholds[2 * k + 1]), THRESHOLD_SIGN[channel]
        if (sign > 0 and recovery < 0) or (sign < 0 and recovery > 0):
            out.append(f"{channel}: the recovery threshold {recovery:g} {items[2 * k]['unit']} is a "
                       f"{'discharge' if sign > 0 else 'charge'} current, so a current in the other direction releases "
                       "the protection. The virtual gauge takes it, as the IC does; firmware with the configuration check "
                       "of the example firmware answers it with its fail-safe")
    return out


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
    asks for. Thresholds compare within 1e-6, delays exactly. A slot the reference holds None for (a channel the
    requirement set states nothing for at these conditions: derive_partial_dut_config) has nothing to compare with and
    is left out; ``settings["slots_without_base"]`` names those slots."""
    out = []
    ref_thr, ref_dly = list(reference.get("thresholds") or []), list(reference.get("delays") or [])
    if len(ref_thr) != 12 or len(ref_dly) != 12:
        raise GaugeFileError("the reference DUT configuration needs 12 thresholds and 12 delays")
    by_slot = {i["slot"]: i for i in settings["items"]}
    for index, slot in enumerate(THRESHOLD_SLOTS):
        if ref_thr[index] is None:
            continue
        if abs(float(settings["thresholds"][index]) - float(ref_thr[index])) > 1e-6:
            out.append({"slot": slot, "unit": by_slot[slot]["unit"], "value": settings["thresholds"][index],
                        "reference": float(ref_thr[index]), "source": by_slot[slot]["source"]})
    for index, slot in enumerate(DELAY_SLOTS):
        if ref_dly[index] is None:
            continue
        if int(settings["delays"][index]) != int(ref_dly[index]):
            out.append({"slot": slot, "unit": "ticks", "value": int(settings["delays"][index]), "reference": int(ref_dly[index]),
                        "source": by_slot[slot]["source"]})
    return out


#: above this difference between the Design Capacity of a file and the capacity of the pack, capacity_check says that
#: the export may belong to another pack
CAPACITY_DIFFERS_PCT = 10.0


def capacity_check(gg: dict, *, cell_capacity_ah: float, np_cells: int) -> dict:
    """Whether the gauge of an export can hold the capacity of a pack with ``np_cells`` cells in parallel (addition of
    2026-11-27).

    A data flash has no row for the parallel count. The gauge knows the cells in series (DA Configuration) and the
    capacity of the pack (Design Capacity mAh), and nothing else of the pack's shape. So the parallel count of a pack
    is limited only by the largest value the parameter Design Capacity mAh takes (FLASH_NUMBERS: 32767 mAh in this
    family): a pack fits while the capacity of one cell times the parallel count is not above it.

    Returns {"pack_capacity_mah", "limit_mah", "fits", "largest_np" (the largest parallel count of such cells that
    fits), "design_capacity_mah" (the row of the file; None without one), "row", "differs_pct" (the file's value
    against the pack, None without a row), "differs" (beyond CAPACITY_DIFFERS_PCT), "sentences"}. Information for a
    person, not a verdict and not a requirement. GaugeFileError for a capacity or a count that is not positive, and for
    a row in another unit than mAh."""
    try:
        cell_mah, count = float(cell_capacity_ah) * 1000.0, int(np_cells)
    except (TypeError, ValueError):
        raise GaugeFileError("the capacity of a cell and the parallel count must be numbers") from None
    if not (cell_mah > 0 and math.isfinite(cell_mah)) or count < 1:
        raise GaugeFileError("the capacity of a cell must be above 0 and the parallel count at least 1")
    classes, subclass, names, unit, _low, limit = FLASH_NUMBERS["VGAUGE_DESIGN_CAPACITY_MAH"]
    pack_mah = cell_mah * count
    fits, largest = pack_mah <= limit, int(limit // cell_mah)
    what = f"{count} cell{'s' if count != 1 else ''} in parallel of {cell_mah / 1000.0:.2f} Ah"
    if fits:
        sentences = [f"A pack with {what} has {pack_mah:.0f} mAh, within the largest Design Capacity of this gauge family "
                     f"({limit} mAh; up to {largest} such cells in parallel)."]
    else:
        sentences = [f"A pack with {what} has {pack_mah:.0f} mAh, above the largest Design Capacity of this gauge family "
                     f"({limit} mAh): the gauge cannot be set to the capacity of this pack (at most {largest} such cells in "
                     "parallel)."]
    row = _find(gg, classes, subclass, names)
    value, pct = None, None
    if row is not None:
        value = _number(row, unit, f"{classes[0]} / {subclass} / {names[0]}")
        pct = (value - pack_mah) / pack_mah * 100.0
        sentences.append(f"The file sets Design Capacity to {value:g} mAh (line {row['line']}), {abs(pct):.1f} % "
                         f"{'above' if pct >= 0 else 'below'} the capacity of the pack."
                         + (" Check that the export belongs to this pack." if abs(pct) > CAPACITY_DIFFERS_PCT else ""))
    else:
        sentences.append("The file has no row Design Capacity mAh.")
    return {"pack_capacity_mah": pack_mah, "limit_mah": int(limit), "fits": bool(fits), "largest_np": largest,
            "design_capacity_mah": value, "row": _row_ref(row) if row is not None else None, "differs_pct": pct,
            "differs": pct is not None and abs(pct) > CAPACITY_DIFFERS_PCT, "sentences": sentences}


# ------------------------------------------------------------------------- settings of a gauge IC without a table here
DRAFTED_SCHEMA = "bms_sils.gauge_settings_drafted/1"
DRAFTED_FAMILY = "read by an adapter draft from the attached documents of the gauge IC, approved by a person"
#: the unit in which an entry gives the value of its slot: those of the contract, and seconds for a delay
SLOT_UNITS = {**{f"{c} {kind}": ("V" if c in ("COV", "CUV") else "A" if c in ("OCC", "OCD") else "degC")
                 for c in CHANNELS for kind in ("trip", "recovery")}, **{slot: "s" for slot in DELAY_SLOTS}}
_ENTRY_TEXTS = ("parameter", "raw", "how", "source")


def drafted_settings(entries, *, ts_s: float, base: dict, origin: Optional[dict] = None) -> dict:
    """The DUT configuration that approved entries stand for: the settings of a gauge IC whose export this module has
    no table for. The entries are those of ``mapping.gauge_settings`` of an adapter draft (bms_core/adapter_ai.py,
    rule 14 of its request): a language model read them from the export of the settings and the documents of the IC,
    and a person compared them with the export and approved the adapter. This function reads no document and calls
    no model. It puts the approved numbers into the slots of the contract and turns seconds into ticks.

    An entry is {"slot", "value", "unit", "parameter", "raw", "how", "source"}: the slot ("COV trip", "OCD recovery
    delay", ...), its value in the unit of SLOT_UNITS, and what the export says and where. ``ts_s`` is the tick of
    the run; ``base`` a DUT configuration ({"thresholds": [12], "delays": [12]}), usually the one derived from the
    requirement set: a slot without an entry keeps its value. ``origin`` goes into the result as it is (who approved,
    which documents): this function does not check it.

    Returns what gauge_settings returns, as far as it applies: {"thresholds", "delays", "items", "inconsistent",
    "reverse_recovery", "notes", ...}. An item has ``source`` "adapter draft" with its ``entry``, or "base". An entry
    that is a faithful reading of the export can still be a value that a DUT does not take: it is passed on as it is
    and named in ``inconsistent`` or ``reverse_recovery``. GaugeFileError for entries
    that are no list of entries, a slot that does not exist or is given twice, a value in another unit than its slot
    has, a value that is no finite number, a negative delay, or a base that is no DUT configuration."""
    if not (isinstance(ts_s, (int, float)) and not isinstance(ts_s, bool) and ts_s > 0):
        raise GaugeFileError(f"the tick must be a positive time in seconds (it is {ts_s!r})")
    thresholds, delays = list(base.get("thresholds") or []), list(base.get("delays") or [])
    if len(thresholds) != 12 or len(delays) != 12:
        raise GaugeFileError("the base DUT configuration needs 12 thresholds and 12 delays")
    if isinstance(entries, (dict, str, bytes)) or not hasattr(entries, "__iter__"):
        raise GaugeFileError("the settings of a draft are a list of entries")
    given = {}
    for k, entry in enumerate(entries):
        if not isinstance(entry, dict) or entry.get("slot") not in SLOT_UNITS:
            raise GaugeFileError(f"entry {k + 1} of the settings names no slot of the DUT configuration "
                                 f"({(entry or {}).get('slot') if isinstance(entry, dict) else entry!r})")
        slot, value = entry["slot"], entry.get("value")
        if slot in given:
            raise GaugeFileError(f"the settings give the slot {slot!r} twice")
        if entry.get("unit") != SLOT_UNITS[slot]:
            raise GaugeFileError(f"{slot!r} is given in {entry.get('unit')!r}; the unit of this slot is {SLOT_UNITS[slot]}")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise GaugeFileError(f"{slot!r} has the value {value!r}, which is no finite number")
        if slot in DELAY_SLOTS and value < 0:
            raise GaugeFileError(f"{slot!r} is a negative delay ({value:g} s)")
        given[slot] = {"value": float(value), **{key: str(entry.get(key) or "") for key in _ENTRY_TEXTS}}
    items, notes = [], []
    for index, slot in enumerate(THRESHOLD_SLOTS):
        entry = given.get(slot)
        if entry is None:
            items.append({"slot": slot, "value": float(thresholds[index]), "unit": SLOT_UNITS[slot], "source": "base", "row": None,
                          "entry": None, "note": "the draft gives no entry for this slot"})
            continue
        thresholds[index] = round(entry["value"], 6)
        items.append({"slot": slot, "value": thresholds[index], "unit": SLOT_UNITS[slot], "source": "adapter draft", "row": None,
                      "entry": {key: entry[key] for key in _ENTRY_TEXTS}, "note": ""})
    for index, slot in enumerate(DELAY_SLOTS):
        entry = given.get(slot)
        if entry is None:
            items.append({"slot": slot, "value": int(delays[index]), "unit": "ticks", "source": "base", "row": None,
                          "entry": None, "note": "the draft gives no entry for this slot"})
            continue
        seconds = entry["value"]
        ticks = max(1, int(round(seconds / ts_s)))
        note = ""
        if abs(ticks * ts_s - seconds) > 1e-9:
            note = f"{seconds:g} s is not a whole number of ticks of {ts_s:g} s; the nearest (at least 1) is used"
            notes.append(f"{slot}: {note}")
        delays[index] = ticks
        items.append({"slot": slot, "value": ticks, "unit": "ticks", "source": "adapter draft", "row": None,
                      "entry": {key: entry[key] for key in _ENTRY_TEXTS}, "seconds": seconds, "note": note})
    inconsistent, reverse = _inconsistent(thresholds, items), _reverse_recovery(thresholds, items)
    notes += [f"inconsistent settings: {line} (firmware that checks its configuration answers with its fail-safe)"
              for line in inconsistent]
    notes += [REVERSE_RECOVERY_NOTE + line for line in reverse]
    return {"schema": DRAFTED_SCHEMA, "family": DRAFTED_FAMILY, "ts_s": float(ts_s), "entries": len(given),
            "slots_from_draft": len(given), "slots_from_base": len(items) - len(given),
            "thresholds": thresholds, "delays": [int(d) for d in delays], "items": items, "inconsistent": inconsistent,
            "reverse_recovery": reverse, "notes": notes, "origin": dict(origin or {})}


def drafted_dut_params(settings: dict) -> dict:
    """The DUT configuration file of the runners (``--dut-params``) for the settings of :func:`drafted_settings` (DUT
    data: the firmware gets it, the oracle never reads it). Its ``source`` says where the numbers come from."""
    return {"_comment": "DUT configuration from settings that an adapter draft read from the documents of a gauge IC and a "
                        "person approved (bms_core.gauge_gg.drafted_settings; DUT data: the harness passes it to the C code, "
                        "the oracle NEVER reads it). Slot order: COV trip/rec, CUV trip/rec, OCC trip/rec, OCD trip/rec, OT "
                        "trip/rec, UT trip/rec; delays in ticks of ts_s.",
            "interface": "bms_dut_step_v2/v2", "thresholds": list(settings["thresholds"]), "delays": list(settings["delays"]),
            "ts_s": settings["ts_s"],
            "source": {"kind": "settings read by an adapter draft, approved by a person",
                       "slots_from_draft": settings["slots_from_draft"], "slots_from_base": settings["slots_from_base"],
                       **dict(settings.get("origin") or {})}}


# ------------------------------------------------------------------------------------------- the data flash of a build
FLASH_SCHEMA = "bms_sils.gauge_flash/1"
#: the header whose build constants the data flash sets, the file a build compiles for them, and the name of the
#: written file that takes its place in the list of sources
VIRTUAL_GAUGE_HEADER = "dut/examples/gauge_host_smbus/sim/virtual_gauge.h"
VIRTUAL_GAUGE_SOURCE = "virtual_gauge.c"
FLASH_SOURCE_NAME = "virtual_gauge_flash.c"
#: the class of the charging algorithm, as the manual and as the export of the tool spell it
_CHARGING = ("Advanced Charging Algorithm", "Advanced Charge Algorithm")
_FLAGS = ("FD", "FC", "TD", "TC")
#: build constant -> (classes, subclass, names, unit of the file, lowest, highest): the value of one row. The range is
#: the one the manual gives for the parameter (SLUUCP8A, chapter 17); a value outside it is refused.
FLASH_NUMBERS = {
    "VGAUGE_DESIGN_CAPACITY_MAH": (("Gas Gauging",), "Design", ("Design Capacity mAh",), "mAh", 100, 32767),
    "VGAUGE_SHUTDOWN_VOLTAGE_MV": (("Power",), "Shutdown", ("Shutdown Voltage",), "mV", 0, 32767),
    "VGAUGE_SUV_THRESHOLD_MV": (("Permanent Fail",), "SUV", ("Threshold",), "mV", 0, 32767),
    "VGAUGE_SUV_DELAY_S": (("Permanent Fail",), "SUV", ("Delay",), "s", 0, 255),
    "VGAUGE_SOV_THRESHOLD_MV": (("Permanent Fail",), "SOV", ("Threshold",), "mV", 0, 32767),
    "VGAUGE_SOV_DELAY_S": (("Permanent Fail",), "SOV", ("Delay",), "s", 0, 255),
    **{f"VGAUGE_{flag}_{kind.upper()}_VOLTAGE_MV": (("Gas Gauging",), flag, (f"{kind} Voltage Threshold",), "mV", 0, 5000)
       for flag in _FLAGS for kind in ("Set", "Clear")},
    **{f"VGAUGE_{flag}_{kind.upper()}_RSOC_PCT": (("Gas Gauging",), flag, (f"{kind} % RSOC Threshold",), "%", 0, 100)
       for flag in _FLAGS for kind in ("Set", "Clear")},
    "VGAUGE_CHARGE_TERM_TAPER_CURRENT_MA": (_CHARGING, "Termination Config", ("Charge Term Taper Current",), "mA", 0, 32767),
    "VGAUGE_CHARGE_TERM_VOLTAGE_OFFSET_MV": (_CHARGING, "Termination Config", ("Charge Term Voltage Offset",), "mV", 0, 32767),
    "VGAUGE_CHARGE_TERM_CHARGING_VOLTAGE_MV": (_CHARGING, "Termination Config", ("Charge Term Charging Voltage",), "mV", 0, 32767),
    "VGAUGE_SHIP_FET_OFF_TIME_S": (("Power",), "Ship", ("FET Off Time",), "s", 0, 127),
    "VGAUGE_SHIP_DELAY_S": (("Power",), "Ship", ("Delay",), "s", 0, 254),
    "VGAUGE_CHARGER_PRESENT_THRESHOLD_MV": (("Power",), "Shutdown", ("Charger Present Threshold",), "mV", 0, 32767),
}
#: words of the data flash, written in hexadecimal digits: name -> (classes, subclass, names, highest value)
FLASH_WORDS = {
    "DA Configuration": (("Settings",), "Configuration", ("DA Configuration",), 0xFFFF),
    "FET Options": (("Settings",), "Configuration", ("FET Options",), 0x00FF),
    "SOC Flag Config A": (("Settings",), "Configuration", ("SOC Flag Config A",), 0x0FFF),
    "SOC Flag Config B": (("Settings",), "Configuration", ("SOC Flag Config B",), 0x00FF),
    "Enabled PF A": (("Settings",), "Permanent Failure", ("Enabled PF A",), 0x00FF),
    "Mfg Status init": (("Settings",), "Manufacturing", ("Mfg Status init", "Manufacturing Status Init"), 0xFFFF),
}
#: build constant -> (the words it is read from, what of them, unit): the constants that come from words
FLASH_FROM_WORDS = {
    "VGAUGE_SERIES_CELLS": (("DA Configuration",), "[CC1, CC0], the cell count less one", "cells"),
    "VGAUGE_PF_ENABLE": (("Mfg Status init", "Enabled PF A"), "[PF_EN] with [SUV] and [SOV]", "0 or 1"),
    "VGAUGE_SOC_FLAG_CONFIG_A": (("SOC Flag Config A",), "the word", "hex"),
    "VGAUGE_SOC_FLAG_CONFIG_B": (("SOC Flag Config B",), "the word", "hex"),
    "VGAUGE_FET_OPTIONS_CHGFET": (("FET Options",), "[CHGFET]", "0 or 1"),
}
#: constants of the header that no row of an export stands for (the security mode, the two words of the manual
#: permanent failure key): they stay what the header or the build says
FLASH_NOT_IN_FILE = ("VGAUGE_SEALED", "VGAUGE_MANUAL_PF_KEY_1", "VGAUGE_MANUAL_PF_KEY_2")
_FET_OPTIONS_BITS = {7: "PACK_FUSE", 6: "SLEEPCHG", 5: "CHGFET", 4: "CHGIN", 3: "CHGSU", 2: "OTFET", 0: "PCHG_COMM"}
_ENABLED_PF_A_BITS = {7: "QIM", 6: "SOTF", 5: "COVL", 4: "SOT", 3: "SOCD", 2: "SOCC", 1: "SOV", 0: "SUV"}
_PF_EN_BIT, _CHGFET_BIT = 6, 5
_CONSTANT_RE = re.compile(r"^#ifndef (VGAUGE_[A-Z0-9_]+)[ \t]*\n#define \1[ \t]+(\S+)[ \t]*\n#endif", re.MULTILINE)
_LITERAL_RE = re.compile(r"(0[xX][0-9A-Fa-f]+|[0-9]+)([uUlL]*)")
_HEX_RE = re.compile(r"(0[xX])?[0-9A-Fa-f]+")


def header_constants(header=None) -> dict:
    """The build constants of the virtual gauge's header in its order: {name: {"literal", "value", "suffix", "hex"}}
    for every ``#ifndef NAME / #define NAME value / #endif`` of it. ``header`` is the header file; without it the one
    of the repository. GaugeFileError when the file cannot be read or a constant has a value that is no whole number."""
    p = Path(header) if header is not None else ROOT / VIRTUAL_GAUGE_HEADER
    try:
        text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as e:
        raise GaugeFileError(f"the header of the virtual gauge {p} cannot be read ({e})") from None
    out = {}
    for name, literal in _CONSTANT_RE.findall(text):
        m = _LITERAL_RE.fullmatch(literal)
        if m is None:
            raise GaugeFileError(f"the header of the virtual gauge gives {name} the value {literal!r}, which is no whole number")
        is_hex = m.group(1).lower().startswith("0x")
        out[name] = {"literal": literal, "value": int(m.group(1), 16 if is_hex else 10), "suffix": m.group(2), "hex": is_hex}
    return out


def _find(gg: dict, classes, subclass: str, names) -> Optional[dict]:
    for cls in classes:
        for name in names:
            row = find_row(gg, cls, subclass, name)
            if row is not None:
                return row
    return None


def _whole(row: dict, unit: str, what: str, low: int, high: int) -> int:
    """The value of a row as a whole number inside the range of its parameter."""
    value = _number(row, unit, what)
    if value != int(value):
        raise GaugeFileError(f"{what} (line {row['line']}) has the value {row['value']!r}, which is no whole number")
    if not low <= value <= high:
        raise GaugeFileError(f"{what} (line {row['line']}) is {int(value)} {unit}, outside the range of the parameter "
                             f"({low} to {high} {unit})")
    return int(value)


def _word(row: dict, what: str, high: int) -> int:
    """The value of a row that holds a word in hexadecimal digits (with or without 0x)."""
    if row["unit"].strip().lower() not in ("hex", "-", ""):
        raise GaugeFileError(f"{what} (line {row['line']}) is given in {row['unit']!r}, the mapping expects a word in "
                             "hexadecimal digits (hex)")
    text = row["value"].strip()
    if _HEX_RE.fullmatch(text) is None:
        raise GaugeFileError(f"{what} (line {row['line']}) has the value {row['value']!r}, which is no hexadecimal number")
    value = int(text, 16)
    if value > high:
        raise GaugeFileError(f"{what} (line {row['line']}) is 0x{value:X}, outside the range of the parameter (0 to 0x{high:X})")
    return value


def _literal(value: int, in_header: dict) -> str:
    """A value as the header writes its own: the same suffix, and hexadecimal where the header's value is."""
    return (f"0x{value:04X}" if in_header["hex"] else str(value)) + in_header["suffix"]


def flash_constants(gg: dict, *, header=None) -> dict:
    """The build constants of the virtual gauge that a data flash export stands for.

    Returns {"items", "defines", "from_file", "from_header", "notes", ...}. ``items`` holds one entry per constant
    that an export can set, in the order of the header: {"constant", "value", "header" (the value of the header),
    "unit", "source" ("data flash" or "header"), "rows" (the rows it was read from), "note"}. ``defines`` holds the
    constants whose value comes from the file, {name: value as C text}: what :func:`flash_source` writes. A constant
    the file has no row for keeps the value of the header. ``notes`` says what of the file the virtual gauge has no
    counterpart for. ``header`` is the header of the virtual gauge a build uses (default: the one of the repository).

    GaugeFileError for a row in another unit than the mapping expects, a value that is no whole number or lies
    outside the range the manual gives for the parameter, and a header without one of the constants."""
    in_header = header_constants(header)
    mapped = set(FLASH_NUMBERS) | set(FLASH_FROM_WORDS)
    missing = sorted(mapped - set(in_header))
    if missing:
        raise GaugeFileError(f"the header of the virtual gauge has no build constant {missing[0]}")
    words, word_rows = {}, {}
    for word, (classes, subclass, names, high) in FLASH_WORDS.items():
        row = _find(gg, classes, subclass, names)
        if row is not None:
            words[word] = _word(row, f"{classes[0]} / {subclass} / {names[0]}", high)
            word_rows[word] = row
    notes, values, used, item_notes = [], {}, {}, {}
    for constant, (classes, subclass, names, unit, low, high) in FLASH_NUMBERS.items():
        row = _find(gg, classes, subclass, names)
        if row is not None:
            values[constant] = _whole(row, unit, f"{classes[0]} / {subclass} / {names[0]}", low, high)
            used[constant] = [row]
    if "DA Configuration" in words:
        values["VGAUGE_SERIES_CELLS"] = (words["DA Configuration"] & 0x3) + 1
        used["VGAUGE_SERIES_CELLS"] = [word_rows["DA Configuration"]]
        item_notes["VGAUGE_SERIES_CELLS"] = "a board model that calls VGauge_SetSeriesCells sets the number that counts"
    for letter in ("A", "B"):
        if f"SOC Flag Config {letter}" in words:
            values[f"VGAUGE_SOC_FLAG_CONFIG_{letter}"] = words[f"SOC Flag Config {letter}"]
            used[f"VGAUGE_SOC_FLAG_CONFIG_{letter}"] = [word_rows[f"SOC Flag Config {letter}"]]
    if "FET Options" in words:
        w = words["FET Options"]
        values["VGAUGE_FET_OPTIONS_CHGFET"] = (w >> _CHGFET_BIT) & 1
        used["VGAUGE_FET_OPTIONS_CHGFET"] = [word_rows["FET Options"]]
        others = [f"[{name}]" for bit, name in sorted(_FET_OPTIONS_BITS.items(), reverse=True)
                  if bit != _CHGFET_BIT and (w >> bit) & 1]
        if others:
            notes.append(f"FET Options: the virtual gauge has [CHGFET] only; the file also sets {', '.join(others)}")
    # one switch of the virtual gauge stands for [PF_EN] and the two checks it has, SUV and SOV
    pf_en = (words["Mfg Status init"] >> _PF_EN_BIT) & 1 if "Mfg Status init" in words else None
    enabled = words.get("Enabled PF A")
    pf_rows = [word_rows[w] for w in ("Mfg Status init", "Enabled PF A") if w in word_rows]
    if pf_en == 0 or (enabled is not None and enabled & 0x3 == 0):
        values["VGAUGE_PF_ENABLE"], used["VGAUGE_PF_ENABLE"] = 0, pf_rows
    elif pf_en == 1 and enabled is not None:
        both = enabled & 0x3 == 0x3
        values["VGAUGE_PF_ENABLE"], used["VGAUGE_PF_ENABLE"] = (1 if both else 0), pf_rows
        if not both:
            only = "SUV" if enabled & 0x1 else "SOV"
            item_notes["VGAUGE_PF_ENABLE"] = (f"the file enables {only} alone; the virtual gauge has one switch for both checks "
                                              "and leaves both off")
            notes.append(f"Permanent failure: {item_notes['VGAUGE_PF_ENABLE']}")
    elif pf_rows:
        have, lack = ("Mfg Status init [PF_EN]", "Enabled PF A") if pf_en is not None else ("Enabled PF A", "Mfg Status init")
        item_notes["VGAUGE_PF_ENABLE"] = f"the file has {have} but no row {lack}: the value of the header stays"
        notes.append(f"Permanent failure: {item_notes['VGAUGE_PF_ENABLE']}")
    if enabled is not None:
        others = [f"[{name}]" for bit, name in sorted(_ENABLED_PF_A_BITS.items(), reverse=True) if bit > 1 and (enabled >> bit) & 1]
        if others:
            notes.append(f"Enabled PF A: the virtual gauge has [SUV] and [SOV] only; the file also enables {', '.join(others)}")
    items, defines = [], {}
    for constant, known in in_header.items():
        if constant not in mapped:
            continue
        unit = FLASH_NUMBERS[constant][3] if constant in FLASH_NUMBERS else FLASH_FROM_WORDS[constant][2]
        from_file = constant in values
        value = values[constant] if from_file else known["value"]
        items.append({"constant": constant, "value": value, "header": known["value"], "unit": unit,
                      "source": "data flash" if from_file else "header",
                      "rows": [_row_ref(r) for r in used.get(constant, [])], "note": item_notes.get(constant, "")})
        if from_file:
            defines[constant] = _literal(value, known)
    now = {i["constant"]: i["value"] for i in items}
    if now["VGAUGE_SHIP_FET_OFF_TIME_S"] > now["VGAUGE_SHIP_DELAY_S"]:
        notes.append(f"Ship: FET Off Time ({now['VGAUGE_SHIP_FET_OFF_TIME_S']} s) is longer than Delay "
                     f"({now['VGAUGE_SHIP_DELAY_S']} s); the manual asks for a Delay that is the longer one, and the gauge "
                     "enters SHUTDOWN when Delay is over")
    header_path = Path(header) if header is not None else ROOT / VIRTUAL_GAUGE_HEADER
    gauge_sha = {}
    for key, path in (("header_sha256", header_path), ("source_sha256", header_path.with_name(VIRTUAL_GAUGE_SOURCE))):
        try:
            gauge_sha[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            gauge_sha[key] = None
    return {"schema": FLASH_SCHEMA, "family": FAMILY, "file": gg.get("file"), "sha256": gg.get("sha256"),
            "header": VIRTUAL_GAUGE_HEADER if header is None else header_path.as_posix(), **gauge_sha,
            "items": items, "defines": defines, "from_file": len(defines), "from_header": len(items) - len(defines),
            "not_in_file": list(FLASH_NOT_IN_FILE), "notes": notes}


def build_file(gg: dict):
    """What a build of a virtual gauge needs of an export, as a function of the header of the gauge it compiles (a
    build may compile a copy of the gauge, with a header of its own): ``build_file(gg)(header)`` gives {"flash",
    "source", "name", "replaces"}, the result of :func:`flash_constants` for that header, the text of
    :func:`flash_source`, the name of the written file and the name of the source file it stands for.
    GaugeFileError as :func:`flash_constants`. bms_core.adapter_ai.gauge_build takes such a function, so the builds of
    an adapter need not know how an export is read."""
    def for_header(header=None) -> dict:
        flash = flash_constants(gg, header=header)
        return {"flash": flash, "source": flash_source(flash), "name": FLASH_SOURCE_NAME, "replaces": VIRTUAL_GAUGE_SOURCE}

    return for_header


def _comment_text(text) -> str:
    """Text that is safe inside a C comment of an ASCII file."""
    return re.sub(r"[^A-Za-z0-9._%\[\],;/ +=()-]", "_", str(text))      # no '*': the text cannot end the comment


def flash_source(flash: dict) -> str:
    """The C file of a build with these data flash values (the result of :func:`flash_constants`): it defines the
    build constants the file has a row for and then includes ``virtual_gauge.c``. In the list of sources of a build
    it takes the place of ``virtual_gauge.c``, whose folder must be one of the include folders. ASCII, line ends LF,
    and the same text for the same export and the same virtual gauge (it names the SHA-256 of both files of the
    gauge, so a build cache that knows this file alone also sees a change of the gauge): its SHA-256 names the data
    flash of a build."""
    by_name = {i["constant"]: i for i in flash["items"]}
    lines = ["/*",
             " * Data flash of the virtual gauge for one build, written by the platform (bms_core.gauge_gg) from the",
             f" * data flash export {_comment_text(flash.get('file') or 'without a name')}",
             f" * (SHA-256 {_comment_text(flash.get('sha256') or 'not known')}),",
             f" * for virtual_gauge.h with the SHA-256 {_comment_text(flash.get('header_sha256') or 'not known')}",
             f" * and virtual_gauge.c with the SHA-256 {_comment_text(flash.get('source_sha256') or 'not known')}.",
             " *",
             " * It gives the build constants of virtual_gauge.h the values of the export and then compiles the",
             " * virtual gauge. In the list of sources of a build this file takes the place of virtual_gauge.c, and",
             " * the folder of virtual_gauge.c is one of the include folders. A constant that is not named here keeps",
             " * the value of the header. Written by code: change the export and write this file again.",
             " */",
             ""]
    for constant, literal in flash["defines"].items():
        rows = by_name[constant]["rows"]
        where = "; ".join(f"{r['class']} / {r['subclass']} / {r['name']} = {r['value']} {r['unit']}, line {r['line']}" for r in rows)
        lines.append(f"#define {constant} {literal}  /* {_comment_text(where)} */")
    lines += ["", f'#include "{VIRTUAL_GAUGE_SOURCE}"', ""]
    return "\n".join(lines)
