"""Command-line entry point.

    python -m bms_core generate --reqset <set.yaml> [--req ID ...] [--families THR,TIM] [--out dir]
    python -m bms_core run <scenario.yaml|json> --reqset <set.yaml> [--dut-params <json>] [--dll <dll>] [--out runs/] [--ns N --np N --temperature C]
    python -m bms_core suite <dir|file ...> --reqset <set.yaml> [--dut-params] [--dll] [--out <json>] [--ns N --np N --temperature C]
    python -m bms_core mutants --reqset <set.yaml> [--scenarios dir] [--mutants dir] [--out reports/kill_matrix.json]
    python -m bms_core replay <signals.csv> --reqset <set.yaml> --req <REQ-ID> [--ts 0.1] [--tier B]
    python -m bms_core adapter-draft <firmware folder> --send-sources [--backend cli|api] [--work dir] [--attempts N]
                                     [--notes "TEXT" | --notes-file <file>] [--doc <file>[#pages] ...]
                                     [--pdf-as text|pages] [--toolchain msvc|clang]
    python -m bms_core adapter-approve <work dir> --by <name>
    python -m bms_core adapter-descriptor <work dir>
    python -m bms_core gauge-config <file.gg.csv> --reqset <set.yaml> [--temperature C --np N] [--out dir]
    python -m bms_core adapter-gauge <work dir> <file.gg.csv> [--out dir]
    python -m bms_core adapter-settings <work dir> --reqset <set.yaml> [--temperature C --np N] [--out dir]

``run`` executes one Tier A scenario against the DUT DLL and writes a run record.
``suite`` runs a folder of scenarios and writes suite_result.json + .jsonl (one verdict per line).
``mutants`` runs the suite on the baseline DUT and every mutant DLL and writes the kill matrix.
``replay`` evaluates an existing tick log (e.g. exported by MATLAB) against one requirement.

Exit codes (every judging command): 0 = finished, no FAIL (PASS and INCONCLUSIVE, e.g. NOT_APPLICABLE or a
plant-validity gate); 1 = at least one FAIL; 2 = usage error (bad arguments or input files, MATLAB not found) or an
unexpected error; 3 = DUT problem (the DUT could not be built, loaded or called, ended its worker process or did not
return in time: every affected scenario is INCONCLUSIVE with a DUT_* reason code, and the suite / run records are still
written). A FAIL wins over 3. ``mutants``: 1 when a judged mutant survived, else 3 when a mutant's DLL could not be
judged (not run), else 0.
``run`` and ``suite`` take ``--ns / --np / --temperature``: the pack the Tier A run stands for, against which the
applicability of every verified requirement is checked (not declared: not checked); Tier B reads them from the job.
``run``, ``suite``, ``run-b`` and ``suite-b`` take ``--initial-fets on|off`` and ``--startup-s SECONDS``: the state of
the FETs when the run starts. With ``off`` the pack starts with both FETs off and connects by itself: an enable that
is still off is not held against the DUT before it connected or the deadline (default 5 s) is reached, and
CHK-STARTUP-CONNECT judges the deadline. In the closed loop the pack then also starts without current (the job's
``pack.initial_fets``); there the options replace what the scenario's pack section says. ``run`` and ``suite`` then
put a lead-in of nominal input as long as the deadline in front of every scenario (``--lead-in-s`` sets another
length, 0 none): Tier A gives the DUT its inputs whatever the FETs do, and a current before the pack has connected is
an input no pack can have. The same four commands take ``--responses FILE``, the response rules of the pack: what its
enables do after a command from outside or a pack condition, each with a deadline (bms_core/oracle/responses.py).
``adapter-draft`` asks a language model for a host adapter for firmware that does not build on the PC as it is, or with
``--backend rules`` writes it on this PC from the platform's tables without a model (bms_core/adapter_rules.py: nothing
is sent, the board logic of ``--board FILE``, probes before the approval), and ``adapter-approve`` makes the build a
person took (bms_core/adapter_ai.py); neither judges anything. ``adapter-draft``
ends with 0 when a draft built, 3 when none did (a DUT build problem, never a FAIL) and 2 when it could not start.
Its ``--doc FILE`` attaches a reference document to the request (the data sheet, the reference manual or a settings
export of a gauge IC whose register map the platform's virtual gauge does not have; ``file.pdf#12-40,55`` chooses
pages of a PDF): the draft then adds the register front of that IC on top of the virtual gauge (bms_core/adapter_docs.py).
``--pdf-as pages`` sends the chosen pages of a PDF as they are, and the model reads them itself (the way of a PC
without the package that reads PDFs, as the standalone build; both backends take them); ``--toolchain clang`` makes
every build of the adapter with the bundled clang of llvm-mingw in place of MSVC, and the approval and later builds
follow the draft.
``adapter-settings`` writes the DUT configuration from the settings such a draft read from the export of that IC, once
a person approved the adapter (bms_core.gauge_gg.drafted_settings); it judges nothing and ends with 0, or 2 when the
adapter is not approved or lists no settings.
``gauge-config`` reads the data flash export of a gauge IC (.gg.csv) and writes the DUT configuration it stands for
(bms_core/gauge_gg.py), with the slots that differ from the requirement set, and the data flash file of the virtual
gauge for a build (the values that are build constants of its header); it judges nothing and ends with 0.
``adapter-gauge`` builds an approved adapter again with that data flash (bms_core.adapter_ai.gauge_build): the adapter
and its approval stay as they are; 0, or 2 when the adapter is not approved, has no virtual gauge or does not build.
``run``, ``suite`` and ``mutants`` load the DUT in a worker process (bms_core/harness_a/worker.py) and refuse a DLL that
exports bms_dut_step_v2 without a build record that proves its signature check, unless ``--allow-unverified-dll``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from bms_core import __version__
from bms_core.oracle import aggregate, evaluate_trip_requirement
from bms_core.oracle.checks import SignalLog
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[1]

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_DUT = 0, 1, 2, 3


class UsageError(Exception):
    """Bad arguments or input files: the command prints the message and ends with exit code 2."""


def _field(c, name: str):
    return c.get(name) if isinstance(c, dict) else getattr(c, name, None)


def exit_code(verdicts, checks=()) -> int:
    """The exit code of a judging command from its verdicts and checks: 1 when any verdict or check is FAIL, else 3
    when any check carries a DUT_* reason code (the DUT could not be built, loaded or called), else 0."""
    if any(str(v).upper() == "FAIL" for v in verdicts) or any(str(_field(c, "verdict")).upper() == "FAIL" for c in checks):
        return EXIT_FAIL
    from bms_core.evidence.suite import is_dut_problem
    if any(is_dut_problem(_field(c, "reason_code")) for c in checks):
        return EXIT_DUT
    return EXIT_OK


def _sha(p: Path):
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def _read_json(path, what: str) -> dict:
    """A JSON input file of the command (DUT params, DUT descriptor); a missing or unreadable file is a usage error."""
    p = Path(path)
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise UsageError(f"{what} not found: {p}") from None
    except (OSError, ValueError) as e:
        raise UsageError(f"{what} {p} cannot be read: {e}") from None
    if not isinstance(d, dict):
        raise UsageError(f"{what} {p} is not a JSON object")
    return d


def _check_params(params: dict, path: Path, *, need: int | None = None) -> None:
    t, d = params.get("thresholds"), params.get("delays")
    if not isinstance(t, list) or not isinstance(d, list) or len(t) != len(d) or len(t) not in (8, 12):
        raise UsageError(f"DUT params {path}: 'thresholds' and 'delays' must be lists of 8 (v1) or 12 (v2) values")
    if need is not None and len(t) != need:
        raise UsageError(f"DUT params {path}: the closed loop calls the v2 entry and needs 12 thresholds and delays, got {len(t)}")


def _start_condition_args(args) -> dict:
    """The start condition of the FETs given on the command line (--initial-fets, --startup-s), checked: {} when
    neither is given, else {"initial_fets": "on"} or {"initial_fets": "off", "startup_s": <deadline>}. A deadline
    without --initial-fets off, or one that is no number >= 0, is a usage error."""
    from bms_core.oracle.applicability import startup_condition

    try:
        state, deadline = startup_condition(getattr(args, "initial_fets", None), getattr(args, "startup_s", None))
    except ValueError as e:
        raise UsageError(f"--initial-fets / --startup-s: {e}") from None
    if state is None:
        return {}
    return {"initial_fets": state} if deadline is None else {"initial_fets": state, "startup_s": deadline}


def _response_rules_arg(args) -> list:
    """The response rules of the pack given on the command line (--responses FILE: a YAML or JSON file that holds a
    list of rules, or a map with the key ``responses``), checked (bms_core/oracle/responses.py); an empty list without
    the option. A file that cannot be read or a rule that is not one is a usage error."""
    path = getattr(args, "responses", None)
    if not path:
        return []
    import yaml

    from bms_core.dut_build import COMMAND_NAMES
    from bms_core.oracle.responses import response_rules

    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8-sig")
        raw = json.loads(text) if p.suffix.lower() == ".json" else yaml.safe_load(text)
    except FileNotFoundError:
        raise UsageError(f"--responses: file not found: {p}") from None
    except (OSError, ValueError, yaml.YAMLError) as e:
        raise UsageError(f"--responses: {p} cannot be read: {e}") from None
    if isinstance(raw, dict) and "responses" in raw:
        raw = raw["responses"]
    try:
        rules = response_rules(raw, commands=COMMAND_NAMES)
    except ValueError as e:
        raise UsageError(f"--responses {p}: {e}") from None
    if not rules:
        raise UsageError(f"--responses {p}: the file holds no rule")
    return rules


def _declared_conditions(args) -> dict:
    """The pack a Tier A run stands for (--ns / --np / --temperature), for the applicability guard, the start
    condition of its FETs (--initial-fets / --startup-s) and its response rules (--responses); empty = not declared."""
    out = {k: getattr(args, k, None) for k in ("ns", "np")}
    out["temperature_c"] = getattr(args, "temperature", None)
    out = {k: v for k, v in out.items() if v is not None}
    out.update(_start_condition_args(args))
    rules = _response_rules_arg(args)
    if rules:
        out["responses"] = rules
    lead = getattr(args, "lead_in_s", None)
    if lead is not None:
        if not (lead >= 0 and lead != float("inf")):
            raise UsageError(f"--lead-in-s must be a number of seconds >= 0, not {lead!r}")
        out["lead_in_s"] = float(lead)
    if out:
        out["source"] = "declared on the command line"
    return out


def _with_start_condition(spec, args):
    """A closed-loop scenario with the start condition of the FETs and the response rules of the command line in its
    pack section (--initial-fets / --startup-s / --responses of run-b and suite-b); the scenario itself when none is
    given. 'on' takes the keys of the start condition out, so the job is the one of a pack that starts connected."""
    given, rules = _start_condition_args(args), _response_rules_arg(args)
    if not given and not rules:
        return spec
    out = ScenarioSpec.from_dict(spec.to_dict())
    pack = dict(out.pack or {})
    if given:
        pack = {k: v for k, v in pack.items() if k not in ("initial_fets", "startup_s")}
        if given["initial_fets"] == "off":
            pack.update(given)
    if rules:                                   # --responses replaces the rules of the scenario's pack section
        pack["responses"] = rules
    out.pack = pack
    return out


def _git_commit() -> dict:
    try:
        h = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        d = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, timeout=5)
        return {"commit": h.stdout.strip() if h.returncode == 0 else None, "dirty": bool(d.stdout.strip())}
    except Exception:
        return {"commit": None, "dirty": None}


def _new_run_dir(out_root: Path) -> Path:
    """A new, empty RUN-<day>-<n> folder: one more than the highest number of the day in out_root and its
    _obsolete*/ folders, created exclusively, so an id is never reused (bms_core/run_ids.py)."""
    from bms_core.run_ids import new_run_dir
    return new_run_dir(out_root)


def _write_signals_csv(path: Path, log: dict) -> None:
    sigs = [c for c in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c") if c in log]
    chans = [c for c in ("cov", "cuv", "occ", "ocd", "ot", "ut") if f"trip_{c}" in log]
    cols = (["t"] + sigs + ["status"] + [f"trip_{c}" for c in chans]
            + ["charge_enable", "discharge_enable", "fault_mask"] + [f"count_{c}" for c in chans])
    floats = set(["t"] + sigs)
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(cols) + "\n")
        for k in range(len(log["t"])):
            fh.write(",".join(repr(float(log[c][k])) if c in floats else str(int(log[c][k])) for c in cols) + "\n")


def _write_telemetry_csv(path: Path, log: dict, columns=None) -> bool:
    """telemetry.csv: what the firmware has, tick by tick (the columns of the optional telemetry entry of the DUT,
    contracts/signals_csv/1, part 1.1). Written only for a DUT with that entry; returns whether it was written.
    With ``columns`` the same writer writes commands.csv (COMMAND_COLUMNS) and report.csv (REPORT_COLUMNS)."""
    from bms_core.harness_a.dll_runner import TELEMETRY_COLUMNS
    cols = [c for c in (TELEMETRY_COLUMNS if columns is None else columns) if c in log]
    if not cols:
        return False
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(",".join(["t"] + cols) + "\n")
        for k in range(len(log["t"])):
            fh.write(",".join(repr(float(log[c][k])) for c in ["t"] + cols) + "\n")
    return True


def _dut(args):
    """DUT configuration + DLL path from the CLI arguments (DUT data: the oracle never sees it). A params file that is
    missing or malformed is a usage error; whether the DLL can be judged is decided by open_dut (DUT_* reason codes)."""
    from bms_core.harness_a import DutConfig
    from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V2

    params_path = Path(args.dut_params) if getattr(args, "dut_params", None) else ROOT / "dut" / "dut_params.json"
    params = _read_json(params_path, "DUT params")
    _check_params(params, params_path)
    try:
        cfg = DutConfig.from_flat(params["thresholds"], params["delays"])
    except (TypeError, ValueError) as e:
        raise UsageError(f"DUT params {params_path}: {e}") from None
    is_v2 = str(params.get("interface", "")).startswith("bms_dut_step_v2")
    dll_path = Path(args.dll) if getattr(args, "dll", None) else (DEFAULT_DLL_V2 if is_v2 else DEFAULT_DLL)
    return cfg, dll_path, params_path


def _print_dut_problem(problem: dict | None, indent: str = "  ") -> None:
    if problem:
        print(f"{indent}DUT problem {problem.get('reason_code')}: {problem.get('reason')}", flush=True)
        print(f"{indent}(not a FAIL of the DUT's logic: every affected scenario is INCONCLUSIVE; exit code {EXIT_DUT})", flush=True)


def _print_internal_state_note(build_record: dict | None, where: str, indent: str = "  ") -> None:
    """The note for firmware that keeps state in static or global variables, and for firmware with a drafted adapter
    the note about the compiler warnings in the firmware's own files, which that build counts instead of refusing
    (bms_core.dut_build.warn_only_note). Run information, never a verdict."""
    from bms_core.dut_build import internal_state_note, warn_only_note
    note = internal_state_note((build_record or {}).get("internal_state"), where=where)
    if note:
        print(f"{indent}{note}", flush=True)
    note = warn_only_note(build_record)
    if note:
        print(f"{indent}{note}", flush=True)


def _print_adapter_note(dll_path, indent: str = "  ") -> None:
    """The note for a DUT built with an adapter that a language model drafted (run information, never a verdict)."""
    from bms_core.adapter_ai import adapter_note
    note = adapter_note(dll_path)
    if note:
        print(f"{indent}{note}", flush=True)


def _print_descriptor_adapter_note(args, indent: str = "  ") -> None:
    """The same note for a closed-loop run: its descriptor lies next to the approved build of an adapter."""
    from bms_core.adapter_ai import descriptor_note
    note = descriptor_note(args.dut_desc) if getattr(args, "dut_desc", None) else None
    if note:
        print(f"{indent}{note}", flush=True)


def _load_specs(paths) -> list[ScenarioSpec]:
    specs: list[ScenarioSpec] = []
    for p in paths:
        p = Path(p)
        files = sorted(list(p.glob("*.yaml")) + list(p.glob("*.yml")) + list(p.glob("*.json"))) if p.is_dir() else [p]
        for f in files:
            specs.append(ScenarioSpec.load(f))
    return specs


def _print_checks(checks) -> None:
    for c in checks:
        print(f"  {c.check_id:28s} {c.verdict:12s} {c.reason_code}")


def _print_engine_notes(eng: dict, indent: str = "  ") -> None:
    """Engine run information of a Tier B run (result.json from 2026-11-02 on; absent in older results): never verdicts."""
    from bms_core.adapters import engine_notes
    notes = engine_notes(eng)
    if notes["hyst_ignored"]:
        print(f"{indent}engine: pack.initial_hysteresis_state ignored (cell stage {(eng or {}).get('cell_stage', '?')} "
              f"has no hysteresis model)", flush=True)
    for w in notes["warnings"]:
        print(f"{indent}engine warning: {w}", flush=True)


# ---------------------------------------------------------------------------- commands
def cmd_run(args) -> int:
    """One Tier A scenario -> run record. A DUT that cannot be judged still gets a run record (INCONCLUSIVE, CHK-DUT
    with a DUT_* reason code, no signals.csv) and exit code 3."""
    from bms_core.evidence.suite import DutCallError, dut_problem_check, evaluate_scenario, open_dut
    from bms_core.oracle import INCONCLUSIVE
    from bms_core.oracle.applicability import applicability_record, assess, tier_a_conditions
    from bms_core.scenarios import realise_tier_a

    spec = ScenarioSpec.load(args.scenario)
    rs = load_requirement_set(args.reqset)
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    missing = [v for v in spec.verifies if v not in req_by_id]
    if missing:
        print(f"ERROR: scenario verifies unknown requirement ids {missing}", file=sys.stderr)
        return EXIT_USAGE
    try:
        realise_tier_a(spec, req_by_id)                  # a scenario that cannot be realised is a usage error: no run folder
    except (ValueError, KeyError, IndexError) as e:
        print(f"ERROR: scenario {spec.id} cannot be realised for Tier A: {e}", file=sys.stderr)
        return EXIT_USAGE
    cfg, dll_path, params_path = _dut(args)
    cond = tier_a_conditions(_declared_conditions(args))
    dut = open_dut(dll_path, entry=args.entry, cfg=cfg, allow_unverified=args.allow_unverified_dll)

    out_root = Path(args.out) if args.out else ROOT / "runs"
    out_dir = _new_run_dir(out_root)
    run_id = out_dir.name

    problem, log = dut.problem, None
    try:
        if problem is None:
            try:
                verdict, checks, log = evaluate_scenario(dut.dll, cfg, spec, req_by_id, rs, ts_s=rs.ts_s, conditions=cond)
            except DutCallError as e:
                problem = e.problem
    finally:
        dut.close()                                   # the DUT's worker process
    if problem is not None:
        verdict, checks = INCONCLUSIVE, [dut_problem_check(spec.verifies, problem)]
    artifacts = {}
    if log is not None:
        _write_signals_csv(out_dir / "signals.csv", log)
        artifacts["signals_csv"] = "signals.csv"
        if _write_telemetry_csv(out_dir / "telemetry.csv", log):
            artifacts["telemetry_csv"] = "telemetry.csv"
        from bms_core.harness_a.dll_runner import COMMAND_COLUMNS, REPORT_COLUMNS
        if _write_telemetry_csv(out_dir / "commands.csv", log, COMMAND_COLUMNS):      # what the DUT was given from outside
            artifacts["commands_csv"] = "commands.csv"
        if _write_telemetry_csv(out_dir / "report.csv", log, REPORT_COLUMNS):         # what the firmware sent out
            artifacts["report_csv"] = "report.csv"
    record = {
        "run_id": run_id,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "tier": "A",
        "scenario": {"id": spec.id, "version": spec.version, "sha256": spec.sha256(), "path": str(Path(args.scenario)),
                     "ticks": int(len(log["t"])) if log is not None else 0, "expect": spec.expect, "verifies": spec.verifies,
                     "generator": spec.generator},
        "reqset": rs.summary() | {"path": str(rs.path)},
        # the build record next to the DLL is checked against it (open_dut); build_record_status says what was found
        "dut": {"dll": str(dll_path), "dll_sha256": dut.sha256, "entry": args.entry,
                "interface": getattr(dut.dll, "interface", None),
                "build_record": dut.build.get("record"), "build_record_status": dut.build.get("status"),
                "interface_check": dut.interface_check or None, "isolation": dut.isolation or None,
                "problem": problem.to_dict() if problem is not None else None,
                "params_path": str(params_path), "params_sha256": _sha(params_path),
                "git": _git_commit()},
        "harness": {"bms_core": __version__, "python": platform.python_version(), "numpy": np.__version__,
                    "ts_s": rs.ts_s, "host": platform.node(), "os": platform.platform()},
        "results": {"verdict": verdict,
                    "basis": sorted({c.basis for c in checks}),
                    "checks": [c.to_dict() for c in checks],
                    # run information: which verified requirements apply to the declared conditions (NOT_APPLICABLE checks)
                    "applicability": applicability_record(assess([req_by_id[rid] for rid in spec.verifies], cond), cond)},
        "artifacts": artifacts,
    }
    (out_dir / "run_record.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    print(f"{run_id}  {spec.id}  {verdict}")
    _print_checks(checks)
    _print_dut_problem(problem.to_dict() if problem is not None else None)
    _print_internal_state_note(dut.info().get("build_record"), "host")
    _print_adapter_note(dll_path)
    print(f"  -> {out_dir / 'run_record.json'}")
    _shutdown_private_engine()
    return exit_code([verdict], checks)


def cmd_long_run(args) -> int:
    """One long run (bms_core/long_run.py): every tick executed with a quasi-static pack, a sparse log and an event
    list, in a process of its own. Nothing is judged. Exit code 0 when the run reached its end or its stop rule, 3 for
    a DUT problem: a DUT that cannot be loaded (no run is made), or one that ended the run (a call that raised or did
    not return, or a DUT that ended its process); the record, the event list and the log are written in both cases."""
    from bms_core.evidence.suite import open_dut
    from bms_core.long_run import (END_DUT_PROBLEM, EVENTS_NAME, LOG_NAME, RECORD_NAME, STEP_TIME_LIMIT_S, load_profile,
                                   new_long_dir, plan, run_long_isolated, span)
    from bms_core.report.long_run import plot_long_run

    rs = load_requirement_set(args.reqset)
    try:
        profile = load_profile(args.profile)
        grid = plan(profile, rs.ts_s)
    except ValueError as e:
        raise UsageError(f"long-run profile {args.profile}: {e}") from None
    step_time_limit = STEP_TIME_LIMIT_S if args.step_time_limit is None else args.step_time_limit
    if not step_time_limit > 0:
        raise UsageError("--step-time-limit must be a positive number of seconds")
    cfg, dll_path, params_path = _dut(args)
    dut = open_dut(dll_path, entry="caller", cfg=cfg, allow_unverified=args.allow_unverified_dll)    # checked in a worker process
    try:
        problem, interface, info = dut.problem, getattr(dut.dll, "interface", None), dut.info()
    finally:
        dut.close()
    if problem is not None:
        print(f"long-run {profile.id}: no run was made")
        print(f"  DUT problem {problem.reason_code}: {problem.reason}")
        print(f"  (exit code {EXIT_DUT})")
        return EXIT_DUT
    if interface != "v2":
        raise UsageError(f"a long run needs a DUT with the v2 interface; {dll_path} has {interface}")
    out_dir = new_long_dir(Path(args.out) if args.out else ROOT / "runs")
    print(f"{out_dir.name}  {profile.id}: {span(profile.duration_s)} planned ({grid['ticks']} ticks of {rs.ts_s:g} s), every "
          "tick is executed", flush=True)
    days_shown = [0]

    def progress(done_s: float, planned_s: float) -> None:
        if int(done_s // 86400) > days_shown[0]:
            days_shown[0] = int(done_s // 86400)
            print(f"  {days_shown[0]} d of {planned_s / 86400:.2f} d simulated", flush=True)

    record = run_long_isolated(
        profile, dll_path, cfg, out_dir, ts_s=rs.ts_s, dll_sha256=dut.sha256, allow_unverified=args.allow_unverified_dll,
        step_time_limit_s=step_time_limit, progress=progress,
        dut={"dll": str(dll_path), "dll_sha256": dut.sha256, "build_record_status": dut.build.get("status"),
             "params_path": str(params_path), "params_sha256": _sha(params_path),
             "reqset": rs.summary() | {"path": str(rs.path)}, "git": _git_commit()})
    plot = plot_long_run(out_dir)
    for sentence in record["summary"]:
        print(f"  {sentence}")
    n_events = record["events"]["count"]
    print(f"  {n_events} event{'' if n_events == 1 else 's'}, {record['log']['rows']} logged rows, "
          f"{record['run']['wall_s']:.1f} s of computing")
    print(f"  not judged: {record['note']}")
    _print_internal_state_note(info.get("build_record"), "host")
    _print_adapter_note(dll_path)
    print(f"  -> {out_dir / RECORD_NAME}, {EVENTS_NAME}, {LOG_NAME}" + (f", {plot.name}" if plot else ""))
    if record["run"]["end"] == END_DUT_PROBLEM:
        print(f"  (a DUT problem ended the run; exit code {EXIT_DUT})")
        return EXIT_DUT
    return EXIT_OK


def _shutdown_private_engine() -> None:
    """A private MATLAB engine started during this command must not outlive it (a shared one is left alone)."""
    try:
        from bms_core.adapters import shutdown_engine
        msg = shutdown_engine()
        if msg not in ("no engine",) and not msg.startswith("left"):
            print(f"  (private MATLAB engine: {msg})")
    except Exception:
        pass


def cmd_replay(args) -> int:
    rs = load_requirement_set(args.reqset)
    req = oracle_view(rs.by_id(args.req))
    slog = SignalLog.from_csv(args.signals, float(args.ts or rs.ts_s))
    checks = evaluate_trip_requirement(req, slog, tier=args.tier)
    verdict = aggregate(checks)
    print(f"{Path(args.signals).name}  {args.req}  {verdict}")
    for c in checks:
        print(f"  {c.check_id:28s} {c.verdict:12s} {c.reason_code}  expected={c.expected} measured={c.measured}")
    return exit_code([verdict], checks)


def cmd_generate(args) -> int:
    from bms_core.generator import generate

    rs = load_requirement_set(args.reqset)
    if args.req:
        reqs = [oracle_view(rs.by_id(i)) for i in args.req]
    else:
        reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=args.temperature, np_cells=args.np, tier="A")]
    # fail-safe requirements are not channel-specific: always offer them to the generator
    have = {r["id"] for r in reqs}
    reqs += [oracle_view(r) for r in rs.requirements
             if r.usable and r.id not in have and oracle_view(r).get("kind") == "fail_safe"]
    specs = generate(reqs, families=args.families.split(",") if args.families else None)
    out_dir = Path(args.out) if args.out else ROOT / "scenarios" / "generated" / rs.id
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in specs:
        s.save(out_dir / f"{s.id}.yaml")
    fam: dict = {}
    for s in specs:
        fam[s.generator["family"]] = fam.get(s.generator["family"], 0) + 1
    print(f"generated {len(specs)} scenarios into {out_dir}  " + " ".join(f"{k}={v}" for k, v in sorted(fam.items())))
    return 0


def _suite_exit_code(results) -> int:
    """Exit code of a suite from its scenario results (objects or dicts with verdict, reason_codes, checks)."""
    verdicts = [_field(r, "verdict") for r in results]
    checks = [c for r in results for c in (_field(r, "checks") or [])]
    checks += [{"reason_code": code} for r in results for code in (_field(r, "reason_codes") or [])]
    return exit_code(verdicts, checks)


def cmd_suite(args) -> int:
    """A folder of Tier A scenarios -> suite_result.json + .jsonl. A DUT that cannot be judged still gets both files,
    every scenario INCONCLUSIVE with a DUT_* reason code, and exit code 3."""
    from bms_core.evidence import run_suite

    rs = load_requirement_set(args.reqset)
    specs = _load_specs(args.scenarios)
    if not specs:
        print("ERROR: no scenarios found", file=sys.stderr)
        return EXIT_USAGE
    cfg, dll_path, _ = _dut(args)
    resolution = None
    if args.dut_desc:                     # the descriptor of the DUT: its optional measurement_resolution
        try:
            resolution = json.loads(Path(args.dut_desc).read_text(encoding="utf-8-sig")).get("measurement_resolution")
        except (OSError, ValueError, AttributeError) as e:
            print(f"ERROR: --dut-desc {args.dut_desc}: {e}", file=sys.stderr)
            return EXIT_USAGE
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else ROOT / "runs" / f"SUITE-{stamp}" / "suite_result.json"
    try:
        sr = run_suite(specs, rs, cfg, dll_path, out=out, entry=args.entry, conditions=_declared_conditions(args),
                       allow_unverified=args.allow_unverified_dll, measurement_resolution=resolution)
    except ValueError as e:
        if resolution is None:
            raise
        print(f"ERROR: the measurement resolution of {args.dut_desc} cannot be used: {e}", file=sys.stderr)
        return EXIT_USAGE
    jsonl = out.with_suffix(".jsonl")
    with jsonl.open("w", encoding="utf-8") as fh:
        for r in sr.results:
            fh.write(json.dumps({"scenario_id": r.scenario_id, "family": r.family, "variant": r.variant,
                                 "verifies": r.verifies, "expect": r.expect, "verdict": r.verdict,
                                 "reason_codes": r.reason_codes, "ticks": r.ticks}) + "\n")
    added = len(sr.results) - len(specs)       # run_suite adds the probes of a declared measurement resolution (family RES)
    print(f"suite: {len(sr.results)} scenarios"
          + (f" ({len(specs)} of the folder and {added} probe(s) of the measurement resolution)" if added > 0 else "")
          + f", DUT {dll_path.name} sha {(sr.dut_dll_sha256 or 'none')[:12]}, reqset {rs.id}")
    if resolution:
        from bms_core.evidence.suite import resolution_text
        print(f"  measurement resolution declared by the DUT: {resolution_text(resolution)}; a FAIL these steps explain "
              "is INCONCLUSIVE (BELOW_RESOLUTION)")
    _print_dut_problem(sr.dut_problem)
    _print_internal_state_note((sr.dut_check or {}).get("build_record"), "host")
    _print_adapter_note(dll_path)
    na = (sr.applicability or {}).get("not_applicable") or []
    if na:
        print(f"  not applicable to the declared conditions (NOT_APPLICABLE, judged for nothing): {', '.join(na)}")
    print(f"  {'family':8s} {'PASS':>5s} {'FAIL':>5s} {'INCONCL':>8s}")
    for fam, c in sr.by_family().items():
        print(f"  {fam:8s} {c.get('PASS', 0):5d} {c.get('FAIL', 0):5d} {c.get('INCONCLUSIVE', 0):8d}")
    c = sr.counts
    print(f"  {'total':8s} {c.get('PASS', 0):5d} {c.get('FAIL', 0):5d} {c.get('INCONCLUSIVE', 0):8d}")
    for r in sr.results:
        if r.verdict != "PASS" and not sr.dut_problem:
            print(f"  {r.verdict:12s} {r.scenario_id:34s} {','.join(r.reason_codes)}")
    print(f"  -> {out}")
    print(f"  -> {jsonl}")
    return _suite_exit_code(sr.results)


def cmd_mutants(args) -> int:
    from bms_core.evidence import discover_mutants, run_kill_matrix, to_markdown
    from bms_core.evidence.suite import open_dut

    rs = load_requirement_set(args.reqset)
    specs = _load_specs([args.scenarios or (ROOT / "scenarios" / "generated" / rs.id)])
    cfg, dll_path, _ = _dut(args)
    base = open_dut(dll_path, entry=args.entry, cfg=cfg, allow_unverified=args.allow_unverified_dll)
    base.close()
    if base.problem is not None:                         # no kill matrix against a baseline that cannot be judged
        print(f"ERROR: baseline DUT {dll_path}: {base.problem.reason_code}: {base.problem.reason}", file=sys.stderr)
        return EXIT_DUT
    mutants = discover_mutants(Path(args.mutants))
    if not mutants:
        print(f"ERROR: no mutant DLLs under {args.mutants} (run tools/mutants/make_mutants.py)", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else ROOT / "reports" / "kill_matrix.json"
    rep = run_kill_matrix(specs, rs, cfg, dll_path, mutants, out_json=out, out_md=out.with_suffix(".md"), entry=args.entry,
                          allow_unverified=args.allow_unverified_dll)
    print(to_markdown(rep))
    print(f"-> {out}")
    print(f"-> {out.with_suffix('.md')}")
    if rep["summary"]["survived"]:
        return EXIT_FAIL                                # a judged mutant survived: a blind spot of the suite
    if rep["summary"].get("not_run"):
        print(f"  {len(rep['summary']['not_run'])} mutant(s) not run: the DUT check refused their DLL (exit code {EXIT_DUT})")
        return EXIT_DUT
    return EXIT_OK


def cmd_dut_config(args) -> int:
    """Derive a DUT configuration from the requirement set (the UI's 'apply recommended values')."""
    from bms_core.dut_config import derive_dut_config, write_dut_config
    from bms_core.harness_a.dll_runner import CHANNELS_V1, CHANNELS_V2

    rs = load_requirement_set(args.reqset)
    cfg = derive_dut_config(rs, temperature_c=args.temperature, np_cells=args.np,
                            channels=CHANNELS_V2 if args.interface == "v2" else CHANNELS_V1)
    write_dut_config(cfg, Path(args.out))
    print(f"wrote {args.out}: thresholds={cfg['thresholds']} delays={cfg['delays']}")
    print("  from " + ", ".join(f"{ch}:{rid}" for ch, rid in cfg["derived_from"]["requirements"].items()))
    return 0


def cmd_generate_b(args) -> int:
    from bms_core.generator_b import default_stage, generate_closed_loop, load_stage_plant, shipped_stage
    from bms_core.oracle.plant_validity import validity_text

    rs = load_requirement_set(args.reqset)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=args.temperature, np_cells=args.np, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    stage = (args.cell_stage or default_stage()).upper()
    log: list[str] = []
    try:
        specs = generate_closed_loop(reqs, ns=args.ns, np_cells=args.np, temperature_c=args.temperature, cell_stage=stage, log=log)
    except ValueError as e:            # no design exists on this stage (e.g. no SOC reaches a voltage condition): nothing written
        print(f"ERROR: cell stage {stage}: no closed-loop scenarios generated, nothing written: {e}", file=sys.stderr)
        return 2
    out_dir = Path(args.out) if args.out else ROOT / "scenarios" / "generated_b" / rs.id
    out_dir.mkdir(parents=True, exist_ok=True)
    for s in specs:
        s.save(out_dir / f"{s.id}.yaml")
    shipped = shipped_stage()
    print(f"cell stage {stage}" + (" (given)" if args.cell_stage else
                                   " (default: " + ("shipped stage, engine/plant/shipped_stage.json"
                                                    if shipped and str(shipped["stage"]).upper() == stage else "fallback") + ")")
          + f": {validity_text(load_stage_plant(stage, temperature_c=args.temperature).validity)}")
    for msg in log:                      # e.g. whether the positive control of the plant validity gate was generated, and why not
        print(f"generator: {msg}")
    print(f"generated {len(specs)} closed-loop scenarios into {out_dir}: " + ", ".join(s.id for s in specs))
    stale = sorted(p.name for p in out_dir.glob("*.yaml") if p.stem not in {s.id for s in specs})
    if stale:                            # never deleted here: they may be hand-made; a stale generated file breaks the snapshot test
        print(f"WARNING: {len(stale)} scenario file(s) in {out_dir} were not written by this generation: {', '.join(stale)}")
    return 0


def _tier_b_inputs(args) -> tuple[dict, dict]:
    """DUT params and descriptor of run-b / suite-b; a missing or malformed file is a usage error. Whether the DUT the
    descriptor names can be built is decided per run by the pre-flight of run_tier_b (DUT_* reason codes)."""
    params_path = Path(args.dut_params) if args.dut_params else ROOT / "dut" / "dut_params_v2.json"
    desc_path = Path(args.dut_desc) if args.dut_desc else ROOT / "dut" / "dut_v2_example.json"
    dut_params = _read_json(params_path, "DUT params")
    _check_params(dut_params, params_path, need=12)
    return dut_params, _read_json(desc_path, "DUT descriptor")


def _num_text(x, fmt: str = ".1f") -> str:
    try:
        return format(float(x), fmt)
    except (TypeError, ValueError):
        return "n/a"


def _print_not_applicable(spec, rs, indent: str = "  ") -> None:
    """Before MATLAB starts: the verified requirements whose applicability excludes the scenario's pack (their checks
    will be NOT_APPLICABLE, judged for nothing)."""
    from bms_core.oracle.applicability import assess
    from bms_core.tier_b import scenario_conditions

    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    res = assess([req_by_id[rid] for rid in spec.verifies if rid in req_by_id], scenario_conditions(spec))
    for rid, a in res.items():
        if not a["applicable"]:
            print(f"{indent}note: {rid} does not apply to this run ({'; '.join(a['violations'])}): it will be NOT_APPLICABLE", flush=True)


def _is_matlab_missing(rec: dict) -> bool:
    return str(((rec or {}).get("engine") or {}).get("adapter_exception") or "") == "MatlabNotFound"



def _toolchain_kw(args) -> dict:
    """The toolchain keyword for run_tier_b: only when it is not the default (MSVC), so a call stays as before."""
    tc = getattr(args, "toolchain", "msvc") or "msvc"
    return {} if tc == "msvc" else {"toolchain": tc}

def cmd_suite_b(args) -> int:
    """Run a folder of closed-loop scenarios sequentially (MATLAB batch) and write a Tier B suite result. A DUT that
    cannot be built is found by the pre-flight before MATLAB starts: every run still gets its run record and the suite
    its result files, every scenario INCONCLUSIVE with a DUT_* reason code, exit code 3."""
    from bms_core import tier_b
    from bms_core.evidence.suite import ScenarioResult, SuiteResult

    rs = load_requirement_set(args.reqset)
    specs = [_with_start_condition(s, args) for s in _load_specs(args.scenarios) if s.tier == "B"]
    if not specs:
        print("ERROR: no Tier B scenarios found", file=sys.stderr)
        return EXIT_USAGE
    dut_params, dut_desc = _tier_b_inputs(args)
    sources = dut_desc.get("sources") if isinstance(dut_desc.get("sources"), list) else []
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_root = Path(args.out) if args.out else ROOT / "runs" / f"SUITE-B-{stamp}"
    out_root.mkdir(parents=True, exist_ok=True)
    sr = SuiteResult(created_utc=datetime.now(timezone.utc).isoformat(), dut_dll=", ".join(str(s) for s in sources),
                     dut_dll_sha256="", reqset_id=rs.id, reqset_sha256=rs.sha256, dut_entry=str(dut_desc.get("entry") or ""))
    matlab_missing = []
    for k, spec in enumerate(specs, 1):
        run_dir = _new_run_dir(ROOT / "runs")
        print(f"[{k}/{len(specs)}] {spec.id} ...", flush=True)
        _print_not_applicable(spec, rs, indent="      ")
        rec = tier_b.run_tier_b(spec, rs, dut_desc, dut_params, out_dir=run_dir, timeout_s=args.timeout,
                                coverage=not args.no_coverage, adapter=args.adapter,
                                **_toolchain_kw(args))
        res = rec.get("results") or {}
        checks = res.get("checks") or []
        sr.results.append(ScenarioResult(
            scenario_id=spec.id, family=spec.generator.get("family", "CL"), variant=spec.generator.get("variant", "?"),
            verifies=list(spec.verifies), expect=spec.expect, verdict=res.get("verdict", "INCONCLUSIVE"),
            ticks=int((rec.get("engine") or {}).get("ticks") or 0),
            reason_codes=sorted({c.get("reason_code") for c in checks if c.get("reason_code") not in (None, "OK")}),
            checks=checks, scenario_sha256=spec.sha256(), run_id=run_dir.name))
        sr.dut_dll_sha256 = (rec.get("dut") or {}).get("sources_sha256") or ""
        print(f"      {res.get('verdict')}  ({run_dir.name}, {', '.join(sr.results[-1].reason_codes) or 'all checks OK'})", flush=True)
        _print_dut_problem((rec.get("dut") or {}).get("problem"), indent="      ")
        _print_engine_notes(rec.get("engine") or {}, indent="      ")
        if _is_matlab_missing(rec):
            matlab_missing.append(spec.id)
    sr.save(out_root / "suite_result.json")
    with (out_root / "suite_result.jsonl").open("w", encoding="utf-8") as fh:
        for r in sr.results:
            fh.write(json.dumps({"scenario_id": r.scenario_id, "variant": r.variant, "verifies": r.verifies, "expect": r.expect,
                                 "verdict": r.verdict, "reason_codes": r.reason_codes, "ticks": r.ticks, "run_id": r.run_id}) + "\n")
    print(f"suite-b: {sr.counts}  -> {out_root / 'suite_result.json'}")
    _print_descriptor_adapter_note(args)
    _shutdown_private_engine()
    rc = _suite_exit_code(sr.results)
    if rc == EXIT_OK and matlab_missing:
        print("ERROR: MATLAB R2026a was not found, so no scenario was simulated (set BMS_MATLAB_EXE)", file=sys.stderr)
        return EXIT_USAGE
    return rc


def cmd_run_b(args) -> int:
    """Tier B: closed-loop scenario through MATLAB (batch adapter), judged by the oracle. The run record is written in
    every case; a DUT problem (pre-flight or engine) gives exit code 3."""
    from bms_core import tier_b

    spec = _with_start_condition(ScenarioSpec.load(args.scenario), args)
    rs = load_requirement_set(args.reqset)
    dut_params, dut_desc = _tier_b_inputs(args)
    out_root = Path(args.out) if args.out else ROOT / "runs"
    out_dir = _new_run_dir(out_root)
    _print_not_applicable(spec, rs)
    record = tier_b.run_tier_b(spec, rs, dut_desc, dut_params, out_dir=out_dir, scenario_path=Path(args.scenario),
                               timeout_s=args.timeout, coverage=not args.no_coverage, adapter=args.adapter,
                               **_toolchain_kw(args))
    verdict = record["results"]["verdict"]
    eng = record["engine"]
    print(f"{out_dir.name}  {spec.id}  {verdict}   ({eng.get('adapter') or record['harness'].get('adapter') or 'no adapter'}: "
          f"{eng.get('engine_status')}, {eng.get('ticks', '?')} ticks, sim {_num_text(eng.get('sim_wall_s'))} s, "
          f"total {_num_text(eng.get('wall_s'))} s)")
    for c in record["results"]["checks"]:
        print(f"  {c['check_id']:28s} {c['verdict']:12s} {c['reason_code']}")
    _print_dut_problem((record.get("dut") or {}).get("problem"))
    dut_rec = record.get("dut") or {}
    if dut_rec.get("interface_verified") is False and not dut_rec.get("problem"):
        print(f"  WARNING: the DUT's entry signature was not verified on the host ({dut_rec.get('interface_note')}); "
              f"Simulink's own build only warns on a mismatching signature", flush=True)
    from bms_core.dut_build import closed_loop_note_where
    _print_internal_state_note((dut_rec.get("host_build") or {}).get("record"), closed_loop_note_where(record))
    _print_descriptor_adapter_note(args)
    env = record["results"].get("plant_envelope")
    if env:
        print(f"  plant envelope: {env.get('summary', env.get('status'))}")
    _print_engine_notes(eng)                       # run information, not verdicts (absent in older engine results)
    from bms_core.recovery import advice_lines, read_advice
    for line in advice_lines(read_advice(out_dir)):       # what a tripped protection and the body diodes did: information
        print(line)
    print(f"  -> {out_dir / 'run_record.json'}")
    if _is_matlab_missing(record):
        err = f"{eng.get('error')}"
        print(f"ERROR: {err}" + ("" if "BMS_MATLAB_EXE" in err else " (set BMS_MATLAB_EXE)"), file=sys.stderr)
        return EXIT_USAGE
    if any(c.get("reason_code") == "SCENARIO_INVALID" for c in record["results"]["checks"]) and exit_code([verdict], record["results"]["checks"]) == EXIT_OK:
        print("ERROR: the closed loop cannot run this scenario (see CHK-SCENARIO)", file=sys.stderr)
        return EXIT_USAGE
    return exit_code([verdict], record["results"]["checks"])


def cmd_report(args) -> int:
    """Self-contained HTML report from suite results, run folders and the kill matrix."""
    from bms_core.report import build_report

    from bms_core.evidence.suite import latest_suite_file

    suites = [Path(p) for p in (args.suite or [])]
    runs = [Path(p) for p in (args.run or [])]
    if args.latest:
        latest = latest_suite_file(ROOT / "runs")         # by created_utc, not by folder name (SUITE-B-* sorts last)
        if latest:
            suites.append(latest)
        runs += sorted(p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists())
    kill = Path(args.kill) if args.kill else (ROOT / "reports" / "kill_matrix.json" if args.latest else None)
    out = Path(args.out) if args.out else ROOT / "reports" / f"report_{datetime.now().strftime('%Y%m%d-%H%M%S')}.html"
    from bms_core.adapter_ai import report_note       # an adapter behind a DUT, looked up when the report is built

    path = build_report(out=out, suites=suites, runs=runs, kill_matrix=kill, reqset=args.reqset, title=args.title,
                        identification=Path(args.identification) if args.identification else None, dut_notes=report_note,
                        coverage_union=Path(args.coverage_union) if args.coverage_union else None,
                        coverage_union_llvm=Path(args.coverage_union_llvm) if getattr(args, "coverage_union_llvm", None) else None)
    print(f"report: {len(suites)} suite(s), {len(runs)} run(s), kill matrix {'yes' if kill and kill.exists() else 'no'} -> {path} ({path.stat().st_size // 1024} kB)")
    return 0


def cmd_coverage_llvm(args) -> int:
    """Union of the LLVM coverage of Python-engine runs of one clang build (bms_core.pyengine.coverage.union); writes
    coverage_union_llvm.json and the HTML pages in <out>/llvm. Never merged with Simulink Coverage."""
    from bms_core.pyengine.coverage import CoverageError, union
    from bms_core.report.render import coverage_rows

    runs = [Path(p) for p in (args.run or [])] or sorted(p for p in (ROOT / "runs").glob("RUN-*"))
    out = Path(args.out) if args.out else ROOT / "reports" / "coverage"
    try:
        d = union(runs, out)
    except CoverageError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(f"LLVM coverage union over {d['n_runs']} run(s) of DLL {d['dll_sha256'][:12]} "
          f"({len(d['skipped_runs'])} run(s) without LLVM coverage left out):")
    for row in coverage_rows(d):
        print(f"  {row['file']}: line {row['line']}, region {row['region']}, branch {row['branch']}, MC/DC {row['mcdc']}, "
              f"function {row['function']}")
    print(f"-> {out / 'coverage_union_llvm.json'} and {out / 'llvm' / 'index.html'}")
    return 0


def cmd_coverage(args) -> int:
    """Union of the per-run coverage data (.cvt) through MATLAB; writes coverage_union.json + cvhtml. With --tool llvm
    the union of the LLVM coverage of Python-engine runs instead (cmd_coverage_llvm)."""
    if getattr(args, "tool", "simulink") == "llvm":
        return cmd_coverage_llvm(args)
    from bms_core.adapters.batch import matlab_exe

    runs = [Path(p) for p in (args.run or [])] or sorted(p for p in (ROOT / "runs").glob("RUN-*"))
    cvts = [p / "coverage" / "coverage.cvt" for p in runs if (p / "coverage" / "coverage.cvt").exists()]
    if not cvts:
        print("ERROR: no coverage/coverage.cvt in the given runs (run Tier B scenarios with coverage first)", file=sys.stderr)
        return 2
    sources: list[str] = []
    for p in runs:
        rec = p / "run_record.json"
        if rec.exists():
            for s in json.loads(rec.read_text(encoding="utf-8-sig")).get("dut", {}).get("sources", []):
                name = Path(s).name
                if name not in sources:
                    sources.append(name)
    out = Path(args.out) if args.out else ROOT / "reports" / "coverage"
    out.mkdir(parents=True, exist_ok=True)
    cvt_list = "{" + ",".join(f"'{c.resolve().as_posix()}'" for c in cvts) + "}"
    src_list = "{" + ",".join(f"'{s}'" for s in sources) + "}"
    cmd = (f"cd('{ROOT.as_posix()}'); addpath('engine'); "
           f"r = bms_engine.merge_coverage({cvt_list}, '{out.resolve().as_posix()}', {src_list}); exit(0);")
    # MATLAB prints console messages in the OEM code page on Windows (Korean locale here): decode with it
    import locale
    from bms_core.adapters.batch import kill_tree
    enc = locale.getpreferredencoding(False)
    log_path = out / "matlab_merge.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen([str(matlab_exe()), "-batch", cmd], stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
        t0 = time.monotonic()
        while proc.poll() is None:
            if time.monotonic() - t0 > 900:
                kill_tree(proc)
                print(f"ERROR: coverage merge exceeded 900 s; MATLAB process tree killed; see {log_path}", file=sys.stderr)
                return 1
            time.sleep(0.5)
    try:
        (out / "matlab_merge.log").write_text(log_path.read_bytes().decode(enc, errors="replace"), encoding="utf-8")
    except Exception:
        pass
    class _P:  # keeps the result handling below unchanged
        returncode = proc.returncode
    proc = _P()
    res = out / "coverage_union.json"
    d = json.loads(res.read_text(encoding="utf-8", errors="replace")) if res.exists() else {}
    if proc.returncode != 0 or d.get("status") != "ok":
        print(f"ERROR: merge failed (matlab exit {proc.returncode}): {d.get('error', 'no coverage_union.json')}; see {out / 'matlab_merge.log'}", file=sys.stderr)
        return 1
    from bms_core.report.render import coverage_rows
    print(f"coverage union over {len(cvts)} run(s):")
    for row in coverage_rows(d):
        print(f"  {row['file']}: " + ", ".join(f"{m} {row[m]}" for m in ("statement", "decision", "condition", "mcdc")))
    if d.get("html_error"):
        print(f"  (merged cvhtml not available: {d['html_error']}; per-run cvhtml reports are in each RUN-*/coverage/)")
    print(f"  -> {res}")
    return 0


def dll_status(path: Path) -> tuple[bool, str]:
    """(usable, detail) of a shipped DUT DLL for the pre-flight, by the build-record rule of the Tier A DUT check
    (bms_core.evidence.suite.check_build_record, as open_dut applies it): a record that does not describe the DLL, or a
    failed last build in its folder, would make every scenario INCONCLUSIVE with a DUT_* reason."""
    from bms_core.evidence.suite import check_build_record

    path = Path(path)
    if not path.is_file():
        return False, f"missing: run tools/build_dut_dll.ps1 ({path})"
    status, _rec, problem = check_build_record(path)
    what = {"ok": "build record verified", "legacy": "build record of the build script before 2026-11-06 (hash matches; "
            "rebuild with tools/build_dut_dll.ps1 for a full record)", "absent": "no build record"}.get(status, f"build record {status}")
    detail = f"{path} sha {(_sha(path) or '?')[:12]}, {what}"
    if problem is not None:
        detail += f": {problem.reason_code}: {problem.reason} (rebuild with tools/build_dut_dll.ps1)"
    return problem is None, detail


def harness_cache_status(hdir: Path) -> tuple[bool, str]:
    """(usable, detail) of the closed-loop harness cache. Harness builder 0.4.0 keeps one harness per DUT and topology,
    bms_harness_<ns>s<np>p_<DUT key>.slx with its .json sidecar, which is written last: a model without it is an
    unfinished build. The unkeyed bms_harness_<ns>s<np>p.* files of the builders before 0.4.0 are no longer used."""
    hdir = Path(hdir)
    keyed = sorted(h for h in hdir.glob("bms_harness_*.slx") if re.fullmatch(r"bms_harness_\d+s\d+p_[0-9a-f]{8}\.slx", h.name))
    complete = [h for h in keyed if h.with_suffix(".json").is_file()]
    old = [h for h in hdir.glob("bms_harness_*.slx") if re.fullmatch(r"bms_harness_\d+s\d+p\.slx", h.name)]
    detail = ", ".join(h.name for h in complete) if complete else "none yet (the first closed-loop run of a DUT builds its harness, ~1 min)"
    if len(keyed) > len(complete):
        detail += f"; {len(keyed) - len(complete)} without sidecar (unfinished builds, removed by the next build)"
    if old:
        detail += f"; {len(old)} unkeyed harness file(s) of builders before 0.4.0, no longer used (may be deleted)"
    return bool(complete), detail


def _print_adapter_record(record: dict, work: Path) -> None:
    """What a person needs to read before approving a drafted adapter: the mapping, what was left out and what the
    scan of the drafted files found."""
    draft = record.get("draft") or {}
    m = draft.get("mapping") or {}
    print(f"  backend {record['backend']['backend']}, model {record['backend']['model']}; "
          f"{len(record['attempts'])} attempt(s); firmware alone: {record['firmware']['plain_build']['status']}")
    if record.get("toolchain"):                  # an MSVC draft has no such key and prints what it printed
        print(f"  builds of this adapter: {record['toolchain']}")
    asked = record.get("requester_notes")
    if asked:
        print(f"  notes of the requester in every request (rule 13): {asked['bytes']} bytes, sha256 {asked['sha256'][:12]}; "
              "the record holds the text")
    sent = record.get("documents") or []
    if sent:
        from bms_core.adapter_docs import describe, is_pdf_pages
        kept = ("what was sent of each (its text, or the pages of a PDF as they went)" if any(is_pdf_pages(d) for d in sent)
                else "the text of each as it was sent")
        print(f"  documents in every request (rule 14): {len(sent)}; {kept} is in {work.as_posix()}")
        for d in sent:
            print(f"    {describe(d)} -> {d['file']}")
    for a in record["attempts"]:
        what = a.get("backend_error") or a.get("check") or (f"build {a['build']['status']}" if a.get("build") else "no build")
        print(f"    attempt {a['number']}: {' '.join(str(what).split())[:200]}")
    if not draft:
        return
    print(f"  summary: {draft['summary']}")
    print(f"  step: {m.get('step')}")
    for title, key in (("inputs", "inputs"), ("outputs", "outputs"), ("configuration", "configuration")):
        for item in m.get(key) or []:
            print(f"    {title}: {item['contract']} <- {item['firmware']} ({item['how']})")
    print(f"  state: {m.get('state')}")
    for s in m.get("stand_ins") or []:
        print(f"    stand-in {s['header']}: {s['provides']} ({s['why']})")
    for e in m.get("excluded_sources") or []:
        print(f"    left out of the build: {e['path']} ({e['why']})")
    from bms_core.adapter_ai import firmware_warnings_note, parts_note, register_front_of
    if parts_note(record):
        print(f"  {parts_note(record)}")
    registers = m.get("gauge_registers") or []
    if registers:
        print(f"  register front of {register_front_of(record)} (rule 14): {len(registers)} register(s); read each against "
              "the document it names")
        for r in registers:
            print(f"    {r['register']} {r['name']} [{r['kind']}, {r['access']}]: {r['answered_from']} ({r['source']})")
    settings = m.get("gauge_settings") or []
    if settings:
        print(f"  settings read from the export of the gauge IC (rule 14): {len(settings)} of 24 slots; compare each with "
              "the export. Nothing uses them before the approval: then adapter-settings writes the DUT configuration")
        for s in settings:
            print(f"    {s['slot']:<20} {s['value']:>10g} {s['unit']:<5} {s['parameter']} = {s['raw']}; {s['how']} ({s['source']})")
    for label, key in (("assumption", "assumptions"), ("open question", "open_questions")):
        for line in m.get(key) or []:
            print(f"    {label}: {line}")
    for f in draft.get("files") or []:
        print(f"    file {(work / 'adapter' / f['path']).as_posix()} ({f['bytes']} bytes): {f['purpose']}")
    items = record.get("review_items") or []
    print(f"  lines to read first (a comparison that names a contract input, the thresholds or the delays): {len(items)}")
    for it in items[:20]:
        print(f"    {it['path']}:{it['line']}: {it['text']}")
    if firmware_warnings_note(record):
        print(f"  {firmware_warnings_note(record)}")
    probes = record.get("probes")
    if probes:
        _print_probes(probes)


def _print_probes(probes: dict) -> None:
    """The probes of a draft from the tables (bms_core.adapter_rules.RulesBackend.probe): information for the person
    who approves, no verdict."""
    if probes.get("error"):
        print(f"  probes: not run ({probes['error']})")
        return
    t = probes.get("table") or {}
    print(f"  probes before the approval: {t.get('probed')} of {t.get('rows')} stand-in(s) probed, {t.get('passed')} as "
          "their table says")
    for c in (probes.get("system") or {}).get("checks") or []:
        print(f"    {'ok  ' if c['ok'] else 'NOT '} {c['what']}: {c['detail']}")
    for r in probes.get("rows") or []:
        if not r.get("ok"):
            print(f"    NOT  {r['function']}: {r['says']}")
    for b in probes.get("bus") or []:
        what = f"{b['command']}/{b['value']}" if b.get("subcommand") else b["command"]
        where = f" ({', '.join(b['places'])})" if b.get("places") else ""
        print(f"    the virtual gauge does not answer {what}, which the firmware sends{where}")
    frames = probes.get("frames")
    if frames:
        for e in frames.get("can") or []:
            who = "the firmware sent" if e["direction"] == "sent" else "the board sent"
            gaps = (f"every {e['min_gap_ms']} ms" if e["min_gap_ms"] == e["max_gap_ms"]
                    else f"every {e['min_gap_ms']} to {e['max_gap_ms']} ms") if e["frames"] > 1 else "once"
            lost = "".join(f", {e[k]} {k}" for k in ("rejected", "dropped") if e.get(k))
            print(f"    CAN {e['controller']} {e['id']}: {who} {e['frames']} frame(s), {gaps}{lost}; last bytes "
                  f"{e['bytes'] or '(none)'}")
        for p in frames.get("serial") or []:
            print(f"    serial port {p['key']}: the firmware sent {p['bytes']} byte(s) in {p['writes']} write(s); last "
                  f"{p['last'] or '(none)'}")
        for f in frames.get("fields") or []:                       # the lines of the frame table (2026-11-28)
            carried = (f"Pack.{f['value']} from {f['low']:g} to {f['high']:g} (raw {f['raw_low']} to {f['raw_high']})"
                       if f["sent"] else "nothing: no frame went")
            print(f"    field {f['line']}: {f['sent']} frame(s) carried {carried}"
                  + (f", {f['clamped']} kept in range" if f.get("clamped") else ""))
        for s in frames.get("signals") or []:
            print(f"    signal {s['signal']}: 1 in {s['periods_on']} of {frames.get('periods')} period(s), "
                  f"{s['changes']} change(s)" + ("" if s.get("seen") else "; the firmware never sent the frame"))
        for w in frames.get("switches") or []:
            print(f"    {w['line']}: closed in {w['periods_closed']} of {w['periods']} period(s)")
        for n in frames.get("notices") or []:
            print(f"    note: {n}")
    telemetry = probes.get("telemetry")
    if telemetry:                                                  # what the firmware read from the gauge (2026-11-28)
        from bms_core.adapter_rules import TELEMETRY_LABELS

        def span(low, high, unit: str) -> str:
            return f"{low:g} {unit}" if low == high else f"{low:g} to {high:g} {unit}"

        for v in telemetry.get("values") or []:
            if not v["periods"]:
                continue                                           # a note says why it has no value
            pack = f" (the pack: {span(v['pack'][0], v['pack'][1], v['unit'])})" if v.get("pack") else ""
            print(f"    firmware value, {TELEMETRY_LABELS.get(v['name'], v['name'])}: {span(v['low'], v['high'], v['unit'])} "
                  f"in {v['periods']} of {telemetry['periods']} period(s), from period {v['first']} on{pack}")
        for n in telemetry.get("notices") or []:
            print(f"    note: {n}")


def _workspace_line(folder: Path) -> dict:
    """bms_core.dut_build.describe_folder of the firmware folder of a draft, after one line about the vendor library
    that a whole workspace brings and that the draft leaves out (2026-11-30)."""
    from bms_core.dut_build import describe_folder
    d = describe_folder(folder)
    left = d.get("vendor_library") or []
    if left:
        copies = sum(1 for f in left if f["why"].startswith("a copy of "))
        rows = d.get("vendor_library_folders") or []
        shown = ", ".join(r["path"] for r in rows[:3]) + (", ..." if len(rows) > 3 else "")
        what = (f"{len(left) - copies} file(s) of its vendor library" if copies < len(left) else "") + \
            (" and " if 0 < copies < len(left) else "") + (f"{copies} build cop{'y' if copies == 1 else 'ies'}" if copies else "")
        print(f"  a whole workspace: {what} left out ({shown}); the draft uses the {len(d['files'])} file(s) of the "
              "firmware", flush=True)
    return d


def cmd_adapter_draft(args) -> int:
    """Draft a host adapter for firmware that does not build on the PC as it is (bms_core/adapter_ai.py). The .c and .h
    files of the folder are sent to the backend, so the command does not start without --send-sources; the backend
    rules (the platform's tables, bms_core/adapter_rules.py) sends nothing and needs no such option. Nothing is
    judged. Exit code 0 when a draft built (a person still has to approve it: adapter-approve), 3 when no draft built
    or the backend gave no answer (a DUT build problem, not a FAIL of the firmware), 2 when the command could not
    start (no consent, no backend, a folder that cannot be sent)."""
    from bms_core import adapter_ai as aa

    folder = Path(args.folder)
    if not folder.is_dir():
        raise UsageError(f"{folder} is not a folder")
    work = Path(args.work) if args.work else ROOT / "runs" / "_adapter" / folder.resolve().name
    notes = args.notes
    if args.notes_file:
        try:
            notes = Path(args.notes_file).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as e:
            raise UsageError(f"the notes file {args.notes_file} cannot be read as UTF-8 text: {e}") from None
    from bms_core import adapter_docs
    if args.backend == "rules":
        # the platform's tables: nothing is sent, no consent is asked (bms_core/adapter_rules.py)
        from bms_core import adapter_rules
        board = ""
        if args.board:
            try:
                board = Path(args.board).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as e:
                raise UsageError(f"the board logic file {args.board} cannot be read as UTF-8 text: {e}") from None
        team = Path(args.team_dir) if args.team_dir else ROOT / "runs" / "ui" / "adapter_rows"
        backend = adapter_rules.RulesBackend(folder=folder, board=board, series_cells=args.cells,
                                             charger_voltage_v=args.charger_v, team_dir=team,
                                             period_ms=int(round(args.period_ms)))
        toolchain = getattr(args, "toolchain", None) or "msvc"
        print(f"adapter draft for {folder} -> {work}: written on this PC from the platform's tables, nothing is sent",
              flush=True)
        described = _workspace_line(folder)
        flags = args.flags.split() if args.flags else None
        if flags is None:
            # as for a draft of a model: files saved as UTF-8 with characters outside ASCII need /utf-8, and the
            # generated files include headers of the firmware
            from bms_core.dut_build import utf8_source_flags
            flags = utf8_source_flags([f["path"] for f in described["files"]])
            if flags is not None:
                print(f"  the sources are saved as UTF-8 with characters outside ASCII: every build uses {' '.join(flags)}",
                      flush=True)
        try:
            record = aa.draft_adapter(folder, work, backend, control_period_ms=args.period_ms, notes=notes, flags=flags,
                                      documents=None, progress=lambda s: print(f"  {s}", flush=True),
                                      **({} if toolchain == "msvc" else {"toolchain": toolchain}))
        except aa.BackendError as e:
            raise UsageError(f"the backend 'rules' cannot be used: {e}") from None
        except aa.AdapterError as e:
            raise UsageError(str(e)) from None
        _print_adapter_record(record, work)
        if record["status"] != "draft_built":
            print(f"  no adapter: {record.get('reason') or record['status']}")
            print(f"  (a DUT build problem, not a FAIL of the firmware; exit code {EXIT_DUT})")
            return EXIT_DUT
        print(f"  a draft built. Read the mapping and the files above, then: python -m bms_core adapter-approve {work} --by <name>")
        print(f"  -> {work / aa.RECORD_NAME}")
        return EXIT_OK
    try:
        backend = aa.backend_by_name(args.backend, model=args.model)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    documents = []
    try:
        # a PDF goes as text, read on this PC, or as its pages for a backend that reads PDFs (--pdf-as; adapter_docs.pdf_mode)
        pdf_as = adapter_docs.pdf_mode(bool(getattr(backend, "takes_pdf_pages", False)), getattr(args, "pdf_as", None))
        for spec in args.doc or []:
            # a file whose own name ends like a choice of pages ("notes#3") is that file
            path, pages = (spec, None) if Path(spec).is_file() else adapter_docs.split_spec(spec)
            documents.append(adapter_docs.read_document_file(path, pages=pages, pdf=pdf_as))
    except adapter_docs.DocumentError as e:
        raise UsageError(str(e)) from None
    estimate = adapter_docs.pages_token_estimate(documents)
    toolchain = getattr(args, "toolchain", None) or "msvc"
    try:
        where = backend.describe()
        if not args.send_sources:
            also = f" and the text of {len(documents)} document(s)" if documents else ""
            if estimate:
                also = f" and {len(documents)} document(s), {estimate[0]} page(s) of PDF among them as they are"
            raise UsageError(f"adapter-draft sends the .c and .h files of {folder}{also} to Anthropic ({where['backend']}, "
                             f"{where['account']}); pass --send-sources when the owner of the files agrees")
        print(f"adapter draft for {folder} -> {work}", flush=True)
        for d in documents:
            print(f"  document {adapter_docs.describe(d)}", flush=True)
        if estimate:
            print(f"  {estimate[0]} page(s) of PDF go as they are: about {estimate[1]:,} to {estimate[2]:,} input tokens of "
                  "every request of this draft (the text of a page and an image of it are counted)", flush=True)
        if toolchain != "msvc":
            print(f"  every build of this adapter is made with {toolchain} (the bundled clang of llvm-mingw)", flush=True)
        described = _workspace_line(folder)
        flags = args.flags.split() if args.flags else None
        if flags is None:
            # files saved as UTF-8 with characters outside ASCII need /utf-8 on a Windows with another code page
            from bms_core.dut_build import utf8_source_flags
            flags = utf8_source_flags([f["path"] for f in described["files"]])
            if flags is not None:
                print(f"  the sources are saved as UTF-8 with characters outside ASCII: every build uses {' '.join(flags)}",
                      flush=True)
        record = aa.draft_adapter(folder, work, backend, consent=True, max_attempts=args.attempts,
                                  control_period_ms=args.period_ms, flags=flags, notes=notes,
                                  documents=documents or None, progress=lambda s: print(f"  {s}", flush=True),
                                  **({} if toolchain == "msvc" else {"toolchain": toolchain}))
    except aa.BackendError as e:
        raise UsageError(f"the backend {args.backend!r} cannot be used: {e}") from None
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    _print_adapter_record(record, work)
    if record["status"] != "draft_built":
        print(f"  no adapter: {record.get('reason') or record['status']}")
        print(f"  (a DUT build problem, not a FAIL of the firmware; exit code {EXIT_DUT})")
        return EXIT_DUT
    print(f"  a draft built. Read the mapping and the files above, then: python -m bms_core adapter-approve {work} --by <name>")
    print(f"  -> {work / aa.RECORD_NAME}")
    return EXIT_OK


def cmd_adapter_refresh_parts(args) -> int:
    """The platform parts of today for a drafted adapter (bms_core.adapter_ai.refresh_platform_parts): no model is
    asked and no drafted file changes; the adapter is a draft again until a person approves it. Exit code 0; 2 when
    there is nothing to refresh, a file changed since the draft was built or the build does not end ok."""
    from bms_core import adapter_ai as aa

    try:
        record = aa.refresh_platform_parts(args.work)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    last = record["parts_refreshed"][-1]
    for f in last["files"]:
        print(f"  {f['path']}: {str(f['before'])[:12]} -> {str(f['after'])[:12]}")
    print(f"platform parts of today taken for {Path(args.work).resolve()}; the drafted files are unchanged and built with them: "
          f"{record['build']['dll_path']}")
    if last["approved_before"]:
        print(f"  the approval of {record['approvals_before'][-1]['by']} was for the parts of before: the adapter is a draft again")
    print(f"  read what the parts changed, then approve it: python -m bms_core adapter-approve {args.work} --by <name>")
    return EXIT_OK


def cmd_adapter_descriptor(args) -> int:
    """The closed-loop descriptor of an approved adapter for the platform that runs now
    (bms_core.adapter_ai.write_descriptor_of_today): for an approval whose descriptor names the interface folder of a
    working copy of the platform that is gone. Nothing is approved, built or asked of a model. Exit code 0; 2 when the
    adapter is not approved, a file is not the one of the approval or the contract header is another one."""
    from bms_core import adapter_ai as aa

    try:
        res = aa.write_descriptor_of_today(args.work)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    if not res["changed"]:
        print(f"the descriptor already names the folders of this platform: {res['path']}")
        return EXIT_OK
    for old, new in zip(res["before"], res["after"]):
        if old != new:
            print(f"  {old} -> {new}")
    if len(res["before"]) != len(res["after"]):
        print(f"  {len(res['before'])} include folder(s) before, {len(res['after'])} now")
    print(f"descriptor written again for this platform; the approval, the DLL and every file are as they were: {res['path']}")
    print(f"  closed loop: python -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc {res['path']}")
    return EXIT_OK


def cmd_adapter_approve(args) -> int:
    """A person takes a drafted adapter: the firmware is built with it and the record gets the approval. Exit code 0;
    2 when there is nothing to approve, a file changed since the draft was built or the build does not end ok."""
    from bms_core import adapter_ai as aa

    try:
        record, built = aa.approve_build(args.work, args.by, out_dir=args.out)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    dll = Path(record["build"]["dll_path"])
    print(f"adapter approved by {record['approval']['by']}: {dll}")
    print(f"  {aa.adapter_note(dll)}")
    _print_internal_state_note(built.record, "host")
    print(f"  Tier A: python -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params dut/dut_params_v2.json --dll {dll}")
    print(f"  closed loop: python -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc {dll.parent / aa.DESCRIPTOR_NAME}")
    print(f"  -> {dll.parent / aa.RECORD_NAME}")
    return EXIT_OK


def cmd_gauge_config(args) -> int:
    """The DUT configuration that the data flash export of a gauge IC stands for (bms_core/gauge_gg.py): the main
    protection settings of the file in the slots of the contract, the other slots from the configuration derived from
    the requirement set. Writes the DUT configuration and the mapping, and prints which slots differ from the
    requirement set. Nothing is judged: exit code 0 also when slots differ (the runs judge), 2 for a file or
    requirement set that cannot be used.

    A channel the requirement set states nothing for at these conditions (for example no over-current requirement for
    this parallel count) takes its settings from the file alone (since 2026-11-27): a gauge has its settings whatever
    a requirement set covers. The command says so, and that no requirement judges that channel there. Exit code 2 only
    when the file has no row for such a slot either."""
    from bms_core import gauge_gg
    from bms_core.dut_config import derive_partial_dut_config
    from bms_core.generator_b import default_stage, load_stage_plant

    rs = load_requirement_set(args.reqset)
    base = derive_partial_dut_config(rs, temperature_c=args.temperature, np_cells=args.np)
    cell_ah = args.cell_capacity_ah
    if cell_ah is None:
        cell_ah = float(load_stage_plant(default_stage()).capacity_ah)
    try:
        gg = gauge_gg.read_gg(args.file)
        settings = gauge_gg.gauge_settings(gg, ts_s=rs.ts_s, base=base)
        differ = gauge_gg.differences(settings, base)
        flash = gauge_gg.flash_constants(gg)
        capacity = gauge_gg.capacity_check(gg, cell_capacity_ah=cell_ah, np_cells=args.np)
    except gauge_gg.GaugeFileError as e:
        raise UsageError(str(e)) from None
    out_dir = Path(args.out) if args.out else ROOT / "runs" / "_gauge" / Path(args.file).name.split(".")[0]
    out_dir.mkdir(parents=True, exist_ok=True)
    params = gauge_gg.dut_params(settings)
    params["source"]["base"] = {"reqset": rs.id, "reqset_sha256": rs.sha256, "temperature_c": args.temperature, "np": args.np}
    (out_dir / "dut_params_gauge.json").write_text(json.dumps(params, indent=2), encoding="utf-8")
    record = dict(settings, base={"reqset": rs.id, "reqset_sha256": rs.sha256, "temperature_c": args.temperature, "np": args.np,
                                  "thresholds": base["thresholds"], "delays": base["delays"], "missing": base["missing"]},
                  differences=differ, capacity=dict(capacity, cell_capacity_ah=cell_ah))
    (out_dir / "gauge_settings.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"gauge settings {settings['file']} ({settings['rows_in_file']} rows, sha256 {settings['sha256'][:12]}): "
          f"{settings['slots_from_file']} of 24 slots from the file, {settings['slots_from_base']} from {rs.id}")
    for item in settings["items"]:
        where = f"line {item['row']['line']}: {item['row']['name']} = {item['row']['value']} {item['row']['unit']}" \
            if item["row"] else f"base ({item['note']})"
        print(f"  {item['slot']:<20} {item['value']:>10g} {item['unit']:<6} {where}")
    for name, c in settings["constants"].items():
        state = "as in the example" if c["applied"] else (c["note"] or "not applied")
        show = (lambda v: f"0x{int(v):02X}") if name == "smbus_address" else (lambda v: format(v, "g"))
        print(f"  {name:<20} {'-' if c['file'] is None else show(c['file']):>10} (example: {show(c['virtual_gauge'])}) {state}")
    for note in settings["notes"]:
        print(f"  note: {note}")
    if differ:
        print(f"  {len(differ)} slot(s) differ from the configuration derived from {rs.id} at {args.temperature:g} degC, Np {args.np}:")
        for d in differ:
            print(f"    {d['slot']:<20} {d['value']:>10g} {d['unit']:<6} requirement set: {d['reference']:g}")
        print("  (run information: the runs judge the firmware with these settings against the requirement set)")
    elif base["missing"]:
        print(f"  every slot that {rs.id} states at {args.temperature:g} degC, Np {args.np} equals the configuration derived from it")
    else:
        print(f"  every slot equals the configuration derived from {rs.id} at {args.temperature:g} degC, Np {args.np}")
    for channel in base["missing"]:
        print(f"  {rs.id} has no single {channel} trip requirement at {args.temperature:g} degC, Np {args.np}: the {channel} "
              "settings are those of the file, and no requirement judges that channel at these conditions")
    for sentence in capacity["sentences"]:
        print(f"  capacity: {sentence}")
    print(f"  -> {out_dir / 'dut_params_gauge.json'} (--dut-params of run, suite, run-b, suite-b), {out_dir / 'gauge_settings.json'}")
    # the rest of the data flash that the virtual gauge has: build constants of its header, set by one written C file
    flash_path = out_dir / gauge_gg.FLASH_SOURCE_NAME
    flash_path.write_text(gauge_gg.flash_source(flash), encoding="ascii", newline="\n")
    (out_dir / "gauge_flash.json").write_text(json.dumps(flash, indent=2, ensure_ascii=False), encoding="utf-8")
    example = json.loads((ROOT / "dut" / "dut_gauge_host_smbus_example.json").read_text(encoding="utf-8"))
    try:
        written = flash_path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        written = flash_path.resolve().as_posix()
    example_desc = out_dir / "dut_gauge_host_smbus_flash.json"
    example_desc.write_text(json.dumps({
        "_comment": "DUT descriptor for Tier B: the gauge IC + host MCU example (dut/dut_gauge_host_smbus_example.json) "
                    "with the data flash of a gauge export in place of virtual_gauge.c; written by gauge-config. Paths are "
                    "relative to the repo root or absolute.",
        "name": f"{example['name']} with the data flash of {settings['file']}", "entry": example["entry"],
        "sources": [written if Path(s).name == gauge_gg.VIRTUAL_GAUGE_SOURCE else s for s in example["sources"]],
        "include_dirs": list(example["include_dirs"])}, indent=2), encoding="utf-8")
    print(f"  data flash of the virtual gauge: {flash['from_file']} of {len(flash['items'])} build constants from the file, "
          f"{flash['from_header']} keep the value of the header")
    for item in flash["items"]:
        if item["source"] != "data flash":
            continue
        show = (lambda v: f"0x{v:04X}") if item["unit"] == "hex" else str
        rows = "; ".join(f"line {r['line']}: {r['name']} = {r['value']} {r['unit']}" for r in item["rows"])
        was = "" if item["value"] == item["header"] else f"  (header: {show(item['header'])})"
        print(f"    {item['constant']:<40} {show(item['value']):>8} {item['unit']:<7} {rows}{was}")
    for note in flash["notes"]:
        print(f"  note: {note}")
    print(f"  -> {flash_path} (in a build it takes the place of {gauge_gg.VIRTUAL_GAUGE_SOURCE}), {out_dir / 'gauge_flash.json'}")
    print(f"     the shipped example with it, closed loop: --dut-desc {example_desc}")
    print(f"     an approved adapter with it: python -m bms_core adapter-gauge <work dir> {args.file}")
    return EXIT_OK


def cmd_adapter_settings(args) -> int:
    """The DUT configuration from the settings that the draft of an approved adapter read from the export of a gauge
    IC (mapping.gauge_settings, rule 14 of the request; bms_core.gauge_gg.drafted_settings): the approved entries in
    the slots of the contract, seconds as ticks, the other slots from the configuration derived from the requirement
    set. Writes the DUT configuration and the settings with where each comes from, and prints which slots differ from
    the requirement set. Nothing is judged: exit code 0 also when slots differ, 2 when the adapter is not approved,
    lists no settings, or the entries or the requirement set cannot be used."""
    from bms_core import adapter_ai as aa
    from bms_core import gauge_gg
    from bms_core.dut_config import derive_dut_config

    rs = load_requirement_set(args.reqset)
    try:
        base = derive_dut_config(rs, temperature_c=args.temperature, np_cells=args.np)
    except ValueError as e:
        raise UsageError(f"no DUT configuration can be derived from {rs.id} at {args.temperature:g} degC, Np {args.np}: {e}") from None
    work = Path(args.work)
    try:
        record = aa.read_record(work)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    approval = record.get("approval") or {}
    if record.get("status") != "approved" or not approval.get("approved"):
        raise UsageError("the settings of a draft are used after a person approved the adapter (adapter-approve): this adapter "
                         "is not approved")
    entries = ((record.get("draft") or {}).get("mapping") or {}).get("gauge_settings") or []
    if not entries:
        raise UsageError("the approved adapter of this folder lists no settings (mapping.gauge_settings): attach the export of "
                         "the settings and the pages that say how it is read to the draft (adapter-draft --doc)")
    origin = {"approved_by": approval.get("by"), "approved_utc": approval.get("utc"),
              "adapter_record_sha256": hashlib.sha256((work / aa.RECORD_NAME).read_bytes()).hexdigest(),
              "documents": [{k: d.get(k) for k in ("name", "pages", "sha256")} for d in record.get("documents") or []]}
    try:
        settings = gauge_gg.drafted_settings(entries, ts_s=rs.ts_s, base=base, origin=origin)
        differ = gauge_gg.differences(settings, base)
    except gauge_gg.GaugeFileError as e:
        raise UsageError(str(e)) from None
    out_dir = Path(args.out) if args.out else ROOT / "runs" / "_gauge" / work.resolve().name
    out_dir.mkdir(parents=True, exist_ok=True)
    params = gauge_gg.drafted_dut_params(settings)
    params["source"]["base"] = {"reqset": rs.id, "reqset_sha256": rs.sha256, "temperature_c": args.temperature, "np": args.np}
    (out_dir / "dut_params_gauge.json").write_text(json.dumps(params, indent=2, ensure_ascii=False), encoding="utf-8")
    kept = dict(settings, base={"reqset": rs.id, "reqset_sha256": rs.sha256, "temperature_c": args.temperature, "np": args.np,
                                "thresholds": base["thresholds"], "delays": base["delays"]}, differences=differ)
    (out_dir / "gauge_settings.json").write_text(json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"settings of the adapter approved by {approval.get('by')}: {settings['slots_from_draft']} of 24 slots from the "
          f"draft, {settings['slots_from_base']} from {rs.id}")
    for item in settings["items"]:
        e = item.get("entry")
        where = f"{e['parameter']} = {e['raw']}; {e['how']} ({e['source']})" if e else f"base ({item['note']})"
        print(f"  {item['slot']:<20} {item['value']:>10g} {item['unit']:<6} {where}")
    for note in settings["notes"]:
        print(f"  note: {note}")
    behind = aa.platform_parts_note(record)
    if behind:
        print(f"  note: {behind}")
    if differ:
        print(f"  {len(differ)} slot(s) differ from the configuration derived from {rs.id} at {args.temperature:g} degC, Np {args.np}:")
        for d in differ:
            print(f"    {d['slot']:<20} {d['value']:>10g} {d['unit']:<6} requirement set: {d['reference']:g}")
        print("  (run information: the runs judge the firmware with these settings against the requirement set)")
    else:
        print(f"  every slot equals the configuration derived from {rs.id} at {args.temperature:g} degC, Np {args.np}")
    print("  a language model read these values and a person approved them with the adapter; the numbers are those of the "
          "record, the ticks are computed here")
    print(f"  -> {out_dir / 'dut_params_gauge.json'} (--dut-params of run, suite, run-b, suite-b), {out_dir / 'gauge_settings.json'}")
    return EXIT_OK


def cmd_adapter_gauge(args) -> int:
    """An approved adapter built again with the data flash of a gauge export (bms_core.adapter_ai.gauge_build): the
    values of the export that are build constants of the virtual gauge. The adapter, its files and its approval stay
    as they are. Exit code 0; 2 when the export cannot be used, the adapter is not approved, a file changed since the
    draft was built, the adapter has no virtual gauge or the build does not end ok."""
    from bms_core import adapter_ai as aa
    from bms_core import gauge_gg

    try:
        gg = gauge_gg.read_gg(args.file)
    except gauge_gg.GaugeFileError as e:
        raise UsageError(str(e)) from None
    try:
        record, built = aa.gauge_build(args.work, gauge_gg.build_file(gg), out_dir=args.out)
    except aa.AdapterError as e:
        raise UsageError(str(e)) from None
    dll = Path(record["build"]["dll_path"])
    flash = record["gauge_flash"]
    print(f"adapter built with the data flash of {flash['file']} (sha256 {str(flash['sha256'])[:12]}): {dll}")
    print(f"  {flash['from_file']} build constants of the virtual gauge from the file, {flash['from_header']} keep the value of "
          f"the header; the adapter and its approval by {record['approval']['by']} are unchanged")
    for name, value in flash["defines"].items():
        print(f"    {name:<40} {value}")
    for note in flash["notes"]:
        print(f"  note: {note}")
    print(f"  {aa.adapter_note(dll)}")
    _print_internal_state_note(built.record, "host")
    print("  the thresholds and delays of the same file: python -m bms_core gauge-config <file> --reqset <set.yaml> "
          "(its dut_params_gauge.json is the --dut-params of the runs)")
    print(f"  Tier A: python -m bms_core suite <scenarios> --reqset <set.yaml> --dut-params <dut_params_gauge.json> --dll {dll}")
    print(f"  closed loop: python -m bms_core run-b <scenario> --reqset <set.yaml> --dut-desc {dll.parent / aa.DESCRIPTOR_NAME}")
    print(f"  -> {dll.parent / aa.RECORD_NAME}, {dll.parent / aa.GAUGE_FLASH_RECORD}")
    return EXIT_OK


def standalone_rows() -> list[tuple[str, bool, str]]:
    """The two rows of the healthcheck for a closed loop without MATLAB (2026-11-22), never required: the Python engine
    (--adapter python) and the bundled clang of llvm-mingw (--toolchain clang)."""
    rows: list[tuple[str, bool, str]] = []
    try:
        import numpy

        from bms_core.pyengine import KERNEL_NAME, KERNEL_VERSION
        rows.append(("Python closed-loop engine", True, f"{KERNEL_NAME} {KERNEL_VERSION} with numpy {numpy.__version__} "
                                                         "(--adapter python: closed loop without MATLAB)"))
    except ImportError as e:
        rows.append(("Python closed-loop engine", False, f"not importable: {e}"))
    try:
        from bms_core.dut_build_clang import get_clang_toolchain
        tc = get_clang_toolchain()
        rows.append(("clang (llvm-mingw)", True, f"clang {tc.version} of llvm-mingw {tc.release} at {tc.root} "
                                                  "(--toolchain clang: DUT builds without MSVC)"))
    except Exception as e:  # noqa: BLE001 - ClangMissing or an unreadable tools/standalone/toolchain.json
        rows.append(("clang (llvm-mingw)", False, f"not found: {e}"))
    return rows


def cmd_healthcheck(args) -> int:
    """Demo pre-flight: DUT DLLs and their build records, MSVC, requirement sets, MATLAB, shared session, harness cache,
    latest evidence; and, never required, the Python engine and the bundled clang (standalone_rows)."""
    from bms_core.adapters import engine_available, shared_sessions
    from bms_core.adapters.batch import DEFAULT_MATLAB
    from bms_core.harness_a.dll_runner import DEFAULT_DLL, DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2

    rows: list[tuple[str, bool, str]] = []
    for name, path in (("DUT DLL v1", DEFAULT_DLL), ("DUT DLL v2", DEFAULT_DLL_V2), ("DUT DLL v1-as-v2", DEFAULT_DLL_V1_AS_V2)):
        rows.append((name, *dll_status(path)))
    try:
        from bms_core.dut_build import ToolchainMissing, get_toolchain
        try:
            tc = get_toolchain()
            rows.append(("MSVC x64 (DUT builds)", True, f"{tc.describe().get('name')} via {tc.found_by}"))
        except ToolchainMissing as e:
            rows.append(("MSVC x64 (DUT builds)", False, f"not found: {e}; team firmware cannot be built (install Visual Studio 2022 "
                                                         "Build Tools with the C++ x64 tools, or set BMS_VCVARS64)"))
    except ImportError as e:
        rows.append(("MSVC x64 (DUT builds)", False, f"bms_core.dut_build not importable: {e}"))
    rows.extend(standalone_rows())
    for f in sorted((ROOT / "requirements").glob("REQSET-*.yaml")):
        try:
            rs = load_requirement_set(f)
            summ = rs.summary()
            rows.append((f"reqset {rs.id}", summ["usable"] == summ["count"] - summ["by_status"].get("undefined", 0),
                         f"{summ['count']} requirements, usable {summ['usable']}, status {summ['by_status']}"))
        except Exception as e:  # noqa: BLE001
            rows.append((f"reqset {f.name}", False, f"{type(e).__name__}: {e}"))
    rows.append(("MATLAB R2026a", DEFAULT_MATLAB.exists(), str(DEFAULT_MATLAB)))
    rows.append(("MATLAB engine package", engine_available(), "importable (PYTHONPATH or engine dist)" if engine_available() else "not importable: closed loop falls back to matlab -batch"))
    sess = shared_sessions()
    rows.append(("shared MATLAB session", bool(sess), ", ".join(sess) if sess else "none (run matlab.engine.shareEngine('BMS_SILS') in MATLAB for fast runs)"))
    rows.append(("harness cache", *harness_cache_status(ROOT / "engine" / "harness")))
    runs = sorted(p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists())
    rows.append(("evidence on disk", bool(runs), f"{len(runs)} run folder(s), latest {runs[-1].name}" if runs else "no runs yet"))
    rows.append(("kill matrix", (ROOT / "reports" / "kill_matrix.json").exists(), str(ROOT / "reports" / "kill_matrix.json")))
    ok_all = True
    for name, ok, detail in rows:
        hard = name.startswith(("DUT DLL", "reqset", "MATLAB R2026a", "MSVC"))
        ok_all &= ok or not hard
        print(f"  [{'OK' if ok else ('!!' if hard else '--')}] {name:24s} {detail}")
    print("healthcheck:", "ready" if ok_all else "NOT ready (fix the !! lines)")
    return 0 if ok_all else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="bms_core")
    sub = p.add_subparsers(dest="cmd", required=True)

    rpt = sub.add_parser("report", help="build the HTML verification report from existing evidence")
    rpt.add_argument("--reqset", help="requirement set the verdicts refer to (adds the requirement table + threshold lines)")
    rpt.add_argument("--suite", nargs="*", help="suite_result.json file(s)")
    rpt.add_argument("--run", nargs="*", help="RUN-* folder(s) with run_record.json")
    rpt.add_argument("--kill", help="kill_matrix.json")
    rpt.add_argument("--latest", action="store_true", help="add the latest suite (by its created_utc, Tier A or B), every RUN-* folder "
                     "and reports/kill_matrix.json; runs that the suite executed itself are counted once")
    rpt.add_argument("--identification", help="study.json of the identification study (default reports/identification/study.json)")
    rpt.add_argument("--coverage-union", help="coverage_union.json of the coverage command (default "
                     "reports/coverage/coverage_union.json); the report shows it only when every run it merged is a run "
                     "of the report")
    rpt.add_argument("--coverage-union-llvm", help="coverage_union_llvm.json of coverage --tool llvm (default "
                     "reports/coverage/coverage_union_llvm.json), shown under the same rule")
    rpt.add_argument("--title", default="BMS SILS verification report")
    rpt.add_argument("--out")
    rpt.set_defaults(fn=cmd_report)

    gb = sub.add_parser("generate-b", help="generate closed-loop (Tier B) scenarios from a requirement set")
    gb.add_argument("--reqset", required=True)
    gb.add_argument("--ns", type=int, default=3)
    gb.add_argument("--np", type=int, default=4)
    gb.add_argument("--temperature", type=float, default=25.0)
    gb.add_argument("--cell-stage", default=None, help="cell parameter stage (engine/plant/m50t_<stage>.json; S0 = datasheet baseline); "
                    "default: the shipped stage of engine/plant/shipped_stage.json, fallback S3")
    gb.add_argument("--out")
    gb.set_defaults(fn=cmd_generate_b)

    def _start_condition(sp, where: str) -> None:
        sp.add_argument("--initial-fets", choices=["on", "off"],
                        help="the state of the FETs when the run starts: 'on', the pack is connected from the first tick; 'off', "
                             "it starts with both FETs off and connects by itself, so an enable that is still off is not held "
                             f"against the DUT before it connected or --startup-s is reached ({where})")
        sp.add_argument("--startup-s", type=float, metavar="SECONDS",
                        help="with --initial-fets off: the time by which the pack has connected (default 5); "
                             "CHK-STARTUP-CONNECT judges it")
        sp.add_argument("--responses", metavar="FILE",
                        help="response rules of the pack (a YAML or JSON list): what its enables do, and by when, after a "
                             "command from outside or a pack condition (signal, threshold, time). A command a rule names "
                             "does not end the judged part of the run, and CHK-PACK-RESPONSE judges each answer "
                             "(docs/pack_responses.md)")

    sb = sub.add_parser("suite-b", help="run a folder of closed-loop scenarios sequentially and write a Tier B suite result")
    sb.add_argument("scenarios", nargs="+")
    sb.add_argument("--reqset", required=True)
    sb.add_argument("--dut-params")
    sb.add_argument("--dut-desc")
    sb.add_argument("--out")
    sb.add_argument("--timeout", type=int, default=1200)
    sb.add_argument("--no-coverage", action="store_true")
    sb.add_argument("--toolchain", choices=["msvc", "clang"], default="msvc",
                    help="compiler of the firmware for --adapter python: msvc (default) or the bundled clang of llvm-mingw")
    sb.add_argument("--adapter", choices=["auto", "batch", "engine", "python"], default="auto",
                    help="as for run-b; engine = one private MATLAB engine for the whole suite (shut down at the end)")
    _start_condition(sb, "default: what the pack section of each scenario says, else on")
    sb.set_defaults(fn=cmd_suite_b)

    rb = sub.add_parser("run-b", help="run one Tier B (closed-loop MATLAB) scenario and write a run record")
    rb.add_argument("scenario")
    rb.add_argument("--reqset", required=True)
    rb.add_argument("--dut-params", help="DUT thresholds/delays JSON (default dut/dut_params_v2.json)")
    rb.add_argument("--dut-desc", help="DUT descriptor JSON: entry + sources (default dut/dut_v2_example.json)")
    rb.add_argument("--out")
    rb.add_argument("--timeout", type=int, default=1200, help="MATLAB batch timeout in seconds")
    rb.add_argument("--no-coverage", action="store_true", help="skip Simulink Coverage instrumentation of the DUT source")
    rb.add_argument("--toolchain", choices=["msvc", "clang"], default="msvc",
                    help="compiler of the firmware for --adapter python: msvc (default) or the bundled clang of llvm-mingw")
    rb.add_argument("--adapter", choices=["auto", "batch", "engine", "python"], default="auto",
                    help="auto = shared MATLAB session if one is running (matlab.engine.shareEngine('BMS_SILS')), else matlab -batch; "
                         "python = the Python closed-loop engine (no MATLAB; bms_core/pyengine), only when named")
    _start_condition(rb, "default: what the pack section of the scenario says, else on")
    rb.set_defaults(fn=cmd_run_b)

    cv = sub.add_parser("coverage", help="merge the Simulink Coverage of Tier B runs (union) into reports/coverage")
    cv.add_argument("--run", nargs="*", help="RUN-* folders with coverage/coverage.cvt (default: all)")
    cv.add_argument("--out", help="output folder (default reports/coverage)")
    cv.add_argument("--tool", choices=["simulink", "llvm"], default="simulink",
                    help="simulink (default): the Simulink Coverage of MATLAB runs; llvm: the LLVM coverage of Python-engine "
                         "runs of one clang build (coverage_union_llvm.json); the two are never merged")
    cv.set_defaults(fn=cmd_coverage)

    dc = sub.add_parser("dut-config", help="derive dut_params JSON from a requirement set at given run conditions")
    dc.add_argument("--reqset", required=True)
    dc.add_argument("--temperature", type=float, default=25.0)
    dc.add_argument("--np", type=int, default=4)
    dc.add_argument("--interface", choices=["v2", "v1"], default="v2")
    dc.add_argument("--out", required=True)
    dc.set_defaults(fn=cmd_dut_config)

    g = sub.add_parser("generate", help="generate Tier A scenarios from a requirement set")
    g.add_argument("--reqset", required=True)
    g.add_argument("--req", nargs="*", help="explicit requirement ids (default: applicable trips + fail-safe)")
    g.add_argument("--temperature", type=float, default=25.0)
    g.add_argument("--np", type=int, default=4)
    g.add_argument("--families", help="comma list, e.g. THR,TIM,FS")
    g.add_argument("--out")
    g.set_defaults(fn=cmd_generate)

    def _conditions(sp) -> None:
        sp.add_argument("--ns", type=int, help="series groups of the pack this run stands for (applicability check; default: not declared)")
        sp.add_argument("--np", type=int, help="cells in parallel of the pack this run stands for (applicability check; default: not declared)")
        sp.add_argument("--temperature", type=float, help="cell temperature in degC this run stands for (applicability check; default: not declared)")
        _start_condition(sp, "default: on")
        sp.add_argument("--lead-in-s", type=float, metavar="SECONDS",
                        help="seconds of nominal input (a healthy pack at rest, no current) in front of every scenario; default: "
                             "with --initial-fets off the deadline --startup-s, so that the pack has connected before the "
                             "scenario's first tick, else none. 0 runs the scenarios as they are")

    def _unverified(sp) -> None:
        sp.add_argument("--allow-unverified-dll", action="store_true",
                        help="judge a DLL that exports bms_dut_step_v2 although no build record proves its signature check "
                             "(built by hand or by an older builder); without it such a DLL is INCONCLUSIVE DUT_RECORD_MISMATCH")

    r = sub.add_parser("run", help="run one Tier A scenario against the DUT DLL and write a run record")
    r.add_argument("scenario")
    r.add_argument("--reqset", required=True)
    r.add_argument("--dut-params")
    r.add_argument("--dll")
    r.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    r.add_argument("--out")
    _conditions(r)
    _unverified(r)
    r.set_defaults(fn=cmd_run)

    s = sub.add_parser("suite", help="run a folder of Tier A scenarios and write suite_result.json/.jsonl")
    s.add_argument("scenarios", nargs="+", help="directories and/or scenario files")
    s.add_argument("--reqset", required=True)
    s.add_argument("--dut-params")
    s.add_argument("--dll")
    s.add_argument("--dut-desc", help="the descriptor of the DUT: its optional measurement_resolution (the steps in which the "
                                      "firmware reads its inputs) turns a FAIL these steps explain into INCONCLUSIVE "
                                      "(BELOW_RESOLUTION)")
    s.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    s.add_argument("--out")
    _conditions(s)
    _unverified(s)
    s.set_defaults(fn=cmd_suite)

    m = sub.add_parser("mutants", help="mutation kill matrix: suite vs baseline DUT and every mutant DLL")
    m.add_argument("--reqset", required=True)
    m.add_argument("--scenarios", help="scenario folder (default: scenarios/generated/<reqset id>)")
    m.add_argument("--mutants", default=str(ROOT / "build" / "mutants"))
    m.add_argument("--dut-params")
    m.add_argument("--dll")
    m.add_argument("--entry", choices=["caller", "step"], default="caller", help="DUT entry point (caller = the Simulink C Caller path)")
    m.add_argument("--out")
    _unverified(m)
    m.set_defaults(fn=cmd_mutants)

    hc = sub.add_parser("healthcheck", help="demo pre-flight: DLLs, requirement sets, MATLAB, shared session, evidence")
    hc.set_defaults(fn=cmd_healthcheck)

    lr = sub.add_parser("long-run", help="run a long-run profile in the host runner: every tick executed, a sparse log and "
                        "an event list; a quasi-static pack; nothing is judged")
    lr.add_argument("profile", help="the profile of the run (YAML): pack, duration, current, board current, commands, log, stop")
    lr.add_argument("--reqset", required=True, help="the requirement set whose tick period the run uses")
    lr.add_argument("--dut-params")
    lr.add_argument("--dll")
    lr.add_argument("--out", help="folder that gets the LONG-<day>-<n> folder of the run (default runs/)")
    lr.add_argument("--step-time-limit", type=float, metavar="SECONDS",
                    help="seconds the calls of one tick into the DUT may take before the run is ended with a DUT problem "
                         "(default: bms_core.long_run.STEP_TIME_LIMIT_S, 30 s)")
    _unverified(lr)
    lr.set_defaults(fn=cmd_long_run)

    ad = sub.add_parser("adapter-draft", help="a draft of a host adapter (stand-in headers, a bridge to the contract entry) "
                        "for firmware that does not build on the PC as it is, from a language model or from the "
                        "platform's tables (--backend rules); a draft, nothing is judged")
    ad.add_argument("folder", help="the folder of the firmware (.c and .h files); it is never changed")
    ad.add_argument("--send-sources", action="store_true",
                    help="agree that the .c and .h files of the folder, and the text of the documents of --doc, are sent to "
                         "Anthropic through the backend")
    ad.add_argument("--backend", choices=["cli", "api", "rules"], default="cli",
                    help="cli: the claude command line tool installed and logged in on this PC (no API key; for the owner "
                         "of this PC on their own account). api: the Claude API with ANTHROPIC_API_KEY. rules: written "
                         "on this PC from the platform's tables (dut/adapter_tables) without a model; nothing is sent, "
                         "--send-sources is not needed (default: cli)")
    ad.add_argument("--board", metavar="FILE",
                    help="rules: the board logic of page 2 as a text file (bms_core/adapter_board.py), for example "
                         "\"MCU_Power_off := MCU.PWR_HOLD = Low\"; without it every slot has its default")
    ad.add_argument("--cells", type=int, default=4, help="rules: the cells in series of the pack (default 4)")
    ad.add_argument("--charger-v", type=float, default=16.8,
                    help="rules: the voltage a charger holds at the pack terminal while CHARGER holds (default 16.8)")
    ad.add_argument("--team-dir", metavar="DIR",
                    help="rules: the folder of the team tables (default runs/ui/adapter_rows)")
    ad.add_argument("--model", help="model name for the backend (default: opus for cli, claude-opus-5-5 for api)")
    ad.add_argument("--work", help="work folder of the adapter (default: runs/_adapter/<folder name>); it is emptied first")
    ad.add_argument("--attempts", type=int, default=3, help="how often the model may answer until a draft builds (default 3)")
    ad.add_argument("--period-ms", type=float, default=100.0,
                    help="the control period in ms that one call of the entry stands for (default 100, the tick of the "
                         "shipped requirement sets)")
    ad.add_argument("--flags", metavar="\"FLAGS\"",
                    help="compiler flags for every build of this adapter, in place of the builder's default optimisation "
                         "flags (/O2 /fp:precise); the platform flags /W4 /WX /TC always apply. Without this option, sources "
                         "saved as UTF-8 with characters outside ASCII get \"/O2 /fp:precise /utf-8\" by themselves (a Windows "
                         "with another code page needs it)")
    notes = ad.add_mutually_exclusive_group()
    notes.add_argument("--notes", metavar="\"TEXT\"",
                       help="notes of the person who asks, sent with every request of this draft and kept in the record "
                            "(rule 13 of the request): choices where the rules leave one open, such as the voltage of a "
                            "charger, the number of cells or how a command reaches firmware that has no input for it. A "
                            "note lifts no rule")
    notes.add_argument("--notes-file", metavar="FILE", help="the same notes from a text file (UTF-8)")
    ad.add_argument("--doc", metavar="FILE[#PAGES]", action="append",
                    help="a reference document for the request (rule 14), once per document: the data sheet, the reference "
                         "manual or a settings export of a part around the MCU, in practice of a gauge IC with another "
                         "register map than the platform's virtual gauge. A text file, or a PDF (needs the package pymupdf); "
                         "\"manual.pdf#12-40,55\" sends those pages only. The text is sent with every request of this draft "
                         "and kept in the work folder; a document that is too large is refused, never cut short")
    ad.add_argument("--pdf-as", choices=["text", "pages"], default=None,
                    help="how a PDF of --doc is sent. text: its text, read on this PC with the package pymupdf (the default "
                         "wherever that package is installed). pages: the chosen pages themselves, cut out with the package "
                         "pypdf and read by the model itself, which sees every page as an image with its text (both "
                         "backends take them; the default where pymupdf is not installed, as in the standalone build)")
    ad.add_argument("--toolchain", choices=["msvc", "clang"], default="msvc",
                    help="the compiler of every build of this adapter: msvc (default), or clang, the bundled clang of "
                         "llvm-mingw, for a PC without MSVC. The approval, a refresh of the platform parts and a build "
                         "with the data flash of a gauge use the compiler the draft was built with")
    ad.set_defaults(fn=cmd_adapter_draft)

    ap = sub.add_parser("adapter-approve", help="a person takes a drafted adapter: build the firmware with it and record "
                        "who approved")
    ap.add_argument("work", help="the work folder of adapter-draft")
    ap.add_argument("--by", required=True, help="the name of the person who read the mapping and the drafted files")
    ap.add_argument("--out", help="folder of the approved build (default: <work>/build)")
    ap.set_defaults(fn=cmd_adapter_approve)

    ar = sub.add_parser("adapter-refresh-parts", help="take the platform parts of today (the virtual gauge) for a drafted "
                        "adapter: copy them again and build the drafted files with them; no model is asked, and the adapter "
                        "needs a new approval")
    ar.add_argument("work", help="the work folder of adapter-draft")
    ar.set_defaults(fn=cmd_adapter_refresh_parts)

    adn = sub.add_parser("adapter-descriptor", help="write the closed-loop descriptor of an approved adapter again for the "
                         "platform that runs now, when it names the interface folder of a working copy that is gone; "
                         "nothing is approved or built")
    adn.add_argument("work", help="the work folder of adapter-draft")
    adn.set_defaults(fn=cmd_adapter_descriptor)

    ag = sub.add_parser("adapter-gauge", help="build an approved adapter again with the data flash of a gauge export "
                        "(.gg.csv): the values that are build constants of the virtual gauge")
    ag.add_argument("work", help="the work folder of adapter-draft, with an approved adapter")
    ag.add_argument("file", help="the data flash export of the gauge (.gg.csv)")
    ag.add_argument("--out", help="folder of the build (default: <work>/build_gauge_<12 digits of the SHA-256 of the data flash file>)")
    ag.set_defaults(fn=cmd_adapter_gauge)

    gc = sub.add_parser("gauge-config", help="read the data flash export of a gauge IC (.gg.csv) and write the DUT "
                        "configuration it stands for, with the slots that differ from the requirement set")
    gc.add_argument("file", help="the export (comment lines with *, then \"Class\",\"Subclass\",\"Parameter\",\"Value\",\"Units\")")
    gc.add_argument("--reqset", required=True, help="the requirement set: its tick, and the base of the slots the file has no row for")
    gc.add_argument("--temperature", type=float, default=25.0, help="pack temperature in degC of the base configuration (default 25)")
    gc.add_argument("--np", type=int, default=4, help="cells in parallel of the base configuration (default 4)")
    gc.add_argument("--cell-capacity-ah", type=float, default=None,
                    help="capacity of one cell in Ah, for the check of the gauge's Design Capacity against the pack "
                         "(default: the capacity of the cell model the platform ships)")
    gc.add_argument("--out", help="folder for dut_params_gauge.json, gauge_settings.json and the data flash file of the virtual "
                                   "gauge (default runs/_gauge/<file name>)")
    gc.set_defaults(fn=cmd_gauge_config)

    ast = sub.add_parser("adapter-settings", help="write the DUT configuration from the settings that the draft of an "
                         "approved adapter read from the export of a gauge IC (for a gauge IC gauge-config has no table "
                         "for), with the slots that differ from the requirement set")
    ast.add_argument("work", help="the work folder of adapter-draft, with an approved adapter that lists settings")
    ast.add_argument("--reqset", required=True, help="the requirement set: its tick, and the base of the slots the draft gives no entry for")
    ast.add_argument("--temperature", type=float, default=25.0, help="pack temperature in degC of the base configuration (default 25)")
    ast.add_argument("--np", type=int, default=4, help="cells in parallel of the base configuration (default 4)")
    ast.add_argument("--out", help="folder for dut_params_gauge.json and gauge_settings.json (default runs/_gauge/<work folder name>)")
    ast.set_defaults(fn=cmd_adapter_settings)

    rp = sub.add_parser("replay", help="evaluate an existing tick log against one requirement")
    rp.add_argument("signals")
    rp.add_argument("--reqset", required=True)
    rp.add_argument("--req", required=True)
    rp.add_argument("--ts", type=float)
    rp.add_argument("--tier", default="B")
    rp.set_defaults(fn=cmd_replay)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except UsageError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_USAGE
    except Exception:  # noqa: BLE001 - an unexpected error must not end with exit code 1, the code of a FAIL
        traceback.print_exc()
        print("ERROR: the command stopped on an unexpected error (traceback above); exit code 2, not a verdict", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
