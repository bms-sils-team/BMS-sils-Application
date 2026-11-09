"""Requirement applicability guard (gap G7, bms_core/oracle/applicability.py), both tiers.

A verified requirement whose applicability (tiers, ns, np, temperature, requested current, initial SOC) excludes the
run's declared conditions gets one CHK-APPLICABILITY INCONCLUSIVE NOT_APPLICABLE instead of a verdict, and none of its
checks. Regression anchors from recorded runs (copies in tests/fixtures/rejudge, see its README):

* the 1S1P and 2S3P OCD runs of the capability check (K1) recorded REQ-OCD-TRIP-01 (Np 4..4) as PASS: re-judged, it
  is NOT_APPLICABLE, while REQ-CUV-SAFE-01 of the same runs is judged exactly as recorded;
* the 14 runs of the 3S4P closed-loop suite SUITE-B-20261103-164352 re-judge to exactly the recorded checks and the
  recorded traceability (every requirement applies there);
* the capability check's B_bad run (team copy whose COV trips one tick early, recorded FAIL): a requested current level
  scheduled after the end of the run is never in force and must not make REQ-COV-TRIP-01 NOT_APPLICABLE (review of
  2026-11-08); a discharge level later in the run limits the COV judgement to the charge part before it.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from bms_core.evidence.suite import ScenarioResult, run_suite, trace_checks
from bms_core.evidence.trace import traceability_matrix
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.oracle.applicability import (CHECK_ID, NOT_APPLICABLE, assess, assess_requirement, follow_logged_channels,
                                           hold_schedule, tier_a_conditions, tier_b_conditions)
from bms_core.oracle.checks import SignalLog
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import judge_tier_b_full, run_conditions_b

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
FIX = ROOT / "tests" / "fixtures" / "rejudge"
K1 = FIX / "capcheck_k1"
K2_BAD = FIX / "capcheck_k2" / "B_bad" / "RUN-20261103-0001"
CL = FIX / "closed_loop_3s4p"
SUITE_B = CL / "SUITE-B-20261103-164352" / "suite_result.json"
TIER_A = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
TRIP_CHECK_IDS = {"CHK-TRIP-LATENCY", "CHK-FET-DISCHARGE_ENABLE-DURING", "CHK-FET-CHARGE_ENABLE-DURING", "CHK-FAULTMASK",
                  "CHK-RECOVERY-LATENCY", "CHK-PHYS-CUTOFF", "CHK-PHYS-RESUME", "CHK-TRACE-REFMODEL"}


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


@pytest.fixture(scope="module")
def req(rs):
    return {r.id: oracle_view(r) for r in rs.requirements}


def _spec_from_record(rec: dict) -> ScenarioSpec:
    sc = rec["scenario"]
    return ScenarioSpec(id=sc["id"], tier="B", verifies=list(sc["verifies"]), expect=sc["expect"],
                        pack=dict(sc.get("pack") or {}), stimulus=dict(sc.get("stimulus") or {}),
                        generator=dict(sc.get("generator") or {}), version=sc.get("version", "1.0.0"))


def _names(checks, rid: str) -> list:
    return [c for c in checks if rid in str(c["req_id"] if isinstance(c, dict) else c.req_id).split(",")]


# ----------------------------------------------------------------------------- the rule itself
def test_ranges_are_closed_and_every_constrained_dimension_counts(req):
    ocd = req["REQ-OCD-TRIP-01"]                     # ns 1..16, np 4..4, 25..55 degC, -60..0 A, SOC 0..1, tiers A, B
    ok = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.6},
                           {"mode": "plant", "request": {"t": [0.0, 4.0], "i_a": [-20.0, -60.0]}})
    a = assess_requirement(ocd, ok)
    assert a["applicable"] and not a["violations"] and set(a["checked"]) == {"tiers", "ns", "np", "temperature_c", "current_a", "soc"}
    cases = {"np 3 outside [4, 4]": {"np": 3}, "np 8 outside [4, 4]": {"np": 8}, "ns 17 outside [1, 16]": {"ns": 17},
             "temperature 24.9 degC outside [25, 55]": {"temperature_c": 24.9},
             "initial cell SOC 1.02 outside [0, 1]": {"initial_soc": [[0.5, 1.02]]}}
    for why, change in cases.items():
        a = assess_requirement(ocd, tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.6, **change},
                                                      {"mode": "plant", "request": {"t": [0.0], "i_a": [-30.0]}}))
        assert not a["applicable"] and a["violations"] == [why], (why, a["violations"])
    # every requested level must lie in the current range: a charge level is outside the OCD range
    a = assess_requirement(ocd, tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0},
                                                  {"request": {"t": [0.0, 2.0], "i_a": [-30.0, 5.0]}}))
    assert a["violations"] == ["requested current 5 A outside [-60, 0]"]
    # the OCC row of the 0..25 degC region ends at 24.999: 25 degC belongs to REQ-OCC-TRIP-01 only
    at25 = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0}, {"request": {"i_a": [12.0]}})
    assert not assess_requirement(req["REQ-OCC-TRIP-02"], at25)["applicable"]
    assert assess_requirement(req["REQ-OCC-TRIP-01"], at25)["applicable"]
    # a requirement without applicability (FET, fail-safe) applies everywhere
    assert assess_requirement(req["REQ-FS-INPUT-01"], at25) == {"applicable": True, "violations": [], "checked": [],
                                                               "not_checked": {}, "declared": {}, "measured": {}}


def test_tiers_follow_the_judging_tier():
    poc = load_requirement_set(POC)
    cuv2 = oracle_view(poc.by_id("REQ-CUV-TRIP-02-ILL"))             # tiers [A]
    assert assess_requirement(cuv2, tier_a_conditions())["applicable"]
    a = assess_requirement(cuv2, tier_b_conditions({}, {}))
    assert not a["applicable"] and a["violations"] == ["tier B not in [A]"]


def test_undeclared_dimensions_are_not_checked_and_say_why(req):
    a = assess_requirement(req["REQ-OCD-TRIP-01"], tier_a_conditions())
    assert a["applicable"] and a["checked"] == ["tiers"]
    assert set(a["not_checked"]) == {"ns", "np", "temperature_c", "current_a", "soc"}
    assert "--np" in a["not_checked"]["np"] and "DUT input" in a["not_checked"]["current_a"]
    a = assess_requirement(req["REQ-OCD-TRIP-01"], tier_a_conditions({"np": 3, "temperature_c": 25.0}))
    assert a["violations"] == ["np 3 outside [4, 4]"] and "temperature_c" in a["checked"] and "ns" in a["not_checked"]
    # synthetic stimulus: the current is a DUT input, never an operating condition
    c = tier_b_conditions({"ns": 3, "np": 4}, {"mode": "synthetic", "synthetic": {"i": [-100.0]}})
    assert c.current_a is None and "synthetic" in c.not_declared["current_a"]
    assert assess_requirement(req["REQ-OCD-TRIP-01"], c)["applicable"]


def test_tier_b_conditions_read_the_job_not_the_dut_inputs():
    c = tier_b_conditions({"ns": 2, "np": 3, "temperature_c": 25.0, "initial_soc": [[0.6, 0.6, 0.6], [0.5, 0.5, 0.5]]},
                          {"mode": "plant", "request": {"t": [0.0, 4.0], "i_a": [-20.0, -35.0]},
                           "temperature": {"t": [0.0, 8.0], "c": [25.0, 60.0]}})       # the DUT's sensor, not the cell
    assert (c.ns, c.np, c.temperature_c, c.current_a, c.soc) == (2, 3, 25.0, [-35.0, -20.0], [0.5, 0.6])
    assert c.source["temperature_c"].startswith("job.json pack.temperature_c")


# ----------------------------------------------------------------------------- reference trace: an out-of-scope channel is followed
def _log(n=80, *, cov_at=None, ocd_from=None):
    t = np.arange(n) * 0.1
    vmax = np.where(np.arange(n) >= 10, 4.25, 3.9)            # COV condition from tick 10: trips on tick 59 (N = 50)
    cur = np.where(np.arange(n) >= 5, -30.0, 0.0)
    cov = np.zeros(n, dtype=int)
    if cov_at is not None:
        cov[cov_at:] = 1
    ocd = np.zeros(n, dtype=int)
    if ocd_from is not None:
        ocd[ocd_from:] = 1                                    # the DUT's OCD (configured for a pack the run is not)
    zeros = np.zeros(n, dtype=int)
    tripped = {"COV": cov, "CUV": zeros, "OCC": zeros, "OCD": ocd, "OT": zeros, "UT": zeros}
    mask = (cov << 0) | (ocd << 3)
    return SignalLog(t=t, ts_s=0.1, signals={"max_group_voltage_v": vmax, "min_group_voltage_v": np.full(n, 3.8),
                                             "pack_current_a": cur, "temperature_c": np.full(n, 25.0)},
                     tripped=tripped, charge_enable=1 - cov, discharge_enable=1 - ocd, status=zeros,
                     fault_mask=mask.astype(np.int64))


def test_trace_follows_a_channel_whose_requirement_does_not_apply(req):
    cov = [req["REQ-COV-TRIP-01"]]
    log = _log(cov_at=59, ocd_from=24)
    # without the guard the reference expects OCD never to trip: the DUT's (out-of-scope) OCD fails the COV trace
    assert trace_checks(cov, log)[0].verdict == FAIL
    # OCD taken from the log (not judged): the COV trace passes, and the FET and mask follow the formula with it
    c = trace_checks(cov, log, out_of_scope={"OCD"})[0]
    assert (c.check_id, c.req_id, c.verdict) == ("CHK-TRACE-REFMODEL", "REQ-COV-TRIP-01", PASS)
    # a COV defect still fails, whatever the out-of-scope channel does
    c = trace_checks(cov, _log(cov_at=58, ocd_from=24), out_of_scope={"OCD"})[0]
    assert c.verdict == FAIL and c.measured["tripped_COV"] == 1
    # a discharge permission that ignores the followed OCD flag is still a FET mismatch
    bad = _log(cov_at=59, ocd_from=24)
    bad.discharge_enable = np.ones(len(bad.t), dtype=int)
    assert trace_checks(cov, bad, out_of_scope={"OCD"})[0].verdict == FAIL
    # no out-of-scope channel: the trace is the unchanged reference trace
    ref = {"tripped": {"OCD": np.zeros(3, dtype=np.int64)}, "status": np.zeros(3, dtype=np.int64)}
    assert follow_logged_channels(ref, log, []) is ref


# ----------------------------------------------------------------------------- capability-check K1: OCD on 1S1P / 2S3P
@pytest.mark.parametrize("run, np_cells", [("K1-T-1S1P", 1), ("K1-T-2S3P", 3)])
def test_capcheck_ocd_on_other_np_is_not_applicable(run, np_cells, rs):
    folder = K1 / run
    rec = json.loads((folder / "run_record.json").read_text(encoding="utf-8"))
    recorded = rec["results"]["checks"]
    # what the check recorded: REQ-OCD-TRIP-01 judged PASS on a pack it was not written for
    assert {c["verdict"] for c in _names(recorded, "REQ-OCD-TRIP-01")} == {PASS} and rec["scenario"]["pack"]["np"] == np_cells
    spec = _spec_from_record(rec)
    verdict, checks, env = judge_tier_b_full(spec, rs, folder)
    ocd = _names(checks, "REQ-OCD-TRIP-01")
    assert len(ocd) == 1 and ocd[0].check_id == CHECK_ID and ocd[0].verdict == INCONCLUSIVE and ocd[0].reason_code == NOT_APPLICABLE
    assert f"np {np_cells} outside [4, 4]" in ocd[0].reason and ocd[0].measured["np"] == np_cells
    assert ocd[0].expected["np"] == {"min": 4, "max": 4}
    assert not TRIP_CHECK_IDS & {c.check_id for c in checks}             # none of its checks is evaluated
    # the outcome requirement of the same run applies and is judged exactly as recorded
    assert [c.to_dict() for c in _names(checks, "REQ-CUV-SAFE-01")] == _names(recorded, "REQ-CUV-SAFE-01")
    assert verdict == INCONCLUSIVE == rec["results"]["verdict"] and env["status"] == rec["results"]["plant_envelope"]["status"]
    # per requirement: REQ-OCD-TRIP-01 is no longer counted as PASS
    tm = traceability_matrix([{"scenario_id": spec.id, "verifies": spec.verifies, "checks": [c.to_dict() for c in checks],
                               "verdict": verdict}])
    assert (tm["REQ-OCD-TRIP-01"][PASS], tm["REQ-OCD-TRIP-01"][FAIL], tm["REQ-OCD-TRIP-01"][INCONCLUSIVE]) == (0, 0, 1)
    assert tm["REQ-OCD-TRIP-01"]["not_assessed"] == 0
    cond = run_conditions_b(spec, folder)
    assert (cond.ns, cond.np, cond.current_a) == (rec["scenario"]["pack"]["ns"], np_cells, [-30.0])


def test_the_same_log_on_a_4p_pack_gives_the_recorded_ocd_checks(tmp_path, rs):
    """Only the declared pack changes the result: the K1 2S3P log with its job edited to Np 4 is judged, and the OCD
    checks are exactly the ones recorded; at 10 degC or with a request beyond -60 A the requirement does not apply."""
    rec = json.loads((K1 / "K1-T-2S3P" / "run_record.json").read_text(encoding="utf-8"))
    spec = _spec_from_record(rec)

    def judged(**pack_change):
        folder = tmp_path / "_".join(f"{k}{v}" for k, v in pack_change.items() if k != "i_a") or "x"
        shutil.copytree(K1 / "K1-T-2S3P", folder, dirs_exist_ok=True)
        job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        if "i_a" in pack_change:
            job["stimulus"]["request"]["i_a"] = pack_change.pop("i_a")
        job["pack"].update(pack_change)
        (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
        return judge_tier_b_full(spec, rs, folder)[1]

    checks = judged(np=4)
    assert [c.to_dict() for c in _names(checks, "REQ-OCD-TRIP-01")] == _names(rec["results"]["checks"], "REQ-OCD-TRIP-01")
    ocd = _names(judged(np=4, temperature_c=10.0), "REQ-OCD-TRIP-01")
    assert [c.reason_code for c in ocd] == [NOT_APPLICABLE] and "temperature 10 degC outside [25, 55]" in ocd[0].reason
    ocd = _names(judged(np=4, i_a=[-70.0]), "REQ-OCD-TRIP-01")
    assert [c.reason_code for c in ocd] == [NOT_APPLICABLE] and "requested current -70 A outside [-60, 0]" in ocd[0].reason


# ----------------------------------------------------------------------------- 3S4P suite: re-judged exactly as recorded
def test_3s4p_closed_loop_suite_rejudges_exactly_as_recorded(rs):
    suite = json.loads(SUITE_B.read_text(encoding="utf-8"))
    assert len(suite["results"]) == 14
    rejudged = []
    for r in suite["results"]:
        folder = CL / r["run_id"]
        spec = ScenarioSpec(id=r["scenario_id"], tier="B", verifies=list(r["verifies"]), expect=r["expect"])
        cond = run_conditions_b(spec, folder)
        assert (cond.ns, cond.np, cond.temperature_c) == (3, 4, 25.0)
        reqs = [oracle_view(rs.by_id(rid)) for rid in spec.verifies]
        assert all(a["applicable"] for a in assess(reqs, cond).values()), r["scenario_id"]
        verdict, checks, _ = judge_tier_b_full(spec, rs, folder)
        assert verdict == r["verdict"], r["scenario_id"]
        assert [c.to_dict() for c in checks] == r["checks"], r["scenario_id"]          # every field of every check
        rejudged.append(ScenarioResult(scenario_id=spec.id, family="CL", variant="?", verifies=spec.verifies, expect=spec.expect,
                                       verdict=verdict, ticks=0, reason_codes=[], checks=[c.to_dict() for c in checks],
                                       scenario_sha256="", run_id=r["run_id"]))
    assert traceability_matrix(rejudged) == suite["traceability"]
    assert {r.verdict for r in rejudged} == {PASS, INCONCLUSIVE}
    assert not any(c["reason_code"] == NOT_APPLICABLE for r in rejudged for c in r.checks)


# ----------------------------------------------------------------------------- Tier A: declared conditions
@pytest.fixture(scope="module")
def m50t_tier_a(rs):
    specs = [ScenarioSpec.load(p) for p in sorted(TIER_A.glob("*.yaml"))]
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    return specs, DutConfig.from_flat(params["thresholds"], params["delays"])


@needs_v2
def test_tier_a_suite_at_np3_makes_the_4p_current_requirements_not_applicable(m50t_tier_a, rs):
    specs, cfg = m50t_tier_a
    base = run_suite(specs, rs, cfg, DEFAULT_DLL_V2)
    sr = run_suite(specs, rs, cfg, DEFAULT_DLL_V2, conditions={"np": 3, "temperature_c": 25.0})
    assert sr.counts.get(FAIL, 0) == 0 == base.counts.get(FAIL, 0)
    assert sr.applicability["not_applicable"] == ["REQ-OCC-TRIP-01", "REQ-OCD-TRIP-01"]
    assert sr.run_conditions["np"] == 3 and sr.run_conditions["ns"] is None
    current = {"REQ-OCC-TRIP-01", "REQ-OCD-TRIP-01"}
    by_id = {r.scenario_id: r for r in sr.results}
    for b in base.results:
        r = by_id[b.scenario_id]
        if not current & set(b.verifies):
            assert r.checks == b.checks and r.verdict == b.verdict, b.scenario_id           # nothing else changes
            continue
        for rid in current & set(b.verifies):
            mine = _names(r.checks, rid)
            assert [(c["check_id"], c["reason_code"]) for c in mine] == [(CHECK_ID, NOT_APPLICABLE)], (b.scenario_id, rid)
        assert r.verdict == INCONCLUSIVE
    # COV and OCD at once: COV is still judged (trace with the DUT's OCD flag followed), OCD is not
    comb = by_id["SCN-COMB-COV-OCD-01"]
    cov = _names(comb.checks, "REQ-COV-TRIP-01")
    assert cov and all(c["verdict"] == PASS for c in cov) and "CHK-TRACE-REFMODEL" in {c["check_id"] for c in cov}
    tr = sr.traceability()
    for rid in current:
        assert (tr[rid][PASS], tr[rid][FAIL]) == (0, 0) and tr[rid][INCONCLUSIVE] == base.traceability()[rid][PASS]
    assert tr["REQ-COV-TRIP-01"][INCONCLUSIVE] == 0 and tr["REQ-COV-TRIP-01"][PASS] == base.traceability()["REQ-COV-TRIP-01"][PASS]


@needs_v2
def test_tier_a_conditions_come_from_the_declaration_never_from_the_stimulus(m50t_tier_a, rs):
    """SCN-COMB-UT-COV-01 drives the temperature input below -20 degC (outside COV's 0..45 degC) and SCN-COMB-OT-OCD-01
    above 55 degC: DUT inputs, not the cell temperature, so with nothing declared every requirement is judged, and the
    matching declaration (3S4P at 25 degC) gives exactly the same results."""
    specs, cfg = m50t_tier_a
    comb = [s for s in specs if s.id in ("SCN-COMB-UT-COV-01", "SCN-COMB-OT-OCD-01", "SCN-OCD-THR-AT-01")]
    plain = run_suite(comb, rs, cfg, DEFAULT_DLL_V2)
    declared = run_suite(comb, rs, cfg, DEFAULT_DLL_V2, conditions={"ns": 3, "np": 4, "temperature_c": 25.0})
    assert {r.verdict for r in plain.results} == {PASS}
    assert [r.checks for r in plain.results] == [r.checks for r in declared.results]
    assert not declared.applicability["not_applicable"]


@needs_v2
def test_cli_suite_with_a_declared_pack_reports_not_applicable_without_failing(tmp_path, capsys):
    from bms_core.cli import main

    out = tmp_path / "suite_result.json"
    rc = main(["suite", str(TIER_A / "SCN-OCD-THR-AT-01.yaml"), str(TIER_A / "SCN-COV-THR-AT-01.yaml"), "--reqset", str(M50T),
               "--dut-params", str(ROOT / "dut" / "dut_params_v2.json"), "--np", "2", "--temperature", "25", "--out", str(out)])
    printed = capsys.readouterr().out
    assert rc == 0                                          # NOT_APPLICABLE is INCONCLUSIVE, never a FAIL
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["counts"] == {INCONCLUSIVE: 1, PASS: 1} and d["applicability"]["not_applicable"] == ["REQ-OCD-TRIP-01"]
    assert d["run_conditions"]["np"] == 2 and "REQ-OCD-TRIP-01" in printed and "NOT_APPLICABLE" in printed


# ----------------------------------------------------------------------------- Tier B run record
def test_run_record_carries_the_applicability(tmp_path, rs, monkeypatch, capsys):
    """run_tier_b with a fake engine that returns the recorded K1 1S1P run: the run record names the requirement that
    does not apply and the conditions it was compared with; run-b says so before the run."""
    import bms_core.adapters as adapters
    from bms_core.tier_b import run_tier_b

    rec = json.loads((K1 / "K1-T-1S1P" / "run_record.json").read_text(encoding="utf-8"))
    spec = _spec_from_record(rec)

    def fake_batch(job_file, out_dir, **kw):
        for f in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(K1 / "K1-T-1S1P" / f, Path(out_dir) / f)
        return {"engine_status": "ok", "ticks": 101, "cell_stage": "S3"}

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    desc = json.loads((ROOT / "dut" / "dut_v2_example.json").read_text(encoding="utf-8"))
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    out = run_tier_b(spec, rs, desc, params, out_dir=tmp_path / "RUN-X", coverage=False, host_check=False)
    app = out["results"]["applicability"]
    assert app["not_applicable"] == ["REQ-OCD-TRIP-01"] and app["conditions"]["np"] == 1
    assert app["requirements"]["REQ-OCD-TRIP-01"]["violations"] == ["np 1 outside [4, 4]"]
    assert app["requirements"]["REQ-CUV-SAFE-01"]["applicable"]
    assert [c["reason_code"] for c in _names(out["results"]["checks"], "REQ-OCD-TRIP-01")] == [NOT_APPLICABLE]
    on_disk = json.loads((tmp_path / "RUN-X" / "run_record.json").read_text(encoding="utf-8"))
    assert on_disk["results"]["applicability"]["not_applicable"] == ["REQ-OCD-TRIP-01"]
    # the CLI notes it before MATLAB starts
    from bms_core.cli import _print_not_applicable
    _print_not_applicable(spec, rs)
    assert "REQ-OCD-TRIP-01 does not apply to this run (np 1 outside [4, 4])" in capsys.readouterr().out


# ----------------------------------------------------------------------------- the fixtures are the recorded bytes
def test_rejudge_fixtures_match_their_manifest():
    import hashlib
    rows = [ln.split("\t") for ln in (FIX / "MANIFEST.tsv").read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    listed = {}
    for path, source, size, sha in rows:
        p = FIX / path
        assert p.is_file() and p.stat().st_size == int(size), path
        assert hashlib.sha256(p.read_bytes()).hexdigest() == sha, path
        assert source.startswith("evidence/2026-11-06/"), path
        listed[path] = sha
    on_disk = {p.relative_to(FIX).as_posix() for p in FIX.rglob("*") if p.is_file()} - {"README.md", "MANIFEST.tsv", ".gitattributes"}
    assert on_disk == set(listed), sorted(on_disk ^ set(listed))


# ----------------------------------------------------------------------------- the requested current is a schedule in time
def test_the_requested_levels_are_the_ones_in_force_on_the_tick_grid():
    """bms_engine.run_job holds each level from its breakpoint to the next on the grid 0 : ts : stop_time (interp1
    'previous', the first level before the first breakpoint): only those levels are run conditions."""
    assert hold_schedule([0.0, 500.0], [8.0, -8.0], 12.0, 0.1) == [(0.0, 8.0)]             # after the end: never in force
    assert hold_schedule([0.0, 12.0], [8.0, -8.0], 12.0, 0.1) == [(0.0, 8.0), (12.0, -8.0)]  # on the last tick: in force
    assert hold_schedule([0.0, 5.0], [8.0, -8.0], 12.0, 0.1) == [(0.0, 8.0), (5.0, -8.0)]
    assert hold_schedule([2.0, 5.0], [8.0, 0.0], 12.0, 0.1) == [(0.0, 8.0), (5.0, 0.0)]      # before the first breakpoint
    assert hold_schedule([0.0, 5.03], [8.0, 0.0], 12.0, 0.1) == [(0.0, 8.0), (5.1, 0.0)]     # from the next tick on
    assert hold_schedule([0.0, 1.03, 1.07], [8.0, 20.0, 0.0], 3.0, 0.1) == [(0.0, 8.0), (1.1, 0.0)]   # 20 A on no tick
    assert hold_schedule([0.0], [8.0], 12.0, 0.1) == [(0.0, 8.0)]
    assert hold_schedule([0.0, 1.0], [8.0], 12.0, 0.1) is None and hold_schedule([0.0], [8.0], None, 0.1) is None
    c = tier_b_conditions({"ns": 3, "np": 4}, {"mode": "plant", "stop_time_s": 12.0, "ts_s": 0.1,
                                               "request": {"t": [0.0, 6.0, 500.0], "i_a": [8.0, 0.0, -8.0]}})
    assert c.current_a == [0.0, 8.0] and c.current_schedule == [{"from_s": 0.0, "a": 8.0}, {"from_s": 6.0, "a": 0.0}]
    assert "until stop_time_s 12 s" in c.source["current_a"] and c.to_dict()["current_schedule"] == c.current_schedule


def _b_bad_with(tmp_path: Path, name: str, request: dict) -> Path:
    folder = tmp_path / name
    shutil.copytree(K2_BAD, folder)
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    job["stimulus"]["request"] = request
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return folder


def test_a_level_scheduled_after_the_end_of_the_run_does_not_hide_a_fail(tmp_path, rs):
    """Review of 2026-11-08: adding a -8 A (or 14 A) level at t = 500 s to the job of the recorded B_bad FAIL (12 s run)
    turned REQ-COV-TRIP-01 into NOT_APPLICABLE and the verdict into INCONCLUSIVE, although that level is never applied."""
    rec = json.loads((K2_BAD / "run_record.json").read_text(encoding="utf-8"))
    spec = _spec_from_record(rec)
    assert rec["results"]["verdict"] == FAIL
    recorded_fails = {(c["check_id"], c["reason_code"]) for c in rec["results"]["checks"] if c["verdict"] == FAIL}
    assert recorded_fails == {("CHK-FALSE-TRIP", "FALSE_TRIP"), ("CHK-TRACE-REFMODEL", "TRACE_MISMATCH")}
    verdict, plain, _ = judge_tier_b_full(spec, rs, K2_BAD)
    assert verdict == FAIL and {(c.check_id, c.reason_code) for c in plain if c.verdict == FAIL} == recorded_fails
    for later in (-8.0, 14.0):
        folder = _b_bad_with(tmp_path, f"after_end_{later:g}", {"t": [0.0, 500.0], "i_a": [8.0, later]})
        v, checks, _ = judge_tier_b_full(spec, rs, folder)
        assert v == FAIL and [c.to_dict() for c in checks] == [c.to_dict() for c in plain], later
        cond = run_conditions_b(spec, folder)
        assert cond.current_a == [8.0] and cond.current_schedule == [{"from_s": 0.0, "a": 8.0}]


def test_a_charge_then_discharge_profile_judges_the_charge_part(tmp_path, rs, req):
    """A discharge level later in the run is outside REQ-COV-TRIP-01's range [0, 13.58] A: the requirement applies to the
    run before it (it was NOT_APPLICABLE for the whole run), and its checks are evaluated on that part only."""
    rec = json.loads((K2_BAD / "run_record.json").read_text(encoding="utf-8"))
    spec = _spec_from_record(rec)
    # discharge from 8 s: the false trip on tick 48 (4.8 s) lies in the judged part and still FAILs
    folder = _b_bad_with(tmp_path, "discharge_from_8s", {"t": [0.0, 8.0], "i_a": [8.0, -8.0]})
    a = assess_requirement(req["REQ-COV-TRIP-01"], run_conditions_b(spec, folder))
    assert a["applicable"] and a["judged_until_s"] == 8.0 and a["partial"] == [
        "requested current -8 A outside [0, 13.58] from t = 8 s: judged on t < 8 s only"]
    v, checks, _ = judge_tier_b_full(spec, rs, folder)
    cov = _names(checks, "REQ-COV-TRIP-01")
    assert v == FAIL and ("CHK-FALSE-TRIP", FAIL) in {(c.check_id, c.verdict) for c in cov}
    assert not any(c.reason_code == NOT_APPLICABLE for c in checks)
    assert all("judged on t < 8 s only" in c.reason for c in cov if c.check_id != "CHK-TRACE-REFMODEL")
    # discharge from 3 s, before the COV condition has held for its 50 ticks: nothing about COV can be judged in that
    # part, so no FAIL (and no PASS) of REQ-COV-TRIP-01; the early trip after 3 s is not judged
    folder = _b_bad_with(tmp_path, "discharge_from_3s", {"t": [0.0, 3.0], "i_a": [8.0, -8.0]})
    v, checks, _ = judge_tier_b_full(spec, rs, folder)
    cov = _names(checks, "REQ-COV-TRIP-01")
    assert v == INCONCLUSIVE and not [c for c in checks if c.verdict == FAIL]
    assert {c.verdict for c in cov if c.check_id != "CHK-TRACE-REFMODEL"} <= {INCONCLUSIVE, PASS}
    # a discharge level first: the requirement does not apply to the run at all
    folder = _b_bad_with(tmp_path, "discharge_first", {"t": [0.0, 3.0], "i_a": [-8.0, 8.0]})
    v, checks, _ = judge_tier_b_full(spec, rs, folder)
    assert [(c.check_id, c.reason_code) for c in _names(checks, "REQ-COV-TRIP-01")] == [(CHECK_ID, NOT_APPLICABLE)]


def test_trace_follows_a_partly_judged_channel_from_its_cut(req):
    cov = [req["REQ-COV-TRIP-01"]]
    # COV judged on ticks 0..39 only: a defect before the cut FAILs, one after it is followed from the log, not judged
    assert trace_checks(cov, _log(cov_at=30), follow_from={"COV": 40})[0].verdict == FAIL
    assert trace_checks(cov, _log(cov_at=58), follow_from={"COV": 40})[0].verdict == PASS
    assert trace_checks(cov, _log(cov_at=58))[0].verdict == FAIL
