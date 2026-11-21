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


def test_report_names_what_its_caller_knows_about_a_dut(tmp_path):
    """The report module knows nothing about adapters. Its caller passes a function that says what else is known
    about a DUT (the command line and the app pass the look-up of an adapter record); the report shows the sentence
    with the suite or the run and adds a limitation. Without the function, or when it knows nothing, the report is
    what it was."""
    suite = _suite_json(tmp_path)
    run_dir = _tier_b_record(tmp_path / "RUN-1", "SCN-X", "PASS", {}, [])
    asked = []

    def note(dut):
        asked.append(dut)
        return "firmware behind a host adapter (a test)" if dut["dll"] else None

    html = build_report(out=tmp_path / "with.html", suites=[suite], runs=[run_dir], dut_notes=note).read_text(encoding="utf-8")
    assert "<strong>Adapter:</strong> the DUT of this suite is firmware behind a host adapter (a test)." in html
    assert "the DUT of this run is" not in html                               # the function knew nothing about that run
    assert "Adapter: 1 suite(s) or run(s) of this report carry a note about an adapter behind their DUT" in html
    assert asked[0] == {"dll": "x/bms_protection.dll", "dll_sha256": "ab" * 32, "sources": None}
    assert set(asked[1]) == {"dll", "dll_sha256", "sources"} and asked[1]["dll"] is None
    plain = build_report(out=tmp_path / "plain.html", suites=[suite], runs=[run_dir]).read_text(encoding="utf-8")
    assert "Adapter:" not in plain
    silent = build_report(out=tmp_path / "silent.html", suites=[suite], runs=[run_dir], dut_notes=lambda dut: None)
    assert "Adapter:" not in silent.read_text(encoding="utf-8")

    def broken(dut):
        raise RuntimeError("no disk")

    html = build_report(out=tmp_path / "broken.html", suites=[suite], dut_notes=broken).read_text(encoding="utf-8")
    assert "the DUT of this suite is a DUT for which the look-up of an adapter record failed (RuntimeError)." in html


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
    assert ("left it or have no validated envelope (outside a non-empty map or box (PLANT_OUT_OF_VALIDITY): "
            "SCN-CL-OCC-VALIDITY-DEMO-01, SCN-CL-COV-CHARGE-01). ") in html
    assert ("INCONCLUSIVE (PLANT_OUT_OF_VALIDITY outside a non-empty map, PLANT_UNVALIDATED for a stage with an empty map or "
            "no envelope and for a run that cannot be shown inside)") in html
    # traceability per requirement: the demo run is INCONCLUSIVE, but its REQ-COV-TRIP-01 check passes (the gate names REQ-COV-SAFE-01)
    assert "SCN-CL-COV-CHARGE-01 (PASS), SCN-CL-OCC-VALIDITY-DEMO-01 (PASS), SCN-CL-UT-RAMP-01 (PASS)" in html
    assert "The envelope gates only plant-dependent claims" in html
    assert "S0 is a datasheet-only baseline" not in html and "identified stages come from public LG M50T measurements" in html
    assert "{{" not in html


def _plant_dir_v2(folder: Path, *, empty_s4=False) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    bins = [{"soc_lo": round(k / 10, 1), "soc_hi": round(k / 10 + 0.1, 1), "c_rate_lo": -1.3, "c_rate_hi": 0.48, "n_counted": 3,
             "holdouts": ["H1", "H6", "H7"]} for k in range(2, 9)]
    bins.append({"soc_lo": 0.9, "soc_hi": 1.0, "c_rate_lo": -1.0, "c_rate_hi": 0.2, "n_counted": 2, "holdouts": ["H5", "H11"],
                 "failing": []})
    s3 = {"stage": "S3", "source": "Kirkaldy N. et al., Zenodo, doi 10.5281/zenodo.7235858, CC BY 4.0", "capacity_ah": 4.86,
          "has_rc": True, "n_rc": 1,
          "validity": {"rule": "strict-per-bin v2", "empty": False, "temperature_c": [25, 25], "map": bins,
                       "bins": [{"soc_lo": 0.0, "soc_hi": 0.1, "validated": False, "n_assessed": 2, "n_failing": 1,
                                 "holdouts": ["H11", "H12"], "failing": "H11", "reason": "failing: H11 max 96.0 mV"},
                                {"soc_lo": 0.1, "soc_hi": 0.2, "validated": False, "n_assessed": 3, "n_failing": 2,
                                 "holdouts": ["H2", "H11", "H12"], "failing": ["H2", "H11"], "reason": "failing: H2 RMSE 22.0 mV; H11"}],
                       "excluded": [{"holdout": "H13", "reason": "cell type uncertain (rule 4)"}],
                       "basis": "S3 failing counted pairs: H2 [0.1, 0.2) RMSE 22.0 mV; H11 [0.0, 0.1) max 96 mV",
                       "legacy_union_box": {"soc": [0.1, 1.0], "current_c_rate": [-1.319, 0.482]}}}
    s4 = {"stage": "S4", "source": "fixture", "capacity_ah": 4.86, "has_rc": True,
          "validity": {"rule": "strict-per-bin v2", "empty": True, "temperature_c": [25, 25], "map": [],
                       "basis": "S4: every bin has a failing counted hold-out"} if empty_s4 else {}}
    (folder / "m50t_s3.json").write_text(json.dumps(s3), encoding="utf-8")
    (folder / "m50t_s4.json").write_text(json.dumps(s4), encoding="utf-8")
    (folder / "shipped_stage.json").write_text(json.dumps({"stage": "S3", "coverage_by_stage": {"S3": 0.1356, "S4": 0.0},
                                                           "n_validated_bins_by_stage": {"S3": 8, "S4": 0}, "validity_empty": False,
                                                           "basis": "S3 has the largest validated coverage 0.1356 (8 bins)",
                                                           "rule": "largest validity-map coverage, ties to the lower stage",
                                                           "created_utc": "2026-11-02T12:00:00Z"}), encoding="utf-8")
    return folder


def test_report_validity_map_and_shipped_stage(tmp_path):
    from bms_core.report.render import plant_validity_context
    pd = _plant_dir_v2(tmp_path / "plant", empty_s4=True)
    ctx = plant_validity_context(pd)
    s3 = next(s for s in ctx["stages"] if s["stage"] == "S3")
    assert ctx["shipped"]["stage"] == "S3" and [c["stage"] for c in ctx["shipped"]["coverage"]] == ["S3", "S4"]
    assert len(s3["bins"]) == 10 and s3["n_validated"] == 8                       # 8 validated + 2 not validated rows
    assert [b["validated"] for b in s3["bins"][:3]] == [False, False, True] and s3["bins"][-1]["c_rate"] == "-1.000..+0.200"
    assert s3["bins"][0]["failing"] == "H11" and s3["bins"][1]["failing"] == "H2, H11" and s3["bins"][1]["n_counted"] == 3
    env_out = {"status": "outside", "stage": "S3", "basis": "strict-per-bin v2",
               "declared": {"rule": "strict-per-bin v2", "map": [{"soc_lo": 0.9, "soc_hi": 1.0, "c_rate_lo": -1.0, "c_rate_hi": 0.2,
                                                                   "n_counted": 2, "holdouts": ["H5", "H11"]}], "temperature_c": [25, 25]},
               "measured": {"soc": [0.84, 0.986], "c_rate": [0.0, 0.3], "temperature_c": [25.0, 25.0]},
               "issues": ["first sample outside the validity map at t = 0.00 s, group 1 (initial SOC 0.984): SOC 0.9840, C-rate +0.300 C "
                          "(C-rate +0.300 C outside [-1.000, +0.200] C in bin [0.90, 1.00]); 101 of 241 samples of that cell outside"],
               "first_violation": {"t_s": 0.0, "group": 1, "soc0": 0.984, "soc": 0.984, "c_rate": 0.3,
                                   "reason": "C-rate +0.300 C outside [-1.000, +0.200] C in bin [0.90, 1.00]"}}
    env_out["summary"] = "outside (S3), SOC 0.840..0.986, +0.00..+0.30 C, 25 degC: " + env_out["issues"][0]
    trip = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-COV-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
    r1 = _tier_b_record(tmp_path / "RUN-1", "SCN-CL-COV-CHARGE-01", "PASS", {"plant_envelope": env_out, "designed_outcome_met": None}, trip)
    html = build_report(out=tmp_path / "r.html", runs=[r1], reqset=M50T, plant_dir=pd).read_text(encoding="utf-8")
    assert "1c. Plant validity map and shipped stage" in html and "Shipped stage for the closed loop: <strong>S3</strong>" in html
    assert "0.1356" in html and "largest validity-map coverage, ties to the lower stage" in html
    assert "[0.9, 1.0]" in html and "[0.8, 0.9)" in html and "-1.000..+0.200" in html and "H5, H11" in html   # engine bins, last closed
    assert "engine bins are [lo, hi) (last bin closed); the gate accepts a sample on either edge within 1e-6" in html
    assert "failing: H2 RMSE 22.0 mV; H11" in html and "<td class=\"muted\">H2, H11</td>" in html          # per-bin failing hold-outs
    assert "Not counted for this stage: H13 (cell type uncertain (rule 4))" in html
    assert "Decision: S3 has the largest validated coverage 0.1356 (8 bins)" in html
    assert "H2 [0.1, 0.2) RMSE 22.0 mV" in html                                    # failing counted pairs (basis)
    assert "legacy union box (reference only)" in html
    assert "empty: no SOC bin validated, every outcome claim is PLANT_UNVALIDATED" in html          # S4
    assert "doi 10.5281/zenodo.7235858, CC BY 4.0" in html                                           # plant data citation kept
    assert ("first sample outside the validity map: t = 0.00 s, group 1, SOC 0.9840, C-rate +0.300 C "
            "(C-rate +0.300 C outside [-1.000, +0.200] C in bin [0.90, 1.00])") in html
    assert "Shipped plant stage S3 (engine/plant/shipped_stage.json" in html and "S3 0.1356, S4 0.0000" in html
    assert "Plant validity map S3 (strict-per-bin v2): 8 validated SOC bin(s)" in html
    assert "S3 validity map (strict-per-bin v2): SOC [0.90, 1.00] -1.000..+0.200 C" in html              # declared, from the run
    assert "{{" not in html and "{%" not in html


def test_report_without_shipped_stage_or_plant_files(tmp_path):
    from bms_core.report.render import plant_validity_context
    assert plant_validity_context(tmp_path / "missing") is None and plant_validity_context(tmp_path) is None
    pd = _plant_dir_v2(tmp_path / "plant")
    (pd / "shipped_stage.json").unlink()
    html = build_report(out=tmp_path / "r.html", plant_dir=pd).read_text(encoding="utf-8")
    assert "No shipped-stage decision recorded" in html and "no validity declared" in html          # S4 without validity
    assert "{{" not in html


def test_report_reads_plant_files_without_wall_clock_fields(tmp_path):
    """engine/plant files are written without wall-clock fields (byte-reproducible): shipped_stage.json without
    created_utc and plant files without identified_from.created_utc render as before, without a creation time."""
    from bms_core.report.render import plant_validity_context
    pd = _plant_dir_v2(tmp_path / "plant", empty_s4=True)
    ship = json.loads((pd / "shipped_stage.json").read_text(encoding="utf-8"))
    ship.pop("created_utc")
    (pd / "shipped_stage.json").write_text(json.dumps(ship), encoding="utf-8")
    s3 = json.loads((pd / "m50t_s3.json").read_text(encoding="utf-8"))
    s3["identified_from"] = {"generator": "bms_engine.ident.run_m50t_study", "study_folder": "runs/ident_m50t_cellD"}
    (pd / "m50t_s3.json").write_text(json.dumps(s3), encoding="utf-8")
    ctx = plant_validity_context(pd)
    assert ctx["shipped"]["created"] == "" and ctx["shipped"]["stage"] == "S3" and ctx["shipped"]["rule4_sensitivity"] is None
    html = build_report(out=tmp_path / "r.html", reqset=M50T, plant_dir=pd).read_text(encoding="utf-8")
    assert ("Shipped stage for the closed loop: <strong>S3</strong> · rule: largest validity-map coverage, ties to the lower stage "
            "· <code>") in html
    assert "Plant validity map S3 (strict-per-bin v2): 8 validated SOC bin(s)" in html and "{{" not in html


# rule4_sensitivity as bms_engine.ident.select_shipped_stage writes it (values of engine/plant/shipped_stage.json, 2026-11-02)
_S5_BIN = {"soc_lo": 0.30000000000000004, "soc_hi": 0.4, "c_rate_lo": -1.497853611508144, "c_rate_hi": 0.50884319330716177}
_S6_BIN = {"soc_lo": 0.2, "soc_hi": 0.30000000000000004, "c_rate_lo": -1.4972994994367841, "c_rate_hi": 0.5093878404118366}
_NO_OXFORD_S5 = [{"soc_lo": 0.30000000000000004, "soc_hi": 0.4, "c_rate_lo": -1.31897958882051, "c_rate_hi": 0.48256883673403733}]
_NO_OXFORD_S6 = [{"soc_lo": 0.2, "soc_hi": 0.30000000000000004, "c_rate_lo": -1.3190604731336373, "c_rate_hi": 0.48248784954083751},
                 {"soc_lo": 0.30000000000000004, "soc_hi": 0.4, "c_rate_lo": -1.31897958882051, "c_rate_hi": 0.48256883673403733},
                 {"soc_lo": 0.4, "soc_hi": 0.5, "c_rate_lo": -1.3189391157999246, "c_rate_hi": 0.48252834313743742}]
_STAGES = ["S0", "S1", "S2", "S3", "S4", "S5", "S6"]


def _rule4(*, matlab_shapes: bool = False) -> dict:
    """matlab_shapes: as jsonencode may write the same content (a 1-element array as an object or a scalar, a logical as
    0/1, the per-stage coverage as a [{stage, coverage}] struct array)."""
    cases = [("as_decided", ["0036"], "S5", False, {"S5": 0.20066968048153058, "S6": 0.20066873398486207},
              {"S5": [_S5_BIN], "S6": [_S6_BIN]}),
             ("no_oxford_counted", [], "S6", False, {"S5": 0.18015484255545475, "S6": 0.54045642071663846},
              {"S5": _NO_OXFORD_S5, "S6": _NO_OXFORD_S6}),
             ("all_oxford_counted", ["0036", "0047", "0048"], "S3", True, {}, {})]
    out = []
    for case, oxford, stage, empty, cov, bins in cases:
        cov = {s: cov.get(s, 0) for s in _STAGES}
        bins = {s: list(bins.get(s, [])) for s in _STAGES}
        if matlab_shapes:
            oxford = oxford[0] if len(oxford) == 1 else oxford
            bins = {s: b[0] if len(b) == 1 else b for s, b in bins.items()}
            cov = [{"stage": s, "coverage": v} for s, v in cov.items()]
            empty = int(empty)
        out.append({"case": case, "oxford_counted": oxford, "shipped_stage": stage, "empty": empty, "coverage": cov,
                    "validated_bins": bins})
    return {"basis": "fixture: maps and rule 3 recomputed for three counted sets of Oxford Brookes cells", "cases": out}


def _shipped_s5(folder: Path, **extra) -> Path:
    """Plant folder of _plant_dir_v2 (S3, S4 files) with the shipped-stage decision of 2026-11-02 (S5), no created_utc."""
    pd = _plant_dir_v2(folder)
    (pd / "shipped_stage.json").write_text(json.dumps({
        "stage": "S5", "validity_empty": False, "basis": "S5 has the largest validated coverage 0.2007 (1 bins)",
        "rule": "rule 3 (2026-11-02): largest coverage, ties to the lower stage number",
        "coverage_by_stage": {"S1": 0, "S2": 0, "S3": 0, "S4": 0, "S5": 0.20066968048153058, "S6": 0.20066873398486207},
        "n_validated_bins_by_stage": {"S1": 0, "S2": 0, "S3": 0, "S4": 0, "S5": 1, "S6": 1}, **extra}), encoding="utf-8")
    return pd


def test_report_rule4_sensitivity_table_and_limitation(tmp_path):
    from bms_core.report.render import rule4_sensitivity_context
    ctx = rule4_sensitivity_context(_rule4())
    assert ctx == rule4_sensitivity_context(_rule4(matlab_shapes=True))           # both shapes read alike
    rows = {r["case"]: r for r in ctx["rows"]}
    assert [r["case"] for r in ctx["rows"]] == ["as_decided", "no_oxford_counted", "all_oxford_counted"]
    assert {k: rows["as_decided"][k] for k in ("label", "oxford", "stage", "n_bins", "bins", "coverage", "empty", "as_decided")} == {
        "label": "as decided (rule 4 as recorded)", "oxford": "0036", "stage": "S5", "n_bins": 1,
        "bins": "[0.3, 0.4) -1.498..+0.509 C", "coverage": "0.2007", "empty": False, "as_decided": True}
    assert (rows["no_oxford_counted"]["oxford"], rows["no_oxford_counted"]["stage"], rows["no_oxford_counted"]["coverage"]) == ("none", "S6", "0.5405")
    assert rows["no_oxford_counted"]["bins"] == "[0.2, 0.3) -1.319..+0.482 C; [0.3, 0.4) -1.319..+0.483 C; [0.4, 0.5) -1.319..+0.483 C"
    assert {k: rows["all_oxford_counted"][k] for k in ("oxford", "stage", "empty", "bins", "coverage")} == {
        "oxford": "0036, 0047, 0048", "stage": "S3", "empty": True, "bins": "none (empty map)", "coverage": "0.0000"}
    # one case written as an object (a 1-element struct array); absent or unusable: no section
    one = rule4_sensitivity_context({"basis": "b", "cases": _rule4(matlab_shapes=True)["cases"][0]})
    assert [r["case"] for r in one["rows"]] == ["as_decided"] and one["rows"][0]["bins"] == "[0.3, 0.4) -1.498..+0.509 C"
    assert rule4_sensitivity_context(None) is None and rule4_sensitivity_context({"basis": "b", "cases": []}) is None

    pd = _shipped_s5(tmp_path / "plant", rule4_sensitivity=_rule4(matlab_shapes=True))
    html = build_report(out=tmp_path / "r.html", reqset=M50T, plant_dir=pd).read_text(encoding="utf-8")
    assert "<h3>Sensitivity of the shipped stage to the rule-4 cell classification</h3>" in html
    assert "<th>case</th><th>Oxford cells counted</th><th>shipped stage</th>" in html
    assert ("<td>as decided (rule 4 as recorded) <span class=\"badge PASS\">applied</span></td><td>0036</td><td><code>S5</code></td>"
            "<td>[0.3, 0.4) -1.498..+0.509 C</td><td class=\"num\">0.2007</td>") in html
    assert ("<td>all Oxford Brookes cells counted</td><td>0036, 0047, 0048</td><td><code>S3</code></td><td>none (empty map)</td>"
            "<td class=\"num\">0.0000</td>") in html
    assert "fixture: maps and rule 3 recomputed for three counted sets of Oxford Brookes cells" in html
    assert ("Plant identification, rule 4 (cell-type classification of the Oxford Brookes records): the recorded decision was "
            "applied as fixed (Oxford Brookes cells counted: 0036; shipped stage S5 (1 validated SOC bin(s): [0.3, 0.4) "
            "-1.498..+0.509 C; coverage 0.2007)); the sensitivity cases (section 1c) are reported next to it and do not change it. "
            "With another classification the shipped stage would be: no Oxford Brookes cell counted: S6 (3 validated SOC bin(s): "
            "[0.2, 0.3) -1.319..+0.482 C; [0.3, 0.4) -1.319..+0.483 C; [0.4, 0.5) -1.319..+0.483 C; coverage 0.5405); all Oxford "
            "Brookes cells counted: S3 with an empty map (no validated SOC bin, every outcome claim INCONCLUSIVE).") in html
    assert "Note: the as-decided case names" not in html
    # a decision file that names another stage than the as-decided case says so
    pd3 = _plant_dir_v2(tmp_path / "plant3")
    ship = json.loads((pd3 / "shipped_stage.json").read_text(encoding="utf-8"))
    (pd3 / "shipped_stage.json").write_text(json.dumps({**ship, "rule4_sensitivity": _rule4()}), encoding="utf-8")
    html3 = build_report(out=tmp_path / "r3.html", plant_dir=pd3).read_text(encoding="utf-8")
    assert "Note: the as-decided case names S5, shipped_stage.json names S3." in html3
    # older files without the field: no section and no limitations line
    html0 = build_report(out=tmp_path / "r0.html", reqset=M50T, plant_dir=_shipped_s5(tmp_path / "old")).read_text(encoding="utf-8")
    assert "Sensitivity of the shipped stage" not in html0 and "rule 4 (cell-type classification" not in html0 and "{{" not in html0


def test_report_coverage_keeps_close_stages_apart(tmp_path):
    """S5 0.20066968 and S6 0.20066873 both print as 0.2007 with 4 decimals: section 1c uses the decimals that keep them apart."""
    from bms_core.report.render import _decimals_to_distinguish
    assert _decimals_to_distinguish([0.1356, 0.0, 1.366]) == 4 and _decimals_to_distinguish([]) == 4
    assert _decimals_to_distinguish([0.20066968048153058, 0.20066873398486207, 0.0]) == 6
    assert _decimals_to_distinguish([0.2, 0.2, float("nan"), None, True]) == 4
    # the same coverage written twice with float noise (shipped_stage.json, map_coverage of the plant file) is one number
    assert _decimals_to_distinguish([0.20066968048153058, 0.2006696804815306, 0.20066873398486207]) == 6
    html = build_report(out=tmp_path / "r.html", reqset=M50T, plant_dir=_shipped_s5(tmp_path / "plant")).read_text(encoding="utf-8")
    assert '<td class="num">0.200670</td>' in html and '<td class="num">0.200669</td>' in html
    assert "S4 0.000000, S5 0.200670, S6 0.200669." in html                       # limitations line, same strings


def _with_engine(run_dir: Path, **fields) -> Path:
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
    rec["engine"].update(fields)
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def test_report_shows_engine_warnings_and_the_hysteresis_flag(tmp_path):
    """result.json warnings and pack_initial_hysteresis_state_ignored (run information, never verdicts) are shown in the
    run section; a single warning written as a plain string, a 0/1 flag and records without the fields all render."""
    from bms_core.report.render import _run_context
    trip = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-COV-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
    sentence = ("pack.initial_hysteresis_state is given, but stage S5 has no hysteresis model (hysteresis.model none): the state "
                "has no effect on the cell voltage and is ignored.")
    r1 = _with_engine(_tier_b_record(tmp_path / "RUN-1", "SCN-A", "PASS", {}, trip, stage="S5"),
                      warnings=[sentence, "second warning"], pack_initial_hysteresis_state_ignored=True)
    r2 = _with_engine(_tier_b_record(tmp_path / "RUN-2", "SCN-B", "PASS", {}, trip, stage="S5"),
                      warnings="only warning", pack_initial_hysteresis_state_ignored=1)
    r3 = _tier_b_record(tmp_path / "RUN-3", "SCN-C", "PASS", {}, trip, stage="S5")                  # older record: no fields
    r4 = _with_engine(_tier_b_record(tmp_path / "RUN-4", "SCN-D", "PASS", {}, trip, stage="S5"), warnings=[],
                      pack_initial_hysteresis_state_ignored=False)
    eng = [_run_context(r, None)["engine"] for r in (r1, r2, r3, r4)]
    assert [(e["warnings"], e["hyst_ignored"]) for e in eng] == [([sentence, "second warning"], True), (["only warning"], True),
                                                                   ([], False), ([], False)]
    html = build_report(out=tmp_path / "r.html", runs=[r1, r2, r3, r4], reqset=M50T).read_text(encoding="utf-8")
    assert "engine warnings (2, run information, not verdicts):<ul><li>" + sentence + "</li><li>second warning</li></ul>" in html
    assert "engine warnings (1, run information, not verdicts):<ul><li>only warning</li></ul>" in html
    assert html.count("engine warnings (") == 2 and html.count("<strong>initial hysteresis state ignored:</strong>") == 2
    assert "but cell stage S5 has no hysteresis model, so it has no effect on the plant" in html and "{{" not in html


def test_report_envelope_limitation_names_why_each_run_is_not_inside(tmp_path):
    """Reviewer finding (2026-11-03): the limitations line lumped every run that was not inside under one reason code. It
    now groups the runs by envelope status: outside a non-empty map (PLANT_OUT_OF_VALIDITY), a stage with an empty map
    (PLANT_UNVALIDATED), a run that cannot be shown inside (unequal cells: PLANT_UNVALIDATED), no envelope recorded."""
    trip = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-COV-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
    env = lambda status, stage: {"status": status, "stage": stage, "basis": "b", "declared": None, "measured": {}, "issues": [f"{status} fixture"]}
    runs = [_tier_b_record(tmp_path / "RUN-1", "SCN-OUT", "PASS", {"plant_envelope": env("outside", "S5")}, trip, stage="S5"),
            _tier_b_record(tmp_path / "RUN-2", "SCN-COV-CL-301", "PASS", {"plant_envelope": env("unvalidated", "S3")}, trip),
            _tier_b_record(tmp_path / "RUN-3", "SCN-UNEQUAL", "PASS", {"plant_envelope": env("unknown", "S5")}, trip, stage="S5"),
            _tier_b_record(tmp_path / "RUN-4", "SCN-OLD", "PASS", {}, trip),                    # no envelope recorded at all
            _tier_b_record(tmp_path / "RUN-5", "SCN-IN", "PASS", {"plant_envelope": env("inside", "S5") | {"issues": []}}, trip, stage="S5")]
    html = build_report(out=tmp_path / "r.html", runs=runs, reqset=M50T).read_text(encoding="utf-8")
    assert ("4 of 5 closed-loop run(s) left it or have no validated envelope (outside a non-empty map or box "
            "(PLANT_OUT_OF_VALIDITY): SCN-OUT; stage with an empty map or no envelope (PLANT_UNVALIDATED): SCN-COV-CL-301; "
            "not shown inside, e.g. unequal cells of a parallel group whose currents plant.csv does not log (PLANT_UNVALIDATED): "
            "SCN-UNEQUAL; no envelope recorded: SCN-OLD). ") in html


def _pc_record(run_dir: Path, *, with_generator: bool = True, bound_verdict: str = "PASS") -> Path:
    """Run record of the positive control SCN-CL-OCD-VALIDITY-INSIDE-01 (values of RUN-20261102-0009)."""
    run_dir.mkdir(parents=True)
    sc = {"id": "SCN-CL-OCD-VALIDITY-INSIDE-01", "expect": "trip", "verifies": ["REQ-OCD-TRIP-01", "REQ-CUV-SAFE-01"],
          "pack": {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.35}, "stimulus": {}, "faults": []}
    if with_generator:
        sc.update(title="closed loop: positive control of the plant validity gate, discharge 5 % beyond the OCD threshold inside "
                        "the validated SOC bin [0.3, 0.4) of S5; the CUV outcome bound is judged",
                  generator={"family": "CL", "variant": "OCD-VALIDITY-INSIDE", "generator_version": "0.3.2"})
    env = {"status": "inside", "stage": "S5", "basis": "S5 map", "declared": None, "issues": [],
           "measured": {"soc": [0.3472, 0.35], "c_rate": [-1.415, 0.0], "temperature_c": [25.0, 25.0]}}
    checks = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-OCD-TRIP-01", "verdict": "PASS", "reason_code": "OK"},
              {"check_id": "CHK-OUTCOME-BOUND", "req_id": "REQ-CUV-SAFE-01", "verdict": bound_verdict, "reason_code": "OK",
               "expected": {"always": "min_group_voltage_v >= 2.0 V"}, "measured": {"extreme_v": 3.4154, "samples": 204}},
              {"check_id": "CHK-PLANT-VALIDITY", "req_id": "REQ-CUV-SAFE-01", "verdict": "PASS", "reason_code": "OK"}]
    rec = {"run_id": run_dir.name, "created_utc": "2026-11-03T00:00:00+00:00", "tier": "B", "scenario": sc, "reqset": {},
           "dut": {"entry": "bms_dut_step_v2", "sources": ["dut/x.c"], "sources_sha256": "ab" * 32},
           "engine": {"engine_status": "ok", "cell_stage": "S5", "ticks": 101}, "harness": {"ts_s": 0.1},
           "results": {"verdict": bound_verdict, "basis": ["assumed"], "checks": checks, "plant_envelope": env}}
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def test_report_marks_the_positive_control(tmp_path):
    """Reviewer finding (2026-11-03): the report showed the positive control's CUV PASS like any other outcome PASS. Its run
    row, run section, suite row and traceability cell are now labelled, and the limitations say that its bound lies far
    from the voltage limit (SOC 0.35, 3.415 V against the 2.0 V CUV bound)."""
    from bms_core.report.render import POSITIVE_CONTROL_LABEL, _positive_control
    assert POSITIVE_CONTROL_LABEL == "positive control (gate inside path; bound far from the limit)"
    assert _positive_control({"generator": {"variant": "OCC-VALIDITY-INSIDE"}}) and _positive_control({"id": "SCN-CL-OCD-VALIDITY-INSIDE-01"})
    assert not _positive_control({"id": "SCN-CL-OCC-VALIDITY-DEMO-01", "generator": {"variant": "OCC-VALIDITY-DEMO"}})
    pc = _pc_record(tmp_path / "RUN-20261103-0009")
    trip = [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-OCD-TRIP-01", "verdict": "PASS", "reason_code": "OK"}]
    other = _tier_b_record(tmp_path / "RUN-20261103-0008", "SCN-CL-OCD-STEP-01", "PASS", {}, trip, stage="S5")
    rec = json.loads((other / "run_record.json").read_text(encoding="utf-8"))
    rec["scenario"]["verifies"] = ["REQ-OCD-TRIP-01"]
    (other / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    html = build_report(out=tmp_path / "r.html", runs=[pc, other], reqset=M50T).read_text(encoding="utf-8")
    assert html.count(POSITIVE_CONTROL_LABEL) >= 3                         # run table, run heading, traceability cell
    assert "<strong>Positive control of the plant validity gate:</strong>" in html
    assert "SCN-CL-OCD-VALIDITY-INSIDE-01 (PASS; positive control (gate inside path; bound far from the limit))" in html
    assert ("The only outcome claim(s) judged inside the validity map are those of the positive control(s) "
            "SCN-CL-OCD-VALIDITY-INSIDE-01 (RUN-20261103-0009, SOC 0.347..0.350; REQ-CUV-SAFE-01 PASS, extreme 3.4154 V against "
            "min_group_voltage_v &gt;= 2.0 V): a positive control runs at mid SOC with the bound far from the cell voltage, so it "
            "shows the gate&#39;s inside path, not margin at the voltage limit.") in html
    assert "SCN-CL-OCD-STEP-01 (PASS)" in html and "SCN-CL-OCD-STEP-01 (PASS;" not in html
    # an older record without title and generator is recognised by its id; a suite row by its variant
    old = _pc_record(tmp_path / "old" / "RUN-1", with_generator=False)
    html_old = build_report(out=tmp_path / "r_old.html", runs=[old], reqset=M50T).read_text(encoding="utf-8")
    assert POSITIVE_CONTROL_LABEL in html_old
    suite = tmp_path / "suite_result.json"
    suite.write_text(json.dumps({"created_utc": "2026-11-03T00:00:00+00:00", "dut_dll": "dut/x.c", "dut_dll_sha256": "ab" * 32,
                                 "results": [{"scenario_id": "SCN-CL-OCD-VALIDITY-INSIDE-01", "family": "CL", "variant": "OCD-VALIDITY-INSIDE",
                                              "verifies": ["REQ-OCD-TRIP-01", "REQ-CUV-SAFE-01"], "expect": "trip", "verdict": "PASS",
                                              "ticks": 101, "reason_codes": [], "checks": [], "scenario_sha256": "c" * 64,
                                              "run_id": "RUN-20261103-0009"}],
                                 "counts": {"PASS": 1}, "by_family": {"CL": {"PASS": 1}}}), encoding="utf-8")
    html_s = build_report(out=tmp_path / "r_s.html", suites=[suite], reqset=M50T).read_text(encoding="utf-8")
    assert f"<code>SCN-CL-OCD-VALIDITY-INSIDE-01</code> <span class=\"muted\">({POSITIVE_CONTROL_LABEL})</span>" in html_s
    # a judged bound inside the map that is not a positive control is listed on its own
    from bms_core.report.render import _inside_outcome_limitation, _run_context
    r = _run_context(_pc_record(tmp_path / "x" / "RUN-2", with_generator=False, bound_verdict="FAIL"), None)
    r["positive_control"] = False
    assert _inside_outcome_limitation([r]).startswith("Outcome claims judged inside the validity map: SCN-CL-OCD-VALIDITY-INSIDE-01 "
                                                      "(RUN-2, SOC 0.347..0.350; REQ-CUV-SAFE-01 FAIL")
    assert _inside_outcome_limitation([_run_context(other, None)]) is None


def _engine_citations() -> dict:
    """The strings bms_engine.data.citation(<record>) writes without a role, rebuilt from engine/+bms_engine/+data/citation.m."""
    import re
    src = (ROOT / "engine" / "+bms_engine" / "+data" / "citation.m").read_text(encoding="utf-8")
    out = {}
    for rec, body in re.findall(r'case "(\d+)"\n(.*?)(?=\n\s*(?:case|otherwise))', src, flags=re.S):
        a = re.search(r'a = "((?:[^"]|"")*)";', body).group(1).replace('""', '"')
        y = re.search(r"y = (\d{4});", body).group(1)
        t = re.search(r't = "((?:[^"]|"")*)";', body).group(1).replace('""', '"')
        out[f"10.5281/zenodo.{rec}"] = f"{a} ({y}). {t} [data set]. Zenodo. https://doi.org/10.5281/zenodo.{rec}. Licence CC BY 4.0."
    return out


def test_report_data_citations_are_the_engine_strings(tmp_path):
    """Reviewer finding (2026-11-03): section 1b wrote its own citation format. It now shows the engine's citation of each
    data set (provenance.json datasets[].citation, with the role) exactly as written; the fallback constants for older
    studies are the engine strings without a role; the CC BY 4.0 licence is linked."""
    from bms_core.report.render import CC_BY_4_URL, _DATA_CITATIONS
    eng = _engine_citations()
    assert set(eng) == set(_DATA_CITATIONS) and len(eng) == 4
    for doi, txt in eng.items():
        assert _DATA_CITATIONS[doi] == txt, doi
    study = {"label": "M50T", "created_utc": "2026-11-03T06:18:42Z", "criteria": {"rmse_mv": 20, "max_abs_mv": 50, "capacity_pct": 3},
             "holdout": {"n_samples": 10, "duration_s": 10, "soc0": 1}, "first_stage_passing": "S3",
             "stages": [{"stage": "S3", "data_used": "d", "model": "m", "rmse_mv": 9.0, "max_abs_mv": 20.0, "capacity_error_pct": 0.0, "pass": True}]}
    (tmp_path / "study.json").write_text(json.dumps(study), encoding="utf-8")
    role = {"10.5281/zenodo.7235858": "fitting data", "10.5281/zenodo.4032561": "LG M50 reference of the rule-4 decision only"}
    ds = [{"doi": d, "use": "u", "licence": "CC BY 4.0", "citation": eng[d][:-1] + f" ({r})."} for d, r in role.items()]
    (tmp_path / "provenance.json").write_text(json.dumps({"doi": "10.5281/zenodo.7235858", "datasets": ds}), encoding="utf-8")
    html = build_report(out=tmp_path / "r.html", identification=tmp_path / "study.json").read_text(encoding="utf-8")
    from markupsafe import escape                                            # what the template's autoescape writes
    for d in ds:
        assert f"<li>{escape(d['citation'])}</li>" in html                    # verbatim, nothing appended
    assert "Used for:" not in html and f'<a href="{CC_BY_4_URL}">' in html
    # an older provenance.json without citations: the engine string of the DOI, plus what it was used for
    (tmp_path / "provenance.json").write_text(json.dumps({"doi": "10.5281/zenodo.7235858", "datasets": [
        {"doi": "10.5281/zenodo.10637534", "use": "hold-outs H5-H12", "paper_doi": "10.1016/j.jpowsour.2024.234185"}]}), encoding="utf-8")
    html2 = build_report(out=tmp_path / "r2.html", identification=tmp_path / "study.json").read_text(encoding="utf-8")
    assert f"{escape(eng['10.5281/zenodo.10637534'])} Paper doi 10.1016/j.jpowsour.2024.234185. Used for: hold-outs H5-H12." in html2


def test_report_lists_only_stage_files_in_section_1c(tmp_path):
    """Reviewer finding (2026-11-03): m50t_spread.json matched m50t_s*.json and was shown as a stage SPREAD."""
    from bms_core.report.render import plant_validity_context
    pd = _plant_dir_v2(tmp_path / "plant", empty_s4=True)
    (pd / "m50t_spread.json").write_text(json.dumps({"n_cells": 25, "capacity_pct_std": 0.39, "source": "spread"}), encoding="utf-8")
    (pd / "m50t_s10.json").write_text((pd / "m50t_s3.json").read_text(encoding="utf-8").replace('"stage": "S3"', '"stage": "S10"'),
                                      encoding="utf-8")
    ctx = plant_validity_context(pd)
    assert [s["stage"] for s in ctx["stages"]] == ["S3", "S4", "S10"]
    html = build_report(out=tmp_path / "r.html", plant_dir=pd).read_text(encoding="utf-8")
    assert "Stage SPREAD" not in html and "m50t_spread.json" not in html and "Stage S10" in html


def test_report_shows_the_compiler_of_old_and_new_build_records(tmp_path):
    """Integration of the DUT builder (2026-11-06): build records of bms_core.dut_build carry the compiler as a dict
    {path, version, name, ...}; the run section shows its name, as it shows the string of an older record."""
    from bms_core.report.render import _compiler_text, _run_context

    assert _compiler_text({"path": "C:/x/cl.EXE", "version": "19.44.35215", "name": "MSVC cl 19.44.35215 (x64)"}) == "MSVC cl 19.44.35215 (x64)"
    assert _compiler_text({"version": "19.44.35215"}) == "19.44.35215"
    assert _compiler_text("cl 19.44 x64") == "cl 19.44 x64" and _compiler_text(None) == ""
    runs = []
    for k, (compiler, flags) in enumerate(((
            {"path": "C:/x/cl.EXE", "version": "19.44.35215", "name": "MSVC cl 19.44.35215 (x64)"}, "/W4 /WX /TC /O2 /fp:precise /LD"),
            ("cl 19.44.35215 x64", "/W4 /WX /TC /O2 /fp:precise"))):
        d = tmp_path / f"RUN-{k + 1}"
        d.mkdir()
        rec = {"run_id": d.name, "tier": "A", "created_utc": "2026-11-06T00:00:00+00:00",
               "scenario": {"id": f"SCN-{k}", "verifies": [], "expect": "trip", "faults": []},
               "dut": {"dll": "C:/b/bms_dut_v2.dll", "dll_sha256": "ab" * 32, "entry": "caller",
                       "build_record": {"status": "ok", "compiler": compiler, "flags": flags}},
               "harness": {"ts_s": 0.1}, "results": {"verdict": "PASS", "basis": ["assumed"], "checks": []}}
        (d / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
        runs.append(d)
    ctx = [_run_context(r, None)["dut"] for r in runs]
    assert [c["compiler"] for c in ctx] == ["MSVC cl 19.44.35215 (x64)", "cl 19.44.35215 x64"]
    html = build_report(out=tmp_path / "r.html", runs=runs, reqset=M50T).read_text(encoding="utf-8")
    assert "MSVC cl 19.44.35215 (x64) /W4 /WX /TC /O2 /fp:precise /LD" in html and "{&#39;path&#39;" not in html and "{'path'" not in html


def _covered_run(run_dir: Path) -> Path:
    """A closed-loop run folder with the coverage data a merge reads (the file's content is not read here)."""
    _tier_b_record(run_dir, "SCN-CL-COV-CHARGE-01", "PASS", {"designed_outcome_met": None},
                   [{"check_id": "CHK-TRIP-LATENCY", "req_id": "REQ-COV-TRIP-01", "verdict": "PASS", "reason_code": "OK"}])
    (run_dir / "coverage").mkdir()
    (run_dir / "coverage" / "coverage.cvt").write_bytes(b"cvt")
    return run_dir


def _union(path: Path, runs, n=None) -> Path:
    """coverage_union.json as bms_engine.merge_coverage writes it; one run is a string there, not a list."""
    cvts = [(Path(r) / "coverage" / "coverage.cvt").as_posix() for r in runs]
    path.write_text(json.dumps({"status": "ok", "runs": cvts[0] if len(cvts) == 1 else cvts, "n_runs": n or len(cvts),
                                "created_utc": "2026-11-21T12:05:04Z",
                                "files": {"file": "bms_protection_v2.c", "statement": {"executed": 70, "total": 89},
                                          "decision": {"executed": 42, "total": 56}, "condition": {"executed": 64, "total": 98},
                                          "mcdc": {"executed": 8, "total": 43}}}), encoding="utf-8")
    return path


def test_the_coverage_union_is_shown_only_for_the_runs_of_the_report(tmp_path):
    # the union is the coverage of the runs it merged: a report of other runs does not show it as theirs (2026-11-21:
    # a report of three runs showed the union of 22 others), and says why it shows the coverage per run only
    r1, r2, r3 = (_covered_run(tmp_path / f"RUN-{k}") for k in (1, 2, 3))
    both = _union(tmp_path / "union12.json", [r1, r2])
    html = build_report(out=tmp_path / "a.html", runs=[r1, r2], coverage_union=both).read_text(encoding="utf-8")
    assert "5b. Structural coverage of the DUT source (union over 2 closed-loop runs)" in html and "70/89" in html
    assert "not in this union" not in html
    # a run of the report that the union lacks is named in section 5b and in the limitations
    html = build_report(out=tmp_path / "b.html", runs=[r1, r2, r3], coverage_union=both).read_text(encoding="utf-8")
    assert "union over 2 closed-loop runs" in html
    assert "1 closed-loop run(s) of this report with coverage data are not in this union (section 6)" in html
    assert "1 closed-loop run(s) of this report with coverage data are not in that union" in html
    # a union that merged a run the report does not hold is not shown
    html = build_report(out=tmp_path / "c.html", runs=[r1], coverage_union=both).read_text(encoding="utf-8")
    assert "5b. Structural coverage" not in html and "70/89" not in html
    assert (f"Structural coverage of the DUT source is shown per closed-loop run only: the union of {both} was merged over "
            "other runs (1 of its 2 run(s) are not runs of this report)") in html
    # one merged run (a string in the file) and a union that lists no run
    one = _union(tmp_path / "union1.json", [r1])
    assert "union over 1 closed-loop runs" in build_report(out=tmp_path / "d.html", runs=[r1], coverage_union=one).read_text(encoding="utf-8")
    bare = tmp_path / "bare.json"
    bare.write_text(json.dumps({**json.loads(one.read_text(encoding="utf-8")), "runs": []}), encoding="utf-8")
    html = build_report(out=tmp_path / "e.html", runs=[r1], coverage_union=bare).read_text(encoding="utf-8")
    assert "5b. Structural coverage" not in html and "does not list the runs it merged" in html


def test_the_report_command_takes_a_coverage_union(tmp_path, capsys):
    from bms_core.cli import main
    r1 = _covered_run(tmp_path / "RUN-1")
    (tmp_path / "cov").mkdir()
    union = _union(tmp_path / "cov" / "coverage_union.json", [r1])
    assert main(["report", "--run", str(r1), "--coverage-union", str(union), "--out", str(tmp_path / "r.html")]) == 0
    capsys.readouterr()
    assert "union over 1 closed-loop runs" in (tmp_path / "r.html").read_text(encoding="utf-8")
