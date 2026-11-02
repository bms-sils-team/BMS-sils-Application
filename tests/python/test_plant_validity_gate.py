"""Dependency-aware plant validity gate (no MATLAB): synthetic Tier B run folders judged
inside and outside the cell-model envelope.

The DUT outputs of the synthetic run are those of an ideal DUT (the reference model), the
plant cuts the charge current one tick after the COV trip (REQ-ACT-DELAY-01), so the trip
checks PASS; only the envelope in result.json changes between the cases."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from bms_core.evidence import designed_outcome_met, reconcile
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.oracle.checks import CheckResult, SignalLog
from bms_core.oracle.plant_validity import envelope_summary, evaluate_plant_validity, gate_plant_dependent
from bms_core.oracle.reference_model import reference_trace, rules_from_requirements
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import judge_tier_b, judge_tier_b_full

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
CAP_AH, NP = 4.86, 4
INSIDE_ENV = {"soc": [0.10, 1.0], "current_c_rate": [-0.5, 0.5], "temperature_c": [25, 25], "basis": "fixture: hold-outs H1-H3"}
OUTSIDE_ENV = {"soc": [0.10, 1.0], "current_c_rate": [-0.5, 0.0], "temperature_c": [25, 25], "basis": "fixture: hold-outs H1-H3"}
TRIP_CHECKS = {"CHK-TRIP-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-FAULTMASK", "CHK-TRACE-REFMODEL", "CHK-PHYS-CUTOFF"}


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _write_csv(path: Path, cols: dict) -> None:
    keys = list(cols)
    n = len(cols[keys[0]])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(keys)
        for k in range(n):
            w.writerow([repr(float(cols[c][k])) if isinstance(cols[c][k], (float, np.floating)) else int(cols[c][k]) for c in keys])


def _run_folder(tmp: Path, rs, *, validity, vmax_plant_peak=4.233, i_a=8.0, soc0=0.98, with_result=True) -> Path:
    """Closed-loop COV run: top group above 4.20 V from t=0 while charging, ideal DUT, ideal actuator."""
    tmp.mkdir(parents=True, exist_ok=True)
    ts, n = 0.1, 121
    t = np.round(np.arange(n) * ts, 10)
    trips = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=NP, tier="B")]
    cov_trip_tick = 49                                    # N = 50 consecutive ticks from t = 0
    cur = np.where(np.arange(n) <= cov_trip_tick, i_a, 0.0)   # cut one tick after the trip
    vmax = np.full(n, 4.233)
    vmin = np.full(n, 4.08)
    temp = np.full(n, 25.0)
    chans = ["COV", "CUV", "OCC", "OCD", "OT", "UT"]
    zeros = np.zeros(n, dtype=int)
    log_in = SignalLog(t=t, ts_s=ts, signals={"max_group_voltage_v": vmax, "min_group_voltage_v": vmin, "pack_current_a": cur,
                                              "temperature_c": temp},
                       tripped={c: zeros for c in chans}, charge_enable=zeros + 1, discharge_enable=zeros + 1,
                       status=zeros, fault_mask=zeros.astype(np.int64))
    ref = reference_trace(rules_from_requirements(trips), log_in)
    assert ref["tripped"]["COV"][cov_trip_tick] == 1 and ref["tripped"]["COV"][cov_trip_tick - 1] == 0
    sig = {"t": t, "max_group_voltage_v": vmax, "min_group_voltage_v": vmin, "pack_current_a": cur, "temperature_c": temp,
           "status": ref["status"]}
    for c in chans:
        sig[f"trip_{c.lower()}"] = ref["tripped"][c]
    sig.update(charge_enable=ref["charge_enable"], discharge_enable=ref["discharge_enable"], fault_mask=ref["fault_mask"])
    _write_csv(tmp / "signals.csv", sig)
    tp = np.round(np.arange(0, 12.0001, 0.05), 10)
    ip = np.where(tp < (cov_trip_tick + 1) * ts - 1e-9, i_a, 0.0)
    v1 = np.full(len(tp), 4.233)
    v1[len(tp) // 4] = vmax_plant_peak
    _write_csv(tmp / "plant.csv", {"t": tp, "v_group_1": v1, "v_group_2": np.full(len(tp), 4.131),
                                   "v_group_3": np.full(len(tp), 4.08), "i_pack_a": ip, "i_cmd_a": np.full(len(tp), i_a)})
    job = {"id": "JOB-X", "pack": {"ns": 3, "np": NP, "cell_stage": "S3", "temperature_c": 25.0,
                                   "initial_soc": [[soc0] * NP, [0.93] * NP, [0.90] * NP]}}
    (tmp / "job.json").write_text(json.dumps(job), encoding="utf-8")
    if with_result:
        (tmp / "result.json").write_text(json.dumps({"engine_status": "ok", "cell_stage": "S3", "cell_capacity_ah": CAP_AH,
                                                     "cell_validity": validity}), encoding="utf-8")
    return tmp


def _spec(verifies, expect="trip_latched") -> ScenarioSpec:
    return ScenarioSpec(id="SCN-TEST", tier="B", verifies=list(verifies), expect=expect, pack={"ns": 3, "np": NP},
                        stimulus={"mode": "plant", "stop_time_s": 12.0})


def _by_id(checks):
    return {c.check_id: c for c in checks}


def test_trip_only_scenario_outside_envelope_keeps_its_trip_verdicts(tmp_path, rs):
    spec = _spec(["REQ-COV-TRIP-01"])
    v_in, c_in, env_in = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "in", rs, validity=INSIDE_ENV))
    v_out, c_out, env_out = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "out", rs, validity=OUTSIDE_ENV))
    assert env_in["status"] == "inside" and env_out["status"] == "outside"
    assert "current" in "; ".join(env_out["issues"]) and env_out["measured"]["c_rate"][1] == pytest.approx(8.0 / (CAP_AH * NP), abs=1e-3)
    # no PASS check for the envelope on a scenario without outcome requirements, inside or outside
    assert not [c for c in c_in + c_out if c.check_id == "CHK-PLANT-VALIDITY"]
    assert [(c.check_id, c.verdict, c.reason_code) for c in c_in] == [(c.check_id, c.verdict, c.reason_code) for c in c_out]
    assert TRIP_CHECKS <= {c.check_id for c in c_out}
    assert v_in == v_out == PASS, [(c.check_id, c.verdict, c.reason_code, c.reason) for c in c_out if c.verdict != PASS]


def test_outcome_scenario_outside_envelope_is_inconclusive_with_measured_value_kept(tmp_path, rs):
    spec = _spec(["REQ-COV-SAFE-01"], expect="bound_holds")
    verdict, checks, env = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=OUTSIDE_ENV))
    b = _by_id(checks)
    assert verdict == INCONCLUSIVE and env["status"] == "outside"
    assert b["CHK-OUTCOME-BOUND"].verdict == INCONCLUSIVE and b["CHK-OUTCOME-BOUND"].reason_code == "PLANT_OUT_OF_VALIDITY"
    assert b["CHK-OUTCOME-BOUND"].measured["extreme_v"] == pytest.approx(4.233)          # evidence kept
    assert "gave PASS" in b["CHK-OUTCOME-BOUND"].reason
    pv = b["CHK-PLANT-VALIDITY"]
    assert pv.verdict == INCONCLUSIVE and pv.reason_code == "PLANT_OUT_OF_VALIDITY" and pv.req_id == "REQ-COV-SAFE-01"
    assert pv.expected["current_c_rate"] == [-0.5, 0.0] and pv.basis == "fixture: hold-outs H1-H3"
    # a bound the plant log violates is not a FAIL outside the envelope either: the model is not trusted there
    _, checks, _ = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "viol", rs, validity=OUTSIDE_ENV, vmax_plant_peak=4.26))
    ob = _by_id(checks)["CHK-OUTCOME-BOUND"]
    assert ob.verdict == INCONCLUSIVE and ob.measured["extreme_v"] == pytest.approx(4.26) and "gave FAIL (BOUND_VIOLATED)" in ob.reason


def test_outcome_scenario_inside_envelope_is_judged(tmp_path, rs):
    spec = _spec(["REQ-COV-SAFE-01"], expect="bound_holds")
    verdict, checks, env = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "ok", rs, validity=INSIDE_ENV))
    b = _by_id(checks)
    assert verdict == PASS and env["status"] == "inside"
    assert b["CHK-OUTCOME-BOUND"].verdict == PASS and b["CHK-PLANT-VALIDITY"].verdict == PASS
    assert b["CHK-PLANT-VALIDITY"].req_id == "REQ-COV-SAFE-01"
    verdict, checks, _ = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "bad", rs, validity=INSIDE_ENV, vmax_plant_peak=4.26))
    assert verdict == FAIL and _by_id(checks)["CHK-OUTCOME-BOUND"].reason_code == "BOUND_VIOLATED"


def test_mixed_scenario_gates_only_the_outcome_checks(tmp_path, rs):
    spec = _spec(["REQ-COV-TRIP-01", "REQ-COV-SAFE-01"])
    verdict, checks, _ = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=OUTSIDE_ENV))
    assert verdict == INCONCLUSIVE
    gated = [c for c in checks if c.verdict == INCONCLUSIVE]
    assert {c.check_id for c in gated} == {"CHK-OUTCOME-BOUND", "CHK-PLANT-VALIDITY"}
    assert all(c.verdict == PASS for c in checks if c.check_id in TRIP_CHECKS)


def test_validity_demo_is_a_designed_inconclusive(tmp_path, rs):
    spec = _spec(["REQ-COV-TRIP-01", "REQ-COV-SAFE-01"], expect="out_of_validity")
    verdict, checks, env = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=OUTSIDE_ENV))
    b = _by_id(checks)
    assert verdict == INCONCLUSIVE                                      # never turned into PASS by reconcile
    assert b["CHK-PLANT-VALIDITY"].reason_code == "PLANT_OUT_OF_VALIDITY" and "designed outcome" in b["CHK-PLANT-VALIDITY"].reason
    assert "designed outcome" in b["CHK-OUTCOME-BOUND"].reason
    assert all(c.verdict == PASS for c in checks if c.check_id in TRIP_CHECKS)   # the DUT verdicts stand
    assert designed_outcome_met("out_of_validity", checks) is True
    # inside a (widened) envelope the demonstration does not happen, and that is visible
    _, checks_in, _ = judge_tier_b_full(spec, rs, _run_folder(tmp_path / "in", rs, validity=INSIDE_ENV))
    assert designed_outcome_met("out_of_validity", checks_in) is False
    assert designed_outcome_met("trip", checks) is None


def test_reconcile_keeps_designed_conversions_and_never_passes_the_gate():
    c = [CheckResult("CHK-RECOVERY-COND", "R", INCONCLUSIVE, reason_code="CONDITION_NEVER_MET"),
         CheckResult("CHK-OUTCOME-BOUND", "S", INCONCLUSIVE, reason_code="PLANT_OUT_OF_VALIDITY"),
         CheckResult("CHK-PLANT-VALIDITY", "S", INCONCLUSIVE, reason_code="PLANT_OUT_OF_VALIDITY")]
    out = _by_id(reconcile(c, "trip_latched"))
    assert out["CHK-RECOVERY-COND"].verdict == PASS and out["CHK-RECOVERY-COND"].reason_code == "NOT_REACHED_BY_DESIGN"
    assert out["CHK-OUTCOME-BOUND"].verdict == INCONCLUSIVE and out["CHK-PLANT-VALIDITY"].verdict == INCONCLUSIVE
    out = _by_id(reconcile(c, "out_of_validity"))
    assert out["CHK-RECOVERY-COND"].verdict == INCONCLUSIVE           # only the designed codes of that class
    assert out["CHK-PLANT-VALIDITY"].verdict == INCONCLUSIVE and out["CHK-PLANT-VALIDITY"].reason.startswith("designed outcome")


def test_missing_envelope_gates_outcome_checks_as_unvalidated(tmp_path, rs):
    folder = _run_folder(tmp_path, rs, validity=None, with_result=False)
    _, checks, env = judge_tier_b_full(_spec(["REQ-COV-SAFE-01"], expect="bound_holds"), rs, folder)
    assert env is None
    b = _by_id(checks)
    assert b["CHK-OUTCOME-BOUND"].reason_code == "PLANT_UNVALIDATED" and b["CHK-PLANT-VALIDITY"].reason_code == "PLANT_UNVALIDATED"
    verdict, checks = judge_tier_b(_spec(["REQ-COV-TRIP-01"]), rs, folder)
    assert verdict == PASS and "CHK-PLANT-VALIDITY" not in _by_id(checks)


# ----------------------------------------------------------------------------- pure envelope evaluation
VALIDITY = {"soc": [0, 1], "temperature_c": [25, 25], "current_c_rate": [-2.91, 0.679], "basis": "datasheet window"}


def _job(soc0=0.5, temp=25.0, np_cells=4):
    return {"pack": {"np": np_cells, "temperature_c": temp, "initial_soc": soc0, "cell_stage": "S0"}}


def _plant(i_a, n=100, dt=0.1):
    t = np.arange(n) * dt
    return {"t": t, "i_pack_a": np.full(n, float(i_a)), "v_group_1": np.full(n, 3.7)}


def test_envelope_inside_and_current_outside():
    env = evaluate_plant_validity(VALIDITY, 5.0, _job(), _plant(8.0))
    assert env["status"] == "inside" and env["measured"]["c_rate"] == [0.4, 0.4] and env["stage"] == "S0" and not env["issues"]
    env = evaluate_plant_validity(VALIDITY, 5.0, _job(), _plant(20.0))
    assert env["status"] == "outside" and "current" in env["issues"][0]
    assert "outside (S0)" in envelope_summary(env) and "+1.00..+1.00 C" in envelope_summary(env)


def test_envelope_soc_per_cell_and_temperature():
    env = evaluate_plant_validity(VALIDITY, 5.0, _job(soc0=0.01), _plant(-20.0, n=400))
    assert env["status"] == "outside" and "SOC" in env["issues"][0] and env["measured"]["soc"][0] < 0
    # per-cell initial SOC: the emptiest cell counts, not the group mean
    env = evaluate_plant_validity({**VALIDITY, "soc": [0.1, 1.0]}, 5.0, _job(soc0=[[0.05, 0.5], [0.5, 0.5]], np_cells=2), _plant(0.0))
    assert env["status"] == "outside" and env["measured"]["soc"][0] == pytest.approx(0.05)
    env = evaluate_plant_validity(VALIDITY, 5.0, _job(temp=10.0), _plant(1.0))
    assert env["status"] == "outside" and "temperature" in env["issues"][0]
    env = evaluate_plant_validity(None, 5.0, _job(), _plant(1.0))
    assert env["status"] == "unvalidated"


def test_empty_derived_envelope_is_unvalidated():
    # derive_envelope with no passing pair writes soc [0 0], current [0 0], empty true; a rested
    # run at SOC 0 must not count as "inside" that placeholder box
    empty = {"soc": [0, 0], "current_c_rate": [0, 0], "temperature_c": [25, 25], "empty": True,
             "basis": "S9: no hold-out meets the criteria"}
    env = evaluate_plant_validity(empty, 5.0, _job(soc0=0.0), _plant(0.0))
    assert env["status"] == "unvalidated" and "empty" in env["issues"][0]
    out = gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "REQ-X", PASS, reason_code="OK")], env, ["REQ-X"])
    assert [c.verdict for c in out] == [INCONCLUSIVE, INCONCLUSIVE] and out[0].reason_code == "PLANT_UNVALIDATED"
    # a non-empty derived envelope is evaluated as before
    env = evaluate_plant_validity({**VALIDITY, "empty": False}, 5.0, _job(), _plant(8.0))
    assert env["status"] == "inside"


def test_gate_function_without_outcome_requirements_is_identity():
    checks = [CheckResult("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01", FAIL, reason_code="LATE_TRIP")]
    env = {"status": "outside", "issues": ["current +1.00 C outside"], "basis": "b"}
    assert gate_plant_dependent(checks, env, []) == checks
    out = gate_plant_dependent(checks, env, ["REQ-X"])
    assert out[0] == checks[0] and out[-1].check_id == "CHK-PLANT-VALIDITY" and out[-1].req_id == "REQ-X"


def test_run_record_carries_the_envelope(tmp_path, rs, monkeypatch):
    """run_tier_b with a fake engine adapter: results.plant_envelope is run information."""
    import bms_core.adapters as adapters
    from bms_core.tier_b import run_tier_b

    def fake_batch(job_file, out_dir, **kw):
        _run_folder(Path(out_dir), rs, validity=OUTSIDE_ENV)
        (Path(out_dir) / "job.json").write_text(Path(job_file).read_text(encoding="utf-8"), encoding="utf-8")
        return {"engine_status": "ok", "cell_stage": "S3", "ticks": 121}

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    spec = ScenarioSpec(id="SCN-TEST", tier="B", verifies=["REQ-COV-TRIP-01"], expect="trip_latched",
                        pack={"ns": 3, "np": NP, "initial_soc": [[0.98] * NP, [0.93] * NP, [0.90] * NP]},
                        stimulus={"mode": "plant", "stop_time_s": 12.0, "request": {"t": [0.0], "i_a": [8.0]}})
    rec = run_tier_b(spec, rs, desc, params, out_dir=tmp_path / "RUN-X", coverage=False)
    assert rec["scenario"]["pack"]["cell_stage"] == "S3"                  # DEFAULT_PACK stage
    env = rec["results"]["plant_envelope"]
    assert env["status"] == "outside" and env["stage"] == "S3" and env["summary"].startswith("outside (S3)")
    assert rec["results"]["verdict"] == PASS and rec["results"]["designed_outcome_met"] is None
    assert not [c for c in rec["results"]["checks"] if c["check_id"] == "CHK-PLANT-VALIDITY"]
    assert json.loads((tmp_path / "RUN-X" / "run_record.json").read_text(encoding="utf-8"))["results"]["plant_envelope"]["status"] == "outside"
