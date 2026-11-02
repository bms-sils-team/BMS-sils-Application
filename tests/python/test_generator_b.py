"""Stage-aware closed-loop scenario generator (no MATLAB), on small fixture plant files.

The live engine/plant/*.json files are rewritten by the identification study, so these
tests use fixture files in tmp_path; only test_live_plant_files_structure reads the live
folder, and only for its structure. The plant validity gate is tested in
test_plant_validity_gate.py, the report in test_report.py."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from bms_core.generator_b import (GEN_VERSION, SPREAD_FALLBACK, available_stages, default_stage, generate_closed_loop,
                                  load_spread, load_stage_plant)
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
CAP = 4.86
SOC_BP = [round(0.05 * k, 2) for k in range(21)]
OCV = [2.524, 3.046, 3.228, 3.371, 3.453, 3.494, 3.552, 3.595, 3.628, 3.662, 3.704, 3.753, 3.804, 3.854, 3.903, 3.952,
       4.008, 4.059, 4.085, 4.109, 4.194]
R0 = [0.0314, 0.0303, 0.0292, 0.0281, 0.0274, 0.0269, 0.0267, 0.0266, 0.0264, 0.0264, 0.0263, 0.0263, 0.0262, 0.0262,
      0.0262, 0.0261, 0.0262, 0.0263, 0.0265, 0.0269, 0.0274]
EVIDENCE_ENV = {"soc": [0.10, 1.0], "current_c_rate": [-0.5, 0.0], "temperature_c": [25, 25], "basis": "fixture: H1/H2 discharge only"}
WIDE_ENV = {"soc": [0.05, 1.0], "current_c_rate": [-1.0, 0.2], "temperature_c": [25, 25], "basis": "fixture: wide"}


def _plant_file(folder: Path, stage="S3", validity=EVIDENCE_ENV, capacity=CAP) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    d = {"stage": stage, "source": "fixture", "capacity_ah": capacity, "soc_bp": SOC_BP, "temp_bp_k": [273.15, 298.15, 318.15],
         "ocv_v": [[v] * 3 for v in OCV], "r0_ohm": [[r] * 3 for r in R0], "r1_ohm": [0.02] * 21, "tau1_s": [80.0] * 21,
         "has_rc": True, "v_range_v": [0, None], "notes": "fixture", "identified_from": {}, "validity": validity}
    p = folder / f"m50t_{stage.lower()}.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def _spread_file(folder: Path) -> None:
    (folder / "m50t_spread.json").write_text(json.dumps({"n_cells": 17, "capacity_pct_std": 0.5, "r0_pct_std": 2.0,
                                                         "r1_pct_std": 5.0, "tau1_pct_std": 4.0, "source": "fixture spread study",
                                                         "created_utc": "2026-11-02T00:00:00Z"}), encoding="utf-8")


def _reqs():
    rs = load_requirement_set(M50T)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    return reqs


def _kinds():
    return {r["id"]: r["kind"] for r in _reqs()}


def _v_load(soc, i_cell):
    return float(np.interp(soc, SOC_BP, OCV) + np.interp(soc, SOC_BP, R0) * i_cell)


def _gen(folder, **kw):
    return {s.generator["variant"]: s for s in generate_closed_loop(_reqs(), ns=3, np_cells=4, plant_dir=folder, **kw)}


def test_generator_covers_every_channel_and_splits_trip_from_outcome(tmp_path):
    _plant_file(tmp_path)
    specs = generate_closed_loop(_reqs(), ns=3, np_cells=4, plant_dir=tmp_path)
    ids = [s.id for s in specs]
    assert len(ids) == len(set(ids)) == 10
    v = {s.generator["variant"]: s for s in specs}
    assert set(v) == {"COV-CHARGE", "COV-NSNP-SPREAD", "COV-SAFE", "CUV-DISCHARGE", "CUV-SAFE", "OCC-STEP", "OCC-VALIDITY-DEMO",
                      "OCD-STEP", "OT-RAMP", "UT-RAMP"}
    kinds = _kinds()
    for name, s in v.items():
        assert s.tier == "B" and s.pack["cell_stage"] == "S3" and s.generator["generator_version"] == GEN_VERSION
        if name.endswith("-SAFE"):
            assert {kinds[r] for r in s.verifies} == {"outcome"} and s.expect == "bound_holds"
        elif name != "OCC-VALIDITY-DEMO":
            assert {kinds[r] for r in s.verifies} == {"trip"}, name              # trip scenarios verify only trips
    assert v["COV-SAFE"].verifies == ["REQ-COV-SAFE-01"] and v["CUV-SAFE"].verifies == ["REQ-CUV-SAFE-01"]
    assert v["COV-SAFE"].id == "SCN-CL-COV-SAFE-01" and v["CUV-SAFE"].id == "SCN-CL-CUV-SAFE-01"
    demo = v["OCC-VALIDITY-DEMO"]
    assert demo.expect == "out_of_validity" and "REQ-COV-SAFE-01" in demo.verifies and "REQ-OCC-TRIP-01" in demo.verifies
    assert v["OT-RAMP"].stimulus["temperature"]["c"][-1] == 60.0 and v["UT-RAMP"].stimulus["temperature"]["c"][-1] == -25.0
    assert v["OCC-STEP"].stimulus["request"]["i_a"][0] == 12.831        # 1.05 x 12.22 A (threshold-based, stage independent)
    assert v["COV-CHARGE"].generator["plant"] == {"stage": "S3", "source": "m50t_s3.json", "capacity_ah": CAP}
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    for s in specs:
        job = scenario_to_job(s, desc, params, ts_s=0.1)
        assert job["pack"]["np"] == 4 and job["pack"]["cell_stage"] == "S3"


def test_c_rates_use_the_stage_capacity(tmp_path):
    _plant_file(tmp_path)
    v = _gen(tmp_path)
    pack_ah = CAP * 4
    assert v["OT-RAMP"].stimulus["request"]["i_a"] == [round(0.3 * pack_ah, 3)]
    assert v["UT-RAMP"].stimulus["request"]["i_a"] == [round(-0.5 * pack_ah, 3)]
    assert v["OCC-VALIDITY-DEMO"].stimulus["request"]["i_a"] == [round(1.0 * pack_ah, 3)]
    assert v["COV-CHARGE"].stimulus["request"]["i_a"] == [round(0.3 * pack_ah, 3)]
    assert v["CUV-DISCHARGE"].stimulus["request"]["i_a"] == [round(-1.0 * pack_ah, 3)]
    _plant_file(tmp_path / "big", capacity=5.5)
    big = _gen(tmp_path / "big")
    assert big["OT-RAMP"].stimulus["request"]["i_a"] == [round(0.3 * 5.5 * 4, 3)]


def test_condition_reached_at_t0_and_other_groups_away(tmp_path):
    _plant_file(tmp_path)
    v = _gen(tmp_path)
    for name in ("COV-CHARGE", "COV-SAFE", "COV-NSNP-SPREAD"):
        s = v[name]
        i_cell = s.stimulus["request"]["i_a"][0] / 4
        socs = [g[0] for g in s.pack["initial_soc"]]
        assert _v_load(socs[0], i_cell) >= 4.20 + 0.010 - 1e-9, name
        assert all(_v_load(x, i_cell) < 4.20 - 0.02 for x in socs[1:]), name
        assert socs[0] + i_cell / CAP * s.stimulus["stop_time_s"] / 3600 < 1.0
    for name in ("CUV-DISCHARGE", "CUV-SAFE"):
        s = v[name]
        i_cell = s.stimulus["request"]["i_a"][0] / 4
        socs = [g[0] for g in s.pack["initial_soc"]]
        assert _v_load(socs[0], i_cell) <= 2.50 - 0.010 + 1e-9, name
        assert all(_v_load(x, i_cell) >= 2.50 + 0.5 - 1e-9 for x in socs[1:]), name
        assert socs[0] + i_cell / CAP * s.stimulus["stop_time_s"] / 3600 > 0.0
    # latched by design: after the cutoff the top group relaxes to its OCV, above the 4.10 V recovery level
    assert v["COV-CHARGE"].expect == "trip_latched" and float(np.interp(v["COV-CHARGE"].pack["initial_soc"][0][0], SOC_BP, OCV)) > 4.11
    assert v["CUV-DISCHARGE"].expect == "trip_latched"


def test_outcome_scenarios_follow_the_envelope(tmp_path):
    _plant_file(tmp_path / "ev", validity=EVIDENCE_ENV)        # no charge validated, discharge up to 0.5C
    ev = _gen(tmp_path / "ev")
    assert ev["COV-SAFE"].stimulus["request"]["i_a"] == [round(0.3 * CAP * 4, 3)]          # nominal 0.3C
    assert "allows no charge current" in ev["COV-SAFE"].notes and "INCONCLUSIVE (PLANT_OUT_OF_VALIDITY)" in ev["COV-SAFE"].notes
    assert ev["CUV-SAFE"].stimulus["request"]["i_a"][0] == pytest.approx(-0.5 * CAP * 4, abs=1e-3)
    assert "outside the S3 envelope (SOC" in ev["CUV-SAFE"].notes                          # CUV needs SOC below 0.10
    _plant_file(tmp_path / "wide", validity=WIDE_ENV)
    wide = _gen(tmp_path / "wide")
    assert wide["COV-SAFE"].stimulus["request"]["i_a"] == [round(0.2 * CAP * 4, 3)]         # largest rate inside
    assert "inside the S3 envelope, so the outcome bound is judged" in wide["COV-SAFE"].notes
    assert "outside" in wide["OCC-VALIDITY-DEMO"].notes and "recorded as run information only" in wide["OCD-STEP"].notes


def test_spread_comes_from_the_measured_file_or_the_fallback(tmp_path):
    _plant_file(tmp_path)
    _spread_file(tmp_path)
    s = _gen(tmp_path)["COV-NSNP-SPREAD"]
    assert "fixture spread study (17 cells), m50t_spread.json" in s.notes and "capacity 0.5 %, R0 2 %" in s.title
    rng = np.random.default_rng(1)
    assert s.pack["deviation"]["capacity_pct"] == np.round(rng.normal(0.0, 0.5, (3, 4)), 2).tolist()
    assert s.pack["deviation"]["r0_pct"] == np.round(rng.normal(0.0, 2.0, (3, 4)), 2).tolist()
    (tmp_path / "m50t_spread.json").unlink()
    s = _gen(tmp_path)["COV-NSNP-SPREAD"]
    assert SPREAD_FALLBACK["source"] in s.notes and "capacity 0.37 %, R0 1.03 %" in s.title
    assert load_spread(tmp_path)["r0_pct_std"] == 1.03


def test_s0_fallback_without_a_plant_file(tmp_path):
    v = _gen(tmp_path, cell_stage="S0")
    assert v["OT-RAMP"].stimulus["request"]["i_a"] == [6.0]                 # 0.3C x 5.0 Ah x 4
    assert v["COV-CHARGE"].generator["plant"]["source"] == "S0 datasheet baseline"
    s0 = load_stage_plant("S0", plant_dir=tmp_path)
    assert s0.capacity_ah == 5.0 and float(s0.v_load(0.5, 0.0)) == pytest.approx(3.35) and s0.validity["current_c_rate"] == [-2.91, 0.679]
    missing = load_stage_plant("S3", plant_dir=tmp_path)
    assert "m50t_s3.json missing" in missing.source and missing.capacity_ah == 5.0


def test_stage_list_and_default(tmp_path):
    assert available_stages(tmp_path) == ["S0"] and default_stage(tmp_path) == "S0"
    _plant_file(tmp_path, "S3")
    _plant_file(tmp_path, "S4")
    _spread_file(tmp_path)
    assert available_stages(tmp_path) == ["S0", "S3", "S4"] and default_stage(tmp_path) == "S3"


def test_live_plant_files_structure():
    """Integration: the live stage files (rewritten by the identification study) have the contract's fields."""
    stages = [s for s in available_stages() if s != "S0"]
    if not stages:
        pytest.skip("no identified stage files in engine/plant")
    for st in stages:
        d = json.loads((ROOT / "engine" / "plant" / f"m50t_{st.lower()}.json").read_text(encoding="utf-8"))
        n = len(d["soc_bp"])
        assert np.all(np.diff(d["soc_bp"]) > 0) and len(d["temp_bp_k"]) == 3
        assert np.asarray(d["ocv_v"]).shape == (n, 3) and np.asarray(d["r0_ohm"]).shape == (n, 3)
        assert d["capacity_ah"] > 0
        for k in ("soc", "current_c_rate", "temperature_c"):
            lo, hi = d["validity"][k]
            assert lo <= hi
        p = load_stage_plant(st)
        assert p.capacity_ah == d["capacity_ah"] and len(p.ocv_v) == n
