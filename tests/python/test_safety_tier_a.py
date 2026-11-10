"""The tier-2 safety calibration profile in Tier A, in isolation (design 9.6 item 7, 4.4 DEV-11, 7.2, 7.4).

REQSET-M50T-3S4P-SAFETY-V0 is judged with the existing Tier A families in its own snapshot folder
(scenarios/generated/REQSET-M50T-3S4P-SAFETY-V0; the V0 and illustrative snapshots and their pinned counts are not
touched), against the native v2 DUT configured with dut/dut_params_safety_v2.json (derive_dut_config of the safety set:
interface v2 has one slot per channel, so the tier-2 values replace tier 1 for these runs). Evidence is keyed by
(set, scenario, sha256): the ids repeat those of V0, the content differs wherever a tier-2 row is verified.

Expected with the native DUT: 166 PASS / 8 INCONCLUSIVE / 0 FAIL. The INCONCLUSIVE are the designed observations of the
undefined REQ-FS-AFTER-01 phase after a NaN tick (the 6 DROPOUT-NAN scenarios and SCN-FS-INPUT-AFTER-01: the generator
still names REQ-FS-AFTER-01, see design_conflicts) and SCN-CUV-SENS-NOISE-01, the one verdict that differs from V0: with
qualification N = 3 the seeded noise of this no-trip scenario holds 3 samples at or below 2.44 V, the DUT trips in time
(CHK-TRIP-LATENCY, CHK-REACTION-BUDGET n = 4 and the trace PASS), and the scenario's 10 nominal tail ticks are fewer than
the 20 recovery ticks, so CHK-RECOVERY-COND is CONDITION_NEVER_MET (an observation gap of the scenario, not a DUT FAIL).

Independence (the oracle judges against the set, never against the DUT data; design 7.4, calibration mutants):
* the v1 DUT behind the v2 adapter (no temperature channels) FAILs exactly the scenarios of the OTS and UT rows;
* CM-1, the tier-1 profile (dut/dut_params_v2.json) in the DUT, judged against the safety set: 97 FAIL;
* CM-3, the CUV slot at 2.10 V instead of 2.44 V in the DUT data: 21 FAIL, every one verifying REQ-CUVS-TRIP-01;
* the team-firmware fixtures built with bms_core.dut_build: ``ok`` gives the native results, ``bad`` (COV one tick
  early) 24 FAIL.
The evidence of these runs was recorded locally during the implementation run (runs/_safety_impl/WP9, git-ignored, so a
clone does not have it); the counts pinned below are the anchor, and the tests below regenerate every run.
"""

from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from bms_core.dut_config import canonical_config_sha256, derive_dut_config
from bms_core.evidence import run_suite
from bms_core.evidence.suite import PROFILE_TIER2
from bms_core.generator import generate
from bms_core.harness_a import DutConfig
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.safety_vocab import DEV11_LABEL
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
SNAP = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-SAFETY-V0"
SNAP_V0 = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
PARAMS = ROOT / "dut" / "dut_params_safety_v2.json"
PARAMS_V0 = ROOT / "dut" / "dut_params_v2.json"
TEAM_FW = ROOT / "tests" / "fixtures" / "team_fw"
COND = {"ns": 3, "np": 4, "temperature_c": 25.0, "source": "declared on the command line"}
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
needs_adapter = pytest.mark.skipif(not DEFAULT_DLL_V1_AS_V2.exists(), reason="v1-as-v2 DLL not built")

EXPECTED_FAMILIES = {"THR": 30, "TIM": 30, "REC": 42, "CYCLE": 6, "INT": 12, "SENS": 36, "COMB": 6, "FS": 12}
# sha256 over the sorted lines "<scenario id> <scenario sha256>\n" of the 174 snapshot scenarios
SNAPSHOT_DIGEST = "87fa141cc0d8ad2917dc033db60c0f1540f5eddcf8e71bd2905e2d4743a1f3f9"
SAFETY_CONFIG_SHA256 = "71270fb058db3ad8b2dbaef726071ee3328c6ebedb02a543d4e9c7cbdb3aca66"
TIER2_ROWS = ("REQ-COVS-TRIP-01", "REQ-CUVS-TRIP-01", "REQ-OCCS-TRIP-01", "REQ-OCDS-TRIP-01", "REQ-OTS-TRIP-01")
# rows copied from V0 with identical checkable content: a scenario that verifies only these is the same scenario
COPIED_ROWS = {"REQ-UT-TRIP-01", "REQ-FS-INPUT-01"}
DROPOUT = [f"SCN-{ch}-SENS-DROPOUTMNAN-01" for ch in ("COV", "CUV", "OCC", "OCD", "OT", "UT")]


def _digest(pairs: dict) -> str:
    return hashlib.sha256("".join(f"{k} {pairs[k]}\n" for k in sorted(pairs)).encode("utf-8")).hexdigest()


def _cfg(params: dict) -> DutConfig:
    return DutConfig.from_flat(params["thresholds"], params["delays"])


def _params(path: Path = PARAMS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(SAFETY)


@pytest.fixture(scope="module")
def specs():
    return [ScenarioSpec.load(p) for p in sorted(SNAP.glob("*.yaml"))]


def _fail_named(sr) -> set:
    return {rid for r in sr.results if r.verdict == FAIL for c in r.checks if c["verdict"] == FAIL
            for rid in str(c["req_id"]).split(",")}


# ----------------------------------------------------------------------------------------------- snapshot
def test_snapshot_equals_a_fresh_generation(rs, specs):
    """python -m bms_core generate --reqset requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml (25 degC, Np 4): the applicable
    Tier A trip rows plus the fail-safe row with on_invalid_tick (REQ-FS-AFTER-02 has none, so it gets no scenario)."""
    reqs = ([oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
            + [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "fail_safe"])
    assert {r["id"] for r in reqs} == set(TIER2_ROWS) | {"REQ-UT-TRIP-01", "REQ-FS-INPUT-01", "REQ-FS-AFTER-02"}
    fresh = {s.id: s.sha256() for s in generate(reqs)}
    on_disk = {s.id: s.sha256() for s in specs}
    assert len(on_disk) == 174 and {p.stem for p in SNAP.glob("*.yaml")} == set(on_disk)
    assert on_disk == fresh, {"missing_on_disk": set(fresh) - set(on_disk), "stale": [i for i in fresh if fresh[i] != on_disk.get(i)]}
    assert dict(collections.Counter(s.generator["family"] for s in specs)) == EXPECTED_FAMILIES
    assert _digest(on_disk) == SNAPSHOT_DIGEST
    ids = {rid for s in specs for rid in s.verifies}
    assert ids == set(TIER2_ROWS) | {"REQ-UT-TRIP-01", "REQ-FS-INPUT-01"} and ids <= {r.id for r in rs.requirements}


def test_shared_ids_with_v0_differ_wherever_a_tier2_row_is_verified(specs):
    """The safety snapshot repeats the 174 ids of V0. A scenario is the same (same sha256) only when it verifies nothing
    but the rows copied from V0 with identical content (REQ-UT-TRIP-01, REQ-FS-INPUT-01); every other one differs, so
    evidence keyed by (set, scenario id, sha256) never mixes the two sets (SR-14)."""
    v0 = {p.stem: ScenarioSpec.load(p).sha256() for p in SNAP_V0.glob("*.yaml")}
    assert set(v0) == {s.id for s in specs}
    same = {s.id for s in specs if v0[s.id] == s.sha256()}
    assert same == {s.id for s in specs if set(s.verifies) <= COPIED_ROWS}
    assert len(same) == 38 and sum(s.generator["family"] == "FS" for s in specs if s.id in same) == 12


# ----------------------------------------------------------------------------------------------- DUT data
def test_safety_dut_params_are_derived_from_the_safety_set(rs):
    """python -m bms_core dut-config --reqset requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml --temperature 25 --np 4
    --out dut/dut_params_safety_v2.json: DUT data only (the oracle never reads it); its canonical hash is the one the
    safety concept binds (config_binding)."""
    p = _params()
    d = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    assert (p["thresholds"], p["delays"], p["interface"], p["ts_s"]) == (d["thresholds"], d["delays"], d["interface"], d["ts_s"])
    assert p["thresholds"] == [4.23, 4.1, 2.44, 2.7, 16.3, 1.0, -34.92, -1.0, 57.0, 50.0, -20.0, -15.0]
    assert p["delays"] == [3, 20, 3, 20, 3, 10, 3, 10, 3, 50, 50, 50]
    src = p["derived_from"]
    assert (src["reqset"], src["reqset_version"], src["reqset_sha256"]) == (rs.id, rs.version, rs.sha256)
    assert (src["temperature_c"], src["np"]) == (25.0, 4)
    assert src["requirements"] == {"COV": "REQ-COVS-TRIP-01", "CUV": "REQ-CUVS-TRIP-01", "OCC": "REQ-OCCS-TRIP-01",
                                   "OCD": "REQ-OCDS-TRIP-01", "OT": "REQ-OTS-TRIP-01", "UT": "REQ-UT-TRIP-01"}
    assert canonical_config_sha256(p) == SAFETY_CONFIG_SHA256
    concept = yaml.safe_load(CONCEPT.read_text(encoding="utf-8"))
    binding = [b for b in concept["safety_concept"]["config_binding"] if b["reqset"] == rs.id]
    assert [b["derived_dut_config_sha256"] for b in binding] == [SAFETY_CONFIG_SHA256]


# ----------------------------------------------------------------------------------------------- native DUT
@pytest.fixture(scope="module")
def native(rs, specs):
    if not DEFAULT_DLL_V2.exists():
        pytest.skip("v2 DUT DLL not built")
    return run_suite(specs, rs, _cfg(_params()), DEFAULT_DLL_V2, conditions=COND)


@needs_v2
def test_native_v2_dut_against_the_safety_set(native, specs):
    assert native.counts == {PASS: 166, INCONCLUSIVE: 8} and not native.dut_problem
    inconclusive = {r.scenario_id: sorted({(c["check_id"], c["reason_code"], c["req_id"]) for c in r.checks
                                           if c["verdict"] == INCONCLUSIVE})
                    for r in native.results if r.verdict == INCONCLUSIVE}
    assert sorted(inconclusive) == sorted(DROPOUT + ["SCN-FS-INPUT-AFTER-01", "SCN-CUV-SENS-NOISE-01"])
    for sid in DROPOUT + ["SCN-FS-INPUT-AFTER-01"]:      # observations of the undefined phase after a NaN tick only
        assert {(code, rid) for _, code, rid in inconclusive[sid]} == {("REQ_UNDEFINED", "REQ-FS-AFTER-01")}, sid
        assert "CHK-FS-AFTER" in {cid for cid, _, _ in inconclusive[sid]}
    assert inconclusive["SCN-CUV-SENS-NOISE-01"] == [("CHK-RECOVERY-COND", "CONDITION_NEVER_MET", "REQ-CUVS-TRIP-01")]
    noise = {c["check_id"]: c for c in next(r for r in native.results if r.scenario_id == "SCN-CUV-SENS-NOISE-01").checks}
    assert all(noise[k]["verdict"] == PASS for k in ("CHK-TRIP-LATENCY", "CHK-REACTION-BUDGET", "CHK-TRACE-REFMODEL"))
    # per requirement: every verified requirement PASS in every scenario but REQ-CUVS-TRIP-01 in the noise scenario
    tr = native.traceability()
    verified = {rid for s in specs for rid in s.verifies}
    assert set(tr) == verified | {"REQ-FS-AFTER-01"}
    for rid in verified:
        want_inc = 1 if rid == "REQ-CUVS-TRIP-01" else 0
        assert (tr[rid][FAIL], tr[rid][INCONCLUSIVE], tr[rid]["not_assessed"]) == (0, want_inc, 0), (rid, tr[rid])
    assert tr["REQ-FS-AFTER-01"]["observed"][INCONCLUSIVE] == 7
    # the safety layer: the reaction budget on every tier-2 trip scenario, the DEV-11 label, no other new key
    budget = collections.Counter((c["verdict"], c["reason_code"]) for r in native.results for c in r.checks
                                 if c["check_id"] == "CHK-REACTION-BUDGET")
    assert budget == {(PASS, "OK"): 102, (PASS, "NOT_REACHED_BY_DESIGN"): 39}
    for r in native.results:
        if r.expect == "trip" and set(r.verifies) & set(TIER2_ROWS):
            assert [c["verdict"] for c in r.checks if c["check_id"] == "CHK-REACTION-BUDGET"] == \
                [PASS] * len(set(r.verifies) & set(TIER2_ROWS)), r.scenario_id
    d = native.to_dict()
    assert d["profile"] == {"role": PROFILE_TIER2, "label": DEV11_LABEL}
    assert not {"tier", "settings", "provenance", "dut_counts", "setting_counts"} & set(d)


# ----------------------------------------------------------------------------------------------- independence
@needs_adapter
def test_v1_dut_behind_the_adapter_fails_only_the_temperature_rows(rs, specs):
    sr = run_suite(specs, rs, _cfg(_params()), DEFAULT_DLL_V1_AS_V2, conditions=COND)
    assert sr.counts == {PASS: 128, FAIL: 38, INCONCLUSIVE: 8}
    for r in sr.results:
        if r.verdict == FAIL:
            assert {"REQ-OTS-TRIP-01", "REQ-UT-TRIP-01"} & set(r.verifies), r.scenario_id
            fail_ids = {rid for c in r.checks if c["verdict"] == FAIL for rid in str(c["req_id"]).split(",")}
            assert {"REQ-OTS-TRIP-01", "REQ-UT-TRIP-01"} & fail_ids, r.scenario_id
    # both temperature rows fail on every scenario of their own; the other ids appear only through the combined trace
    tr = sr.traceability()
    assert tr["REQ-OTS-TRIP-01"][FAIL] == 19 and tr["REQ-UT-TRIP-01"][FAIL] == 19
    assert {rid: tr[rid][FAIL] for rid in TIER2_ROWS if rid != "REQ-OTS-TRIP-01" and tr[rid][FAIL]} == \
        {"REQ-COVS-TRIP-01": 1, "REQ-OCDS-TRIP-01": 1}                    # SCN-COMB-UT-COV-01, SCN-COMB-OT-OCD-01


@needs_v2
def test_the_tier1_profile_in_the_dut_fails_against_the_safety_set(rs, specs):
    """Calibration mutant CM-1: the native DUT configured with the tier-1 profile, judged against the tier-2 set."""
    sr = run_suite(specs, rs, _cfg(_params(PARAMS_V0)), DEFAULT_DLL_V2, conditions=COND)
    assert sr.counts == {PASS: 70, FAIL: 97, INCONCLUSIVE: 7}
    assert set(TIER2_ROWS) <= _fail_named(sr)
    budget = collections.Counter((c["verdict"], c["reason_code"]) for r in sr.results for c in r.checks
                                 if c["check_id"] == "CHK-REACTION-BUDGET")
    assert budget == {(FAIL, "REACTION_BUDGET_EXCEEDED"): 102, (PASS, "NOT_REACHED_BY_DESIGN"): 39}


@needs_v2
def test_a_cuv_slot_at_2_10_v_in_the_dut_data_fails(rs, specs):
    """Calibration mutant CM-3: the safety configuration with the CUV trip at 2.10 V (the drafted value before D-03);
    the oracle still judges against 2.44 V."""
    p = _params()
    p["thresholds"][2] = 2.10
    sr = run_suite(specs, rs, _cfg(p), DEFAULT_DLL_V2, conditions=COND)
    assert sr.counts == {PASS: 146, FAIL: 21, INCONCLUSIVE: 7}
    assert all("REQ-CUVS-TRIP-01" in r.verifies for r in sr.results if r.verdict == FAIL)
    assert sr.traceability()["REQ-CUVS-TRIP-01"][FAIL] == 21


def _toolchain() -> bool:
    try:
        from bms_core.dut_build import get_toolchain
        get_toolchain()
        return True
    except Exception:  # noqa: BLE001 - no module or no compiler: the build cases skip
        return False


@pytest.fixture(scope="module")
def team_builds(tmp_path_factory):
    if not (_toolchain() and TEAM_FW.is_dir()):
        pytest.skip("MSVC x64 toolchain or the team firmware fixtures missing")
    from bms_core.dut_build import build_dut
    root = tmp_path_factory.mktemp("safety_team_fw")
    return {v: build_dut([TEAM_FW / v / "Core" / "Src" / "team_bms_protect.c"], [TEAM_FW / v / "Core" / "Inc"], root / v)
            for v in ("ok", "bad")}


@needs_v2
def test_team_firmware_with_the_safety_configuration(rs, specs, native, team_builds):
    """The team-firmware fixtures through the arrays of the safety configuration: ``ok`` (the example renamed) gives the
    native results check by check; ``bad`` (COV trips one qualifying tick early) FAILs the COVS scenarios."""
    assert {v: b.status for v, b in team_builds.items()} == {"ok": "ok", "bad": "ok"}
    ok = run_suite(specs, rs, _cfg(_params()), team_builds["ok"].dll, conditions=COND)
    assert [(r.scenario_id, r.verdict, r.checks) for r in ok.results] == \
        [(r.scenario_id, r.verdict, r.checks) for r in native.results]
    bad = run_suite(specs, rs, _cfg(_params()), team_builds["bad"].dll, conditions=COND)
    assert bad.counts == {PASS: 142, FAIL: 24, INCONCLUSIVE: 8}
    assert all("REQ-COVS-TRIP-01" in r.verifies for r in bad.results if r.verdict == FAIL)
    codes = collections.Counter(c["reason_code"] for r in bad.results for c in r.checks if c["verdict"] == FAIL)
    assert codes == {"EARLY_TRIP": 21, "FALSE_TRIP": 3, "TRACE_MISMATCH": 24}
