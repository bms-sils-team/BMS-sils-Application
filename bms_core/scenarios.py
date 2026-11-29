"""Scenario specifications (SCN-*) and their Tier A realisation.

A scenario is data: which requirements it verifies, the stimulus the DUT receives,
optional sensor faults, and what outcome class is expected. Tier A scenarios are
realised as a (N, 4) tick array of [max_group_voltage_v, min_group_voltage_v,
pack_current_a, temperature_c] (a v1 DUT ignores the 4th column); Tier B scenarios
are handed to the MATLAB engine (engine/).

Symbolic values are resolved here, in float32, so that "thr+1ulp" means exactly one
representable float32 step above the requirement threshold the DUT compares against.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import yaml

NOMINAL = {"max_group_voltage_v": 3.70, "min_group_voltage_v": 3.70, "pack_current_a": 0.0, "temperature_c": 25.0}
SIGNALS = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")


@dataclass
class Segment:
    ticks: int
    values: dict          # signal -> number or symbolic string ("thr", "thr+1ulp", "rec-1ulp", "nan", "nominal")
    # what reaches the pack from outside in this segment, for a DUT with the command entry: command name -> number
    # (dut/interface/bms_dut_v2_command.h). A command left out has its default; an empty dict is not written.
    commands: dict = field(default_factory=dict)


@dataclass
class Fault:
    type: str             # offset | noise | frozen | dropout_nan | quantize | intermittent
    signal: str
    t0_tick: int
    t1_tick: int
    value: float = 0.0    # offset amount, quantisation step, noise sigma
    seed: int = 0
    period_ticks: int = 0
    duty: float = 0.5


@dataclass
class ScenarioSpec:
    id: str
    tier: str                         # "A" | "B"
    verifies: list[str]
    expect: str                       # trip | no_trip | fail_safe | cycles
    segments: list[Segment] = field(default_factory=list)
    faults: list[Fault] = field(default_factory=list)
    generator: dict = field(default_factory=dict)
    title: str = ""
    notes: str = ""
    version: str = "1.0.0"
    pack: dict = field(default_factory=dict)      # Tier B: ns, np, cell_stage, initial_soc, temperature_c, deviation
    stimulus: dict = field(default_factory=dict)  # Tier B: mode plant|synthetic, stop_time_s, request{t,i_a} | synthetic{...}

    def to_dict(self) -> dict:
        d = asdict(self)
        # Tier A specs carry no pack/stimulus: leave them out so their sha256 stays stable
        for key in ("pack", "stimulus"):
            if not d.get(key):
                d.pop(key, None)
        for seg in d.get("segments", []):       # a segment without commands keeps the form and the sha256 it had
            if not seg.get("commands"):
                seg.pop("commands", None)
        return d

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, d: dict) -> "ScenarioSpec":
        segs = [Segment(**s) for s in d.get("segments", [])]
        faults = [Fault(**f) for f in d.get("faults", [])]
        return cls(id=d["id"], tier=d["tier"], verifies=list(d["verifies"]), expect=d["expect"],
                   segments=segs, faults=faults, generator=d.get("generator", {}),
                   title=d.get("title", ""), notes=d.get("notes", ""), version=d.get("version", "1.0.0"),
                   pack=dict(d.get("pack") or {}), stimulus=dict(d.get("stimulus") or {}))

    @classmethod
    def load(cls, path: str | Path) -> "ScenarioSpec":
        p = Path(path)
        text = p.read_text(encoding="utf-8")
        d = yaml.safe_load(text) if p.suffix in (".yaml", ".yml") else json.loads(text)
        return cls.from_dict(d)

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in (".yaml", ".yml"):
            p.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False, allow_unicode=True), encoding="utf-8")
        else:
            p.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


# ------------------------------------------------------------------ a closed-loop scenario from load settings
LOAD_SHAPES = ("constant", "step", "square", "sine")
LOAD_STEPS_PER_PERIOD = 40          # a sine is held from one sample to the next: at most this many samples per period
LOAD_MAX_BREAKPOINTS = 200_000
LOAD_FAMILY = "LOAD"                # generator.family of a scenario made from load settings
LOAD_EXPECT = ("trip", "no_trip", "trip_latched")
#: what a load scenario can schedule from outside the pack: command -> the value it has while nothing changes it. These
#: are the first seven values of the command entry (dut/interface/bms_dut_v2_command.h) with their defaults; a test
#: compares them with bms_core.dut_build, which this module does not import
LOAD_COMMANDS = {"charge_request": 1.0, "discharge_request": 1.0, "shutdown_request": 0.0, "charger_present": 0.0,
                 "button": 0.0, "fault_reset": 0.0, "heartbeat": 1.0}
CHARGE_FAMILY = "CHARGE"            # generator.family of a scenario made from the settings of a charger
CHARGE_VARIANT = "cc-cv"            # its generator.variant: constant current, then constant voltage
#: the voltage setting of a charger is given per series group; a number above this is most likely the voltage of a
#: pack. A test compares this reader with the one of the judge (bms_core.oracle.charger), which this module does not import
CHARGER_GROUP_VOLTAGE_MAX_V = 10.0
_SCENARIO_ID = re.compile(r"^SCN-[A-Z0-9][A-Z0-9-]*$")
_REQUIREMENT_ID = re.compile(r"^REQ-[A-Z0-9-]+$")


def _nearest(x: float) -> int:
    """The nearest whole number, a half upwards (round() would take a half to the even one)."""
    return int(np.floor(float(x) + 0.5))


def load_request(shape: str, *, level_a: float, stop_time_s: float, ts_s: float, base_a: float = 0.0,
                 frequency_hz: float = 0.0, start_s: float = 0.0, duty: float = 0.5) -> dict:
    """The requested pack current of a closed-loop scenario, {"t": [...], "i_a": [...]} (+ charge, - discharge, held from
    each breakpoint to the next; every time is a whole number of ticks), from the settings of a load:

    constant  level_a from the start
    step      base_a until start_s, then level_a
    square    level_a for the first ``duty`` of every period, base_a for the rest; the period is 1 / frequency_hz
              rounded to a whole number of ticks
    sine      base_a + level_a * sin(2 pi frequency_hz t), sampled at whole ticks and held to the next sample: at most
              LOAD_STEPS_PER_PERIOD samples per period, so the frequency is exact and the curve has steps

    ValueError for settings that give no profile: an unknown shape, a number that is not finite, a run shorter than
    a tick, a step that starts after the run ends, a frequency the tick cannot follow, more than LOAD_MAX_BREAKPOINTS
    breakpoints.
    """
    if shape not in LOAD_SHAPES:
        raise ValueError(f"unknown load shape '{shape}' (one of {', '.join(LOAD_SHAPES)})")
    numbers = {"level_a": level_a, "stop_time_s": stop_time_s, "ts_s": ts_s, "base_a": base_a, "frequency_hz": frequency_hz,
               "start_s": start_s, "duty": duty}
    for name, value in numbers.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
            raise ValueError(f"{name} must be a finite number, not {value!r}")
    level_a, base_a, ts_s, stop_time_s = float(level_a), float(base_a), float(ts_s), float(stop_time_s)
    if ts_s <= 0:
        raise ValueError("ts_s must be positive")
    n_end = _nearest(stop_time_s / ts_s)
    if n_end < 1:
        raise ValueError(f"the run must last at least one tick ({ts_s:g} s)")
    ticks: list[int] = [0]
    values: list[float] = [level_a]
    if shape == "step":
        k0 = _nearest(float(start_s) / ts_s)
        if k0 >= n_end:
            raise ValueError(f"the step starts at {k0 * ts_s:g} s, when the run of {n_end * ts_s:g} s is over")
        if k0 > 0:
            ticks, values = [0, k0], [base_a, level_a]
    elif shape in ("square", "sine"):
        if frequency_hz <= 0:
            raise ValueError("frequency_hz must be positive")
        period_ticks = 1.0 / (float(frequency_hz) * ts_s)
        if shape == "square":
            if not 0.0 < duty < 1.0:
                raise ValueError("duty must be between 0 and 1")
            period = _nearest(period_ticks)
            if period < 2:
                raise ValueError(f"a square wave of {frequency_hz:g} Hz needs a period of at least 2 ticks ({2 * ts_s:g} s)")
            high = min(period - 1, max(1, _nearest(float(duty) * period)))
            if (n_end // period + 1) * 2 > LOAD_MAX_BREAKPOINTS:
                raise ValueError(f"more than {LOAD_MAX_BREAKPOINTS} breakpoints: shorten the run or lower the frequency")
            ticks, values = [], []
            for start in range(0, n_end + 1, period):
                ticks += [start, start + high]
                values += [level_a, base_a]
        else:
            if period_ticks < 4:
                raise ValueError(f"a sine of {frequency_hz:g} Hz needs a period of at least 4 ticks ({4 * ts_s:g} s)")
            every = max(1, int(np.ceil(period_ticks / LOAD_STEPS_PER_PERIOD - 1e-9)))
            if n_end // every + 1 > LOAD_MAX_BREAKPOINTS:
                raise ValueError(f"more than {LOAD_MAX_BREAKPOINTS} breakpoints: shorten the run or lower the frequency")
            ticks = list(range(0, n_end + 1, every))
            values = [base_a + level_a * float(np.sin(2.0 * np.pi * float(frequency_hz) * k * ts_s)) for k in ticks]
    t_out: list[float] = []
    i_out: list[float] = []
    for k, v in zip(ticks, values):
        if k > n_end:
            break
        v = round(float(v), 6) + 0.0                # one microampere; + 0.0 turns -0.0 into 0.0
        if i_out and v == i_out[-1]:
            continue                                # the value is held anyway
        t_out.append(round(k * ts_s, 9))
        i_out.append(v)
    return {"t": t_out, "i_a": i_out}


def request_overview(request: dict, stop_time_s: float, *, points: int = 400) -> dict:
    """A requested current over its whole run, for a picture: {"t": [...], "i_a": [...]} whose points are joined by
    straight lines.

    ``request`` is a held curve, {"t", "i_a"} with every value held from its breakpoint to the next and the last one
    to ``stop_time_s`` (load_request, charge_request). A request of at most ``points`` breakpoints comes back as the
    curve itself, with a corner at every breakpoint. A longer one (a sine of four hours has tens of thousands of
    breakpoints) is cut into ``points`` equal parts of the run, and each part gives the value at its start, then its
    lowest and its highest value in the order they come, and the run ends with its last value: the band a periodic
    current fills stays the band it is, and nothing is drawn above or below it.

    ValueError for a request that is no held curve, or a run without a length."""
    try:
        t = np.asarray(request["t"], dtype=float)
        i = np.asarray(request["i_a"], dtype=float)
        stop = float(stop_time_s)
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"the request must be {{'t': [...], 'i_a': [...]}} with numbers, and the run must have a length: {e}")
    if t.ndim != 1 or len(t) == 0 or len(t) != len(i) or not np.all(np.isfinite(t)) or not np.all(np.isfinite(i)) \
            or np.any(np.diff(t) < 0):
        raise ValueError("the request must have as many times as currents, at least one, in the order of time")
    if not np.isfinite(stop) or stop <= 0 or int(points) < 1:
        raise ValueError("the run must have a length above 0 s, and the picture at least one part")
    keep = t < stop
    keep[0] = True                                  # the first value also stands before its breakpoint
    t, i = t[keep], i[keep]
    t[0] = 0.0
    if len(t) <= int(points):
        ts, values = [0.0], [float(i[0])]
        for tk, ik in zip(t[1:], i[1:]):
            ts += [float(tk), float(tk)]
            values += [values[-1], float(ik)]
        ts.append(stop)
        values.append(values[-1])
        return {"t": [round(x, 9) for x in ts], "i_a": values}
    edges = np.linspace(0.0, stop, int(points) + 1)
    first = np.clip(np.searchsorted(t, edges[:-1], side="right") - 1, 0, len(t) - 1)       # the value in force at the start
    last = np.maximum(first, np.searchsorted(t, edges[1:], side="left") - 1)              # and just before the end of a part
    ts, values = [], []
    for a, b, j0, j1 in zip(edges[:-1], edges[1:], first, last):
        part = i[j0:j1 + 1]
        ts.append(float(a))
        values.append(float(part[0]))
        lo, hi = int(np.argmin(part)), int(np.argmax(part))
        if part[lo] != part[hi]:
            width = float(b - a)
            for step, j in zip((1, 2), sorted((lo, hi))):
                ts.append(float(a) + step * width / 3.0)
                values.append(float(part[j]))
    ts.append(stop)
    values.append(float(i[-1]))
    return {"t": [round(x, 9) for x in ts], "i_a": values}


def load_commands(changes, *, stop_time_s: float, ts_s: float) -> dict:
    """The command schedule of a closed-loop scenario, ``{"t": [...], "values": {<command>: [...]}}`` (what reaches the
    pack from outside, held from each breakpoint to the next; every time a whole number of ticks), from a list of
    changes ``[{"t_s": seconds, "command": name, "value": 0 or 1}]``: from its time on, the command has that value.

    The schedule starts at 0 and names only the commands that a change names; before its first change such a command
    has its default (LOAD_COMMANDS), and a command no change names keeps its default for the whole run. No change at
    all gives {}: a scenario without a schedule.

    ValueError for changes that give no schedule: no list of changes, an unknown command, a value other than 0 or 1,
    a time that is not finite, is negative or lies at or after the end of the run, and two changes of one command in
    the same tick."""
    if not isinstance(changes, (list, tuple)):
        raise ValueError("the changes of the commands must be a list")
    ts_s, stop_time_s = float(ts_s), float(stop_time_s)
    if not ts_s > 0:
        raise ValueError("ts_s must be positive")
    n_end = _nearest(stop_time_s / ts_s)
    by_command: dict[str, dict[int, float]] = {}
    for number, change in enumerate(changes, start=1):
        if not isinstance(change, dict):
            raise ValueError(f"change {number} must name a time, a command and a value")
        name, t_s, value = change.get("command"), change.get("t_s"), change.get("value")
        if name not in LOAD_COMMANDS:
            raise ValueError(f"change {number} names {name!r}, which is no command a load scenario can schedule "
                             f"(the commands are {', '.join(LOAD_COMMANDS)})")
        if isinstance(t_s, bool) or not isinstance(t_s, (int, float)) or not np.isfinite(t_s) or t_s < 0:
            raise ValueError(f"change {number} ({name}): the time must be a finite number that is not negative, not {t_s!r}")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) not in (0.0, 1.0):
            raise ValueError(f"change {number} ({name}): the value must be 0 or 1, not {value!r}")
        tick = _nearest(float(t_s) / ts_s)
        if tick >= n_end:
            raise ValueError(f"change {number} ({name}) comes at {tick * ts_s:g} s, when the run of {n_end * ts_s:g} s is over")
        ticks = by_command.setdefault(str(name), {})
        if tick in ticks:
            raise ValueError(f"{name} is changed twice at {tick * ts_s:g} s")
        ticks[tick] = float(value)
    if not by_command:
        return {}
    breakpoints = sorted({0} | {tick for ticks in by_command.values() for tick in ticks})
    values = {}
    for name in LOAD_COMMANDS:                      # the order of the command entry, whatever the order of the changes
        if name not in by_command:
            continue
        now, series = LOAD_COMMANDS[name], []
        for tick in breakpoints:
            now = by_command[name].get(tick, now)
            series.append(now)
        values[name] = series
    return {"t": [round(tick * ts_s, 9) for tick in breakpoints], "values": values}


def _finite(name: str, value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
        raise ValueError(f"{name} must be a finite number, not {value!r}")
    return float(value)


def charger_settings(group_voltage_v: float, cutoff_a: Optional[float] = None) -> dict:
    """The charger of a closed-loop scenario (``stimulus.charger``, job/1): ``{"group_voltage_v": V}`` and, when a
    cut-off current is given, ``"cutoff_a": A``. The positive part of the requested current is then the current setting
    of a charger that holds ``group_voltage_v`` times the number of series groups at the pack terminals: constant
    current while the pack is below that voltage, constant voltage after (CC-CV). With a cut-off current the charger
    stops once its current in the voltage-limited phase is at or below it, until the request has been 0 and rises again.

    ValueError for a voltage that is not above 0 or is above CHARGER_GROUP_VOLTAGE_MAX_V (it is the voltage of one
    series group, not of the pack), and for a cut-off current below 0."""
    volts = _finite("group_voltage_v", group_voltage_v)
    if not 0.0 < volts <= CHARGER_GROUP_VOLTAGE_MAX_V:
        raise ValueError(f"group_voltage_v must be above 0 and at most {CHARGER_GROUP_VOLTAGE_MAX_V:g} V, not {volts:g}: it is "
                         f"the voltage of one series group, and the charger holds that times the number of groups in "
                         f"series at the pack terminals")
    out = {"group_voltage_v": volts}
    if cutoff_a is not None:
        cutoff = _finite("cutoff_a", cutoff_a)
        if cutoff < 0.0:
            raise ValueError(f"cutoff_a must not be negative, not {cutoff:g}")
        out["cutoff_a"] = cutoff
    return out


def charge_request(*, current_a: float, stop_time_s: float, ts_s: float, start_s: float = 0.0,
                   end_s: Optional[float] = None) -> dict:
    """The requested pack current of a charge, {"t": [...], "i_a": [...]} (+ charge, held from each breakpoint to the
    next, every time a whole number of ticks): 0 until ``start_s``, the current setting ``current_a`` of the charger
    from there, and 0 again from ``end_s`` when one is given (the charger is taken off before the run ends).

    ValueError for settings that give no charge: a number that is not finite, a current that is not above 0, a run
    shorter than a tick, a start at or after the end of the run, an end that is not after the start."""
    current_a, stop_time_s, ts_s, start_s = (_finite("current_a", current_a), _finite("stop_time_s", stop_time_s),
                                             _finite("ts_s", ts_s), _finite("start_s", start_s))
    if not current_a > 0.0:
        raise ValueError(f"current_a is the current setting of the charger and must be above 0, not {current_a:g}")
    if ts_s <= 0:
        raise ValueError("ts_s must be positive")
    if start_s < 0:
        raise ValueError("start_s must not be negative")
    n_end = _nearest(stop_time_s / ts_s)
    if n_end < 1:
        raise ValueError(f"the run must last at least one tick ({ts_s:g} s)")
    k0 = _nearest(start_s / ts_s)
    if k0 >= n_end:
        raise ValueError(f"the charge starts at {k0 * ts_s:g} s, when the run of {n_end * ts_s:g} s is over")
    level = round(current_a, 6) + 0.0               # one microampere, as load_request
    ticks, values = ([0], [level]) if k0 == 0 else ([0, k0], [0.0, level])
    if end_s is not None:
        k1 = _nearest(_finite("end_s", end_s) / ts_s)
        if k1 <= k0:
            raise ValueError(f"the charge ends at {k1 * ts_s:g} s, which is not after its start at {k0 * ts_s:g} s")
        if k1 < n_end:                              # an end at or after the end of the run changes nothing
            ticks.append(k1)
            values.append(0.0)
    return {"t": [round(k * ts_s, 9) for k in ticks], "i_a": values}


def regeneration_ratio(request: dict) -> Optional[float]:
    """The largest charge current of a request ({"t", "i_a"}, + charge) over its largest discharge current: what a load
    that regenerates gives back, relative to what it draws. None when the request never charges, infinity when it
    charges and never discharges. A drive returns at most the current it draws, so a ratio above 1 is more than a load
    alone gives back."""
    values = [float(v) for v in (request.get("i_a") or [])]
    charge = max((v for v in values if v > 0.0), default=0.0)
    if charge <= 0.0:
        return None
    discharge = max((-v for v in values if v < 0.0), default=0.0)
    return float("inf") if discharge <= 0.0 else charge / discharge


def load_scenario(scenario_id: str, *, verifies: list[str], expect: str, request: dict, stop_time_s: float, shape: str,
                  title: str = "", notes: str = "", commands: Optional[dict] = None, charger: Optional[dict] = None,
                  regeneration_within_load: bool = False) -> ScenarioSpec:
    """A closed-loop (Tier B) scenario whose stimulus is a requested current (load_request), with a command schedule
    (load_commands) when one is given. The pack is the one of the run: the scenario states none. ValueError for an id
    or a requirement id of another form, an expectation a load scenario cannot state, or a request without
    breakpoints.

    The discharge part of the request is a current source: the load draws that current whatever the pack voltage is.
    The charge part is a current source too, unless ``charger`` (charger_settings) says that a charger with a voltage
    setting gives it; a scenario that only charges is made with charge_scenario.

    ``regeneration_within_load`` True (addition of 2026-11-24; not the default, so every scenario that was made before
    is made as before) states that the charge part of the request is what the load itself gives back, and refuses a
    request whose largest charge current is above its largest discharge current (regeneration_ratio above 1): a load
    that regenerates returns at most the current it draws. With ``charger`` the charge part is the current of the
    charger and the rule does not apply."""
    if not _SCENARIO_ID.match(str(scenario_id)):
        raise ValueError(f"the scenario id '{scenario_id}' must be SCN- followed by capital letters, digits and hyphens")
    verifies = [str(v) for v in verifies]
    if not verifies or not all(_REQUIREMENT_ID.match(v) for v in verifies):
        raise ValueError("a scenario verifies at least one requirement (REQ-...)")
    if expect not in LOAD_EXPECT:
        raise ValueError(f"expect must be one of {', '.join(LOAD_EXPECT)}, not '{expect}'")
    t, i_a = list(request.get("t") or []), list(request.get("i_a") or [])
    if not t or len(t) != len(i_a):
        raise ValueError("the request needs as many times as currents, and at least one")
    if not float(stop_time_s) > 0:
        raise ValueError("stop_time_s must be positive")
    if regeneration_within_load and charger is None:
        ratio = regeneration_ratio({"i_a": i_a})
        if ratio is not None and ratio > 1.0 + 1e-9:
            charge, discharge = max(float(v) for v in i_a), max(0.0, -min(float(v) for v in i_a))
            if discharge <= 0.0:
                raise ValueError(f"the request charges with up to {charge:g} A and never discharges: that is a charge, not a "
                                 f"load that regenerates. Make it a charge scenario with a charger (charge_scenario)")
            raise ValueError(f"the request charges with up to {charge:g} A, more than the {discharge:g} A it draws: a load "
                             f"that regenerates returns at most the current it draws. Lower the charge current to "
                             f"{discharge:g} A or less, or give the charge a charger")
    stimulus = {"mode": "plant", "stop_time_s": float(stop_time_s), "request": {"t": t, "i_a": i_a}}
    if commands:                                    # no schedule: the scenario keeps the form it had
        stimulus["commands"] = _commands_of(commands)
    if charger is not None:                         # no charger: the scenario keeps the form it had
        stimulus["charger"] = _charger_of(charger)
    return ScenarioSpec(id=str(scenario_id), tier="B", verifies=verifies, expect=expect,
                        generator={"family": LOAD_FAMILY, "variant": str(shape), "seed": 0}, title=str(title), notes=str(notes),
                        stimulus=stimulus)


def _commands_of(commands) -> dict:
    """A command schedule (load_commands) in the form a scenario holds; ValueError when it is none."""
    if not isinstance(commands, dict) or not commands.get("t") or not isinstance(commands.get("values"), dict):
        raise ValueError("the command schedule needs a list 't' and a map 'values' (load_commands)")
    return {"t": [float(x) for x in commands["t"]],
            "values": {str(k): [float(x) for x in v] for k, v in commands["values"].items()}}


def _charger_of(charger) -> dict:
    """The settings of a charger (charger_settings) in the form a scenario holds, checked again; ValueError when the
    value is no such map."""
    if not isinstance(charger, dict) or set(charger) - {"group_voltage_v", "cutoff_a"} or "group_voltage_v" not in charger:
        raise ValueError("the charger needs group_voltage_v and may name cutoff_a (charger_settings)")
    return charger_settings(charger["group_voltage_v"], charger.get("cutoff_a"))


def charge_scenario(scenario_id: str, *, verifies: list[str], expect: str, current_a: float, stop_time_s: float,
                    ts_s: float, group_voltage_v: float, cutoff_a: Optional[float] = None, start_s: float = 0.0,
                    end_s: Optional[float] = None, title: str = "", notes: str = "",
                    commands: Optional[dict] = None) -> ScenarioSpec:
    """A closed-loop (Tier B) scenario that charges the pack with a charger (addition of 2026-11-24): the request is
    charge_request (the current setting ``current_a`` from ``start_s``, until ``end_s`` when one is given) and
    ``stimulus.charger`` is charger_settings (``group_voltage_v`` per series group, ``cutoff_a`` when given), so the
    engine gives constant current while the pack is below the voltage of the charger and constant voltage after. The
    pack is the one of the run.

    The charger of the pack model and the command ``charger_present`` are two things: the first limits the current,
    the second is what the firmware is told. A scenario whose firmware must know of the charger gives the command in
    ``commands`` (load_commands), and the run declares how the pack answers it (``pack.responses``).

    ValueError as load_scenario, charge_request and charger_settings raise it."""
    if not _SCENARIO_ID.match(str(scenario_id)):
        raise ValueError(f"the scenario id '{scenario_id}' must be SCN- followed by capital letters, digits and hyphens")
    verifies = [str(v) for v in verifies]
    if not verifies or not all(_REQUIREMENT_ID.match(v) for v in verifies):
        raise ValueError("a scenario verifies at least one requirement (REQ-...)")
    if expect not in LOAD_EXPECT:
        raise ValueError(f"expect must be one of {', '.join(LOAD_EXPECT)}, not '{expect}'")
    request = charge_request(current_a=current_a, stop_time_s=stop_time_s, ts_s=ts_s, start_s=start_s, end_s=end_s)
    stimulus = {"mode": "plant", "stop_time_s": float(stop_time_s), "request": request}
    if commands:
        stimulus["commands"] = _commands_of(commands)
    stimulus["charger"] = charger_settings(group_voltage_v, cutoff_a)
    return ScenarioSpec(id=str(scenario_id), tier="B", verifies=verifies, expect=expect,
                        generator={"family": CHARGE_FAMILY, "variant": CHARGE_VARIANT, "seed": 0}, title=str(title),
                        notes=str(notes), stimulus=stimulus)


# ------------------------------------------------------------------ the source of a run that is changed while it goes on
SOURCE_KINDS = ("load", "charger", "none")
SOURCE_COMMAND = "charger_present"  # the command a change of the source sets: 1 while a charger that says so is connected
CHARGER_WINDOW_KEYS = ("from_s", "until_s")     # a charger that is there for a part of the run (job/1)


def charger_windows(charger) -> list:
    """The chargers a closed-loop scenario declares (``stimulus.charger``, job/1), in the order of time:
    ``[(from_s, until_s, settings)]`` with ``until_s`` None for a charger that stays to the end of the run and
    ``settings`` as charger_settings gives them. The declaration is one object (a charger for the whole run, or with
    ``from_s`` / ``until_s`` for a part of it) or a list of such objects; [] for a scenario without one.

    ValueError (its text starts with ``charger``) for a declaration that is neither, a key it does not know, a time that
    is not a finite number >= 0, an end that is not after its start, and chargers that are not in the order of time or
    overlap."""
    if charger is None:
        return []
    in_list = isinstance(charger, (list, tuple))
    entries = list(charger) if in_list else [charger]
    if not entries:
        raise ValueError("charger is an empty list: a scenario without a charger has no such key")
    out: list = []
    for k, entry in enumerate(entries):
        name = f"charger[{k}]" if in_list else "charger"
        known = ("group_voltage_v", "cutoff_a") + CHARGER_WINDOW_KEYS
        if not isinstance(entry, dict) or [key for key in entry if key not in known] or entry.get("group_voltage_v") is None:
            raise ValueError(f"{name} needs group_voltage_v and may name cutoff_a, from_s and until_s")
        try:
            start = 0.0 if entry.get("from_s") is None else _finite("from_s", entry["from_s"])
            end = None if entry.get("until_s") is None else _finite("until_s", entry["until_s"])
            settings = charger_settings(entry["group_voltage_v"], entry.get("cutoff_a"))
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from None
        if start < 0.0:
            raise ValueError(f"{name}.from_s must not be negative, not {start:g}")
        if end is not None and not end > start:
            raise ValueError(f"{name} ends at {end:g} s, which is not after its start at {start:g} s")
        if out and (out[-1][1] is None or start < out[-1][1] - 1e-9):
            raise ValueError(f"{name} starts at {start:g} s, before the charger in front of it has ended: the chargers of a "
                             f"run come one after the other, and only the last one may go on to the end")
        out.append((start, end, settings))
    return out


def _charger_form(windows: list):
    """The windows of charger_windows in the form a scenario holds: nothing (None) for no charger, the one object
    without a time for a charger of the whole run, else a list of objects with ``from_s`` (and ``until_s``)."""
    if not windows:
        return None
    if len(windows) == 1 and windows[0][0] == 0.0 and windows[0][1] is None:
        return dict(windows[0][2])
    return [{**settings, "from_s": float(start), **({} if end is None else {"until_s": float(end)})}
            for start, end, settings in windows]


def source_change(raw) -> dict:
    """A change of the source of a closed-loop run while it goes on, checked and in one form:

        {"kind": "load", "current_a": A}             a load draws A (above 0), as a current source
        {"kind": "charger", "current_a": A, "group_voltage_v": V, "cutoff_a": A, "tell_firmware": true}
                                                     a CC-CV charger (charger_settings; cutoff_a is optional) with the
                                                     current setting A (above 0). tell_firmware (false without it): the
                                                     command ``charger_present`` is 1 while this charger is connected
        {"kind": "none"}                             nothing is connected: no current is asked

    ValueError with a sentence for anything else."""
    if not isinstance(raw, dict) or raw.get("kind") not in SOURCE_KINDS:
        raise ValueError(f"a source is a map with a kind ({', '.join(SOURCE_KINDS)})")
    kind = raw["kind"]
    allowed = {"load": ("kind", "current_a"), "none": ("kind",),
               "charger": ("kind", "current_a", "group_voltage_v", "cutoff_a", "tell_firmware")}[kind]
    unknown = sorted(str(k) for k in raw if k not in allowed)
    if unknown:
        raise ValueError(f"a source of the kind {kind} does not take {', '.join(unknown)} (it takes {', '.join(allowed)})")
    if kind == "none":
        return {"kind": "none"}
    current = _finite("current_a", raw.get("current_a"))
    if not current > 0.0:
        raise ValueError(f"current_a must be above 0, not {current:g}: it is the current the load draws, or the current "
                         f"setting of the charger")
    current = round(current, 6) + 0.0               # one microampere, as load_request
    if kind == "load":
        return {"kind": "load", "current_a": current}
    tell = raw.get("tell_firmware", False)
    if not isinstance(tell, bool):
        raise ValueError(f"tell_firmware must be true or false, not {tell!r}")
    return {"kind": "charger", "current_a": current, **charger_settings(raw.get("group_voltage_v"), raw.get("cutoff_a")),
            "tell_firmware": tell}


def source_request_a(source: dict) -> float:
    """The requested pack current of a source (source_change), A, + charge."""
    return {"load": -1.0, "charger": 1.0, "none": 0.0}[source["kind"]] * float(source.get("current_a", 0.0)) + 0.0


def source_command(source: dict) -> float:
    """The value of the command ``charger_present`` from a change of the source on: 1 for a charger that tells the
    firmware, 0 for every other source (a load or nothing: no charger is connected)."""
    return 1.0 if source["kind"] == "charger" and source.get("tell_firmware") else 0.0


def source_breakpoint_s(tick: int, ts_s: float) -> float:
    """The time a change that holds from ``tick`` on is written with in a scenario: half a tick before that tick.

    An engine holds a profile from the first tick whose time is at or after a breakpoint, and the time of a tick on the
    grid of a run is its number times the tick period only up to the last bits (the grid is built from both ends of the
    run, so the same tick has another last bit in a run of another length). A breakpoint written as the time of the
    tick therefore falls on that tick in one run and on the next one in another. Half a tick before, it falls on that
    tick on every grid."""
    return round((int(tick) - 0.5) * float(ts_s), 9)


def _set_command(commands: Optional[dict], name: str, t_s: float, value: float) -> Optional[dict]:
    """A command schedule ({"t", "values"}) in which ``name`` has ``value`` from ``t_s`` on and whatever the schedule
    planned for it later is gone. A command the schedule does not name is added only when the value differs from its
    default; None for a schedule that names nothing."""
    times = [float(x) for x in (commands or {}).get("t") or []]
    values = {str(n): [float(v) for v in series] for n, series in ((commands or {}).get("values") or {}).items()}
    if name not in values and value == LOAD_COMMANDS.get(name, 0.0):
        return commands if values else None
    points = {n: list(zip(times, series)) for n, series in values.items()}
    kept = [(tk, v) for tk, v in points.get(name, []) if tk < t_s - 1e-9] or [(0.0, LOAD_COMMANDS.get(name, 0.0))]
    points[name] = kept + [(float(t_s), float(value))]
    merged = sorted({tk for series in points.values() for tk, _ in series})

    def held(series, at):
        before = [v for tk, v in series if tk <= at + 1e-9]
        return before[-1] if before else series[0][1]

    order = [n for n in LOAD_COMMANDS if n in points] + [n for n in points if n not in LOAD_COMMANDS]
    return {"t": merged, "values": {n: [held(points[n], tk) for tk in merged] for n in order}}


def source_words(source: dict) -> str:
    """A source (source_change) in a few words, for the notes of a scenario and a list of changes."""
    if source["kind"] == "none":
        return "nothing connected"
    if source["kind"] == "load":
        return f"a load of {source['current_a']:g} A"
    return (f"a charger of {source['current_a']:g} A at {source['group_voltage_v']:g} V per group"
            + (f" that stops below {source['cutoff_a']:g} A" if source.get("cutoff_a") is not None else "")
            + (", charger_present 1" if source.get("tell_firmware") else ""))


# ------------------------------------------------------------------ fault switches of a run that goes on
#: the switches a person has under the picture of a run (decision of the lead of 2026-11-24: on or off, no value to
#: type): the name the status board has for it, and the command it forces while it is on with the value it forces.
#: The switch NaN (the measurement is not valid; its key is no_data, the name it had until the lead asked for the
#: concrete one on 2026-11-24) forces no command: every DUT input is NaN while it is on
SWITCHES = {"no_data": ("NaN", None, None), "host_lost": ("HOST LOST", "heartbeat", 0.0),
            "button": ("BUTTON", "button", 1.0), "shutdown_request": ("SHUTDOWN REQ", "shutdown_request", 1.0)}
NO_DATA_SIGNALS = ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")
#: The switch COM BUS LOST (the host MCU does not reach its IC over their bus; asked for by the lead on 2026-11-24). It
#: is not among SWITCHES, because it puts nothing on an input of the firmware: while it is on every bus transfer of the
#: firmware fails, and the IC itself goes on measuring and protecting (dut/interface/bms_dut_v2_bus.h). Only a DUT
#: with such a bus has it. A scenario keeps the times as ``stimulus.bus_lost`` (bus_lost_windows)
BUS_SWITCH = "bus_lost"
BUS_SWITCH_LABEL = "COM BUS LOST"
BUS_LOST_KEYS = ("from_s", "until_s")


def _strip_switches() -> dict:
    out = {}
    for name, (label, _command, _value) in SWITCHES.items():
        out[name] = label
        if name == "no_data":                       # the two faults of an IC stand side by side
            out[BUS_SWITCH] = BUS_SWITCH_LABEL
    return out


#: every switch of the strip under the picture of a run, in the order of the strip: its name and its label
STRIP_SWITCHES = _strip_switches()


def bus_lost_windows(declared) -> list:
    """The times in which the bus between the host MCU and its IC is lost, as (from_s, until_s or None) pairs in the
    order they are written. ``declared`` is ``stimulus.bus_lost`` of a scenario or a job: a list of ``{"from_s":
    seconds, "until_s": seconds}`` objects, ``until_s`` left out for a time that lasts to the end of the run; [] for
    None. A time holds from the first tick at or after from_s to the last tick before until_s. The times may be in any
    order and may overlap: the bus is lost in a tick that lies in one of them. ValueError that starts with "bus_lost"
    for anything else."""
    if declared is None:
        return []
    if not isinstance(declared, (list, tuple)):
        raise ValueError("bus_lost must be a list of {from_s, until_s} objects")
    out = []
    for i, window in enumerate(declared):
        if not isinstance(window, dict) or "from_s" not in window:
            raise ValueError(f"bus_lost[{i}] must be an object with from_s (and until_s, unless it lasts to the end of "
                             f"the run)")
        unknown = sorted(str(k) for k in window if k not in BUS_LOST_KEYS)
        if unknown:
            raise ValueError(f"bus_lost[{i}] does not take {', '.join(unknown)} (it takes from_s and until_s)")
        a = _finite(f"bus_lost[{i}].from_s", window["from_s"])
        b = None if window.get("until_s") is None else _finite(f"bus_lost[{i}].until_s", window["until_s"])
        if a < 0.0 or (b is not None and b <= a):
            raise ValueError(f"bus_lost[{i}] needs from_s at or above 0 and until_s above from_s")
        out.append((a, b))
    return out


def bus_lost_form(windows) -> list:
    """(from_s, until_s or None) pairs in the form of ``stimulus.bus_lost``."""
    return [{"from_s": a} if b is None else {"from_s": a, "until_s": b} for a, b in windows]


def switch_change(raw) -> dict:
    """A fault switch of a run that goes on, checked and in one form: ``{"name": <one of STRIP_SWITCHES>, "on": true |
    false}``. ValueError with a sentence for anything else."""
    if not isinstance(raw, dict) or raw.get("name") not in STRIP_SWITCHES:
        raise ValueError(f"a switch is a map with a name ({', '.join(STRIP_SWITCHES)}) and on (true or false)")
    unknown = sorted(str(k) for k in raw if k not in ("name", "on"))
    if unknown:
        raise ValueError(f"a switch does not take {', '.join(unknown)} (it takes name and on)")
    if not isinstance(raw.get("on"), bool):
        raise ValueError(f"on must be true or false, not {raw.get('on')!r}")
    return {"name": raw["name"], "on": raw["on"]}


def switch_words(switch: dict) -> str:
    """A switch (switch_change) in a few words: "NaN on"."""
    return f"{STRIP_SWITCHES[switch['name']]} {'on' if switch['on'] else 'off'}"


def _held(points: list, at: float):
    """The value a schedule of (time, value) points has at the time ``at``: that of its last point at or before it,
    and of its first point before that."""
    before = [v for tk, v in points if tk <= at + 1e-9]
    return before[-1] if before else points[0][1]


def _with_command_points(commands: Optional[dict], name: str, points: list) -> dict:
    """A command schedule ({"t", "values"}) in which ``name`` has the (time, value) ``points`` and every other command
    what it had."""
    times = [float(x) for x in (commands or {}).get("t") or []]
    series = {str(n): list(zip(times, [float(v) for v in vs])) for n, vs in ((commands or {}).get("values") or {}).items()}
    series[name] = [(float(tk), float(v)) for tk, v in points]
    merged = sorted({tk for one in series.values() for tk, _ in one})
    order = [n for n in LOAD_COMMANDS if n in series] + [n for n in series if n not in LOAD_COMMANDS]
    return {"t": merged, "values": {n: [_held(series[n], tk) for tk in merged] for n in order}}


def _forced_command(commands: Optional[dict], name: str, value: float, windows: list) -> dict:
    """A command schedule in which ``name`` is ``value`` in every one of ``windows`` ((from, until) in seconds, until
    None: to the end) and, outside them, what the schedule says: at the end of a window the command has the value the
    schedule has there, and a breakpoint of the schedule inside a window does not show."""
    times = [float(x) for x in (commands or {}).get("t") or []]
    own = ((commands or {}).get("values") or {}).get(name)
    base = list(zip(times, [float(v) for v in own])) if own else [(0.0, LOAD_COMMANDS.get(name, 0.0))]

    def inside(tk: float) -> bool:
        return any(a - 1e-9 <= tk and (b is None or tk < b - 1e-9) for a, b in windows)

    points = [(tk, v) for tk, v in base if not inside(tk)]
    for a, b in windows:
        points.append((a, float(value)))
        if b is not None:
            points.append((b, _held(base, b)))
    return _with_command_points(commands, name, sorted(points))


def board_points(declared) -> list:
    """The board current of a scenario (``pack.board_current_a``: nothing, one number, or a schedule {"t", "i_a"}) as
    (time, amperes) points: [(0.0, 0.0)] for a scenario without one."""
    if declared is None:
        return [(0.0, 0.0)]
    if isinstance(declared, dict):
        return [(float(tk), float(v)) for tk, v in zip(declared.get("t") or [], declared.get("i_a") or [])] or [(0.0, 0.0)]
    return [(0.0, _finite("board_current_a", declared))]


def with_changes(spec: ScenarioSpec, changes, ts_s: float) -> ScenarioSpec:
    """The scenario of a closed-loop run that was changed by hand while it went on. ``changes`` is the list of the
    changes in the order they were applied (the engine applies a change at the end of a piece,
    bms_core/pyengine/loop.py), each with ``tick``, the first tick from which it held, and one of

    ``source`` (source_change): what asks the pack for current. From that tick on
        * the requested current is the one of the new source (a constant: the current a load draws, the current
          setting of a charger, nothing), and what the scenario had planned for later is gone;
        * a charger that was there ends, and a new charger begins when the source is one (``stimulus.charger`` then
          holds the chargers of the run with their times, charger_windows);
        * the command ``charger_present`` is 1 for a charger that tells the firmware and 0 for every other source;

    ``switch`` (switch_change): a fault switch goes on or off. While it is on
        * HOST LOST, BUTTON and SHUTDOWN REQ force their command (``heartbeat`` 0, ``button`` 1, ``shutdown_request``
          1) whatever the scenario's own schedule says for it; switched off, that schedule holds again;
        * NaN makes every DUT input NaN: one ``dropout_nan`` fault per input for each time the switch was on,
          after the scenario's own faults, so that it has the last word (the Python engine composes the faults of an
          input in the order of the list);
        * COM BUS LOST takes the bus between the host MCU and its IC away: one time in ``stimulus.bus_lost`` for
          each time the switch was on, next to the times the scenario itself has (bus_lost_windows);

    ``board_current_a`` (A, at or above 0): what the board of the pack draws from the cells from that tick on
        (``pack.board_current_a`` then holds the schedule of the run).

    Every breakpoint of a change lies half a tick before its tick (source_breakpoint_s), so that it falls on that tick
    in a run of any length; a fault is given in ticks, which is exact. The result is the scenario whose run in one
    piece gives the logs of the run that was changed by hand; its title and its notes say that it was. The scenario
    itself for no change.

    ValueError for a scenario without a requested current when its source is changed (the synthetic mode), a change
    that is neither, a switch that goes on when it is on or off when it is off, and changes that are not in the order
    of their ticks."""
    out = ScenarioSpec.from_dict(spec.to_dict())
    stim = dict(out.stimulus or {})
    ts_s = _finite("ts_s", ts_s)
    if ts_s <= 0:
        raise ValueError("ts_s must be positive")
    if not changes:
        return out
    plant = str(stim.get("mode", "plant")) == "plant" and isinstance(stim.get("request"), dict)
    points = (list(zip([float(x) for x in stim["request"].get("t") or []], [float(x) for x in stim["request"].get("i_a") or []]))
              if plant else [])
    windows = charger_windows(stim.get("charger"))
    commands = stim.get("commands") or None
    board, boards = board_points((out.pack or {}).get("board_current_a")), 0
    on_since: dict = {}                             # switch -> the tick it went on at
    switched: dict = {name: [] for name in STRIP_SWITCHES}   # switch -> [(on tick, off tick or None)]
    said, last, sources = [], 0, 0
    for change in changes:
        tick = change.get("tick") if isinstance(change, dict) else None
        if isinstance(tick, bool) or not isinstance(tick, int) or tick <= last:
            raise ValueError(f"a change names the tick from which it holds, a whole number above that of the change "
                             f"before it (above 0 for the first), not {tick!r}")
        last, at = tick, source_breakpoint_s(tick, ts_s)
        when = f"{round(tick * ts_s, 9):.10g} s"
        if change.get("board_current_a") is not None and change.get("source") is None and change.get("switch") is None:
            amps = _finite("board_current_a", change["board_current_a"])
            if amps < 0.0:
                raise ValueError(f"board_current_a must not be negative, not {amps:g}")
            board = ([(tk, v) for tk, v in board if tk < at - 1e-9] or [(0.0, board[0][1])]) + [(at, amps)]
            boards += 1
            said.append(f"{when}: the board draws {amps * 1000.0:g} mA")
            continue
        if change.get("switch") is not None and change.get("source") is None:
            switch = switch_change(change["switch"])
            name = switch["name"]
            if switch["on"] == (name in on_since):
                raise ValueError(f"{STRIP_SWITCHES[name]} is {'on already' if switch['on'] else 'not on'} at tick {tick}")
            if switch["on"]:
                on_since[name] = tick
            else:
                switched[name].append((on_since.pop(name), tick))
            said.append(f"{when}: {switch_words(switch)}")
            continue
        if not plant or not points:
            raise ValueError("the source of a run can be changed only where the scenario asks the pack for a current "
                             "(stimulus.request in the mode plant)")
        source = source_change(change.get("source"))
        sources += 1
        kept = [(tk, v) for tk, v in points if tk < at - 1e-9] or [(0.0, points[0][1])]    # the first value holds before
        points = kept + [(at, source_request_a(source))]
        windows = [(a, at if b is None or b > at else b, s) for a, b, s in windows if a < at - 1e-9]
        if source["kind"] == "charger":
            windows.append((at, None, {k: source[k] for k in ("group_voltage_v", "cutoff_a") if k in source}))
        commands = _set_command(commands, SOURCE_COMMAND, at, source_command(source))
        said.append(f"{when}: {source_words(source)}")
    for name, tick in on_since.items():             # still on when the run ended
        switched[name].append((tick, None))
    if sources:
        stim["request"] = {"t": [tk for tk, _ in points], "i_a": [v for _, v in points]}
        declared = _charger_form(windows)
        if declared is None:
            stim.pop("charger", None)
        else:
            stim["charger"] = declared
    for name, (_, command, value) in SWITCHES.items():
        if command is not None and switched[name]:
            commands = _forced_command(commands, command, value, [
                (source_breakpoint_s(a, ts_s), None if b is None else source_breakpoint_s(b, ts_s)) for a, b in sorted(switched[name])])
    if commands:
        stim["commands"] = commands
    else:
        stim.pop("commands", None)
    if switched["no_data"]:
        end = int(round(_finite("stop_time_s", stim.get("stop_time_s")) / ts_s)) + 1     # the tick after the last one
        for a, b in sorted(switched["no_data"]):
            out.faults += [Fault("dropout_nan", signal, int(a), int(end if b is None else b)) for signal in NO_DATA_SIGNALS]
    if switched[BUS_SWITCH]:                        # next to the times of the scenario: lost in a tick of any of them
        stim["bus_lost"] = bus_lost_form(bus_lost_windows(stim.get("bus_lost")) + [
            (source_breakpoint_s(a, ts_s), None if b is None else source_breakpoint_s(b, ts_s))
            for a, b in sorted(switched[BUS_SWITCH])])
    if boards:
        out.pack = {**(out.pack or {}), "board_current_a": {"t": [tk for tk, _ in board], "i_a": [v for _, v in board]}}
    out.stimulus = stim
    switches = len(said) - sources - boards
    parts = [words for used, words in ((sources, "source changed"), (switches, "faults switched"),
                                       (boards, "board current changed")) if used]
    note = (parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]) + " by hand"
    if not out.title.endswith(note):
        out.title = f"{out.title}, {note}" if out.title else note
    out.notes = ((out.notes.rstrip() + " ") if out.notes.strip() else "") + \
        ("The source was changed by hand while the run went on: " if not switches and not boards else
         "The run was changed by hand while it went on: ") + "; ".join(said) + "."
    return out


def with_source_changes(spec: ScenarioSpec, changes, ts_s: float) -> ScenarioSpec:
    """with_changes, under the name it had while a change was a change of the source only."""
    return with_changes(spec, changes, ts_s)


def stopped_at(spec: ScenarioSpec, stop_time_s: float) -> ScenarioSpec:
    """The scenario of a closed-loop run that was ended on request at ``stop_time_s``: the same scenario with that stop
    time, and of every profile of its stimulus (the request, the temperature, the commands, the synthetic inputs) only
    the breakpoints up to it; of chargers that come and go (charger_windows) only the ones that begin up to it, without
    an end that lies after it. It is the scenario whose run in one piece gives the logs of the ended run."""
    stop = float(stop_time_s)
    out = ScenarioSpec.from_dict(spec.to_dict())
    stim = dict(out.stimulus or {})
    stim["stop_time_s"] = stop
    if stim.get("bus_lost") is not None:
        try:                                        # of the times without the bus, those that begin up to the stop
            lost = bus_lost_form([(a, b if b is not None and b <= stop + 1e-9 else None)
                                  for a, b in bus_lost_windows(stim["bus_lost"]) if a <= stop + 1e-9])
        except ValueError:
            lost = stim["bus_lost"]                 # not readable: the writer of the job says why
        if lost:
            stim["bus_lost"] = lost
        else:
            stim.pop("bus_lost")
    declared = stim.get("charger")
    if isinstance(declared, (list, tuple)) or (isinstance(declared, dict) and set(CHARGER_WINDOW_KEYS) & set(declared)):
        try:                                        # a charger of the whole run (one object without a time) stays as it is
            kept = _charger_form([(a, b if b is not None and b <= stop + 1e-9 else None, s)
                                  for a, b, s in charger_windows(declared) if a <= stop + 1e-9])
        except ValueError:
            kept = declared                         # not readable: the writer of the job says why
        if kept is None:
            stim.pop("charger")
        else:
            stim["charger"] = kept

    def cut(profile):
        if not isinstance(profile, dict) or not isinstance(profile.get("t"), (list, tuple)):
            return profile
        keep = [k for k, tk in enumerate(profile["t"]) if float(tk) <= stop + 1e-9] or [0]
        new = {}
        for key, value in profile.items():
            if isinstance(value, (list, tuple)) and len(value) == len(profile["t"]):
                new[key] = [value[k] for k in keep]
            elif isinstance(value, dict):           # commands.values: one list per command
                new[key] = {n: ([v[k] for k in keep] if isinstance(v, (list, tuple)) and len(v) == len(profile["t"]) else v)
                            for n, v in value.items()}
            else:
                new[key] = value
        return new

    for name in ("request", "temperature", "commands", "synthetic"):
        if name in stim:
            stim[name] = cut(stim[name])
    out.stimulus = stim
    return out


def with_lead_in(spec: ScenarioSpec, ticks: int) -> ScenarioSpec:
    """A Tier A scenario with a lead-in of ``ticks`` ticks in front of it: every input at its nominal value (a healthy
    pack at rest, no current) and every command at its default, then the scenario as it is; its faults are moved by the
    same number of ticks, and ``generator.lead_in_ticks`` says how many. The scenario itself for 0 ticks.

    A pack that starts with its FETs off connects by itself some time after it was switched on. Until then no current
    can flow through it, so a stimulus that already drives a current or a fault during that time would give the DUT
    inputs no pack can have. The lead-in lets the pack connect first (bms_core.evidence.suite.evaluate_scenario,
    run conditions ``lead_in_s``)."""
    n = int(ticks)
    if n <= 0:
        return spec
    if spec.tier != "A":
        raise ValueError(f"{spec.id}: a lead-in is for a Tier A scenario (the closed loop keeps its inputs consistent by itself)")
    out = ScenarioSpec.from_dict(spec.to_dict())
    out.segments = [Segment(ticks=n, values={})] + out.segments
    for f in out.faults:
        f.t0_tick, f.t1_tick = int(f.t0_tick) + n, int(f.t1_tick) + n
    out.generator = {**out.generator, "lead_in_ticks": n}
    return out


# ------------------------------------------------------------------ symbolic resolution
def _ulp_step(x: float, direction: float) -> float:
    x32 = np.float32(x)
    return float(np.nextafter(x32, np.float32(direction)))


def resolve_value(v: Any, signal: str, req: Optional[dict]) -> float:
    """Resolve a literal or symbolic segment value to a float (float32-exact for symbols)."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower()
    if s == "nominal":
        return NOMINAL[signal]
    if s in ("nan", "inf", "-inf"):
        return float(s)
    if req is None:
        raise ValueError(f"symbolic value {v!r} needs a requirement")
    cond = req["condition"]
    thr = float(cond["threshold"]["value"])
    rec = req.get("recovery")
    rec_thr = float(rec["condition"]["threshold"]["value"]) if rec else None
    toward_trip = np.inf if cond["operator"] == ">=" else -np.inf   # direction that makes the trip condition "more true"
    if s == "thr":
        return float(np.float32(thr))
    if s == "thr+1ulp":          # one step further INTO the tripping side
        return _ulp_step(thr, toward_trip)
    if s == "thr-1ulp":          # one step on the NON-tripping side
        return _ulp_step(thr, -toward_trip)
    if s.startswith("thr") and ("+" in s or "-" in s) and "ulp" not in s:
        return float(np.float32(thr + float(s[3:])))
    if rec_thr is None:
        raise ValueError(f"{v!r}: requirement {req['id']} has no recovery")
    toward_rec = np.inf if rec["condition"]["operator"] == ">=" else -np.inf
    if s == "rec":
        return float(np.float32(rec_thr))
    if s == "rec+1ulp":          # one step further INTO the recovering side
        return _ulp_step(rec_thr, toward_rec)
    if s == "rec-1ulp":          # one step on the NON-recovering side
        return _ulp_step(rec_thr, -toward_rec)
    if s.startswith("rec") and ("+" in s or "-" in s):
        return float(np.float32(rec_thr + float(s[3:])))
    raise ValueError(f"unknown symbolic value {v!r}")


def realise_tier_a(spec: ScenarioSpec, req_by_id: dict[str, dict]) -> np.ndarray:
    """Build the (N, 4) float64 tick array for a Tier A scenario, faults applied."""
    primary = req_by_id.get(spec.verifies[0]) if spec.verifies else None
    rows = []
    for seg in spec.segments:
        vals = []
        for sig in SIGNALS:
            raw = seg.values.get(sig, "nominal")
            vals.append(resolve_value(raw, sig, primary))
        rows += [vals] * int(seg.ticks)
    arr = np.array(rows, dtype=np.float64)
    for f in spec.faults:
        col = SIGNALS.index(f.signal)
        k0, k1 = max(0, f.t0_tick), min(len(arr), f.t1_tick)
        if k1 <= k0:
            continue
        if f.type == "offset":
            arr[k0:k1, col] += f.value
        elif f.type == "noise":
            rng = np.random.default_rng(f.seed)
            arr[k0:k1, col] += rng.normal(0.0, f.value, k1 - k0)
        elif f.type == "frozen":
            arr[k0:k1, col] = arr[k0 - 1, col] if k0 > 0 else arr[0, col]
        elif f.type == "dropout_nan":
            arr[k0:k1, col] = np.nan
        elif f.type == "quantize":
            arr[k0:k1, col] = np.round(arr[k0:k1, col] / f.value) * f.value
        elif f.type == "intermittent":
            # alternate between the faulted (offset) and clean value with the given duty cycle
            period = max(1, f.period_ticks)
            for k in range(k0, k1):
                if ((k - k0) % period) < duty_ticks(period, f.duty):
                    arr[k, col] += f.value
        else:
            raise ValueError(f"unknown fault type {f.type}")
    return arr


def duty_ticks(period: int, duty: float) -> int:
    return int(round(period * duty))
