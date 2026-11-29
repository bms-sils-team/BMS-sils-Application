"""The closed loop at one moment as a picture: the pack, the two FETs, the load, the firmware and a status board.

``circuit_svg`` draws one state as one schematic, in the arrangement of the dSPACE layout the lead showed
(2026-11-24). On the left the pack stands as one cylindrical cell, whatever the number of its series groups: a metal
can with its positive cap, filled up to the mean state of charge in colours that run from green at the foot through
yellow and orange to red at the top (the colour is the place on the scale, not a verdict: a full pack reaches the
red). Next to it are the values of the pack in display fields, and the highest and the lowest group voltage with the
name of the group. Between the + rail at the top and the - rail at the bottom lie a meter with the pack current, the
charge and the discharge FET (each with its body diode, a lamp and ON / OFF), the wire to the terminals, the terminals
PACK+ and PACK-, the capacitance at the terminals when the run declares one, the load or the charger with its request,
and what the firmware saw. The pack current is drawn as arrowheads that run along the way it takes: red into the pack
(charge), blue out of it (discharge), faster for more current, under a FET that is on through its channel and over a
FET that is off through its body diode, and inside the pack as one smaller stream per parallel cell. The arrowheads
stand where the time of the state puts them, so pictures of consecutive ticks show them moving, and a page that shows
one picture for a while lets them run (a style rule inside the SVG; a reader that asks for reduced motion gets them
standing). On the right a status board names every state the logs can show and lights the ones that are SET, red for
a protection, amber for a state of the pack, blue for a command from outside, and orange with a "!" for a hazard (what
the platform works out from the FET states and the current, and the firmware does not report):

* protection: the six trip flags of the firmware. While the firmware gives no valid data (the fail-safe output of the
  contract: a status below 0 or the INVALID bit of the fault mask, with which every trip flag is set) the lamps hold
  the last valid state and NO DATA is set, instead of six lamps that the fail-safe output forces;
* pack state: NO DATA, and what the firmware reports about itself where it reports it: SHUT DOWN and SLEEP (report,
  power mode 2 and 1), MCU OFF (telemetry, supply hold 0), FAULT PIN (report);
* from outside: the commands of the system that the scenario gives: charger present, shutdown request, host lost
  (heartbeat 0), button.

A lamp whose value the logs do not hold is drawn as "not reported" (in a run that is still going on: "after the run",
because live.csv has neither telemetry nor report). A set lamp names the time since which it is set.

``load_run_view`` reads the logs of a finished closed-loop run folder and ``live_view`` the rows a run in pieces has
written so far (bms_core/adapters/live.py); ``state_at`` gives the state of one tick of either.

The picture shows logged values. It is run information: no check reads it, and a moment that looks wrong in it is a
reason to read the checks of the run, not a verdict. Three things in it are not logged by the plant and say so:

* the state of charge is counted from the pack current (shared equally by the Np cells) from the initial values of
  the job, the rule the plant validity gate uses (bms_core/oracle/plant_validity.py);
* the voltage at the terminals is the pack voltage (the pack model has no wire and no FET resistance), for a load
  and for a charge alike;
* the precharge and predischarge paths are drawn in grey: the pack model and the DUT contract do not have them;
* a run that declares a board current (``pack.board_current_a`` of the job) has one more way: a tap that leaves the
  + rail between the meter and the charge FET, runs down into the firmware box and from its foot to the - rail. It
  carries what the board of the pack draws from the cells while the firmware holds its supply ("board", the value in
  mA, small arrowheads); when the firmware has let go of its supply the tap is grey with "0 mA" and "MCU off". The
  meter and "I pack" then show what leaves the cells, and the way through the FETs to the source carries the current
  of the FET path only (the two columns of the plant log, ``i_pack_a`` and ``i_cmd_a``). A run without the
  declaration has no tap and is drawn as before;
* a FET that is off while the other one is on carries the current through its body diode. The picture frames that FET
  and tags it with the current and the time it has flowed without a break, and the lamp BODY DIODE of the status
  board is on. With a declared diode (``pack.body_diode`` of the job: forward voltage, largest power) the lamp names
  the power against the limit and is in the hazard colour while the power is above it; without one it says that the
  heat is not known. Which ticks count is the rule of the judge (bms_core/oracle/body_diode.py, CHK-BODY-DIODE): the
  current of a tick flowed with the enables of the tick before, so a tick counts when exactly one of those enables
  was on and its pack current has the direction the open FET blocks. This module may not import the oracle, so the
  rule is written out in ``_diode_at`` and tests/python/test_circuit_diode.py holds the two together;
* a charge current that the open charge FET refuses simply does not flow in the pack model, which has no bus. The
  picture says that the request is refused and that a source that cannot stop (a regenerating load) would raise the
  bus voltage in a real system. Nothing of that voltage is simulated;
* the resistance of the wire and the resistors of the precharge and the predischarge path are numbers a person types
  for the picture (``circuit_svg``): the plant has none of them. With a wire resistance the voltage at the terminals
  is the pack voltage plus current times resistance, worked out by the picture;
* the capacitance at the terminals is the one a run declares with a load that regenerates
  (``pack.regeneration.bus_capacitance_f`` of its job). It is drawn with its value and nothing of it is simulated.

The box on the right says what asks the pack for current at that moment (``state_at`` gives it as ``source``, from the
request of the scenario and the charger its job declares):

* a **charger** (``stimulus.charger`` of the job, CC-CV): the lamps CC and CV, the pack current, the current setting
  and the voltage limit (the voltage per series group times the number of groups). CC is lit while the charger gives
  its current setting; CV while its voltage limit holds the current below the setting. The picture decides that from
  the logged pack current and the request, it does not ask the engine;
* a **load**, a current source: the pack current and the request. When the scenario also returns current (its request
  has a discharge and a charge part and no charger gives the charge part) the lamps DRIVE and BRAKE say which of the
  two the load does, and a braking load names the current it returns as a part of the largest current it draws;
* a **charge current source**: a charge request of a scenario that declares no charger and never discharges. The
  pack model gives that current whatever the pack voltage is, and the box says "no voltage limit".
"""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path
from typing import Optional

import numpy as np

CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")       # bits 0..5 of the fault mask, the trip columns of signals.csv
INVALID = 1 << 31                                         # BMS_DUT_V2_FAULT_INVALID: the fail-safe output

#: the lamps of the status board next to the protection channels: (name, key of the value in the view, value that
#: sets the lamp). NO DATA, the first lamp of the pack state, comes from the fail-safe output and is not in this list.
PACK_STATES = (("SHUT DOWN", "power_mode", 2.0), ("SLEEP", "power_mode", 1.0), ("MCU OFF", "supply_hold", 0.0),
               ("FAULT PIN", "fault_pin", 1.0))
OUTSIDE = (("CHARGER", "charger_present", 1.0), ("SHUTDOWN REQ", "shutdown_request", 1.0),
           ("HOST LOST", "heartbeat", 0.0), ("BUTTON", "button", 1.0))
#: where a finished run folder holds those values: (file, column)
_SOURCES = {"power_mode": ("report.csv", "rpt_power_mode"), "fault_pin": ("report.csv", "rpt_fault_pin"),
            "supply_hold": ("telemetry.csv", "fw_supply_hold"), "status_word": ("telemetry.csv", "fw_status"),
            "fw_max_group_voltage_v": ("telemetry.csv", "fw_max_group_voltage_v"),
            "fw_min_group_voltage_v": ("telemetry.csv", "fw_min_group_voltage_v"),
            "fw_pack_current_a": ("telemetry.csv", "fw_pack_current_a"), "fw_temperature_c": ("telemetry.csv", "fw_temperature_c"),
            "charger_present": ("commands.csv", "cmd_charger_present"),
            "shutdown_request": ("commands.csv", "cmd_shutdown_request"),
            "heartbeat": ("commands.csv", "cmd_heartbeat"), "button": ("commands.csv", "cmd_button")}
#: what a command has while the schedule of a scenario does not name it (dut/interface/bms_dut_v2_command.h)
_COMMAND_DEFAULTS = {"charger_present": 0.0, "shutdown_request": 0.0, "heartbeat": 1.0, "button": 0.0}
REQUEST_A = 0.0005           # a requested current below this is no request (the picture writes two decimals)

INK = "#1d2129"
MID = "#5b6270"
SOFT = "#9aa1ab"
HAIR = "#c8ccd2"
PANEL, STRIP, DARK = "#f6f7f9", "#e6e9ee", "#dfe3e8"         # the ground of a panel, its title strip, a lamp that is dark
GOOD, WARN, CRIT = "#0ca30c", "#fab219", "#d03b3b"            # lamps: green, amber, red
HAZARD, HAZARD_DARK = "#e8590c", "#a33c00"                    # a hazard the platform works out: orange, with a "!"
DIODE_LAMP = "BODY DIODE"
TAP_X = 391                                                   # the tap of the board current: between the meter and the charge FET
DIODE_ADVICE = "Declare the diode on page ⑤ (forward voltage, the power it takes) to see its heat and have it judged."
GOOD_TEXT = "#006300"                                         # the green of a word (the lamp green is too light for text)
BLUE = "#0b4ea2"                                              # the lamp of a command from outside
BUS_LOST_TAG = "ERR"                                          # the tag on the bus between the IC and the host while it is lost
BUS_LOST_WORDS = "no transfer is answered"
NO_DATA = "No data"                                           # a value the host firmware does not hold
#: the IC between the cells and the host MCU of a DUT, by its kind: the head of its box and the bus to the host. "ic":
#: a DUT whose job names a time without the bus and whose sources do not say which IC it has
IC_KINDS = {"gauge": ("Gauge IC (virtual)", "SMBus"), "afe": ("AFE IC (virtual)", "I2C"), "ic": ("IC", "bus")}
HOST_VALUES = (("V max seen", "fw_max_group_voltage_v", 3, "V"), ("I seen", "fw_pack_current_a", 2, "A"),
               ("V min seen", "fw_min_group_voltage_v", 3, "V"), ("T seen", "fw_temperature_c", 1, "°C"))
HOST_SILENT = "This firmware does not report what it holds (no telemetry entry)."
HOST_LATER = "What the firmware holds is logged with the run: shown after it."
CHARGE, DISCHARGE = "#d42a2a", "#1763c7"                      # the current into the pack (red) and out of it (blue)
WIDTH, HEIGHT = 1180, 680


# ----------------------------------------------------------------------------------------------------- reading a run
def _columns(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        names = next(reader)
        rows = [r for r in reader if len(r) == len(names)]
    data = np.array(rows, dtype=float) if rows else np.zeros((0, len(names)))
    return {n: data[:, k] for k, n in enumerate(names)}


def _group_initial_soc(pack: dict, ns: int) -> Optional[np.ndarray]:
    """One initial state of charge per series group: a scalar for every group, a list per group (cycled over Ns) or
    Ns rows of Np cells (their mean). None when the pack section has no usable value."""
    raw = (pack or {}).get("initial_soc")
    try:
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            return np.full(ns, float(raw))
        rows = [float(np.mean(np.asarray(r, dtype=float))) for r in raw]
        if not rows:
            return None
        return np.array([rows[k % len(rows)] for k in range(ns)])
    except (TypeError, ValueError):
        return None


def _last_at(tv: np.ndarray, tt: np.ndarray) -> np.ndarray:
    """For each time of tt the index of the last sample of tv at or before it."""
    return np.clip(np.searchsorted(tv, tt + 1e-9, side="right") - 1, 0, max(len(tv) - 1, 0))


def _invalid(mask, status, n: int) -> np.ndarray:
    """The ticks at which the firmware gave its fail-safe output instead of a protection state: the INVALID bit of
    the fault mask, or a status below 0."""
    out = np.zeros(n, dtype=bool)
    if mask is not None and len(mask) == n:
        out |= (np.nan_to_num(np.asarray(mask, float)).astype(np.int64) & INVALID) != 0
    if status is not None and len(status) == n:
        out |= np.nan_to_num(np.asarray(status, float)) < 0
    return out


def _held_request(request, t: np.ndarray) -> Optional[np.ndarray]:
    """The current the scenario asks of the pack at each time of t, from its breakpoints ``{"t": [...], "i_a":
    [...]}`` (held from each breakpoint to the next); None when there are none."""
    try:
        rt, ri = np.asarray(request["t"], float), np.asarray(request["i_a"], float)
    except (TypeError, KeyError, ValueError):
        return None
    if rt.ndim != 1 or not len(rt) or len(rt) != len(ri):
        return None
    return ri[_last_at(rt, t)]


def dut_ic(dut) -> Optional[str]:
    """The kind of IC a DUT has between the cells and its host MCU, read from the names of its sources (``dut.sources``
    of a job): "gauge" for a DUT built with the platform's virtual gauge (virtual_gauge.c, or the data flash file that
    includes it), "afe" for one built with the virtual AFE (virtual_afe.c); None for a DUT that reads its measurements
    itself (the native examples, team firmware without a platform part)."""
    names = {Path(str(s)).name.lower() for s in dut.get("sources") or []} if isinstance(dut, dict) else set()
    if names & {"virtual_gauge.c", "virtual_gauge_flash.c"}:
        return "gauge"
    return "afe" if "virtual_afe.c" in names else None


def _host_at(view: dict, k: int) -> Optional[dict]:
    """What the host firmware of a DUT with an IC holds at tick k, for its box: ``reports`` (True: the run logged its
    telemetry; False: the firmware has no telemetry entry; None: not known yet, a run that goes on logs none) and
    ``values`` (the four values of HOST_VALUES as the firmware has them, None for one it does not hold in that tick).
    None for a DUT without an IC."""
    if not _ic_of(view):
        return None
    extra = view.get("extra") or {}
    n = len(view["t"])
    held = {key: extra.get(key) for _, key, _, _ in HOST_VALUES}
    logged = all(a is not None and len(a) == n for a in held.values())
    reports = True if logged else view.get("telemetry")
    values = {key: (float(a[k]) if logged and np.isfinite(a[k]) else None) for key, a in held.items()}
    return {"reports": reports, "values": values}


def _ic_of(view: dict) -> Optional[str]:
    """The kind of IC of the DUT of a view (IC_KINDS): what its sources say, else "ic" for a view with a time without
    the bus (a bus that can be lost leads to an IC), else None."""
    return view.get("ic") or ("ic" if view.get("bus_lost") else None)


def _bus_lost(declared) -> list:
    """The times in which the bus between the host MCU and its IC is lost (``stimulus.bus_lost`` of a job, job/1) as
    (from_s, until_s or None) pairs; an entry that cannot be read is left out."""
    out = []
    for window in declared if isinstance(declared, (list, tuple)) else []:
        try:
            out.append((float(window["from_s"]), None if window.get("until_s") is None else float(window["until_s"])))
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return out


def _bus_lost_at(view: dict, k: int) -> bool:
    """Whether the bus is lost in tick k of a view: the tick lies in one of its times (from the first tick at or after
    from_s to the last tick before until_s)."""
    t = float(view["t"][k])
    return any(a <= t and (b is None or t < b) for a, b in view.get("bus_lost") or [])


def _bus_capacitance(pack) -> Optional[float]:
    """The capacitance at the pack terminals that a run declares with a load that regenerates
    (``pack.regeneration.bus_capacitance_f`` of its job), in farads; None when it declares none. Read as a number for
    the picture only: the judge reads and checks the declaration."""
    try:
        value = float(((pack or {}).get("regeneration") or {}).get("bus_capacitance_f"))
    except (TypeError, ValueError, AttributeError):
        return None
    return value if np.isfinite(value) and value > 0 else None


def _chargers(charger) -> list:
    """The chargers a run declares (``stimulus.charger`` of its job, job/1) as a list of (from_s, until_s,
    group_voltage_v, cutoff_a): one entry from 0 to infinity for a charger of the whole run, one entry per charger
    for chargers that are there for a part of the run (``from_s``, ``until_s``; a run whose source was changed by
    hand), [] when the run declares none. An entry that cannot be read is left out. Read for the picture only: the
    writer of the job and the engine read and check the declaration."""
    out = []
    for entry in (charger if isinstance(charger, (list, tuple)) else [charger]):
        if not isinstance(entry, dict):
            continue
        try:
            volts = float(entry["group_voltage_v"])
            cutoff = None if entry.get("cutoff_a") is None else float(entry["cutoff_a"])
            start = 0.0 if entry.get("from_s") is None else float(entry["from_s"])
            end = float("inf") if entry.get("until_s") is None else float(entry["until_s"])
        except (KeyError, TypeError, ValueError):
            continue
        if np.isfinite(volts) and volts > 0 and np.isfinite(start) and end > start:
            out.append((start, end, volts, cutoff))
    return out


def _charger_at(chargers: list, t: float):
    """The entry of _chargers that is there at the time t, or None."""
    return next((c for c in chargers if c[0] - 1e-9 <= t < c[1] - 1e-9), None)


def _source(request, charger) -> dict:
    """What a view knows of the source of its scenario, for the box of the picture: its declared charger
    (``chargers``, _chargers), the largest current its request draws (``load_a``, A, None when it never discharges)
    and whether the load itself returns current (``regenerates``: the request has a discharge part, and a charge part
    at a time at which no charger is there to give it)."""
    try:
        levels = [float(v) for v in (request or {}).get("i_a") or []]
        times = [float(v) for v in (request or {}).get("t") or []]
    except (TypeError, ValueError, AttributeError):
        levels, times = [], []
    if len(times) != len(levels):
        times = [0.0] * len(levels)
    draws = max((-v for v in levels if v < -REQUEST_A), default=0.0)
    chargers = _chargers(charger)
    charges = any(v > REQUEST_A and _charger_at(chargers, tk) is None for tk, v in zip(times, levels))
    return {"chargers": chargers, "load_a": draws or None, "regenerates": bool(draws and charges)}


def _source_at(view: dict, k: int) -> Optional[dict]:
    """What asks the pack for current at tick k, for the box of the picture; None when the view does not know the
    request of its scenario.

    charger         a declared charger gives the charge request: ``set_a`` (the request), ``group_voltage_v``,
                    ``limit_v`` (that voltage times the number of series groups), ``cutoff_a`` (None without one)
    load            a discharge request, or a charge request of a load that regenerates (``braking``); ``regenerates``
                    says whether the scenario returns current at all, ``load_a`` is the largest current it draws
    charge_source   a charge request without a charger in a scenario that never discharges: a current source
    none            no request"""
    info, request = view.get("source"), view.get("request_a")
    if info is None or request is None or len(request) != len(view["t"]):
        return None
    r, t = float(request[k]), float(view["t"][k])
    if r > REQUEST_A:
        held = _charger_at(info["chargers"], t)
        if held is not None:
            return {"kind": "charger", "set_a": r, "group_voltage_v": held[2], "limit_v": held[2] * int(view["ns"]),
                    "cutoff_a": held[3]}
        if info["regenerates"]:
            return {"kind": "load", "regenerates": True, "braking": True, "load_a": info["load_a"]}
        return {"kind": "charge_source"}
    if r < -REQUEST_A:
        return {"kind": "load", "regenerates": bool(info["regenerates"]), "braking": False, "load_a": info["load_a"]}
    return {"kind": "none"}


#: under the picture of a run whose pack has separate charge and discharge paths: why a current can pass a FET that
#: is drawn off, and why no body diode is named
PARALLEL_NOTE = ("This pack has separate charge and discharge paths in parallel (page ⑤). The picture draws its two FETs "
                 "in one line: a current flows while the FET of its own direction is on, and no body diode carries it, so "
                 "none is drawn or checked.")


def _fets_parallel(pack) -> bool:
    """Whether the pack of a run declares separate charge and discharge paths (``pack.fet_arrangement`` "parallel" of
    its job, job/1): then no body diode carries the pack current, and the picture names none."""
    return isinstance(pack, dict) and pack.get("fet_arrangement") == "parallel"


def _diode_limit(pack) -> Optional[dict]:
    """The body diode a run declares (``pack.body_diode`` of its job), for the picture: its forward voltage, the
    largest power it takes and for how long the power may be above that (``for_s``, 0 when the declaration names no
    time: the numbers CHK-BODY-DIODE judges with, bms_core/oracle/body_diode.py); None when the run declares none or
    the declaration cannot be read (the writer of the job and the judge read and check it)."""
    raw = (pack or {}).get("body_diode") if isinstance(pack, dict) else None
    if not isinstance(raw, dict) or _fets_parallel(pack):
        return None
    try:
        forward, power = float(raw["forward_voltage_v"]), float(raw["max_power_w"])
        for_s = 0.0 if raw.get("for_s") is None else float(raw["for_s"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (np.isfinite(forward) and np.isfinite(power) and forward > 0 and power > 0 and np.isfinite(for_s) and for_s >= 0):
        return None
    return {"forward_voltage_v": forward, "max_power_w": power, "for_s": for_s}


def _fet_current(view: dict) -> np.ndarray:
    """The current through the FETs at every tick of a view: the pack current, or with a declared board current (the
    cells then give the board its current too) the current of the FET path."""
    return np.asarray(view["i_cmd_a" if view.get("board_declared") else "i_pack_a"], float)


def _board_at(view: dict, k: int) -> Optional[dict]:
    """What the board of the pack draws at tick k of a run that declares a board current: ``current_a`` (the pack
    current less the current of the FET path, never below 0) and ``hold`` (whether the firmware holds its supply:
    its telemetry, None when the view does not have it). None for a run without the declaration."""
    if not view.get("board_declared"):
        return None
    drawn = max(0.0, float(view["i_cmd_a"][k]) - float(view["i_pack_a"][k]))
    hold = (view.get("extra") or {}).get("supply_hold")
    known = hold is not None and len(hold) == len(view["t"]) and np.isfinite(hold[k])
    return {"current_a": drawn, "hold": bool(hold[k] != 0.0) if known else None}


def _declares_board(pack) -> bool:
    """Whether the pack of a run declares a board current (``pack.board_current_a`` of its job)."""
    return isinstance(pack, dict) and pack.get("board_current_a") is not None


def _diode_masks(view: dict, k: int) -> dict:
    """For the ticks 1..k of a view: whether the current of the tick passed the body diode of the charge FET or of the
    discharge FET (the rule of the module text; entry j is tick j + 1). The current is the one through the FETs
    (_fet_current), as the judge reads it."""
    charge = np.asarray(view["charge_enable"], float)[:k] > 0.5       # the enables in force for the current of the tick after
    discharge = np.asarray(view["discharge_enable"], float)[:k] > 0.5
    i = _fet_current(view)[1:k + 1]
    return {"charge": ~charge & discharge & (i < -RESIDUAL_A),        # the pack discharges through the diode of the charge FET
            "discharge": charge & ~discharge & (i > RESIDUAL_A)}      # it is charged through the diode of the discharge FET


def _diode_at(view: dict, k: int) -> Optional[dict]:
    """The current through a body diode at tick k: None when no diode carries one (and for the first tick, which has
    no tick before it), else ``fet`` ("charge" or "discharge": the FET that is off), ``current_a`` (its size),
    ``for_s`` (for how long that diode has carried a current without a break, this tick included) and, with a declared
    diode, ``power_w`` (forward voltage times the current), ``limit_w`` and ``hazard`` (the power is above the
    limit)."""
    if k < 1 or len(view["t"]) < 2 or view.get("fets_parallel"):
        return None
    masks = _diode_masks(view, k)
    fet = next((name for name, mask in masks.items() if mask[-1]), None)
    if fet is None:
        return None
    mask = masks[fet]
    off = np.flatnonzero(~mask)
    ticks = len(mask) - (int(off[-1]) + 1 if len(off) else 0)
    t = np.asarray(view["t"], float)
    current = abs(float(_fet_current(view)[k]))
    out = {"fet": fet, "current_a": current, "for_s": ticks * float(t[k] - t[k - 1])}
    limit = view.get("body_diode")
    if limit:
        power = limit["forward_voltage_v"] * current
        out.update(power_w=power, limit_w=limit["max_power_w"], hazard=bool(power > limit["max_power_w"]))
    return out


def _diode_exceeded(view: dict, k: int) -> Optional[dict]:
    """The declared limit of a body diode as exceeded up to tick k, by the rule of CHK-BODY-DIODE
    (bms_core/oracle/body_diode.py, the same numbers): the power of a diode current (the forward voltage times the
    current through the FETs) above ``max_power_w`` on consecutive ticks that span more than ``for_s``. None for a
    run without a declaration and while the limit is not exceeded.

    Else ``fet`` (the FET whose diode exceeded it first), ``tick`` and ``t_s`` (the tick in which the span became
    longer than the time; with the time 0 it is the first tick above the limit), ``limit_w`` and ``worst_w`` (the
    largest power a diode has carried up to tick k). Once it is exceeded it stays: every later tick gives the same
    first tick, also a tick in which no current flows. A run is FAIL by the check exactly when its last tick gives
    one."""
    limit = view.get("body_diode")
    t = np.asarray(view["t"], float)
    if not limit or k < 1 or len(t) < 2:
        return None
    masks = _diode_masks(view, k)
    power = limit["forward_voltage_v"] * np.abs(_fet_current(view)[1:k + 1])
    ts = float(t[1] - t[0])
    need = int(np.floor((float(limit.get("for_s") or 0.0) + 1e-9) / ts)) + 1 if ts > 0 else 1    # ticks whose span is longer
    first = None
    for fet, mask in masks.items():
        over = np.flatnonzero(mask & (power > limit["max_power_w"]))
        if not len(over):
            continue
        breaks = np.flatnonzero(np.diff(over) > 1)
        for a, b in zip(np.concatenate([[0], breaks + 1]), np.concatenate([breaks, [len(over) - 1]])):
            if b - a + 1 >= need:
                tick = int(over[a]) + need              # entry j of a mask is tick j + 1
                if first is None or tick < first[1]:
                    first = (fet, tick)
                break
    if first is None:
        return None
    carried = masks["charge"] | masks["discharge"]
    return {"fet": first[0], "tick": first[1], "t_s": float(t[first[1]]), "limit_w": limit["max_power_w"],
            "worst_w": float(power[carried].max())}


def diode_advice(view: Optional[dict]) -> Optional[str]:
    """The sentence a page shows under the picture of a run in which a current passed a body diode and no diode is
    declared (DIODE_ADVICE); None for every other run."""
    if not view or view.get("body_diode") or view.get("fets_parallel") or len(view["t"]) < 2:
        return None
    masks = _diode_masks(view, len(view["t"]) - 1)
    return DIODE_ADVICE if any(mask.any() for mask in masks.values()) else None


def paths_note(view: Optional[dict]) -> Optional[str]:
    """The sentence a page shows under the picture of a run whose pack has separate charge and discharge paths
    (PARALLEL_NOTE); None for every other run."""
    return PARALLEL_NOTE if view and view.get("fets_parallel") else None


def _view(t, v_group, i_pack, i_cmd, charge, discharge, trips, seen, temp_max, temp_min, soc, ns, np_cells, *,
          invalid=None, extra=None, request=None, live=False, bus_capacitance_f=None, source=None, body_diode=None,
          board_declared=False, bus_lost=None, fets_parallel=False, ic=None, telemetry=None) -> dict:
    t = np.asarray(t, float)
    return {"t": t, "v_group": np.asarray(v_group, float), "i_pack_a": np.asarray(i_pack, float),
            "i_cmd_a": np.asarray(i_cmd, float), "charge_enable": np.asarray(charge, float),
            "discharge_enable": np.asarray(discharge, float), "trips": np.asarray(trips, float), "seen": seen,
            "temp_max_c": temp_max, "temp_min_c": temp_min, "soc": soc, "ns": int(ns), "np": int(np_cells),
            "invalid": np.zeros(len(t), dtype=bool) if invalid is None else np.asarray(invalid, dtype=bool),
            "extra": dict(extra or {}), "request_a": request, "live": bool(live), "bus_capacitance_f": bus_capacitance_f,
            "source": source, "body_diode": body_diode, "board_declared": bool(board_declared),
            "bus_lost": list(bus_lost or []), "fets_parallel": bool(fets_parallel),
            "ic": ic if ic in IC_KINDS else None, "telemetry": telemetry}


def load_run_view(run_dir) -> Optional[dict]:
    """What a finished closed-loop run folder logged, on the tick grid of signals.csv: the plant values are those of
    plant.csv at each tick (its last sample at or before the tick), and the values of the status board those of
    telemetry.csv, report.csv and commands.csv where the folder has them. None when the folder has no signals.csv
    and plant.csv with a group voltage (a Tier A run, a run that did not simulate)."""
    run_dir = Path(run_dir)
    try:
        sig = _columns(run_dir / "signals.csv")
        plant = _columns(run_dir / "plant.csv")
    except (OSError, ValueError, StopIteration):
        return None
    groups = sorted((n for n in plant if n.startswith("v_group_")), key=lambda n: int(n.rsplit("_", 1)[1]))
    if not groups or "t" not in sig or "t" not in plant or not len(sig["t"]) or not len(plant["t"]):
        return None
    try:
        job = json.loads((run_dir / "job.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        job = {}
    try:
        result = json.loads((run_dir / "result.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        result = {}
    pack = job.get("pack") or {}
    ns = len(groups)
    np_cells = int(pack.get("np") or 1)
    at = _last_at(plant["t"], sig["t"])
    cells = [n for n in plant if n.startswith("temp_cell_")]
    temp_max = np.max(np.column_stack([plant[n] for n in cells]), axis=1)[at] if cells else None
    temp_min = np.min(np.column_stack([plant[n] for n in cells]), axis=1)[at] if cells else None
    soc = None
    soc0 = _group_initial_soc(pack, ns)
    capacity = result.get("cell_capacity_ah")
    if soc0 is not None and isinstance(capacity, (int, float)) and capacity > 0 and "i_pack_a" in plant:
        i, tt = plant["i_pack_a"], plant["t"]
        dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(tt))]) / (float(capacity) * np_cells * 3600.0)
        soc = soc0[None, :] + dq[at][:, None]
    zeros = np.zeros(len(sig["t"]))
    trips = np.column_stack([sig.get(f"trip_{c.lower()}", zeros) for c in CHANNELS])
    seen = {n: sig[n] for n in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if n in sig}
    extra, tables = {}, {}
    for key, (name, column) in _SOURCES.items():
        if name not in tables:
            try:
                tables[name] = _columns(run_dir / name)
            except (OSError, ValueError, StopIteration):
                tables[name] = {}
        tab = tables[name]
        if column in tab and "t" in tab and len(tab["t"]):
            extra[key] = tab[column][_last_at(tab["t"], sig["t"])]
    stimulus = job.get("stimulus") if isinstance(job.get("stimulus"), dict) else {}
    return _view(sig["t"], np.column_stack([plant[n] for n in groups])[at], plant.get("i_pack_a", zeros)[at] if "i_pack_a" in plant else zeros,
                 plant["i_cmd_a"][at] if "i_cmd_a" in plant else zeros, sig.get("charge_enable", zeros),
                 sig.get("discharge_enable", zeros), trips, seen, temp_max, temp_min, soc, ns, np_cells,
                 invalid=_invalid(sig.get("fault_mask"), sig.get("status"), len(sig["t"])), extra=extra,
                 request=_held_request(stimulus.get("request"), sig["t"]), bus_capacitance_f=_bus_capacitance(pack),
                 body_diode=_diode_limit(pack), board_declared=_declares_board(pack), fets_parallel=_fets_parallel(pack),
                 source=_source(stimulus.get("request"), stimulus.get("charger")), bus_lost=_bus_lost(stimulus.get("bus_lost")),
                 ic=dut_ic(job.get("dut")), telemetry=bool(tables.get("telemetry.csv")))


def live_view(rows: Optional[dict], pack: Optional[dict] = None, capacity_ah: Optional[float] = None, *,
              request: Optional[dict] = None, commands: Optional[dict] = None, charger=None,
              bus_lost=None, dut: Optional[dict] = None) -> Optional[dict]:
    """The same view from the rows of live.csv (bms_core.adapters.read_live). ``pack`` (the pack section of the job)
    and ``capacity_ah`` (of one cell) give the counted state of charge; without them the view has none.

    live.csv has no telemetry and no report, so the lamps SHUT DOWN, SLEEP, MCU OFF and FAULT PIN of such a view have
    no value until the run has ended. ``request`` (the breakpoints of the requested current, ``{"t", "i_a"}``),
    ``commands`` (the command schedule of the scenario, ``{"t", "values"}``; {} for a scenario without one, whose
    commands keep their defaults) and ``charger`` (the charger the scenario declares, ``stimulus.charger``) are what
    the caller knows of the scenario: with them the picture names the request of a load that is cut off, the commands
    from outside, and whether a charger or a current source gives a charge. ``bus_lost`` (``stimulus.bus_lost``: the
    times in which the bus between the host MCU and its IC is lost) marks the bus between the IC and the host in the
    ticks of those times. ``dut`` (the DUT section of the job: its sources and the entries it names) says whether the
    DUT has an IC (dut_ic) and whether its firmware reports what it holds (``telemetry_entry``): the live log itself
    holds no telemetry, so the host box of such a run shows its values after the run."""
    if not rows or "t" not in rows or not len(rows["t"]):
        return None
    groups = sorted((n for n in rows if n.startswith("v_group_")), key=lambda n: int(n.rsplit("_", 1)[1]))
    if not groups:
        return None
    ns = len(groups)
    np_cells = int((pack or {}).get("np") or 1)
    t = rows["t"]
    zeros = np.zeros(len(t))
    mask = rows.get("fault_mask", zeros).astype(np.int64)
    trips = np.column_stack([(mask >> k) & 1 for k in range(len(CHANNELS))])
    soc = None
    soc0 = _group_initial_soc(pack or {}, ns)
    i = rows.get("i_pack_a", zeros)
    if soc0 is not None and capacity_ah and capacity_ah > 0:
        dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(t))]) / (float(capacity_ah) * np_cells * 3600.0)
        soc = soc0[None, :] + dq[:, None]
    seen = {n: rows[n] for n in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if n in rows}
    extra = {}
    if isinstance(commands, dict):
        try:
            ct = np.asarray(commands.get("t") or [0.0], float)
            values = commands.get("values") or {}
            for name, default in _COMMAND_DEFAULTS.items():
                series = values.get(name)
                extra[name] = (np.asarray(series, float)[_last_at(ct, np.asarray(t, float))]
                               if series is not None and len(series) == len(ct) else np.full(len(t), default))
        except (TypeError, ValueError, AttributeError):
            extra = {}
    return _view(t, np.column_stack([rows[n] for n in groups]), i, rows.get("i_cmd_a", zeros), rows.get("charge_enable", zeros),
                 rows.get("discharge_enable", zeros), trips, seen, rows.get("temp_cell_max_c"), rows.get("temp_cell_min_c"),
                 soc, ns, np_cells, invalid=_invalid(rows.get("fault_mask"), None, len(t)), extra=extra,
                 request=_held_request(request, np.asarray(t, float)), live=True, bus_capacitance_f=_bus_capacitance(pack),
                 body_diode=_diode_limit(pack), board_declared=_declares_board(pack), fets_parallel=_fets_parallel(pack),
                 source=_source(request, charger), bus_lost=_bus_lost(bus_lost), ic=dut_ic(dut),
                 telemetry=(None if dut.get("telemetry_entry") else False) if isinstance(dut, dict) else None)


# ------------------------------------------------------------------------------------------------- the status board
def _run_start(on: np.ndarray, k: int) -> int:
    """The first tick of the run of true values of ``on`` that ends at tick k."""
    off = np.flatnonzero(~on[:k + 1])
    return int(off[-1] + 1) if len(off) else 0


def _board(view: dict, k: int) -> dict:
    """The lamps of the status board at tick k: for each one whether it is set (None: the logs do not hold its value)
    and since when."""
    t = view["t"]
    n = len(t)
    invalid = view.get("invalid")
    invalid = np.zeros(n, dtype=bool) if invalid is None or len(invalid) != n else np.asarray(invalid, dtype=bool)
    extra = view.get("extra") or {}
    trips = np.asarray(view["trips"], float)
    no_data = bool(invalid[k])
    valid = np.flatnonzero(~invalid[:k + 1])
    kv = int(valid[-1]) if len(valid) else None            # the last tick with a protection state of the firmware
    protection = {}
    for j, c in enumerate(CHANNELS):
        on = kv is not None and trips[kv, j] > 0.5
        since = None
        if on:
            tripped = trips[:kv + 1, j] > 0.5
            start = _run_start(tripped | invalid[:kv + 1], kv)        # a fail-safe tick in between holds the lamp
            since = float(t[start + int(np.argmax(tripped[start:] & ~invalid[start:kv + 1]))])
        protection[c] = (bool(on), since)

    def lamp(key: str, value: float):
        a = extra.get(key)
        if a is None or len(a) != n:
            return None, None
        a = np.asarray(a, float)
        known = np.isfinite(a[:k + 1])
        if not known.any():
            return None, None
        kf = int(np.flatnonzero(known)[-1])                # a value that is not reported any more holds its last one
        if a[kf] != value:
            return False, None
        same = a[:kf + 1] == value
        start = _run_start(same | ~known[:kf + 1], kf)
        return True, float(t[start + int(np.argmax(same[start:]))])

    word = extra.get("status_word")
    word = None if word is None or len(word) != n or not np.isfinite(word[k]) else int(word[k])
    return {"no_data": (no_data, float(t[_run_start(invalid, k)]) if no_data else None),
            "last_valid_t": float(t[kv]) if no_data and kv is not None else None,
            "protection": protection,
            "pack_state": [(name,) + lamp(key, value) for name, key, value in PACK_STATES],
            "outside": [(name,) + lamp(key, value) for name, key, value in OUTSIDE],
            "status_word": word, "live": bool(view.get("live"))}


def state_at(view: dict, k: int) -> dict:
    """The state of tick index ``k`` of a view (negative: from the end), as circuit_svg takes it."""
    n = len(view["t"])
    k = int(np.clip(k if k >= 0 else n + k, 0, n - 1))
    seen = {name: float(values[k]) for name, values in (view.get("seen") or {}).items()}
    request = view.get("request_a")
    return {
        "t_s": float(view["t"][k]), "tick": k, "ns": view["ns"], "np": view["np"],
        "v_group": [float(v) for v in view["v_group"][k]],
        "soc_group": None if view.get("soc") is None else [float(s) for s in view["soc"][k]],
        "i_pack_a": float(view["i_pack_a"][k]), "i_cmd_a": float(view["i_cmd_a"][k]),
        "request_a": None if request is None or len(request) != n else float(request[k]),
        "charge_enable": bool(view["charge_enable"][k] > 0.5), "discharge_enable": bool(view["discharge_enable"][k] > 0.5),
        "trips": {c: bool(view["trips"][k][j] > 0.5) for j, c in enumerate(CHANNELS)},
        "seen": seen,
        "temp_max_c": None if view.get("temp_max_c") is None else float(view["temp_max_c"][k]),
        "temp_min_c": None if view.get("temp_min_c") is None else float(view["temp_min_c"][k]),
        "board": _board(view, k),
        "bus_capacitance_f": view.get("bus_capacitance_f"),
        "source": _source_at(view, k),
        "diode": _diode_at(view, k),
        "diode_exceeded": _diode_exceeded(view, k),
        "fets_parallel": bool(view.get("fets_parallel")),
        "board_current": _board_at(view, k),
        "bus_lost": _bus_lost_at(view, k),
        "ic": _ic_of(view),
        "host": _host_at(view, k),
    }


def first_change(view: dict) -> Optional[int]:
    """The first tick index at which a FET permission or a protection channel differs from the tick before: the moment
    most runs are looked at for. None when nothing changes."""
    flags = np.column_stack([view["charge_enable"], view["discharge_enable"], view["trips"]])
    changed = np.flatnonzero(np.any(np.diff(flags, axis=0) != 0, axis=1))
    return int(changed[0] + 1) if len(changed) else None


# ----------------------------------------------------------------------------------------------------- the picture
CANVAS_X, CANVAS_Y, CANVAS_W, CANVAS_H = 20, 58, 860, 560    # the schematic
STATUS_X, STATUS_W = 894, 266                                # the status board, a column on the right
RAIL, FOOT = 150, 570                                        # the + rail and the - rail
PACK_X, METER_X, CHG_X, DSG_X, WIRE_X, TERM_X, CAP_X, LOAD_X = 215, 326, 449, 584, 668, 710, 746, 820
BYPASS = RAIL - 46                                           # the precharge branch over a FET
CAN_RX, CAN_RY, CAN_TOP, CAN_FOOT = 62, 11, 212, 532         # the pack, drawn as one cylindrical cell
LOAD_TOP, LOAD_FOOT = 250, 400
ARROW_PITCH = 18.0                                           # the distance of two arrowheads of the moving current, px
MAX_STREAMS = 12                                             # more parallel cells than this are drawn as this many streams
RESIDUAL_A = 0.005                                           # a current below this is drawn as no current

# the arrowheads run by one ARROW_PITCH per period: four rules, one per direction (the 18px is ARROW_PITCH)
_STYLE = ("<style>"
          ".sxp{animation:sxp linear infinite}.sxn{animation:sxn linear infinite}"
          ".syp{animation:syp linear infinite}.syn{animation:syn linear infinite}"
          "@keyframes sxp{to{transform:translateX(18px)}}@keyframes sxn{to{transform:translateX(-18px)}}"
          "@keyframes syp{to{transform:translateY(18px)}}@keyframes syn{to{transform:translateY(-18px)}}"
          "@media (prefers-reduced-motion:reduce){.sxp,.sxn,.syp,.syn{animation:none}}"
          "</style>")
# the colours of the level of the pack from empty (the foot) to full (the top)
LEVEL_STOPS = ((0.0, "#0ca30c"), (0.40, "#4fb31a"), (0.62, "#b9cf22"), (0.76, "#f1d024"), (0.87, "#f59a23"), (0.95, "#e7632f"),
               (1.0, "#d03b3b"))


def _num(x, digits: int) -> str:
    if x is None or x != x:
        return "-"
    text = f"{x:.{digits}f}"
    if float(text) == 0:
        text = text.lstrip("-")
    return text.replace("-", "−")                    # a real minus sign


def _text(x, y, s, *, size=13, fill=INK, anchor="start", weight="normal", mono=False, tail="") -> str:
    """One text of the picture. ``mono`` sets it in the digits font of the readouts; ``tail`` is a part in the
    smaller, grey style after it (a unit, words of explanation)."""
    family = ' font-family="Consolas, Menlo, monospace"' if mono else ""
    rest = f'<tspan dx="4" font-size="{max(10, round(size * 0.9))}" fill="{MID}" font-weight="normal">{escape(tail)}</tspan>' if tail else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}"{family}>'
            f"{escape(str(s))}{rest}</text>")


def _line(x1, y1, x2, y2, *, stroke=INK, width=2.0, dash=None) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{width}" stroke-linecap="square"{d}/>'


def _field(x, y, w, label, value, *, fill=INK, size=15) -> str:
    """A display field: a strip with the name of the value and the value under it."""
    return "".join([f'<rect x="{x}" y="{y}" width="{w}" height="46" fill="#ffffff" stroke="{SOFT}"/>',
                    f'<rect x="{x}" y="{y}" width="{w}" height="18" fill="{STRIP}" stroke="{SOFT}"/>',
                    _text(x + w / 2, y + 13, label, size=11, fill=MID, anchor="middle"),
                    _text(x + w / 2, y + 37, value, size=size, fill=fill, anchor="middle", weight="600", mono=True)])


def _led(x, y, on: bool, colour: str, name: str = "") -> str:
    """A lamp: lit in ``colour`` or dark. ``name`` goes into the element so that a reader of the SVG finds it."""
    tag = f' data-lamp="{escape(name)}"' if name else ""
    if not on:
        return f'<circle cx="{x}" cy="{y}" r="7" fill="{DARK}" stroke="{SOFT}" stroke-width="1"{tag}/>'
    return (f'<circle cx="{x}" cy="{y}" r="7" fill="{colour}" stroke="{colour}" stroke-width="1"{tag}/>'
            f'<circle cx="{x - 2}" cy="{y - 2}" r="2" fill="#ffffff" opacity="0.55"/>')


def _text_width(said: str, size: float) -> float:
    """About the width of a bold text of the picture, px: narrow glyphs (a space, a point, "i", "l", "!") a third of
    the size, every other one six tenths. Enough to size a tag around a text; nothing is measured."""
    narrow = sum(1 for c in said if c in " .·!:il")
    return size * (0.30 * narrow + 0.58 * (len(said) - narrow))


def _diode_colours(diode: dict) -> tuple:
    """(fill, text on it, text next to it) of the marks of a diode current: the hazard colour while the power is above
    the declared limit, the colour of a pack state otherwise (no diode declared, or within its limit)."""
    return (HAZARD, "#ffffff", HAZARD_DARK) if diode.get("hazard") else (WARN, INK, MID)


def _diode_words(diode: dict, joint: str) -> str:
    """The current through a diode and for how long: "9.82 A for 14.0 s" (``joint`` " for "), or the current alone
    for a state that does not know the time."""
    said = f"{diode['current_a']:.2f} A"
    return said if diode.get("for_s") is None else f"{said}{joint}{diode['for_s']:.1f} s"


def _fet(cx, name, on: bool, diode_to_right: bool, diode: Optional[dict] = None, flow_colour=None,
         exceeded: Optional[dict] = None, body_diode: bool = True) -> str:
    """A series FET of the + rail with its body diode. Its state is the lamp and the word under it and the weight of
    its channel. With a current (``flow_colour``) the part that carries it has its colour: the channel of a FET that
    is on, or the body diode of a FET that is off. ``diode`` (_diode_at) is given for the FET whose diode carries the
    pack current: it gets a dashed frame and, under its name, a tag with the current and the time. ``exceeded``
    (_diode_exceeded) is given for the FET whose diode exceeded the declared limit: it keeps the frame in the colour
    of a hazard to the end of the run, and while no current passes its diode a tag says when the limit was
    exceeded. ``body_diode`` False draws the FET without its diode: a pack with separate charge and discharge paths,
    where no body diode is in the path of the pack current."""
    y = RAIL
    via = diode is not None
    dc, dw = (flow_colour, 2.6) if via and flow_colour else (INK, 1.5)
    channel = flow_colour if on and flow_colour and not via else INK
    p = [_line(cx - 40, y, cx - 16, y), _line(cx + 16, y, cx + 40, y),
         _line(cx - 16, y, cx - 16, y + 13), _line(cx + 16, y, cx + 16, y + 13),
         _line(cx - 16, y + 13, cx + 16, y + 13, stroke=channel if on else SOFT, width=3.5 if on else 2, dash=None if on else "5 5"),
         _line(cx - 13, y + 21, cx + 13, y + 21), _line(cx, y + 21, cx, y + 34)]
    if body_diode:
        p += [_line(cx - 16, y, cx - 16, y - 16, stroke=dc, width=dw), _line(cx + 16, y, cx + 16, y - 16, stroke=dc, width=dw),
              _line(cx - 16, y - 16, cx - 6, y - 16, stroke=dc, width=dw), _line(cx + 6, y - 16, cx + 16, y - 16, stroke=dc, width=dw)]
        if diode_to_right:
            p += [f'<path d="M{cx - 6} {y - 22} L{cx + 5} {y - 16} L{cx - 6} {y - 10} Z" fill="{dc}"/>', _line(cx + 6, y - 22, cx + 6, y - 10, stroke=dc, width=dw)]
        else:
            p += [f'<path d="M{cx + 6} {y - 22} L{cx - 5} {y - 16} L{cx + 6} {y - 10} Z" fill="{dc}"/>', _line(cx - 6, y - 22, cx - 6, y - 10, stroke=dc, width=dw)]
    p += [_led(cx - 34, y + 48, on, GOOD, name), _text(cx - 22, y + 53, name, size=12.5, weight="600"),
          _text(cx + 34, y + 53, "ON" if on else "OFF", size=12.5, fill=GOOD_TEXT if on else CRIT, weight="700")]
    if via or exceeded:
        fill, on_fill, _ = (HAZARD, "#ffffff", HAZARD_DARK) if exceeded else _diode_colours(diode)
        said = "! body diode " + _diode_words(diode, " · ") if via else f"! limit exceeded at {exceeded['t_s']:.1f} s"
        width = max(152.0, 12.0 + _text_width(said, 11.5))        # the tag of the sample, wider for more digits
        p += [f'<rect x="{cx - 47}" y="{y - 50}" width="96" height="96" rx="7" fill="none" stroke="{fill}" stroke-width="2.2" '
              f'stroke-dasharray="6 4" data-diode="frame" data-fet="{escape(name)}"/>',
              f'<rect x="{cx - 47}" y="{y + 61}" width="{width:g}" height="18" rx="4" fill="{fill}" '
              f'data-diode="{"tag" if via else "exceeded"}"/>',
              _text(cx - 47 + width / 2.0, y + 74, said, size=11.5, fill=on_fill, anchor="middle", weight="700")]
    return "".join(p)


IC_BOX_H, BUS_GAP, HOST_BOX_H = 74, 28, 74        # a DUT with an IC: the IC box, the bus under it, the host box
TWO_BOXES_LOWER = 24                              # the terminals box of such a picture: so much lower, under the host box
BUS_X = 346                                       # the bus between the two boxes, a line near their left edge


def _box_head(x, y, w, name: str, beside: str) -> list:
    return [f'<rect x="{x}" y="{y}" width="{w}" height="24" fill="{STRIP}" stroke="{INK}" stroke-width="1.5"/>',
            _text(x + 10, y + 17, name, size=12.5, weight="600"), _text(x + w - 10, y + 17, beside, size=10.5, fill=MID, anchor="end")]


def _box_cells(x, y, cells) -> list:
    """Four values in two rows of two: (label, text of the value)."""
    p = []
    for k, (label, said) in enumerate(cells):
        x0, yy = x + 12 + (k % 2) * 168, y + 44 + (k // 2) * 22
        p += [_text(x0, yy, label, size=11.5, fill=MID), _text(x0 + 148, yy, said, size=12.5, anchor="end", weight="600", mono=True)]
    return p


def _ic_and_host(ic: str, state: dict, seen: dict, status_word: str) -> str:
    """The two boxes of a DUT with an IC, in the place of the one firmware box: the IC (what it measures: the inputs of
    the DUT; it drives the FETs, so their control lines end at it), under it the bus to the host, and the host MCU
    firmware (what it holds: its telemetry). While the bus is lost the bus carries the tag ERR with the words that no
    transfer is answered, and every value of the host box reads "No data": the IC goes on measuring, the firmware has
    nothing of it. A firmware without a telemetry entry gets a sentence in place of the values, and so does a run
    that goes on, whose log holds no telemetry yet; nothing is made up from the inputs."""
    name, bus = IC_KINDS[ic]
    x, y, w = 316, 290, 336
    lost = bool(state.get("bus_lost"))
    p = [f'<rect x="{x}" y="{y}" width="{w}" height="{IC_BOX_H}" fill="#ffffff" stroke="{INK}" stroke-width="1.5" data-box="ic"/>',
         *_box_head(x, y, w, name, "measures · drives the FETs"),
         _line(CHG_X, RAIL + 62, CHG_X, y, stroke=MID, width=1.2, dash="4 4"), _line(DSG_X, RAIL + 62, DSG_X, y, stroke=MID, width=1.2, dash="4 4"),
         _line(PACK_X + CAN_RX + 2, y + 46, x, y + 46, stroke=MID, width=1.2, dash="4 4"),
         _text((PACK_X + CAN_RX + 2 + x) / 2, y + 38, "V, I, T", size=10.5, fill=MID, anchor="middle"),
         *_box_cells(x, y, (("V max", f"{_num(seen.get('max_group_voltage_v'), 3)} V"), ("I", f"{_num(seen.get('pack_current_a'), 2)} A"),
                            ("V min", f"{_num(seen.get('min_group_voltage_v'), 3)} V"), ("T", f"{_num(seen.get('temperature_c'), 1)} °C")))]
    # the bus: two thin lines between the boxes, its name, and while it is lost the tag on it and the words
    by, hy = y + IC_BOX_H, y + IC_BOX_H + BUS_GAP
    p += [_line(BUS_X - 2, by, BUS_X - 2, hy, stroke=MID, width=1.2), _line(BUS_X + 2, by, BUS_X + 2, hy, stroke=MID, width=1.2)]
    if lost:
        tag_w = _text_width(BUS_LOST_TAG, 10.0) + 12
        p += [f'<rect data-bus="lost" x="{BUS_X - tag_w / 2:.1f}" y="{by + 7}" width="{tag_w:.1f}" height="14" rx="3" fill="{BLUE}"/>',
              _text(BUS_X, by + 17.5, BUS_LOST_TAG, size=10, fill="#ffffff", anchor="middle", weight="700"),
              _text(BUS_X + tag_w / 2 + 8, by + 18, f"{bus}: {BUS_LOST_WORDS}", size=11, fill=BLUE, weight="600")]
    else:
        p.append(_text(BUS_X + 10, by + 18, bus, size=11, fill=MID))
    host = state.get("host") or {}
    p += [f'<rect x="{x}" y="{hy}" width="{w}" height="{HOST_BOX_H}" fill="#ffffff" stroke="{INK}" stroke-width="1.5" data-box="host"/>',
          *_box_head(x, hy, w, "Host MCU firmware (DUT)", status_word)]
    values = host.get("values") or {}
    if lost or host.get("reports"):
        p += _box_cells(x, hy, [(label, NO_DATA if lost or values.get(key) is None else f"{_num(values[key], digits)} {unit}")
                                for label, key, digits, unit in HOST_VALUES])
    else:
        p.append(_text(x + 12, hy + 50, HOST_SILENT if host.get("reports") is False else HOST_LATER, size=11, fill=MID))
    return "".join(p)


def _bypass(cx, name, ohm=None) -> str:
    """The precharge / predischarge path around a main FET, in grey: the pack model does not have it. ``ohm`` is the
    resistance a person typed for it, written next to its name."""
    y, by = RAIL, BYPASS
    zig = f"M{cx - 34} {by} " + " ".join(f"L{cx - 34 + 4 + 8 * k} {by + (-6 if k % 2 == 0 else 6)}" for k in range(4)) + f" L{cx + 2} {by}"
    grey = f'stroke="{SOFT}" stroke-width="1.5" fill="none"'
    said = name + (f"  {ohm:g} Ω" if ohm else "")
    return "".join([
        f'<circle cx="{cx - 58}" cy="{y}" r="3" fill="{SOFT}"/>', f'<circle cx="{cx + 58}" cy="{y}" r="3" fill="{SOFT}"/>',
        f'<path d="M{cx - 58} {y} V{by} H{cx - 34}" {grey}/>', f'<path d="{zig}" {grey}/>',
        f'<path d="M{cx + 2} {by} H{cx + 14}" {grey}/>', f'<path d="M{cx + 14} {by} L{cx + 34} {by - 10}" {grey}/>',
        f'<circle cx="{cx + 14}" cy="{by}" r="2.5" fill="#ffffff" stroke="{SOFT}" stroke-width="1.5"/>',
        f'<circle cx="{cx + 36}" cy="{by}" r="2.5" fill="#ffffff" stroke="{SOFT}" stroke-width="1.5"/>',
        f'<path d="M{cx + 38} {by} H{cx + 58} V{y}" {grey}/>',
        _text(cx - 12, by - 14, said, size=11, fill=SOFT, anchor="middle", weight="600"),
    ])


def _lamp(x, y, name, state, since, missing: str, colour: str) -> str:
    """One lamp of the status board: lit in the colour of its group when set (with the time since when), dark when
    clear, a dashed ring when the logs do not hold its value (``missing`` says why)."""
    if state is None:
        return "".join([f'<circle cx="{x}" cy="{y - 4}" r="7" fill="none" stroke="{SOFT}" stroke-width="1.2" stroke-dasharray="2 2" data-lamp="{escape(name)}"/>',
                        _text(x + 14, y, name, size=12, fill=SOFT), _text(x + 14, y + 15, missing, size=10.5, fill=SOFT)])
    if not state:
        return _led(x, y - 4, False, colour, name) + _text(x + 14, y, name, size=12, fill=MID)
    return "".join([_led(x, y - 4, True, colour, name), _text(x + 14, y, name, size=12, weight="700"),
                    _text(x + 14, y + 15, "SET" + (f" since {_num(since, 1)} s" if since is not None else ""), size=10.5, weight="600")])


def level_of(soc) -> Optional[float]:
    """The level of the pack in the picture: the mean state of charge of its series groups, held between 0 and 1;
    None when the state of charge is not counted."""
    if not soc:
        return None
    mean = float(np.mean(soc))
    return None if mean != mean else float(np.clip(mean, 0.0, 1.0))


def _pack(ns: int, np_cells: int, level: Optional[float]) -> str:
    """The pack as one cylindrical cell, whatever the number of its groups: a metal can with its positive cap, filled
    up to the state of charge in the colours of LEVEL_STOPS, with two faint rings for a stack of cells in series."""
    cx, rx, ry, top, foot = PACK_X, CAN_RX, CAN_RY, CAN_TOP, CAN_FOOT
    in_top, in_foot = top + 8, foot - 4
    can = f"M{cx - rx} {top} V{foot} A{rx} {ry} 0 0 0 {cx + rx} {foot} V{top} A{rx} {ry} 0 0 0 {cx - rx} {top} Z"
    stops = "".join(f'<stop offset="{o:g}" stop-color="{c}"/>' for o, c in LEVEL_STOPS)
    p = ['<defs>',
         f'<linearGradient id="level" gradientUnits="userSpaceOnUse" x1="0" y1="{in_foot}" x2="0" y2="{in_top}">{stops}</linearGradient>',
         '<linearGradient id="round" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000000" stop-opacity="0.34"/>'
         '<stop offset="0.16" stop-color="#ffffff" stop-opacity="0.46"/><stop offset="0.34" stop-color="#ffffff" stop-opacity="0.05"/>'
         '<stop offset="0.70" stop-color="#000000" stop-opacity="0.04"/><stop offset="1" stop-color="#000000" stop-opacity="0.36"/></linearGradient>',
         '<linearGradient id="metal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#737a84"/><stop offset="0.22" stop-color="#f4f5f7"/>'
         '<stop offset="0.5" stop-color="#b4bac2"/><stop offset="0.8" stop-color="#8a919b"/><stop offset="1" stop-color="#5d646e"/></linearGradient>',
         f'<clipPath id="can"><path d="{can}"/></clipPath>',
         '<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter>', '</defs>',
         _line(cx, RAIL, cx, top - 28), _line(cx, foot + ry, cx, FOOT),
         f'<ellipse cx="{cx}" cy="{foot + ry + 6}" rx="{rx * 0.92:.1f}" ry="7" fill="#000000" opacity="0.16" filter="url(#soft)"/>',
         f'<path d="{can}" fill="#eef1f5"/>', '<g clip-path="url(#can)">']
    if level is not None:
        y = in_foot - (in_foot - in_top) * level
        p += [f'<rect class="pack-level" data-level="{level:.4f}" x="{cx - rx}" y="{y:.1f}" width="{2 * rx}" height="{foot + ry - y:.1f}" fill="url(#level)"/>',
              f'<ellipse cx="{cx}" cy="{y:.1f}" rx="{rx}" ry="{ry * 0.8:.1f}" fill="#ffffff" opacity="0.38"/>']
    for frac in (1 / 3, 2 / 3):
        y = in_foot - frac * (in_foot - in_top)
        p.append(f'<path d="M{cx - rx} {y:.1f} A{rx} {ry} 0 0 0 {cx + rx} {y:.1f}" fill="none" stroke="{INK}" stroke-opacity="0.22" stroke-width="1.5"/>')
    p += ['</g>', f'<path d="{can}" fill="url(#round)"/>', f'<path d="{can}" fill="none" stroke="#4b525c" stroke-width="1.5"/>',
          f'<ellipse cx="{cx}" cy="{top}" rx="{rx}" ry="{ry}" fill="url(#metal)" stroke="#4b525c" stroke-width="1.5"/>',
          f'<ellipse cx="{cx}" cy="{top - 1}" rx="{rx * 0.74:.1f}" ry="{ry * 0.72:.1f}" fill="#d9dde2" stroke="#8a919b" stroke-width="1"/>',
          f'<ellipse cx="{cx}" cy="{top - 2}" rx="31" ry="6.5" fill="#f3efe6" stroke="#b9a98a" stroke-width="1"/>',
          f'<path d="M{cx - 22} {top - 3} V{top - 21} A22 5 0 0 1 {cx + 22} {top - 21} V{top - 3} A22 5 0 0 1 {cx - 22} {top - 3} Z" '
          f'fill="url(#metal)" stroke="#4b525c" stroke-width="1.2"/>',
          f'<ellipse cx="{cx}" cy="{top - 21}" rx="22" ry="5" fill="#eceef1" stroke="#4b525c" stroke-width="1.2"/>',
          f'<ellipse cx="{cx}" cy="{top - 23}" rx="9" ry="2.6" fill="#b4bac2" stroke="#4b525c" stroke-width="1"/>',
          f'<path d="M{cx - rx} {foot - 9} A{rx} {ry} 0 0 0 {cx + rx} {foot - 9}" fill="none" stroke="#4b525c" stroke-opacity="0.55" stroke-width="1.2"/>',
          _text(cx + rx + 12, top - 10, "+", size=22, weight="700"), _text(cx + rx + 12, foot + 16, "−", size=22, weight="700")]
    for frac, name in ((0.0, "0"), (0.25, ""), (0.5, "50"), (0.75, ""), (1.0, "100 %")):
        y = in_foot - frac * (in_foot - in_top)
        p.append(_line(cx + rx + 3, f"{y:.1f}", cx + rx + (10 if name else 7), f"{y:.1f}", stroke=MID, width=1))
        if name:
            p.append(_text(cx + rx + 13, f"{y + 4:.1f}", name, size=10.5, fill=MID))
    p.append(_text(30, 182, f"Pack {ns}S{np_cells}P", size=13.5, weight="700"))
    return "".join(p)


def flow_of(i_pack: float, t_s) -> Optional[dict]:
    """How the moving arrowheads of a pack current are drawn: None below RESIDUAL_A, else the direction ("charge" into
    the pack, "discharge" out of it), its colour (red for a charge, blue for a discharge), the time an arrowhead needs
    for ARROW_PITCH (shorter for more current, within what a picture of ten frames a second can show) and ``phase``,
    the part of a pitch the arrowheads have moved at the time ``t_s``."""
    if abs(i_pack) < RESIDUAL_A:
        return None
    period = float(np.clip(6.0 / abs(i_pack), 0.3, 2.4))
    out = i_pack < 0
    return {"direction": "discharge" if out else "charge", "colour": DISCHARGE if out else CHARGE, "period_s": period,
            "phase": round((float(t_s or 0.0) / period) % 1.0, 4)}


def stream_size(np_cells: int) -> tuple:
    """(number of streams, half height of an arrowhead, stroke width) of the current inside the pack: one stream per
    parallel cell, at most MAX_STREAMS, with arrowheads that get smaller the more cells share the current."""
    n = int(np.clip(np_cells, 1, MAX_STREAMS))
    return n, max(2.6, 5.0 * n ** -0.3), max(1.8, 2.4 * n ** -0.2)


def _stream(ident: str, x1, y1, x2, y2, flow: dict, *, size=5.0, width=2.4, halo=False, kind="wire") -> str:
    """Arrowheads that run from (x1, y1) to (x2, y2) along a straight piece of the way of the current. They stand
    where the phase of the flow puts them and a style rule moves them on by one pitch per period."""
    horizontal = y1 == y2
    span = (x2 - x1) if horizontal else (y2 - y1)
    length = abs(span)
    if length < 6:
        return ""
    d = 1 if span > 0 else -1
    a, b = size, size * 0.8
    lo_x, lo_y = min(x1, x2), min(y1, y2)
    marks, k = [], -1
    while k * ARROW_PITCH < length + ARROW_PITCH:
        c = k * ARROW_PITCH
        if horizontal:
            marks.append(f"M{lo_x + c - b * d:.1f} {y1 - a:.1f} L{lo_x + c + b * d:.1f} {y1} L{lo_x + c - b * d:.1f} {y1 + a:.1f}")
        else:
            marks.append(f"M{x1 - a:.1f} {lo_y + c - b * d:.1f} L{x1} {lo_y + c + b * d:.1f} L{x1 + a:.1f} {lo_y + c - b * d:.1f}")
        k += 1
    shift = flow["phase"] * ARROW_PITCH * d
    move = f"translate({shift:.2f} 0)" if horizontal else f"translate(0 {shift:.2f})"
    cls = ("sx" if horizontal else "sy") + ("p" if d > 0 else "n")
    clip = (f'<rect x="{lo_x}" y="{y1 - a - 4:.1f}" width="{length}" height="{2 * a + 8:.1f}"/>' if horizontal else
            f'<rect x="{x1 - a - 4:.1f}" y="{lo_y}" width="{2 * a + 8:.1f}" height="{length}"/>')

    def layer(stroke: str, w: float, extra: str = "") -> str:
        return (f'<g transform="{move}"><path class="{cls}" d="{" ".join(marks)}" fill="none" stroke="{stroke}" stroke-width="{w:.2f}" '
                f'stroke-linecap="round" stroke-linejoin="round"{extra} style="animation-duration:{flow["period_s"]:.3f}s"/></g>')

    return (f'<clipPath id="{ident}">{clip}</clipPath><g clip-path="url(#{ident})" data-stream="{kind}" data-move="{cls}">'
            + (layer("#ffffff", width + 1.8, ' opacity="0.9"') if halo else "") + layer(flow["colour"], width) + "</g>")


def charger_phase(set_a: float, i_pack: float, charge_on: bool, cutoff_a=None) -> str:
    """What a declared charger does in a state, read from the logged pack current and the request: "cc" (it gives its
    current setting), "cv" (its voltage limit holds the current below the setting), "stopped" (no current with the
    charge FET on and a cut-off current declared: the charger ended its charge) or "refused" (no current, the charge
    FET is off). A charger without a cut-off that gives nothing with the charge FET on is at its voltage limit."""
    if i_pack >= RESIDUAL_A:
        return "cc" if i_pack >= set_a - REQUEST_A else "cv"
    if not charge_on:
        return "refused"
    return "stopped" if cutoff_a is not None else "cv"


def _pill(cx, y, label: str, on: bool, colour: str) -> str:
    """A lamp with its name inside, of the box of the source: lit in ``colour`` or dark."""
    w, h = 46, 15
    fill, edge, ink = (colour, colour, "#ffffff") if on else ("#ffffff", SOFT, SOFT)
    return (f'<rect x="{cx - w / 2:g}" y="{y:g}" width="{w}" height="{h}" rx="7.5" fill="{fill}" stroke="{edge}" stroke-width="1.2" '
            f'data-lamp="{escape(label)}" data-on="{int(bool(on))}"/>'
            + _text(cx, y + 11, label, size=9.5, fill=ink, anchor="middle", weight="700"))


def _source_box(source: dict, request: float, i_pack: float, charge_on: bool, colour) -> str:
    """The box of what asks the pack for current (the ``source`` of a state): its name, its lamps, the pack current
    and what it is set to. The box is 108 px wide, so every line is short."""
    kind = source.get("kind")
    value = ("value", f"{_num(i_pack, 2)} A")
    if kind == "charger":
        set_a, limit, cutoff = float(source.get("set_a") or request), source.get("limit_v"), source.get("cutoff_a")
        phase = charger_phase(set_a, i_pack, charge_on, cutoff)
        rows = [("title", "Charger"), ("pills", (("CC", phase == "cc", CHARGE), ("CV", phase == "cv", CHARGE))), value,
                ("line", f"set {_num(set_a, 2)} A"),
                ("line", f"{_num(limit, 2)} V held" if phase == "cv" else
                 f"stopped at {cutoff:g} A" if phase == "stopped" else f"limit {_num(limit, 2)} V")]
    elif kind == "load":
        rows = [("title", "Load")]
        braking, load_a = bool(source.get("braking")), source.get("load_a")
        if source.get("regenerates"):
            rows.append(("pills", (("DRIVE", not braking, DISCHARGE), ("BRAKE", braking, CHARGE))))
        rows += [value, ("line", f"request {_num(request, 2)} A")]
        if braking and load_a:
            rows += [("line", f"returned: {100.0 * request / load_a:.0f} %"), ("line", f"of {load_a:g} A drawn")]
        else:
            rows.append(("line", "current source"))
    elif kind == "charge_source":
        rows = [("name", "Charge current"), ("name", "source"), value, ("line", f"request {_num(request, 2)} A"),
                ("line", "no voltage limit")]
    else:
        kind, rows = "none", [("title", "No request"), ("line", f"request {_num(request, 2)} A")]
    height = {"title": 21, "name": 15, "pills": 23, "value": 25, "line": 14}
    y = LOAD_TOP + (LOAD_FOOT - LOAD_TOP - sum(height[r[0]] for r in rows)) / 2
    p = [f'<rect x="{LOAD_X - 54}" y="{LOAD_TOP}" width="108" height="{LOAD_FOOT - LOAD_TOP}" fill="#ffffff" stroke="{INK}" '
         f'stroke-width="1.8" data-source="{kind}"/>']
    for row, what in rows:
        if row == "title":
            p.append(_text(LOAD_X, f"{y + 15:.1f}", what, size=15, anchor="middle", weight="700"))
        elif row == "name":
            p.append(_text(LOAD_X, f"{y + 12:.1f}", what, size=12.5, anchor="middle", weight="700"))
        elif row == "pills":
            p += [_pill(LOAD_X + dx, round(y + 3, 1), label, on, lit) for dx, (label, on, lit) in zip((-25, 25), what)]
        elif row == "value":
            p.append(_text(LOAD_X, f"{y + 19:.1f}", what, size=15, fill=colour or INK, anchor="middle", weight="600", mono=True))
        else:
            p.append(_text(LOAD_X, f"{y + 11:.1f}", what, size=10.5, fill=MID, anchor="middle", mono=row == "line" and what.startswith("request")))
        y += height[row]
    return "".join(p)


def _diode_lamp(x, y, diode: Optional[dict], exceeded: Optional[dict] = None) -> str:
    """The lamp BODY DIODE of the status board, in the free place of "Pack state": dark while no body diode carries a
    current; else lit with a "!", the current and the time, and the power against the declared limit or the words
    that the heat is not known (_diode_colours). Once the declared limit was exceeded (``exceeded``,
    _diode_exceeded) it stays lit to the end of the run, also while no current flows, and says FAIL with the time the
    limit was exceeded and the largest power a diode carried against the limit."""
    if exceeded is not None:
        worst = f"{exceeded['worst_w']:.1f}" if exceeded["worst_w"] < 99.95 else f"{exceeded['worst_w']:.0f}"    # the line stays short
        return "".join([
            f'<circle cx="{x}" cy="{y - 4}" r="8" fill="{HAZARD}" stroke="{HAZARD_DARK}" stroke-width="1" '
            f'data-lamp="{DIODE_LAMP}" data-hazard="1" data-fail="1"/>',
            _text(x, y, "!", size=11, fill="#ffffff", anchor="middle", weight="700"),
            _text(x + 14, y, DIODE_LAMP, size=12, weight="700"),
            _text(x + 14, y + 15, f"FAIL at {exceeded['t_s']:.1f} s", size=10.5, fill=HAZARD_DARK, weight="700"),
            _text(x + 14, y + 28, f"{worst} W > limit {exceeded['limit_w']:g} W", size=10.5, fill=HAZARD_DARK, weight="600")])
    if diode is None:
        return _led(x, y - 4, False, WARN, DIODE_LAMP) + _text(x + 14, y, DIODE_LAMP, size=12, fill=MID)
    fill, on_fill, beside = _diode_colours(diode)
    heat = (f"{diode['power_w']:.1f} W · limit {diode['limit_w']:g} W" if diode.get("limit_w") is not None else "heat not known")
    return "".join([
        f'<circle cx="{x}" cy="{y - 4}" r="8" fill="{fill}" stroke="{HAZARD_DARK if diode.get("hazard") else fill}" stroke-width="1" '
        f'data-lamp="{DIODE_LAMP}" data-hazard="{1 if diode.get("hazard") else 0}"/>',
        _text(x, y, "!", size=11, fill=on_fill, anchor="middle", weight="700"),
        _text(x + 14, y, DIODE_LAMP, size=12, weight="700"),
        _text(x + 14, y + 15, _diode_words(diode, " for "), size=10.5, fill=beside, weight="600"),
        _text(x + 14, y + 28, heat, size=10.5, fill=beside, weight="600")])


def _status(board: dict, diode: Optional[dict] = None, exceeded: Optional[dict] = None, diode_lamp: bool = True) -> str:
    """The status board: every state the logs can show, and which of them is set. ``diode`` (_diode_at) is the current
    through a body diode at this tick, None when there is none; ``exceeded`` (_diode_exceeded) the declared limit of
    a body diode as exceeded up to this tick, None when it is not. ``diode_lamp`` False leaves the lamp BODY DIODE out:
    a pack with separate charge and discharge paths has no body diode in the path of the pack current."""
    x0, y0, w = STATUS_X, CANVAS_Y, STATUS_W
    no_data, since_no_data = board["no_data"]
    protection = board["protection"]
    tripped = [c for c in CHANNELS if protection.get(c, (False, None))[0]]
    missing = "after the run" if board.get("live") else "not reported"
    p = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{CANVAS_H}" fill="{PANEL}" stroke="{HAIR}"/>',
         f'<rect x="{x0}" y="{y0}" width="{w}" height="26" fill="{STRIP}" stroke="{HAIR}"/>',
         _text(x0 + 10, y0 + 18, "Status", size=12.5, weight="600"),
         _text(x0 + w - 10, y0 + 18, ("tripped: " + ", ".join(tripped)) if tripped else "no protection channel tripped", size=11.5,
               fill=INK if tripped else MID, anchor="end", weight="700" if tripped else "normal")]
    groups = (("Protection", CRIT, [(c,) + tuple(protection.get(c, (False, None))) for c in CHANNELS], 52),
              ("Pack state", WARN, [("NO DATA", no_data, since_no_data)] + [tuple(x) for x in board["pack_state"]], 214),
              ("From outside", BLUE, [tuple(x) for x in board["outside"]], 376))
    for name, colour, lamps, dy in groups:
        p.append(_text(x0 + 14, y0 + dy, name, size=12, fill=MID))
        for k, (lamp, on, since) in enumerate(lamps):
            p.append(_lamp(x0 + 24 + (k % 2) * 124, y0 + dy + 26 + (k // 2) * 40, lamp, on, since, missing, colour))
    if diode_lamp:
        p.append(_diode_lamp(x0 + 24 + 124, y0 + 214 + 26 + 2 * 40, diode, exceeded))   # the sixth place of "Pack state"
    for dy in (190, 352, 474):
        p.append(_line(x0 + 12, y0 + dy, x0 + w - 12, y0 + dy, stroke=HAIR, width=1))
    for k, (colour, said) in enumerate(((CRIT, "a protection"), (WARN, "a state of the pack"), (BLUE, "a command from outside"))):
        p += [_led(x0 + 24, y0 + 496 + 22 * k, True, colour), _text(x0 + 38, y0 + 500 + 22 * k, said, size=11, fill=MID)]
    p += [f'<circle cx="{x0 + 148}" cy="{y0 + 496}" r="7" fill="{HAZARD}" stroke="{HAZARD_DARK}" stroke-width="1" data-legend="hazard"/>',
          _text(x0 + 148, y0 + 500, "!", size=10, fill="#ffffff", anchor="middle", weight="700"),
          _text(x0 + 162, y0 + 500, "a hazard", size=11, fill=MID)]
    return "".join(p)


def circuit_svg(state: dict, *, title: str = "", note: str = "", wire_mohm: float = 0.0, pchg_ohm: Optional[float] = None,
                pdsg_ohm: Optional[float] = None) -> str:
    """The picture of one state (state_at) as an SVG text of WIDTH x HEIGHT; ``title`` and ``note`` go into the head.
    A state without ``board`` (made by hand) gets the protection lamps from its ``trips`` and no other lamp.

    ``wire_mohm`` (the resistance of the wire between the pack and its terminals, milliohm), ``pchg_ohm`` and
    ``pdsg_ohm`` (the resistors of the precharge and the predischarge path) are numbers a person types. The plant has
    none of them: the picture writes them where they sit and works out the voltage at the terminals with the wire."""
    ns = int(state.get("ns") or len(state.get("v_group") or []) or 1)
    np_cells = int(state.get("np") or 1)
    v_group = list(state.get("v_group") or [])
    soc = state.get("soc_group")
    i_pack, i_cmd = float(state.get("i_pack_a") or 0.0), float(state.get("i_cmd_a") or 0.0)
    request = state.get("request_a")
    request = i_cmd if request is None else float(request)
    seen = state.get("seen") or {}
    trips = state.get("trips") or {}
    charge_on, discharge_on = bool(state.get("charge_enable")), bool(state.get("discharge_enable"))
    v_pack = float(sum(v_group)) if v_group else None
    wire = float(wire_mohm or 0.0) if wire_mohm and wire_mohm > 0 else 0.0
    board = state.get("board") or {"no_data": (False, None), "last_valid_t": None,
                                    "protection": {c: (bool(trips.get(c)), None) for c in CHANNELS},
                                    "pack_state": [(name, None, None) for name, _, _ in PACK_STATES],
                                    "outside": [(name, None, None) for name, _, _ in OUTSIDE], "status_word": None, "live": False}
    # with a declared board current the cells give more than passes the FETs: the meter and "I pack" show the pack
    # current, the way through the FETs to the source the current of the FET path. Without one they are one current
    tap = state.get("board_current")
    i_fet = i_cmd if tap is not None else i_pack
    flow = flow_of(i_fet, state.get("t_s"))
    colour = flow["colour"] if flow else None
    flow_pack = flow if tap is None else flow_of(i_pack, state.get("t_s"))
    colour_pack = flow_pack["colour"] if flow_pack else None
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
         f'font-family="Segoe UI, system-ui, sans-serif">', _STYLE,
         f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#ffffff"/>',
         _text(20, 32, title or "Closed loop", size=17, weight="700"),
         _text(WIDTH - 20, 32, (note + "   " if note else "") + f"t = {_num(state.get('t_s'), 1)} s", size=17, anchor="end",
               weight="700"),
         _line(20, 46, WIDTH - 20, 46, width=1.5),
         f'<rect x="{CANVAS_X}" y="{CANVAS_Y}" width="{CANVAS_W}" height="{CANVAS_H}" fill="{PANEL}" stroke="{HAIR}"/>']

    # ---- left: the values of the pack, and its highest and its lowest group
    if soc:
        soc_text = _num(100.0 * float(np.mean(soc)), 1)
        spread = max(soc) - min(soc) >= 0.0005
        soc_note, soc_tail = (f"{_num(100 * min(soc), 1)} .. {_num(100 * max(soc), 1)}", "%") if spread else ("", "")
    else:
        soc_text, soc_note, soc_tail = "-", "not counted", ""
    if state.get("temp_max_c") is not None:
        temp_text, temp_note = _num(state["temp_max_c"], 1), f"coldest cell {_num(state.get('temp_min_c'), 1)}"
        temp_label = "T hottest cell [°C]"
    else:
        temp_text, temp_note, temp_label = _num(seen.get("temperature_c"), 1), "as the firmware gets it", "T [°C]"
    y = 192
    p += [_field(30, y, 104, "V pack [V]", _num(v_pack, 3)), _field(30, y + 54, 104, "I pack [A]", _num(i_pack, 2), fill=colour_pack or INK),
          _field(30, y + 108, 104, "SOC [%]", soc_text)]
    y += 108 + 46
    if soc_note:
        p.append(_text(30, y + 13, soc_note, size=10.5, fill=MID, tail=soc_tail))
        y += 16
    p.append(_field(30, y + 8, 104, temp_label, temp_text))
    p.append(_text(30, y + 8 + 46 + 13, temp_note, size=10.5, fill=MID))
    y += 8 + 46 + 16
    if v_group:
        hi, lo = int(np.argmax(v_group)), int(np.argmin(v_group))
        p += [_field(30, y + 8, 104, f"V max · G{hi + 1}", _num(v_group[hi], 3)), _field(30, y + 62, 104, f"V min · G{lo + 1}", _num(v_group[lo], 3))]

    # ---- the pack, the + rail with the two FETs and the paths around them, the wire, the terminals, the load, the - rail
    p.append(_pack(ns, np_cells, level_of(soc)))
    # a current through a body diode: state_at reads it from the logs with the enables of the tick before; a state made
    # by hand has its own enables alone and knows no time
    if "diode" in state:
        diode = state["diode"]
    elif flow is not None and charge_on != discharge_on and (i_fet < 0) == discharge_on:
        diode = {"fet": "discharge" if charge_on else "charge", "current_a": abs(i_fet), "for_s": None}
    else:
        diode = None
    via_charge = diode is not None and diode["fet"] == "charge"          # a discharge through the diode of the charge FET
    via_discharge = diode is not None and diode["fet"] == "discharge"
    exceeded = state.get("diode_exceeded")           # the declared limit of a body diode, once exceeded: to the end of the run
    parallel = bool(state.get("fets_parallel"))      # separate charge and discharge paths: no body diode is drawn or named
    if parallel:
        diode, via_charge, via_discharge, exceeded = None, False, False, None
    rail_end = WIRE_X - 22 if wire else LOAD_X
    p += [_line(a, RAIL, b, RAIL) for a, b in ((PACK_X, METER_X - 52), (METER_X + 52, CHG_X - 40), (CHG_X + 40, DSG_X - 40), (DSG_X + 40, rail_end))]
    if wire:
        drop = i_fet * wire / 1000.0                   # a discharge (a negative current) lowers the terminals, a charge raises them
        p += [_line(WIRE_X + 22, RAIL, LOAD_X, RAIL),
              f'<rect x="{WIRE_X - 22}" y="{RAIL - 9}" width="44" height="18" fill="#ffffff" stroke="{INK}" stroke-width="1.8"/>',
              _text(WIRE_X, RAIL - 18, "R wire", size=11.5, anchor="middle", weight="600"),
              _text(WIRE_X, RAIL + 28, f"{wire:g} mΩ", size=11.5, anchor="middle", mono=True)]
        if flow:
            p.append(_text(WIRE_X, RAIL + 43, f"{_num(drop, 3)} V", size=11, fill=colour, anchor="middle", mono=True))
    else:
        drop = 0.0
    p += [_line(LOAD_X, RAIL, LOAD_X, LOAD_TOP), _line(LOAD_X, LOAD_FOOT, LOAD_X, FOOT), _line(PACK_X, FOOT, LOAD_X, FOOT),
          _bypass(CHG_X, "PCHG", pchg_ohm), _bypass(DSG_X, "PDSG", pdsg_ohm),
          _fet(CHG_X, "CHG FET", charge_on, True, diode if via_charge else None, colour,
               exceeded if exceeded and exceeded["fet"] == "charge" else None, not parallel),
          _fet(DSG_X, "DSG FET", discharge_on, False, diode if via_discharge else None, colour,
               exceeded if exceeded and exceeded["fet"] == "discharge" else None, not parallel)]
    # the current at the + end of the pack: a meter on the rail, and over it the same value with its direction
    direction = "discharge" if i_pack < 0 else "charge"
    flow, colour, flow_fet, colour_fet = flow_pack, colour_pack, flow, colour        # the meter is at the + end of the pack
    p += [f'<rect x="{METER_X - 52}" y="{RAIL - 15}" width="104" height="30" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>',
          _text(METER_X + 26, RAIL + 5, _num(i_pack, 2), size=15, fill=colour or INK, anchor="end", weight="600", mono=True),
          _text(METER_X + 44, RAIL + 5, "A", size=13, fill=MID, anchor="end"),
          _text(METER_X, RAIL - 24, f"{_num(i_pack, 2)} A" + (f" ({direction})" if flow else " (no current)"), size=12,
                fill=colour or MID, anchor="middle", weight="600")]
    flow, colour = flow_fet, colour_fet
    for yy, name, dy in ((RAIL, "PACK+", -16), (FOOT, "PACK−", 28)):
        p += [f'<rect x="{TERM_X - 8}" y="{yy - 8}" width="16" height="16" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>',
              _text(TERM_X - 6, yy + dy, name, size=11.5, weight="700")]
    bus = state.get("bus_capacitance_f")
    if bus:                                           # the capacitance at the terminals that the run declares with a load that regenerates
        p += [_line(CAP_X, RAIL, CAP_X, 316), _line(CAP_X - 16, 316, CAP_X + 16, 316, width=2.5), _line(CAP_X - 16, 328, CAP_X + 16, 328, width=2.5),
              _line(CAP_X, 328, CAP_X, FOOT), f'<circle cx="{CAP_X}" cy="{RAIL}" r="3.5" fill="{INK}"/>', f'<circle cx="{CAP_X}" cy="{FOOT}" r="3.5" fill="{INK}"/>',
              _text(CAP_X - 22, 318, "C bus", size=11.5, anchor="end", weight="600"),
              _text(CAP_X - 22, 333, f"{bus * 1e6:g} µF", size=11, anchor="end", mono=True),
              _text(CAP_X - 22, 347, "declared", size=10.5, fill=MID, anchor="end")]
        if pdsg_ohm:
            p.append(_text(CAP_X - 22, 361, f"τ {pdsg_ohm * bus * 1000:.3g} ms", size=10.5, fill=MID, anchor="end", mono=True))
    # what asks the pack for current: a charger, a load or a current source (state_at gives it; a state made by hand
    # has the request alone, and a charge request is then a current source, because nothing declares a charger)
    source = state.get("source")
    if not isinstance(source, dict):
        source = ({"kind": "load", "regenerates": False, "braking": False} if request < -REQUEST_A else
                  {"kind": "charge_source"} if request > REQUEST_A else {"kind": "none"})
    asks_charge, asks_discharge = request > REQUEST_A, request < -REQUEST_A
    stopped = (asks_discharge and not discharge_on) or (asks_charge and not charge_on)
    p.append(_source_box(source, request, i_fet, charge_on, colour))
    # the voltage at the terminals: the pack voltage, less what a typed wire resistance drops
    v_term = None if v_pack is None else v_pack + drop
    if asks_discharge:
        terminals = f"{_num(v_term, 3)} V at the terminals" if discharge_on else "cut off by the DSG FET"
    elif asks_charge:
        terminals = f"{_num(v_term, 3)} V at the terminals" if charge_on else "refused by the CHG FET"
    else:
        terminals = f"{_num(v_term, 3)} V at the terminals" if discharge_on else ""
    ic = state.get("ic") if state.get("ic") in IC_KINDS else None      # a DUT with an IC has two boxes, one under the other
    ty = 452 + (TWO_BOXES_LOWER if ic else 0)                           # and the terminals box stands below them
    p += [f'<rect x="520" y="{ty}" width="202" height="46" fill="#ffffff" stroke="{SOFT}"/>',
          f'<rect x="520" y="{ty}" width="202" height="18" fill="{STRIP}" stroke="{SOFT}"/>',
          _text(621, ty + 13, "Terminals", size=11, fill=MID, anchor="middle")]
    if terminals:
        p.append(_text(621, ty + 37, terminals, size=12.5, fill=CRIT if stopped else INK, anchor="middle", weight="600", mono=True))
    if wire and flow and not stopped and v_pack is not None:
        p.append(_text(621, ty + 62, f"pack {_num(v_pack, 3)} V {'−' if drop < 0 else '+'} {abs(drop):.3f} V in the wire", size=11, fill=MID, anchor="middle"))

    # ---- the firmware: what it saw
    fx, fy, fw, fh = 316, 290, 336, 120
    word = board.get("status_word")
    status_word = "status word " + (str(word) if word is not None else "-")
    if ic is None:                           # a DUT that reads its measurements itself: one box, what the firmware saw
        p += [f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>',
              f'<rect x="{fx}" y="{fy}" width="{fw}" height="26" fill="{STRIP}" stroke="{INK}" stroke-width="1.5"/>',
              _text(fx + 10, fy + 18, "BMS firmware (DUT)", size=12.5, weight="600"),
              _text(fx + fw - 10, fy + 18, status_word, size=11.5, fill=MID, anchor="end"),
              _line(CHG_X, RAIL + 62, CHG_X, fy, stroke=MID, width=1.2, dash="4 4"), _line(DSG_X, RAIL + 62, DSG_X, fy, stroke=MID, width=1.2, dash="4 4"),
              _line(PACK_X + CAN_RX + 2, fy + 60, fx, fy + 60, stroke=MID, width=1.2, dash="4 4"),
              _text((PACK_X + CAN_RX + 2 + fx) / 2, fy + 52, "V, I, T", size=10.5, fill=MID, anchor="middle")]
        cells = (("V max seen", seen.get("max_group_voltage_v"), 3, "V"), ("I seen", seen.get("pack_current_a"), 2, "A"),
                 ("V min seen", seen.get("min_group_voltage_v"), 3, "V"), ("T seen", seen.get("temperature_c"), 1, "°C"))
        for k, (label, value, digits, unit) in enumerate(cells):
            x0, yy = fx + 12 + (k % 2) * 168, fy + 56 + (k // 2) * 34
            p += [_text(x0, yy, label, size=12, fill=MID), _text(x0 + 148, yy, f"{_num(value, digits)} {unit}", size=13, anchor="end", weight="600", mono=True)]
    else:
        p.append(_ic_and_host(ic, state, seen, status_word))
        fh = IC_BOX_H + BUS_GAP + HOST_BOX_H      # the tap of the board current leaves under the lower box

    # ---- the current that moves: arrowheads along the way it takes, Np smaller streams inside the pack
    if flow:
        out = flow["direction"] == "discharge"
        through = "charge-diode" if via_charge else "discharge-diode" if via_discharge else "fets"
        pieces = [(PACK_X, CAN_TOP - 28, PACK_X, RAIL), (PACK_X, RAIL, METER_X - 52, RAIL), (METER_X + 52, RAIL, CHG_X - 40, RAIL),
                  (CHG_X + 40, RAIL, DSG_X - 40, RAIL), (DSG_X + 40, RAIL, rail_end, RAIL)]
        if wire:
            pieces.append((WIRE_X + 22, RAIL, LOAD_X, RAIL))
        pieces += [(LOAD_X, RAIL, LOAD_X, LOAD_TOP), (LOAD_X, LOAD_FOOT, LOAD_X, FOOT), (LOAD_X, FOOT, PACK_X, FOOT),
                   (PACK_X, FOOT, PACK_X, CAN_FOOT + 14)]
        lit = " ".join(f"M{x1} {y1} L{x2} {y2}" for x1, y1, x2, y2 in pieces)
        p.append(f'<path class="flow-light" data-through="{through}" d="{lit}" fill="none" stroke="{colour}" stroke-width="9" '
                 f'stroke-linecap="round" opacity="0.26" filter="url(#soft)"/>')
        n, size, width = stream_size(np_cells)
        pitch = min(26.0, 104.0 / n)
        for c in range(n):
            x = round(PACK_X + (c - (n - 1) / 2) * pitch, 1)
            pieces.append((x, CAN_FOOT - 14, x, CAN_TOP + 20, "cell"))
        for k, piece in enumerate(pieces):
            x1, y1, x2, y2 = piece[:4]
            if not out:                                # a charge runs the other way
                x1, y1, x2, y2 = x2, y2, x1, y1
            p.append(_stream(f"s{k}", x1, y1, x2, y2, flow, size=size, width=width, halo=True, kind="cell") if len(piece) == 5
                     else _stream(f"s{k}", x1, y1, x2, y2, flow))

    # ---- the board of the pack: its tap, and what it draws from the cells. The tap is part of every picture (asked for
    # by the lead on 2026-11-24): the board of a pack is always fed by its cells. A run that declares no board current
    # drew none in the simulation, which is what the grey line without a flow and "0 mA" say; with a current the line
    # carries it, as before
    drawn = float(tap.get("current_a") or 0.0) if tap is not None else 0.0
    on = drawn > RESIDUAL_A
    ink = INK if on else SOFT
    p += [_line(TAP_X, RAIL, TAP_X, fy, stroke=ink, width=1.6), _line(TAP_X, fy + fh, TAP_X, FOOT, stroke=ink, width=1.6),
          f'<circle cx="{TAP_X}" cy="{RAIL}" r="3.2" fill="{ink}"/>', f'<circle cx="{TAP_X}" cy="{FOOT}" r="3.2" fill="{ink}"/>',
          _text(TAP_X + 8, 246, "board", size=11, fill=MID)]
    if on:
        board_flow = flow_of(-drawn, state.get("t_s"))
        way = [(PACK_X, CAN_TOP - 28, PACK_X, RAIL), (PACK_X, RAIL, METER_X - 52, RAIL), (METER_X + 52, RAIL, TAP_X, RAIL),
               (TAP_X, RAIL, TAP_X, fy), (TAP_X, fy + fh, TAP_X, FOOT), (TAP_X, FOOT, PACK_X, FOOT),
               (PACK_X, FOOT, PACK_X, CAN_FOOT + 14)]
        lit = " ".join(f"M{x1} {y1} L{x2} {y2}" for x1, y1, x2, y2 in way)
        p.append(f'<path d="{lit}" fill="none" stroke="{board_flow["colour"]}" stroke-width="7" stroke-linecap="round" '
                 f'opacity="0.22" filter="url(#soft)" data-through="board"/>')
        p += [_stream(f"b{j}", *piece, board_flow, size=3.8, width=2.0) for j, piece in enumerate(way)]
        p.append(_text(TAP_X + 8, 261, f"{drawn * 1000:.0f} mA", size=12.5, fill=board_flow["colour"], weight="700", mono=True))
    else:
        p.append(_text(TAP_X + 8, 261, "0 mA", size=12.5, fill=SOFT, weight="700", mono=True))
        if tap is not None and tap.get("hold") is False:
            p.append(_text(TAP_X + 8, 275, "MCU off", size=10.5, fill=SOFT))

    # ---- the status board and the notes under the picture
    p.append(_status(board, diode, exceeded, not parallel))
    notes = []
    if tap is not None:
        notes.append("The board draws its current from the cells while the firmware holds its supply. It does not pass the "
                     "FETs: I pack is what leaves the cells.")
    if board["no_data"][0]:
        held = (f" the protection lamps hold their state of t = {_num(board['last_valid_t'], 1)} s."
                if board.get("last_valid_t") is not None else "")
        notes.append("No valid data from the firmware (for example no answer from the gauge):" + held)
    if asks_charge and not charge_on:
        if source.get("kind") == "charger":
            notes.append("The open CHG FET refuses the charge current. A charger stops by itself: it gives nothing and "
                         "its terminals stay at its voltage limit.")
        else:
            # the pack model lets a refused current vanish: say what that leaves out, so the picture is not read as "all is well"
            notes.append("The open CHG FET refuses the charge current. The pack model has no bus: a source that cannot stop "
                         "(regeneration) would raise the bus voltage here.")
    notes.append("Red arrowheads: into the pack (charge); blue: out of it (discharge); one stream per parallel cell inside the pack. "
                 "Typed values (R wire, PCHG, PDSG) and the grey paths are not in the pack model.")
    for k, line in enumerate(notes):
        p.append(_text(20, HEIGHT - 12 - 15 * (len(notes) - 1 - k), line, size=10.5, fill=MID))
    p.append("</svg>")
    return "".join(p)
