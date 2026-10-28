"""Tier B plumbing without MATLAB: scenario -> job translation, physical checks on
synthetic plant data, and judging an exported run folder when one exists."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.oracle.checks import SignalLog
from bms_core.oracle.physical import evaluate_outcome_bound, evaluate_physical_cutoff
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import Fault, ScenarioSpec
from bms_core.tier_b import judge_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
EXAMPLE = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
ACT = {"id": "REQ-ACT-DELAY-01", "kind": "actuator", "delay_ticks": 1, "residual_current_a": 0.1, "status": "assumed"}
COV = {"id": "REQ-COV-TRIP-01", "channel": "COV", "kind": "trip"}


def _desc():
    return json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))


def _params():
    return json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))


def test_example_scenario_translates_to_a_job():
    spec = ScenarioSpec.load(EXAMPLE)
    assert spec.tier == "B" and spec.pack["ns"] == 3 and spec.stimulus["mode"] == "plant"
    job = scenario_to_job(spec, _desc(), _params(), ts_s=0.1)
    assert job["id"] == "JOB-SCN-COV-CL-301"
    assert job["pack"]["np"] == 4 and job["pack"]["deviation"]["r0_pct"] == 0
    assert job["stimulus"]["ts_s"] == 0.1 and job["stimulus"]["stop_time_s"] == 12.0
    assert job["dut"]["entry"] == "bms_dut_step_v2" and len(job["dut"]["params"]["thresholds"]) == 12
    assert job["faults"] == []
    assert job["sim"] == {"coverage": True}
    assert scenario_to_job(spec, _desc(), _params(), ts_s=0.1, coverage=False)["sim"] == {"coverage": False}


def test_faults_map_to_harness_signals_and_seconds():
    spec = ScenarioSpec.load(EXAMPLE)
    spec.faults = [Fault("frozen", "max_group_voltage_v", 20, 60), Fault("noise", "pack_current_a", 0, 100, value=0.2, seed=7),
                   Fault("quantize", "temperature_c", 0, 100, value=0.5), Fault("dropout_nan", "min_group_voltage_v", 30, 33)]
    job = scenario_to_job(spec, _desc(), _params(), ts_s=0.1)
    f = {x["signal"]: x for x in job["faults"]}
    assert f["vmax"]["type"] == "frozen" and f["vmax"]["t0_s"] == pytest.approx(2.0) and f["vmax"]["t1_s"] == pytest.approx(6.0)
    assert f["i"]["type"] == "noise" and f["i"]["sigma"] == 0.2 and f["i"]["seed"] == 7
    assert f["temp"]["type"] == "quantize" and f["temp"]["step"] == 0.5
    assert f["vmin"]["type"] == "nan_dropout"
    spec.faults = [Fault("intermittent", "pack_current_a", 0, 10, period_ticks=2)]
    with pytest.raises(ValueError, match="not supported in Tier B"):
        scenario_to_job(spec, _desc(), _params(), ts_s=0.1)


def test_tier_a_scenarios_keep_their_hash_without_pack_and_stimulus():
    spec = ScenarioSpec.load(ROOT / "scenarios" / "examples" / "SCN-COV-TIM-INTERRUPT-01.yaml")
    assert "pack" not in spec.to_dict() and "stimulus" not in spec.to_dict()
    with pytest.raises(ValueError, match="tier A"):
        scenario_to_job(spec, _desc(), _params(), ts_s=0.1)


def _tick_log(n, trip_at, rec_at=None):
    trip = np.zeros(n, dtype=int)
    trip[trip_at:] = 1
    if rec_at is not None:
        trip[rec_at:] = 0
    return SignalLog(t=np.arange(n) * 0.1, ts_s=0.1, signals={}, tripped={"COV": trip},
                     charge_enable=1 - trip, discharge_enable=np.ones(n, dtype=int),
                     status=np.zeros(n, dtype=int), fault_mask=trip.astype(np.int64))


def _plant(t, i, cmd=None):
    return {"t": np.asarray(t, float), "i_pack_a": np.asarray(i, float), "i_cmd_a": np.asarray(cmd if cmd is not None else i, float),
            "v_group_1": np.full(len(t), 4.1), "v_group_2": np.full(len(t), 4.0)}


def test_physical_cutoff_pass_and_fail():
    log = _tick_log(40, trip_at=10)
    t = np.arange(0, 4.0, 0.05)
    good = np.where(t >= 1.1, 0.0, 8.0)            # cut exactly one tick after the trip tick (1.0 s)
    r = {c.check_id: c for c in evaluate_physical_cutoff(COV, ACT, log, _plant(t, good))}
    assert r["CHK-PHYS-CUTOFF"].verdict == PASS and "CHK-PHYS-RESUME" not in r
    bad = np.where(t >= 1.3, 0.0, 8.0)             # current persists two ticks too long
    r = {c.check_id: c for c in evaluate_physical_cutoff(COV, ACT, log, _plant(t, bad))}
    assert r["CHK-PHYS-CUTOFF"].verdict == FAIL and r["CHK-PHYS-CUTOFF"].reason_code == "CURRENT_NOT_CUT"


def test_physical_resume_after_recovery():
    log = _tick_log(60, trip_at=10, rec_at=30)
    t = np.arange(0, 6.0, 0.05)
    cmd = np.full(len(t), 8.0)
    i = np.where((t >= 1.1) & (t < 3.1), 0.0, 8.0)  # cut from trip+1 tick, back one tick after recovery (3.0 s)
    r = {c.check_id: c for c in evaluate_physical_cutoff(COV, ACT, log, _plant(t, i, cmd))}
    assert r["CHK-PHYS-CUTOFF"].verdict == PASS and r["CHK-PHYS-RESUME"].verdict == PASS
    stuck = np.where(t >= 1.1, 0.0, 8.0)
    r = {c.check_id: c for c in evaluate_physical_cutoff(COV, ACT, log, _plant(t, stuck, cmd))}
    assert r["CHK-PHYS-RESUME"].verdict == FAIL and r["CHK-PHYS-RESUME"].reason_code == "CURRENT_NOT_RESUMED"


def test_outcome_bound():
    rs = load_requirement_set(M50T)
    safe = oracle_view(rs.by_id("REQ-COV-SAFE-01"))
    t = np.arange(0, 2.0, 0.05)
    plant = _plant(t, np.zeros(len(t)))
    assert evaluate_outcome_bound(safe, plant)[0].verdict == PASS
    plant["v_group_1"][5] = 4.26
    r = evaluate_outcome_bound(safe, plant)[0]
    assert r.verdict == FAIL and r.reason_code == "BOUND_VIOLATED"


def test_never_tripped_is_inconclusive_for_physics():
    log = _tick_log(20, trip_at=20)
    t = np.arange(0, 2.0, 0.05)
    r = evaluate_physical_cutoff(COV, ACT, log, _plant(t, np.full(len(t), 8.0)))
    assert r[0].verdict == INCONCLUSIVE and r[0].reason_code == "CONDITION_NEVER_MET"


SMOKE = ROOT / "runs" / "tier_b_smoke"


@pytest.mark.skipif(not (SMOKE / "signals.csv").exists() or not (SMOKE / "plant.csv").exists(), reason="no Tier B smoke run exported")
def test_judge_exported_smoke_run():
    rs = load_requirement_set(M50T)
    spec = ScenarioSpec.load(EXAMPLE)
    verdict, checks = judge_tier_b(spec, rs, SMOKE)
    ids = {c.check_id for c in checks}
    assert {"CHK-TRACE-REFMODEL", "CHK-OUTCOME-BOUND"} <= ids
    assert verdict in (PASS, FAIL, INCONCLUSIVE)
    assert all(c.verdict != FAIL for c in checks if c.check_id == "CHK-OUTCOME-BOUND")
