"""Tier B: run a closed-loop scenario through MATLAB and judge the exported logs.

Flow: ScenarioSpec (tier B) + DUT descriptor + DUT params -> job.json -> MATLAB
bms_engine.run_job (batch adapter) -> signals.csv / plant.csv / result.json ->
oracle (tick checks at Tier B tolerance, reference trace, physical cutoff, outcome
bounds, plant validity gate on the outcome bounds only) -> run record (with the run's
plant envelope as run information). MATLAB never judges.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from bms_core import __version__
from bms_core.evidence.suite import designed_outcome_met, reconcile
from bms_core.oracle import INCONCLUSIVE, aggregate, evaluate_trip_requirement
from bms_core.oracle.checks import CheckResult, SignalLog, evaluate_fail_safe_requirement
from bms_core.oracle.physical import evaluate_outcome_bound, evaluate_physical_cutoff, load_plant_csv
from bms_core.oracle.plant_validity import envelope_summary, evaluate_plant_validity, gate_plant_dependent
from bms_core.oracle.reference_model import compare_trace, reference_trace, rules_from_requirements
from bms_core.requirements import RequirementSet, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[1]
HARNESS_SIGNAL = {"max_group_voltage_v": "vmax", "min_group_voltage_v": "vmin", "pack_current_a": "i", "temperature_c": "temp"}
HARNESS_FAULT = {"offset": "offset", "noise": "noise", "frozen": "frozen", "dropout_nan": "nan_dropout", "quantize": "quantize"}
# cell_stage None = the shipped stage (engine/plant/shipped_stage.json, fallback S3), resolved per job.
# Job deviation contract: capacity_pct, r0_pct, ocv_pct, rc_pct (every RC resistance), tau_pct (every RC
# time constant); each a scalar or an Ns x Np matrix of percent deviations.
DEFAULT_PACK = {"ns": 3, "np": 4, "cell_stage": None, "initial_soc": 0.5, "temperature_c": 25.0,
                "deviation": {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}}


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
    stim = dict(spec.stimulus)
    stim.setdefault("ts_s", ts_s)
    stim.setdefault("mode", "plant")
    if "temperature" in stim and stim["temperature"] and not {"t", "c"} <= set(stim["temperature"]):
        raise ValueError(f"{spec.id}: stimulus.temperature needs 't' and 'c' lists")
    if "stop_time_s" not in stim:
        raise ValueError(f"{spec.id}: stimulus.stop_time_s is required")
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
        "dut": {"entry": dut_desc["entry"], "sources": list(dut_desc["sources"]), "include_dirs": list(dut_desc["include_dirs"]),
                "params": {"thresholds": list(dut_params["thresholds"]), "delays": list(dut_params["delays"])}},
        "stimulus": stim,
        "faults": faults,
        "sim": {"coverage": bool(coverage)},
    }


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


def judge_tier_b(spec: ScenarioSpec, rs: RequirementSet, out_dir: Path) -> tuple[str, list[CheckResult]]:
    """Judge an exported Tier B run folder (signals.csv, plant.csv) against the scenario's requirements."""
    verdict, checks, _ = judge_tier_b_full(spec, rs, out_dir)
    return verdict, checks


def judge_tier_b_full(spec: ScenarioSpec, rs: RequirementSet, out_dir: Path) -> tuple[str, list[CheckResult], Optional[dict]]:
    """As judge_tier_b, plus the run's plant envelope (run information for the run record and the report).

    The cell-model envelope gates only the plant-dependent checks (kind ``outcome``):
    see bms_core/oracle/plant_validity.py and docs/architecture.md, "Plant validity gate".
    """
    out_dir = Path(out_dir)
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    slog = SignalLog.from_csv(out_dir / "signals.csv", rs.ts_s)
    plant = load_plant_csv(out_dir / "plant.csv") if (out_dir / "plant.csv").exists() else None
    act = next((req_by_id[r.id] for r in rs.requirements if r.kind == "actuator" and r.usable), None)
    checks: list[CheckResult] = []
    trip_reqs = []
    outcome_ids: list[str] = []
    for rid in spec.verifies:
        lr = rs.by_id(rid)
        r = req_by_id[rid]
        if not lr.usable:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_INVALID",
                                      reason="; ".join(lr.problems), basis=lr.effective_status))
            continue
        if r["kind"] == "trip":
            trip_reqs.append(r)
            checks += evaluate_trip_requirement(r, slog, tier="B")
            if plant is not None and act is not None:
                checks += evaluate_physical_cutoff(r, act, slog, plant)
        elif r["kind"] == "fail_safe":
            checks += evaluate_fail_safe_requirement(r, slog)
        elif r["kind"] == "outcome":
            outcome_ids.append(rid)
            if plant is None:
                checks.append(CheckResult("CHK-OUTCOME-BOUND", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason="plant.csv"))
            else:
                checks += evaluate_outcome_bound(r, plant)
        else:
            checks.append(CheckResult("CHK-KIND", rid, INCONCLUSIVE, reason_code="KIND_NOT_EVALUATED",
                                      reason=f"kind '{r['kind']}' has no Tier B check yet", basis=lr.effective_status))
    if trip_reqs:
        try:
            lat = max(int(r.get("tolerance", {}).get("latency_ticks", 0)) for r in trip_reqs)
            checks += compare_trace(reference_trace(rules_from_requirements(trip_reqs), slog), slog,
                                    req_ids=[r["id"] for r in trip_reqs], latency_ticks=lat)
        except ValueError as e:
            checks.append(CheckResult("CHK-TRACE-REFMODEL", ",".join(r["id"] for r in trip_reqs), INCONCLUSIVE,
                                      reason_code="REQ_AMBIGUOUS", reason=str(e)))
    env = run_plant_envelope(out_dir, plant)
    checks = gate_plant_dependent(checks, env, outcome_ids)       # outcome checks only; trip / fail-safe / physical untouched
    checks = reconcile(checks, spec.expect)
    return aggregate(checks), checks, env


def run_tier_b(spec: ScenarioSpec, rs: RequirementSet, dut_desc: dict, dut_params: dict, *, out_dir: Path,
               scenario_path: Optional[Path] = None, adapter: str = "auto", timeout_s: int = 1200,
               cancel=None, coverage: bool = True) -> dict:
    """Run + judge one Tier B scenario; returns the run record (also written to out_dir/run_record.json).

    The record's ``engine`` section is the engine result (result.json) as returned by the adapter; its run
    information fields ``warnings`` (list of strings) and ``pack_initial_hysteresis_state_ignored`` (bool),
    written by the engine from 2026-11-02 on, are carried in one representation (bms_core.adapters.normalise_engine_notes)."""
    from bms_core.adapters import choose_adapter, normalise_engine_notes, run_job_batch, run_job_engine

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    job = scenario_to_job(spec, dut_desc, dut_params, ts_s=rs.ts_s, coverage=coverage)
    job_file = out_dir / "job.json"
    job_file.write_text(json.dumps(job, indent=2), encoding="utf-8")
    adapter = choose_adapter(adapter)
    if adapter == "engine":
        engine = run_job_engine(job_file, out_dir, timeout_s=timeout_s, cancel=cancel)
    else:
        engine = run_job_batch(job_file, out_dir, timeout_s=timeout_s, cancel=cancel)
    engine = normalise_engine_notes(engine)
    status = engine.get("engine_status")
    envelope = None
    if status == "ok":
        verdict, checks, envelope = judge_tier_b_full(spec, rs, out_dir)
    else:
        verdict = INCONCLUSIVE
        code = {"cancelled": "CANCELLED", "timeout": "SIMULATION_TIMEOUT"}.get(status, "SIMULATION_ERROR")
        checks = [CheckResult("CHK-ENGINE", ",".join(spec.verifies), INCONCLUSIVE, reason_code=code,
                              reason=str(engine.get("error", "engine failed"))[:500])]
    record = {
        "run_id": out_dir.name,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "tier": "B",
        "scenario": {"id": spec.id, "version": spec.version, "sha256": spec.sha256(), "title": spec.title,
                     "path": str(scenario_path) if scenario_path else None, "expect": spec.expect,
                     "verifies": spec.verifies, "generator": spec.generator,
                     "pack": job["pack"], "stimulus": job["stimulus"], "faults": job["faults"]},
        "reqset": rs.summary() | {"path": str(rs.path)},
        "dut": {"entry": dut_desc["entry"], "sources": dut_desc["sources"],
                "sources_sha256": _sha_files([ROOT / s for s in dut_desc["sources"]]),
                "params_sha256": hashlib.sha256(json.dumps(dut_params, sort_keys=True).encode()).hexdigest()},
        "engine": engine,
        "harness": {"bms_core": __version__, "ts_s": rs.ts_s, "adapter": adapter},
        "results": {"verdict": verdict, "basis": sorted({c.basis for c in checks}), "checks": [c.to_dict() for c in checks],
                    # run information, not a check: gates only the outcome checks (CHK-PLANT-VALIDITY appears only then)
                    "plant_envelope": envelope,
                    "designed_outcome_met": designed_outcome_met(spec.expect, checks)},
        "artifacts": {"job": "job.json", "signals_csv": "signals.csv", "plant_csv": "plant.csv", "engine_result": "result.json"},
    }
    (out_dir / "run_record.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    return record


def _sha_files(paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()
