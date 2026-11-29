"""Long runs in the host runner: days of simulated time, every tick executed, a sparse log and an event list.

Decision of the team lead of 2026-11-13 (the third step after the self power cut of the example and the commands): a
slow situation, for example a pack that its own board drains for days, is run with the real firmware tick by tick.
The firmware runs in every tick. A full log would have millions of rows, so the log is sparse: one row per logging
period, and every tick around an event. An event is a change of an output of the firmware (status, FET permissions,
fault mask, the supply-hold pin and the status word of the telemetry, the fault pin and the power mode of the
report) or of a command.

What a long run is not:

* It is not a closed-loop run. The pack is a quasi-static calculation, not the Simscape pack: per series group the
  state of charge is counted from the pack current, and the group voltage is the open-circuit voltage of the stage's
  table at that state of charge plus the cell current times the ohmic resistance. No RC dynamics, no hysteresis, no
  thermal model, no differences between the cells of a group.
* Nothing is judged. The result is a record (long_run.json), an event list (events.csv) and a sparse log
  (signals_sparse.csv). No requirement is evaluated and there is no verdict.

The loop of one tick, in the order of the closed loop: the commands of the tick, the pack current (the requested
current through the FET permissions of the tick before, the one-tick actuator delay of REQ-ACT-DELAY-01, minus the
current of the board while the firmware holds its supply), the group voltages, the step of the DUT, telemetry and
report, then the charge of this tick is counted.

A profile (YAML) describes a run::

    id: LONG-EXAMPLE-IDLE-PACK-01
    title: ...
    pack: {ns: 3, np: 4, cell_stage: S7, initial_soc: 0.05, temperature_c: 25.0}    # initial_soc: one number or ns numbers
    duration_s: 259200
    current: {t: [0.0], i_a: [0.0]}             # optional: requested pack current, + charge, held from each breakpoint
    board_current_a: 0.04                       # optional: drawn from the pack while the firmware holds its supply
    commands: {t: [0.0, 3600.0], values: {shutdown_request: [0, 1]}}        # optional, as in a Tier B scenario
    log: {period_s: 60.0, event_window_s: 5.0, max_rows: 500000, max_events: 100000}       # optional
    stop: {signal: fw_supply_hold, equals: 0, after_s: 3600}                # optional: end the run early

The DUT is C code that runs in the process that loads it, and a long run is where firmware meets states it does not
meet in a short scenario. ``run_long_isolated`` therefore runs the loop in a process of its own (as the Tier A
commands do with bms_core/harness_a/worker.py) and watches it: a DUT that does not return from a call, or that ends
the process, ends the run with a DUT problem (DUT_RUNTIME) that names the tick and the inputs of that tick, and the
event list and the log hold everything up to there. A call that raises (ctypes turns an access violation inside the
DUT into OSError) ends the run in the same way with DUT_INTERFACE. ``run_long`` is the loop itself, in the calling
process.
"""

from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import mmap
import os
import platform
import re
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import yaml

from bms_core import __version__
from bms_core.dut_build import (COMMAND_DEFAULTS, COMMAND_NAMES, DUT_INTERFACE, DUT_RECORD_MISMATCH, DUT_RUNTIME, REPORT_NAMES,
                                TELEMETRY_NAMES)
from bms_core.generator_b import available_stages, default_stage, load_stage_plant
from bms_core.harness_a.dll_runner import COMMAND_COLUMNS, REPORT_COLUMNS, TELEMETRY_COLUMNS, TELEMETRY_NONE_BELOW, TickStepper
from bms_core.harness_a.worker import exit_code_text
from bms_core.oracle.plant_validity import validity_text

ROOT = Path(__file__).resolve().parents[1]
RECORD_NAME = "long_run.json"
EVENTS_NAME = "events.csv"
LOG_NAME = "signals_sparse.csv"
OUTPUT_NAME = "dut_output.txt"             # what the process of the run printed (the DUT's own output included); kept when not empty
REQUEST_NAME = "long_run_request.json"     # what the process of the run is asked to do; removed when the run is over
STATE_NAME = "long_run_state.bin"          # the BlackBox of the run; removed when the run is over
OUTPUT_LIMIT_BYTES = 4 * 1024 * 1024       # dut_output.txt: its older part is removed when it passes this size
#: seconds one tick's calls into the DUT may take before the run is ended with DUT_RUNTIME (they take microseconds)
STEP_TIME_LIMIT_S = 30.0
START_LIMIT_S = 120.0                      # the process of the run until its first sign of life
POLL_S = 0.25
#: what a long run says about itself in its record: the model of the pack and that nothing is judged
MODEL_STATEMENT = ("quasi-static pack: per series group the state of charge is counted from the pack current and the group "
                   "voltage is the open-circuit voltage of the stage's table at that state of charge plus the cell current "
                   "times the ohmic resistance; no RC dynamics, no hysteresis, no thermal model. Not the Simscape pack of "
                   "the closed loop.")
NOT_JUDGED = "A long run records what the firmware does. No requirement is evaluated and there is no verdict."
#: what the pack model does not say: the validity map of a stage is the gate of a judged closed-loop run
NO_VALIDITY_GATE = ("not applied: a long run is not judged. The cell tables are used over their whole range, also where "
                    "the validity map of the stage has no validated bin.")
#: the outputs of a tick whose change is an event, in the order of the event key, and two marks of the pack model:
#: a group whose state of charge is at an end of the cell table (0 or 1), where its voltage is held
WATCHED = ("status", "charge_enable", "discharge_enable", "fault_mask", "fw_supply_hold", "fw_status", "rpt_fault_pin",
           "rpt_power_mode", "pack_empty", "pack_full")
PACK_MARKS = {
    "pack_empty": "the lowest group of the pack model was empty (state of charge 0 %); from there on its voltage is held at "
                  "the end of the cell table, so the firmware does not see it fall further",
    "pack_full": "the highest group of the pack model was full (state of charge 100 %); from there on its voltage is held "
                 "at the end of the cell table, so the firmware does not see it rise further"}
EVENT_COLUMNS = ("t", "tick", "after", "signal", "from", "to", "min_group_voltage_v", "max_group_voltage_v", "pack_current_a",
                 "soc_min")
BASE_COLUMNS = ("t", "tick", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "soc_min",
                "soc_max", "status", "charge_enable", "discharge_enable", "fault_mask")
END_DURATION, END_STOP_RULE, END_DUT_PROBLEM = "duration", "stop_rule", "dut_problem"
_SUPPLY_HOLD, _FW_STATUS = TELEMETRY_NAMES.index("supply_hold"), TELEMETRY_NAMES.index("status")
_FAULT_PIN, _POWER_MODE = REPORT_NAMES.index("fault_pin"), REPORT_NAMES.index("power_mode")
_LONG_ID_RE = re.compile(r"LONG-(\d{8})-(\d{4,})")


def span(seconds: float) -> str:
    """A time span as '2 d 03:04:05.6' (days only when there are some)."""
    tenths = int(round(float(seconds) * 10))
    days, rest = divmod(tenths, 864000)
    hours, rest = divmod(rest, 36000)
    minutes, rest = divmod(rest, 600)
    text = f"{hours:02d}:{minutes:02d}:{rest // 10:02d}.{rest % 10}"
    return f"{days} d {text}" if days else text


def new_long_dir(out_root, day: Optional[str] = None) -> Path:
    """Create and return a new, empty folder LONG-<day>-<n> under ``out_root``: one more than the highest number of the
    day there and in its _obsolete*/ folders, created exclusively (as the RUN-* folders of bms_core/run_ids.py). A long
    run is not a judged run, so its folder is not a RUN-* folder and no listing of runs shows it."""
    out_root = Path(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    day = day or datetime.now().strftime("%Y%m%d")
    n = 0
    for r in [out_root] + sorted(p for p in out_root.glob("_obsolete*") if p.is_dir()):
        for p in r.glob(f"LONG-{day}-*"):
            m = _LONG_ID_RE.fullmatch(p.name)
            if m and m.group(1) == day:
                n = max(n, int(m.group(2)))
    for _ in range(1000):
        n += 1
        p = out_root / f"LONG-{day}-{n:04d}"
        try:
            p.mkdir()
            return p
        except FileExistsError:
            continue
    raise RuntimeError(f"no free long-run id under {out_root}")


# ---------------------------------------------------------------------------------------------- the profile
@dataclass
class LongRunProfile:
    id: str
    title: str
    ns: int
    np: int
    cell_stage: str
    initial_soc: list                      # one value per series group
    temperature_c: float
    duration_s: float
    current: list                          # [(t, i_a)], ascending
    board_current_a: float
    commands: list                         # [(t, {name: value})], ascending
    log_period_s: float
    event_window_s: float
    max_rows: int
    max_events: int
    stop: Optional[dict]                   # {signal, equals, after_s}
    source: dict = field(default_factory=dict)     # the profile as it was given

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.source, sort_keys=True).encode("utf-8")).hexdigest()


def _number(value, what: str, *, low: Optional[float] = None, high: Optional[float] = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise ValueError(f"{what} must be a number")
    value = float(value)
    if (low is not None and value < low) or (high is not None and value > high):
        raise ValueError(f"{what} must lie in {low} .. {high}" if high is not None else f"{what} must be at least {low}")
    return value


def _times(values, what: str) -> list:
    """The breakpoints of a held schedule: a list of numbers, ascending and not negative."""
    if not isinstance(values, (list, tuple)) or not values:
        raise ValueError(f"{what} needs a list of times 't'")
    t = [_number(x, f"{what}.t") for x in values]
    if t[0] < 0 or any(b <= a for a, b in zip(t, t[1:])):
        raise ValueError(f"{what}.t must be ascending and not negative")
    return t


def _series(values, n: int, what: str) -> list:
    if not isinstance(values, (list, tuple)) or len(values) != n:
        raise ValueError(f"{what} needs one number per breakpoint of t ({n})")
    return [_number(v, what) for v in values]


def check_profile(raw) -> LongRunProfile:
    """The profile of a long run from its YAML content, with the defaults filled in. Raises ValueError with one
    sentence when a field is missing or has no usable value."""
    if not isinstance(raw, dict):
        raise ValueError("a long-run profile is a map")
    unknown = sorted(set(raw) - {"id", "title", "pack", "duration_s", "current", "board_current_a", "commands", "log", "stop"})
    if unknown:
        raise ValueError(f"unknown key(s) in the profile: {', '.join(unknown)}")
    if not isinstance(raw.get("id"), str) or not raw["id"].strip():
        raise ValueError("the profile needs an id")
    pack = raw.get("pack")
    if not isinstance(pack, dict):
        raise ValueError("the profile needs a pack section")
    unknown = sorted(set(pack) - {"ns", "np", "cell_stage", "initial_soc", "temperature_c"})
    if unknown:
        raise ValueError(f"unknown key(s) in pack: {', '.join(unknown)}")
    ns, np_cells = pack.get("ns"), pack.get("np")
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 1 for v in (ns, np_cells)):
        raise ValueError("pack.ns and pack.np must be whole numbers from 1 on")
    soc = pack.get("initial_soc")
    soc = [soc] * ns if not isinstance(soc, (list, tuple)) else list(soc)
    if len(soc) != ns:
        raise ValueError(f"pack.initial_soc must be one number or {ns} numbers (one per series group)")
    soc = [_number(s, "pack.initial_soc", low=0.0, high=1.0) for s in soc]
    temperature = _number(pack.get("temperature_c", 25.0), "pack.temperature_c", low=-40.0, high=85.0)
    stage = str(pack.get("cell_stage") or default_stage()).upper()
    if stage not in available_stages():                 # the reader would fall back to the datasheet baseline without a word
        raise ValueError(f"pack.cell_stage {pack.get('cell_stage')!r} has no cell tables (the stages are "
                         f"{', '.join(available_stages())})")
    duration = _number(raw.get("duration_s"), "duration_s", low=0.0)
    current = [(0.0, 0.0)]
    if raw.get("current") is not None:
        obj = raw["current"]
        if not isinstance(obj, dict) or set(obj) - {"t", "i_a"}:
            raise ValueError("current has the keys t and i_a")
        t = _times(obj.get("t"), "current")
        current = list(zip(t, _series(obj.get("i_a"), len(t), "current.i_a")))
    board = _number(raw.get("board_current_a", 0.0), "board_current_a", low=0.0)
    commands = []
    if raw.get("commands") is not None:
        obj = raw["commands"]
        if not isinstance(obj, dict) or set(obj) - {"t", "values"} or not isinstance(obj.get("values"), dict) or not obj["values"]:
            raise ValueError("commands needs a list 't' and a map 'values'")
        t = _times(obj.get("t"), "commands")
        per_name = {}
        for name, series in obj["values"].items():
            if name not in COMMAND_NAMES:
                raise ValueError(f"commands names {name!r}, which is no command (the commands are {', '.join(COMMAND_NAMES)})")
            per_name[name] = _series(series, len(t), f"commands.values.{name}")
        commands = [(tk, {name: per_name[name][j] for name in per_name}) for j, tk in enumerate(t)]
    log = raw.get("log") or {}
    if not isinstance(log, dict) or set(log) - {"period_s", "event_window_s", "max_rows", "max_events"}:
        raise ValueError("log has the keys period_s, event_window_s, max_rows and max_events")
    stop = raw.get("stop")
    if stop is not None:
        if not isinstance(stop, dict) or set(stop) - {"signal", "equals", "after_s"} or stop.get("signal") not in WATCHED:
            raise ValueError(f"stop needs a signal ({', '.join(WATCHED)}), equals and after_s")
        stop = {"signal": stop["signal"], "equals": _number(stop.get("equals"), "stop.equals"),
                "after_s": _number(stop.get("after_s", 0.0), "stop.after_s", low=0.0)}
    return LongRunProfile(
        id=raw["id"].strip(), title=str(raw.get("title") or ""), ns=ns, np=np_cells,
        cell_stage=stage, initial_soc=soc, temperature_c=temperature,
        duration_s=duration, current=current, board_current_a=board, commands=commands,
        log_period_s=_number(log.get("period_s", 60.0), "log.period_s", low=0.0),
        event_window_s=_number(log.get("event_window_s", 5.0), "log.event_window_s", low=0.0),
        max_rows=int(_number(log.get("max_rows", 500000), "log.max_rows", low=1.0)),
        max_events=int(_number(log.get("max_events", 100000), "log.max_events", low=1.0)), stop=stop, source=raw)


def load_profile(path) -> LongRunProfile:
    """A profile file (YAML or JSON). ValueError when it cannot be read as one."""
    p = Path(path)
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise ValueError(f"the profile {p} cannot be read: {e}") from None
    return check_profile(raw)


def plan(profile: LongRunProfile, ts_s: float) -> dict:
    """The tick grid and the size of the log of a run: ``ticks`` (the grid 0 : ts_s : duration_s), ``log_every`` (ticks
    between two rows of the logging period), ``window`` (ticks logged before and after an event), ``periodic_rows`` and
    ``event_rows`` (what is left of log.max_rows for the ticks around events). ValueError when the rows of the logging
    period alone do not fit into log.max_rows."""
    if not (isinstance(ts_s, (int, float)) and math.isfinite(ts_s) and ts_s > 0):
        raise ValueError("the tick period must be a positive number")
    ticks = int(round(profile.duration_s / ts_s)) + 1
    log_every = max(1, int(round(profile.log_period_s / ts_s)))
    periodic = (ticks - 1) // log_every + 1 + (1 if (ticks - 1) % log_every else 0)
    if periodic > profile.max_rows:
        raise ValueError(f"the log would have {periodic} rows for the logging period alone, more than log.max_rows "
                         f"({profile.max_rows}): raise log.period_s ({profile.log_period_s:g} s) or log.max_rows")
    return {"ticks": ticks, "log_every": log_every, "window": int(round(profile.event_window_s / ts_s)),
            "periodic_rows": periodic, "event_rows": profile.max_rows - periodic}


# ---------------------------------------------------------------------------------------------- the pack
class QuasiStaticPack:
    """Ns series groups of Np cells as a quasi-static calculation (module docstring). ``soc`` is the state of charge of
    each group; the tables are those of the stage at the temperature of the profile."""

    def __init__(self, ns: int, np_cells: int, stage: str, initial_soc: list, temperature_c: float, *, plant_dir=None):
        plant = load_stage_plant(stage, plant_dir=plant_dir, temperature_c=temperature_c)
        self.stage, self.source = plant.stage, plant.source
        self.stage_validity = validity_text(plant.validity)
        self.ns, self.np, self.cell_capacity_ah = ns, np_cells, float(plant.capacity_ah)
        self._bp = [float(x) for x in plant.soc_bp]
        self._ocv = [float(x) for x in plant.ocv_v]
        self._r0 = [float(x) for x in plant.r0_ohm]
        steps = [b - a for a, b in zip(self._bp, self._bp[1:])]
        self._ocv_slope = [(b - a) / d for a, b, d in zip(self._ocv, self._ocv[1:], steps)]
        self._r0_slope = [(b - a) / d for a, b, d in zip(self._r0, self._r0[1:], steps)]
        self._last = len(self._bp) - 2
        self.soc = [float(s) for s in initial_soc]
        self.soc_range = [min(self.soc), max(self.soc)]     # the lowest and the highest state of charge a tick started with
        self._segment = [0] * ns
        self._per_ampere_second = 1.0 / (3600.0 * self.cell_capacity_ah * np_cells)

    def describe(self, profile: LongRunProfile, *, final: bool = True) -> dict:
        """The pack_model part of the record."""
        return {"kind": "quasi_static", "statement": MODEL_STATEMENT, "stage": self.stage, "source": self.source,
                "ns": self.ns, "np": self.np, "cell_capacity_ah": self.cell_capacity_ah,
                "temperature_c": profile.temperature_c, "initial_soc": list(profile.initial_soc),
                "final_soc": [round(s, 8) for s in self.soc] if final else None,
                "soc_range": [round(s, 8) for s in self.soc_range] if final else None,
                "stage_validity": self.stage_validity, "validity_gate": NO_VALIDITY_GATE}

    def voltages(self, pack_current_a: float) -> tuple[float, float]:
        """(highest, lowest) group voltage with this pack current (+ charge)."""
        bp, ocv, r0, cell_current = self._bp, self._ocv, self._r0, pack_current_a / self.np
        high, low = -math.inf, math.inf
        for g in range(self.ns):
            s = self.soc[g]
            j = self._segment[g]
            while j < self._last and s > bp[j + 1]:        # the state of charge moves slowly: the segment rarely changes
                j += 1
            while j > 0 and s < bp[j]:
                j -= 1
            self._segment[g] = j
            x = min(max(s, bp[0]), bp[-1]) - bp[j]          # the tables are held beyond their ends
            v = ocv[j] + self._ocv_slope[j] * x + cell_current * (r0[j] + self._r0_slope[j] * x)
            if v > high:
                high = v
            if v < low:
                low = v
        return high, low

    def advance(self, pack_current_a: float, seconds: float) -> None:
        """Count the charge of ``seconds`` at this pack current into every group; the state of charge stays in 0 .. 1."""
        d = pack_current_a * seconds * self._per_ampere_second
        self.soc = [min(1.0, max(0.0, s + d)) for s in self.soc]


# ---------------------------------------------------------------------------------------------- where the run is
class BlackBox:
    """Where a long run is, in a small memory-mapped file, so that the process that started the run can read it while
    the process that runs the DUT is in a call that does not return, and after that process ended: the tick whose DUT
    calls were started last, the inputs of that tick, and whether the calls returned. Written twice per tick (about
    0.3 microseconds)."""

    LAYOUT = struct.Struct("<QQdddd")          # state, tick, highest and lowest group voltage, pack current, temperature
    BETWEEN, IN_TICK, IN_RESET = 0, 1, 2       # state: no DUT call is running / the calls of ``tick`` / the reset entry

    def __init__(self, path, *, create: bool = False):
        self.path = Path(path)
        if create:
            part = self.path.with_name(self.path.name + ".part")
            part.write_bytes(bytes(self.LAYOUT.size))
            os.replace(part, self.path)                 # a reader never sees a file of the wrong size
        self._fh = open(self.path, "r+b" if create else "rb")
        try:
            self._map = mmap.mmap(self._fh.fileno(), self.LAYOUT.size, access=mmap.ACCESS_WRITE if create else mmap.ACCESS_READ)
        except Exception:
            self._fh.close()
            raise

    def enter(self, tick: int, vmax: float, vmin: float, current: float, temperature: float) -> None:
        self.LAYOUT.pack_into(self._map, 0, self.IN_TICK, tick, vmax, vmin, current, temperature)

    def enter_reset(self) -> None:
        self.LAYOUT.pack_into(self._map, 0, self.IN_RESET, 0, math.nan, math.nan, math.nan, math.nan)

    def leave(self) -> None:
        self._map[0] = self.BETWEEN

    def read(self) -> dict:
        state, tick, vmax, vmin, current, temperature = self.LAYOUT.unpack_from(self._map, 0)
        return {"state": state, "tick": tick, "max_group_voltage_v": vmax, "min_group_voltage_v": vmin,
                "pack_current_a": current, "temperature_c": temperature}

    def close(self) -> None:
        self._map.close()
        self._fh.close()


# ---------------------------------------------------------------------------------------------- the run
def _ticks_of(schedule: list, ts_s: float) -> list:
    """[(first tick, value)] of a held schedule: a breakpoint holds from the first tick at or after its time."""
    return [(int(math.ceil(t / ts_s - 1e-9)), v) for t, v in schedule]


def _clean(v):
    """A logged value for comparison: None for a missing one (NaN never equals itself)."""
    return None if v != v else v


def _text(v) -> str:
    if v is None or v != v:
        return "nan"
    return str(int(v)) if float(v) == int(v) and abs(v) < 1e15 else repr(float(v))


def run_long(profile: LongRunProfile, dll, config, out_dir, *, ts_s: float, dut: Optional[dict] = None,
             progress: Optional[Callable[[float, float], None]] = None, plant_dir=None,
             black_box: Optional[BlackBox] = None) -> dict:
    """Run ``profile`` with the loaded DUT ``dll`` (a DutDll with the v2 interface) in this process and write
    long_run.json, events.csv and signals_sparse.csv into ``out_dir``. Returns the record. ``dut`` is identity
    information for the record (path, sha256, build record status); ``progress(simulated_s, duration_s)`` is called once
    per simulated hour; ``black_box`` is told every tick before and after the calls into the DUT.

    A call into the DUT that raises (ctypes OSError, e.g. an access violation inside the DUT) ends the run: the record
    then has ``run.end`` "dut_problem" and ``dut_problem`` with DUT_INTERFACE, the tick and its inputs. A DUT that does
    not return or ends the process cannot be handled here: run_long_isolated does that."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    grid = plan(profile, ts_s)
    pack = QuasiStaticPack(profile.ns, profile.np, profile.cell_stage, profile.initial_soc, profile.temperature_c,
                           plant_dir=plant_dir)
    box_enter = black_box.enter if black_box is not None else None
    box_leave = black_box.leave if black_box is not None else None
    if black_box is not None:
        black_box.enter_reset()
    stepper = TickStepper(dll, config)                                     # calls the reset entry of the DUT
    if box_leave is not None:
        box_leave()
    step, soc_range = stepper.step, pack.soc_range
    n_ticks, log_every, window, event_rows = grid["ticks"], grid["log_every"], grid["window"], grid["event_rows"]
    requests = _ticks_of(profile.current, ts_s)
    command_steps = []
    for first, named in _ticks_of(profile.commands, ts_s):
        values = [float("nan") if d is None else float(d) for d in COMMAND_DEFAULTS]
        for name, v in named.items():
            values[COMMAND_NAMES.index(name)] = v
        command_steps.append((first, values))
    has_tel, has_rpt, has_cmd = stepper.has_telemetry, stepper.has_report, stepper.has_command
    columns = list(BASE_COLUMNS) + (list(TELEMETRY_COLUMNS) if has_tel else []) + (list(COMMAND_COLUMNS) if has_cmd else []) \
        + (list(REPORT_COLUMNS) if has_rpt else []) + ["logged_for_event"]
    stop_index = WATCHED.index(profile.stop["signal"]) if profile.stop else -1
    stop_value = profile.stop["equals"] if profile.stop else None
    stop_after = int(round(profile.stop["after_s"] / ts_s)) if profile.stop else 0
    temperature, board, max_events = profile.temperature_c, profile.board_current_a, profile.max_events

    counts: collections.Counter = collections.Counter()
    firsts: dict = {}
    ring: collections.deque = collections.deque(maxlen=max(window, 1))
    rows_written, rows_for_events, rows_dropped, events_listed = 0, 0, False, 0
    force_until, end_tick, stopped_by, problem = -1, n_ticks - 1, None, None
    request, r_next, c_next = 0.0, 0, 0                                    # nothing is requested before the first breakpoint
    commands_now = stepper.commands
    ce_prev, de_prev, hold_prev = 1, 1, True
    previous = None
    progress_every = max(1, int(round(3600.0 / ts_s)))

    def line(row, for_event: int) -> str:
        k, vmax, vmin, current, soc_min, soc_max, status, ce, de, mask, tel, rpt, cmd = row
        cells = [repr(round(k * ts_s, 6)), str(k), f"{vmax:.6f}", f"{vmin:.6f}", f"{current:.6f}", repr(temperature),
                 f"{soc_min:.8f}", f"{soc_max:.8f}", str(status), str(ce), str(de), str(mask)]
        if tel is not None:
            cells += [_text(v if v > TELEMETRY_NONE_BELOW else float("nan")) for v in tel]
        if has_cmd:
            cells += [_text(v) for v in cmd]
        if rpt is not None:
            cells += [_text(v if v > TELEMETRY_NONE_BELOW else float("nan")) for v in rpt]
        return ",".join(cells) + f",{for_event}\n"

    # both files are flushed with every row, so they hold everything up to the last logged tick if this process is ended
    with open(out_dir / LOG_NAME, "w", encoding="utf-8", newline="") as fh, \
            open(out_dir / EVENTS_NAME, "w", encoding="utf-8", newline="") as event_fh:
        fh.write(",".join(columns) + "\n")
        fh.flush()
        event_fh.write(",".join(EVENT_COLUMNS) + "\n")
        event_fh.flush()
        k = 0
        while k <= end_tick:
            while r_next < len(requests) and requests[r_next][0] <= k:
                request = requests[r_next][1]
                r_next += 1
            command_changes = []
            while c_next < len(command_steps) and command_steps[c_next][0] <= k:
                new = command_steps[c_next][1]
                if has_cmd:
                    command_changes += [("cmd_" + COMMAND_NAMES[i], commands_now[i], new[i]) for i in range(len(new))
                                        if _clean(new[i]) != _clean(commands_now[i])]
                    stepper.set_commands(new)
                    commands_now = stepper.commands
                c_next += 1
            # the pack current of this tick: the request through the FETs of the tick before, and the board
            # (+ 0.0: a blocked discharge request is 0.0 in the log, not -0.0)
            current = (request * ce_prev if request > 0.0 else request * de_prev) - (board if hold_prev else 0.0) + 0.0
            vmax, vmin = pack.voltages(current)
            if box_enter is not None:
                box_enter(k, vmax, vmin, current, temperature)
            try:
                status = step(vmax, vmin, current, temperature)
            except OSError as e:                                            # ctypes: an exception inside the DUT
                problem = {"reason_code": DUT_INTERFACE,
                           "reason": f"the call into the DUT raised {type(e).__name__}: {' '.join(str(e).split())} in tick {k}, "
                                     f"after {span(k * ts_s)} (a crash inside the DUT or an entry signature that does not "
                                     "match the v2 contract)",
                           "detail": {"exception": type(e).__name__, "tick": k, "t": round(k * ts_s, 6),
                                      "max_group_voltage_v": round(vmax, 6), "min_group_voltage_v": round(vmin, 6),
                                      "pack_current_a": round(current, 6), "temperature_c": temperature}}
                for old_row in ring:                                        # the ticks before it
                    fh.write(line(old_row, 1))
                    rows_written += 1
                    rows_for_events += 1
                if box_leave is not None:
                    box_leave()                                             # the call came back, by raising
                break
            if box_leave is not None:
                box_leave()
            soc_min, soc_max = min(pack.soc), max(pack.soc)
            if soc_min < soc_range[0]:
                soc_range[0] = soc_min
            if soc_max > soc_range[1]:
                soc_range[1] = soc_max
            pack.advance(current, ts_s)
            ce, de, mask = stepper.charge_enable, stepper.discharge_enable, stepper.fault_mask
            tel = stepper.raw_telemetry()
            rpt = stepper.raw_report()
            hold = fw_status = fault_pin = power = None
            if tel is not None:
                hold = tel[_SUPPLY_HOLD] if tel[_SUPPLY_HOLD] > TELEMETRY_NONE_BELOW else None
                fw_status = tel[_FW_STATUS] if tel[_FW_STATUS] > TELEMETRY_NONE_BELOW else None
            if rpt is not None:
                fault_pin = rpt[_FAULT_PIN] if rpt[_FAULT_PIN] > TELEMETRY_NONE_BELOW else None
                power = rpt[_POWER_MODE] if rpt[_POWER_MODE] > TELEMETRY_NONE_BELOW else None
            now = (status, ce, de, mask, hold, fw_status, fault_pin, power, 1 if soc_min <= 0.0 else 0, 1 if soc_max >= 1.0 else 0)
            row = (k, vmax, vmin, current, soc_min, soc_max, status, ce, de, mask, tel, rpt, commands_now)
            changes = command_changes
            if previous is not None and now != previous:
                changes = changes + [(WATCHED[i], previous[i], now[i]) for i in range(len(now)) if now[i] != previous[i]]
            if changes:
                for signal, old, new in changes:
                    counts[signal] += 1
                    if events_listed < max_events or signal not in firsts:
                        event = {"t": round(k * ts_s, 6), "tick": k, "after": span(k * ts_s), "signal": signal,
                                 "from": _text(old), "to": _text(new), "min_group_voltage_v": round(vmin, 6),
                                 "max_group_voltage_v": round(vmax, 6), "pack_current_a": round(current, 6),
                                 "soc_min": round(soc_min, 8)}
                        firsts.setdefault(signal, event)
                        if events_listed < max_events:
                            event_fh.write(",".join(str(event[c]) for c in EVENT_COLUMNS) + "\n")
                            events_listed += 1
                event_fh.flush()
                if rows_for_events < event_rows:
                    for old_row in ring:                                    # the ticks before the event
                        fh.write(line(old_row, 1))
                        rows_written += 1
                        rows_for_events += 1
                    fh.flush()
                    ring.clear()
                    force_until = k + window
                else:
                    rows_dropped = True
            if stop_index >= 0 and stopped_by is None and (changes or k == 0) and now[stop_index] == stop_value:
                stopped_by = k                                              # the run ends stop.after_s after this tick
                end_tick = min(end_tick, k + stop_after)
            if k % log_every == 0 or k == end_tick:
                fh.write(line(row, 0))
                fh.flush()
                rows_written += 1
                ring.clear()
            elif k <= force_until and rows_for_events < event_rows:
                fh.write(line(row, 1))
                fh.flush()
                rows_written += 1
                rows_for_events += 1
                ring.clear()
            elif window:
                ring.append(row)
            previous = now
            ce_prev, de_prev = ce, de
            hold_prev = True if hold is None else hold != 0.0
            if progress is not None and k and k % progress_every == 0:
                progress(k * ts_s, profile.duration_s)
            k += 1
    ticks = k if problem is not None else end_tick + 1                      # the ticks whose calls returned
    record = build_record(
        profile, ts_s, pack_model=pack.describe(profile), dut=dut,
        entries={"command": has_cmd, "telemetry": has_tel, "report": has_rpt}, ticks=ticks,
        stopped_by=None if stopped_by is None or problem is not None else stopped_by, problem=problem,
        wall_s=time.perf_counter() - started,
        log={"rows": rows_written, "rows_for_events": rows_for_events, "event_rows_dropped": rows_dropped},
        events={"count": sum(counts.values()), "listed": events_listed, "by_signal": dict(sorted(counts.items())),
                "first": firsts})
    (out_dir / RECORD_NAME).write_text(json.dumps(record, indent=2), encoding="utf-8", newline="\n")
    return record


_FIRST_KEYS = ("t", "tick", "after", "from", "to", "min_group_voltage_v", "pack_current_a", "soc_min")


def build_record(profile: LongRunProfile, ts_s: float, *, pack_model: dict, dut: Optional[dict], entries: dict, ticks: int,
                 stopped_by: Optional[int], problem: Optional[dict], wall_s: float, log: dict, events: dict) -> dict:
    """The record of a long run (long_run.json). ``ticks`` is the number of ticks whose calls into the DUT returned;
    ``stopped_by`` the tick at which the stop rule was met; ``problem`` a DUT problem that ended the run; ``events``
    has count, listed, by_signal and first (signal -> its first event). ``run.commands`` says whether the commands of
    the profile were given: "none" (the profile has none), "given", or "not_given" (the DUT has no command entry)."""
    end = END_DUT_PROBLEM if problem is not None else END_STOP_RULE if stopped_by is not None else END_DURATION
    commands = "none" if not profile.commands else "given" if entries.get("command") else "not_given"
    simulated_s = max(ticks - 1, 0) * ts_s
    firsts = {s: {key: e[key] for key in _FIRST_KEYS} for s, e in sorted(events["first"].items())}
    return {
        "kind": "long_run", "id": profile.id, "title": profile.title,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "judged": False, "note": NOT_JUDGED,
        "profile": {"sha256": profile.sha256(), "content": profile.source},
        "pack_model": pack_model,
        "dut": dict(dut or {}) | {"entries": entries},
        "run": {"ts_s": ts_s, "ticks": ticks, "simulated_s": round(simulated_s, 6), "simulated": span(simulated_s),
                "planned_s": profile.duration_s, "end": end, "commands": commands,
                "stopped_by": None if stopped_by is None else
                {"signal": profile.stop["signal"], "equals": profile.stop["equals"], "at_tick": stopped_by,
                 "after_s": profile.stop["after_s"]},
                "wall_s": round(wall_s, 2)},
        "dut_problem": problem,
        "log": {"period_s": profile.log_period_s, "event_window_s": profile.event_window_s, "max_rows": profile.max_rows} | log,
        "events": {"count": events["count"], "listed": events["listed"], "max_events": profile.max_events,
                   "by_signal": events["by_signal"], "first": firsts},
        "summary": summary_sentences(profile, firsts, ticks, ts_s, problem, commands_given=commands != "not_given"),
        "artifacts": {"events_csv": EVENTS_NAME, "signals_sparse_csv": LOG_NAME},
        "harness": {"bms_core": __version__, "python": platform.python_version(), "host": platform.node()},
    }


def summary_sentences(profile: LongRunProfile, firsts: dict, ticks: int, ts_s: float, problem: Optional[dict] = None, *,
                      commands_given: bool = True) -> list:
    """Plain sentences for the record: how long the run was, the first change of the watched outputs, and the DUT
    problem that ended it, if one did."""
    out = [f"{ticks} ticks of {ts_s:g} s were run: {span(max(ticks - 1, 0) * ts_s)} of simulated time, from a state of charge "
           f"of {100 * min(profile.initial_soc):.2f} % in the lowest group."]
    # the marks of the pack model come after the outputs of the firmware (the order of WATCHED)
    names = {"fw_supply_hold": "the supply-hold pin of the firmware", "charge_enable": "the charge FET permission",
             "discharge_enable": "the discharge FET permission", "fault_mask": "the fault mask", "status": "the status of the step",
             "rpt_power_mode": "the power mode the firmware reports", "rpt_fault_pin": "the fault pin the firmware reports",
             "fw_status": "the status word of the firmware"}
    changed = False
    for signal in WATCHED:
        e = firsts.get(signal)
        if e is not None and signal in PACK_MARKS:
            if e["to"] == "1":
                out.append(f"After {e['after']} {PACK_MARKS[signal]}.")
        elif e is not None:
            changed = True
            out.append(f"After {e['after']} {names[signal]} went from {e['from']} to {e['to']} (lowest group "
                       f"{float(e['min_group_voltage_v']):.3f} V, pack current {float(e['pack_current_a']):+.3f} A, state of "
                       f"charge of the lowest group {100 * float(e['soc_min']):.2f} %).")
    if not changed:
        out.append("No output of the firmware changed during the run.")
    if not commands_given:
        out.append("The profile gives commands, but this DUT has no command entry: no command was given.")
    if problem is not None:
        out.append(f"The run ended with a DUT problem ({problem['reason_code']}): {problem['reason']}.")
    return [s.replace(" to nan ", " to no value ").replace(" from nan ", " from no value ") for s in out]


# ---------------------------------------------------------------------------------------------- in a process of its own
def read_events(path) -> list:
    """The rows of an events.csv as dicts with numbers where the columns are numbers (a last line that was not written
    to its end is left out)."""
    p = Path(path)
    if not p.is_file():
        return []
    text = p.read_text(encoding="utf-8")
    text = text[:text.rfind("\n") + 1]
    rows = []
    for r in csv.DictReader(text.splitlines()):
        try:
            rows.append(r | {"t": float(r["t"]), "tick": int(r["tick"]), "min_group_voltage_v": float(r["min_group_voltage_v"]),
                             "max_group_voltage_v": float(r["max_group_voltage_v"]), "pack_current_a": float(r["pack_current_a"]),
                             "soc_min": float(r["soc_min"])})
        except (KeyError, TypeError, ValueError):
            break
    return rows


def _tail(path: Path, limit: int = 1500) -> str:
    try:
        text = path.read_bytes()[-limit:].decode("utf-8", errors="replace")
    except OSError:
        return ""
    return " ".join(text.split())


def _record_of_a_lost_run(profile: LongRunProfile, ts_s: float, out_dir: Path, dut: Optional[dict], state: dict, problem: dict,
                          wall_s: float) -> dict:
    """The record of a run whose process did not write one: from the files it left and the state of its BlackBox."""
    log_file = out_dir / LOG_NAME
    header, rows, for_events = [], 0, 0
    if log_file.is_file():
        text = log_file.read_text(encoding="utf-8")
        lines = text[:text.rfind("\n") + 1].splitlines()
        header, rows = (lines[0].split(",") if lines else []), max(len(lines) - 1, 0)
        for_events = sum(1 for ln in lines[1:] if ln.endswith(",1"))
    listed = read_events(out_dir / EVENTS_NAME)
    counts = collections.Counter(e["signal"] for e in listed)
    firsts: dict = {}
    for e in listed:
        firsts.setdefault(e["signal"], e)
    pack = QuasiStaticPack(profile.ns, profile.np, profile.cell_stage, profile.initial_soc, profile.temperature_c)
    record = build_record(
        profile, ts_s, pack_model=pack.describe(profile, final=False), dut=dut,
        entries={"command": any(c.startswith("cmd_") for c in header), "telemetry": any(c.startswith("fw_") for c in header),
                 "report": any(c.startswith("rpt_") for c in header)},
        ticks=int(state["tick"]) if state["state"] == BlackBox.IN_TICK else 0, stopped_by=None, problem=problem, wall_s=wall_s,
        log={"rows": rows, "rows_for_events": for_events, "event_rows_dropped": None},
        events={"count": len(listed), "listed": len(listed), "by_signal": dict(sorted(counts.items())), "first": firsts})
    record["written_by"] = ("the process that started the run, from the files the process of the run left: the ticks between "
                            "the last logged row and the DUT problem are not in the log")
    return record


def run_long_isolated(profile: LongRunProfile, dll_path, config, out_dir, *, ts_s: float, dut: Optional[dict] = None,
                      dll_sha256: Optional[str] = None, allow_unverified: bool = False,
                      step_time_limit_s: float = STEP_TIME_LIMIT_S, output_limit_bytes: int = OUTPUT_LIMIT_BYTES,
                      progress: Optional[Callable[[float, float], None]] = None) -> dict:
    """Run ``profile`` with the DUT DLL ``dll_path`` in a process of its own and return the record (module docstring).

    The record always exists afterwards: of a run that reached its end or its stop rule, or of one that a DUT problem
    ended (``run.end`` "dut_problem"): a call that raised (DUT_INTERFACE), calls that did not return within
    ``step_time_limit_s`` or a DUT that ended the process (DUT_RUNTIME). ``dll_sha256`` is the SHA-256 of the DLL that
    was checked; another file at the run is DUT_RECORD_MISMATCH. What that process prints (the DUT's own output
    included) goes to dut_output.txt, whose older part is removed when it passes ``output_limit_bytes``.
    ``progress(simulated_s, duration_s)`` is called about four times a second. RuntimeError when the process of the run
    failed for a reason that is not the DUT's."""
    plan(profile, ts_s)                                # a profile whose log does not fit is refused before a process starts
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    thresholds, delays = config.as_flat()
    request_file, state_file, output_file = out_dir / REQUEST_NAME, out_dir / STATE_NAME, out_dir / OUTPUT_NAME
    record_file = out_dir / RECORD_NAME
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    command = [sys.executable] + (["-P"] if sys.version_info >= (3, 11) else []) + ["-m", "bms_core.long_run", "--run", str(out_dir)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    started = time.perf_counter()
    box, state, problem, code = None, None, None, None
    same_tick, stalled, waited, last_poll = None, 0.0, 0.0, time.monotonic()
    try:
        request_file.write_text(json.dumps({
            "profile": profile.source, "dll": str(dll_path), "dll_sha256": dll_sha256, "thresholds": thresholds,
            "delays": delays, "ts_s": ts_s, "dut": dut or {}, "allow_unverified": bool(allow_unverified),
            "output_limit_bytes": int(output_limit_bytes), "parent_pid": os.getpid()}), encoding="utf-8")
        with open(output_file, "wb") as output:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                                       cwd=str(ROOT), env=env, creationflags=flags)
            try:
                while process.poll() is None:
                    time.sleep(POLL_S)
                    now = time.monotonic()
                    passed = min(now - last_poll, 2 * POLL_S)      # time the computer slept is no time the DUT took
                    last_poll = now
                    if box is None:
                        try:
                            box = BlackBox(state_file)
                        except (OSError, ValueError):               # the process has not come to its run yet
                            waited += passed
                            if waited > START_LIMIT_S:
                                break
                            continue
                    state = box.read()
                    if state["state"] != BlackBox.BETWEEN and state["tick"] == same_tick:
                        stalled += passed
                        if stalled > step_time_limit_s:
                            problem = {"reason_code": DUT_RUNTIME,
                                       "reason": f"the DUT did not return within {step_time_limit_s:g} s from "
                                                 f"{_where(state, ts_s)} (an endless loop or a wait inside the DUT)"}
                            break
                    else:
                        same_tick, stalled = state["tick"], 0.0
                        if progress is not None and state["state"] != BlackBox.IN_RESET:
                            progress(state["tick"] * ts_s, profile.duration_s)
            finally:
                if process.poll() is None:
                    process.kill()
                code = process.wait()
        try:                                               # where the process was when it ended
            if box is None and state_file.is_file():
                box = BlackBox(state_file)
            state = box.read() if box is not None else None
        except (OSError, ValueError):
            state = None
        if problem is None and record_file.is_file():
            return json.loads(record_file.read_text(encoding="utf-8"))
        detail: dict = {}
        if problem is None and state is not None and state["state"] != BlackBox.BETWEEN:
            problem = {"reason_code": DUT_RUNTIME,
                       "reason": f"the DUT ended the process that ran it during {_where(state, ts_s)} ({exit_code_text(code)})"}
            detail["exit_code"] = code
        if problem is None:
            why = "it gave no sign of life" if state is None else exit_code_text(code)
            raise RuntimeError(f"the process of the long run ended without a record ({why}); this is not a DUT problem. "
                               f"Its output: {_tail(output_file) or '(none)'}")
        if state["state"] == BlackBox.IN_TICK:              # the tick whose calls did not return, and what they were given
            detail |= {"tick": int(state["tick"]), "t": round(state["tick"] * ts_s, 6)}
            detail |= {key: round(state[key], 6) for key in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a",
                                                             "temperature_c")}
        problem["detail"] = detail
        record = _record_of_a_lost_run(profile, ts_s, out_dir, dut, state, problem, time.perf_counter() - started)
        record_file.write_text(json.dumps(record, indent=2), encoding="utf-8", newline="\n")
        return record
    finally:
        if box is not None:
            box.close()
        for leftover in (request_file, state_file):
            try:
                leftover.unlink()
            except OSError:
                pass
        try:
            if output_file.stat().st_size == 0:
                output_file.unlink()
        except OSError:
            pass


def _where(state: dict, ts_s: float) -> str:
    """Where the calls into the DUT were, from the state of a BlackBox."""
    if state["state"] == BlackBox.IN_RESET:
        return "its reset entry"
    return f"its calls of tick {state['tick']}, after {span(state['tick'] * ts_s)}"


def _watch_parent(parent_pid: Optional[int]) -> None:
    """End this process when the process that started it ends, also while a DUT call is looping (ctypes releases the
    GIL during the call): a command that was ended leaves no process behind that runs a DUT."""
    if not parent_pid:
        return

    def wait_windows():
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x00100000, False, int(parent_pid))          # SYNCHRONIZE
        if handle:
            kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        os._exit(3)

    def poll_posix():
        while os.getppid() == int(parent_pid):
            time.sleep(1.0)
        os._exit(3)

    threading.Thread(target=wait_windows if os.name == "nt" else poll_posix, daemon=True, name="parent-watch").start()


def _quiet_crash_dialogs() -> None:
    """No Windows error dialog may wait for a click when the DUT crashes this process (as in the DUT worker of the host
    runner): a DUT that calls abort() then ends the process at once, and the run is reported with its tick."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)   # FAILCRITICALERRORS, NOGPFAULTERRORBOX, NOOPENFILEERRORBOX
    except Exception:  # noqa: BLE001 - the run goes on without it
        pass


def _run_requested(out_dir: Path) -> int:
    """The process of a run: load the DUT as the request in ``out_dir`` says, and run the loop there."""
    from bms_core.evidence.suite import open_dut
    from bms_core.harness_a import DutConfig

    _quiet_crash_dialogs()
    request = json.loads((out_dir / REQUEST_NAME).read_text(encoding="utf-8"))
    _watch_parent(request.get("parent_pid"))
    profile = check_profile(request["profile"])
    config = DutConfig.from_flat(request["thresholds"], request["delays"])
    handle = open_dut(request["dll"], entry="caller", cfg=config, isolate=False, allow_unverified=request["allow_unverified"])
    problem = handle.problem.to_dict() if handle.problem is not None else None
    if problem is None and request.get("dll_sha256") and handle.sha256 != request["dll_sha256"]:
        problem = {"reason_code": DUT_RECORD_MISMATCH, "detail": {"checked": request["dll_sha256"], "loaded": handle.sha256},
                   "reason": "the DLL is not the file that was checked before the run (its SHA-256 changed)"}
    if problem is not None:                             # nothing was run
        for name, head in ((LOG_NAME, BASE_COLUMNS + ("logged_for_event",)), (EVENTS_NAME, EVENT_COLUMNS)):
            (out_dir / name).write_text(",".join(head) + "\n", encoding="utf-8", newline="")
        pack = QuasiStaticPack(profile.ns, profile.np, profile.cell_stage, profile.initial_soc, profile.temperature_c)
        record = build_record(profile, request["ts_s"], pack_model=pack.describe(profile, final=False), dut=request["dut"],
                              entries={"command": False, "telemetry": False, "report": False}, ticks=0, stopped_by=None,
                              problem=problem, wall_s=0.0, log={"rows": 0, "rows_for_events": 0, "event_rows_dropped": False},
                              events={"count": 0, "listed": 0, "by_signal": {}, "first": {}})
        (out_dir / RECORD_NAME).write_text(json.dumps(record, indent=2), encoding="utf-8", newline="\n")
        return 0
    limit = int(request.get("output_limit_bytes") or OUTPUT_LIMIT_BYTES)

    def bound_output(_simulated_s: float, _duration_s: float) -> None:
        """Once per simulated hour: when what this process printed passes the limit, its older part is removed."""
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            if os.fstat(1).st_size > limit:
                os.ftruncate(1, 0)
                os.lseek(1, 0, os.SEEK_SET)
                os.write(1, f"[output before this line was removed: more than {limit} bytes]\n".encode("ascii"))
        except (OSError, ValueError):
            pass

    box = BlackBox(out_dir / STATE_NAME, create=True)
    try:
        run_long(profile, handle.dll, config, out_dir, ts_s=request["ts_s"], dut=request["dut"], black_box=box,
                 progress=bound_output)
    finally:
        box.close()
    return 0


def main(argv: Optional[list] = None) -> int:
    """The command line of the process of one long run, ``python -m bms_core.long_run --run <folder>``; the launcher of
    the standalone bundle (bms_core/standalone.py) calls it for the same command."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) == 2 and argv[0] == "--run":
        return _run_requested(Path(argv[1]))
    print("this module runs one long run for bms_core.long_run.run_long_isolated; use: python -m bms_core long-run <profile>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
