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


def test_mixed_scenario_traceability_is_per_requirement(tmp_path, rs):
    """Judged by the real oracle: the gate makes the scenario INCONCLUSIVE through the outcome bound only, so the trip
    requirement of the same scenario is PASS in the traceability matrix and the outcome requirement INCONCLUSIVE."""
    from bms_core.evidence.trace import traceability_matrix

    spec = _spec(["REQ-COV-TRIP-01", "REQ-COV-SAFE-01"])
    verdict, checks, _ = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=OUTSIDE_ENV))
    assert verdict == INCONCLUSIVE
    tm = traceability_matrix([{"scenario_id": "SCN-TEST", "verifies": spec.verifies, "checks": [c.to_dict() for c in checks],
                               "verdict": verdict}])
    assert (tm["REQ-COV-TRIP-01"][PASS], tm["REQ-COV-TRIP-01"][INCONCLUSIVE]) == (1, 0)
    assert (tm["REQ-COV-SAFE-01"][PASS], tm["REQ-COV-SAFE-01"][INCONCLUSIVE], tm["REQ-COV-SAFE-01"]["not_assessed"]) == (0, 1, 0)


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
    from bms_core.generator_b import default_stage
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
    assert rec["scenario"]["pack"]["cell_stage"] == default_stage()       # DEFAULT_PACK: the shipped stage (fallback S3)
    env = rec["results"]["plant_envelope"]
    assert env["status"] == "outside" and env["stage"] == "S3" and env["summary"].startswith("outside (S3)")
    assert rec["results"]["verdict"] == PASS and rec["results"]["designed_outcome_met"] is None
    assert not [c for c in rec["results"]["checks"] if c["check_id"] == "CHK-PLANT-VALIDITY"]
    assert json.loads((tmp_path / "RUN-X" / "run_record.json").read_text(encoding="utf-8"))["results"]["plant_envelope"]["status"] == "outside"
    assert "warnings" not in rec["engine"] and "pack_initial_hysteresis_state_ignored" not in rec["engine"]   # older engine: absent


def test_run_record_carries_the_engine_run_information(tmp_path, rs, monkeypatch):
    """result.json warnings (jsonencode writes one warning as a plain string) and pack_initial_hysteresis_state_ignored
    reach the run record in one representation (list of strings, bool); they never change a verdict."""
    import bms_core.adapters as adapters
    from bms_core.adapters import engine_notes
    from bms_core.tier_b import run_tier_b

    extra = {}

    def fake_batch(job_file, out_dir, **kw):
        _run_folder(Path(out_dir), rs, validity=OUTSIDE_ENV)
        (Path(out_dir) / "job.json").write_text(Path(job_file).read_text(encoding="utf-8"), encoding="utf-8")
        return {"engine_status": "ok", "cell_stage": "S3", "ticks": 121, **extra}

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    spec = ScenarioSpec(id="SCN-TEST", tier="B", verifies=["REQ-COV-TRIP-01"], expect="trip_latched",
                        pack={"ns": 3, "np": NP, "initial_soc": [[0.98] * NP, [0.93] * NP, [0.90] * NP]},
                        stimulus={"mode": "plant", "stop_time_s": 12.0, "request": {"t": [0.0], "i_a": [8.0]}})
    extra.update({"warnings": "Simscape: zero-crossing detection is disabled", "pack_initial_hysteresis_state_ignored": 1})
    rec = run_tier_b(spec, rs, desc, params, out_dir=tmp_path / "RUN-A", coverage=False)
    assert rec["engine"]["warnings"] == ["Simscape: zero-crossing detection is disabled"]
    assert rec["engine"]["pack_initial_hysteresis_state_ignored"] is True and rec["results"]["verdict"] == PASS
    on_disk = json.loads((tmp_path / "RUN-A" / "run_record.json").read_text(encoding="utf-8"))["engine"]
    assert on_disk["warnings"] == ["Simscape: zero-crossing detection is disabled"] and on_disk["pack_initial_hysteresis_state_ignored"] is True
    extra.update({"warnings": [], "pack_initial_hysteresis_state_ignored": False})
    rec = run_tier_b(spec, rs, desc, params, out_dir=tmp_path / "RUN-B", coverage=False)
    assert rec["engine"]["warnings"] == [] and rec["engine"]["pack_initial_hysteresis_state_ignored"] is False
    # the tolerant reader used by the report, the app and the CLI
    assert engine_notes(None) == engine_notes({}) == {"warnings": [], "hyst_ignored": False}
    assert engine_notes({"warnings": None, "pack_initial_hysteresis_state_ignored": [True]}) == {"warnings": [], "hyst_ignored": True}
    assert engine_notes({"warnings": ["a", " ", None, "b"], "pack_initial_hysteresis_state_ignored": "false"})["warnings"] == ["a", "b"]
    assert engine_notes({"warnings": [{"identifier": "sm:zc", "message": "zero crossing off"}]})["warnings"] == ["sm:zc: zero crossing off"]


# ----------------------------------------------------------------------------- v2 validity map (rule strict-per-bin v2)
def _bin(lo, c_lo, c_hi, holdouts=("H1", "H6")):
    return {"soc_lo": lo, "soc_hi": round(lo + 0.1, 1), "c_rate_lo": c_lo, "c_rate_hi": c_hi, "n_counted": len(holdouts),
            "holdouts": list(holdouts)}


def _map(*bins, **extra):
    return {"rule": "strict-per-bin v2", "empty": False, "temperature_c": [25, 25], "map": list(bins),
            "basis": "fixture: failing counted pairs H2 [0.1, 0.2)", "legacy_union_box": {"soc": [0, 1], "current_c_rate": [-9, 9]},
            **extra}


MAP_IN = _map(_bin(0.8, -0.5, 0.5), _bin(0.9, -0.5, 0.5))


def test_map_inside_is_judged(tmp_path, rs):
    spec = _spec(["REQ-COV-SAFE-01"], expect="bound_holds")
    verdict, checks, env = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=MAP_IN))
    b = _by_id(checks)
    assert env["status"] == "inside" and not env["issues"] and "first_violation" not in env
    assert verdict == PASS and b["CHK-OUTCOME-BOUND"].verdict == PASS and b["CHK-PLANT-VALIDITY"].verdict == PASS
    assert b["CHK-PLANT-VALIDITY"].expected["rule"] == "strict-per-bin v2" and len(b["CHK-PLANT-VALIDITY"].expected["map"]) == 2
    assert env["measured"]["soc"][0] == pytest.approx(0.90) and env["measured"]["c_rate"][1] == pytest.approx(8.0 / (CAP_AH * NP), abs=1e-3)


def test_map_outside_by_c_rate_reports_the_first_violating_sample(tmp_path, rs):
    narrow = _map(_bin(0.8, -0.5, 0.5), _bin(0.9, -0.5, 0.3))     # the top bin allows only +0.3C; the run charges at +0.41C
    spec = _spec(["REQ-COV-TRIP-01", "REQ-COV-SAFE-01"])
    verdict, checks, env = judge_tier_b_full(spec, rs, _run_folder(tmp_path, rs, validity=narrow))
    fv = env["first_violation"]
    assert env["status"] == "outside" and fv["t_s"] == 0.0 and fv["group"] == 1 and fv["soc"] == pytest.approx(0.98)
    assert fv["c_rate"] == pytest.approx(8.0 / (CAP_AH * NP)) and "C-rate +0.412 C outside [-0.500, +0.300] C in bin [0.90, 1.00]" in fv["reason"]
    assert env["issues"][0].startswith("first sample outside the validity map at t = 0.00 s, group 1 (initial SOC 0.98)")
    b = _by_id(checks)
    assert verdict == INCONCLUSIVE and b["CHK-OUTCOME-BOUND"].reason_code == "PLANT_OUT_OF_VALIDITY"
    assert "first sample outside the validity map" in b["CHK-PLANT-VALIDITY"].reason
    assert all(c.verdict == PASS for c in checks if c.check_id in TRIP_CHECKS)          # DUT-behaviour verdicts not gated
    assert "outside (S3)" in envelope_summary(env) and "group 1" in envelope_summary(env)


def test_map_outside_by_soc_at_start_and_during_the_run():
    v = _map(_bin(0.9, -1.0, 1.0))
    # group 2 starts in an unvalidated bin
    env = evaluate_plant_validity(v, 5.0, {"pack": {"ns": 2, "np": 1, "temperature_c": 25.0, "initial_soc": [[0.95], [0.85]]}},
                                  _plant(0.0))
    assert env["status"] == "outside" and env["first_violation"]["group"] == 2 and env["first_violation"]["t_s"] == 0.0
    assert "SOC 0.8500 is in no validated bin" in env["issues"][0]
    # a 1C discharge from SOC 0.905 leaves the only validated bin after about 18 s
    env = evaluate_plant_validity(v, 5.0, {"pack": {"ns": 1, "np": 1, "temperature_c": 25.0, "initial_soc": 0.905}},
                                  _plant(-5.0, n=400))
    fv = env["first_violation"]
    assert env["status"] == "outside" and fv["t_s"] == pytest.approx(18.0, abs=0.2) and fv["soc"] < 0.9
    assert fv["n_outside"] == pytest.approx(400 - 181, abs=2)
    # per-cell initial SOC inside a group: the emptiest cell counts
    env = evaluate_plant_validity(v, 5.0, {"pack": {"ns": 1, "np": 2, "temperature_c": 25.0, "initial_soc": [[0.95, 0.89]]}},
                                  _plant(0.0))
    assert env["status"] == "outside" and env["first_violation"]["soc0"] == 0.89
    # temperature outside the map's validated range
    env = evaluate_plant_validity(v, 5.0, {"pack": {"ns": 1, "np": 1, "temperature_c": 10.0, "initial_soc": 0.95}}, _plant(0.0))
    assert env["status"] == "outside" and "temperature" in env["issues"][0]


def test_map_bin_edges_and_matlab_shapes():
    # a single-bin map written by jsonencode (object, not list) with holdouts as a string; edges closed with 1e-6
    one = _map()
    one["map"] = {"soc_lo": 0.2, "soc_hi": 0.3, "c_rate_lo": -0.5, "c_rate_hi": 0.0, "n_counted": 1, "holdouts": "H1"}
    job = lambda s: {"pack": {"ns": 1, "np": 4, "temperature_c": 25.0, "initial_soc": s}}
    assert evaluate_plant_validity(one, 5.0, job(0.3), _plant(0.0))["status"] == "inside"
    assert evaluate_plant_validity(one, 5.0, job(0.3 + 2e-6), _plant(0.0))["status"] == "outside"
    env = evaluate_plant_validity(one, 5.0, job(0.25), _plant(5e-7 * 20))          # +5e-7 C: within the 1e-6 tolerance
    assert env["status"] == "inside"
    env = evaluate_plant_validity(one, 5.0, job(0.25), _plant(0.01 * 20))           # +0.01 C charge: the bin allows none
    assert env["status"] == "outside" and "C-rate +0.010 C outside [-0.500, +0.000] C" in env["issues"][0]
    assert env["declared"]["map"][0]["holdouts"] == ["H1"]
    # adjacent bins: a sample on the shared edge is inside when either bin allows its C-rate
    two = _map(_bin(0.2, -0.5, 0.0), _bin(0.3, -0.5, 0.5))
    assert evaluate_plant_validity(two, 5.0, job(0.3), _plant(0.4 * 20))["status"] == "inside"
    # entries marked validated: false are not bins of the map
    flagged = _map(_bin(0.2, -0.5, 0.0), {**_bin(0.3, -0.5, 0.5), "validated": False})
    assert evaluate_plant_validity(flagged, 5.0, job(0.35), _plant(0.0))["status"] == "outside"


def test_empty_map_is_unvalidated_and_gates_as_unvalidated():
    for empty in (_map(empty=True), _map(), {"rule": "strict-per-bin v2", "map": {}, "empty": False}):
        env = evaluate_plant_validity(empty, 5.0, _job(), _plant(0.0))
        assert env["status"] == "unvalidated" and "validity map" in env["issues"][0] and "is empty" in env["issues"][0]
        out = gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "REQ-X", PASS, reason_code="OK")], env, ["REQ-X"])
        assert [c.verdict for c in out] == [INCONCLUSIVE, INCONCLUSIVE] and out[0].reason_code == "PLANT_UNVALIDATED"
    # a map validating some bin is not empty even when the legacy union box is wider
    env = evaluate_plant_validity(MAP_IN, 5.0, _job(soc0=0.5), _plant(0.0))
    assert env["status"] == "outside" and "no validated bin" in env["issues"][0]


def test_v1_box_still_accepted_next_to_v2():
    from bms_core.oracle.plant_validity import map_coverage, validity_kind, validity_text
    assert validity_kind(VALIDITY) == "box" and validity_kind(MAP_IN) == "map" and validity_kind(None) == "none"
    assert evaluate_plant_validity(VALIDITY, 5.0, _job(), _plant(8.0))["status"] == "inside"
    assert "first_violation" not in evaluate_plant_validity(VALIDITY, 5.0, _job(), _plant(20.0))
    assert map_coverage(MAP_IN) == pytest.approx(0.2) and map_coverage(_map(empty=True)) == 0.0
    assert validity_text(MAP_IN).startswith("validity map (strict-per-bin v2): SOC [0.80, 0.90] -0.500..+0.500 C")
    assert "validity box SOC [0, 1]" in validity_text(VALIDITY) and validity_text({}) == "no validity envelope declared"


def test_validity_text_states_the_closed_intervals_the_gate_checks():
    """validity_text writes a validated bin as the closed interval the gate checks and says that the edges are inclusive
    within 1e-6; the gate (unchanged) accepts a sample on either SOC edge and on the C-rate edges within that tolerance."""
    from bms_core.oracle.plant_validity import TOL, in_map, map_bins, validity_text
    s5 = _map({"soc_lo": 0.30000000000000004, "soc_hi": 0.4, "c_rate_lo": -1.497853611508144, "c_rate_hi": 0.5088431933071618,
               "n_counted": 10, "holdouts": ["H1", "H13"]})
    txt = validity_text(s5)
    assert "SOC [0.30, 0.40] -1.498..+0.509 C" in txt and ", 25..25 degC" in txt     # C-rates as in the report's 1c table
    assert txt.endswith("(closed intervals, as the gate checks them: SOC and C-rate edges inclusive within 1e-6)")
    assert "empty" in validity_text(_map(empty=True)) and "closed intervals" not in validity_text(_map(empty=True))
    bins = map_bins(s5)
    assert TOL == 1e-6
    assert in_map(bins, 0.3 - 0.5e-6, 0.0) and in_map(bins, 0.4 + 0.5e-6, 0.0)          # both SOC edges inclusive within 1e-6
    assert not in_map(bins, 0.3 - 2e-6, 0.0) and not in_map(bins, 0.4 + 2e-6, 0.0)
    assert in_map(bins, 0.35, -1.497853611508144 - 0.5e-6) and not in_map(bins, 0.35, -1.4979 - 2e-6)
    assert in_map(bins, 0.35, 0.5088431933071618 + 0.5e-6) and not in_map(bins, 0.35, 0.5089 + 2e-6)


def test_unequal_cells_of_a_parallel_group():
    """Reviewer finding (2026-11-03, low): the gate's per-cell C-rate and SOC are the equal split of the pack current,
    exact only for identical cells. Cells of a group with different initial SOC or OCV: currents circulate that plant.csv
    does not log, so a run cannot be shown inside (unknown -> PLANT_UNVALIDATED). Cells that differ only in capacity, R0
    or RC: the status is kept and marked approximate, also in the CHK-PLANT-VALIDITY reason."""
    from bms_core.oracle.plant_validity import unequal_cells
    s5 = _map({"soc_lo": 0.3, "soc_hi": 0.4, "c_rate_lo": -1.5, "c_rate_hi": 0.5, "n_counted": 10, "holdouts": ["H1"]})
    job = lambda **pack: {"pack": {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.35, **pack}}
    flat = {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}
    # identical cells (the positive control): exact, inside
    env = evaluate_plant_validity(s5, 4.86, job(deviation=flat), _plant(-27.5))
    assert env["status"] == "inside" and "approximation" not in env and unequal_cells(job(deviation=flat)["pack"]) == ([], [])
    # per-group SOC rows with equal cells inside each group (the generator's COV / CUV designs): not unequal
    rows = [[0.35] * 4, [0.36] * 4, [0.34] * 4]
    assert unequal_cells(job(initial_soc=rows)["pack"]) == ([], [])
    # R0 / capacity / RC deviations only: kept, marked approximate (summary and the PASS reason)
    dev = {**flat, "r0_pct": [[0, 2, -2, 1], [0, 0, 0, 0], [1, -1, 0, 0]], "capacity_pct": 0.5}
    env = evaluate_plant_validity(s5, 4.86, job(deviation=dev), _plant(-27.5))
    assert env["status"] == "inside" and env["approximation"].startswith("unequal cells (group 1 r0_pct -2..2 %; group 3 r0_pct -1..1 %)")
    assert "(approximate: unequal cells" in envelope_summary(env)
    out = gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "REQ-CUV-SAFE-01", PASS, reason_code="OK")], env, ["REQ-CUV-SAFE-01"])
    assert [c.verdict for c in out] == [PASS, PASS] and "(approximate: unequal cells" in out[-1].reason
    # different initial SOC inside a group, or OCV deviations: cannot be shown inside
    for pack in ({"initial_soc": [[0.33, 0.35, 0.35, 0.37]] * 3}, {"deviation": {**flat, "ocv_pct": [[0.1, -0.1, 0, 0]] * 3}}):
        env = evaluate_plant_validity(s5, 4.86, job(**pack), _plant(-27.5))
        assert env["status"] == "unknown" and "currents circulate between them" in env["issues"][-1], pack
        out = gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "REQ-CUV-SAFE-01", PASS, reason_code="OK")], env, ["REQ-CUV-SAFE-01"])
        assert [c.verdict for c in out] == [INCONCLUSIVE, INCONCLUSIVE] and out[0].reason_code == "PLANT_UNVALIDATED"
    # a run already outside stays outside (the issue is added); a single cell per group is never unequal
    env = evaluate_plant_validity(s5, 4.86, job(initial_soc=[[0.95, 0.9, 0.95, 0.95]] * 3), _plant(0.0))
    assert env["status"] == "outside" and len(env["issues"]) == 2
    assert unequal_cells({"ns": 3, "np": 1, "initial_soc": [0.1, 0.5, 0.9], "deviation": {"r0_pct": [1, 2, 3]}}) == ([], [])
    # a flat per-cell list in MATLAB column order (run_job reshape(v, ns, np)) is read per cell
    assert unequal_cells({"ns": 2, "np": 2, "initial_soc": [0.3, 0.3, 0.3, 0.4]})[0] == ["group 2 initial SOC 0.3..0.4"]


def test_a_judged_part_without_a_plant_sample_gets_no_soc_or_current_evaluation():
    """A closed-loop run whose first command comes in its first tick is judged on no tick, so the plant log of the judged
    part holds no sample (bms_core.tier_b.judge_tier_b_full). The envelope then says so, as it does without a plant log,
    instead of taking the range of an empty array; the temperature of the pack is still checked."""
    empty = {"t": np.array([]), "i_pack_a": np.array([]), "v_group_1": np.array([])}
    why = "the judged part of the run holds no plant sample: SOC and current not evaluated"
    for validity in (VALIDITY, MAP_IN):
        env = evaluate_plant_validity(validity, 5.0, _job(), empty)
        assert env["status"] == "unknown" and env["issues"] == [why], validity
        assert "soc" not in env["measured"] and "c_rate" not in env["measured"] and env["measured"]["temperature_c"] == [25.0, 25.0]
        assert envelope_summary(env).startswith("unknown (S0), 25 degC: the judged part")
        out = gate_plant_dependent([CheckResult("CHK-OUTCOME-BOUND", "REQ-X", PASS, reason_code="OK")], env, ["REQ-X"])
        assert [c.verdict for c in out] == [INCONCLUSIVE, INCONCLUSIVE] and out[0].reason_code == "PLANT_UNVALIDATED"
        env = evaluate_plant_validity(validity, 5.0, _job(temp=10.0), empty)
        assert env["status"] == "outside" and "temperature" in env["issues"][0] and env["issues"][1] == why, validity
