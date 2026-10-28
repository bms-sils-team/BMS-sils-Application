"""Closed-loop scenario generator, plant validity gate and the report's identification section (no MATLAB)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from bms_core.generator_b import generate_closed_loop
from bms_core.oracle import INCONCLUSIVE, PASS
from bms_core.oracle.plant_validity import evaluate_plant_validity
from bms_core.report import build_report
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"


def _reqs():
    rs = load_requirement_set(M50T)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    return reqs


def test_closed_loop_generator_covers_every_channel():
    specs = generate_closed_loop(_reqs(), ns=3, np_cells=4)
    ids = [s.id for s in specs]
    assert len(ids) == len(set(ids)) == 8
    by_variant = {s.generator["variant"]: s for s in specs}
    assert set(by_variant) == {"COV-CHARGE", "COV-NSNP-SPREAD", "CUV-DISCHARGE", "OCC-STEP", "OCC-VALIDITY-DEMO", "OCD-STEP", "OT-RAMP", "UT-RAMP"}
    assert all(s.tier == "B" and s.stimulus and s.pack["ns"] == 3 for s in specs)
    assert "REQ-COV-SAFE-01" in by_variant["COV-CHARGE"].verifies and "REQ-CUV-SAFE-01" in by_variant["CUV-DISCHARGE"].verifies
    assert by_variant["OT-RAMP"].stimulus["temperature"]["c"][-1] == 60.0 and by_variant["UT-RAMP"].stimulus["temperature"]["c"][-1] == -25.0
    assert by_variant["OCC-STEP"].stimulus["request"]["i_a"][0] == 12.831        # 1.05 x 12.22 A
    assert by_variant["OCC-VALIDITY-DEMO"].expect == "out_of_validity"
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    for s in specs:
        job = scenario_to_job(s, desc, params, ts_s=0.1)
        assert job["pack"]["np"] == 4 and job["stimulus"]["mode"] == "plant"


VALIDITY = {"soc": [0, 1], "temperature_c": [25, 25], "current_c_rate": [-2.91, 0.679], "basis": "datasheet window"}


def _job(i_a=8.0, soc0=0.5, temp=25.0, np_cells=4):
    return {"pack": {"np": np_cells, "temperature_c": temp, "initial_soc": soc0}, "stimulus": {"mode": "plant"}}


def _plant(i_a, n=100, dt=0.1):
    t = np.arange(n) * dt
    return {"t": t, "i_pack_a": np.full(n, float(i_a)), "v_group_1": np.full(n, 3.7)}


def test_plant_validity_inside_window_passes():
    r = evaluate_plant_validity(VALIDITY, 5.0, _job(8.0), _plant(8.0), ["REQ-COV-TRIP-01"])
    assert r[0].verdict == PASS and r[0].measured["c_rate"] == [0.4, 0.4]


def test_plant_validity_current_outside_window_is_inconclusive():
    r = evaluate_plant_validity(VALIDITY, 5.0, _job(20.0), _plant(20.0), ["REQ-OCC-TRIP-01"])
    assert r[0].verdict == INCONCLUSIVE and r[0].reason_code == "PLANT_OUT_OF_VALIDITY" and "current" in r[0].reason


def test_plant_validity_soc_and_temperature():
    r = evaluate_plant_validity(VALIDITY, 5.0, _job(-20.0, soc0=0.01), _plant(-20.0, n=400), ["REQ-CUV-TRIP-01"])
    assert r[0].verdict == INCONCLUSIVE and "SOC" in r[0].reason
    r = evaluate_plant_validity(VALIDITY, 5.0, _job(1.0, temp=10.0), _plant(1.0), ["REQ-COV-TRIP-01"])
    assert r[0].verdict == INCONCLUSIVE and "temperature" in r[0].reason
    r = evaluate_plant_validity(None, 5.0, _job(), _plant(1.0), ["REQ-COV-TRIP-01"])
    assert r[0].reason_code == "PLANT_UNVALIDATED"


def test_report_identification_section(tmp_path):
    study = {"label": "synthetic M50T-like cell", "created_utc": "2026-10-27T09:00:00Z",
             "criteria": {"rmse_mv": 20, "max_abs_mv": 50, "capacity_pct": 3},
             "holdout": {"n_samples": 18001, "duration_s": 1800, "soc0": 0.9}, "first_stage_passing": "S1",
             "stages": [{"stage": "S0", "data_used": "datasheet", "model": "linear", "rmse_mv": 103.4, "max_abs_mv": 190.0, "capacity_error_pct": 3.09, "pass": False},
                        {"stage": "S3", "data_used": "+ relaxation", "model": "1 RC", "rmse_mv": 2.93, "max_abs_mv": 5.27, "capacity_error_pct": -0.03, "pass": True}]}
    p = tmp_path / "study.json"
    p.write_text(json.dumps(study), encoding="utf-8")
    html = build_report(out=tmp_path / "r.html", reqset=M50T, identification=p).read_text(encoding="utf-8")
    assert "1b. Plant model identification (synthetic M50T-like cell)" in html
    assert "103.4" in html and "2.9" in html and "first stage meeting the criteria: <strong>S1</strong>" in html
    assert "self-validation on a synthetic cell" in html
