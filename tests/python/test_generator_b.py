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
                                  load_spread, load_stage_plant, predict_envelope, shipped_stage)
from bms_core.oracle.plant_validity import evaluate_plant_validity, map_bins, map_is_empty
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
LIVE_PLANT_DIR = ROOT / "engine" / "plant"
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




# ----------------------------------------------------------------------------- v2 validity map fixtures
def _bin(lo, c_lo, c_hi, holdouts=("H1", "H6", "H7")):
    return {"soc_lo": lo, "soc_hi": round(lo + 0.1, 1), "c_rate_lo": c_lo, "c_rate_hi": c_hi, "n_counted": len(holdouts),
            "holdouts": list(holdouts)}


# bins 0.2..0.9 validated for WLTP-like currents; top bin only up to +0.2C charge; nothing below SOC 0.2
MAP_TOP = {"rule": "strict-per-bin v2", "empty": False, "temperature_c": [25, 25],
           "basis": "fixture: failing counted pairs H2 [0.1, 0.2), H11 [0.1, 0.2)",
           "map": [_bin(k / 10, -1.3, 0.48) for k in range(2, 9)] + [_bin(0.9, -1.0, 0.2, ("H5", "H11"))],
           "legacy_union_box": {"soc": [0.1, 1.0], "current_c_rate": [-1.3, 0.48]}}
# bottom bin validated for discharge up to 0.6C (CUV-SAFE can be designed inside)
MAP_BOTTOM = {**MAP_TOP, "map": [_bin(0.0, -0.6, 0.0, ("H11", "H12"))] + MAP_TOP["map"]}
MAP_EMPTY = {"rule": "strict-per-bin v2", "empty": True, "temperature_c": [25, 25], "map": [],
             "basis": "fixture: every bin has a failing counted hold-out"}


def _in_map(validity, soc, c):
    from bms_core.oracle.plant_validity import in_map, map_bins
    return bool(in_map(map_bins(validity), soc, c))


def test_outcome_scenarios_follow_the_validity_map(tmp_path):
    _plant_file(tmp_path / "top", validity=MAP_TOP)
    v = _gen(tmp_path / "top")
    cov = v["COV-SAFE"]
    i_a = cov.stimulus["request"]["i_a"][0]
    c = i_a / (CAP * 4)
    assert i_a == round(0.2 * CAP * 4, 3) and c <= 0.2 + 1e-6               # nominal 0.3C does not fit the top bin
    socs = [g[0] for g in cov.pack["initial_soc"]]
    assert _v_load(socs[0], i_a / 4) >= 4.20 + 0.010 - 1e-9                    # still reaches the condition at t = 0
    for s in socs:                                                             # every group in a validated bin, loaded and at rest
        assert _in_map(MAP_TOP, s, c) and _in_map(MAP_TOP, s, 0.0) and _in_map(MAP_TOP, s + c * 12 / 3600, c)
    assert "reduced from the nominal 0.3C to fit the S3 validity map" in cov.notes
    assert "inside the S3 validity map, so the outcome bound is judged" in cov.notes
    # CUV-SAFE needs a SOC below 0.2: no bin there, so the nominal rate is kept and the notes say INCONCLUSIVE
    cuv = v["CUV-SAFE"]
    assert cuv.stimulus["request"]["i_a"][0] == pytest.approx(-0.5 * CAP * 4, abs=1e-3)
    assert "the nominal rate; no rate up to 0.5C" in cuv.notes and "will be INCONCLUSIVE (PLANT_OUT_OF_VALIDITY)" in cuv.notes
    assert "outside the S3 validity map" in cuv.notes and "is in no validated bin" in cuv.notes
    # the self-contradiction of 0.2.0 ("the largest rate inside the envelope" next to "outside the envelope") is gone
    for s in v.values():
        assert not ("inside the" in s.notes.split("Predicted")[0] and "outside the" in s.notes), s.id
    # trip scenarios: map status is run information only
    assert "recorded as run information only" in v["OCD-STEP"].notes
    assert "outside the S3 validity map" in v["OCC-VALIDITY-DEMO"].notes


def test_cuv_safe_inside_a_bottom_bin_and_raised_demo_rate(tmp_path):
    _plant_file(tmp_path, validity=MAP_BOTTOM)
    v = _gen(tmp_path)
    cuv = v["CUV-SAFE"]
    c = cuv.stimulus["request"]["i_a"][0] / (CAP * 4)
    assert c == pytest.approx(-0.5, abs=1e-3)
    for s in (g[0] for g in cuv.pack["initial_soc"]):
        assert _in_map(MAP_BOTTOM, s, c) and _in_map(MAP_BOTTOM, s, 0.0)
    assert "(the nominal rate; rate and initial SOCs chosen" in cuv.notes and "inside the S3 validity map" in cuv.notes
    # a map validating more charge than the demo's 1C pushes the demo rate above it
    wide = {**MAP_TOP, "map": [_bin(k / 10, -2.0, 1.1) for k in range(0, 10)]}
    _plant_file(tmp_path / "w", validity=wide)
    demo = _gen(tmp_path / "w")["OCC-VALIDITY-DEMO"]
    assert demo.stimulus["request"]["i_a"] == [round(1.3 * CAP * 4, 3)] and "outside the S3 validity map" in demo.notes


def test_empty_map_and_s0_are_unvalidated_for_the_design(tmp_path):
    _plant_file(tmp_path, validity=MAP_EMPTY)
    v = _gen(tmp_path)
    assert v["COV-SAFE"].stimulus["request"]["i_a"] == [round(0.3 * CAP * 4, 3)]
    assert "validity map is empty" in v["COV-SAFE"].notes and "INCONCLUSIVE (PLANT_UNVALIDATED)" in v["COV-SAFE"].notes
    s0 = _gen(tmp_path / "none", cell_stage="S0")
    for name in ("COV-SAFE", "CUV-SAFE"):
        n = s0[name].notes
        assert "stage S0 declares no validity envelope; the datasheet operating window is used for the scenario design only" in n
        assert "INCONCLUSIVE (PLANT_UNVALIDATED)" in n and "inside" not in n
    assert "unvalidated (stage S0 declares no validity envelope" in s0["OT-RAMP"].notes


def test_spread_comes_from_the_measured_file_or_the_fallback(tmp_path):
    _plant_file(tmp_path)
    _spread_file(tmp_path)
    s = _gen(tmp_path)["COV-NSNP-SPREAD"]
    assert "fixture spread study (17 cells), m50t_spread.json" in s.notes
    assert "capacity 0.5 %, R0 2 %, RC 5 %, tau 4 % sigma" in s.title
    rng = np.random.default_rng(1)
    dev = s.pack["deviation"]
    for key, sigma in (("capacity_pct", 0.5), ("r0_pct", 2.0), ("rc_pct", 5.0), ("tau_pct", 4.0)):   # drawn in this order
        assert dev[key] == np.round(rng.normal(0.0, sigma, (3, 4)), 2).tolist(), key
    assert dev["ocv_pct"] == 0 and "every RC pair of the stage (n_rc = 1)" in s.notes
    assert v_zero(_gen(tmp_path)["COV-CHARGE"].pack["deviation"])
    (tmp_path / "m50t_spread.json").unlink()
    s = _gen(tmp_path)["COV-NSNP-SPREAD"]
    assert SPREAD_FALLBACK["source"] in s.notes and "capacity 0.39 %, R0 1.58 %, RC 2.86 %, tau 2.75 %" in s.title
    assert load_spread(tmp_path)["tau_pct_std"] == 2.75
    # a spread file without RC / tau fields: those deviations are 0 and the source says so
    (tmp_path / "m50t_spread.json").write_text(json.dumps({"capacity_pct_std": 0.4, "r0_pct_std": 1.0, "source": "old"}), encoding="utf-8")
    sp = load_spread(tmp_path)
    assert sp["rc_pct_std"] == 0.0 and sp["tau_pct_std"] == 0.0 and "no RC / tau spread" in sp["source"]


def v_zero(dev: dict) -> bool:
    return dev == {"capacity_pct": 0, "r0_pct": 0, "ocv_pct": 0, "rc_pct": 0, "tau_pct": 0}


def test_job_carries_the_rc_and_tau_deviation_fields(tmp_path):
    _plant_file(tmp_path)
    _spread_file(tmp_path)
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    v = _gen(tmp_path)
    job = scenario_to_job(v["COV-NSNP-SPREAD"], desc, params, ts_s=0.1)
    assert np.asarray(job["pack"]["deviation"]["rc_pct"]).shape == (3, 4) and np.asarray(job["pack"]["deviation"]["tau_pct"]).shape == (3, 4)
    job = scenario_to_job(v["OCC-STEP"], desc, params, ts_s=0.1)
    assert job["pack"]["deviation"]["rc_pct"] == 0 and job["pack"]["deviation"]["tau_pct"] == 0


def test_s0_fallback_without_a_plant_file(tmp_path):
    v = _gen(tmp_path, cell_stage="S0")
    assert v["OT-RAMP"].stimulus["request"]["i_a"] == [6.0]                 # 0.3C x 5.0 Ah x 4
    assert v["COV-CHARGE"].generator["plant"]["source"] == "S0 datasheet baseline"
    s0 = load_stage_plant("S0", plant_dir=tmp_path)
    assert s0.capacity_ah == 5.0 and float(s0.v_load(0.5, 0.0)) == pytest.approx(3.35)
    assert s0.validity == {} and s0.operating_window["current_c_rate"] == [-2.91, 0.679]     # design window, not an envelope
    missing = load_stage_plant("S3", plant_dir=tmp_path)
    assert "m50t_s3.json missing" in missing.source and missing.capacity_ah == 5.0 and missing.validity == {}


def test_stage_list_and_default(tmp_path):
    assert available_stages(tmp_path) == ["S0"] and default_stage(tmp_path) == "S0"
    _plant_file(tmp_path, "S3")
    _plant_file(tmp_path, "S4")
    _spread_file(tmp_path)
    assert available_stages(tmp_path) == ["S0", "S3", "S4"] and default_stage(tmp_path) == "S3"     # fallback S3
    ship = {"stage": "S4", "coverage_by_stage": {"S3": 0.31, "S4": 0.42}, "rule": "largest coverage", "created_utc": "x"}
    (tmp_path / "shipped_stage.json").write_text(json.dumps(ship), encoding="utf-8")
    assert default_stage(tmp_path) == "S4" and shipped_stage(tmp_path)["coverage_by_stage"]["S4"] == 0.42
    v = _gen(tmp_path)                                                               # cell_stage None = shipped stage
    assert {s.pack["cell_stage"] for s in v.values()} == {"S4"} and v["COV-SAFE"].generator["plant"]["source"] == "m50t_s4.json"
    assert {s.pack["cell_stage"] for s in _gen(tmp_path, cell_stage="s3").values()} == {"S3"}
    (tmp_path / "shipped_stage.json").write_text(json.dumps({**ship, "stage": "S7"}), encoding="utf-8")
    assert default_stage(tmp_path) == "S3"                                           # shipped stage without a plant file


def test_live_plant_files_structure():
    """Integration: the live stage files (rewritten by the identification study) have the contract's fields
    (v1 box or v2 map validity)."""
    from bms_core.oracle.plant_validity import map_bins, validity_kind

    stages = [s for s in available_stages() if s != "S0"]
    if not stages:
        pytest.skip("no identified stage files in engine/plant")
    for st in stages:
        d = json.loads((ROOT / "engine" / "plant" / f"m50t_{st.lower()}.json").read_text(encoding="utf-8"))
        n = len(d["soc_bp"])
        assert np.all(np.diff(d["soc_bp"]) > 0) and len(d["temp_bp_k"]) == 3
        assert np.asarray(d["ocv_v"]).shape == (n, 3) and np.asarray(d["r0_ohm"]).shape == (n, 3)
        assert d["capacity_ah"] > 0
        v = d["validity"]
        if validity_kind(v) == "map":
            for b in map_bins(v):
                assert 0 <= b["soc_lo"] < b["soc_hi"] <= 1 and b["c_rate_lo"] <= b["c_rate_hi"]
            assert isinstance(v.get("empty"), bool) and v.get("rule")
        else:
            for k in ("soc", "current_c_rate", "temperature_c"):
                lo, hi = v[k]
                assert lo <= hi
        p = load_stage_plant(st)
        assert p.capacity_ah == d["capacity_ah"] and len(p.ocv_v) == n


def test_readers_do_not_need_wall_clock_fields(tmp_path):
    """engine/plant files are written without wall-clock fields (byte-reproducible): no created_utc in shipped_stage.json,
    m50t_spread.json or identified_from. Every generator reader works without them (the report's: test_report.py)."""
    p = _plant_file(tmp_path, "S5", validity=MAP_TOP)
    d = json.loads(p.read_text(encoding="utf-8"))
    d["identified_from"] = {"generator": "bms_engine.ident.run_m50t_study", "study_folder": "runs/ident_m50t_cellD"}
    p.write_text(json.dumps(d), encoding="utf-8")
    (tmp_path / "m50t_spread.json").write_text(json.dumps({"n_cells": 25, "capacity_pct_std": 0.39, "r0_pct_std": 1.58, "rc_pct_std": 2.86,
                                                           "tau_pct_std": 2.75, "source": "fixture spread",
                                                           "identified_from": {"generator": "bms_engine.ident.run_m50t_spread"}}),
                                               encoding="utf-8")
    (tmp_path / "shipped_stage.json").write_text(json.dumps({"stage": "S5", "coverage_by_stage": {"S5": 1.366}, "rule": "rule 3",
                                                             "validity_empty": False}), encoding="utf-8")
    assert shipped_stage(tmp_path)["stage"] == "S5" and default_stage(tmp_path) == "S5"
    assert load_spread(tmp_path)["source"] == "fixture spread (25 cells), m50t_spread.json"
    assert load_stage_plant("S5", plant_dir=tmp_path).capacity_ah == CAP
    assert {s.pack["cell_stage"] for s in generate_closed_loop(_reqs(), ns=3, np_cells=4, plant_dir=tmp_path)} == {"S5"}
    # the committed files, whatever wall-clock fields they still carry or no longer carry
    if (LIVE_PLANT_DIR / "shipped_stage.json").exists():
        ship = shipped_stage()
        assert ship and default_stage() == str(ship["stage"]).upper() and load_spread()["capacity_pct_std"] > 0


# ----------------------------------------------------------------------------- positive control of the plant validity gate
def _first_trip(reqs: list, channel: str) -> dict:
    return next(r for r in reqs if r.get("kind") == "trip" and r["channel"] == channel)


def _bound_ids(reqs: list, signal: str) -> list:
    return [r["id"] for r in reqs if r.get("kind") == "outcome" and (r.get("bound") or {}).get("signal") == signal]


def _cycle_current(t: np.ndarray, i_a: float, trip_s: float = 2.1, rest_s: float = 1.1) -> np.ndarray:
    """Pack current of trip / cutoff / recovery / re-trip cycles: the request until the trip (N = 20 ticks) plus the actuator
    tick, 0 A until the recovery (M = 10 ticks) plus the actuator tick, then the request again (as SCN-CL-OCD-STEP-01 runs)."""
    return np.where(np.mod(t, trip_s + rest_s) < trip_s, i_a, 0.0)


def test_positive_control_inside_the_committed_s5_map():
    """With the committed S5 plant file the positive control of the plant validity gate is generated: it verifies the OCD
    trip and the min-group-voltage bound (ids found by kind and signal), is designed as SCN-CL-OCD-STEP-01 (expect, stop
    time), requests a current beyond the OCD threshold by more than the Tier-B tolerance at a per-cell C-rate inside the
    validated bin, and the whole run is inside the map: predicted by predict_envelope, and judged inside by the gate itself
    (evaluate_plant_validity) on every sample of synthetic plant logs of the run."""
    if not (LIVE_PLANT_DIR / "m50t_s5.json").exists():
        pytest.skip("no engine/plant/m50t_s5.json")
    plant = load_stage_plant("S5")
    if map_is_empty(plant.validity):
        pytest.skip("the committed S5 validity map validates no bin")
    reqs = _reqs()
    log: list = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(reqs, ns=3, np_cells=4, cell_stage="S5", log=log)}
    ocd = _first_trip(reqs, "OCD")
    ctrl, step = v["OCD-VALIDITY-INSIDE"], v["OCD-STEP"]
    assert GEN_VERSION == "0.3.3" and ctrl.generator["generator_version"] == GEN_VERSION and len(v) == 11
    assert ctrl.id == "SCN-CL-OCD-VALIDITY-INSIDE-01" and ctrl.tier == "B" and ctrl.pack["cell_stage"] == "S5"
    assert ctrl.verifies == [ocd["id"]] + _bound_ids(reqs, "min_group_voltage_v") == ["REQ-OCD-TRIP-01", "REQ-CUV-SAFE-01"]
    assert ctrl.expect == step.expect == "trip" and ctrl.stimulus["stop_time_s"] == step.stimulus["stop_time_s"]
    assert "OCC-VALIDITY-INSIDE" not in v
    # the current: beyond the threshold by more than the Tier-B tolerance, at a per-cell C-rate inside the validated bin
    thr, tol = ocd["condition"]["threshold"]["value"], ocd["tolerance"]["threshold_abs_tierB"]
    i_a, i_step = ctrl.stimulus["request"]["i_a"][0], step.stimulus["request"]["i_a"][0]
    pack_ah = plant.capacity_ah * 4
    c, soc0, stop = i_a / pack_ah, ctrl.pack["initial_soc"], ctrl.stimulus["stop_time_s"]
    (b,) = [b for b in map_bins(plant.validity) if b["soc_lo"] <= soc0 <= b["soc_hi"]]
    assert i_a < thr - tol and b["c_rate_lo"] < c < 0.0 <= b["c_rate_hi"]
    assert i_step / pack_ah < b["c_rate_lo"]                       # OCD-STEP's 1.15 x the threshold is outside the bin
    # every group starts in the bin (one initial SOC for all cells) with margin for the SOC change of the request over the run
    drift = c * stop / 3600.0
    assert np.ndim(soc0) == 0 and b["soc_lo"] + 0.01 <= soc0 + drift < soc0 <= b["soc_hi"] - 0.01
    assert predict_envelope(plant, socs=[soc0], c_rate=c, stop_s=stop, temperature_c=25.0) == ("inside", [])
    # the gate itself, on every sample: the request for the whole run (worst-case SOC change) and trip / cutoff / recovery cycles
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    job = scenario_to_job(ctrl, desc, params, ts_s=0.1)
    t = np.round(np.arange(0.0, stop + 1e-9, 0.01), 10)
    for i_pack in (np.full(len(t), i_a), _cycle_current(t, i_a)):
        env = evaluate_plant_validity(plant.validity, plant.capacity_ah, job, {"t": t, "i_pack_a": i_pack}, stage="S5")
        assert env["status"] == "inside" and not env["issues"] and "first_violation" not in env, env["issues"]
    # ... while the OCD-STEP current from the same SOC leaves the map at the first sample
    env = evaluate_plant_validity(plant.validity, plant.capacity_ah, job, {"t": t, "i_pack_a": np.full(len(t), i_step)}, stage="S5")
    assert env["status"] == "outside" and env["first_violation"]["t_s"] == 0.0
    # what the notes, the validity demo and the generator log say
    assert ("This is a positive control of the plant validity gate: it shows an outcome claim being judged when the run stays "
            "inside the validated map") in ctrl.notes
    assert f"At SOC {b['soc_lo']:.1f}..{b['soc_hi']:.1f} the CUV bound is far away" in ctrl.notes
    assert "so a PASS here is not evidence about the bound near the voltage limits" in ctrl.notes
    assert "Predicted plant envelope status: inside the S5 validity map, so the outcome bound is judged." in ctrl.notes
    assert "The gate's inside path is shown by the positive control SCN-CL-OCD-VALIDITY-INSIDE-01." in v["OCC-VALIDITY-DEMO"].notes
    assert len(log) == 1 and log[0].startswith("positive control of the plant validity gate: SCN-CL-OCD-VALIDITY-INSIDE-01 (")


def test_no_positive_control_without_a_validated_bin(tmp_path):
    """No validated bin, no positive control (and nothing else changes): an empty v2 map (the committed S3 file and a
    fixture), a v1 box and S0. The generator log and the validity demo's notes say why."""
    cases = [("fixture empty map", tmp_path / "empty", MAP_EMPTY, "S3", "the S3 validity map is empty"),
             ("v1 box", tmp_path / "box", WIDE_ENV, "S3", "the S3 validity is a v1 box, not a v2 map"),
             ("S0", tmp_path / "s0", None, "S0", "stage S0 declares no validity envelope")]
    if (LIVE_PLANT_DIR / "m50t_s3.json").exists() and map_is_empty(load_stage_plant("S3").validity):
        cases.append(("committed S3", None, None, "S3", "the S3 validity map is empty"))
    for name, folder, validity, stage, why in cases:
        if folder is not None:
            folder.mkdir(parents=True, exist_ok=True)
            if validity is not None:
                _plant_file(folder, validity=validity)
        log: list = []
        v = {s.generator["variant"]: s for s in generate_closed_loop(_reqs(), ns=3, np_cells=4, cell_stage=stage, plant_dir=folder,
                                                                     log=log)}
        assert not [k for k in v if k.endswith("VALIDITY-INSIDE")] and len(v) == 10, name
        assert len(log) == 1 and log[0].startswith(f"no positive control of the plant validity gate: {why}"), (name, log)
        assert "No positive control of the gate's inside path was generated (" in v["OCC-VALIDITY-DEMO"].notes, name


def test_positive_control_falls_back_to_occ_and_says_why_nothing_fits(tmp_path):
    reqs = _reqs()
    occ = _first_trip(reqs, "OCC")
    # discharge validated only to -1.0C (the OCD trip needs about -1.36C), charge to +0.8C: the OCC trip with the COV bound
    folder = tmp_path / "occ"
    _plant_file(folder, validity={**MAP_TOP, "map": [_bin(k / 10, -1.0, 0.8) for k in range(2, 9)]})
    log: list = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(reqs, ns=3, np_cells=4, plant_dir=folder, log=log)}
    ctrl = v["OCC-VALIDITY-INSIDE"]
    assert "OCD-VALIDITY-INSIDE" not in v and ctrl.id == "SCN-CL-OCC-VALIDITY-INSIDE-01"
    assert ctrl.verifies == [occ["id"]] + _bound_ids(reqs, "max_group_voltage_v") == ["REQ-OCC-TRIP-01", "REQ-COV-SAFE-01"]
    assert ctrl.expect == v["OCC-STEP"].expect and ctrl.stimulus["stop_time_s"] == v["OCC-STEP"].stimulus["stop_time_s"]
    assert ctrl.stimulus["request"]["i_a"] == v["OCC-STEP"].stimulus["request"]["i_a"] == [12.831]    # 1.05 x the threshold fits
    assert ctrl.pack["initial_soc"] == 0.45                                       # bin [0.4, 0.5): nearest SOC 0.5, ties to the lower
    plant = load_stage_plant("S3", plant_dir=folder)
    assert predict_envelope(plant, socs=[0.45], c_rate=12.831 / (CAP * 4), stop_s=10.0, temperature_c=25.0) == ("inside", [])
    assert "At SOC 0.4..0.5 the COV bound is far away" in ctrl.notes and "1.05 x the threshold" in ctrl.notes
    assert len(log) == 1 and "SCN-CL-OCC-VALIDITY-INSIDE-01" in log[0]
    assert ("not used: REQ-OCD-TRIP-01 (discharge threshold -26.19 A = -1.347 C per cell): 7 validated bin(s) allow too little "
            "discharge") in log[0]
    # 1.05 x the threshold beyond the bin's limit: the middle of the window between threshold + 2 x tolerance and the limit
    folder = tmp_path / "window"
    _plant_file(folder, validity={**MAP_TOP, "map": [_bin(k / 10, -1.40, 0.48) for k in range(2, 9)]})
    ctrl = _gen(folder)["OCD-VALIDITY-INSIDE"]
    i_a = ctrl.stimulus["request"]["i_a"][0]
    assert i_a == round(-0.5 * (26.19 + 2 * 0.05 + (1.40 - 0.005) * CAP * 4), 3) and -1.40 < i_a / (CAP * 4) and i_a < -26.19 - 0.05
    assert "the middle of the window between the threshold plus twice the tolerance and the bin's limit" in ctrl.notes
    # no voltage trip may interfere: at SOC 0.0..0.1 the loaded voltage under the OCD request comes within 0.5 V of the CUV
    # threshold, so that bin is not used for OCD (the OCC control is placed there instead)
    folder = tmp_path / "low"
    _plant_file(folder, validity={**MAP_TOP, "map": [_bin(0.0, -2.0, 1.0)]})
    log = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(reqs, ns=3, np_cells=4, plant_dir=folder, log=log)}
    assert "OCD-VALIDITY-INSIDE" not in v and v["OCC-VALIDITY-INSIDE"].pack["initial_soc"] == 0.05
    assert "bin [0.0, 0.1): voltage down to" in log[0] and "(CUV threshold + 0.5 V)" in log[0]
    # nothing fits (the trip currents need more than every validated bin allows): no control, and the log says why
    folder = tmp_path / "top"
    _plant_file(folder, validity=MAP_TOP)
    log = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(reqs, ns=3, np_cells=4, plant_dir=folder, log=log)}
    assert not [k for k in v if k.endswith("VALIDITY-INSIDE")] and len(v) == 10
    assert log[0].startswith("no positive control of the plant validity gate: no OCD or OCC trip fits in a validated bin of the S3 "
                             "validity map (REQ-OCD-TRIP-01 (discharge threshold -26.19 A = -1.347 C per cell): 8 validated bin(s) "
                             "allow too little discharge (at most -1.300 C per cell")
    assert "REQ-OCC-TRIP-01 (charge threshold 12.22 A = +0.629 C per cell): 8 validated bin(s) allow too little charge" in log[0]
    assert ("No positive control of the gate's inside path was generated (no OCD or OCC trip current fits in a validated bin of "
            "the S3 validity map; the generator log lists why).") in v["OCC-VALIDITY-DEMO"].notes


# ----------------------------------------------------------------------------- stages with the one-state hysteresis (S6)
MMAX = [0.15, 0.12, 0.09, 0.06, 0.03, 0.025, 0.02, 0.015, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.015, 0.015, 0.012, 0.01,
        0.01, 0.02, 0.04]
OCV_S6 = [2.85] + OCV[1:]       # S6-like: OCV(0) 2.85 V, so at 2C no SOC reaches the CUV condition without the hysteresis branch
# With MMAX (Mmax(0) 0.15 V, as the identified S6) the discharge branch reaches the CUV condition only at 2C, beyond the OCD
# trip (1.34C per cell); with MMAX_DEEP it does at 1C, below it
MMAX_DEEP = [0.30, 0.20] + MMAX[2:]
CHARGE_VARIANTS = {"COV-CHARGE", "COV-NSNP-SPREAD", "COV-SAFE", "OCC-STEP", "OCC-VALIDITY-DEMO", "OT-RAMP"}
DISCHARGE_VARIANTS = {"CUV-DISCHARGE", "CUV-SAFE", "OCD-STEP", "UT-RAMP"}


def _hyst_plant_file(folder: Path, stage="S6", validity=EVIDENCE_ENV, initial_state=1, mmax=MMAX) -> Path:
    p = _plant_file(folder, stage=stage, validity=validity)
    d = json.loads(p.read_text(encoding="utf-8"))
    d["ocv_v"] = [[v] * 3 for v in OCV_S6]
    d["hysteresis"] = {"model": "oneStateModel", "max_v": mmax, "instantaneous_v": 0, "rate": 44.5, "initial_state": initial_state}
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def _v_branch(soc, i_cell, h, mmax=MMAX):
    return float(np.interp(soc, SOC_BP, OCV_S6) + h * np.interp(soc, SOC_BP, mmax) + np.interp(soc, SOC_BP, R0) * i_cell)


def test_hysteresis_stage_designs_use_the_branch_of_their_current(tmp_path):
    """Reviewer finding and known item K1 (2026-11-03): generate-b --cell-stage S6 stopped with a ValueError in the CUV
    design because the design ignored the hysteresis (rested voltage OCV + h x Mmax(SOC), plant default h0 = +1). Every
    design on a stage with the one-state hysteresis now uses the branch of its current direction and writes that state
    into the job, so the run starts where the design assumed; stages without hysteresis get no such field. (MMAX_DEEP:
    the CUV condition is reachable below the OCD trip here; the S6-like MMAX case is
    test_a_voltage_trip_that_needs_a_current_beyond_the_current_trip_is_left_out.)"""
    _hyst_plant_file(tmp_path, mmax=MMAX_DEEP)
    plant = load_stage_plant("S6", plant_dir=tmp_path)
    assert plant.has_hysteresis and plant.hyst_initial_state == 1 and plant.branch(-1) == -1.0 and plant.branch(+1) == 1.0
    assert plant.v_load(0.2, -5.0, -1) == pytest.approx(_v_branch(0.2, -5.0, -1, MMAX_DEEP))
    v = _gen(tmp_path, cell_stage="S6")
    assert set(v) == CHARGE_VARIANTS | DISCHARGE_VARIANTS
    for name, s in v.items():
        h = s.pack.get("initial_hysteresis_state")
        assert h == (1 if name in CHARGE_VARIANTS else -1), name
        assert np.sign(s.stimulus["request"]["i_a"][0]) == h, name                    # the branch of the request current
        word = "charge" if h > 0 else "discharge"
        assert (f"Hysteresis (oneStateModel): every cell starts on the {word} branch, pack.initial_hysteresis_state {h:+d}"
                in s.notes), name
        assert s.generator["generator_version"] == GEN_VERSION
    # the voltage conditions are reached at t = 0 on the branch the job starts on, and only there
    for name, thr, sign in (("CUV-DISCHARGE", 2.50, -1), ("COV-CHARGE", 4.20, +1)):
        s = v[name]
        soc0, i_cell = s.pack["initial_soc"][0][0], s.stimulus["request"]["i_a"][0] / 4
        on_branch = _v_branch(soc0, i_cell, sign, MMAX_DEEP)
        assert (on_branch <= thr - 0.010 + 1e-9) if sign < 0 else (on_branch >= thr + 0.010 - 1e-9), name
        assert f"{'OCV - Mmax - R0*|I|' if sign < 0 else 'OCV + Mmax + R0*I'} = {on_branch:.4f} V at t = 0" in s.notes, name
    soc0, i_cell = v["CUV-DISCHARGE"].pack["initial_soc"][0][0], v["CUV-DISCHARGE"].stimulus["request"]["i_a"][0] / 4
    assert _v_branch(soc0, i_cell, +1, MMAX_DEEP) > 2.50         # the plant file's default state (+1) would not reach CUV
    assert -26.19 < 4 * i_cell                                   # and the design stays below the OCD trip
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    assert scenario_to_job(v["CUV-DISCHARGE"], desc, params, ts_s=0.1)["pack"]["initial_hysteresis_state"] == -1
    # the same fixture without the hysteresis model: no field anywhere, notes and labels as before
    _plant_file(tmp_path / "plain", stage="S6")
    for name, s in _gen(tmp_path / "plain", cell_stage="S6").items():
        assert "initial_hysteresis_state" not in s.pack and "Hysteresis (" not in s.notes and "Mmax" not in s.notes, name


def test_hysteresis_ignored_reproduces_the_old_failure(tmp_path, monkeypatch):
    """The fixture exercises the defect: designed without the hysteresis branch and without a current limit (the
    generator before 0.3.2), the CUV design finds no SOC at <= 2C, as generate-b --cell-stage S6 did."""
    import bms_core.generator_b as gb
    _hyst_plant_file(tmp_path)
    plant = load_stage_plant("S6", plant_dir=tmp_path)
    cuv = next(r for r in _reqs() if r.get("kind") == "trip" and r["channel"] == "CUV")
    monkeypatch.setattr(gb.StagePlant, "branch", lambda self, direction: 0.0)
    with pytest.raises(ValueError, match="stage S6: no SOC reaches the CUV threshold 2.5 V - 0.01 V at <= 2C on the discharge "):
        gb._cuv_design(plant, cuv, 1.0, 10.0)


def test_a_voltage_trip_that_needs_a_current_beyond_the_current_trip_is_left_out(tmp_path):
    """Found by running the S6 designs of generator 0.3.2 in the closed loop (2026-11-06): on S6 the CUV condition is
    reached at t = 0 only at 2C (-38.88 A on 3S4P), beyond the OCD trip (-26.19 A), so the OCD trip cut the current after
    20 ticks, the CUV condition never held for its 50 ticks, and the reference trace of REQ-CUV-TRIP-01 alone reported the
    correct DUT as FAIL (TRACE_MISMATCH). Voltage-trip designs now stay below the current trip of their direction (less twice
    its Tier B tolerance); a channel that cannot be designed so is left out and the generator log says why."""
    import bms_core.generator_b as gb
    _hyst_plant_file(tmp_path)                                    # S6-like: Mmax(0) 0.15 V
    plant = load_stage_plant("S6", plant_dir=tmp_path)
    trips = {r["channel"]: r for r in _reqs() if r.get("kind") == "trip"}
    lim_c, lim_txt = gb.current_trip_limit(trips, -1, CAP * 4)
    assert lim_c == pytest.approx(26.09 / (CAP * 4)) and "the OCD trip REQ-OCD-TRIP-01 (-26.19 A; at most 26.09 A" in lim_txt
    assert gb.current_trip_limit(trips, +1, CAP * 4)[0] == pytest.approx(12.12 / (CAP * 4))
    assert gb.current_trip_limit({}, -1, CAP * 4) == (None, "")
    unlimited = gb._cuv_design(plant, trips["CUV"], 1.0, 10.0)   # the design without the limit (1.6C here, 2C on the real S6)
    assert unlimited["c_rate"] > lim_c and -unlimited["c_rate"] * CAP * 4 < -26.19             # beyond the OCD trip
    with pytest.raises(ValueError, match=r"at <= 1\.342C, the highest rate below the OCD trip REQ-OCD-TRIP-01"):
        gb._cuv_design(plant, trips["CUV"], 1.0, 10.0, max_c=lim_c, limit=lim_txt)
    log: list = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(_reqs(), ns=3, np_cells=4, cell_stage="S6", plant_dir=tmp_path, log=log)}
    assert set(v) == (CHARGE_VARIANTS | DISCHARGE_VARIANTS) - {"CUV-DISCHARGE", "CUV-SAFE"}
    assert [m for m in log if m.startswith("no CUV scenarios (REQ-CUV-TRIP-01, REQ-CUV-SAFE-01 not covered by the closed "
                                           "loop on S6): stage S6: no SOC reaches the CUV threshold 2.5 V - 0.01 V at <= 1.342C")]
    for name, s in v.items():                                     # no COV / CUV design beyond the current trip of its direction
        if name.split("-")[0] in ("COV", "CUV"):
            assert -26.19 + 0.1 - 1e-9 <= s.stimulus["request"]["i_a"][0] <= 12.22 - 0.1 + 1e-9, name


def test_positive_control_on_a_hysteresis_stage_starts_on_the_discharge_branch(tmp_path):
    _hyst_plant_file(tmp_path, validity={**MAP_TOP, "map": [_bin(k / 10, -1.5, 0.5) for k in range(2, 9)]})
    log: list = []
    v = {s.generator["variant"]: s for s in generate_closed_loop(_reqs(), ns=3, np_cells=4, cell_stage="S6", plant_dir=tmp_path, log=log)}
    ctrl = v["OCD-VALIDITY-INSIDE"]
    assert ctrl.pack["initial_hysteresis_state"] == -1 and ctrl.stimulus["request"]["i_a"][0] < 0
    assert "OCV - Mmax - R0*|I| =" in ctrl.notes and "positive control of the plant validity gate: SCN-CL-OCD-VALIDITY-INSIDE-01" in log[0]


@pytest.mark.parametrize("stage", ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"])
def test_generate_b_works_on_every_live_stage(tmp_path, stage, capsys):
    """Every stage the app offers (S0 and every engine/plant/m50t_s<k>.json) generates through the CLI (exit 0); only a
    stage with a hysteresis model writes pack.initial_hysteresis_state; no COV / CUV scenario draws a current beyond the
    current trip of its direction, and a channel left out for that reason is named in the printed generator log (on the
    S6 file of 2026-11-03 the CUV channel: its condition needs 2C, the OCD trip is at 1.34C; on the S7 file of
    2026-11-30 the CUV channel too: its table rests at 2.69 V at SOC 0, and no SOC that leaves room for the charge of
    the run is 10 mV below 2.5 V at t = 0, not even at the 2C the design stops at)."""
    from bms_core.cli import main
    from bms_core.scenarios import ScenarioSpec
    assert stage in available_stages()
    rc = main(["generate-b", "--reqset", str(M50T), "--cell-stage", stage, "--out", str(tmp_path / stage)])
    assert rc == 0
    printed = capsys.readouterr().out
    specs = [ScenarioSpec.load(p) for p in sorted((tmp_path / stage).glob("*.yaml"))]
    assert len(specs) >= 9 and all(s.pack["cell_stage"] == stage for s in specs)
    hyst = load_stage_plant(stage).has_hysteresis
    assert hyst == (stage == "S6")
    variants = {s.generator["variant"] for s in specs}
    for s in specs:
        h = s.pack.get("initial_hysteresis_state")
        assert (h == (1 if s.stimulus["request"]["i_a"][0] > 0 else -1)) if hyst else h is None, (stage, s.id)
        if s.generator["variant"].split("-")[0] in ("COV", "CUV"):
            assert -26.19 + 0.1 - 1e-9 <= s.stimulus["request"]["i_a"][0] <= 12.22 - 0.1 + 1e-9, (stage, s.id)
    for ch in ("COV", "CUV"):
        if not any(v.startswith(ch + "-") for v in variants):
            assert f"generator: no {ch} scenarios (" in printed, (stage, ch)
    assert {"OCC-STEP", "OCD-STEP", "OT-RAMP", "UT-RAMP", "COV-CHARGE"} <= variants


def test_generate_b_without_a_design_stops_with_a_message_not_a_traceback(tmp_path, monkeypatch, capsys):
    import bms_core.generator_b as gb
    from bms_core.cli import main

    def no_design(*a, **kw):
        raise ValueError("stage S9: no SOC reaches the CUV threshold 2.5 V - 0.01 V at <= 2C")
    monkeypatch.setattr(gb, "generate_closed_loop", no_design)
    rc = main(["generate-b", "--reqset", str(M50T), "--cell-stage", "S5", "--out", str(tmp_path / "out")])
    err = capsys.readouterr().err
    assert rc == 2 and err.startswith("ERROR: cell stage S5: no closed-loop scenarios generated, nothing written: stage S9:")
    assert not (tmp_path / "out").exists()
