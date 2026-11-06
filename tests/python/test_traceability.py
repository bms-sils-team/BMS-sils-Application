"""Per-requirement traceability (bms_core/evidence/trace.py): a requirement's verdict in a scenario aggregates only
the checks whose req_id names it, in suite_result.json (SuiteResult.traceability) and in the report, which
recomputes it from the stored checks so that suite files written before this rule render per requirement too."""

from __future__ import annotations

import json
from pathlib import Path

from bms_core.evidence.suite import ScenarioResult, SuiteResult
from bms_core.evidence.trace import named_requirements, requirement_verdicts, traceability_matrix
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.report import build_report
from bms_core.report import render

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
TRIP, SAFE = "REQ-COV-TRIP-01", "REQ-COV-SAFE-01"


def _chk(check_id, req_id, verdict, code="OK"):
    return {"check_id": check_id, "req_id": req_id, "verdict": verdict, "reason_code": code, "reason": "", "basis": "assumed"}


# trip checks PASS, the outcome bound gated INCONCLUSIVE by the plant validity gate (as SCN-CL-OCC-VALIDITY-DEMO-01 / SCN-COV-CL-301)
MIXED = [_chk("CHK-TRIP-LATENCY", TRIP, PASS), _chk("CHK-FET-CHARGE_ENABLE-DURING", TRIP, PASS), _chk("CHK-PHYS-CUTOFF", TRIP, PASS),
         _chk("CHK-TRACE-REFMODEL", TRIP, PASS), _chk("CHK-OUTCOME-BOUND", SAFE, INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY"),
         _chk("CHK-PLANT-VALIDITY", SAFE, INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY")]


def _result(sid, verifies, checks, verdict):
    return ScenarioResult(scenario_id=sid, family="CL", variant="X", verifies=list(verifies), expect="trip", verdict=verdict,
                          ticks=100, reason_codes=sorted({c["reason_code"] for c in checks if c["reason_code"] != "OK"}),
                          checks=list(checks), scenario_sha256="0" * 64)


def test_trip_requirement_passes_while_the_gated_outcome_is_inconclusive():
    sr = SuiteResult(created_utc="x", dut_dll="d", dut_dll_sha256="", reqset_id="R", reqset_sha256="")
    sr.results.append(_result("SCN-MIXED", [TRIP, SAFE], MIXED, INCONCLUSIVE))
    sr.results.append(_result("SCN-TRIP", [TRIP], MIXED[:4], PASS))
    tr = sr.traceability()
    assert {k: tr[TRIP][k] for k in (PASS, FAIL, INCONCLUSIVE)} == {PASS: 2, FAIL: 0, INCONCLUSIVE: 0}
    assert {k: tr[SAFE][k] for k in (PASS, FAIL, INCONCLUSIVE)} == {PASS: 0, FAIL: 0, INCONCLUSIVE: 1}
    assert tr[TRIP]["scenarios"] == ["SCN-MIXED", "SCN-TRIP"] and tr[SAFE]["scenarios"] == ["SCN-MIXED"]
    assert tr[TRIP]["not_assessed"] == tr[SAFE]["not_assessed"] == 0
    assert {b["scenario"]: b["verdict"] for b in tr[TRIP]["by_scenario"]} == {"SCN-MIXED": PASS, "SCN-TRIP": PASS}
    d = sr.to_dict()                                      # the scenario verdict itself is unchanged
    assert d["counts"] == {INCONCLUSIVE: 1, PASS: 1} and d["traceability"] == tr and "per requirement" in d["traceability_basis"]
    assert set(tr[TRIP]) >= {PASS, FAIL, INCONCLUSIVE, "scenarios"}         # the keys old readers use are kept


def test_comma_separated_req_id_applies_to_every_named_requirement():
    assert named_requirements(" REQ-A, REQ-B ,REQ-A,") == ["REQ-A", "REQ-B"] and named_requirements(None) == []
    assert named_requirements(["REQ-A", " REQ-B"]) == ["REQ-A", "REQ-B"]
    engine = [_chk("CHK-ENGINE", f"{TRIP},{SAFE}", INCONCLUSIVE, "SIMULATION_ERROR")]
    verified, observed = requirement_verdicts([TRIP, SAFE], engine)
    assert verified == {TRIP: {"verdict": INCONCLUSIVE, "assessed": True, "n_checks": 1},
                        SAFE: {"verdict": INCONCLUSIVE, "assessed": True, "n_checks": 1}} and observed == {}
    # a reference-trace mismatch names every trip requirement of the scenario: all of them FAIL
    trace_fail = MIXED[:3] + [_chk("CHK-TRACE-REFMODEL", f"{TRIP}, REQ-OCC-TRIP-01", FAIL, "TRACE_MISMATCH")]
    verified, _ = requirement_verdicts([TRIP, "REQ-OCC-TRIP-01"], trace_fail)
    assert verified[TRIP]["verdict"] == FAIL and verified["REQ-OCC-TRIP-01"]["verdict"] == FAIL
    # CHK-PLANT-VALIDITY names every outcome requirement of the run
    gate = [_chk("CHK-PLANT-VALIDITY", f"{SAFE},REQ-CUV-SAFE-01", PASS)]
    tm = traceability_matrix([{"scenario_id": "S", "verifies": [SAFE, "REQ-CUV-SAFE-01"], "checks": gate, "verdict": PASS}])
    assert tm[SAFE][PASS] == tm["REQ-CUV-SAFE-01"][PASS] == 1


def test_a_requirement_no_check_names_is_not_assessed():
    checks = [_chk("CHK-TRIP-LATENCY", TRIP, PASS)]
    tm = traceability_matrix([_result("SCN-1", [TRIP, SAFE], checks, PASS)])
    assert tm[TRIP][PASS] == 1 and tm[TRIP]["not_assessed"] == 0
    assert tm[SAFE][INCONCLUSIVE] == 1 and tm[SAFE][PASS] == 0
    assert tm[SAFE]["not_assessed"] == 1 and tm[SAFE]["not_assessed_scenarios"] == ["SCN-1"]
    assert tm[SAFE]["by_scenario"] == [{"scenario": "SCN-1", "verdict": INCONCLUSIVE, "assessed": False, "basis": "checks"}]


def test_observations_scenario_verdict_fallback_and_unknown_verdicts():
    # REQ-FS-AFTER-01 is named by an observation check of a scenario that does not verify it: recorded, never counted
    obs = [_chk("CHK-FS-ON-INVALID", "REQ-FS-INPUT-01", PASS), _chk("CHK-FS-AFTER", "REQ-FS-AFTER-01", INCONCLUSIVE, "REQ_UNDEFINED")]
    tm = traceability_matrix([_result("SCN-FS", ["REQ-FS-INPUT-01"], obs, INCONCLUSIVE)])
    assert tm["REQ-FS-INPUT-01"][PASS] == 1 and tm["REQ-FS-INPUT-01"][INCONCLUSIVE] == 0
    assert {tm["REQ-FS-AFTER-01"][v] for v in (PASS, FAIL, INCONCLUSIVE)} == {0}
    assert tm["REQ-FS-AFTER-01"]["observed"][INCONCLUSIVE] == 1 and tm["REQ-FS-AFTER-01"]["observed_scenarios"] == ["SCN-FS"]
    # no checks recorded (None or []): the scenario verdict is the only evidence there is
    tm = traceability_matrix([{"scenario_id": "A", "verifies": [TRIP], "checks": None, "verdict": FAIL},
                              {"scenario_id": "B", "verifies": TRIP, "checks": [], "verdict": PASS}])
    assert tm[TRIP][FAIL] == 1 and tm[TRIP][PASS] == 1 and tm[TRIP]["scenario_verdict_used"] == 2
    # a verdict other than PASS / FAIL / INCONCLUSIVE is not evidence for PASS; a single check dict is accepted
    tm = traceability_matrix([{"scenario_id": "C", "verifies": [TRIP], "checks": _chk("CHK-X", TRIP, "ERROR"), "verdict": "?"}])
    assert tm[TRIP][INCONCLUSIVE] == 1 and tm[TRIP]["not_assessed"] == 0


def test_checks_that_name_no_requirement_fall_back_to_the_scenario_verdict(tmp_path):
    """A hand-written or foreign file whose checks carry no req_id: nothing can be attributed per requirement, so the
    scenario verdict is used (not 'not assessed'), and the report keeps the stored matrix of such a suite file."""
    no_req = [{"check_id": "CHK-TRIP-LATENCY", "verdict": PASS}, {"check_id": "CHK-X", "req_id": " ", "verdict": FAIL}]
    tm = traceability_matrix([{"scenario_id": "A", "verifies": [TRIP, SAFE], "checks": no_req, "verdict": FAIL}])
    for rid in (TRIP, SAFE):
        assert (tm[rid][FAIL], tm[rid][INCONCLUSIVE], tm[rid]["not_assessed"], tm[rid]["scenario_verdict_used"]) == (1, 0, 0, 1)
        assert tm[rid]["by_scenario"][0]["basis"] == "scenario verdict (no check names a requirement)"
    suite = _old_suite_file(tmp_path / "noreq")
    d = json.loads(suite.read_text(encoding="utf-8"))
    for r in d["results"]:
        for c in r["checks"]:
            c.pop("req_id")
    suite.write_text(json.dumps(d), encoding="utf-8")
    ctx = render._suite_context(suite)
    assert ctx["trace_from_checks"] is False
    occ = _row(render._traceability(render.reqset_context(M50T), [ctx], []), "REQ-OCC-TRIP-01")
    assert (occ[PASS], occ[INCONCLUSIVE], occ["not_assessed"]) == (1, 1, 0)          # the stored matrix, as written


def _old_suite_file(path: Path, *, with_checks: bool = True) -> Path:
    """A suite_result.json as written before the per-requirement rule: the stored traceability gives every verified
    requirement the scenario verdict; no traceability_basis, no not_assessed."""
    res = [{"scenario_id": "SCN-CL-OCC-VALIDITY-DEMO-01", "family": "CL", "variant": "OCC-VALIDITY-DEMO",
            "verifies": ["REQ-OCC-TRIP-01", SAFE], "expect": "out_of_validity", "verdict": INCONCLUSIVE, "ticks": 60,
            "reason_codes": ["PLANT_OUT_OF_VALIDITY"], "scenario_sha256": "a" * 64,
            "checks": [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS), _chk("CHK-TRACE-REFMODEL", "REQ-OCC-TRIP-01", PASS),
                       _chk("CHK-OUTCOME-BOUND", SAFE, INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY"),
                       _chk("CHK-PLANT-VALIDITY", SAFE, INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY")] if with_checks else []},
           {"scenario_id": "SCN-CL-OCC-STEP-01", "family": "CL", "variant": "OCC-STEP", "verifies": ["REQ-OCC-TRIP-01"],
            "expect": "trip", "verdict": PASS, "ticks": 100, "reason_codes": [], "scenario_sha256": "b" * 64,
            "checks": [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)] if with_checks else []}]
    d = {"created_utc": "2026-11-02T01:35:00+00:00", "dut_dll": "dut/x.c", "dut_dll_sha256": "ab" * 32, "dut_entry": "bms_dut_step_v2",
         "reqset_id": "REQSET-M50T-3S4P-V0", "reqset_sha256": "cd" * 32, "counts": {PASS: 1, INCONCLUSIVE: 1},
         "by_family": {"CL": {PASS: 1, INCONCLUSIVE: 1}}, "results": res,
         "traceability": {"REQ-OCC-TRIP-01": {PASS: 1, FAIL: 0, INCONCLUSIVE: 1,
                                              "scenarios": ["SCN-CL-OCC-STEP-01", "SCN-CL-OCC-VALIDITY-DEMO-01"]},
                          SAFE: {PASS: 0, FAIL: 0, INCONCLUSIVE: 1, "scenarios": ["SCN-CL-OCC-VALIDITY-DEMO-01"]}}}
    path.mkdir(parents=True, exist_ok=True)
    (path / "suite_result.json").write_text(json.dumps(d), encoding="utf-8")
    return path / "suite_result.json"


def _row(trace: list, rid: str) -> dict:
    return next(t for t in trace if t["id"] == rid)


def test_old_format_suite_file_renders_per_requirement(tmp_path):
    suite = _old_suite_file(tmp_path / "old")
    rs_ctx = render.reqset_context(M50T)
    trace = render._traceability(rs_ctx, [render._suite_context(suite)], [])
    occ, safe = _row(trace, "REQ-OCC-TRIP-01"), _row(trace, SAFE)
    assert (occ["state"], occ[PASS], occ[INCONCLUSIVE], occ["n"]) == ("PASS", 2, 0, 2)          # stored: 1 PASS, 1 INCONCLUSIVE
    assert (safe["state"], safe[INCONCLUSIVE], safe["not_assessed"]) == ("INCONCLUSIVE", 1, 0)
    assert occ["scenarios"] == "SCN-CL-OCC-STEP-01 (PASS), SCN-CL-OCC-VALIDITY-DEMO-01 (PASS)"
    html = build_report(out=tmp_path / "r.html", suites=[suite], reqset=M50T).read_text(encoding="utf-8")
    assert "<td class=\"num\">2</td><td class=\"num\">0</td><td class=\"num\">0</td><td class=\"num\">0</td>" in html  # REQ-OCC row
    assert "SCN-CL-OCC-STEP-01 (PASS), SCN-CL-OCC-VALIDITY-DEMO-01 (PASS)" in html and "not assessed" in html
    # without any stored checks the stored (scenario-verdict) matrix is the only evidence and is shown as stored
    bare = _old_suite_file(tmp_path / "bare", with_checks=False)
    trace = render._traceability(rs_ctx, [render._suite_context(bare)], [])
    assert (_row(trace, "REQ-OCC-TRIP-01")[PASS], _row(trace, "REQ-OCC-TRIP-01")[INCONCLUSIVE]) == (1, 1)
    assert _row(trace, "REQ-OCC-TRIP-01")["scenarios"] == "SCN-CL-OCC-STEP-01, SCN-CL-OCC-VALIDITY-DEMO-01"


def _run(run_dir: Path, sid: str, sha: str, verifies: list, checks: list, verdict: str) -> Path:
    run_dir.mkdir(parents=True)
    rec = {"run_id": run_dir.name, "created_utc": "2026-11-02T00:00:00+00:00", "tier": "B",
           "scenario": {"id": sid, "sha256": sha, "expect": "trip", "verifies": verifies, "pack": {}, "stimulus": {}, "faults": []},
           "reqset": {}, "dut": {"entry": "bms_dut_step_v2", "sources": ["dut/x.c"], "sources_sha256": "ab" * 32},
           "engine": {"engine_status": "ok", "cell_stage": "S5", "ticks": 100}, "harness": {"ts_s": 0.1},
           "results": {"verdict": verdict, "basis": ["assumed"], "checks": checks}}
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def test_runs_counted_by_a_loaded_suite_are_not_counted_twice(tmp_path):
    suite = _old_suite_file(tmp_path / "suite")
    same = _run(tmp_path / "RUN-1", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"], [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS)
    other = _run(tmp_path / "RUN-2", "SCN-CL-OCC-STEP-01", "e" * 64, ["REQ-OCC-TRIP-01"],
                 [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", FAIL, "LATE_TRIP")], FAIL)
    # a Tier A run record (tier A, DLL DUT) is read the same way
    tier_a = _run(tmp_path / "RUN-3", "SCN-COV-THR-AT-01", "f" * 64, [TRIP, "REQ-FS-INPUT-01"], [_chk("CHK-TRIP-LATENCY", TRIP, PASS)], INCONCLUSIVE)
    rec = json.loads((tier_a / "run_record.json").read_text(encoding="utf-8"))
    rec["tier"] = "A"
    (tier_a / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    html = build_report(out=tmp_path / "r.html", suites=[suite], runs=[same, other, tier_a], reqset=M50T).read_text(encoding="utf-8")
    sc = [render._suite_context(suite)]
    rc = [render._run_context(p, None) for p in (same, other, tier_a)]
    for r in rc:
        r["counted_by_suite"] = render._counted_by_suite(r, sc)
    assert [r["counted_by_suite"] for r in rc] == [True, False, False]     # same id and sha: the suite's own execution
    trace = render._traceability(None, sc, rc)
    occ = _row(trace, "REQ-OCC-TRIP-01")
    assert (occ[PASS], occ[FAIL], occ["state"]) == (2, 1, "FAIL")          # suite 2 PASS + the other execution's FAIL
    assert (_row(trace, TRIP)[PASS], _row(trace, "REQ-FS-INPUT-01")["not_assessed"]) == (1, 1)
    assert "SCN-CL-OCC-STEP-01 (FAIL, PASS)" in occ["scenarios"]
    assert "not assessed" in _row(trace, "REQ-FS-INPUT-01")["scenarios"] and "4. Runs" in html


def _tile(html: str, label: str) -> int:
    """The number of a top tile of the report (PASS / FAIL / INCONCLUSIVE)."""
    import re
    m = re.search(r'<div class="n">(\d+)</div><div class="l">' + label + "</div>", html)
    assert m, label
    return int(m.group(1))


def _dut(run_dir: Path, sha: str) -> Path:
    rec = json.loads((run_dir / "run_record.json").read_text(encoding="utf-8"))
    rec["dut"]["sources_sha256"] = sha
    (run_dir / "run_record.json").write_text(json.dumps(rec), encoding="utf-8")
    return run_dir


def test_a_later_fail_of_a_suite_scenario_on_another_dut_is_counted(tmp_path):
    """Reviewer finding (2026-11-03, high): a suite file without run ids (written before 2026-11-03) and a later run of
    the same scenario (same scenario sha256) on another DUT that FAILs: the FAIL must reach the top tiles and the
    traceability. The suite's own execution (same DUT, same verdict) is still counted once."""
    suite = _old_suite_file(tmp_path / "suite")                            # OCC-STEP: sha b*64, PASS, DUT ab*32
    own = _run(tmp_path / "RUN-1", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"], [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS)
    fail_other_dut = _dut(_run(tmp_path / "RUN-2", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                               [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", FAIL, "LATE_TRIP")], FAIL), "0" * 64)
    # the same DUT but another verdict (e.g. an engine error, or a flaky DUT): never taken for the suite's execution
    err_same_dut = _run(tmp_path / "RUN-3", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                        [_chk("CHK-ENGINE", "REQ-OCC-TRIP-01", INCONCLUSIVE, "SIMULATION_ERROR")], INCONCLUSIVE)
    # the same verdict on another DUT is another execution too
    pass_other_dut = _dut(_run(tmp_path / "RUN-4", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                               [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS), "1" * 64)
    sc = [render._suite_context(suite)]
    assert sc[0]["dut_sha256"] == "ab" * 32 and all(e["run_id"] == "" for e in sc[0]["executions"])
    rc = [render._run_context(p, None) for p in (own, fail_other_dut, err_same_dut, pass_other_dut)]
    assert [render._counted_by_suite(r, sc) for r in rc] == [True, False, False, False]
    html = build_report(out=tmp_path / "r.html", suites=[suite], runs=[own, fail_other_dut, err_same_dut, pass_other_dut],
                        reqset=M50T).read_text(encoding="utf-8")
    assert (_tile(html, "PASS"), _tile(html, "FAIL"), _tile(html, "INCONCLUSIVE")) == (2, 1, 2)   # suite 1/0/1 + 3 runs
    for r in rc:
        r["counted_by_suite"] = render._counted_by_suite(r, sc)
    occ = _row(render._traceability(None, sc, rc), "REQ-OCC-TRIP-01")
    assert occ["state"] == "FAIL" and (occ[PASS], occ[FAIL], occ[INCONCLUSIVE]) == (3, 1, 1)


def _suite_with_run_ids(path: Path, dut: str = "ab" * 32) -> Path:
    """A Tier B suite_result.json as cmd_suite_b writes it from 2026-11-03 on: every result names its run folder."""
    p = _old_suite_file(path)
    d = json.loads(p.read_text(encoding="utf-8"))
    d["dut_dll_sha256"] = dut
    run_of = {"SCN-CL-OCC-STEP-01": "RUN-20261103-0001", "SCN-CL-OCC-VALIDITY-DEMO-01": "RUN-20261103-0002"}
    for r in d["results"]:
        r["run_id"] = run_of[r["scenario_id"]]
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def test_a_suite_with_run_ids_counts_only_its_own_executions(tmp_path):
    """Suite files that name their run folders: only those very runs are counted by the suite (same run id, scenario
    sha256 and verdict, same DUT); a later run of a suite scenario, identical or not, is another execution."""
    suite = _suite_with_run_ids(tmp_path / "suite")
    own = _run(tmp_path / "RUN-20261103-0001", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
               [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS)
    later_same = _run(tmp_path / "RUN-20261103-0003", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                      [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS)
    # a copy of the suite's run folder whose record was changed to FAIL (the record keeps the suite's run id)
    altered = _run(tmp_path / "copy" / "RUN-20261103-0001", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                   [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", FAIL, "LATE_TRIP")], FAIL)
    other_dut = _dut(_run(tmp_path / "dut2" / "RUN-20261103-0001", "SCN-CL-OCC-STEP-01", "b" * 64, ["REQ-OCC-TRIP-01"],
                          [_chk("CHK-TRIP-LATENCY", "REQ-OCC-TRIP-01", PASS)], PASS), "0" * 64)
    sc = [render._suite_context(suite)]
    assert sorted(e["run_id"] for e in sc[0]["executions"]) == ["RUN-20261103-0001", "RUN-20261103-0002"]
    rc = [render._run_context(p, None) for p in (own, later_same, altered, other_dut)]
    assert [render._counted_by_suite(r, sc) for r in rc] == [True, False, False, False]
    html = build_report(out=tmp_path / "r.html", suites=[suite], runs=[own, later_same, altered, other_dut],
                        reqset=M50T).read_text(encoding="utf-8")
    assert (_tile(html, "PASS"), _tile(html, "FAIL"), _tile(html, "INCONCLUSIVE")) == (3, 1, 1)
    assert "RUN-20261103-0001" in html                                      # the suite table names the run of each result


def test_a_fail_check_naming_no_verified_requirement_is_a_fail_of_every_verified_requirement():
    """Reviewer finding (2026-11-03, low): foreign or hand-made files could hide or lower a FAIL. A FAIL check that names
    no requirement the scenario verifies counts as FAIL for each of them; verdicts are read case-insensitively; semicolons
    and whitespace separate ids too."""
    A, B = TRIP, SAFE
    # (4) a FAIL without req_id next to a PASS naming A: A is FAIL, not PASS
    v, _ = requirement_verdicts([A], [_chk("CHK-X", "", FAIL, "X"), _chk("CHK-TRIP-LATENCY", A, PASS)])
    assert v[A] == {"verdict": FAIL, "assessed": True, "n_checks": 2, "unattributed_fail": 1}
    # (4c) an INCONCLUSIVE observation of X and a FAIL without req_id: A is FAIL (assessed), not "not assessed"
    v, obs = requirement_verdicts([A], [_chk("CHK-OBS", "REQ-X", INCONCLUSIVE, "R"), _chk("CHK-Y", None, FAIL, "Y")])
    assert v[A]["verdict"] == FAIL and v[A]["assessed"] and obs == {"REQ-X": INCONCLUSIVE}
    # (5) a FAIL naming only a requirement outside verifies: every verified requirement FAILs, X is an observed FAIL
    v, obs = requirement_verdicts([A, B], [_chk("CHK-TRIP-LATENCY", A, PASS), _chk("CHK-Z", "REQ-X", FAIL, "Z")])
    assert v[A]["verdict"] == v[B]["verdict"] == FAIL and obs == {"REQ-X": FAIL}
    # a FAIL naming a verified requirement is attributed to it only
    v, _ = requirement_verdicts([A, B], [_chk("CHK-TRIP-LATENCY", A, FAIL, "LATE"), _chk("CHK-OUTCOME-BOUND", B, PASS)])
    assert (v[A]["verdict"], v[B]["verdict"]) == (FAIL, PASS) and "unattributed_fail" not in v[B]
    # (1c) other separators; (6) lower-case verdicts
    assert named_requirements("REQ-A;REQ-B") == ["REQ-A", "REQ-B"] and named_requirements("REQ-A REQ-B; REQ-A") == ["REQ-A", "REQ-B"]
    v, _ = requirement_verdicts(["REQ-A", "REQ-B"], [_chk("CHK-X", "REQ-A;REQ-B", "fail", "X")])
    assert v["REQ-A"]["verdict"] == v["REQ-B"]["verdict"] == FAIL
    v, _ = requirement_verdicts([A], [_chk("CHK-X", A, " Pass ")])
    assert v[A]["verdict"] == PASS
    # the matrix: no check names a requirement, the scenario verdict says PASS, but a check FAILed -> FAIL
    tm = traceability_matrix([{"scenario_id": "S", "verifies": [A], "checks": [{"check_id": "CHK-X", "verdict": "FAIL"}], "verdict": PASS}])
    assert tm[A][FAIL] == 1 and tm[A]["by_scenario"][0]["basis"] == "unattributed FAIL (no check names a requirement)"
    tm = traceability_matrix([_result("S2", [A, B], [_chk("CHK-TRIP-LATENCY", A, PASS), _chk("CHK-Z", "", FAIL, "Z")], FAIL)])
    assert tm[A][FAIL] == tm[B][FAIL] == 1
    assert tm[B]["by_scenario"][0]["basis"].startswith("checks + unattributed FAIL")


def test_a_scenario_fail_without_a_fail_check_is_a_fail_of_every_verified_requirement():
    """A damaged or hand-edited file: the scenario is recorded as FAIL but every check that names a requirement passed
    (or is not a FAIL). The FAIL cannot be attributed, so each verified requirement is FAIL, never PASS or not assessed;
    files whose checks agree with their verdict are unchanged."""
    A, B = TRIP, SAFE
    tm = traceability_matrix([_result("S", [A, B], [_chk("CHK-TRIP-LATENCY", A, PASS)], "fail")])
    assert (tm[A][FAIL], tm[A][PASS], tm[B][FAIL], tm[B]["not_assessed"]) == (1, 0, 1, 0)
    assert tm[A]["by_scenario"][0]["basis"] == "unattributed FAIL (scenario verdict FAIL, no FAIL check)"
    # consistent files: a PASS scenario with passing checks, and a FAIL scenario whose FAIL check names A only
    tm = traceability_matrix([_result("S1", [A], [_chk("CHK-TRIP-LATENCY", A, PASS)], PASS),
                              _result("S2", [A, B], [_chk("CHK-TRIP-LATENCY", A, FAIL, "LATE"), _chk("CHK-OUTCOME-BOUND", B, PASS)], FAIL)])
    assert (tm[A][PASS], tm[A][FAIL], tm[B][PASS], tm[B][FAIL]) == (1, 1, 1, 0)
    assert {b["basis"] for b in tm[A]["by_scenario"] + tm[B]["by_scenario"]} == {"checks"}


def test_an_observed_fail_of_a_requirement_no_scenario_verifies_is_shown_as_fail(tmp_path):
    """The report row of a requirement that only appears as an observation with a FAIL says so, not NOT COVERED."""
    run = _run(tmp_path / "RUN-1", "SCN-1", "c" * 64, [TRIP], [_chk("CHK-TRIP-LATENCY", TRIP, PASS),
                                                              _chk("CHK-FS-AFTER", "REQ-FS-AFTER-01", FAIL, "X")], FAIL)
    trace = render._traceability(render.reqset_context(M50T), [], [render._run_context(run, None)])
    fs = _row(trace, "REQ-FS-AFTER-01")
    assert fs["state"] == "FAIL (observed)" and fs["badge"] == "FAIL" and fs["n"] == 0
    assert _row(trace, TRIP)["state"] == "FAIL"                                # the unattributed FAIL reaches the verified one
    assert _row(trace, "REQ-OT-TRIP-01")["state"] == "NOT COVERED"
    html = build_report(out=tmp_path / "r.html", runs=[run], reqset=M50T).read_text(encoding="utf-8")
    assert '<span class="badge FAIL">FAIL (observed)</span>' in html and '<span class="badge NOTCOVERED">NOT COVERED</span>' in html
