"""Evidence integration of the safety layer (bms_core/evidence/suite.py, bms_core/tier_b.py; design 4.4, 4.5 T2, 8.4,
decision D-20, critique C5 and C6).

* CHK-REACTION-BUDGET (bms_core/oracle/safety_checks.py) is judged for the trip rows that carry ``reaction_budget`` and
  for no other row, in Tier A (evaluate_scenario) and in Tier B (judge_tier_b_full); on no-trip and fail-safe
  scenarios its designed outcomes are PASS NOT_REACHED_BY_DESIGN.
* The CHK-SETTING-ENVELOPE rows of the D-20 setup table (built by bms_core/settings.py outside the oracle) become
  pseudo results SETTING-<name>-ENVELOPE of family SETTINGS after the scenarios: the FAIL stays in the counts and in
  the exit code (1), but the rows verify no DUT requirement, every scenario verdict stays as it was, and the suite
  result gives the DUT counts and the settings counts apart.
* The keys tier / profile / settings / provenance are written only when given; a tier-2 set carries the DEV-11 label.
* A Tier B run with a settings record lists the setting rows and judges the hazard-limit rows REQ-COV-SAFE-01 and
  REQ-CUV-SAFE-01 on plant.csv, plant-gated, beside the DUT's unchanged checks and verdict.
* Without the new inputs a suite or run record has exactly the keys and the evidence it had before: the fresh V0 suite
  has the committed digest of the regression baseline taken before the safety layer (V0_SUITE_DIGEST), and the fresh
  safety-set suite the digest of the suite this run recorded (SAFETY_SUITE_DIGEST); where the local baseline exists
  (runs/_safety_impl/baseline, git-ignored, so only on the machine that made it) the V0 suite is also compared with it
  result by result. In a clone the pinned digests are the only anchor.

The settings rows and records here have the shape of the plan's contract I (bms_core/settings.py envelope_checks and
settings_record); the last two tests feed the rows, the records and the effective sets of the real module (imported,
never skipped: the module is part of the tree).
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shutil
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pytest

import bms_core.adapters as adapters
import bms_core.evidence.suite as suite_mod
from bms_core import tier_b
from bms_core.cli import EXIT_DUT, EXIT_FAIL, EXIT_OK, _suite_exit_code, exit_code
from bms_core.evidence.suite import (PROFILE_TIER1, PROFILE_TIER2, SETTING_CHECK_ID, SETTINGS_FAMILY, SettingResult,
                                     calibration_profile, evaluate_scenario, is_tier2_set, provenance_block,
                                     reconcile, record_exit_checks, run_record_blocks, run_suite, setting_pseudo_results)
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.oracle.checks import CheckResult
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.safety_vocab import DEV11_LABEL, SETTING_ENVELOPE_REASON
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
PARAMS_SAFETY = ROOT / "dut" / "dut_params_safety_v2.json"
GEN_V0 = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
GEN_SAFETY = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-SAFETY-V0"
GEN_B = ROOT / "scenarios" / "generated_b" / "REQSET-M50T-3S4P-V0"
# the closed-loop scenarios as they were generated on stage S5 (byte copies, kept when scenarios/generated_b was
# regenerated on the shipped stage S7 on 2026-11-30): the scenarios the recorded runs of CL ran
GEN_B_S5 = ROOT / "tests" / "fixtures" / "generated_b_s5" / "REQSET-M50T-3S4P-V0"
CL = ROOT / "tests" / "fixtures" / "rejudge" / "closed_loop_3s4p"
DESC_V2 = ROOT / "dut" / "dut_v2_example.json"
BASELINE_V0 = ROOT / "runs" / "_safety_impl" / "baseline" / "suite_v0_v2" / "suite_result.json"
COMPARE_TOOL = ROOT / "tools" / "regression" / "compare_suites.py"
COND = {"ns": 3, "np": 4, "temperature_c": 25.0, "source": "declared on the command line"}   # as the CLI declares them
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")

# the keys a suite result and a scenario result had before the safety layer (Tier A run_suite, DUT judged)
OLD_SUITE_KEYS = {"created_utc", "dut_dll", "dut_dll_sha256", "dut_entry", "reqset_id", "reqset_sha256", "counts",
                  "by_family", "traceability", "traceability_basis", "results", "dut_check", "run_conditions",
                  "applicability"}
OLD_RESULT_KEYS = {"scenario_id", "family", "variant", "verifies", "expect", "verdict", "ticks", "reason_codes", "checks",
                   "scenario_sha256", "run_id"}
# the keys of a Tier B run record before the safety layer
OLD_RECORD_KEYS = {"run_id", "created_utc", "tier", "scenario", "reqset", "dut", "engine", "harness", "results", "artifacts"}
OLD_RECORD_RESULTS_KEYS = {"verdict", "basis", "checks", "plant_envelope", "designed_outcome_met", "applicability"}
SETTINGS_SHA = "5e771d9a" * 8
# no-trip scenarios of the safety snapshot whose seeded sensor noise (sigma = band / 20 around just inside the
# non-tripping side) still holds the 3 qualifying samples of a tier-2 row: the condition is met, so the budget is judged
NOISE_QUALIFIES = ("SCN-CUV-SENS-NOISE-01", "SCN-OCD-SENS-NOISE-01")
# suite_digest of the V0 Tier A suite of the regression baseline, taken at 90ef9a5 before the safety layer
# (runs/_safety_impl/baseline/suite_v0_v2: shipped v2 DLL, --ns 3 --np 4 --temperature 25; 167 PASS / 7 INCONCLUSIVE),
# and of the safety-set suite recorded in this run (runs/_safety_impl/WP9/suite_safety_v2; 166 PASS / 8 INCONCLUSIVE).
# A fresh suite gives the same digest; a change of any judged content changes it. If a change is intended, compare the
# old and the new suite with tools/regression/compare_suites.py, review the differences, then pin the new digest.
# Both suites were taken from local runs (git-ignored); to make them again:
#   V0, on commit 90ef9a5 with the shipped v2 DLL: python -P -m bms_core suite scenarios/generated/REQSET-M50T-3S4P-V0
#     --reqset requirements/REQSET-M50T-3S4P-V0.yaml --dut-params dut/dut_params_v2.json --ns 3 --np 4
#     --temperature 25 --out <dir>/suite_result.json
#   SAFETY, on the current tree: the same command with scenarios/generated/REQSET-M50T-3S4P-SAFETY-V0,
#     --reqset requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml and --dut-params dut/dut_params_safety_v2.json
V0_SUITE_DIGEST = "38265f3c638a7b0e4494fbd2731ea2eb6cb3ae954e36769c4d8b7233fcaa2d45"
SAFETY_SUITE_DIGEST = "2c5bcad42f8770407fa8e461138396d05e90e06fe85ca2a85c4c08d0a4b1bbea"
# what the digest leaves out: the time, the DLL path and identity and the build record (another checkout or a rebuild
# of the same source), the run ids, and applicability.rule (its wording changed with schema 1.1 by design); the same
# paths tools/regression/compare_suites.py ignores by default
DIGEST_KEYS = ("reqset_id", "reqset_sha256", "counts", "by_family", "traceability", "traceability_basis",
               "run_conditions")


def suite_digest(d: dict) -> str:
    """sha256 of the judged content of a saved suite result (a dict as json.loads returns it): DIGEST_KEYS, the
    applicability block without its rule text, and every result without its run id, sorted by (scenario id, sha256)."""
    body = {k: d.get(k) for k in DIGEST_KEYS}
    body["applicability"] = {k: v for k, v in (d.get("applicability") or {}).items() if k != "rule"}
    body["results"] = sorted(({k: v for k, v in r.items() if k != "run_id"} for r in d["results"]),
                             key=lambda r: (r["scenario_id"], r["scenario_sha256"]))
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------------------------- helpers
def _envelope_row(name="COV", req_id="REQ-COV-TRIP-01", setting="4.30", bound="<= 4.23 V", unit="V", source="user"):
    """A CHK-SETTING-ENVELOPE row in the shape of bms_core/settings.py envelope_checks (plan contract I)."""
    return CheckResult(SETTING_CHECK_ID, req_id, FAIL, expected={"bound": bound, "basis": "approved", "decision": "D-20"},
                       measured={"setting": setting, "unit": unit, "source": source, "name": name},
                       reason_code="SETTING_OUTSIDE_ENVELOPE", reason=SETTING_ENVELOPE_REASON, basis="assumed")


def _settings_record(tier=1, rows=(), sha=SETTINGS_SHA):
    """A settings record in the shape of bms_core/settings.py settings_record (plan contract I)."""
    return {"schema": "bms-sils/settings/1", "sha256": sha, "temperature_c": "25", "np": "4", "ns": "3",
            "concept": {"id": "SC-M50T-3S4P-V0", "version": "0.3.0", "sha256": "c0" * 32}, "tier": tier,
            "rows": [dict(r) for r in rows],
            "reqsets": {"tier1": {"id": "REQSET-M50T-3S4P-V0", "sha256": "0b" * 32, "path": str(V0), "reused": True},
                        "tier2": {"id": "REQSET-M50T-3S4P-SAFETY-V0", "sha256": "bd" * 32, "path": str(SAFETY),
                                  "reused": True}},
            "label": DEV11_LABEL if tier == 2 else None}


def _cfg(path: Path) -> DutConfig:
    p = json.loads(path.read_text(encoding="utf-8"))
    return DutConfig.from_flat(p["thresholds"], p["delays"])


def _specs(folder: Path) -> list[ScenarioSpec]:
    return [ScenarioSpec.load(p) for p in sorted(folder.glob("*.yaml"))]


def _budget(result) -> list[dict]:
    checks = result["checks"] if isinstance(result, dict) else result.checks
    return [c for c in checks if c["check_id"] == "CHK-REACTION-BUDGET"]


def _json(d: dict) -> dict:
    """A dict as it is saved and read back (suite_result.json, run_record.json)."""
    return json.loads(json.dumps(d, default=str))


@pytest.fixture(scope="module")
def v0():
    return load_requirement_set(V0)


@pytest.fixture(scope="module")
def safety():
    return load_requirement_set(SAFETY)


# ----------------------------------------------------------------------------------------------- a v2 DUT model
def _fake_dut(late: int = 0):
    """run_sequence of a small v2 protection model (the contract of dut/interface/bms_dut_v2.h, no DLL): a channel
    trips on the N-th consecutive qualifying sample (``late`` ticks later on request) and recovers on the M-th
    recovery-qualifying one; permissions by REQ-FET-LOGIC-01/02; fault-mask bit = slot index; status 0."""
    ops = {"COV": (0, ">="), "CUV": (1, "<="), "OCC": (2, ">="), "OCD": (2, "<="), "OT": (3, ">="), "UT": (3, "<=")}

    def run(dll, cfg, stim, ts_s=0.1, **kw):
        stim = np.asarray(stim, dtype=np.float64)
        n = len(stim)
        x = stim.astype(np.float32)
        log = {"t": np.arange(n) * ts_s, "ts_s": ts_s, "max_group_voltage_v": x[:, 0].astype(np.float64),
               "min_group_voltage_v": x[:, 1].astype(np.float64), "pack_current_a": x[:, 2].astype(np.float64),
               "temperature_c": x[:, 3].astype(np.float64) if stim.shape[1] > 3 else np.full(n, 25.0)}
        trip = {}
        for bit, ch in enumerate(("COV", "CUV", "OCC", "OCD", "OT", "UT")):
            c = getattr(cfg, ch.lower())
            col, op = ops[ch]
            sig = x[:, col] if col < x.shape[1] else np.full(n, 25.0, dtype=np.float32)
            hit = sig >= np.float32(c.trip) if op == ">=" else sig <= np.float32(c.trip)
            back = sig <= np.float32(c.recovery) if op == ">=" else sig >= np.float32(c.recovery)
            state, cnt, out = 0, 0, np.zeros(n, dtype=np.int64)
            for k in range(n):
                if not state:
                    cnt = cnt + 1 if hit[k] else 0
                    if cnt >= int(c.trip_delay_ticks) + late:
                        state, cnt = 1, 0
                else:
                    cnt = cnt + 1 if back[k] else 0
                    if cnt >= int(c.recovery_delay_ticks):
                        state, cnt = 0, 0
                out[k] = state
            trip[ch] = out
            log[f"trip_{ch.lower()}"] = out
            log[f"count_{ch.lower()}"] = np.zeros(n, dtype=np.int64)
        log["charge_enable"] = 1 - (trip["COV"] | trip["OCC"] | trip["OT"] | trip["UT"])
        log["discharge_enable"] = 1 - (trip["CUV"] | trip["OCD"] | trip["OT"] | trip["UT"])
        log["fault_mask"] = sum(trip[ch] << bit for bit, ch in enumerate(("COV", "CUV", "OCC", "OCD", "OT", "UT")))
        log["status"] = np.zeros(n, dtype=np.int64)
        return log
    return run


def _judge(spec_path: Path, rs, cfg_path: Path, monkeypatch, late: int = 0):
    monkeypatch.setattr(suite_mod, "run_sequence", _fake_dut(late))
    spec = ScenarioSpec.load(spec_path)
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    verdict, checks, _ = evaluate_scenario(None, _cfg(cfg_path), spec, req_by_id, rs, ts_s=rs.ts_s, conditions=COND)
    return verdict, checks


# ----------------------------------------------------------------------------------------------- dispatch, Tier A
def test_reaction_budget_is_judged_only_for_rows_that_carry_it(monkeypatch, v0, safety):
    """The tier-2 COV row (budget 4 ticks) gets CHK-REACTION-BUDGET; the V0 COV row and the copied UT row get none."""
    verdict, checks = _judge(GEN_SAFETY / "SCN-COV-THR-AT-01.yaml", safety, PARAMS_SAFETY, monkeypatch)
    assert verdict == PASS, [(c.check_id, c.verdict, c.reason_code) for c in checks]
    rb = [c for c in checks if c.check_id == "CHK-REACTION-BUDGET"]
    assert len(rb) == 1 and rb[0].req_id == "REQ-COVS-TRIP-01" and rb[0].verdict == PASS and rb[0].reason_code == "OK"
    assert rb[0].measured == {"k_first": 10, "k_trip": 12, "d": 1, "n_ticks": 4}
    assert rb[0].expected == {"budget_ticks": 4, "formula": "(k_trip - k_first) + 1 + d"} and rb[0].basis == "approved"
    # rows without reaction_budget: nothing new
    for spec_path, rs, params in ((GEN_V0 / "SCN-COV-THR-AT-01.yaml", v0, PARAMS_V2),
                                  (GEN_SAFETY / "SCN-UT-THR-AT-01.yaml", safety, PARAMS_SAFETY),
                                  (GEN_SAFETY / "SCN-FS-INPUT-NAN-I-01.yaml", safety, PARAMS_SAFETY)):
        verdict, checks = _judge(spec_path, rs, params, monkeypatch)
        assert "CHK-REACTION-BUDGET" not in [c.check_id for c in checks], spec_path.name
    # one tick late: the budget is exceeded (n = 5) and the trip is late
    verdict, checks = _judge(GEN_SAFETY / "SCN-COV-THR-AT-01.yaml", safety, PARAMS_SAFETY, monkeypatch, late=1)
    by = {c.check_id: c for c in checks}
    assert verdict == FAIL
    assert (by["CHK-REACTION-BUDGET"].verdict, by["CHK-REACTION-BUDGET"].reason_code) == (FAIL, "REACTION_BUDGET_EXCEEDED")
    assert by["CHK-REACTION-BUDGET"].measured["n_ticks"] == 5
    assert (by["CHK-TRIP-LATENCY"].verdict, by["CHK-TRIP-LATENCY"].reason_code) == (FAIL, "LATE_TRIP")


def test_reaction_budget_needs_the_actuator_row_of_the_set(monkeypatch, safety):
    """d comes from the set's actuator row (REQ-ACT-DELAY-01, delay_ticks 1); a set without a usable one gives
    INCONCLUSIVE NO_ACTUATOR_MODEL instead of a guessed delay."""
    rs = copy.copy(safety)
    rs.requirements = [r for r in safety.requirements if r.kind != "actuator"]
    _, checks = _judge(GEN_SAFETY / "SCN-COV-THR-AT-01.yaml", rs, PARAMS_SAFETY, monkeypatch)
    rb = [c for c in checks if c.check_id == "CHK-REACTION-BUDGET"]
    assert [(c.verdict, c.reason_code) for c in rb] == [(INCONCLUSIVE, "NO_ACTUATOR_MODEL")]


@pytest.mark.parametrize("expect, code, verdict", [
    ("no_trip", "CONDITION_NEVER_MET", PASS),
    ("trip_if_observable", "CONDITION_NEVER_MET", PASS),
    ("fail_safe", "FAILSAFE_BEFORE_CONDITION", PASS),
    ("trip", "CONDITION_NEVER_MET", INCONCLUSIVE),          # a trip scenario whose condition is never met is a gap
    ("no_trip", "ONSET_AMBIGUOUS", INCONCLUSIVE),           # only the designed code is reconciled
    ("fail_safe", "CONDITION_NEVER_MET", INCONCLUSIVE),
])
def test_designed_outcomes_of_the_reaction_budget(expect, code, verdict):
    c = CheckResult("CHK-REACTION-BUDGET", "REQ-COVS-TRIP-01", INCONCLUSIVE, reason_code=code, reason="r")
    out = reconcile([c], expect)[0]
    assert out.verdict == verdict
    assert out.reason_code == ("NOT_REACHED_BY_DESIGN" if verdict == PASS else code)


# ----------------------------------------------------------------------------------------------- suites with the DLL
@pytest.fixture(scope="module")
def safety_suite(safety):
    if not DEFAULT_DLL_V2.exists():
        pytest.skip("v2 DUT DLL not built")
    return run_suite(_specs(GEN_SAFETY), safety, _cfg(PARAMS_SAFETY), DEFAULT_DLL_V2, conditions=COND)


@pytest.fixture(scope="module")
def v0_suite(v0):
    if not DEFAULT_DLL_V2.exists():
        pytest.skip("v2 DUT DLL not built")
    return run_suite(_specs(GEN_V0), v0, _cfg(PARAMS_V2), DEFAULT_DLL_V2, conditions=COND)


@needs_v2
def test_safety_suite_judges_the_budget_on_every_tier2_trip_scenario(safety_suite, safety):
    tier2 = {r.id for r in safety.requirements if "reaction_budget" in r.data}
    assert tier2 == {"REQ-COVS-TRIP-01", "REQ-CUVS-TRIP-01", "REQ-OCCS-TRIP-01", "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-01",
                     "REQ-OCDS-TRIP-02", "REQ-OCDS-TRIP-03", "REQ-OTS-TRIP-01"}
    applicable = {"REQ-COVS-TRIP-01", "REQ-CUVS-TRIP-01", "REQ-OCCS-TRIP-01", "REQ-OCDS-TRIP-01", "REQ-OTS-TRIP-01"}
    seen = 0
    for r in safety_suite.results:
        rb = _budget(r)
        want = sorted(set(r.verifies) & applicable)
        assert sorted(c["req_id"] for c in rb) == want, r.scenario_id
        assert all(c["verdict"] == PASS for c in rb), (r.scenario_id, rb)
        seen += len(rb)
        if want and r.family in ("THR", "TIM") and r.variant in ("AT", "JUSTABOVE", "FAR", "N", "N+1", "INTERRUPT",
                                                                 "ONSET-SHIFT"):
            assert [(c["reason_code"], c["measured"]["n_ticks"]) for c in rb] == [("OK", 4)], r.scenario_id
            assert rb[0]["expected"] == {"budget_ticks": 4, "formula": "(k_trip - k_first) + 1 + d"}
        if r.expect == "no_trip" and rb and r.scenario_id not in NOISE_QUALIFIES:
            assert [c["reason_code"] for c in rb] == ["NOT_REACHED_BY_DESIGN"], r.scenario_id
            assert rb[0]["reason"].startswith("designed outcome of a 'no_trip' scenario")
        if r.scenario_id in NOISE_QUALIFIES:
            # the seeded noise holds 3 samples on the tripping side from tick 12: the DUT reacts in time (n = 4)
            assert [(c["reason_code"], c["measured"]["k_first"], c["measured"]["n_ticks"]) for c in rb] == [("OK", 12, 4)]
        if "REQ-UT-TRIP-01" in r.verifies:
            assert "REQ-UT-TRIP-01" not in [c["req_id"] for c in rb]
    assert seen == 141
    budget = [c for r in safety_suite.results for c in _budget(r)]
    assert sum(c["reason_code"] == "OK" for c in budget) == 102
    assert sum(c["reason_code"] == "NOT_REACHED_BY_DESIGN" for c in budget) == 39
    assert safety_suite.counts == {PASS: 166, INCONCLUSIVE: 8}


@needs_v2
def test_the_safety_suite_carries_the_dev11_label_and_no_other_new_key(safety_suite):
    d = _json(safety_suite.to_dict())
    assert d["profile"] == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    assert set(d) == OLD_SUITE_KEYS | {"profile"}
    assert all(set(r) == OLD_RESULT_KEYS for r in d["results"])
    # the same judged content as the safety-set suite this run recorded
    assert suite_digest(d) == SAFETY_SUITE_DIGEST


@needs_v2
def test_v0_suite_is_unchanged_without_the_new_inputs(v0_suite):
    """No new key, no CHK-REACTION-BUDGET, the pinned counts, and the same evidence as the regression baseline taken
    before the safety layer: its committed digest always, and result by result (tools/regression/compare_suites.py)
    where the local baseline exists. The digest makes the check independent of the git-ignored runs/ folder."""
    d = _json(v0_suite.to_dict())
    assert set(d) == OLD_SUITE_KEYS
    assert all(set(r) == OLD_RESULT_KEYS for r in d["results"])
    assert not any(_budget(r) for r in d["results"])
    assert not any(r["family"] == SETTINGS_FAMILY for r in d["results"])
    assert d["counts"] == {PASS: 167, INCONCLUSIVE: 7}
    assert suite_digest(d) == V0_SUITE_DIGEST, ("the V0 suite differs from the regression baseline; compare it with "
                                                "tools/regression/compare_suites.py")
    if BASELINE_V0.is_file():                     # a finer diff on a machine that has the baseline
        spec = importlib.util.spec_from_file_location("compare_suites", COMPARE_TOOL)
        cs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cs)
        _, base = cs.load_suite(BASELINE_V0)
        assert suite_digest(base) == V0_SUITE_DIGEST
        report = cs.compare_suites(base, d)
        assert report["identical"], json.dumps(report["counts"]) + json.dumps(report.get("results", [])[:3],
                                                                              default=str)[:2000]
        assert report["counts"]["matched"] == 174


def test_the_suite_digest_sees_judged_content_and_ignores_time_paths_and_rule_text():
    """The digest of the regression anchor: it changes with a verdict, a check or a result, and stays the same for a
    new time, another DLL path, another run id, a reordered result list or the rule text of the applicability block."""
    d = {"created_utc": "2026-11-10T00:00:00+00:00", "dut_dll": "C:/a/bms_dut_v2.dll", "dut_dll_sha256": "aa" * 32,
         "reqset_id": "REQSET-X", "reqset_sha256": "bb" * 32, "counts": {PASS: 2}, "by_family": {"THR": {PASS: 2}},
         "traceability": {}, "traceability_basis": "checks", "run_conditions": COND,
         "applicability": {"rule": "old wording", "not_applicable": []},
         "results": [{"scenario_id": "SCN-B", "scenario_sha256": "2", "verdict": PASS, "run_id": "", "checks": []},
                     {"scenario_id": "SCN-A", "scenario_sha256": "1", "verdict": PASS, "run_id": "", "checks": [
                         {"check_id": "CHK-TRIP-LATENCY", "verdict": PASS, "measured": {"latency_ticks": 3}}]}]}
    base = suite_digest(d)
    same = copy.deepcopy(d)
    same.update(created_utc="2026-12-01T00:00:00+00:00", dut_dll="D:/b/x.dll", dut_dll_sha256="cc" * 32)
    same["applicability"]["rule"] = "new wording"
    same["results"].reverse()
    same["results"][0]["run_id"] = "RUN-1"
    assert suite_digest(same) == base
    for edit in (lambda x: x["results"][1].update(verdict=FAIL),
                 lambda x: x["results"][1]["checks"][0]["measured"].update(latency_ticks=4),
                 lambda x: x["results"].pop(0),
                 lambda x: x["counts"].update({PASS: 3}),
                 lambda x: x["applicability"]["not_applicable"].append("REQ-X")):
        changed = copy.deepcopy(d)
        edit(changed)
        assert suite_digest(changed) != base


@needs_v2
def test_an_abnormal_setting_adds_one_fail_row_and_keeps_every_scenario_verdict(v0, v0_suite):
    """COV 4.30 V (envelope <= 4.23 V): exactly one SETTING-COV-ENVELOPE FAIL after the 174 scenarios, every scenario
    result as without settings, exit code 1, and the DUT counts and the settings counts given apart."""
    row = _envelope_row()
    rec = _settings_record(tier=1, rows=[{"name": "COV", "tier": 1, "typed": "4.30", "value": "4.30", "source": "user",
                                          "bound": {"op": "<=", "value": "4.23", "unit": "V", "basis": "approved"},
                                          "abnormal": True}])
    sr = run_suite(_specs(GEN_V0), v0, _cfg(PARAMS_V2), DEFAULT_DLL_V2, conditions=COND, setting_checks=[row], settings=rec)
    assert len(sr.results) == 175
    plain = [asdict(r) for r in v0_suite.results]
    assert [asdict(r) for r in sr.results[:174]] == plain                      # every scenario result unchanged
    last = sr.results[-1]
    assert isinstance(last, SettingResult) and last.scenario_id == "SETTING-COV-ENVELOPE"
    assert (last.family, last.variant, last.verifies, last.verdict, last.ticks) == (SETTINGS_FAMILY, "COV", [], FAIL, 0)
    assert [c["check_id"] for c in last.checks] == [SETTING_CHECK_ID] and last.reason_codes == ["SETTING_OUTSIDE_ENVELOPE"]
    assert last.scenario_sha256 == SETTINGS_SHA
    assert sr.counts == {PASS: 167, INCONCLUSIVE: 7, FAIL: 1}
    assert sr.dut_counts == v0_suite.counts == {PASS: 167, INCONCLUSIVE: 7}
    assert sr.setting_counts == {FAIL: 1} and sr.abnormal_settings == 1
    assert sr.by_family()[SETTINGS_FAMILY] == {FAIL: 1}
    # the exit code through the CLI's own paths: 1 (D-20(4)); 0 without the row
    assert _suite_exit_code(sr.results) == EXIT_FAIL and _suite_exit_code(v0_suite.results) == EXIT_OK
    d = _json(sr.to_dict())
    assert _suite_exit_code(d["results"]) == EXIT_FAIL
    assert exit_code([r["verdict"] for r in d["results"]]) == EXIT_FAIL
    assert set(d) == OLD_SUITE_KEYS | {"profile", "settings", "provenance", "dut_counts", "setting_counts"}
    assert d["dut_counts"] == {PASS: 167, INCONCLUSIVE: 7} and d["setting_counts"] == {FAIL: 1}
    assert d["settings"] == rec and d["provenance"] == {"settings": {"sha256": SETTINGS_SHA}}
    assert d["profile"] == {"role": PROFILE_TIER1, "label": None}
    assert d["results"][-1]["setting"] == {"name": "COV", "tier": 1, "value": "4.30", "bound": "4.23", "unit": "V",
                                           "inside_when": "<=", "source": "user"}
    # traceability: the DUT's verdicts of REQ-COV-TRIP-01 are unchanged; the setting row is an observation beside them
    t_plain, t_set = v0_suite.traceability()["REQ-COV-TRIP-01"], sr.traceability()["REQ-COV-TRIP-01"]
    assert (t_set[PASS], t_set[FAIL], t_set[INCONCLUSIVE]) == (t_plain[PASS], t_plain[FAIL], t_plain[INCONCLUSIVE])
    assert t_set["observed"][FAIL] == 1 and t_set["observed_scenarios"] == ["SETTING-COV-ENVELOPE"]
    assert {k: v for k, v in sr.traceability().items() if k != "REQ-COV-TRIP-01"} == \
        {k: v for k, v in v0_suite.traceability().items() if k != "REQ-COV-TRIP-01"}


# ----------------------------------------------------------------------------------------------- pseudo results
def test_setting_pseudo_results_have_the_contract_shape():
    rows = [_envelope_row(),
            _envelope_row("OCDS", "REQ-OCDS-TRIP-01", "-35.00", "abs<= 34.92 A", "A", "user"),
            _envelope_row("UT", "REQ-UT-TRIP-01", "-25", ">= -20.0 degC", "degC", "user")]
    rec = _settings_record(tier=2, rows=[{"name": "OCDS", "tier": 2,
                                          "bound": {"op": "abs<=", "value": "34.92", "unit": "A", "basis": "approved"}}])
    out = setting_pseudo_results(rows, rec)
    assert [r.scenario_id for r in out] == ["SETTING-COV-ENVELOPE", "SETTING-OCDS-ENVELOPE", "SETTING-UT-ENVELOPE"]
    for r, row in zip(out, rows):
        d = asdict(r)
        assert set(d) == OLD_RESULT_KEYS | {"setting"}
        assert (d["family"], d["verifies"], d["expect"], d["verdict"], d["ticks"], d["run_id"]) == \
            (SETTINGS_FAMILY, [], "setting_inside_envelope", FAIL, 0, "")
        assert d["checks"] == [row.to_dict()] and d["scenario_sha256"] == SETTINGS_SHA
    assert out[1].setting == {"name": "OCDS", "tier": 2, "value": "-35.00", "bound": "34.92", "unit": "A",
                              "inside_when": "abs<=", "source": "user"}
    # a name the record does not list: the bound comes from the row's own text, the tier from the record
    assert out[2].setting == {"name": "UT", "tier": 2, "value": "-25", "bound": "-20.0", "unit": "degC",
                              "inside_when": ">=", "source": "user"}
    assert setting_pseudo_results(None, rec) == [] and setting_pseudo_results([], None) == []
    assert setting_pseudo_results([rows[0].to_dict()], None)[0].scenario_sha256 == ""


def test_the_setting_block_reads_the_row_data_before_its_bound_text():
    """Without a settings record the bound of a setting block comes from the row's own data (expected.inside_when and
    bound_value, as bms_core/settings.py writes them); a row without them is read from its bound text, in the machine
    form ('abs<= 34.92 A') or in the display form of the setup table ('|value| <= 34.92 A', design 4.4.1)."""
    display = _envelope_row("OCDS", "REQ-OCDS-TRIP-01", "-35.00", "|value| <= 34.92 A", "A")
    machine = _envelope_row("OCDS", "REQ-OCDS-TRIP-01", "-35.00", "abs<= 34.92 A", "A")
    data = _envelope_row("OCDS", "REQ-OCDS-TRIP-01", "-35.00", "a text the reader never parses", "A")
    data.expected.update(inside_when="abs<=", bound_value="34.92")
    ot = _envelope_row("OT", "REQ-OT-TRIP-01", "60", "<= 57 °C", "degC")
    want = {"name": "OCDS", "tier": None, "value": "-35.00", "bound": "34.92", "unit": "A", "inside_when": "abs<=",
            "source": "user"}
    for row in (display, machine, data):
        assert setting_pseudo_results([row], None)[0].setting == want, row.expected
    assert setting_pseudo_results([ot], None)[0].setting == {**want, "name": "OT", "value": "60", "bound": "57",
                                                            "unit": "degC", "inside_when": "<="}


def test_only_setting_envelope_rows_become_pseudo_results():
    with pytest.raises(ValueError, match="CHK-SETTING-ENVELOPE"):
        setting_pseudo_results([CheckResult("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01", FAIL)], _settings_record())
    nameless = _envelope_row()
    nameless.measured = {"setting": "4.30", "unit": "V", "source": "user"}
    with pytest.raises(ValueError, match="must name its setting"):
        setting_pseudo_results([nameless], _settings_record())
    with pytest.raises(TypeError):
        setting_pseudo_results(["CHK-SETTING-ENVELOPE"], _settings_record())


# ----------------------------------------------------------------------------------------------- keys only when given
@pytest.fixture
def no_dll(tmp_path):
    """A DLL path with nothing behind it: open_dut gives DUT_BUILD_FAILED and no DLL is needed to exercise run_suite."""
    return tmp_path / "missing" / "bms_dut_v2.dll"


def _two_v0_specs():
    return [ScenarioSpec.load(GEN_V0 / "SCN-COV-THR-AT-01.yaml"), ScenarioSpec.load(GEN_V0 / "SCN-OCD-THR-AT-01.yaml")]


def test_new_keys_appear_only_when_their_input_is_given(v0, no_dll):
    cfg = _cfg(PARAMS_V2)
    plain = _json(run_suite(_two_v0_specs(), v0, cfg, no_dll, conditions=COND, isolate=False).to_dict())
    assert set(plain) == OLD_SUITE_KEYS | {"dut_problem"}
    concept = {"id": "SC-M50T-3S4P-V0", "version": "0.3.0", "sha256": "98" * 32}
    d = _json(run_suite(_two_v0_specs(), v0, cfg, no_dll, conditions=COND, isolate=False, tier="A",
                        provenance={"safety_concept": concept}).to_dict())
    assert set(d) == OLD_SUITE_KEYS | {"dut_problem", "tier", "provenance"}
    assert d["tier"] == "A" and d["provenance"] == {"safety_concept": concept}
    assert [r["checks"] for r in d["results"]] == [r["checks"] for r in plain["results"]]
    d = _json(run_suite(_two_v0_specs(), v0, cfg, no_dll, conditions=COND, isolate=False,
                        profile={"role": PROFILE_TIER1, "label": None}).to_dict())
    assert set(d) == OLD_SUITE_KEYS | {"dut_problem", "profile"}
    # a settings record without abnormal settings: the record, the counts apart, no pseudo result
    d = _json(run_suite(_two_v0_specs(), v0, cfg, no_dll, conditions=COND, isolate=False, settings=_settings_record(),
                        setting_checks=[]).to_dict())
    assert set(d) == OLD_SUITE_KEYS | {"dut_problem", "settings", "provenance", "profile", "dut_counts", "setting_counts"}
    assert d["setting_counts"] == {} and d["dut_counts"] == d["counts"] == {INCONCLUSIVE: 2}
    assert len(d["results"]) == 2
    # refused inputs
    with pytest.raises(ValueError, match="harness tier"):
        run_suite(_two_v0_specs(), v0, cfg, no_dll, tier="B")
    with pytest.raises(ValueError, match="settings record"):
        run_suite(_two_v0_specs(), v0, cfg, no_dll, settings="settings.json")
    with pytest.raises(ValueError, match="safety_concept"):
        run_suite(_two_v0_specs(), v0, cfg, no_dll, provenance={"safety_concept": {"id": "SC-M50T-3S4P-V0"}})
    with pytest.raises(ValueError, match="profile"):
        run_suite(_two_v0_specs(), v0, cfg, no_dll, profile={"role": "tier3"})


def test_a_setting_fail_is_kept_when_the_dut_cannot_be_judged(v0, no_dll):
    """D-20(4): the setting row FAILs whatever the DUT does; with a DUT that cannot be judged the scenarios stay
    INCONCLUSIVE DUT_BUILD_FAILED (exit code 3 alone) and the setting row makes it 1 (a FAIL wins over 3)."""
    cfg = _cfg(PARAMS_V2)
    sr = run_suite(_two_v0_specs(), v0, cfg, no_dll, conditions=COND, isolate=False, setting_checks=[_envelope_row()],
                   settings=_settings_record())
    assert [r.verdict for r in sr.results] == [INCONCLUSIVE, INCONCLUSIVE, FAIL]
    assert sr.dut_problem_codes == ["DUT_BUILD_FAILED"] and sr.dut_counts == {INCONCLUSIVE: 2}
    assert _suite_exit_code(sr.results) == EXIT_FAIL
    assert _suite_exit_code(sr.results[:2]) == EXIT_DUT


def test_calibration_profile_names_tier2_sets_with_the_dev11_label(v0, safety):
    poc = load_requirement_set(POC)
    assert calibration_profile(v0) is None and calibration_profile(poc) is None
    assert not is_tier2_set(v0) and not is_tier2_set(poc) and is_tier2_set(safety)
    assert calibration_profile(safety) == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    assert calibration_profile(safety, settings=_settings_record(tier=2)) == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    assert calibration_profile(v0, settings=_settings_record(tier=1)) == {"role": PROFILE_TIER1, "label": None}
    assert calibration_profile(v0, profile={"role": PROFILE_TIER1, "label": "x"}) == {"role": PROFILE_TIER1, "label": "x"}
    # a settings record of the other tier than the set is a caller error, never a silent relabel
    with pytest.raises(ValueError, match="tier"):
        calibration_profile(safety, settings=_settings_record(tier=1))
    with pytest.raises(ValueError, match="tier"):
        calibration_profile(v0, settings=_settings_record(tier=2))


def test_provenance_and_run_record_blocks(v0, safety):
    concept = {"id": "SC-M50T-3S4P-V0", "version": "0.3.0", "sha256": "98" * 32}
    assert provenance_block(None) is None and provenance_block({}) is None
    assert provenance_block({"safety_concept": concept}) == {"safety_concept": concept}
    assert provenance_block(None, _settings_record()) == {"settings": {"sha256": SETTINGS_SHA}}
    assert provenance_block({"safety_concept": concept}, _settings_record()) == \
        {"safety_concept": concept, "settings": {"sha256": SETTINGS_SHA}}
    with pytest.raises(ValueError):
        provenance_block(["SC-M50T-3S4P-V0"])
    assert run_record_blocks(v0) == ({}, {})
    assert run_record_blocks(safety) == ({"profile": {"role": PROFILE_TIER2, "label": DEV11_LABEL}}, {})
    top, res = run_record_blocks(v0, settings=_settings_record(), setting_checks=[_envelope_row()],
                                 provenance={"safety_concept": concept})
    assert set(top) == {"profile", "settings", "provenance"} and top["provenance"]["settings"] == {"sha256": SETTINGS_SHA}
    assert res == {"setting_checks": [_envelope_row().to_dict()]}


# ----------------------------------------------------------------------------------------------- Tier B
def _write_run(folder: Path, *, cut_t: float, n: int = 40, trip_from: int = 12, step_at: int = 10) -> Path:
    """A synthetic closed-loop run folder: the max group voltage steps to 4.25 V at tick ``step_at``, COV is tripped
    with the charge permission 0 from ``trip_from``, and the plant charge current (5 A) flows until ``cut_t``."""
    folder.mkdir(parents=True, exist_ok=True)
    cols = ["t", "max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c", "status", "trip_cov",
            "trip_cuv", "trip_occ", "trip_ocd", "trip_ot", "trip_ut", "charge_enable", "discharge_enable", "fault_mask"]
    lines = [",".join(cols)]
    for k in range(n):
        v = 4.25 if k >= step_at else 4.10
        trip = 1 if k >= trip_from else 0
        lines.append(",".join(str(x) for x in (round(k * 0.1, 10), v, 4.0, 5.0 if not trip else 0.0, 25.0, 0, trip, 0, 0,
                                               0, 0, 0, 1 - trip, 1, trip)))
    (folder / "signals.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    t = np.round(np.arange(0.0, n * 0.1, 0.01), 6)
    i = np.where(t <= cut_t + 1e-12, 5.0, 0.0)
    plant = ["t,v_group_1,v_group_2,v_group_3,i_pack_a,i_cmd_a"]
    plant += [f"{a},4.24,4.0,4.0,{b},5.0" for a, b in zip(t, i)]
    (folder / "plant.csv").write_text("\n".join(plant) + "\n", encoding="utf-8")
    return folder


def test_tier_b_judges_the_budget_with_the_plant_cut(tmp_path, safety, v0):
    spec = ScenarioSpec(id="SCN-CL-COVS-TEST-01", tier="B", verifies=["REQ-COVS-TRIP-01"], expect="trip")
    _, checks, _ = tier_b.judge_tier_b_full(spec, safety, _write_run(tmp_path / "ok", cut_t=1.3))
    rb = [c for c in checks if c.check_id == "CHK-REACTION-BUDGET"]
    assert [(c.verdict, c.reason_code) for c in rb] == [(PASS, "OK")]
    assert rb[0].expected == {"budget_ticks": 4, "formula": "(k_cut - k_first) + 1"}
    assert rb[0].measured == {"k_first": 10, "k_trip": 12, "k_cut": 13, "n_ticks": 4}
    assert rb[0].tolerance["residual_current_a"] == 0.1
    _, checks, _ = tier_b.judge_tier_b_full(spec, safety, _write_run(tmp_path / "late", cut_t=1.4))
    rb = [c for c in checks if c.check_id == "CHK-REACTION-BUDGET"]
    assert [(c.verdict, c.reason_code, c.measured["n_ticks"]) for c in rb] == [(FAIL, "REACTION_BUDGET_EXCEEDED", 5)]
    # the same logs judged against a V0 row: no budget, no new check
    spec_v0 = ScenarioSpec(id="SCN-CL-COV-TEST-01", tier="B", verifies=["REQ-COV-TRIP-01"], expect="trip")
    _, checks, _ = tier_b.judge_tier_b_full(spec_v0, v0, tmp_path / "ok")
    assert "CHK-REACTION-BUDGET" not in [c.check_id for c in checks]


@pytest.fixture
def recorded_engine(monkeypatch):
    """A fake closed loop that returns one of the 14 recorded 3S4P runs (tests/fixtures/rejudge)."""
    def install(run_id: str):
        def fake_batch(job_file, out_dir, **kw):
            for f in ("signals.csv", "plant.csv", "result.json"):
                shutil.copyfile(CL / run_id / f, Path(out_dir) / f)
            return {"engine_status": "ok", "ticks": 101, "cell_stage": "S5"}
        monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
        monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    return install


def _desc() -> dict:
    return json.loads(DESC_V2.read_text(encoding="utf-8"))


def _params() -> dict:
    return json.loads(PARAMS_V2.read_text(encoding="utf-8"))


@pytest.mark.parametrize("run_id, scenario, inside", [
    ("RUN-20261103-0009", "SCN-CL-OCD-VALIDITY-INSIDE-01", True),
    ("RUN-20261103-0001", "SCN-CL-COV-CHARGE-01", False),
])
def test_a_tier_b_run_with_settings_lists_the_setting_rows_and_the_hazard_limits(tmp_path, v0, recorded_engine, run_id,
                                                                                 scenario, inside):
    recorded_engine(run_id)
    spec = ScenarioSpec.load(GEN_B_S5 / f"{scenario}.yaml")     # the scenario the recorded run ran (S5), not today's
    plain = tier_b.run_tier_b(spec, v0, _desc(), _params(), out_dir=tmp_path / "plain", coverage=False, host_check=False)
    assert set(plain) == OLD_RECORD_KEYS and set(plain["results"]) == OLD_RECORD_RESULTS_KEYS
    concept = {"id": "SC-M50T-3S4P-V0", "version": "0.3.0", "sha256": "98" * 32}
    rec = _settings_record(tier=1)
    row = _envelope_row()
    out = tier_b.run_tier_b(spec, v0, _desc(), _params(), out_dir=tmp_path / "set", coverage=False, host_check=False,
                            settings=rec, setting_checks=[row], provenance={"safety_concept": concept})
    assert set(out) == OLD_RECORD_KEYS | {"profile", "settings", "provenance"}
    assert set(out["results"]) == OLD_RECORD_RESULTS_KEYS | {"setting_checks", "hazard_limit_checks"}
    assert out["settings"] == rec and out["profile"] == {"role": PROFILE_TIER1, "label": None}
    assert out["provenance"] == {"safety_concept": concept, "settings": {"sha256": SETTINGS_SHA}}
    assert out["results"]["setting_checks"] == [row.to_dict()]
    # the DUT's evidence is untouched
    for key in ("verdict", "basis", "checks", "plant_envelope", "designed_outcome_met"):
        assert out["results"][key] == plain["results"][key], key
    # the hazard limits are judged whatever the scenario verifies, plant-gated
    hz = out["results"]["hazard_limit_checks"]
    bounds = {c["req_id"]: c for c in hz if c["check_id"] == "CHK-OUTCOME-BOUND"}
    assert sorted(bounds) == ["REQ-COV-SAFE-01", "REQ-CUV-SAFE-01"]
    gate = [c for c in hz if c["check_id"] == "CHK-PLANT-VALIDITY"]
    assert len(gate) == 1 and gate[0]["req_id"] == "REQ-COV-SAFE-01,REQ-CUV-SAFE-01"
    if inside:
        assert all(c["verdict"] == PASS for c in bounds.values()) and gate[0]["verdict"] == PASS
    else:
        assert all((c["verdict"], c["reason_code"]) == (INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY") for c in bounds.values())
        assert gate[0]["verdict"] == INCONCLUSIVE
    on_disk = json.loads((tmp_path / "set" / "run_record.json").read_text(encoding="utf-8"))
    assert on_disk["results"]["hazard_limit_checks"] == hz and on_disk["settings"] == rec
    # the run's exit code as the CLI computes it today counts the DUT only; with the rows listed beside it
    # (record_exit_checks), the abnormal setting makes it 1; a record without settings gives its checks as before
    assert exit_code([out["results"]["verdict"]], out["results"]["checks"]) == exit_code([plain["results"]["verdict"]],
                                                                                         plain["results"]["checks"])
    assert exit_code([out["results"]["verdict"]], record_exit_checks(out)) == EXIT_FAIL
    assert record_exit_checks(plain) == plain["results"]["checks"]
    assert record_exit_checks(out) == out["results"]["checks"] + [row.to_dict()] + hz


def test_a_hazard_limit_beyond_its_bound_fails_inside_the_validity_map(tmp_path, v0):
    folder = _write_run(tmp_path / "run", cut_t=1.3)
    text = (folder / "plant.csv").read_text(encoding="utf-8").replace(",4.24,", ",4.26,", 1)
    (folder / "plant.csv").write_text(text, encoding="utf-8")
    inside = {"status": "inside", "basis": "test envelope", "stage": "S5", "declared": {}, "measured": {}}
    hz = {(c.check_id, c.req_id): c for c in tier_b.hazard_limit_checks(v0, folder, envelope=inside)}
    assert (hz[("CHK-OUTCOME-BOUND", "REQ-COV-SAFE-01")].verdict,
            hz[("CHK-OUTCOME-BOUND", "REQ-COV-SAFE-01")].reason_code) == (FAIL, "BOUND_VIOLATED")
    assert hz[("CHK-OUTCOME-BOUND", "REQ-CUV-SAFE-01")].verdict == PASS
    assert hz[("CHK-PLANT-VALIDITY", "REQ-COV-SAFE-01,REQ-CUV-SAFE-01")].verdict == PASS
    # beside a passing DUT verdict, the hazard limit gives the run exit code 1 (D-20(5))
    record = {"results": {"verdict": PASS, "checks": [], "hazard_limit_checks": [c.to_dict() for c in hz.values()]}}
    assert exit_code([PASS], record_exit_checks(record)) == EXIT_FAIL
    # outside the map the same plant log is not judged (INCONCLUSIVE, the plant log alone said FAIL)
    outside = {**inside, "status": "outside", "issues": ["SOC outside the map"]}
    hz = {(c.check_id, c.req_id): c for c in tier_b.hazard_limit_checks(v0, folder, envelope=outside)}
    c = hz[("CHK-OUTCOME-BOUND", "REQ-COV-SAFE-01")]
    assert (c.verdict, c.reason_code) == (INCONCLUSIVE, "PLANT_OUT_OF_VALIDITY") and "gave FAIL" in c.reason
    # a set without the rows names them; an empty folder gives MISSING_SIGNAL and no gate
    poc = load_requirement_set(POC)
    assert {(c.check_id, c.reason_code) for c in tier_b.hazard_limit_checks(poc, folder, envelope=inside)} == \
        {("CHK-REQ-USABLE", "REQ_UNKNOWN")}
    empty = tier_b.hazard_limit_checks(v0, tmp_path / "nothing")
    assert [(c.check_id, c.verdict, c.reason_code) for c in empty] == [("CHK-OUTCOME-BOUND", INCONCLUSIVE,
                                                                       "MISSING_SIGNAL")] * 2


def test_hazard_limits_of_a_run_that_did_not_simulate(tmp_path, v0):
    """A DUT the pre-flight refuses: the run is INCONCLUSIVE CHK-DUT as before, and the hazard limits say why they could
    not be judged."""
    spec = ScenarioSpec.load(GEN_B / "SCN-CL-COV-CHARGE-01.yaml")
    desc = {**_desc(), "sources": [str(tmp_path / "no_such_file.c")]}
    rec = tier_b.run_tier_b(spec, v0, desc, _params(), out_dir=tmp_path / "RUN", coverage=False, host_check=False,
                            settings=_settings_record(), setting_checks=[])
    assert rec["results"]["verdict"] == INCONCLUSIVE and rec["dut"]["problem"]["reason_code"] == "DUT_MISSING_SOURCE"
    assert rec["results"]["setting_checks"] == []
    hz = rec["results"]["hazard_limit_checks"]
    assert [(c["check_id"], c["req_id"], c["reason_code"]) for c in hz] == [
        ("CHK-OUTCOME-BOUND", "REQ-COV-SAFE-01", "MISSING_SIGNAL"), ("CHK-OUTCOME-BOUND", "REQ-CUV-SAFE-01", "MISSING_SIGNAL")]
    assert all("did not run" in c["reason"] for c in hz)


def test_a_tier2_run_record_carries_the_dev11_label(tmp_path, safety, monkeypatch):
    """A closed-loop run judged against the tier-2 set names its calibration profile even without other inputs."""
    def fake_batch(job_file, out_dir, **kw):
        _write_run(Path(out_dir), cut_t=1.3)
        return {"engine_status": "ok", "ticks": 40, "cell_stage": "S5"}
    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    spec = ScenarioSpec.load(GEN_B_S5 / "SCN-CL-COV-CHARGE-01.yaml")      # of the stage the fake engine names, S5
    spec.verifies = ["REQ-COVS-TRIP-01"]
    rec = tier_b.run_tier_b(spec, safety, _desc(), _params(), out_dir=tmp_path / "RUN", coverage=False, host_check=False)
    assert set(rec) == OLD_RECORD_KEYS | {"profile"} and set(rec["results"]) == OLD_RECORD_RESULTS_KEYS
    assert rec["profile"] == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    assert "CHK-REACTION-BUDGET" in [c["check_id"] for c in rec["results"]["checks"]]


# ----------------------------------------------------------------------------------------------- the real settings module
def test_rows_and_record_of_the_settings_module_become_pseudo_results(tmp_path, v0):
    """bms_core/settings.py (plan contract I): an abnormal COV gives one row whose pseudo result names the setting, its
    typed value and its bound; the record's sha256 keys it."""
    from bms_core import settings
    table = settings.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=4)
    rows = settings.envelope_checks(table, tier=1)
    assert [r.check_id for r in rows] == [SETTING_CHECK_ID]
    built = settings.build_requirement_sets(table, out_dir=tmp_path)
    rec = settings.settings_record(table, tier=1, reqsets=built)
    out = setting_pseudo_results(rows, rec)
    assert [r.scenario_id for r in out] == ["SETTING-COV-ENVELOPE"]
    assert out[0].scenario_sha256 == rec["sha256"] == table.sha256
    s = out[0].setting
    assert (s["name"], str(s["tier"]), s["value"], s["unit"], s["inside_when"], s["source"]) == \
        ("COV", "1", "4.30", "V", "<=", "user")
    assert s["bound"] in ("4.23", "4.230")
    assert calibration_profile(v0, settings=rec) == {"role": PROFILE_TIER1, "label": rec.get("label")}
    assert s == settings.setting_block(table.setting("COV"))         # the module's own block of the same setting


def _generated(path: Path, temperature_c: float = 25.0) -> list[ScenarioSpec]:
    """The Tier A scenarios of a requirement set at ``temperature_c`` (25 degC by default) and Np 4, as python -m
    bms_core generate makes them."""
    from bms_core.generator import generate
    rs = load_requirement_set(path)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=temperature_c, np_cells=4, tier="A")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "fail_safe"]
    return generate(reqs)


@needs_v2
def test_a_blocked_tier1_leaves_the_tier2_pass_its_abnormal_ut_row_and_exit_code(tmp_path):
    """D-20(4) with interface v2 at -5 degC, UT -30 typed: tier 1 is blocked (OCC has no recommendation there), so the
    only pass that runs is tier 2, and it runs with the abnormal tier-1 UT in its UT slot. Its suite carries the
    SETTING-UT-ENVELOPE FAIL (exit code 1) beside the unchanged DUT results; without the row the exit code would be 0."""
    from bms_core import settings
    table = settings.resolve({"UT": "-30"}, temperature_c=-5.0, np_cells=4, ns=3)
    prep = settings.prepare(table, out_dir=tmp_path / "sets")
    built = prep["reqsets"]
    assert built["tier1"] is None and built["blocked"]["tier1"].startswith("OCC: no recommended value at -5 °C")
    assert built["tier2"] is not None and built["blocked"]["tier2"] is None
    rs = load_requirement_set(built["tier2"])
    cfg = prep["dut_configs"]["tier2"]
    assert rs.by_id("REQ-UT-TRIP-01").data["condition"]["threshold"]["value"] == -30.0
    specs = _generated(built["tier2"], temperature_c=-5.0)
    cond = {**COND, "temperature_c": -5.0}
    plain = run_suite(specs, rs, DutConfig.from_flat(cfg["thresholds"], cfg["delays"]), DEFAULT_DLL_V2, conditions=cond)
    sr = run_suite(specs, rs, DutConfig.from_flat(cfg["thresholds"], cfg["delays"]), DEFAULT_DLL_V2, conditions=cond,
                   setting_checks=prep["checks"]["tier2"], settings=prep["records"]["tier2"],
                   provenance=settings.provenance(table), tier="A")
    assert [asdict(r) for r in sr.results[:len(specs)]] == [asdict(r) for r in plain.results]
    assert sr.dut_counts == plain.counts and FAIL not in plain.counts
    assert [r.scenario_id for r in sr.results if r.family == SETTINGS_FAMILY] == ["SETTING-UT-ENVELOPE"]
    assert sr.setting_counts == {FAIL: 1} and sr.abnormal_settings == 1
    assert _suite_exit_code(sr.results) == EXIT_FAIL and _suite_exit_code(plain.results) == EXIT_OK
    assert sr.results[-1].setting["name"] == "UT" and sr.results[-1].setting["value"] == "-30"
    assert sr.profile == {"role": PROFILE_TIER2, "label": DEV11_LABEL}


@needs_v2
def test_both_tiers_of_one_dut_with_an_abnormal_tier1_setting(tmp_path):
    """D-20 with interface v2, through bms_core/settings.py: COV 4.30 V typed, everything else blank.
    Pass 1 judges the built tier-1 set (COV 4.30 V) with the DUT configured from it: the DUT follows the set, so every
    scenario keeps the verdict it has without the setting row, and the one SETTING-COV-ENVELOPE FAIL gives exit code 1.
    Pass 2 judges the committed safety set (no tier-2 field typed) with its own configuration and the DEV-11 label."""
    from bms_core import settings
    table = settings.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=4, ns=3)
    prep = settings.prepare(table, out_dir=tmp_path / "sets")
    built = prep["reqsets"]
    assert built["blocked"] == {"tier1": None, "tier2": None}
    assert not built["reused"]["tier1"] and built["reused"]["tier2"] and Path(built["tier2"]) == SAFETY
    concept_prov = settings.provenance(table)
    by_tier = {}
    for key in ("tier1", "tier2"):
        rs = load_requirement_set(built[key])
        cfg = prep["dut_configs"][key]
        specs = _generated(built[key])
        plain = run_suite(specs, rs, DutConfig.from_flat(cfg["thresholds"], cfg["delays"]), DEFAULT_DLL_V2, conditions=COND)
        sr = run_suite(specs, rs, DutConfig.from_flat(cfg["thresholds"], cfg["delays"]), DEFAULT_DLL_V2, conditions=COND,
                       setting_checks=prep["checks"][key], settings=prep["records"][key], provenance=concept_prov,
                       tier="A")
        assert [asdict(r) for r in sr.results[:len(specs)]] == [asdict(r) for r in plain.results], key
        assert sr.dut_counts == plain.counts and FAIL not in sr.dut_counts, (key, sr.dut_counts)
        by_tier[key] = sr
    one, two = by_tier["tier1"], by_tier["tier2"]
    assert one.reqset_id == table.set_id(1) and one.reqset_id.startswith("REQSET-UI-T1-")
    assert [r.scenario_id for r in one.results if r.family == SETTINGS_FAMILY] == ["SETTING-COV-ENVELOPE"]
    assert one.setting_counts == {FAIL: 1} and _suite_exit_code(one.results) == EXIT_FAIL
    assert one.profile == {"role": PROFILE_TIER1, "label": None}
    assert two.reqset_id == "REQSET-M50T-3S4P-SAFETY-V0" and two.counts == {PASS: 166, INCONCLUSIVE: 8}
    assert two.setting_counts == {} and _suite_exit_code(two.results) == EXIT_OK
    assert two.profile == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    for sr in (one, two):
        d = _json(sr.to_dict())
        assert d["provenance"] == concept_prov and d["settings"]["sha256"] == table.sha256 and d["tier"] == "A"
