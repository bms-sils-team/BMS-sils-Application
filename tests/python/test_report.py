"""Report builder: renders from evidence files only, degrades gracefully when inputs are missing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bms_core.report import build_report

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"


def _suite_json(tmp_path: Path) -> Path:
    d = {
        "created_utc": "2026-10-27T00:00:00+00:00", "dut_dll": "x/bms_protection.dll", "dut_dll_sha256": "ab" * 32,
        "dut_entry": "caller", "reqset_id": "REQSET-POC-ILLUSTRATIVE", "reqset_sha256": "cd" * 32,
        "counts": {"PASS": 2, "FAIL": 1, "INCONCLUSIVE": 0},
        "by_family": {"THR": {"PASS": 2, "FAIL": 1}},
        "traceability": {"REQ-COV-TRIP-01-ILL": {"PASS": 2, "FAIL": 1, "INCONCLUSIVE": 0, "scenarios": ["SCN-A", "SCN-B", "SCN-C"]}},
        "results": [
            {"scenario_id": "SCN-A", "family": "THR", "variant": "AT", "verifies": ["REQ-COV-TRIP-01-ILL"], "expect": "trip", "verdict": "PASS",
             "ticks": 70, "reason_codes": [], "checks": [{"check_id": "CHK-TRIP-LATENCY", "verdict": "PASS", "expected": {"trip_tick": [59, 59]}, "measured": {"trip_tick": 59}}], "scenario_sha256": "0" * 64},
            {"scenario_id": "SCN-B", "family": "THR", "variant": "FAR", "verifies": ["REQ-COV-TRIP-01-ILL"], "expect": "trip", "verdict": "PASS",
             "ticks": 70, "reason_codes": [], "checks": [], "scenario_sha256": "0" * 64},
            {"scenario_id": "SCN-C", "family": "THR", "variant": "JUSTABOVE", "verifies": ["REQ-COV-TRIP-01-ILL"], "expect": "trip", "verdict": "FAIL",
             "ticks": 70, "reason_codes": ["MISSED_TRIP"], "checks": [], "scenario_sha256": "0" * 64},
        ],
    }
    p = tmp_path / "suite_result.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def test_report_without_inputs_renders(tmp_path):
    out = build_report(out=tmp_path / "empty.html")
    html = out.read_text(encoding="utf-8")
    assert "<title>BMS SILS verification report</title>" in html
    assert "7. Standards evidence map" in html and "No conformity" in html
    assert "{{" not in html and "{%" not in html


def test_report_with_reqset_suite_and_kill_matrix(tmp_path):
    suite = _suite_json(tmp_path)
    kill = tmp_path / "kill.json"
    kill.write_text(json.dumps({"created_utc": "x", "summary": {"mutants": 2, "killed": 1, "survived": ["m2"], "kill_rate": 0.5},
                                "baseline": {"dll": "d.dll", "sha256": "ef" * 32, "n_scenarios": 3, "entry": "caller", "counts": {"PASS": 3}},
                                "mutants": {"m1": {"description": "d1", "killed": True, "n_killers": 2, "families": {"THR": 2}, "reason_codes": {"MISSED_TRIP": 2}},
                                            "m2": {"description": "d2", "killed": False, "n_killers": 0, "families": {}, "reason_codes": {}}}}), encoding="utf-8")
    out = build_report(out=tmp_path / "r.html", suites=[suite], kill_matrix=kill, reqset=M50T, title="T")
    html = out.read_text(encoding="utf-8")
    assert "REQ-OT-TRIP-01" in html and "REQ-COV-TRIP-01-ILL" in html      # reqset rows + ids from another set
    assert "1 / 2 mutants killed" in html and "survived: m2" in html
    assert html.count('class="badge FAIL"') >= 2                            # SCN-C row + the survived mutant
    assert "Mutation testing: 1 mutant(s) survived" in html
    assert "{{" not in html


def test_coverage_rows_normalise_single_and_multiple_files():
    from bms_core.report.render import coverage_rows
    one = {"status": "ok", "files": {"file": "a.c", "statement": {"executed": 66, "total": 89}, "decision": {"executed": 37, "total": 56},
                                     "condition": {"executed": 53, "total": 98}, "mcdc": {"executed": 1, "total": 43}}}
    rows = coverage_rows(one)
    assert rows[0]["file"] == "a.c" and rows[0]["statement"] == "66/89 (74 %)" and rows[0]["mcdc"] == "1/43 (2 %)"
    many = {"status": "ok", "files": [one["files"], {"file": "b.c", "statement": {"executed": [], "total": []}}]}
    rows = coverage_rows(many)
    assert len(rows) == 2 and rows[1]["statement"] == "n/a"
    assert coverage_rows({"status": "error"}) == [] and coverage_rows(None) == []


@pytest.mark.skipif(not any((ROOT / "runs").glob("RUN-*/run_record.json")), reason="no run folders")
def test_report_embeds_run_plots(tmp_path):
    runs = sorted(p for p in (ROOT / "runs").glob("RUN-*") if (p / "run_record.json").exists() and (p / "signals.csv").exists())[-2:]
    out = build_report(out=tmp_path / "runs.html", runs=runs, reqset=M50T)
    html = out.read_text(encoding="utf-8")
    assert html.count("data:image/png;base64,") == len(runs)
    assert "4. Runs" in html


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
    assert "Per hold-out" not in html          # single hold-out: no second table


def test_report_identification_section_multi_holdout(tmp_path):
    from bms_core.report.render import identification_context

    def stage(name, rmse, mx, cap, ok, rmse2, mx2, ok2):
        return {"stage": name, "data_used": "d", "model": "m", "rmse_mv": rmse, "max_abs_mv": mx, "max_error_ends_mv": 0.0,
                "capacity_error_pct": cap, "pass": ok, "pass_rmse": ok, "pass_max": ok, "pass_capacity": True,
                "holdouts": [{"label": "wltp_like", "rmse_mv": rmse, "max_abs_mv": mx, "max_error_ends_mv": 0.0, "capacity_error_pct": cap, "pass": ok, "n_samples": 18001},
                             {"label": "cc_0p5c", "rmse_mv": rmse2, "max_abs_mv": mx2, "max_error_ends_mv": 0.0, "capacity_error_pct": None, "pass": ok2, "n_samples": 3601}]}
    study = {"label": "two hold-outs", "created_utc": "2026-11-01T09:00:00Z",
             "criteria": {"rmse_mv": 20, "max_abs_mv": 50, "capacity_pct": 3},
             "holdout": {"label": "wltp_like", "n_samples": 18001, "duration_s": 1800, "soc0": 0.9},
             "holdouts": [{"label": "wltp_like", "n_samples": 18001, "duration_s": 1800, "soc0": 0.9},
                          {"label": "cc_0p5c", "n_samples": 3601, "duration_s": 3600, "soc0": 0.95}],
             "first_stage_passing": "S3",
             "stages": [stage("S0", 103.4, 190.0, 3.09, False, 77.7, 150.2, False), stage("S3", 2.93, 5.27, -0.03, True, 4.44, 9.9, True)]}
    p = tmp_path / "study.json"
    p.write_text(json.dumps(study), encoding="utf-8")
    ctx = identification_context(p)
    assert ctx["n_holdouts"] == 2 and [h["label"] for h in ctx["holdouts"]] == ["wltp_like", "cc_0p5c"]
    assert ctx["rows"][1]["rmse"] == "2.9" and ctx["rows"][1]["pass"] is True          # primary metrics, unchanged keys
    assert [h["label"] for h in ctx["rows"][1]["holdouts"]] == ["wltp_like", "cc_0p5c"]
    assert ctx["rows"][1]["holdouts"][1]["rmse"] == "4.4" and ctx["rows"][1]["holdouts"][1]["cap"] == "n/a"
    assert ctx["rows"][0]["holdouts"][1]["pass"] is False
    html = build_report(out=tmp_path / "r.html", reqset=M50T, identification=p).read_text(encoding="utf-8")
    assert "Per hold-out (2 hold-outs" in html and "primary hold-out <code>wltp_like</code>" in html
    assert "77.7" in html and "4.4" in html and "3601" in html
    assert html.count("<code>cc_0p5c</code>") >= 3            # header + one row per stage

    # single hold-out written by MATLAB (scalar struct -> JSON object, stages[].holdouts an object too) still renders
    one = dict(study, holdouts=study["holdouts"][0], stages=[dict(s, holdouts=s["holdouts"][0]) for s in study["stages"]])
    p1 = tmp_path / "one" / "study.json"
    p1.parent.mkdir()
    p1.write_text(json.dumps(one), encoding="utf-8")
    ctx1 = identification_context(p1)
    assert ctx1["n_holdouts"] == 1 and len(ctx1["rows"][0]["holdouts"]) == 1
    html1 = build_report(out=tmp_path / "r1.html", reqset=M50T, identification=p1).read_text(encoding="utf-8")
    assert "Per hold-out" not in html1 and "103.4" in html1

    # data citation from provenance.json next to the study, rounded durations, and the hold-outs the first passing stage misses
    (tmp_path / "provenance.json").write_text(json.dumps({"doi": "10.5281/zenodo.7235858", "paper_doi": "10.1021/acsaem.2c02047"}), encoding="utf-8")
    miss = dict(study, holdouts=[dict(study["holdouts"][0], duration_s=1800.4), study["holdouts"][1]],
                stages=[study["stages"][0], stage("S3", 2.93, 5.27, -0.03, True, 24.4, 30.0, False)])
    p.write_text(json.dumps(miss), encoding="utf-8")
    ctx2 = identification_context(p)
    assert ctx2["first_pass_missed"] == ["cc_0p5c"] and ctx2["holdouts"][0]["duration_txt"] == "1800"
    html2 = build_report(out=tmp_path / "r2.html", reqset=M50T, identification=p).read_text(encoding="utf-8")
    assert "Kirkaldy N., Samieian M.A., Offer G.J., Marinescu M., Patel Y." in html2
    assert "10.5281/zenodo.7235858" in html2 and "10.1021/acsaem.2c02047" in html2 and "CC BY 4.0" in html2
    assert "1800 s from SOC 0.9" in html2 and "1800.4" not in html2
    assert "S3 does not meet the criteria on: <code>cc_0p5c</code>" in html2
    assert "not shown to meet the criteria on those records" in html2


def _tier_b_record(run_dir: Path, scenario_id: str, verdict: str, results_extra: dict, checks: list, expect="trip_latched", stage="S3") -> Path:
    run_dir.mkdir(parents=True)
    rec = {"run_id": run_dir.name, "created_utc": "2026-11-02T00:00:00+00:00", "tier": "B",
           "scenario": {"id": scenario_id, "expect": expect, "verifies": ["REQ-COV-TRIP-01"], "pack": {}, "stimulus": {}, "faults": []},
           "reqset": {}, "dut": {"entry": "bms_dut_step_v2", "sources": ["dut/x.c"], "sources_sha256": "ab" * 32},
           "engine": {"engine_status": "ok", "cell_stage": stage, "ticks": 121},
           "harness": {"ts_s": 0.1}, "results": {"verdict": verdict, "basis": ["assumed"], "checks": checks, **results_extra}}
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def test_report_plant_envelope_column_and_limitation(tmp_path):
    env_out = {"status": "outside", "stage": "S3", "basis": "hold-outs H1-H3",
               "declared": {"soc": [0.1, 1.0], "current_c_rate": [-0.5, 0.0], "temperature_c": [25, 25]},
               "measured": {"soc": [0.986, 0.987], "c_rate": [0.0, 0.3], "temperature_c": [25.0, 25.0]},
               "issues": ["current +0.00..+0.30 C outside [-0.5, +0] C"], "summary": "outside (S3), SOC 0.986..0.987, +0.00..+0.30 C, 25 degC: current +0.00..+0.30 C outside [-0.5, +0] C"}
    env_in = dict(env_out, status="inside", issues=[], summary="inside (S3), SOC 0.500..0.501, -0.30..+0.00 C, 25 degC")
    trip = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-COV-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
    r1 = _tier_b_record(tmp_path / "RUN-1", "SCN-CL-COV-CHARGE-01", "PASS", {"plant_envelope": env_out, "designed_outcome_met": None}, trip)
    r2 = _tier_b_record(tmp_path / "RUN-2", "SCN-CL-UT-RAMP-01", "PASS", {"plant_envelope": env_in, "designed_outcome_met": None}, trip)
    demo_checks = trip + [{"check_id": "CHK-PLANT-VALIDITY", "req_id": "REQ-COV-SAFE-01", "verdict": "INCONCLUSIVE",
                           "reason_code": "PLANT_OUT_OF_VALIDITY", "reason": "current +1.00..+1.00 C outside [-0.5, +0] C",
                           "measured": {"c_rate": [0.0, 1.0]}, "expected": env_out["declared"]}]
    r3 = _tier_b_record(tmp_path / "RUN-3", "SCN-CL-OCC-VALIDITY-DEMO-01", "INCONCLUSIVE", {"designed_outcome_met": True}, demo_checks,
                        expect="out_of_validity")      # older record: no results.plant_envelope
    html = build_report(out=tmp_path / "r.html", runs=[r1, r2, r3], reqset=M50T).read_text(encoding="utf-8")
    assert "<th>plant envelope</th>" in html
    assert 'class="badge env-outside">outside</span>' in html and 'class="badge env-inside">inside</span>' in html
    assert "current +0.00..+0.30 C outside [-0.5, +0] C" in html
    assert "older record: from CHK-PLANT-VALIDITY" in html and "designed outcome met" in html
    assert "Plant validity envelope (S3 SOC [0.1, 1], current [-0.5, 0] C, temperature [25, 25] C): 2 of 3 closed-loop run(s)" in html
    assert "SCN-CL-COV-CHARGE-01, SCN-CL-OCC-VALIDITY-DEMO-01" in html
    assert "The envelope gates only plant-dependent claims" in html
    assert "S0 is a datasheet-only baseline" not in html and "identified stages come from public LG M50T measurements" in html
    assert "{{" not in html
