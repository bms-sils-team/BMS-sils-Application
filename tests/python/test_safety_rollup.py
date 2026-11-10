"""Evidence roll-up of the safety concept: bms_core/safety_rollup.py (design 8.2, 8.4 steps 4-6; design 9.5 test 5;
static rule SR-14; critique C12).

* Table-driven synthetic evidence (tests/fixtures/safety/evidence/rollup_cases.yaml) against the real concept and sets:
  a FAIL is never hidden ("evidence generated" with FAIL 3), the credited-only parent rule, related rows shown but not
  rolled up, the recovery scope excluded from SG-OVCH and shown under DEV-01, v2_profile capped at partial, an unbuilt
  new check missing, an INCONCLUSIVE-only row, a declared tier without evidence and a plant-gated INCONCLUSIVE partial,
  a DUT_* INCONCLUSIVE kept in the trip scope (generic checks), the early side only in the no-unintended-trip scope
  (LATE_TRIP / MISSED_TRIP not counted there), unbound evidence ignored with a finding, SETTINGS rows never evidence;
  a FAIL that a credited scope leaves out (a REC scenario, a recovery check, a late trip) counted in
  fail_outside_scope up to the goal, never in the verdicts or the status.
* SR-14: records of different sets never merge (shared scenario ids stay apart), one key with two verdicts and one
  scenario with two contents give findings, several DUT builds are reported and one can be selected, a run the suite
  already counts is read once.
* The parent rule of design 8.2 (n/a children ignored, all n/a gives n/a, all missing gives missing).
* Real evidence: the committed Tier A suite of the shipped v2 DLL (evidence/2026-11-06, read only), the 14 closed-loop
  runs of tests/fixtures/rejudge/closed_loop_3s4p (as suite results and as run records), and the Tier A suites of
  REQSET-M50T-3S4P-V0 and of the safety set run by this module with the built v2 DLL: no exception, statuses as design
  8.6 expects where evidence exists, only the four status words and the three verdict words, no percentages.
* Determinism: the same inputs give the same safety_evidence.json bytes apart from created_utc, whatever the order of
  the inputs; findings name paths relative to the root; reasons use plain words, not data keys; the timing fallback
  keeps an actuator delay of 0 ticks.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

from bms_core import safety as S
from bms_core import safety_rollup as R
from bms_core import safety_vocab as vocab

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "safety" / "evidence"
CASES = yaml.safe_load((FIX / "rollup_cases.yaml").read_text(encoding="utf-8"))
V0_ID, SAFETY_ID = "REQSET-M50T-3S4P-V0", "REQSET-M50T-3S4P-SAFETY-V0"
SHIPPED_A = ROOT / "evidence" / "2026-11-06" / "capability_check" / "_capcheck_k2" / "A_shipped" / "suite_result.json"
BAD_A = ROOT / "evidence" / "2026-11-06" / "capability_check" / "_capcheck_k2" / "A_bad" / "suite_result.json"
CL_SUITE = ROOT / "tests" / "fixtures" / "rejudge" / "closed_loop_3s4p" / "SUITE-B-20261103-164352" / "suite_result.json"
COND = {"ns": 3, "np": 4, "temperature_c": 25.0, "source": "declared on the command line"}   # as the CLI declares them


# ----------------------------------------------------------------------------------------------- fixtures and builders
@pytest.fixture(scope="module")
def cs():
    c = S.load_concept()
    return c, S.load_reqsets(c)


@pytest.fixture(scope="module")
def static(cs):
    return S.static_rules(*cs)


def _scenario_sha(sid: str, scenario: str, content: str = "") -> str:
    return hashlib.sha256(f"{sid}|{scenario}|{content}".encode("utf-8")).hexdigest()


def _check(spec: dict) -> dict:
    return {"check_id": spec["id"], "req_id": spec["req"], "verdict": spec["verdict"], "expected": spec.get("expected"),
            "measured": spec.get("measured"), "tolerance": None, "reason_code": spec.get("code", "OK"),
            "reason": "", "evidence": [], "basis": "assumed"}


def _result(sid: str, r: dict) -> dict:
    checks = [_check(x) for x in r.get("checks") or []]
    vs = {c["verdict"] for c in checks}
    verdict = r.get("verdict") or ("FAIL" if "FAIL" in vs else "INCONCLUSIVE" if "INCONCLUSIVE" in vs else "PASS")
    return {"scenario_id": r["scenario"], "family": r["family"], "variant": r["variant"], "verifies": list(r["verifies"]),
            "expect": r.get("expect", "trip"), "verdict": verdict, "ticks": 0,
            "reason_codes": sorted({c["reason_code"] for c in checks if c["reason_code"] != "OK"}), "checks": checks,
            "scenario_sha256": _scenario_sha(sid, r["scenario"], r.get("content", "")), "run_id": r.get("run_id", "")}


def _suite_doc(spec: dict, sets: dict) -> dict:
    sid = spec["reqset"]
    doc = {"created_utc": "2026-11-10T00:00:00+00:00", "dut_dll": "synthetic", "dut_dll_sha256": spec.get("dut_dll", ""),
           "dut_entry": "caller", "reqset_id": sid,
           "reqset_sha256": spec.get("reqset_sha256") or sets[sid].sha256,
           "results": [_result(sid, r) for r in spec["results"]]}
    if spec.get("tier"):
        doc["tier"] = spec["tier"]
    if spec.get("dut_source"):
        doc["dut_check"] = {"build_record": {"sources": [{"path": "dut.c", "sha256": spec["dut_source"]}]}}
    return doc


def _run_doc(suite: dict, scenario: str, run_id: str | None) -> dict:
    r = next(x for x in suite["results"] if x["scenario_id"] == scenario)
    return {"run_id": run_id or r["run_id"], "tier": "B",
            "scenario": {"id": r["scenario_id"], "sha256": r["scenario_sha256"], "verifies": r["verifies"],
                         "expect": r["expect"], "generator": {"family": r["family"], "variant": r["variant"]}},
            "reqset": {"id": suite["reqset_id"], "sha256": suite["reqset_sha256"]},
            "dut": {"sources_sha256": suite["dut_dll_sha256"]},
            "results": {"verdict": r["verdict"], "checks": copy.deepcopy(r["checks"])}}


def _write(doc: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return path


def _rows(result: dict) -> dict:
    out = {}
    for r in result["rows"]:
        out[f"{r['id']}@{r['scope']}" if r["type"] == "REQ" else r["id"]] = r
    return out


def _run_case(case: dict, tmp: Path, cs, static):
    c, sets = cs
    docs = {name: _suite_doc(CASES["suites"][name], sets) for name in case["suites"]}
    suites = [_write(doc, tmp / name / "suite_result.json") for name, doc in docs.items()]
    runs = []
    for i, r in enumerate(case.get("runs") or []):
        doc = _run_doc(docs[r["from"]] if r["from"] in docs else _suite_doc(CASES["suites"][r["from"]], sets),
                       r["scenario"], r.get("run_id"))
        runs.append(_write(doc, tmp / "runs" / f"{doc['run_id']}-{i}" / "run_record.json"))
    records, findings = R.read_evidence(suites, runs, root=tmp)
    return R.rollup(c, sets, records, findings=findings, static=static, dut_sha256=case.get("dut_sha256"), root=tmp,
                    created_utc="2026-11-10T00:00:00+00:00")


# ----------------------------------------------------------------------------------------------- design 9.5 test 5
@pytest.mark.parametrize("case", CASES["cases"], ids=[c["id"] for c in CASES["cases"]])
def test_rollup_table(case, tmp_path, cs, static):
    res = _run_case(case, tmp_path, cs, static)
    rows = _rows(res)
    exp = case["expect"]
    for rid, want in (exp.get("rows") or {}).items():
        assert rid in rows, rid
        row = rows[rid]
        if "status" in want:
            assert row["status"] == want["status"], (rid, row["status"], row["reasons"])
            assert row["status_ko"] == vocab.STATUS_KO[want["status"]]
        for k, v in (want.get("verdicts") or {}).items():
            assert row["verdicts"][k] == v, (rid, row["verdicts"])
        for text in want.get("reasons") or []:
            assert any(text in x for x in row["reasons"]), (rid, text, row["reasons"])
        if want.get("no_reasons"):
            assert row["reasons"] == [], (rid, row["reasons"])
        if "only_reasons" in want:
            assert row["reasons"] == want["only_reasons"], (rid, row["reasons"])
        if "fail_outside_scope" in want:
            assert row["fail_outside_scope"] == want["fail_outside_scope"], (rid, row.get("outside_scope"))
        if "outside_scenarios" in want:
            assert sorted(p["scenario_id"] for p in row["outside_scope"]) == want["outside_scenarios"], rid
    for dev, want in (exp.get("deviations") or {}).items():
        entry = next(g for g in res["matrices"]["G"] if g["id"] == dev)
        got = {k: sum(e["verdicts"][k] for e in entry["evidence"]) for k in R.VERDICT_KEYS}
        for k, v in want.items():
            assert got[k] == v, (dev, got)
    for f in exp.get("findings") or []:
        assert any(x["rule"] == f["rule"] and x["kind"] == f.get("kind", x["kind"]) and f["text"] in x["message"]
                   for x in res["findings"]), (f, [x for x in res["findings"] if x["rule"] == f["rule"]])
    for f in exp.get("no_findings") or []:
        assert not [x for x in res["findings"] if x["rule"] == f["rule"] and f["text"] in x["message"]], f
    for k, v in (exp.get("evidence") or {}).items():
        assert res["evidence"][k] == v, (k, res["evidence"])
    for gid, ids in (exp.get("related") or {}).items():
        a = next(x for x in res["matrices"]["A"] if x["id"] == gid)
        assert [x["id"] for x in a["related"]] == ids
        b = next(x for x in res["matrices"]["B"] if x["goal"] == gid)
        assert not {x["id"] for x in b["credited"]} & {x["id"] for x in b["related"]}
    _assert_words(res)


def _assert_words(res: dict) -> None:
    """Only the four status words and the three verdict words as statuses and verdicts; counts, no percentages."""
    for r in res["rows"]:
        assert r["status"] in vocab.STATUS_EN and r["status_ko"] == vocab.STATUS_KO[r["status"]], r["id"]
        assert set(r["verdicts"]) == set(R.VERDICT_KEYS) and all(isinstance(v, int) for v in r["verdicts"].values())
    for a in res["matrices"]["A"]:
        assert a["status"] in vocab.STATUS_EN
    for key, value in _walk(res):
        assert not re.search(r"(^|_)(percent|percentage|score|ratio)($|_)", str(key), re.I), key
        if key in ("status", "reachable", "status_now") and isinstance(value, str):
            assert value in vocab.STATUS_EN, (key, value)
    assert res["status_words"] == list(vocab.STATUS_EN) and res["verdict_words"] == list(vocab.VERDICTS)


def _walk(obj, key=None):
    yield key, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, key)


# ----------------------------------------------------------------------------------------------- parent rule, scopes
@pytest.mark.parametrize("children, status", [
    (["not applicable in SIL", "not applicable in SIL"], "not applicable in SIL"),
    ([], "not applicable in SIL"),
    (["missing", "not applicable in SIL", "missing"], "missing"),
    (["evidence generated", "not applicable in SIL"], "evidence generated"),
    (["evidence generated", "missing"], "partial"),
    (["partial", "evidence generated"], "partial"),
])
def test_parent_rule(children, status):
    assert R._parent_rule(children) == status


def _record(checks, family="THR", variant="AT", verifies=("REQ-X-TRIP-01",), verdict="PASS"):
    return R.EvidenceRecord(key=("REQSET-X", "SCN-1", "s"), reqset_sha256="x", tier="A", family=family, variant=variant,
                            verifies=list(verifies), verdict=verdict, checks=checks)


def test_scope_checks_follow_the_concept_scopes():
    chk = [_check({"id": i, "req": "REQ-X-TRIP-01", "verdict": "PASS"}) for i in
           ("CHK-TRIP-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-RECOVERY-LATENCY", "CHK-DUT", "CHK-PHYS-RESUME",
            "CHK-OUTCOME-BOUND")]
    chk.append(_check({"id": "CHK-FALSE-TRIP", "req": "REQ-OTHER-TRIP-01", "verdict": "FAIL"}))
    rec = _record(chk)
    ids = lambda scope, **kw: [c["check_id"] for c in R.scope_checks(rec, "REQ-X-TRIP-01", scope, **kw)]
    assert ids("trip") == ["CHK-TRIP-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-DUT"]
    assert ids("recovery_v2_contract") == ["CHK-RECOVERY-LATENCY", "CHK-DUT", "CHK-PHYS-RESUME"]
    assert ids("no_unintended_trip") == ["CHK-TRIP-LATENCY", "CHK-DUT"]
    assert ids("full") == ["CHK-TRIP-LATENCY", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-RECOVERY-LATENCY", "CHK-DUT",
                           "CHK-PHYS-RESUME", "CHK-OUTCOME-BOUND"]
    rec_family = _record(chk, family="REC")
    assert R.scope_checks(rec_family, "REQ-X-TRIP-01", "trip") == []
    assert len(R.scope_checks(rec_family, "REQ-X-TRIP-01", "recovery_v2_contract")) == 6
    with pytest.raises(ValueError):
        R.scope_checks(rec, "REQ-X-TRIP-01", "nope")


@pytest.mark.parametrize("code, counted", [("OK", True), ("EARLY_TRIP", True), ("LATE_TRIP", False), ("MISSED_TRIP", False)])
def test_no_unintended_trip_scope_reads_the_early_side_only(code, counted):
    verdict = "PASS" if code == "OK" else "FAIL"
    rec = _record([_check({"id": "CHK-TRIP-LATENCY", "req": "REQ-X-TRIP-01", "verdict": verdict, "code": code})])
    assert bool(R.scope_checks(rec, "REQ-X-TRIP-01", "no_unintended_trip")) == counted


@pytest.mark.parametrize("verdict, tick, recovery, part", [
    ("PASS", None, [30, 30], "both"), ("FAIL", 12, [30, 31], "before"), ("FAIL", 30, [30, 31], "after"),
    ("FAIL", 45, None, "before"), ("FAIL", None, [30, 30], "before"),
])
def test_trace_part_splits_at_the_first_expected_recovery_tick(verdict, tick, recovery, part):
    measured = {"first_mismatch_COV": {"tick": tick, "expected": 1, "logged": 0}} if tick is not None else {"tripped_COV": 0}
    trace = _check({"id": "CHK-TRACE-REFMODEL", "req": "REQ-X-TRIP-01", "verdict": verdict, "measured": measured})
    checks = [trace]
    if recovery:
        checks.append(_check({"id": "CHK-RECOVERY-LATENCY", "req": "REQ-X-TRIP-01", "verdict": "PASS",
                              "expected": {"recovery_tick": recovery}}))
    assert R.trace_part(trace, _record(checks), "REQ-X-TRIP-01", "COV") == part


def test_generic_checks_are_the_contract_list():
    assert R.GENERIC_CHECKS == {"CHK-REQ-USABLE", "CHK-APPLICABILITY", "CHK-DUT", "CHK-ENGINE", "CHK-KIND",
                                "CHK-COND-REACHED", "CHK-ONSET", "CHK-SIGNAL", "CHK-TICKGRID", "CHK-SCENARIO",
                                "CHK-FS-SPEC"}


def test_helpers_read_check_names_and_verdicts_as_the_trace_module_does():
    from bms_core.evidence.trace import named_requirements, normalise_verdict
    for rid in ("REQ-A-TRIP-01", "REQ-A-TRIP-01,REQ-B-TRIP-01", "REQ-A-TRIP-01; REQ-B-TRIP-01", ["A", "B,C"], None, ""):
        assert R._named(rid) == named_requirements(rid)
    for v in ("PASS", "fail", " Inconclusive ", "weird", None, 3):
        assert R._verdict(v) == normalise_verdict(v)


# ----------------------------------------------------------------------------------------------- evidence reader
def test_read_evidence_tiers_dut_identity_and_settings(tmp_path, cs):
    _, sets = cs
    a = _write(_suite_doc(CASES["suites"]["v0_cov_tier_a"], sets), tmp_path / "a" / "suite_result.json")
    b = _write(_suite_doc(CASES["suites"]["v0_cov_tier_b"], sets), tmp_path / "b" / "suite_result.json")
    spec = copy.deepcopy(CASES["suites"]["v0_cov_tier_b"])
    del spec["tier"]                                           # inferred from the run ids
    c = _write(_suite_doc(spec, sets), tmp_path / "c" / "suite_result.json")
    recs, findings = R.read_evidence([a, b, c, a, tmp_path / "missing"], [tmp_path / "no-run"], root=tmp_path)
    assert [r.tier for r in recs] == ["A"] * 5 + ["B", "B"]
    assert {r.dut_sha256 for r in recs} == {CASES["suites"]["v0_cov_tier_a"]["dut_source"]}   # the source identity
    assert recs[0].dut == {"dll_sha256": CASES["suites"]["v0_cov_tier_a"]["dut_dll"],
                           "sources_sha256": CASES["suites"]["v0_cov_tier_a"]["dut_source"],
                           "identity": CASES["suites"]["v0_cov_tier_a"]["dut_source"]}
    assert recs[0].key == (V0_ID, "SCN-THR-COV-AT-01", _scenario_sha(V0_ID, "SCN-THR-COV-AT-01"))
    assert recs[0].source == "a/suite_result.json" and set(recs[0].to_dict()) >= {"key", "tier", "verdict", "dut_sha256"}
    assert [f.message for f in findings] == ["no suite_result.json at missing", "no run_record.json at no-run"]


def test_a_record_without_a_set_id_is_dropped_with_a_problem(tmp_path, cs):
    _, sets = cs
    doc = _suite_doc(CASES["suites"]["v0_cov_tier_b"], sets)
    doc["reqset_id"] = ""
    recs, findings = R.read_evidence([_write(doc, tmp_path / "suite_result.json")], [])
    assert recs == [] and [(f.rule, f.kind) for f in findings] == [("SR-14", "problem")]


def test_lazy_reexport_from_bms_core_safety():
    assert S.read_evidence is R.read_evidence and S.rollup is R.rollup
    assert S.write_safety_evidence is R.write_safety_evidence
    with pytest.raises(AttributeError):
        S.no_such_name


# ----------------------------------------------------------------------------------------------- real evidence
def _cl_runs(tmp: Path) -> list[Path]:
    """The 14 closed-loop runs of the fixture as run records (from the recorded suite results)."""
    suite = json.loads(CL_SUITE.read_text(encoding="utf-8"))
    return [_write(_run_doc(suite, r["scenario_id"], None), tmp / r["run_id"] / "run_record.json")
            for r in suite["results"]]


@pytest.fixture(scope="module")
def real_rollup(cs, static, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("real")
    suites = [SHIPPED_A, CL_SUITE]
    records, findings = R.read_evidence(suites, _cl_runs(tmp), root=ROOT)
    return records, findings, R.rollup(*cs, records, findings=findings, static=static, root=ROOT,
                                       created_utc="2026-11-10T00:00:00+00:00")


def test_real_evidence_reads_each_run_once_and_rolls_up(real_rollup):
    records, findings, res = real_rollup
    assert len(records) == 174 + 14                          # the 14 run records are the suite's runs: read once
    assert res["evidence"]["by_set"] == {V0_ID: 188} and res["evidence"]["by_tier"] == {"A": 174, "B": 14}
    assert res["reqsets"] == [
        {"id": V0_ID, "version": "0.1.0", "sha256": "0b3d835f3df4868c007a605e47b9575ac773be2f8892bd2ae5144aad4c6f2294",
         "role": "tier1_operating_limits", "bound": True, "state": "bound"},
        {"id": SAFETY_ID, "version": "0.3.0", "sha256": S.load_concept().reqset_bindings()[1]["sha256"],
         "role": "tier2_safety_calibration_profile", "bound": True, "state": "bound"}]
    # the old Tier A suite names its DLL only, the closed-loop suite its source: two identities, reported
    assert [f.message for f in findings if "DUT builds" in f.message]
    _assert_words(res)


def test_real_evidence_statuses_follow_design_8_6(real_rollup):
    rows = _rows(real_rollup[2])
    st = {k: v["status"] for k, v in rows.items()}
    assert st["SG-OVCH"] == st["SG-OVDCH"] == st["SG-OTEMP"] == st["SG-OCUR"] == st["SG-PROP"] == "partial"
    assert st["SG-SHORT"] == st["SG-SHOCK"] == "not applicable in SIL"
    assert st["FSR-OVCH-02"] == st["FSR-OVDCH-02"] == "missing"                  # need a latch (DEV-01, DEV-02)
    assert st["FSR-OVCH-04"] == "not applicable in SIL"                          # hardware comparator
    assert st["SWSR-OVCH-03"] == "evidence generated"                            # tier 1, both tiers, profile QM
    assert st["FSR-OVCH-03"] in ("evidence generated", "partial")                # its L2 row is plant-gated
    assert st["SWSR-OVCH-06"] == "partial" and "plant validity gate" in " ".join(rows["SWSR-OVCH-06"]["reasons"])
    assert st["SWSR-OVCH-01"] == "missing"                                       # no safety-set evidence loaded
    assert st["SWSR-PROP-01"] == st["SWSR-SENS-04"] == "missing"                 # MISSION; REQ-FS-AFTER-02 (Q7)
    assert st["U-DUT"] == "partial" and st["U1"] == "missing"                    # no coverage union loaded
    assert st["R100-6.7"] == "partial" and st["R100-6.15"] == "missing" and st["R100-6.7.2"] == "not applicable in SIL"
    assert rows["SG-OVCH"]["related"] == ["FSR-OVCH-03", "FSR-DIAG-01", "SWSR-OVCH-03", "SWSR-OVCH-06", "SWSR-DIAG-01"]
    assert rows["SG-OVCH"]["deviations"] == ["DEV-01", "DEV-10", "DEV-11"]
    assert rows["SG-OVCH"]["approval"] == "approved" and rows["SWSR-SENS-05"]["approval"] == "DRAFT"
    assert rows[f"{SAFETY_ID}:REQ-COVS-TRIP-01@trip"]["approval"] == "approved"           # the confirmed entries
    assert rows[f"{V0_ID}:REQ-COV-TRIP-01@full"]["approval"] == "DRAFT"                   # V0 rows stay assumed


def test_real_failing_dut_shows_its_fails_next_to_the_status(cs, static, tmp_path):
    records, findings = R.read_evidence([BAD_A, CL_SUITE], [], root=ROOT)
    res = R.rollup(*cs, records, findings=findings, static=static, root=ROOT)
    rows = _rows(res)
    fails = {k: r["verdicts"]["FAIL"] for k, r in rows.items() if r["verdicts"]["FAIL"]}
    assert sum(r.verdict == "FAIL" for r in records) == 23
    assert fails, "the FAILs of the team copy must be visible"
    cov = rows[f"{V0_ID}:REQ-COV-TRIP-01@full"]
    assert cov["verdicts"]["FAIL"] > 0 and cov["status"] in ("evidence generated", "partial")
    assert rows["SWSR-OVCH-03"]["verdicts"]["FAIL"] == cov["verdicts"]["FAIL"]   # not hidden by the status


def test_the_14_closed_loop_runs_alone_roll_up_as_tier_b_evidence(cs, static, tmp_path):
    records, findings = R.read_evidence([], _cl_runs(tmp_path), root=tmp_path)
    assert len(records) == 14 and {r.tier for r in records} == {"B"} and not findings
    res = R.rollup(*cs, records, findings=findings, static=static)
    rows = _rows(res)
    assert rows[f"{V0_ID}:REQ-COV-SAFE-01@full"]["verdicts"]["INCONCLUSIVE"] == 4     # outside the plant validity map
    assert rows["SWSR-OVCH-03"]["status"] == "partial"                            # declared tier A without evidence
    assert "declared tier A has no assessed scenario" in rows["SWSR-OVCH-03"]["reasons"]


@pytest.fixture(scope="module")
def fresh_suites(tmp_path_factory) -> dict:
    """The Tier A suites of REQSET-M50T-3S4P-V0 and of the safety set, run now with the built v2 DLL from the committed
    scenario snapshots and DUT parameters, under the conditions the regression baseline declared (--ns 3 --np 4
    --temperature 25), and saved as suite_result.json the way the CLI saves them. A few seconds each; no git-ignored
    output of an earlier run is needed (the skip reason names the DLL, so BMS_REQUIRE_DLLS=1 turns it into a failure)."""
    from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
    if not DEFAULT_DLL_V2.exists():
        pytest.skip("v2 DUT DLL not built")
    from bms_core.evidence.suite import run_suite
    from bms_core.harness_a import DutConfig
    from bms_core.requirements import load_requirement_set
    from bms_core.scenarios import ScenarioSpec

    tmp = tmp_path_factory.mktemp("suites")
    out = {}
    for sid, params in ((V0_ID, "dut_params_v2.json"), (SAFETY_ID, "dut_params_safety_v2.json")):
        specs = [ScenarioSpec.load(p) for p in sorted((ROOT / "scenarios" / "generated" / sid).glob("*.yaml"))]
        p = json.loads((ROOT / "dut" / params).read_text(encoding="utf-8"))
        path = tmp / sid / "suite_result.json"
        run_suite(specs, load_requirement_set(ROOT / "requirements" / f"{sid}.yaml"),
                  DutConfig.from_flat(p["thresholds"], p["delays"]), DEFAULT_DLL_V2, out=path, conditions=COND)
        out[sid] = path
    return out


def test_v0_and_safety_set_suites_stay_apart_and_roll_up(cs, static, fresh_suites):
    records, findings = R.read_evidence([fresh_suites[V0_ID], fresh_suites[SAFETY_ID], CL_SUITE], [], root=ROOT)
    res = R.rollup(*cs, records, findings=findings, static=static)
    assert res["evidence"]["by_set"] == {SAFETY_ID: 174, V0_ID: 188}
    v0 = {(r.scenario_id, r.scenario_sha256) for r in records if r.reqset_id == V0_ID and r.tier == "A"}
    sa = {(r.scenario_id, r.scenario_sha256) for r in records if r.reqset_id == SAFETY_ID}
    assert len({i for i, _ in v0} & {i for i, _ in sa}) == 174                     # every generated id repeats ...
    same = v0 & sa                                                                  # ... some with the same content
    assert same and not {(V0_ID,) + k for k in same} & {(SAFETY_ID,) + k for k in same}   # still two keys each
    assert len({r.key for r in records}) == len(records)
    assert not [f for f in findings if f.rule == "SR-14"]
    rows = _rows(res)
    for rid in ("SWSR-OVCH-01", "SWSR-OVDCH-01", "SWSR-OTEMP-01", "SWSR-OCUR-01", "SWSR-OCUR-02"):
        assert rows[rid]["status"] == "partial", (rid, rows[rid]["reasons"])            # v2_profile caps at partial
        assert "timing" in rows[rid]["profile"]["required"]
        assert rows[rid]["timing"] == {"budget_ticks": 4, "worst_ticks": 4, "basis": "CHK-REACTION-BUDGET"}
    assert "timing" in rows["SWSR-OVCH-01"]["profile"]["evidenced"]
    dev01 = next(g for g in res["matrices"]["G"] if g["id"] == "DEV-01")
    assert dev01["evidence"] and dev01["evidence"][0]["scope"] == "recovery_v2_contract"
    assert sum(dev01["evidence"][0]["verdicts"][k] for k in ("PASS", "FAIL", "INCONCLUSIVE")) > 0
    # the shipped v2 DUT fails nothing, inside or outside a credited scope
    assert not [r["id"] for r in res["rows"] if r["fail_outside_scope"]]
    assert all(a["fail_outside_scope"] == 0 for a in res["matrices"]["A"])
    _assert_words(res)


# ----------------------------------------------------------------------------------------------- review follow-ups
def test_output_does_not_depend_on_the_input_order_or_the_checkout(tmp_path, cs, static):
    """Rows, matrices and findings are the same whatever the order of the suites and runs; the SR-14 findings of
    missing inputs name the path relative to the root, never an absolute path of one checkout."""
    c, sets = cs
    names = ["v0_cov_tier_a", "v0_cov_at_fail", "team_dut_cov", "safety_covs", "v0_cov_tier_b"]
    suites = [_write(_suite_doc(CASES["suites"][n], sets), tmp_path / n / "suite_result.json") for n in names]
    suites.append(tmp_path / "no-such-suite")
    runs = [tmp_path / "no-such-run", tmp_path / "another-missing-run"]

    def roll(s, r):
        records, findings = R.read_evidence(s, r, root=tmp_path)
        return R.rollup(c, sets, records, findings=findings, static=static, root=tmp_path, created_utc="X")

    a, b = roll(suites, runs), roll(list(reversed(suites)), list(reversed(runs)))
    assert a["findings"] == b["findings"] and a["matrices"]["G"] == b["matrices"]["G"]
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    sr14 = [f for f in a["findings"] if f["rule"] == "SR-14"]
    assert {f["message"].split(": ")[0] for f in sr14 if f["kind"] == "problem"} == {"ambiguous evidence"}
    missing = [f for f in sr14 if f["message"].startswith("no ")]
    assert [f["ids"] for f in missing] == [["another-missing-run"], ["no-such-run"], ["no-such-suite"]]
    assert all(not Path(i).is_absolute() and str(tmp_path) not in i for f in a["findings"] for i in f["ids"])
    keys = [(S.RULE_ORDER.index(f["rule"]), S.KINDS.index(f["kind"]), f["ids"], f["message"]) for f in a["findings"]]
    assert keys == sorted(keys)


def test_trip_latency_timing_keeps_an_actuator_delay_of_zero(cs, static):
    """The timing fallback of a row without a measured budget (latency + 1 + d, design 4.3) reads d as SR-03 does:
    an actuator delay of 0 ticks stays 0 (it was read as 1 before)."""
    c, sets = cs
    rs = copy.copy(sets[V0_ID])
    act = next(r for r in rs.requirements if r.kind == "actuator")
    zero = copy.copy(act)
    zero.data = {**act.data, "delay_ticks": 0}
    rs.requirements = [zero if r is act else r for r in rs.requirements]
    rec = R.EvidenceRecord(key=(V0_ID, "SCN-THR-COV-AT-01", "s"), reqset_sha256=rs.sha256, tier="A", family="THR",
                           variant="AT", verifies=["REQ-COV-TRIP-01"], verdict="PASS",
                           checks=[_check({"id": "CHK-TRIP-LATENCY", "req": "REQ-COV-TRIP-01", "verdict": "PASS",
                                           "measured": {"latency_ticks": 49}})])
    for loaded, d in (({**sets, V0_ID: rs}, 0), (sets, 1)):
        assert S.actuator_delay_ticks(c, loaded[V0_ID]) == d
        row = _rows(R.rollup(c, loaded, [rec], static=static, created_utc="X"))[f"{V0_ID}:REQ-COV-TRIP-01@full"]
        assert row["timing"] == {"budget_ticks": None, "worst_ticks": 49 + 1 + d, "basis": "CHK-TRIP-LATENCY"}


def test_reasons_use_plain_words_not_data_keys(real_rollup, cs):
    """A reader sees 'realisation: outside SIL (...)' and 'SIL role: not assessable in SIL (...)', and profile items in
    words, never the data keys out_of_sil, not_assessable_in_sil or the method keys of design 7.7b."""
    c, _ = cs
    rows = _rows(real_rollup[2])
    reasons = [(k, x) for k, r in rows.items() for x in r["reasons"]]
    keys = ("out_of_sil", "not_assessable_in_sil") + R.METHODS[:-1]                    # 'timing' is a word
    assert not [(k, x) for k, x in reasons if any(key in x for key in keys)]
    assert rows["SG-SHORT"]["reasons"] == [R.OUT_OF_SIL_GOAL] and rows["SG-SHOCK"]["reasons"] == [R.OUT_OF_SIL_GOAL]
    assert sum(r["reasons"] == [R.OUT_OF_SIL_LEAF] for r in rows.values()) == sum(
        c.leaf_class(i) == "out_of_sil" for i in c.rows)
    assert rows["R100-6.7.2"]["reasons"] == [R.NOT_ASSESSABLE_REG]
    profile = [x for _, x in reasons if x.startswith("profile items without evidence")]
    assert profile and all(set(x.split(": ", 1)[1].split(", ")) <= set(R.METHOD_TEXT.values()) for x in profile)
    assert set(R.METHOD_TEXT) == set(R.METHODS)


# ----------------------------------------------------------------------------------------------- output file
def test_safety_evidence_json_is_deterministic(real_rollup, cs, static, tmp_path):
    records, findings, _ = real_rollup
    a = R.write_safety_evidence(R.rollup(*cs, records, findings=findings, static=static, root=ROOT), tmp_path / "a.json")
    b = R.write_safety_evidence(R.rollup(*cs, records, findings=findings, static=static, root=ROOT), tmp_path / "b.json")
    da, db = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
    assert da.pop("created_utc") and db.pop("created_utc")
    assert da == db
    ta, tb = a.read_bytes(), b.read_bytes()
    strip = lambda t: re.sub(rb'"created_utc": "[^"]*"', b"", t)
    assert strip(ta) == strip(tb) and b"\r\n" not in ta
    assert list(da) == sorted(da)                                                       # sorted keys


def test_safety_evidence_json_carries_the_fixed_texts_and_no_forbidden_word(real_rollup, cs, tmp_path):
    res = real_rollup[2]
    concept = cs[0]
    assert res["schema"] == R.SCHEMA and res["disclaimer"] == {"en": vocab.DISCLAIMER_EN, "ko": vocab.DISCLAIMER_KO}
    assert res["calibration_sentence"] == vocab.CALIBRATION_SENTENCE and res["dev11_label"] == vocab.DEV11_LABEL
    assert set(res["matrices"]) == {"A", "B", "D", "F", "G"}
    assert [g["id"] for g in res["matrices"]["G"][:12]] == [f"DEV-{i:02d}" for i in range(1, 13)]
    assert len(res["matrices"]["A"]) == 9 and len(res["matrices"]["D"]) == 32
    assert {r["id"] for r in res["matrices"]["F"]["rows"]} == {r for r in concept.ids("SWSR")
                                                                 if concept.leaf_class(r) == "v3"}
    assert vocab.find_forbidden_in(res, skip_keys=("quote",)) == []
    for p in (ROOT / "bms_core" / "safety_rollup.py", FIX / "rollup_cases.yaml", FIX / "README.md"):
        assert vocab.find_forbidden(p.read_text(encoding="utf-8")) == [], p.name
