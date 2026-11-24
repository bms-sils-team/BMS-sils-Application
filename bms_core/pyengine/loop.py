"""One closed-loop job in Python: the plant, the sensor faults and the firmware, tick by tick, and the files of the run.

The order of a tick is the one of the Simulink harness (bms_engine.build_harness, bms_engine.run_job):

1. the current of tick k: the request of the tick (+charge), its charge part times the charge enable and its discharge
   part times the discharge enable of tick k - 1 (the unit delays "CE delay" and "DE delay"; 1 at the start, 0 with
   ``pack.initial_fets`` "off"). With ``stimulus.charger`` (job/1, addition of 2026-11-24) the charge part is what a
   charger with that voltage setting gives for the states of the pack at the tick (bms_core/pyengine/charger.py): the
   request at most, less when its voltage limits it. A charger can be there for a part of the run only; in a tick
   without one the charge part is the request. The MATLAB engine has no such charger. That is the current of the
   FET path. With ``pack.board_current_a`` (job/1, sixth addition of 2026-11-24) the pack current, what leaves the
   cells, is that current less what the board of the pack draws while the firmware of the tick before held its
   supply (bms_core/pyengine/board.py); without the key the two are the same number;
2. the plant with the pack current at t_k: the group voltages (the current of the tick is already in them);
3. the DUT inputs: the largest and the smallest group voltage, the pack current and the temperature of the job's
   profile (or the synthetic profiles of a job in synthetic mode), each through its fault injector, logged as doubles,
   and handed to the firmware as float32;
4. the firmware tick (stepper.Firmware);
5. the plant advances to the next tick with the pack current of tick k.

The run writes the files of bms_engine.run_job: signals.csv (the tick log), telemetry.csv, commands.csv and report.csv
(for the entries the job names), plant.csv (the group voltages, the pack current ``i_pack_a`` and the current of the
FET path ``i_cmd_a`` on a grid of ts / 2, i.e. 0.05 s for the 0.1 s tick; with ``pack.thermal`` also every cell
temperature and the air), live.csv for a run in pieces, and
result.json, with the facts of this engine in ``kernel`` and ``solver``. A run in pieces also takes a change between
two pieces (``_Live``), with every state kept: what asks the pack for current from the next tick on, or a fault
switch that goes on or off (NaN: every DUT input is NaN; HOST LOST, BUTTON, SHUTDOWN REQ: their command is forced
whatever the schedule of the job says, and the schedule holds again when the switch goes off).
The heat model (bms_core/pyengine/thermal.py)
advances with the losses the group solver counts; the firmware's temperature then comes from it. A job that wants
coverage (``sim.coverage``) gets the ``coverage`` block of bms_core/pyengine/coverage.py: LLVM coverage when the DLL
was built with clang for coverage, else the reason why there is none.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

from . import KERNEL_NAME, KERNEL_VERSION, kernel_sources_sha256
from .cells import CellError, load_cell
from .board import BoardError, board_profile, holds_supply
from .charger import ChargerError, ChargerSchedule
from .coverage import measure as measure_coverage
from .csvout import write_table
from .faults import injectors
from .grid import colon, hold_profile, sub_grid
from .pack import DT_MAX_S, Pack, PackError, job_matrix
from .stepper import BUS_ENTRY, Firmware, FirmwareError
from .thermal import LOSSES, HeatError, HeatModel

ROOT = Path(__file__).resolve().parents[2]
HEAT_LOSSES = "r0_rc"            # the losses that heat a cell (thermal.LOSSES); chosen against the MATLAB runs
CHANNELS = ("cov", "cuv", "occ", "ocd", "ot", "ut")
TELEMETRY_NAMES = ("fw_max_group_voltage_v", "fw_min_group_voltage_v", "fw_pack_current_a", "fw_temperature_c",
                   "fw_soc_pct", "fw_status", "fw_supply_hold", "fw_spare")
COMMAND_NAMES = ("charge_request", "discharge_request", "shutdown_request", "charger_present", "button", "fault_reset",
                 "heartbeat", "heater_request", "fan_request", "balancing_request", "spare_10", "spare_11", "spare_12",
                 "spare_13", "spare_14", "spare_15")
VALUE_NONE = -1.0e30
COMMAND_DEFAULTS = (1, 1, 0, 0, 0, 0, 1, 0, 0, 0) + (VALUE_NONE,) * 6
REPORT_NAMES = ("charge_voltage_v", "charge_current_a", "charge_limit_a", "discharge_limit_a", "alive_counter",
                "fault_pin", "power_mode", "heater_drive", "fan_drive", "balancing_active", "spare_10", "spare_11",
                "spare_12", "spare_13", "spare_14", "spare_15")
NONE_BELOW = -1.0e29
OPTIONAL_ENTRIES = ("reset_entry", "telemetry_entry", "command_entry", "report_entry")


def bus_lost_mask(windows, tgrid: np.ndarray) -> np.ndarray:
    """By tick: whether the bus between the host MCU and its IC is lost. ``windows`` are (from_s, until_s or None)
    pairs (bms_core.scenarios.bus_lost_windows). A window holds from the first tick at or after from_s to the last tick
    before until_s, and to the end of the run without one: as a breakpoint of a profile does (hold_profile)."""
    mask = np.zeros(len(tgrid), dtype=bool)
    for a, b in windows:
        mask |= (tgrid >= a) if b is None else ((tgrid >= a) & (tgrid < b))
    return mask


class EngineError(RuntimeError):
    """A job this engine does not run; ``error_class`` as bms_engine.run_job classifies its errors."""

    def __init__(self, identifier: str, message: str, error_class: str = "engine_error"):
        super().__init__(message)
        self.identifier, self.error_class = identifier, error_class


def _abs(paths) -> list[Path]:
    out = []
    for p in ([paths] if isinstance(paths, str) else list(paths or [])):
        q = Path(str(p))
        out.append(q if q.is_absolute() else (ROOT / q))
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dut_identity(job: dict) -> dict:
    """result.json ``dut``: entry, sources (absolute), sources_sha256 (one SHA-256 over the source bytes in order, as
    bms_engine.sha256_files), include_dirs, dut_key and its SHA-256, the files with their SHA-256, and the optional
    entries the job names. Raises EngineError(dut_missing_source) for a file or folder that does not exist."""
    dut = job["dut"]
    sources, incs = _abs(dut.get("sources")), _abs(dut.get("include_dirs"))
    for p in sources:
        if not p.is_file():
            raise EngineError("bms_pyengine:missingSource", f"DUT source not found: {p}", "dut_missing_source")
    for p in incs:
        if not p.is_dir():
            raise EngineError("bms_pyengine:missingSource", f"DUT include folder not found: {p}", "dut_missing_source")
    combined = hashlib.sha256()
    files = []
    for p in sources:
        b = p.read_bytes()
        combined.update(b)
        files.append({"path": str(p), "sha256": _sha(b)})
    headers = [{"path": str(h), "sha256": _sha(h.read_bytes())} for d in incs for h in sorted(d.glob("*.h"))]
    ident = json.dumps({"entry": dut["entry"], "sources": [f["sha256"] for f in files],
                        "headers": [h["sha256"] for h in headers]}, sort_keys=True).encode("utf-8")
    key_sha = _sha(ident)
    out = {"entry": str(dut["entry"]), "sources": [str(p) for p in sources], "sources_sha256": combined.hexdigest(),
           "include_dirs": [str(p) for p in incs], "dut_key": key_sha[:8], "dut_key_sha256": key_sha,
           "source_files": files, "headers": headers}
    for name in OPTIONAL_ENTRIES:
        if dut.get(name):
            out[name] = str(dut[name])
    return out


def _env(toolchain: str) -> dict:
    return {"python": sys.version.split()[0], "numpy": np.__version__, "host": platform.node(),
            "os": f"{platform.system()} {platform.release()} {platform.version()}", "compiler": toolchain,
            "captured_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def _write_result(out_dir: Path, result: dict) -> None:
    (out_dir / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")


def _json_safe(x):
    if isinstance(x, float) and (x != x or x in (float("inf"), float("-inf"))):
        return None
    if isinstance(x, dict):
        return {k: _json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_safe(v) for v in x]
    return x


def _live_number(v) -> str:
    """live.csv numbers as run_job writes them (%.10g; NaN)."""
    if isinstance(v, int):
        return str(v)
    if v != v:
        return "NaN"
    return format(float(v), ".10g")


class _Live:
    """A run in pieces (bms_engine.run_job live): rows appended to live.csv after every piece, stop.request looked for,
    the clock paced.

    Between two pieces this engine also looks for a change of the run (``change.request`` in the run folder, written
    by the page that shows the run; bms_core/adapters/live.py): ``{"seq": N, "source": {...}}``, the source that asks
    the pack for current from the next tick on (bms_core/scenarios.py:source_change), or ``{"seq": N, "switch":
    {"name": ..., "on": true | false}}``, a fault switch (switch_change). Every request is answered with one line of
    ``change.applied``: the tick from which it holds, or the sentence that says why it changed nothing. The changes
    that were applied are in result.json (``live.changes``)."""

    def __init__(self, out_dir: Path, live: dict, ts: float, ns: int, has_cells: bool = False):
        self.path = out_dir / "live.csv"
        self.stop_file = out_dir / "stop.request"
        chunk = float(live.get("chunk_s", 1.0) or 1.0)
        self.ticks_per_piece = max(1, int(round(chunk / ts)))
        self.chunk_s = self.ticks_per_piece * ts
        self.pace = float(live.get("pace", 0.0) or 0.0)
        self.pieces = 0
        self.t0 = time.perf_counter()
        self.ns = ns
        self.ts = ts
        self.change_file = out_dir / "change.request"
        self.applied_file = out_dir / "change.applied"
        self.change_seen: Optional[bytes] = None    # the request this run has answered, as it was written
        self.change_seq = 0                          # and its number: a later request has a larger one
        self.changes: list = []                      # the changes that were applied, for result.json
        # the columns of bms_engine.run_job append_live (LF line ends, %.10g)
        cols = (["t", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "charge_enable",
                 "discharge_enable", "fault_mask"] + [f"v_group_{k + 1}" for k in range(ns)] + ["i_pack_a", "i_cmd_a"]
                + (["temp_cell_max_c", "temp_cell_min_c"] if has_cells else []))
        self.path.write_bytes((",".join(cols) + "\n").encode("ascii"))

    def piece(self, rows: list, t_end: float, may_stop: bool) -> bool:
        """Append the rows of one piece (the ticks up to and including the pause at ``t_end``); True when a stop request
        ends the run there (run_job simulate_live: the file is there and, when it holds a number, t_end has reached
        it). Then the clock is paced, as run_job does after the stop check."""
        with self.path.open("ab") as fh:
            fh.write("".join(",".join(_live_number(v) for v in r) + "\n" for r in rows).encode("ascii"))
        self.pieces += 1
        if may_stop and self.stop_file.is_file():
            try:
                txt = self.stop_file.read_text(encoding="utf-8").strip()
                not_before = float(txt) if txt else float("nan")
            except (OSError, ValueError):
                not_before = float("nan")
            if not_before != not_before or t_end >= not_before - 1e-9:
                return True
        if self.pace > 0:
            wait = self.t0 + t_end / self.pace - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
        return False

    def change_request(self) -> Optional[dict]:
        """A request for a change that this run has not answered yet, as it was written (None: there is none). A file
        that holds no JSON object is a request too (an empty one), so that it gets its answer."""
        try:
            raw = self.change_file.read_bytes()
        except OSError:
            return None
        if raw == self.change_seen:
            return None
        self.change_seen = raw
        try:
            asked = json.loads(raw.decode("utf-8-sig"))
        except ValueError:
            asked = None
        return asked if isinstance(asked, dict) else {}

    def answer(self, seq, tick: int, change: Optional[dict], reason: str = "") -> None:
        """One line of change.applied for the request ``seq``: applied from ``tick`` on (``change``: what holds from
        there), or refused with ``reason`` (nothing changed)."""
        line = {"seq": seq, "accepted": change is not None, "tick": int(tick), "t_s": round(tick * self.ts, 9)}
        if change is not None:
            line.update(change)
            self.changes.append({k: v for k, v in line.items() if k != "accepted"})
        else:
            line["reason"] = str(reason)
        with self.applied_file.open("ab") as fh:
            fh.write((json.dumps(line, allow_nan=False) + "\n").encode("utf-8"))


def run_job_file(job_file: Path, out_dir: Path, dll_path: Path, *, toolchain: str = "msvc",
                 noise_override: Optional[dict] = None, live: Optional[dict] = None,
                 dt_max: float = DT_MAX_S, heat_losses: str = HEAT_LOSSES) -> dict:
    """Run the job in this process and write the files of the run into ``out_dir``; returns result.json."""
    t_wall = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    job = json.loads(Path(job_file).read_text(encoding="utf-8-sig"))
    result: dict = {"job_id": str(job.get("id", "")), "engine_status": "error", "error": "", "error_class": "",
                    "error_reason": ""}
    warnings: list = []
    try:
        result["dut"] = dut_identity(job)
        pk = job["pack"]
        ns, np_ = int(pk["ns"]), int(pk["np"])
        st = job["stimulus"]
        ts, stop_time = float(st["ts_s"]), float(st["stop_time_s"])
        heat = None
        if pk.get("thermal") and str((pk["thermal"] or {}).get("model") or "none") != "none":
            try:
                heat = HeatModel(pk["thermal"], ns, np_, float(pk["temperature_c"]), losses=heat_losses)
            except HeatError as e:
                raise EngineError("bms_pyengine:thermal", str(e)) from None
            warnings.extend(heat.warnings)
        stage = str(pk.get("cell_stage") or "S0")
        try:
            cell = load_cell(stage, _abs([pk["cell_file"]])[0] if pk.get("cell_file") else None)
        except CellError as e:
            raise EngineError("bms_pyengine:cellParams", str(e)) from None
        soc = job_matrix(pk["initial_soc"], ns, np_, "initial_soc")
        dev = {}
        for f in ("capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct"):
            v = (pk.get("deviation") or {}).get(f)
            dev[f] = np.zeros((ns, np_)) if v is None or (isinstance(v, list) and not v) else job_matrix(v, ns, np_, f)
        if not (np.all(dev["rc_pct"] > -100) and np.all(dev["tau_pct"] > -100)):
            raise EngineError("bms_pyengine:deviation", "rc_pct and tau_pct must be > -100 (RC resistances and time "
                              "constants stay positive)")
        hyst0 = np.full((ns, np_), cell.hyst_initial_state)
        if pk.get("initial_hysteresis_state") is not None:
            hyst0 = job_matrix(pk["initial_hysteresis_state"], ns, np_, "initial_hysteresis_state")
            if not cell.has_hysteresis:
                result["pack_initial_hysteresis_state_ignored"] = True
                warnings.append(f"pack.initial_hysteresis_state is given, but stage {stage} has no hysteresis model "
                                f"(hysteresis.model none): the state has no effect on the cell voltage and is ignored.")
        if np.any(np.abs(hyst0) > 1):
            raise EngineError("bms_pyengine:hysteresis", "initial hysteresis state must be in [-1, 1]")
        initial_fets = str(pk.get("initial_fets") or "on")
        if initial_fets not in ("on", "off"):
            raise EngineError("bms_pyengine:initialFets", f"pack.initial_fets '{initial_fets}' is unknown (on | off)")
        if initial_fets == "off":
            result["pack_initial_fets"] = "off"

        # ---- profiles on the tick grid
        tgrid = colon(0.0, ts, stop_time)
        n = tgrid.size
        if st.get("temperature") and "t" in st["temperature"]:
            temp = hold_profile(st["temperature"]["t"], st["temperature"]["c"], tgrid)
        else:
            temp = np.full(n, float(pk["temperature_c"]))
        mode = str(st.get("mode", "plant"))
        if mode == "plant":
            req = hold_profile(st["request"]["t"], st["request"]["i_a"], tgrid)
            syn = None
        elif mode == "synthetic":
            req = np.zeros(n)
            s = st["synthetic"]
            syn = {name: hold_profile(s["t"], s[name], tgrid) for name in ("vmax", "vmin", "i", "temp")}
        else:
            raise EngineError("bms_pyengine:mode", f"stimulus.mode '{mode}' is unknown (plant | synthetic)")
        chargers = None                          # the chargers of the run by tick; None for a run without one
        if st.get("charger") is not None:        # a charger with a voltage setting: the charge current is its current
            if mode != "plant":
                raise EngineError("bms_pyengine:charger", "stimulus.charger needs the mode 'plant': a charger gives the "
                                  "requested current of the pack, and a synthetic run has none")
            try:
                chargers = ChargerSchedule(st["charger"], ns, ts, tgrid)
            except ChargerError as e:
                raise EngineError("bms_pyengine:charger", str(e)) from None
        dut = job["dut"]
        has_command, has_telemetry, has_report = (bool(dut.get("command_entry")), bool(dut.get("telemetry_entry")),
                                                  bool(dut.get("report_entry")))
        cmd = None
        if has_command:
            cmd = np.tile(np.asarray(COMMAND_DEFAULTS, dtype=float), (n, 1))
            sc = st.get("commands")
            if sc:
                if "t" not in sc or not isinstance(sc.get("values"), dict):
                    raise EngineError("bms_pyengine:commands", "stimulus.commands needs t and values")
                for name, values in sc["values"].items():
                    if name not in COMMAND_NAMES:
                        raise EngineError("bms_pyengine:commands", f"stimulus.commands names '{name}', which is no command")
                    cmd[:, COMMAND_NAMES.index(name)] = hold_profile(sc["t"], values, tgrid)
        inj, noise_notes = injectors(job.get("faults") or [], n, noise_override)
        board = None                             # by tick: what the board of the pack draws from the cells, A
        if pk.get("board_current_a") is not None:
            try:
                board = board_profile(pk["board_current_a"], tgrid)
            except BoardError as e:
                raise EngineError("bms_pyengine:boardCurrent", str(e)) from None
        bus_lost = None                          # by tick: the bus between the host MCU and its IC is lost
        if st.get("bus_lost") is not None:
            from bms_core.scenarios import bus_lost_windows
            try:
                bus_lost = bus_lost_mask(bus_lost_windows(st["bus_lost"]), tgrid)
            except ValueError as e:
                raise EngineError("bms_pyengine:busLost", f"stimulus.{e}") from None

        # ---- firmware and plant
        try:
            fw = Firmware(Path(dll_path), entry=dut["entry"], thresholds=dut["params"]["thresholds"],
                          delays=dut["params"]["delays"], reset_entry=dut.get("reset_entry"),
                          telemetry_entry=dut.get("telemetry_entry"), command_entry=dut.get("command_entry"),
                          report_entry=dut.get("report_entry"))
        except FirmwareError as e:
            raise EngineError("bms_pyengine:dutInterface", str(e), "dut_interface") from None
        want_coverage = bool((job.get("sim") or {}).get("coverage"))
        if want_coverage:
            fw.coverage_start()                  # before the reset entry, which is code of the firmware too
        fw.reset()
        if bus_lost is not None and bus_lost.any() and not fw.has_bus:
            raise EngineError("bms_pyengine:busLost", "stimulus.bus_lost takes the bus between a host MCU and its IC "
                              f"away, and this DUT has no such bus that the platform can take away (its DLL does not "
                              f"export {BUS_ENTRY}, dut/interface/bms_dut_v2_bus.h)", "dut_interface")
        fw.bus_lost(False)                       # a run starts with the bus there; nothing for a DUT without the entry
        try:
            plant = Pack(cell, ns, np_, soc0=soc, hyst0=hyst0, deviation=dev,
                         temperature_k=float(pk["temperature_c"]) + 273.15, dt_max=dt_max)
        except PackError as e:
            raise EngineError("bms_pyengine:pack", str(e)) from None
        m = sub_grid(ts)
        h = ts / m
        if heat is not None:
            plant.track_heat(heat.losses)
        ce_prev = de_prev = 0 if initial_fets == "off" else 1
        live_run = _Live(out_dir, live, ts, ns, has_cells=heat is not None) if live else None
        sig_rows, tlm_rows, cmd_rows, rpt_rows, plant_rows, live_rows = [], [], [], [], [], []
        span = {"min": None, "max": None}

        def plant_row(t_row: float, vg_row, i_row: float, i_fet: float) -> None:
            row = [t_row, *[float(v) for v in vg_row], i_row, i_fet]       # the pack current, the current of the FET path
            if heat is not None:
                cells = heat.cells_c()
                lo, hi = min(cells), max(cells)
                span["min"] = lo if span["min"] is None else min(span["min"], lo)
                span["max"] = hi if span["max"] is None else max(span["max"], hi)
                row += [*cells, heat.air_c(t_row)]
            plant_rows.append(row)

        def take_change(k: int) -> None:
            """A run in pieces, at the end of the piece that ends with tick k: a change the page asks for is applied
            from tick k + 1 on and answered with that tick. A request that cannot be applied changes nothing and is
            answered with the reason."""
            nonlocal chargers, no_data, board, bus_lost, bus_plan
            asked = live_run.change_request()
            if asked is None:
                return
            from bms_core.scenarios import (BUS_SWITCH, STRIP_SWITCHES, SWITCHES, source_change, source_command,
                                            source_request_a, switch_change)

            seq, first = asked.get("seq"), k + 1
            try:
                if isinstance(seq, bool) or not isinstance(seq, int) or seq <= live_run.change_seq:
                    seq_given, seq = seq, None
                    raise ValueError(f"the request needs a whole number seq above {live_run.change_seq} (the requests of "
                                     f"a run are numbered upwards), not {seq_given!r}")
                live_run.change_seq = seq
                unknown = sorted(str(key) for key in asked if key not in ("seq", "source", "switch", "board_current_a"))
                if unknown:
                    raise ValueError(f"the request names {', '.join(unknown)}; it holds seq and one of source, switch and "
                                     f"board_current_a")
                if sum(key in asked for key in ("source", "switch", "board_current_a")) > 1:
                    raise ValueError("the request holds more than one of source, switch and board_current_a; a request "
                                     "is one change")
                if "board_current_a" in asked:
                    amps = asked["board_current_a"]
                    if isinstance(amps, bool) or not isinstance(amps, (int, float)) or not np.isfinite(amps) or amps < 0:
                        raise ValueError(f"board_current_a must be a number of amperes at or above 0, not {amps!r}")
                    if board is None:
                        board = np.zeros(n)
                    board[first:] = float(amps)
                    live_run.answer(seq, first, {"board_current_a": float(amps)})
                    return
                if "switch" in asked:
                    switch = switch_change(asked["switch"])
                    label = STRIP_SWITCHES[switch["name"]]
                    _, command, value = SWITCHES.get(switch["name"], (label, None, None))
                    if switch["on"] == (switch["name"] in switches_on):
                        raise ValueError(f"{label} is {'on already' if switch['on'] else 'not on'}")
                    if switch["name"] == BUS_SWITCH:  # the host MCU does not reach its IC; the IC itself goes on
                        if not fw.has_bus:
                            raise ValueError(f"the DUT of this run has no bus between a host MCU and its IC that the "
                                             f"platform can take away (its DLL does not export {BUS_ENTRY}), so {label} "
                                             f"cannot be switched")
                        if bus_lost is None:
                            bus_lost = np.zeros(n, dtype=bool)
                        if bus_plan is None:         # what the job itself says about the bus
                            bus_plan = bus_lost.copy()
                        bus_lost[first:] = True if switch["on"] else bus_plan[first:]
                    elif command is None:            # NaN: the measurement is not valid while it is on
                        if no_data is None:
                            no_data = np.zeros(n, dtype=bool)
                        no_data[first:] = switch["on"]
                    else:
                        if cmd is None:
                            raise ValueError(f"the firmware of this run has no command entry, so {label} (the command "
                                             f"{command}) cannot reach it")
                        column = COMMAND_NAMES.index(command)
                        if column not in cmd_plan:   # what the schedule of the job says for this command
                            cmd_plan[column] = cmd[:, column].copy()
                        cmd[first:, column] = value if switch["on"] else cmd_plan[column][first:]
                    (switches_on.add if switch["on"] else switches_on.discard)(switch["name"])
                    live_run.answer(seq, first, {"switch": switch})
                    return
                if mode != "plant":
                    raise ValueError("this run is in the mode synthetic: it asks the pack for no current, so it has no "
                                     "source to change")
                source = source_change(asked.get("source"))
                if source["kind"] == "charger" and pk.get("regeneration"):
                    raise ValueError("the pack of this run declares a source that does not stop by itself "
                                     "(pack.regeneration); a charger, which does, cannot be connected in the same run")
                if source.get("tell_firmware") and cmd is None:
                    raise ValueError("the firmware of this run has no command entry, so it cannot be told that a charger "
                                     "is connected: send the charger without tell_firmware")
                declared = ({key: source[key] for key in ("group_voltage_v", "cutoff_a") if key in source}
                            if source["kind"] == "charger" else None)
                if declared is not None or chargers is not None:
                    if chargers is None:
                        chargers = ChargerSchedule(None, ns, ts, tgrid)
                    chargers.change(first, declared)
            except ValueError as e:              # ChargerError is one: nothing was changed
                live_run.answer(seq, first, None, str(e))
                return
            req[first:] = source_request_a(source)
            if cmd is not None:
                cmd[first:, COMMAND_NAMES.index("charger_present")] = source_command(source)
            live_run.answer(seq, first, {"source": source})

        hold_prev = True                         # the firmware held its supply in the tick before (the board draws)
        board_ticks, board_as, board_last = 0, 0.0, None
        no_data = None                           # by tick: NaN is switched on (a run in pieces, take_change)
        bus_plan = None                          # the bus by tick as the job has it, once a switch has changed it
        bus_now, bus_ticks = False, 0            # the level the DUT has, and the ticks that ran with the bus lost
        switches_on: set = set()
        cmd_plan: dict = {}                      # the schedule of the job for a command a switch has forced
        t_sim = time.perf_counter()
        last = n - 1
        for k in range(n):
            t = k * ts
            i_req = float(req[k])
            charger = None if chargers is None else chargers.by_tick[k]
            if charger is None:
                i_cmd = max(i_req, 0.0) * ce_prev + min(i_req, 0.0) * de_prev
            else:
                try:
                    i_charge = charger.current(i_req, plant, ce_prev != 0, k)
                except ChargerError as e:
                    raise EngineError("bms_pyengine:charger", f"tick {k}: {e}") from None
                i_cmd = i_charge * ce_prev + min(i_req, 0.0) * de_prev
            i_pack = i_cmd                       # what leaves the cells; with a board that draws, less its current
            if board is not None and hold_prev and board[k] > 0.0:
                i_pack = i_cmd - float(board[k]) + 0.0
                board_ticks, board_as, board_last = board_ticks + 1, board_as + float(board[k]) * ts, k
            vg, _ic, _s = plant.group_out(i_pack)
            plant_row(t, vg, i_pack, i_cmd)
            if syn is None:
                t_dut = float(temp[k]) if heat is None else heat.dut_temperature_c(float(temp[k]))
                raw = (float(np.max(vg)), float(np.min(vg)), i_pack, t_dut)
            else:
                raw = (float(syn["vmax"][k]), float(syn["vmin"][k]), float(syn["i"][k]), float(syn["temp"][k]))
            x = [inj[s](raw[j], t, k) for j, s in enumerate(("vmax", "vmin", "i", "temp"))]
            if no_data is not None and no_data[k]:
                x = [float("nan")] * 4          # NaN is on: it has the last word over every fault of the job
            f32 = [float(np.float32(v)) for v in x]
            commands = None
            if has_command:
                commands = [float(np.float32(v)) for v in cmd[k]]
                cmd_rows.append([t, *[float("nan") if v < NONE_BELOW else float(v) for v in cmd[k]]])
            if bus_lost is not None and bool(bus_lost[k]) != bus_now:
                bus_now = bool(bus_lost[k])
                fw.bus_lost(bus_now)             # before the entries of the tick: its transfers fail, or work again
            bus_ticks += bus_now
            fw.tick(*f32, commands=commands)
            trip = [int(fw.tripped_out[i]) for i in range(6)]
            cnt = [int(fw.count_out[i]) for i in range(6)]
            ce, de, mask = int(fw.ce.value), int(fw.de.value), int(fw.mask.value)
            sig_rows.append([t, *x, fw.status, *trip, ce, de, mask, *cnt])
            if has_telemetry:
                tlm_rows.append([t, *[float("nan") if v < NONE_BELOW else float(v) for v in fw.telemetry_buffer]])
            if has_report:
                rpt_rows.append([t, *[float("nan") if v < NONE_BELOW else float(v) for v in fw.report_buffer]])
            if live_run is not None:
                lrow = [t, *x, ce, de, mask, *[float(v) for v in vg], i_pack, i_cmd]
                if heat is not None:
                    cells = heat.cells_c()
                    lrow += [max(cells), min(cells)]
                live_rows.append(lrow)
                if (k > 0 and k % live_run.ticks_per_piece == 0) or k == n - 1:
                    stop_here = live_run.piece(live_rows, t, may_stop=k < n - 1)
                    live_rows = []
                    if stop_here:
                        last = k
                        break
                    if k < n - 1:
                        take_change(k)
            ce_prev, de_prev = ce, de
            if has_telemetry:                    # a firmware without the telemetry entry holds its supply always
                hold_prev = holds_supply(float(fw.telemetry_buffer[TELEMETRY_NAMES.index("fw_supply_hold")]))
            if k < last:
                for j in range(1, m + 1):
                    plant.advance(i_pack, h)
                    if heat is not None:
                        heat.advance(plant.take_heat() / h, h, t + (j - 1) * h)
                    if j < m:
                        vg2, _, _ = plant.group_out(i_pack)
                        plant_row(t + j * h, vg2, i_pack, i_cmd)
        sim_wall = time.perf_counter() - t_sim
        stop_time = last * ts if live_run is not None and last < n - 1 else stop_time

        # ---- files
        write_table(out_dir / "signals.csv",
                    ["t", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "status"]
                    + [f"trip_{c}" for c in CHANNELS] + ["charge_enable", "discharge_enable", "fault_mask"]
                    + [f"count_{c}" for c in CHANNELS], sig_rows)
        if has_telemetry:
            write_table(out_dir / "telemetry.csv", ["t", *TELEMETRY_NAMES], tlm_rows)
        if has_command:
            write_table(out_dir / "commands.csv", ["t", *[f"cmd_{c}" for c in COMMAND_NAMES]], cmd_rows)
        if has_report:
            write_table(out_dir / "report.csv", ["t", *[f"rpt_{c}" for c in REPORT_NAMES]], rpt_rows)
        plant_cols = ["t", *[f"v_group_{k + 1}" for k in range(ns)], "i_pack_a", "i_cmd_a"]
        if heat is not None:
            plant_cols += [f"temp_cell_{k}_{j}_c" for k in range(1, ns + 1) for j in range(1, np_ + 1)] + ["temp_amb_c"]
        write_table(out_dir / "plant.csv", plant_cols, plant_rows)

        src_sha = kernel_sources_sha256()
        result.update({"engine_status": "ok",
                       "model": f"bms_pyengine_{ns}s{np_}p_{result['dut']['dut_key']}",
                       "model_file": str(Path(__file__).resolve().parent),
                       "model_sha256": src_sha, "harness_built": False})
        result.update(cell.result_facts())
        result["pack_library"] = f"bms_pyengine_{'thermal_' if heat is not None else ''}pack_{np_}p_rc2h"
        if heat is not None:
            result["pack_thermal"] = heat.facts(span["min"], span["max"])
        result.update({"ticks": len(sig_rows), "ts_s": ts, "stop_time_s": stop_time,
                       "solver": {"name": KERNEL_NAME, "max_step_s": dt_max},
                       "sim_wall_s": sim_wall, "wall_s": time.perf_counter() - t_wall, "env": _env(toolchain)})
        artifacts = {"signals_csv": "signals.csv", "plant_csv": "plant.csv"}
        if has_telemetry:
            artifacts["telemetry_csv"] = "telemetry.csv"
        if has_command:
            artifacts["commands_csv"] = "commands.csv"
        if has_report:
            artifacts["report_csv"] = "report.csv"
        result["artifacts"] = artifacts
        result["kernel"] = {"name": KERNEL_NAME, "version": KERNEL_VERSION, "sources_sha256": src_sha,
                            "dut_dll": {"path": str(dll_path), "sha256": fw.sha256, "toolchain": toolchain},
                            "noise": noise_notes, "heat_losses": LOSSES[heat.losses] if heat is not None else None}
        if board is not None:                    # only for a run with a board current: every other result keeps its keys
            result["kernel"]["board"] = {"ticks": board_ticks, "charge_ah": board_as / 3600.0,
                                         "until_s": None if board_last is None else round(board_last * ts, 9)}
        if bus_ticks:                            # only for a run in which the bus was lost: every other result keeps its keys
            result["kernel"]["bus_lost"] = {"entry": BUS_ENTRY, "ticks": int(bus_ticks)}
        if chargers is not None and chargers.windows:    # only for a run in which a charger was there: every other result keeps its keys
            result["kernel"]["charger"] = chargers.facts()
        if live_run is not None:
            result["live"] = {"chunk_s": live_run.chunk_s, "pace": live_run.pace, "pieces": live_run.pieces,
                              "stop_time_requested_s": float(st["stop_time_s"]), "stopped_on_request": last < n - 1}
            if live_run.changes:                 # only for a run that was changed while it went on
                result["live"]["changes"] = live_run.changes
        if want_coverage:
            result["coverage"] = measure_coverage(fw, Path(dll_path), out_dir, result["dut"]["sources"], toolchain)
    except EngineError as e:
        result.update({"engine_status": "error", "error": str(e), "error_identifier": e.identifier,
                       "error_report": traceback.format_exc(), "error_class": e.error_class, "error_reason": str(e)})
        result["wall_s"] = time.perf_counter() - t_wall
    except Exception as e:  # noqa: BLE001 - job content or engine fault: recorded as engine_error, never raised
        result.update({"engine_status": "error", "error": f"{type(e).__name__}: {e}",
                       "error_identifier": f"bms_pyengine:{type(e).__name__}", "error_report": traceback.format_exc(),
                       "error_class": "engine_error", "error_reason": f"{type(e).__name__}: {e}"})
        result["wall_s"] = time.perf_counter() - t_wall
    if warnings:
        result["warnings"] = warnings
    result = _json_safe(result)
    _write_result(out_dir, result)
    return result
