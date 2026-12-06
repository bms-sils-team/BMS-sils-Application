"""Tier B: run a closed-loop scenario through MATLAB and judge the exported logs.

Flow: ScenarioSpec (tier B) + DUT descriptor + DUT params -> pre-flight of the DUT (every
descriptor file on disk, host compile check through bms_core.dut_build) -> job.json -> MATLAB
bms_engine.run_job (batch or engine adapter) -> signals.csv / plant.csv / result.json ->
oracle (requirement applicability, tick checks at Tier B tolerance, reference trace, physical
cutoff, outcome bounds, plant validity gate on the outcome bounds only) -> run record (with the
run's plant envelope and the applicability of every verified requirement as run information).
MATLAB never judges.

Failure semantics (docs/capability_status.md, gap G3). A problem of the DUT build or interface
is never a FAIL and never a PASS: the run is INCONCLUSIVE with one CHK-DUT check whose reason
code is DUT_MISSING_SOURCE (a descriptor file is not on disk), DUT_BUILD_FAILED (the DUT does not
compile: host compile check or Simulink custom-code build; or its interface cannot be verified
because there is no host C compiler and the DUT is not a shipped example), DUT_INTERFACE (the
entry is missing, is not the v2 entry, or its signature does not match the v2 contract) or
DUT_RUNTIME (the host-built DUT did not return from a short smoke run in a worker process: it
ended the process or looped). The pre-flight finds these in seconds, without starting MATLAB;
the engine's classification of its own errors (``error_class`` in result.json:
``dut_build_failed``, ``dut_interface``) maps to the same codes. run_record.json is written in
every case.

Safety layer (design 4.5 T2, decision D-20, critique C5; each only when its input is given, so a run of a set
without these rows and without these arguments is judged and recorded as before): a verified trip row that carries
``reaction_budget`` also gets CHK-REACTION-BUDGET in its Tier B form (the plant shows the cut). A run that carries a
settings record (``settings``) lists the setting rows of its tier beside the DUT's checks (results.setting_checks)
and judges the hazard-limit rows REQ-COV-SAFE-01 and REQ-CUV-SAFE-01 of its requirement set on plant.csv with
CHK-OUTCOME-BOUND, plant-gated (results.hazard_limit_checks; hazard_limit_checks), whatever the scenario verifies:
a true group voltage beyond a hazard limit is FAIL whatever the thresholds of the setup table (D-20(5)).
results.checks and results.verdict stay the DUT's.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

import numpy as np

from bms_core import __version__
from bms_core.dut_build import COMMAND_NAMES
from bms_core.evidence.suite import (DUT_BUILD_FAILED, DUT_INTERFACE, DUT_MISSING_SOURCE, DUT_RUNTIME, ENTRY_V2, DutProblem,
                                     command_response_check, designed_outcome_met, dut_problem_check, reconcile,
                                     run_record_blocks, trace_checks)
from bms_core.harness_a.dll_runner import COMMAND_DEFAULT_OF, command_onset, given_commands
from bms_core.oracle import INCONCLUSIVE, aggregate, evaluate_trip_requirement
from bms_core.oracle.applicability import (RunConditions, applicability_record, assess, assess_requirement, board_current_of,
                                           body_diode_of, fets_in_parallel,
                                           judged_until_tick, not_applicable_check, regeneration_declared, regeneration_of,
                                           responses_of,
                                           startup_condition, startup_of, tier_b_conditions)
from bms_core.oracle.body_diode import body_diode_check, body_diode_limit, fet_arrangement
from bms_core.oracle.board import board_current
from bms_core.oracle.charger import charger_setting
from bms_core.oracle.checks import CheckResult, SignalLog, evaluate_fail_safe_requirement
from bms_core.oracle.physical import evaluate_outcome_bound, evaluate_physical_cutoff, load_plant_csv
from bms_core.oracle.plant_validity import envelope_summary, evaluate_plant_validity, gate_plant_dependent
from bms_core.oracle.refused_charge import refused_charge_check, regeneration_limit
from bms_core.oracle.responses import response_plan, response_rules, uncovered_commands
from bms_core.oracle.safety_checks import evaluate_reaction_budget
from bms_core.requirements import RequirementSet, oracle_view
from bms_core.scenarios import ScenarioSpec, bus_lost_form, bus_lost_windows, stopped_at, with_changes

ROOT = Path(__file__).resolve().parents[1]
HARNESS_SIGNAL = {"max_group_voltage_v": "vmax", "min_group_voltage_v": "vmin", "pack_current_a": "i", "temperature_c": "temp"}
HARNESS_FAULT = {"offset": "offset", "noise": "noise", "frozen": "frozen", "dropout_nan": "nan_dropout", "quantize": "quantize"}
# cell_stage None = the shipped stage (engine/plant/shipped_stage.json, fallback S3), resolved per job.
# Job deviation contract: capacity_pct, r0_pct, ocv_pct, rc_pct (every RC resistance), tau_pct (every RC
# time constant); each a scalar or an Ns x Np matrix of percent deviations.
DEFAULT_PACK = {"ns": 3, "np": 4, "cell_stage": None, "initial_soc": 0.5, "temperature_c": 25.0,
                "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}}
# result.json error classes written by bms_engine.run_job for DUT problems ("engine_error" and "" are not DUT
# problems), and the Simulink error identifiers that mean the same in an engine result without a class (results
# written before the classes existed)
ENGINE_ERROR_CLASS = {"dut_build_failed": DUT_BUILD_FAILED, "dut_interface": DUT_INTERFACE, "dut_missing_source": DUT_MISSING_SOURCE}
ENGINE_ERROR_IDENTIFIER = {"Simulink:CustomCode:CustomCodeLibBuildError": DUT_BUILD_FAILED,
                           "Simulink:CustomCode:CustomCodeUndefinedFcnFilteredOut": DUT_INTERFACE}
# result.json fields that carry the one-line cause of an engine error, best first: error_reason (English, written with
# error_class), error_compiler_line (the compiler diagnostic verbatim), then error (MATLAB's message, which may be in
# the Korean locale)
ENGINE_REASON_FIELDS = ("error_reason", "error_compiler_line", "error")
SCENARIO_INVALID = "SCENARIO_INVALID"
# a job with a charger that holds a voltage (stimulus.charger, job/1) and an engine that does not model it: the run is
# not started, because that engine would give the requested current without the voltage limit
CHARGER_ENGINE = ("the scenario declares a charger with a voltage setting (stimulus.charger, CC-CV), which only the Python "
                  "engine models; the MATLAB engine would give the requested current without the voltage limit, so the "
                  "run was not started. Run it with --adapter python (in the app: the Python engine on page 5)")
# a job with a board current (pack.board_current_a, job/1, sixth addition of 2026-11-24) and an engine that does not
# draw it
BOARD_ENGINE = ("the scenario declares a current the board of the pack draws from its cells (pack.board_current_a), which "
                "only the Python engine draws; the MATLAB engine would run the pack without it, so the run was not "
                "started. Run it with --adapter python (in the app: the Python engine on page 5)")
# a job that takes the bus between the host MCU and its IC away (stimulus.bus_lost, job/1, seventh addition of
# 2026-11-24) and an engine that does not call the fault entry of the DUT
BUS_ENGINE = ("the scenario takes the bus between the host MCU and its IC away (stimulus.bus_lost), which only the Python "
              "engine does (it calls the fault entry of the DUT, dut/interface/bms_dut_v2_bus.h); the MATLAB engine would "
              "run the job with the bus there, so the run was not started. Run it with --adapter python (in the app: the "
              "Python engine on page 5)")
# a job with more than one sensor fault for one DUT input (job/1, fifth addition of 2026-11-24) and an engine that
# applies one fault per input
SEVERAL_FAULTS_ENGINE = ("the scenario has more than one sensor fault for a DUT input ({inputs}), which only the Python "
                         "engine composes (each in its own time, in the order of the list); the MATLAB engine applies one "
                         "fault per input, the last one, so the run was not started. Run it with --adapter python (in the "
                         "app: the Python engine on page 5)")
# the hazard-limit rows (kind outcome) a run with a settings record always judges on plant.csv (critique C5, D-20(5))
HAZARD_LIMIT_ROWS = ("REQ-COV-SAFE-01", "REQ-CUV-SAFE-01")


def _temperature_split_c(dut_params) -> float | None:
    """The split temperature of the temperature source "sensor" (bms_core.pack_thermal): the middle of the OT and UT trip
    thresholds of the DUT configuration (thresholds[8] and [10] of interface v2); None when they are not there."""
    thr = (dut_params or {}).get("thresholds") if isinstance(dut_params, dict) else None
    try:
        return (float(thr[8]) + float(thr[10])) / 2.0
    except (TypeError, ValueError, IndexError):
        return None


def scenario_to_job(spec: ScenarioSpec, dut_desc: dict, dut_params: dict, *, ts_s: float, coverage: bool = True) -> dict:
    """Translate a Tier B ScenarioSpec into the job JSON bms_engine.run_job consumes."""
    from bms_core.generator_b import default_stage

    if spec.tier != "B":
        raise ValueError(f"{spec.id} is a tier {spec.tier} scenario")
    if not spec.stimulus:
        raise ValueError(f"{spec.id}: a Tier B scenario needs a 'stimulus' section")
    pack = {**DEFAULT_PACK, **(spec.pack or {})}
    pack["cell_stage"] = pack.get("cell_stage") or default_stage()
    pack["deviation"] = {**DEFAULT_PACK["deviation"], **(pack.get("deviation") or {})}
    # the start condition of the FETs: a pack that starts connected (no key, or "on") gives the job it gave before; one
    # that starts with its FETs off gives the job both keys, the deadline of the connection with its default
    try:
        fets, deadline = startup_condition(pack.pop("initial_fets", None), pack.pop("startup_s", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if fets == "off":
        pack["initial_fets"], pack["startup_s"] = "off", deadline
    # the response rules of the pack: what its enables do after a command or a pack condition. They are for the judge
    # (the engine does not read them); the job carries them, checked and in one form, only when the scenario has some
    try:
        rules = response_rules(pack.pop("responses", None), commands=COMMAND_NAMES)
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if rules:
        pack["responses"] = rules
    # the body diode limit of a pack whose FETs are back to back: for the judge (the engine does not read it); the job
    # carries it, checked and in one form, only when the scenario declares it
    try:
        diode = body_diode_limit(pack.pop("body_diode", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if diode:
        pack["body_diode"] = diode
    # how the two FETs are arranged: a pack with separate charge and discharge paths has no body diode in the path of
    # the pack current, so nothing about one is drawn, said or judged. The job carries the key, checked, only when the
    # scenario declares it; a scenario without it gives the job it gave before
    try:
        arrangement = fet_arrangement(pack.pop("fet_arrangement", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if arrangement:
        if arrangement == "parallel" and diode:
            raise ValueError(f"{spec.id}: pack.fet_arrangement is 'parallel' and pack.body_diode is declared. With separate "
                             f"charge and discharge paths no body diode carries the pack current, so there is no limit to "
                             f"check. Declare the one this pack has")
        pack["fet_arrangement"] = arrangement
    # a source of charge current that does not stop by itself (a load that regenerates): for the judge too, and the
    # job carries it, checked and in one form, only when the scenario declares it
    try:
        regen = regeneration_limit(pack.pop("regeneration", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if regen:
        pack["regeneration"] = regen
    # what the board of the pack draws from its cells while the firmware holds its supply: the engine draws it (the
    # Python engine; the MATLAB engine is not given such a job). The job carries it, checked and in one form, only
    # when the scenario declares it
    try:
        board = board_current(pack.pop("board_current_a", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: pack.{e}") from None
    if board is not None:
        pack["board_current_a"] = board
    # the heat model of the pack: the scenario gives the options (layout, cooling, which temperature the DUT gets),
    # the job the numbers computed from them; a scenario without it, or with the model "none", gives the job it gave before
    thermal_options = pack.pop("thermal", None)
    if thermal_options is not None:
        from bms_core import pack_thermal
        try:
            section = pack_thermal.job_thermal_section(thermal_options, pack["ns"], pack["np"], pack["temperature_c"],
                                                       split_c=_temperature_split_c(dut_params))
        except ValueError as e:
            raise ValueError(f"{spec.id}: pack.thermal: {e}") from None
        if section is not None:
            pack["thermal"] = section
    stim = dict(spec.stimulus)
    stim.setdefault("ts_s", ts_s)
    stim.setdefault("mode", "plant")
    if "temperature" in stim and stim["temperature"] and not {"t", "c"} <= set(stim["temperature"]):
        raise ValueError(f"{spec.id}: stimulus.temperature needs 't' and 'c' lists")
    if "stop_time_s" not in stim:
        raise ValueError(f"{spec.id}: stimulus.stop_time_s is required")
    if stim.get("commands"):
        stim["commands"] = job_commands(spec.id, stim["commands"])
    else:
        stim.pop("commands", None)               # an empty schedule is no schedule: the job keeps the form it had
    # a charger with a voltage setting (CC-CV): the engine makes the charge current with it. The job carries it, checked
    # and in one form, only when the scenario declares it; a scenario without it gives the job it gave before
    try:
        charger = charger_setting(stim.pop("charger", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: stimulus.{e}") from None
    if charger:
        if stim["mode"] != "plant":
            raise ValueError(f"{spec.id}: stimulus.charger needs the mode 'plant': a charger gives the requested current "
                             f"of the pack, and a run in the mode '{stim['mode']}' has none")
        if regen:
            raise ValueError(f"{spec.id}: stimulus.charger and pack.regeneration are both declared. A charger stops by "
                             f"itself when the charge FET refuses its current; pack.regeneration declares a source that "
                             f"does not. Declare the one this run has")
        stim["charger"] = charger
    # the times in which the bus between the host MCU and its IC is lost (the fault entry of a DUT with such a bus): the
    # job carries them, checked and in one form, only when the scenario declares them
    try:
        lost = bus_lost_windows(stim.pop("bus_lost", None))
    except ValueError as e:
        raise ValueError(f"{spec.id}: stimulus.{e}") from None
    if lost:
        stim["bus_lost"] = bus_lost_form(lost)
    faults = []
    for f in spec.faults:
        if f.type not in HARNESS_FAULT:
            raise ValueError(f"{spec.id}: fault type {f.type!r} is not supported in Tier B")
        entry = {"signal": HARNESS_SIGNAL[f.signal], "type": HARNESS_FAULT[f.type],
                 "t0_s": f.t0_tick * ts_s, "t1_s": f.t1_tick * ts_s}
        if f.type == "noise":
            entry["sigma"], entry["seed"] = f.value, f.seed
        elif f.type == "quantize":
            entry["step"] = f.value
        else:
            entry["value"] = f.value
        faults.append(entry)
    return {
        "id": f"JOB-{spec.id}",
        "pack": pack,
        "dut": {"entry": dut_desc["entry"], "sources": list(dut_desc["sources"]), "include_dirs": list(dut_desc.get("include_dirs") or []),
                "params": {"thresholds": list(dut_params["thresholds"]), "delays": list(dut_params["delays"])}},
        "stimulus": stim,
        "faults": faults,
        "sim": {"coverage": bool(coverage)},
    }


def job_commands(scenario_id: str, commands) -> dict:
    """The command schedule of a Tier B scenario (``stimulus.commands``) in the form of the job:
    ``{"t": [...], "values": {<command name>: [...]}}``, what reaches the pack from outside, held from each breakpoint
    to the next. ``t`` is ascending and starts at 0 or later; every command is a name of the command entry
    (bms_core.dut_build.COMMAND_NAMES) with one number per breakpoint. A command the schedule does not name has its
    default. Raises ValueError otherwise (the run then ends as CHK-SCENARIO SCENARIO_INVALID)."""
    if not isinstance(commands, dict) or not isinstance(commands.get("values"), dict) or not commands["values"] \
            or not isinstance(commands.get("t"), (list, tuple)) or not commands["t"]:
        raise ValueError(f"{scenario_id}: stimulus.commands needs a list 't' and a map 'values'")
    try:
        t = [float(x) for x in commands["t"]]
    except (TypeError, ValueError):
        raise ValueError(f"{scenario_id}: stimulus.commands.t must hold numbers") from None
    if t[0] < 0 or any(b <= a for a, b in zip(t, t[1:])):
        raise ValueError(f"{scenario_id}: stimulus.commands.t must be ascending and not negative")
    values = {}
    for name, series in commands["values"].items():
        if name not in COMMAND_NAMES:
            raise ValueError(f"{scenario_id}: stimulus.commands names {name!r}, which is no command "
                             f"(the commands are {', '.join(COMMAND_NAMES)})")
        if not isinstance(series, (list, tuple)) or len(series) != len(t):
            raise ValueError(f"{scenario_id}: stimulus.commands.values.{name} needs one number per breakpoint of t ({len(t)})")
        try:
            values[name] = [float(v) for v in series]
        except (TypeError, ValueError):
            raise ValueError(f"{scenario_id}: stimulus.commands.values.{name} must hold numbers") from None
    return {"t": t, "values": values}


def engine_refusal(job: Optional[dict], adapter: str) -> Optional[dict]:
    """The engine result of a job that the named engine does not model, or None when it can be given the job. There
    are four such cases, all with an adapter other than ``python``: a charger with a voltage setting
    (``stimulus.charger``), a current the board of the pack draws from its cells (``pack.board_current_a``), a time
    without the bus between the host MCU and its IC (``stimulus.bus_lost``), and more
    than one sensor fault for one DUT input (``faults``; the Python engine composes them, the MATLAB engine applies the
    last one). The Python engine is chosen by name only
    (bms_core.adapters.choose_adapter), so every other name means MATLAB, which would run the job as something else.
    The answer is found before an adapter is chosen, so MATLAB is not started and no session is looked for."""
    if str(adapter) == "python":
        return None
    stim = (job or {}).get("stimulus")
    if isinstance(stim, dict) and stim.get("charger") is not None:
        return {"engine_status": "error", "error": CHARGER_ENGINE, "error_class": "engine_error",
                "error_reason": CHARGER_ENGINE, "error_identifier": "bms_core:chargerNeedsPythonEngine"}
    pack = (job or {}).get("pack")
    if isinstance(pack, dict) and pack.get("board_current_a") is not None:
        return {"engine_status": "error", "error": BOARD_ENGINE, "error_class": "engine_error",
                "error_reason": BOARD_ENGINE, "error_identifier": "bms_core:boardCurrentNeedsPythonEngine"}
    if isinstance(stim, dict) and stim.get("bus_lost"):
        return {"engine_status": "error", "error": BUS_ENGINE, "error_class": "engine_error",
                "error_reason": BUS_ENGINE, "error_identifier": "bms_core:busLostNeedsPythonEngine"}
    from bms_core.pyengine.faults import inputs_with_several_faults

    several = inputs_with_several_faults((job or {}).get("faults"))
    if several:
        why = SEVERAL_FAULTS_ENGINE.format(inputs=", ".join(several))
        return {"engine_status": "error", "error": why, "error_class": "engine_error", "error_reason": why,
                "error_identifier": "bms_core:severalFaultsNeedPythonEngine"}
    return None


def optional_dut_entries(host_build: Optional[dict]) -> dict:
    """The optional entries of the DUT interface that the sources define, as the job names them to the engine:
    ``reset_entry`` (dut/interface/bms_dut_v2_reset.h), ``telemetry_entry`` (bms_dut_v2_telemetry.h), ``command_entry``
    (bms_dut_v2_command.h) and ``report_entry`` (bms_dut_v2_report.h), each only when it exists. They are read from the
    record of the host compile check (the builder reads them from the object files). Without an ok host build the job
    names none, and the closed loop runs the DUT as it did before: no reset when the simulation starts, no
    telemetry.csv, no commands and no report."""
    if not isinstance(host_build, dict) or host_build.get("status") != "ok" or not isinstance(host_build.get("record"), dict):
        return {}
    rec = host_build["record"]
    out = {}
    reset = (rec.get("internal_state") or {}).get("reset_entry")
    if isinstance(reset, str) and reset:
        out["reset_entry"] = reset
    telemetry = (rec.get("telemetry") or {}).get("entry")
    if isinstance(telemetry, str) and telemetry:
        out["telemetry_entry"] = telemetry
    for block in ("command", "report"):
        entry = (rec.get(block) or {}).get("entry")
        if isinstance(entry, str) and entry:
            out[f"{block}_entry"] = entry
    return out


def _command_columns(out_dir: Path) -> Optional[dict]:
    """The command columns of a closed-loop run's commands.csv, {"cmd_<name>": its value in every tick} (the engine
    writes the file only for a DUT with the command entry); None without that file or without a row."""
    path = Path(out_dir) / "commands.csv"
    if not path.is_file():
        return None
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None
    return {name: np.array([float(r[name]) for r in rows]) for name in rows[0] if name.startswith("cmd_")}


def run_command_onset(out_dir: Path) -> Optional[tuple]:
    """(first tick, names) of the commands a closed-loop run gave its DUT away from their defaults, read from the run's
    commands.csv (the engine writes it only for a DUT with the command entry). None without that file, or when every
    command stayed at its default."""
    columns = _command_columns(out_dir)
    return None if columns is None else command_onset(columns)


def run_commands(out_dir: Path) -> Optional[dict]:
    """{command: its value in every tick} of a closed-loop run, from its commands.csv; None when the DUT was given no
    command (no such file)."""
    columns = _command_columns(out_dir)
    return None if columns is None else given_commands(columns)


def scenario_conditions(spec: ScenarioSpec) -> RunConditions:
    """Run conditions of a Tier B scenario as its job will declare them (pack defaults of scenario_to_job applied),
    for a note before MATLAB starts; judging reads them from the run's job.json."""
    pack = {**DEFAULT_PACK, **(spec.pack or {})}
    stim = {"mode": "plant", **(spec.stimulus or {})}
    return tier_b_conditions(pack, stim, source="scenario")


def run_conditions_b(spec: ScenarioSpec, out_dir: Path) -> RunConditions:
    """Run conditions of an exported Tier B run: job.json (pack, stimulus) when present, else the scenario's own pack
    and stimulus without defaults (a dimension the scenario does not state is then not checked)."""
    job_file = Path(out_dir) / "job.json"
    if job_file.is_file():
        try:
            job = json.loads(job_file.read_text(encoding="utf-8"))
            if isinstance(job, dict):
                return tier_b_conditions(job.get("pack"), job.get("stimulus"), source="job.json")
        except (OSError, ValueError):
            pass
    return tier_b_conditions(spec.pack, spec.stimulus, source="scenario")


def run_plant_envelope(out_dir: Path, plant: Optional[dict] = None) -> Optional[dict]:
    """Envelope status of an exported run (result.json: cell_stage / cell_validity / cell_capacity_ah,
    job.json: pack, plant.csv). None when the engine recorded no validity information."""
    out_dir = Path(out_dir)
    res_file, job_file = out_dir / "result.json", out_dir / "job.json"
    if not (res_file.exists() and job_file.exists()):
        return None
    res = json.loads(res_file.read_text(encoding="utf-8", errors="replace"))
    if "cell_validity" not in res:
        return None
    job = json.loads(job_file.read_text(encoding="utf-8"))
    if plant is None and (out_dir / "plant.csv").exists():
        plant = load_plant_csv(out_dir / "plant.csv")
    env = evaluate_plant_validity(res.get("cell_validity"), res.get("cell_capacity_ah"), job, plant,
                                  stage=res.get("cell_stage") or (job.get("pack") or {}).get("cell_stage"))
    env["summary"] = envelope_summary(env)
    return env


def _leading_part(slog: SignalLog, plant: Optional[dict], k: int) -> tuple[SignalLog, Optional[dict]]:
    """The first ``k`` ticks of the DUT log, and the plant samples before the time of tick ``k``."""
    part = SignalLog(t=slog.t[:k], ts_s=slog.ts_s, signals={n: v[:k] for n, v in slog.signals.items()},
                     tripped={ch: v[:k] for ch, v in slog.tripped.items()}, charge_enable=slog.charge_enable[:k],
                     discharge_enable=slog.discharge_enable[:k], status=slog.status[:k], fault_mask=slog.fault_mask[:k])
    if plant is None or "t" not in plant:
        return part, plant
    keep = np.asarray(plant["t"], dtype=float) < k * slog.ts_s - 1e-9
    return part, {n: np.asarray(v)[keep] for n, v in plant.items()}


def judge_tier_b(spec: ScenarioSpec, rs: RequirementSet, out_dir: Path) -> tuple[str, list[CheckResult]]:
    """Judge an exported Tier B run folder (signals.csv, plant.csv) against the scenario's requirements."""
    verdict, checks, _ = judge_tier_b_full(spec, rs, out_dir)
    return verdict, checks


def judge_tier_b_full(spec: ScenarioSpec, rs: RequirementSet, out_dir: Path,
                      *, conditions: Optional[RunConditions] = None) -> tuple[str, list[CheckResult], Optional[dict]]:
    """As judge_tier_b, plus the run's plant envelope (run information for the run record and the report).

    Before a verified requirement is judged, its applicability is compared with the run's conditions
    (``conditions``, by default read from the run's job.json; bms_core/oracle/applicability.py): a requirement that
    does not apply gets one CHK-APPLICABILITY NOT_APPLICABLE and none of its checks. The cell-model envelope gates
    only the plant-dependent checks (kind ``outcome``): see bms_core/oracle/plant_validity.py and
    docs/architecture.md, "Plant validity gate".

    A run that gave its DUT commands from outside the pack (commands.csv with a command off its default) is judged on
    the part before the first such command, the DUT log and the plant log alike, and one CHK-COMMAND-RESPONSE
    INCONCLUSIVE (REQ_UNDEFINED) says that the rest is recorded and not judged: the requirement set does not describe
    the answer to a command (bms_core/evidence/suite.py, command_response_check). CHK-BODY-DIODE and
    CHK-REFUSED-CHARGE (below) are the exception: they read the FET states and the current of the run, not a
    requirement row, and judge the whole run; their reasons and the one of CHK-COMMAND-RESPONSE say so (decided by the
    lead on 2026-12-05; until then they judged the part before the command, and a run whose body diode went over its
    limit only after the command was PASS).

    A run whose pack starts with its FETs off (``pack.initial_fets`` "off" with ``pack.startup_s`` in the job) is
    judged with that start condition: an enable that is still off is not compared before the pack has connected or
    its deadline is reached, and CHK-STARTUP-CONNECT says whether it connected in time
    (bms_core/oracle/reference_model.py, "Start condition of the FETs").

    A run whose pack declares a body diode limit (``pack.body_diode`` in the job; bms_core/oracle/body_diode.py) gets
    one CHK-BODY-DIODE after every other check: whether a current passed the body diode of a FET that was off, and
    whether its power stayed within the declared limit. It is judged on the logs of the whole run, also after a
    command from outside the pack.

    A run whose pack declares a source of charge current that does not stop by itself (``pack.regeneration`` in the
    job; bms_core/oracle/refused_charge.py) gets one CHK-REFUSED-CHARGE after that: whether the scenario asked to
    charge while the charge FET was off, and whether the voltage the refused current builds on the declared
    capacitance stayed within what the declared FET takes, judged like CHK-BODY-DIODE on the whole run. A run whose
    pack has separate charge and discharge paths (``pack.fet_arrangement`` "parallel") gets none, whatever it
    declares: there the current a load returns comes back through the discharge path, and the open charge FET refuses
    nothing (decided by the lead on 2026-11-29; bms_core.oracle.applicability.regeneration_of).

    A run whose pack declares a board current (``pack.board_current_a`` in the job; bms_core/oracle/board.py): the
    pack current of the plant log is then what leaves the cells, and the current through the FETs is its other
    column. The checks that ask about a FET (the physical cut-off and the resume after a trip, the reaction budget,
    the body diode) read the FET path; the checks about the cells (the validity of the cell model, an outcome bound)
    read the pack current. A run without the declaration is judged on the pack current alone, as before.

    A run whose pack declares response rules (``pack.responses`` in the job; bms_core/oracle/responses.py) is judged
    with them: a command whose value a rule names does not end the judged part, each trigger gets a
    CHK-PACK-RESPONSE, and from the answer of a rule that shuts the pack down the checks of the single requirements
    see the logs before it only (the trace still compares the enables to the end).
    """
    out_dir = Path(out_dir)
    cond = conditions if conditions is not None else run_conditions_b(spec, out_dir)
    startup = startup_of(cond)                    # None unless the run declares a pack that starts with its FETs off
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    slog = SignalLog.from_csv(out_dir / "signals.csv", rs.ts_s)
    plant = load_plant_csv(out_dir / "plant.csv") if (out_dir / "plant.csv").exists() else None
    rules = responses_of(cond)                    # the response rules the run declares; none: as before
    given = run_commands(out_dir) if rules else None
    # (tick, names) of the first command nothing describes: one that leaves its default, or with declared rules one
    # that takes a value no rule names
    command = uncovered_commands(given, COMMAND_DEFAULT_OF, rules) if rules else run_command_onset(out_dir)
    ticks = len(slog.t)
    # the logs of the whole run: the body diode and the refused charge read FET states and currents, not a requirement
    # row, so a command from outside the pack does not end the part they judge (decided by the lead on 2026-12-05)
    slog_run, plant_run = slog, plant
    if command is not None:
        slog, plant = _leading_part(slog, plant, command[0])
    plan = response_plan(slog, rules, given=given, defaults=COMMAND_DEFAULT_OF) if rules else None
    down = plan["shutdown_tick"] if plan else None
    drawn = board_current_of(cond) is not None    # the board draws from the cells: the FETs carry another current

    def fet_path(log_of_the_plant: Optional[dict]) -> Optional[dict]:
        """The plant log as a check about a FET reads it: with a board current, the current of the FET path in the
        place of the pack current; the log itself for every other run."""
        if not drawn or log_of_the_plant is None or "i_cmd_a" not in log_of_the_plant:
            return log_of_the_plant
        return {**log_of_the_plant, "i_pack_a": log_of_the_plant["i_cmd_a"]}
    # what the checks of the single requirements see: the logs before the pack is shut down
    part, plant_part = (slog, plant) if down is None else _leading_part(slog, plant, down)
    act = next((req_by_id[r.id] for r in rs.requirements if r.kind == "actuator" and r.usable), None)
    checks: list[CheckResult] = []
    trip_reqs = []
    outcome_ids: list[str] = []
    out_of_scope: set = set()
    follow_from: dict = {}
    for rid in (spec.verifies if len(slog.t) else []):     # a command in the first tick leaves no tick to judge
        lr = rs.by_id(rid)
        r = req_by_id[rid]
        if not lr.usable:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_INVALID",
                                      reason="; ".join(lr.problems), basis=lr.effective_status))
            continue
        app = assess_requirement(r, cond)
        if not app["applicable"]:                 # judged for nothing: one NOT_APPLICABLE, none of its checks
            checks.append(not_applicable_check(r, app))
            if r["kind"] == "trip":
                out_of_scope.add(r["channel"])
            continue
        # a requested current that leaves the requirement's range later in the run: judged on the leading part only
        k_until = judged_until_tick(app, part.t)
        log_r, plant_r = (part, plant_part) if k_until is None else _leading_part(part, plant_part, k_until)
        first = len(checks)
        if r["kind"] == "trip":
            trip_reqs.append(r)
            checks += evaluate_trip_requirement(r, log_r, tier="B", startup=startup, responses=plan)
            if plant_r is not None and act is not None:
                checks += evaluate_physical_cutoff(r, act, log_r, fet_path(plant_r), startup=startup, responses=plan)
            if "reaction_budget" in r:            # tier-2 rows only (schema 1.1): CHK-REACTION-BUDGET, Tier B form
                checks += evaluate_reaction_budget(r, act, log_r, tier="B", plant=fet_path(plant_r))
            if k_until is not None:
                follow_from[r["channel"]] = min(k_until, follow_from.get(r["channel"], k_until))
        elif r["kind"] == "fail_safe":
            checks += evaluate_fail_safe_requirement(r, log_r)
        elif r["kind"] == "outcome":
            outcome_ids.append(rid)
            if plant_r is None:
                checks.append(CheckResult("CHK-OUTCOME-BOUND", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason="plant.csv"))
            else:
                checks += evaluate_outcome_bound(r, plant_r)
        else:
            checks.append(CheckResult("CHK-KIND", rid, INCONCLUSIVE, reason_code="KIND_NOT_EVALUATED",
                                      reason=f"kind '{r['kind']}' has no Tier B check yet", basis=lr.effective_status))
        if k_until is not None:                   # say so on every check of this requirement
            note = "; ".join(app.get("partial") or [])
            checks[first:] = [replace(c, reason=(f"{c.reason}; " if c.reason else "") + note) for c in checks[first:]]
    if trip_reqs:
        try:
            lat = max(int(r.get("tolerance", {}).get("latency_ticks", 0)) for r in trip_reqs)
        except (TypeError, ValueError) as e:
            checks.append(CheckResult("CHK-TRACE-REFMODEL", ",".join(r["id"] for r in trip_reqs), INCONCLUSIVE,
                                      reason_code="REQ_AMBIGUOUS", reason=str(e)))
        else:
            checks += trace_checks(trip_reqs, slog, out_of_scope=out_of_scope, latency_ticks=lat, follow_from=follow_from,
                                   startup=startup, responses=plan)
    if command is not None:
        checks.append(command_response_check(spec.verifies, command[0], command[1], ticks, declared=bool(rules)))
    env = run_plant_envelope(out_dir, plant)
    checks = gate_plant_dependent(checks, env, outcome_ids)       # outcome checks only; trip / fail-safe / physical untouched
    checks = reconcile(checks, spec.expect)
    # the two checks of the pack's FETs come last and read the logs of the whole run, also after a command
    whole_run: list[str] = []
    diode = body_diode_of(cond)                   # None unless the run declares the limit of a back-to-back FET pair
    if diode is not None and len(slog_run.t):     # after every other check, so the checks of a run that declares none
        # keep their order
        checks.append(body_diode_check(slog_run, fet_path(plant_run), diode, ",".join(spec.verifies)))
        whole_run.append("CHK-BODY-DIODE")
    # None unless the run declares a source that does not stop by itself, and for a pack with separate paths
    regen = regeneration_of(cond)
    if regen is not None and len(slog_run.t):
        # a pack that starts with its FETs on is connected from the first tick; one that starts with them off, from the
        # first turn-on of one of its FETs (2026-11-29: a charge FET the DUT never turns on is judged too)
        checks.append(refused_charge_check(slog_run, cond.current_schedule, regen, ",".join(spec.verifies),
                                           starts_off=startup is not None))
        whole_run.append("CHK-REFUSED-CHARGE")
    if command is not None and whole_run:
        checks = _say_whole_run(checks, whole_run, command[0])
    return aggregate(checks), checks, env


def _say_whole_run(checks: list[CheckResult], whole_run: list[str], first: int) -> list[CheckResult]:
    """The reasons of a run whose DUT was given a command from outside the pack from tick ``first`` on and that has
    checks judged over the whole run (``whole_run``, their ids): each of those says so, and CHK-COMMAND-RESPONSE, which
    says that the ticks from ``first`` on are recorded and not judged, names them as the ones that judge those ticks
    too. Verdicts, reason codes and measured values are not touched."""
    names = " and ".join(whole_run)
    out = []
    for c in checks:
        if c.check_id in whole_run:
            c = replace(c, reason=f"{c.reason}; judged over the whole run: the command from outside the pack at tick "
                                  f"{first} ends only the part the requirements are judged on")
        elif c.check_id == "CHK-COMMAND-RESPONSE":
            c = replace(c, reason=f"{c.reason}; {names} judge{'s' if len(whole_run) == 1 else ''} the whole run, "
                                  "these ticks included")
        out.append(c)
    return out


def hazard_limit_checks(rs: RequirementSet, out_dir: Optional[Path], *, envelope: Optional[dict] = None,
                        conditions: Optional[RunConditions] = None, not_run: str = "") -> list[CheckResult]:
    """The hazard-limit rows HAZARD_LIMIT_ROWS (REQ-COV-SAFE-01, REQ-CUV-SAFE-01) of the run's requirement set judged
    on the run's plant.csv with CHK-OUTCOME-BOUND, whatever the scenario verifies (critique C5, D-20(5)): run_tier_b
    records them for every run that carries a settings record (results.hazard_limit_checks), beside the setting rows.

    Plant-gated as every outcome check (bms_core/oracle/plant_validity.py gate_plant_dependent with the run's
    ``envelope``): outside the validated cell map a bound is INCONCLUSIVE, and one CHK-PLANT-VALIDITY says why. A row
    the set does not hold is CHK-REQ-USABLE REQ_UNKNOWN, an unusable row REQ_INVALID, a row whose applicability
    excludes the run (``conditions``) NOT_APPLICABLE; without a plant log (``out_dir`` None or no plant.csv, or the
    run was not simulated: ``not_run`` says why) the bound is INCONCLUSIVE MISSING_SIGNAL. Never part of the DUT
    verdict."""
    plant_file = Path(out_dir) / "plant.csv" if out_dir is not None else None
    plant = load_plant_csv(plant_file) if (not not_run and plant_file is not None and plant_file.is_file()) else None
    checks: list[CheckResult] = []
    judged: list[str] = []
    for rid in HAZARD_LIMIT_ROWS:
        try:
            lr = rs.by_id(rid)
        except KeyError:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_UNKNOWN",
                                      reason=f"requirement set {rs.id} holds no hazard-limit row {rid}"))
            continue
        if not lr.usable:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_INVALID",
                                      reason="; ".join(lr.problems), basis=lr.effective_status))
            continue
        r = oracle_view(lr)
        if conditions is not None:
            app = assess_requirement(r, conditions)
            if not app["applicable"]:
                checks.append(not_applicable_check(r, app))
                continue
        judged.append(rid)
        if plant is None:
            why = f"plant.csv ({not_run})" if not_run else "plant.csv"
            checks.append(CheckResult("CHK-OUTCOME-BOUND", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason=why,
                                      basis=r.get("status", "assumed")))
        else:
            checks += evaluate_outcome_bound(r, plant)
    if plant is None:                             # no bound was judged on a plant log: nothing to gate
        return checks
    return gate_plant_dependent(checks, envelope, judged)


# ----------------------------------------------------------------------------- DUT pre-flight (before MATLAB)
def _resolve(p) -> Path:
    """A descriptor path: absolute, or relative to the repository root (as bms_engine.run_job reads it)."""
    return ROOT / str(p)


def _file_sha256(p: Path) -> Optional[str]:
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def _content_key(entry: str, sources: list[Path], include_dirs: list[Path]) -> str:
    """Identity of a host compile check: entry, every source and every header of the include folders, by content."""
    h = hashlib.sha256(f"entry={entry}\n".encode())
    for s in sources:
        h.update(f"src={s}={_file_sha256(s)}\n".encode())
    for d in include_dirs:
        for f in sorted(Path(d).glob("*.h")):
            h.update(f"hdr={f}={_file_sha256(f)}\n".encode())
    return h.hexdigest()


_HOST_CHECKS: dict = {}          # content key -> result of a deterministic host compile check (ok / build_failed / interface_failed)


def smoke_inputs(params: dict) -> np.ndarray:
    """A short v2 tick sequence for the pre-flight smoke run, from the DUT params (12 thresholds and delays): nominal
    values, then every channel at its trip threshold for its trip delay + 2 ticks and at its recovery threshold for its
    recovery delay + 2 ticks, then NaN on the max group voltage (the fail-safe path). Columns: max / min group voltage,
    pack current, temperature."""
    t = [float(x) for x in params["thresholds"]]
    d = [int(x) for x in params["delays"]]
    if len(t) != 12 or len(d) != 12:
        raise ValueError(f"the closed loop needs 12 thresholds and delays, got {len(t)}/{len(d)}")
    v_nom, i_nom, temp_nom = (t[0] + t[2]) / 2.0, 0.0, (t[8] + t[10]) / 2.0
    rows: list = [[v_nom, v_nom, i_nom, temp_nom]] * 10
    for ch in range(6):
        for j, value in ((2 * ch, t[2 * ch]), (2 * ch + 1, t[2 * ch + 1])):
            row = [v_nom, v_nom, i_nom, temp_nom]
            if ch == 0:
                row[0] = value
            elif ch == 1:
                row[0], row[1] = max(v_nom, value), value
            elif ch in (2, 3):
                row[2] = value
            else:
                row[3] = value
            rows += [row] * (max(1, d[j]) + 2)
        rows += [[v_nom, v_nom, i_nom, temp_nom]] * 5
    rows += [[float("nan"), v_nom, i_nom, temp_nom]] * 3 + [[v_nom, v_nom, i_nom, temp_nom]] * 5
    return np.asarray(rows, dtype=np.float64)


def smoke_run(dll: Path, params: dict) -> dict:
    """Run the host-built DUT once over smoke_inputs in a worker process (bms_core/harness_a/worker.py), before MATLAB
    starts: a DUT that ends the process (exit, abort, a fatal crash) or does not return gives "failed" with DUT_RUNTIME,
    one whose call raises (an access violation) "failed" with DUT_INTERFACE. The outputs are not judged here.

    Returns {"status": ok | failed | skipped, "reason", "reason_code" (failed only), "ticks"}."""
    from bms_core.harness_a import DutConfig
    from bms_core.harness_a.dll_runner import DutLoadError, DutRuntimeError
    from bms_core.harness_a.worker import IsolatedDut, WorkerUnavailable
    try:
        stim = smoke_inputs(params)
        cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    except (KeyError, TypeError, ValueError) as e:
        return {"status": "skipped", "reason": f"no smoke run: the DUT params cannot be used ({e})"}
    try:
        dut = IsolatedDut(dll, interface="v2")
    except WorkerUnavailable as e:
        return {"status": "skipped", "reason": f"no smoke run: {e}"}
    except DutLoadError as e:
        return {"status": "failed", "reason_code": e.reason_code, "reason": f"the host-built DUT cannot be loaded: {e.reason}"}
    try:
        dut.run_sequence(cfg, stim)
        return {"status": "ok", "ticks": int(len(stim)),
                "reason": f"the host-built DUT returned on all {len(stim)} ticks of the smoke run (nominal, every trip and "
                          f"recovery threshold, NaN) in a worker process"}
    except DutRuntimeError as e:
        return {"status": "failed", "reason_code": e.reason_code, "ticks": int(len(stim)),
                "reason": f"smoke run of the host-built DUT ({len(stim)} ticks): {e.reason}"}
    except Exception as e:  # noqa: BLE001 - a harness problem of the smoke run is reported, never a traceback
        return {"status": "skipped", "reason": f"no smoke run: {type(e).__name__}: {e}"}
    finally:
        dut.close()


def descriptor_flags(dut_desc: dict) -> tuple:
    """The compiler flags a DUT descriptor names for the host build of its sources (``flags``: a list of words, or one
    string of words), as (flags or None, problem or None). A descriptor without the key gives (None, None): the
    builder's default optimisation flags. They are for sources that need them to compile at all, for example
    ``/utf-8`` for files saved as UTF-8 on a Windows with another code page; the platform flags always apply."""
    raw = dut_desc.get("flags") if isinstance(dut_desc, dict) else None
    if raw is None:
        return None, None
    if isinstance(raw, str):
        return raw.split(), None
    if isinstance(raw, (list, tuple)) and all(isinstance(f, str) and f.strip() and not any(c.isspace() for c in f) for f in raw):
        return list(raw), None
    return None, "the DUT descriptor names compiler flags that are no list of words"


def adapter_firmware_folder(sources) -> Optional[str]:
    """The folder of the firmware's own files when ``sources`` are those of firmware with a drafted adapter, else
    None (bms_core.adapter_ai.warn_only_folder: the adapter record of the work folder vouches for it). The host build
    of such sources counts the warnings of the firmware's own files instead of refusing them, as every build of that
    adapter does; the sources of any other DUT are compiled with warnings as errors, and no descriptor can ask for
    anything else. Never raises."""
    try:
        from bms_core.adapter_ai import warn_only_folder
        return warn_only_folder(sources)
    except Exception:  # noqa: BLE001 - no record that can be read: the build rules of every other DUT
        return None


def host_compile_check(sources: list[Path], include_dirs: list[Path], entry: str, params: Optional[dict] = None,
                       flags: Optional[list] = None, toolchain: str = "msvc", warn_only: Optional[str] = None) -> dict:
    """Compile and export check of the DUT on the host with the platform flags (bms_core.dut_build.build_dut: /W4 /WX,
    /FI dut/interface/bms_dut_v2.h, the pragma-proof interface probe, export check after linking) into a temporary
    folder that is removed afterwards; with ``params`` (the job's 12 thresholds and delays) an ok build is also run once
    in a worker process (smoke_run). ``flags`` are the compiler flags of the descriptor (descriptor_flags), in place of
    the builder's default optimisation flags; a flag the platform sets itself is a failed build.

    Returns {"status": ok | build_failed | interface_failed | toolchain_missing | skipped, "reason", "record", "smoke",
    "cached"}. ``skipped`` when bms_core.dut_build is not available or the check itself could not run; a result for
    the same sources, headers, params and flags (by content) is reused within the process. ``toolchain`` "clang"
    (2026-11-22) builds with bms_core.dut_build_clang (the bundled clang of llvm-mingw) instead of MSVC; the default
    "msvc" is the check as before. ``warn_only`` (2026-11-24) is the folder of the firmware's own files of firmware
    with a drafted adapter (adapter_firmware_folder): the builder then counts their warnings instead of refusing
    them; None is the check as before."""
    key = (_content_key(entry, sources, include_dirs) + (f"|params={_json_sha(params)}" if params is not None else "")
           + (f"|flags={_json_sha(list(flags))}" if flags is not None else "")
           + (f"|toolchain={toolchain}" if toolchain != "msvc" else "")
           + (f"|warn_only={str(warn_only).lower()}" if warn_only is not None else ""))
    if key in _HOST_CHECKS:
        return {**_HOST_CHECKS[key], "cached": True}
    try:
        if toolchain == "clang":
            from bms_core.dut_build_clang import build_dut_clang as build_dut
        else:
            from bms_core.dut_build import build_dut
    except ImportError as e:
        return {"status": "skipped", "reason": f"no host compile check: bms_core.dut_build is not available ({e})", "record": None,
                "smoke": None, "cached": False}
    tmp = Path(tempfile.mkdtemp(prefix="bms_dut_hostcheck_"))
    try:
        with_flags = {} if flags is None else {"flags": list(flags)}
        if warn_only is not None:
            with_flags["warn_only"] = warn_only
        try:
            res = build_dut(list(sources), list(include_dirs), tmp, entry=entry, **with_flags)
        except ValueError as e:
            if flags is None:
                raise
            # the builder refuses a flag of the descriptor (one the platform build rules set themselves)
            res = SimpleNamespace(status="build_failed", reason=f"compiler flags of the DUT descriptor: {e}", record=None,
                                  log_tail="", dll=None)
        rec = getattr(res, "record", None)
        out = {"status": str(getattr(res, "status", "") or "skipped"), "reason": " ".join(str(getattr(res, "reason", "") or "").split()),
               "record": rec if isinstance(rec, dict) else None, "log_tail": str(getattr(res, "log_tail", "") or "")[-2000:],
               "smoke": None}
        dll = getattr(res, "dll", None)
        if out["status"] == "ok" and params is not None and dll is not None and Path(dll).is_file():
            out["smoke"] = smoke_run(Path(dll), params)
    except Exception as e:  # noqa: BLE001 - a broken check is reported, never a traceback; MATLAB still decides
        out = {"status": "skipped", "reason": f"the host compile check could not run: {type(e).__name__}: {e}", "record": None,
               "smoke": None}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if out["status"] in ("ok", "build_failed", "interface_failed") and (out.get("smoke") or {}).get("status") != "skipped":
        _HOST_CHECKS[key] = out
    return {**out, "cached": False}


def platform_example(sources: list[Path]) -> bool:
    """True when every source lies in the repository's dut/ folder (the shipped examples and the v1 code behind the
    adapter), whose interface the platform's own build checks; team firmware lies elsewhere (runs/ui/fw/... or a team
    folder)."""
    base = (ROOT / "dut").resolve()
    for s in sources:
        try:
            Path(s).resolve().relative_to(base)
        except (ValueError, OSError):
            return False
    return bool(sources)


@dataclass
class Preflight:
    """What the pre-flight found about a Tier B DUT descriptor."""
    entry: str
    sources: list = field(default_factory=list)          # [{path, resolved, sha256 (None when missing)}]
    include_dirs: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    host_build: Optional[dict] = None
    problem: Optional[DutProblem] = None
    # whether the host compile check verified the entry signature (True), or why not (the reason string)
    interface_verified: Optional[bool] = None
    interface_note: str = ""

    def to_dict(self) -> dict:
        return {"entry": self.entry, "sources": self.sources, "include_dirs": self.include_dirs, "missing": self.missing,
                "host_build": self.host_build, "interface_verified": self.interface_verified, "interface_note": self.interface_note,
                "problem": self.problem.to_dict() if self.problem else None}


def preflight_dut(dut_desc: dict, *, host_check: bool = True, params: Optional[dict] = None,
                  toolchain: str = "msvc") -> Preflight:
    """Checks of a Tier B DUT descriptor before MATLAB starts, in this order: every source file and include folder
    exists (else DUT_MISSING_SOURCE); the descriptor names the v2 entry bms_dut_step_v2, the only entry the harness's C
    Caller can drive (else DUT_INTERFACE, without compiling); the host compile check (host_compile_check) passes
    (build_failed -> DUT_BUILD_FAILED, interface_failed -> DUT_INTERFACE); with ``params`` the host-built DUT returns
    from a short smoke run in a worker process (else DUT_RUNTIME, or DUT_INTERFACE when a call raised). Without a host
    toolchain (or when the check cannot run) the signature cannot be verified: a DUT whose sources are not all in the
    repository's dut/ folder (team firmware) is then DUT_BUILD_FAILED, while for the shipped examples MATLAB's own build
    decides. ``host_check=False`` skips the host checks on request. A descriptor may name compiler flags for the host
    build (descriptor_flags; flags that are no list of words are DUT_BUILD_FAILED); the job and the harness do not get
    them. ``toolchain`` "clang" makes the host compile check use the bundled clang (2026-11-22). Never raises."""
    desc = dut_desc if isinstance(dut_desc, dict) else {}
    entry = str(desc.get("entry") or "").strip()
    sources = [str(s) for s in (desc.get("sources") or [])] if isinstance(desc.get("sources"), (list, tuple)) else []
    incs = [str(d) for d in (desc.get("include_dirs") or [])] if isinstance(desc.get("include_dirs"), (list, tuple)) else []
    flags, flags_problem = descriptor_flags(desc)
    pf = Preflight(entry=entry, include_dirs=incs)
    for s in sources:
        p = _resolve(s)
        pf.sources.append({"path": s, "resolved": str(p), "sha256": _file_sha256(p) if p.is_file() else None})
        if not p.is_file():
            pf.missing.append(s)
    pf.missing += [f"{d} (include folder)" for d in incs if not _resolve(d).is_dir()]
    if not sources:
        pf.problem = DutProblem(DUT_MISSING_SOURCE, "the DUT descriptor names no source file", {"descriptor": desc})
    elif pf.missing:
        more = f" and {len(pf.missing) - 3} more" if len(pf.missing) > 3 else ""
        pf.problem = DutProblem(DUT_MISSING_SOURCE, f"DUT file not found: {', '.join(pf.missing[:3])}{more}", {"missing": pf.missing})
    elif not entry:
        pf.problem = DutProblem(DUT_INTERFACE, f"the DUT descriptor names no entry function (the v2 contract entry is {ENTRY_V2})")
    elif entry != ENTRY_V2:
        pf.problem = DutProblem(DUT_INTERFACE, f"the DUT descriptor names the entry {entry!r}, but the closed loop drives the v2 entry "
                                               f"{ENTRY_V2} only (the harness's C Caller has the v2 signature)", {"entry": entry})
    elif flags_problem is not None:
        pf.problem = DutProblem(DUT_BUILD_FAILED, flags_problem, {"flags": repr(desc.get("flags"))[:200]})
    elif not host_check:
        pf.host_build = {"status": "skipped", "reason": "host compile check not requested", "record": None, "cached": False}
        pf.interface_verified, pf.interface_note = False, "host compile check not requested"
    else:
        resolved = [_resolve(s) for s in sources]
        with_flags = {} if flags is None else {"flags": flags}
        if toolchain != "msvc":
            with_flags["toolchain"] = toolchain
        own = adapter_firmware_folder(resolved)         # firmware with a drafted adapter: its own files as they are
        if own is not None:
            with_flags["warn_only"] = own
        hb = host_compile_check(resolved, [_resolve(d) for d in incs], entry, params=params, **with_flags)
        pf.host_build = hb
        status = hb.get("status")
        why = hb.get("reason") or f"status {status}"
        smoke = hb.get("smoke") or {}
        if status == "build_failed":
            pf.problem = DutProblem(DUT_BUILD_FAILED, f"host compile check: {why}", {"host_build_status": "build_failed"})
        elif status == "interface_failed":
            pf.problem = DutProblem(DUT_INTERFACE, f"host compile check: {why}", {"host_build_status": "interface_failed"})
        elif status == "ok":
            pf.interface_verified, pf.interface_note = True, "the host compile check verified the entry signature"
            if smoke.get("status") == "failed":
                pf.problem = DutProblem(smoke.get("reason_code") or DUT_RUNTIME, str(smoke.get("reason") or "smoke run failed"),
                                        {"host_build_status": "ok", "smoke": "failed"})
        else:                                   # toolchain_missing / skipped: the signature cannot be verified on the host
            pf.interface_verified, pf.interface_note = False, f"the host compile check did not run ({status}: {why})"
            if not platform_example(resolved):
                pf.problem = DutProblem(DUT_BUILD_FAILED, f"interface not verifiable: the host compile check did not run ({why}); "
                                                          f"install Visual Studio 2022 Build Tools (C++ x64) or set BMS_VCVARS64, "
                                                          f"so the signature of {ENTRY_V2} can be checked before the closed loop runs "
                                                          f"team firmware", {"host_build_status": status})
    return pf


def _clean_line(text, limit: int = 300) -> str:
    """One line of an engine message: MATLAB hyperlink tags removed, whitespace collapsed, cut to ``limit`` characters."""
    s = re.sub(r"<a\s[^>]*>(.*?)</a>", r"\1", str(text or ""), flags=re.S | re.I)
    s = " ".join(s.split())
    return s if len(s) <= limit else s[: limit - 3] + "..."


def classify_engine_error(engine: dict) -> Optional[DutProblem]:
    """A failed engine run that is a DUT problem: by the engine's ``error_class`` (dut_build_failed, dut_interface,
    dut_missing_source; any other class is not a DUT problem), or, in a result without a class, by the Simulink error
    identifier (custom-code build error, entry undefined in the custom code). None for every other engine error
    (simulation, timeout, cancel, harness), which stays CHK-ENGINE SIMULATION_ERROR."""
    if not isinstance(engine, dict):
        return None
    cls = str(engine.get("error_class") or "").strip().lower()
    ident = str(engine.get("error_identifier") or "").strip()
    code = ENGINE_ERROR_CLASS.get(cls) if cls else ENGINE_ERROR_IDENTIFIER.get(ident)
    if code is None:
        return None
    reason = _clean_line(engine.get("error_reason"))
    if not reason:
        line = next((_clean_line(engine.get(k)) for k in ENGINE_REASON_FIELDS if _clean_line(engine.get(k))), "no message")
        what = {DUT_BUILD_FAILED: "the DUT does not compile in the Simulink custom-code build",
                DUT_INTERFACE: "the DUT entry does not match the harness C Caller (v2 contract)",
                DUT_MISSING_SOURCE: "a DUT file is missing"}[code]
        reason = f"{what} ({ident or cls}): {line}"
    return DutProblem(code, reason, {"error_class": cls or None, "error_identifier": ident or None,
                                     "compiler_line": _clean_line(engine.get("error_compiler_line")) or None})


def _sha_files(paths) -> Optional[str]:
    """One SHA-256 over the files in order (the DUT sources of a run); None when one of them cannot be read."""
    h = hashlib.sha256()
    for p in paths:
        try:
            h.update(Path(p).read_bytes())
        except OSError:
            return None
    return h.hexdigest()


def _json_sha(obj) -> Optional[str]:
    """SHA-256 of a JSON value with sorted keys (the DUT params and the descriptor of a run)."""
    try:
        return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()
    except (TypeError, ValueError):
        return None


class _EngineRefused(Exception):
    """Carries the engine result of engine_refusal out of the block that starts an engine."""

    def __init__(self, result: dict):
        super().__init__(result.get("error", ""))
        self.result = result


def ended_on_request(engine: Optional[dict]) -> Optional[float]:
    """The simulated time at which a run in pieces was ended on request (result.json: live.stopped_on_request with
    stop_time_s), or None for every other run."""
    from bms_core.adapters import flag

    live = (engine or {}).get("live")
    if not isinstance(live, dict) or not flag(live.get("stopped_on_request")):
        return None
    try:
        return float(engine["stop_time_s"])
    except (KeyError, TypeError, ValueError):
        return None


def changed_by_hand(engine: Optional[dict]) -> list:
    """The changes that were applied to a run in pieces while it went on (result.json: live.changes), in their order:
    each ``{"seq", "tick", "t_s"}`` with ``"source"`` (what asks the pack for current) or ``"switch"`` (a fault switch
    that went on or off). [] for every other run."""
    live = (engine or {}).get("live")
    changes = live.get("changes") if isinstance(live, dict) else None
    return [c for c in changes if isinstance(c, dict)] if isinstance(changes, list) else []


def run_tier_b(spec: ScenarioSpec, rs: RequirementSet, dut_desc: dict, dut_params: dict, *, out_dir: Path,
               scenario_path: Optional[Path] = None, adapter: str = "auto", timeout_s: int = 1200,
               cancel=None, coverage: bool = True, host_check: bool = True, settings: Optional[dict] = None,
               setting_checks=None, profile: Optional[dict] = None, provenance: Optional[dict] = None,
               live=None, stop=None, toolchain: str = "msvc") -> dict:
    """Run + judge one Tier B scenario; returns the run record (also written to out_dir/run_record.json, in every case).

    ``toolchain`` "clang" (2026-11-22, with the Python engine of a standalone build) makes the DUT pre-flight and the
    Python engine build the firmware with the bundled clang of llvm-mingw; the default "msvc" changes nothing.

    ``live`` (True or {"chunk_s", "pace"}; bms_core/adapters/live.py) runs the scenario in pieces: live.csv in the run
    folder grows while the run goes on, and ``stop`` (threading.Event) ends the run at the end of its piece. A run that
    was ended like that is recorded and judged as the run of the same scenario with its stop time there
    (bms_core.scenarios.stopped_at): job.json and the scenario of the record are that scenario, so running job.json
    again gives these logs, and the record's engine.live says what the stop time was before and that the run was
    ended on request. Without ``live`` nothing changes.

    A run in pieces of the Python engine can be changed while it goes on (bms_core/adapters/live.py,
    request_change): its source, and fault switches. Such a run is recorded and judged as the scenario that holds
    these changes (bms_core.scenarios.with_changes): job.json and the scenario of the record are that scenario, its
    title says that it was changed by hand, and the record's engine.live.changes lists every change with the tick from
    which it held.

    The DUT pre-flight (preflight_dut) runs first: a DUT problem it finds ends the run before MATLAB starts, as one
    CHK-DUT INCONCLUSIVE (DUT_MISSING_SOURCE / DUT_BUILD_FAILED / DUT_INTERFACE). An engine error the engine classifies
    as a DUT problem gives the same check; any other engine error stays CHK-ENGINE (SIMULATION_ERROR / timeout / cancel).
    A scenario the closed loop cannot run (scenario_to_job refuses it) gives CHK-SCENARIO INCONCLUSIVE SCENARIO_INVALID.

    The record's ``engine`` section is the engine result (result.json) as returned by the adapter; its run
    information fields ``warnings`` (list of strings) and ``pack_initial_hysteresis_state_ignored`` (bool),
    written by the engine from 2026-11-02 on, are carried in one representation (bms_core.adapters.normalise_engine_notes).
    ``results.applicability`` is the applicability of every verified requirement to the run's conditions.

    Safety layer, each only when given (module docstring): ``settings`` (the settings record of the run's tier,
    bms_core/settings.py settings_record) is written as the record's ``settings`` key and makes the run judge the
    hazard-limit rows (results.hazard_limit_checks, hazard_limit_checks); ``setting_checks`` (its CHK-SETTING-ENVELOPE
    rows) are listed in results.setting_checks; ``profile`` {role, label} and ``provenance`` {safety_concept {id,
    version, sha256}} become the record's keys of the same names (a tier-2 set gets the DEV-11 profile by itself,
    bms_core.evidence.suite.calibration_profile). results.checks, results.verdict and results.basis stay the DUT's: a
    setting row or a hazard-limit check never enters them; bms_core.evidence.suite.record_exit_checks gives the DUT's
    checks and these rows together, for the exit code (an abnormal setting or a hazard limit beyond its bound: 1)."""
    from bms_core.adapters import choose_adapter, normalise_engine_notes, run_job_batch, run_job_engine

    if settings is not None and not isinstance(settings, dict):
        raise ValueError(f"settings must be a settings record (dict), not {type(settings).__name__}")
    record_top, record_results = run_record_blocks(rs, settings=settings, setting_checks=setting_checks, profile=profile,
                                                   provenance=provenance)       # checked before anything runs
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    desc = dut_desc if isinstance(dut_desc, dict) else {}
    pf_toolchain = {} if toolchain == "msvc" else {"toolchain": toolchain}
    pf = preflight_dut(desc, host_check=host_check, params=dut_params if isinstance(dut_params, dict) else None,
                       **pf_toolchain)
    job, scenario_error = None, None
    try:
        job = scenario_to_job(spec, desc, dut_params, ts_s=rs.ts_s, coverage=coverage)
    except (ValueError, KeyError, TypeError) as e:
        scenario_error = f"{type(e).__name__}: {e}" if not isinstance(e, ValueError) else str(e)
    if job is not None:
        job["dut"].update(optional_dut_entries(pf.host_build))      # only the entries the sources define
        (out_dir / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    cond = (tier_b_conditions(job.get("pack"), job.get("stimulus"), source="job.json") if job is not None
            else scenario_conditions(spec))
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    unknown = [rid for rid in spec.verifies if rid not in req_by_id]
    applicability = applicability_record(assess([req_by_id[rid] for rid in spec.verifies if rid in req_by_id], cond), cond)
    envelope, used_adapter, problem = None, None, pf.problem
    judged = False                                # the closed loop ran and its logs were judged
    if pf.problem is not None or unknown or job is None:
        # nothing is simulated: the DUT cannot be judged (pre-flight), the scenario names requirements the set does not
        # hold, or the closed loop cannot run this scenario
        verdict = INCONCLUSIVE
        if pf.problem is not None:
            checks = [dut_problem_check(spec.verifies, pf.problem)]
            why = f"DUT pre-flight: {pf.problem.reason_code}: {pf.problem.reason}"
        elif unknown:
            checks = [CheckResult("CHK-REQ-USABLE", ",".join(unknown), INCONCLUSIVE, reason_code="REQ_UNKNOWN",
                                  reason=f"scenario verifies unknown requirement ids {unknown}")]
            why = f"requirement set {rs.id} holds no {', '.join(unknown)}"
        else:
            checks = [CheckResult("CHK-SCENARIO", ",".join(spec.verifies), INCONCLUSIVE, reason_code=SCENARIO_INVALID,
                                  reason=f"the closed-loop job cannot be built: {scenario_error}")]
            why = f"job not built: {scenario_error}"
        engine = {"engine_status": "not_run", "error": why}
    else:
        try:
            refused = engine_refusal(job, adapter)
            if refused is not None:               # the named engine does not model this job: it is not started
                raise _EngineRefused(refused)
            used_adapter = choose_adapter(adapter)
            if used_adapter == "python":
                # the Python closed-loop engine (bms_core/pyengine), only when a caller names it; it builds the job's
                # sources itself, with the compiler flags of the descriptor as the pre-flight does
                from bms_core.pyengine.adapter import run_job_python
                py_flags = descriptor_flags(desc)[0]
                py_own = adapter_firmware_folder([s["resolved"] for s in pf.sources])
                py_own = {} if py_own is None else {"warn_only": py_own}

                def run(job_file, run_dir, **kw):
                    return run_job_python(job_file, run_dir, flags=py_flags, toolchain=toolchain, **py_own, **kw)
            else:
                run = run_job_engine if used_adapter == "engine" else run_job_batch
            in_pieces = {} if live is None or live is False else {"live": live, "stop": stop}
            engine = run(out_dir / "job.json", out_dir, timeout_s=timeout_s, cancel=cancel, **in_pieces)
        except _EngineRefused as e:
            engine = e.result
        except Exception as e:  # noqa: BLE001 - MATLAB missing or the adapter failed: recorded, never a traceback
            engine = {"engine_status": "error", "error": f"{type(e).__name__}: {e}", "adapter_exception": type(e).__name__}
        engine = normalise_engine_notes(engine if isinstance(engine, dict) else {"engine_status": "error", "error": repr(engine)})
        status = engine.get("engine_status")
        ended = ended_on_request(engine) if status == "ok" else None
        by_hand = changed_by_hand(engine) if status == "ok" else []
        as_it_ran_error = None
        if ended is not None or by_hand:
            # the run is the one of this scenario with the sources that were set by hand and with its stop time where
            # it ended: record, job file and conditions follow
            try:
                as_it_ran = with_changes(spec, by_hand, float(job["stimulus"]["ts_s"])) if by_hand else spec
                if ended is not None:
                    as_it_ran = stopped_at(as_it_ran, ended)
                new_job = scenario_to_job(as_it_ran, desc, dut_params, ts_s=rs.ts_s, coverage=coverage)
            except (ValueError, KeyError, TypeError) as e:
                as_it_ran_error = str(e)
            else:
                spec, job = as_it_ran, new_job
                job["dut"].update(optional_dut_entries(pf.host_build))
                (out_dir / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
                cond = tier_b_conditions(job.get("pack"), job.get("stimulus"), source="job.json")
                applicability = applicability_record(assess([req_by_id[rid] for rid in spec.verifies if rid in req_by_id], cond), cond)
        problem = classify_engine_error(engine) if status != "ok" else None
        if as_it_ran_error is not None:
            # the logs are those of a run nobody can describe as a scenario: they are kept and not judged
            verdict = INCONCLUSIVE
            checks = [CheckResult("CHK-SCENARIO", ",".join(spec.verifies), INCONCLUSIVE, reason_code=SCENARIO_INVALID,
                                  reason=f"the run was changed while it went on, and the scenario of the run as it ran "
                                         f"cannot be built: {as_it_ran_error}"[:500])]
        elif status == "ok" and (out_dir / "signals.csv").is_file():
            verdict, checks, envelope = judge_tier_b_full(spec, rs, out_dir, conditions=cond)
            judged = True
        elif problem is not None:
            verdict, checks = INCONCLUSIVE, [dut_problem_check(spec.verifies, problem)]
        else:
            verdict = INCONCLUSIVE
            code = {"cancelled": "CANCELLED", "timeout": "SIMULATION_TIMEOUT"}.get(status, "SIMULATION_ERROR")
            why = (engine.get("error", "engine failed") if status != "ok"
                   else "the engine reported ok but wrote no signals.csv")
            checks = [CheckResult("CHK-ENGINE", ",".join(spec.verifies), INCONCLUSIVE, reason_code=code, reason=str(why)[:500])]
    if settings is not None:                      # critique C5: the hazard limits, whatever the scenario verifies
        not_run = "" if judged else ("the closed loop did not run to a judged end: "
                                     + (_clean_line(engine.get("error"), 200) or str(engine.get("engine_status"))))
        record_results["hazard_limit_checks"] = [c.to_dict() for c in hazard_limit_checks(
            rs, out_dir, envelope=envelope, conditions=cond, not_run=not_run)]
    sources = list(desc.get("sources") or []) if isinstance(desc.get("sources"), (list, tuple)) else []
    artifacts = {"job": "job.json", "signals_csv": "signals.csv", "plant_csv": "plant.csv", "engine_result": "result.json"}
    engine_artifacts = engine.get("artifacts") if isinstance(engine.get("artifacts"), dict) else {}
    if engine_artifacts.get("telemetry_csv") and (out_dir / "telemetry.csv").is_file():
        artifacts["telemetry_csv"] = "telemetry.csv"            # what the firmware has; run information, never judged
    for key, name in (("commands_csv", "commands.csv"), ("report_csv", "report.csv")):
        if engine_artifacts.get(key) and (out_dir / name).is_file():
            artifacts[key] = name                               # what reached the pack and what it sent out
    if judged:
        # what a tripped voltage protection did until it recovered or the run ended, as a file of its own next to the
        # logs (recovery_advice.json, bms_core/recovery.py). Information for a person who chooses a recovery level: the
        # record below does not name it, and its results stay the DUT's.
        # Since 2026-11-29 the file also tells the charge a load asked for while the charge FET was off, with or
        # without a declared load that regenerates (without one nothing judges it, and the file says so; for a pack
        # with separate charge and discharge paths nothing judges it either way, and the file says why).
        from bms_core.recovery import run_advice
        run_advice(spec.verifies, rs, out_dir, diode=body_diode_of(cond), scenario_id=spec.id, parallel=fets_in_parallel(cond),
                   schedule=cond.current_schedule, starts_off=startup_of(cond) is not None,
                   charger=(job.get("stimulus") or {}).get("charger") is not None,
                   regeneration=regeneration_declared(cond))
    record = {
        "run_id": out_dir.name,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "tier": "B",
        "scenario": {"id": spec.id, "version": spec.version, "sha256": spec.sha256(), "title": spec.title,
                     "path": str(scenario_path) if scenario_path else None, "expect": spec.expect,
                     "verifies": spec.verifies, "generator": spec.generator,
                     "pack": (job or {}).get("pack", spec.pack), "stimulus": (job or {}).get("stimulus", spec.stimulus),
                     "faults": (job or {}).get("faults", [])},
        "reqset": rs.summary() | {"path": str(rs.path)},
        "dut": {"entry": desc.get("entry"), "sources": sources, "include_dirs": pf.include_dirs,
                "sources_sha256": _sha_files([_resolve(s) for s in sources]) if sources else None,
                "params_sha256": _json_sha(dut_params),
                "descriptor_sha256": _json_sha(desc),
                "files": pf.sources, "missing": pf.missing, "host_build": pf.host_build,
                "interface_verified": pf.interface_verified, "interface_note": pf.interface_note,
                "problem": problem.to_dict() if problem else None},
        "engine": engine,
        "harness": {"bms_core": __version__, "ts_s": rs.ts_s, "adapter": used_adapter},
        "results": {"verdict": verdict, "basis": sorted({c.basis for c in checks}), "checks": [c.to_dict() for c in checks],
                    # run information, not a check: gates only the outcome checks (CHK-PLANT-VALIDITY appears only then)
                    "plant_envelope": envelope,
                    "designed_outcome_met": designed_outcome_met(spec.expect, checks),
                    # run information: which verified requirements apply to this run's conditions (NOT_APPLICABLE checks)
                    "applicability": applicability},
        "artifacts": artifacts,
    }
    record["results"].update(record_results)      # safety layer, only when given: setting_checks, hazard_limit_checks
    record.update(record_top)                     # safety layer, only when given or found: profile, settings, provenance
    (out_dir / "run_record.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    return record
