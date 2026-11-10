"""tools/regression/compare_suites.py on small synthetic suites and run records.

The comparator is the regression gate of the safety work: a fresh suite or run must give the same evidence as the
baseline, result by result (matched by requirement set id, scenario id and scenario sha256), with every field of
every check compared. created_utc and the applicability rule text are ignored; a key that appears on one side only is
a difference unless an explicit --allow-key pattern covers it. Exit codes: 0 identical, 1 different, 2 usage error.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "regression" / "compare_suites.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("compare_suites", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _load_tool()


def _check(check_id, req_id, verdict="PASS", reason_code="OK", **measured):
    return {"check_id": check_id, "req_id": req_id, "verdict": verdict, "expected": {"trip_tick": [59, 59]},
            "measured": measured or {"trip_tick": 59}, "tolerance": {"latency_ticks": 0}, "reason_code": reason_code,
            "reason": "", "evidence": [], "basis": "assumed"}


def _result(sid, sha, checks, verdict="PASS"):
    return {"scenario_id": sid, "family": "THR", "variant": "AT", "verifies": ["REQ-COV-TRIP-01"], "expect": "trip",
            "verdict": verdict, "ticks": 100,
            "reason_codes": sorted({c["reason_code"] for c in checks if c["reason_code"] != "OK"}),
            "checks": checks, "scenario_sha256": sha, "run_id": ""}


def _suite():
    return {"created_utc": "2026-11-09T09:00:00+00:00", "dut_dll": "C:/x/build/dut_v2/bms_dut_v2.dll",
            "dut_dll_sha256": "af" * 32, "dut_entry": "caller", "reqset_id": "REQSET-X", "reqset_sha256": "0b" * 32,
            "counts": {"PASS": 2}, "by_family": {"THR": {"PASS": 2}},
            "traceability": {"REQ-COV-TRIP-01": {"PASS": 2, "FAIL": 0, "INCONCLUSIVE": 0}},
            "traceability_basis": "per requirement",
            "results": [_result("SCN-A", "a" * 64, [_check("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01"),
                                                    _check("CHK-FAULTMASK", "REQ-COV-TRIP-01")]),
                        _result("SCN-B", "b" * 64, [_check("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01")])],
            "dut_check": {"dll": "C:/x/build/dut_v2/bms_dut_v2.dll", "dll_sha256": "af" * 32, "interface": "v2",
                          "loaded_path": "C:/Temp/cache/a.dll", "build_record_path": "C:/x/build/dut_v2/build_record.json",
                          "build_record_status": "ok", "build_record": {"created_utc": "2026-11-09T08:14:31+00:00",
                                                                        "dll": "C:/x/build/dut_v2/bms_dut_v2.dll"},
                          "problem": None, "worker_restarts": 0},
            "run_conditions": {"tier": "A", "ns": 3, "np": 4, "temperature_c": 25.0},
            "applicability": {"rule": "a verified requirement is judged only when ...", "not_applicable": [],
                              "requirements": {"REQ-COV-TRIP-01": {"applicable": True}}}}


def _write(tmp_path: Path, name: str, obj) -> Path:
    p = tmp_path / name / "suite_result.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    return p


def _run(argv) -> int:
    return cs.main([str(a) for a in argv])


# ----------------------------------------------------------------------------- suites
def test_identical_suites_exit_0(tmp_path, capsys):
    a, b = _write(tmp_path, "a", _suite()), _write(tmp_path, "b", _suite())
    assert _run([a, b]) == 0
    assert "IDENTICAL" in capsys.readouterr().out
    assert _run([a.parent, b.parent]) == 0                     # a folder holding suite_result.json works too


def test_one_changed_check_field_exits_1_and_names_the_check(tmp_path):
    new = _suite()
    new["results"][0]["checks"][1]["measured"] = {"fault_mask_at_trip": 4}
    a, b = _write(tmp_path, "a", _suite()), _write(tmp_path, "b", new)
    out = tmp_path / "diff.json"
    assert _run([a, b, "--out", out]) == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert not rep["identical"] and rep["counts"]["differing"] == 1
    (res,) = rep["results"]
    assert res["key"] == ["REQSET-X", "SCN-A", "a" * 64]
    assert {d["check"] for d in res["differences"]} == {"CHK-FAULTMASK REQ-COV-TRIP-01"}
    assert {d["path"] for d in res["differences"]} >= {"results[].checks[].measured.trip_tick",
                                                       "results[].checks[].measured.fault_mask_at_trip"}


@pytest.mark.parametrize("field, value", [("reason", "changed text"), ("basis", "approved"), ("tolerance", None),
                                          ("evidence", ["x"]), ("expected", {"trip_tick": [58, 59]})])
def test_every_field_of_every_check_counts(tmp_path, field, value):
    new = _suite()
    new["results"][1]["checks"][0][field] = value
    assert _run([_write(tmp_path, "a", _suite()), _write(tmp_path, "b", new)]) == 1


def test_a_changed_verdict_reports_both_verdicts_and_reason_codes(tmp_path):
    new = _suite()
    new["results"][1]["checks"][0].update(verdict="FAIL", reason_code="LATE_TRIP")
    new["results"][1].update(verdict="FAIL", reason_codes=["LATE_TRIP"])
    rep = cs.compare_suites(_suite(), new)
    (res,) = rep["results"]
    assert res["verdict"] == {"base": "PASS", "new": "FAIL"}
    assert res["reason_codes"] == {"base": [], "new": ["LATE_TRIP"]}


def test_created_utc_paths_and_the_applicability_rule_are_ignored(tmp_path):
    new = _suite()
    new["created_utc"] = "2026-11-10T10:00:00+00:00"
    new["applicability"]["rule"] = "the 1.1 rule text (half-open ranges)"
    new["dut_dll"] = "D:/elsewhere/bms_dut_v2.dll"
    new["dut_check"].update(dll="D:/elsewhere/bms_dut_v2.dll", loaded_path="D:/Temp/b.dll",
                            build_record_path="D:/elsewhere/build_record.json",
                            build_record={"created_utc": "2026-11-10T08:00:00+00:00", "dll": "D:/elsewhere/x.dll"})
    assert _run([_write(tmp_path, "a", _suite()), _write(tmp_path, "b", new)]) == 0


def test_the_dut_identity_and_the_requirement_set_hash_still_count(tmp_path):
    for change in ({"dut_dll_sha256": "ff" * 32}, {"reqset_sha256": "11" * 32}):
        new = _suite()
        new.update(change)
        assert cs.compare_suites(_suite(), new)["top_level"], change


def test_a_key_on_one_side_only_is_a_difference_unless_allowed(tmp_path):
    new = _suite()
    new["settings"] = {"sha256": "c" * 64}                       # a new optional block (only with new inputs)
    new["results"][0]["tier"] = "tier1"
    a, b = _write(tmp_path, "a", _suite()), _write(tmp_path, "b", new)
    assert _run([a, b]) == 1
    rep = cs.compare_suites(_suite(), new)
    kinds = {(d["path"], d["kind"]) for d in rep["top_level"]} | {(d["path"], d["kind"]) for r in rep["results"]
                                                                   for d in r["differences"]}
    assert kinds == {("settings", "key_only_in_new"), ("results[].tier", "key_only_in_new")}
    assert _run([a, b, "--allow-key", "settings", "--allow-key", "results[].tier"]) == 0
    rep = cs.compare_suites(_suite(), new, allow_keys=["settings", "results[].tier"])
    assert rep["identical"] and len(rep["allowed"]) == 2
    old = _suite()                                               # removed on the new side: also a difference
    del old["run_conditions"]
    assert cs.compare_suites(_suite(), old)["top_level"][0]["kind"] == "key_only_in_base"


def test_results_are_matched_by_evidence_key_not_by_position(tmp_path):
    new = _suite()
    new["results"].reverse()
    assert _run([_write(tmp_path, "a", _suite()), _write(tmp_path, "b", new)]) == 0
    # the same scenario id with other content (another sha256) is another piece of evidence
    new = _suite()
    new["results"][1]["scenario_sha256"] = "c" * 64
    rep = cs.compare_suites(_suite(), new)
    assert rep["only_in_base"] == ["REQSET-X / SCN-B / bbbbbbbbbbbb"] and rep["only_in_new"] == ["REQSET-X / SCN-B / cccccccccccc"]
    # and a suite of another requirement set matches nothing
    other = _suite()
    other["reqset_id"] = "REQSET-Y"
    assert cs.compare_suites(_suite(), other)["counts"]["matched"] == 0


def test_added_removed_and_reordered_checks_are_reported(tmp_path):
    new = _suite()
    checks = new["results"][0]["checks"]
    checks.append(_check("CHK-TRACE-REFMODEL", "REQ-COV-TRIP-01"))
    rep = cs.compare_suites(_suite(), new)
    assert [d["kind"] for d in rep["results"][0]["differences"]] == ["check_only_in_new"]
    new = _suite()
    new["results"][0]["checks"].reverse()
    rep = cs.compare_suites(_suite(), new)
    assert [d["kind"] for d in rep["results"][0]["differences"]] == ["check_order"]
    new = _suite()
    del new["results"][0]["checks"][0]
    rep = cs.compare_suites(_suite(), new)
    assert "check_only_in_base" in [d["kind"] for d in rep["results"][0]["differences"]]


def test_nan_equals_nan_and_types_matter():
    a, b = _suite(), _suite()
    a["results"][0]["checks"][0]["measured"] = {"v": float("nan")}
    b["results"][0]["checks"][0]["measured"] = {"v": float("nan")}
    assert cs.compare_suites(a, b)["identical"]
    b["results"][0]["checks"][0]["measured"] = {"v": True}
    a["results"][0]["checks"][0]["measured"] = {"v": 1}
    assert not cs.compare_suites(a, b)["identical"]


def test_usage_errors_exit_2(tmp_path, capsys):
    good = _write(tmp_path, "a", _suite())
    assert _run([tmp_path / "missing.json", good]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert _run([bad, good]) == 2
    notsuite = tmp_path / "list.json"
    notsuite.write_text(json.dumps({"counts": {}}), encoding="utf-8")
    assert _run([notsuite, good]) == 2
    assert _run([good]) == 2                                    # argparse: missing argument
    assert _run([good, good, "--runs"]) == 2                    # no run records there
    capsys.readouterr()


def test_the_script_runs_on_its_own(tmp_path):
    a, b = _write(tmp_path, "a", _suite()), _write(tmp_path, "b", _suite())
    res = subprocess.run([sys.executable, "-P", str(TOOL), str(a), str(b)], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0 and "IDENTICAL" in res.stdout, res.stdout + res.stderr


# ----------------------------------------------------------------------------- run records (--runs)
def _record(run_id, sid="SCN-CL-COV-CHARGE-01", sha="e" * 64, verdict="PASS"):
    return {"run_id": run_id, "created_utc": f"2026-11-0{run_id[-1]}T07:44:56+00:00", "tier": "B",
            "scenario": {"id": sid, "version": "1.0.0", "sha256": sha, "verifies": ["REQ-COV-TRIP-01"]},
            "reqset": {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": "0b" * 32},
            "engine": {"wall_s": 56.8 if run_id.endswith("1") else 9.1, "env": {"host": "A"}},
            "harness": {"bms_core": "0.1.0"},
            "results": {"verdict": verdict, "basis": ["assumed"],
                        "checks": [_check("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01"), _check("CHK-PHYS-CUTOFF", "REQ-COV-TRIP-01")],
                        "plant_envelope": {"status": "outside", "summary": "outside (S5)"},
                        "applicability": {"rule": "old rule text", "not_applicable": []},
                        "designed_outcome_met": None},
            "artifacts": {"job": "job.json"}}


def _runs(tmp_path: Path, name: str, recs) -> Path:
    folder = tmp_path / name
    for r in recs:
        f = folder / r["run_id"] / "run_record.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(r, indent=1), encoding="utf-8")
    return folder


def test_runs_with_new_ids_times_and_engine_facts_are_identical(tmp_path):
    base = _runs(tmp_path, "a", [_record("RUN-20261103-0001"), _record("RUN-20261103-0002", sid="SCN-CL-OCD-STEP-01")])
    new_recs = [_record("RUN-20261109-0005"), _record("RUN-20261109-0006", sid="SCN-CL-OCD-STEP-01")]
    new_recs[0]["results"]["applicability"]["rule"] = "new rule text"
    new = _runs(tmp_path, "b", new_recs)
    assert _run([base, new, "--runs"]) == 0
    assert _run([base / "RUN-20261103-0001", new / "RUN-20261109-0005", "--runs"]) == 0      # one run folder each


def test_runs_a_changed_check_or_a_new_results_key_is_a_difference(tmp_path):
    base = _runs(tmp_path, "a", [_record("RUN-20261103-0001")])
    rec = _record("RUN-20261109-0001")
    rec["results"]["checks"][1]["verdict"] = "INCONCLUSIVE"
    assert _run([base, _runs(tmp_path, "b", [rec]), "--runs"]) == 1
    rec = _record("RUN-20261109-0002")
    rec["results"]["setting_checks"] = [_check("CHK-SETTING-ENVELOPE", "REQ-COV-TRIP-01", "FAIL", "SETTING_OUTSIDE_ENVELOPE")]
    rec["settings"] = {"sha256": "d" * 64}
    new = _runs(tmp_path, "c", [rec])
    out = tmp_path / "d.json"
    assert _run([base, new, "--runs", "--out", out]) == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert {d["path"] for d in rep["top_level"]} == {"settings"}
    assert {d["path"] for d in rep["results"][0]["differences"]} == {"results.setting_checks"}
    assert _run([base, new, "--runs", "--allow-key", "settings", "--allow-key", "results.setting_checks"]) == 0


def test_runs_matched_by_reqset_scenario_and_scenario_sha(tmp_path):
    base = _runs(tmp_path, "a", [_record("RUN-20261103-0001")])
    new = _runs(tmp_path, "b", [_record("RUN-20261109-0001", sha="f" * 64)])
    rep = cs.compare_runs(cs.load_runs(base)[1], cs.load_runs(new)[1])
    assert rep["counts"]["matched"] == 0 and rep["counts"]["only_in_base"] == rep["counts"]["only_in_new"] == 1


def test_the_baseline_suite_shape_round_trips(tmp_path):
    """A suite compared with a deep copy of itself is identical, whatever its optional keys."""
    s = _suite()
    s["tier"] = "tier2"
    s["profile"] = {"role": "tier2_safety_calibration_profile", "label": "x"}
    assert cs.compare_suites(s, copy.deepcopy(s))["identical"]
