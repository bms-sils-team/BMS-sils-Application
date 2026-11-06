"""DUT interface v2: the native v2 example DUT and the v1 DUT behind the adapter, judged
against the M50T requirement set (conformance configuration derived from the set).

Expectations:
* native v2 DUT configured from REQSET-M50T-3S4P-V0 at 25 C / Np=4: no FAIL; only the
  designed INCONCLUSIVE observations (REQ-FS-AFTER-01 after NaN ticks);
* v1 DUT through the adapter: identical for COV/CUV/OCC/OCD and fail-safe, but every
  scenario that verifies an OT/UT trip requirement FAILs with MISSED_TRIP (honest
  verdict: the v1 DUT has no temperature channels).
"""

from __future__ import annotations

import collections

import numpy as np
import pytest

from bms_core.dut_config import derive_dut_config
from bms_core.evidence import run_suite
from bms_core.generator import generate
from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V1_AS_V2, DEFAULT_DLL_V2, CHANNELS_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS
from bms_core.requirements import load_requirement_set, oracle_view

ROOT = DEFAULT_DLL_V2.parents[2]
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
needs_adapter = pytest.mark.skipif(not DEFAULT_DLL_V1_AS_V2.exists(), reason="v1-as-v2 DLL not built")
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
FAILSAFE_MASK_V2 = 0x8000003F
EXPECTED_FAMILIES = {"THR": 30, "TIM": 30, "REC": 42, "CYCLE": 6, "INT": 12, "SENS": 36, "COMB": 6, "FS": 12}


@pytest.fixture(scope="module")
def m50t():
    rs = load_requirement_set(M50T)
    cfg_dict = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    cfg = DutConfig.from_flat(cfg_dict["thresholds"], cfg_dict["delays"])
    trips = rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")
    reqs = [oracle_view(r) for r in trips] + [oracle_view(rs.by_id("REQ-FS-INPUT-01"))]
    return rs, cfg, cfg_dict, generate(reqs)


def test_m50t_conformance_config_and_suite_shape(m50t):
    rs, cfg, cfg_dict, specs = m50t
    assert cfg_dict["interface"] == "bms_dut_step_v2/v2"
    assert cfg_dict["derived_from"]["requirements"] == {
        "COV": "REQ-COV-TRIP-01", "CUV": "REQ-CUV-TRIP-01", "OCC": "REQ-OCC-TRIP-01", "OCD": "REQ-OCD-TRIP-01",
        "OT": "REQ-OT-TRIP-01", "UT": "REQ-UT-TRIP-01"}
    assert cfg.channels == CHANNELS_V2
    assert cfg_dict["thresholds"][8:] == [55.0, 50.0, -20.0, -15.0] and cfg_dict["delays"][8:] == [50, 50, 50, 50]
    assert dict(collections.Counter(s.generator["family"] for s in specs)) == EXPECTED_FAMILIES
    assert len({s.id for s in specs}) == len(specs) == sum(EXPECTED_FAMILIES.values())


@needs_v2
def test_v2_dll_is_detected():
    dll = DutDll(DEFAULT_DLL_V2)
    assert dll.interface == "v2" and dll.channels == CHANNELS_V2 and len(dll.signals) == 4


@needs_v2
def test_v2_ot_trip_recovery_and_fail_safe(m50t):
    _, cfg, _, _ = m50t
    dll = DutDll(DEFAULT_DLL_V2)
    nominal = [3.70, 3.70, 0.0, 25.0]
    seq = [nominal] * 10 + [[3.70, 3.70, 0.0, 55.0]] * 50 + [[3.70, 3.70, 0.0, 50.0]] * 50 + [[3.70, 3.70, 0.0, float("nan")]]
    log = run_sequence(dll, cfg, np.array(seq))
    k_trip = int(np.argmax(log["trip_ot"] == 1))
    assert k_trip == 59, "OT trips on the 50th tick at exactly 55 C (inclusive)"
    assert log["charge_enable"][k_trip] == 0 and log["discharge_enable"][k_trip] == 0
    assert int(log["fault_mask"][k_trip]) == 1 << 4
    k_rec = int(np.argmax(log["trip_ot"][k_trip:] == 0)) + k_trip
    assert k_rec == 60 + 49, "recovers on the 50th tick at exactly 50 C"
    assert log["charge_enable"][k_rec] == 1 and log["discharge_enable"][k_rec] == 1
    assert log["status"][-1] == -1 and int(log["fault_mask"][-1]) == FAILSAFE_MASK_V2
    assert all(log[f"trip_{c}"][-1] == 1 for c in ("cov", "cuv", "occ", "ocd", "ot", "ut"))
    assert (log["status"][:-1] == 0).all()


@needs_v2
def test_v2_temperature_out_of_range_is_fail_safe(m50t):
    _, cfg, _, _ = m50t
    dll = DutDll(DEFAULT_DLL_V2)
    log = run_sequence(dll, cfg, np.array([[3.70, 3.70, 0.0, 25.0], [3.70, 3.70, 0.0, 250.0], [3.70, 3.70, 0.0, -150.0]]))
    assert log["status"].tolist() == [0, -1, -1]


@needs_v2
def test_v2_dut_passes_m50t_generated_suite(m50t):
    rs, cfg, _, specs = m50t
    sr = run_suite(specs, rs, cfg, DEFAULT_DLL_V2)
    fails = [(r.scenario_id, r.reason_codes) for r in sr.results if r.verdict == FAIL]
    assert not fails, f"{len(fails)} FAIL(s): {fails[:10]}"
    inconclusive = {r.scenario_id: sorted({c["reason_code"] for c in r.checks if c["verdict"] == INCONCLUSIVE})
                    for r in sr.results if r.verdict == INCONCLUSIVE}
    assert all(codes == ["REQ_UNDEFINED"] for codes in inconclusive.values()), inconclusive
    assert sorted(inconclusive) == sorted([f"SCN-{ch}-SENS-DROPOUTMNAN-01" for ch in CHANNELS_V2] + ["SCN-FS-INPUT-AFTER-01"])
    assert sr.counts[PASS] == len(specs) - 7
    tr = sr.traceability()
    assert all(tr[rid][PASS] > 0 for rid in ("REQ-OT-TRIP-01", "REQ-UT-TRIP-01", "REQ-FS-INPUT-01"))
    # per requirement (bms_core/evidence/trace.py), Tier A: the 7 INCONCLUSIVE scenarios are INCONCLUSIVE only through the
    # REQ-FS-AFTER-01 observations, a requirement none of them verifies, so every verified requirement is PASS in every
    # scenario, and REQ-FS-AFTER-01 is recorded as observed (never counted)
    verified = {rid for s in specs for rid in s.verifies}
    assert set(tr) == verified | {"REQ-FS-AFTER-01"}
    for rid in verified:
        assert (tr[rid][FAIL], tr[rid][INCONCLUSIVE], tr[rid]["not_assessed"]) == (0, 0, 0), (rid, tr[rid])
        assert tr[rid][PASS] == sum(rid in s.verifies for s in specs)
    after = tr["REQ-FS-AFTER-01"]
    assert (after[PASS], after[FAIL], after[INCONCLUSIVE]) == (0, 0, 0) and after["observed"][INCONCLUSIVE] == 7
    assert sorted(after["observed_scenarios"]) == sorted(inconclusive)


@needs_adapter
def test_v1_behind_adapter_fails_only_temperature_requirements(m50t):
    rs, cfg, _, specs = m50t
    dll = DutDll(DEFAULT_DLL_V1_AS_V2)
    assert dll.interface == "v2"
    sr = run_suite(specs, rs, cfg, DEFAULT_DLL_V1_AS_V2)
    temp_reqs = {"REQ-OT-TRIP-01", "REQ-UT-TRIP-01"}
    for r in sr.results:
        verifies_temp = bool(temp_reqs & set(r.verifies))
        if r.verdict == FAIL:
            assert verifies_temp, f"{r.scenario_id} failed although it verifies no temperature requirement: {r.reason_codes}"
            assert "MISSED_TRIP" in r.reason_codes or "FET_MISMATCH" in r.reason_codes, (r.scenario_id, r.reason_codes)
        elif verifies_temp and r.expect in ("trip", "cycles"):
            # a temperature trip scenario that did not FAIL must be one where no trip was expected
            assert r.verdict != PASS or not any(c["check_id"] == "CHK-TRIP-LATENCY" for c in r.checks), r.scenario_id
    # fail-safe through the adapter is fully conformant (temperature validity + v2 representation)
    fs = {r.scenario_id: r.verdict for r in sr.results if r.family == "FS"}
    assert fs["SCN-FS-INPUT-NAN-T-01"] == PASS and fs["SCN-FS-INPUT-T-OUT-OF-RANGE-01"] == PASS
    assert fs["SCN-FS-INPUT-NAN-VMAX-01"] == PASS and fs["SCN-FS-INPUT-AFTER-01"] == INCONCLUSIVE
    # the four v1 channels pass exactly as on the native DUT; per temperature channel the two
    # no-trip THR classes pass and the three trip classes fail (missed trip)
    by_fam = sr.by_family()
    assert by_fam["THR"][PASS] == 24 and by_fam["THR"][FAIL] == 6
    # every temperature trip class fails: THR 6, TIM 8, REC 14, CYCLE 2, INT 2, SENS 4 (offset-into, quant), COMB 2
    assert sr.counts[FAIL] == 38, sr.by_family()
