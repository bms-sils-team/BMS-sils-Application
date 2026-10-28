"""Oracle self-test for the fail-safe check (REQ-FS-INPUT-01) on synthetic logs, plus the
generated FS family against the real DUT."""

from __future__ import annotations

import numpy as np
import pytest

from bms_core.evidence import reconcile
from bms_core.harness_a.dll_runner import DEFAULT_DLL
from bms_core.oracle.checks import FAIL, INCONCLUSIVE, PASS, SignalLog, evaluate_fail_safe_requirement, input_invalid

ROOT = DEFAULT_DLL.parents[2]
FS_REQ = {"id": "REQ-FS-INPUT-01", "kind": "fail_safe", "channel": "FS", "status": "assumed",
          "expected_outputs": {"on_invalid_tick": {"status": -1, "charge_enable": 0, "discharge_enable": 0,
                                                   "fault_mask_bit": 31, "all_channels_tripped": True}}}
CH = ("COV", "CUV", "OCC", "OCD")
INVALID_MASK = 0x8000000F


def perfect_log(vmax, vmin, cur):
    """What a correct DUT shows for these inputs when no protection channel trips."""
    n = len(vmax)
    inv = np.array([input_invalid(float(np.float32(a)), float(np.float32(b)), float(np.float32(c)))
                    for a, b, c in zip(vmax, vmin, cur)])
    return SignalLog(
        t=np.arange(n) * 0.1, ts_s=0.1,
        signals={"max_group_voltage_v": np.array(vmax, float), "min_group_voltage_v": np.array(vmin, float),
                 "pack_current_a": np.array(cur, float)},
        tripped={ch: inv.astype(int) for ch in CH},
        charge_enable=(~inv).astype(int), discharge_enable=(~inv).astype(int),
        status=np.where(inv, -1, 0), fault_mask=np.where(inv, INVALID_MASK, 0).astype(np.int64))


def _by_id(checks):
    return {c.check_id: c for c in checks}


def test_correct_fail_safe_passes():
    vmax = [3.7] * 5 + [float("nan")] * 3
    log = perfect_log(vmax, [3.7] * 8, [0.0] * 8)
    r = _by_id(evaluate_fail_safe_requirement(FS_REQ, log))
    assert r["CHK-FS-NO-FALSE"].verdict == PASS and r["CHK-FS-NO-FALSE"].measured["valid_ticks_checked"] == 5
    assert r["CHK-FS-ON-INVALID"].verdict == PASS and r["CHK-FS-ON-INVALID"].measured["invalid_ticks"] == 3


def test_max_lt_min_not_rejected_is_a_fail():
    vmax = [3.7] * 5 + [3.6] * 2            # max below min on the last two ticks
    log = perfect_log(vmax, [3.7] * 7, [0.0] * 7)
    log.status[5:] = 0                      # DUT treated the ticks as valid
    r = _by_id(evaluate_fail_safe_requirement(FS_REQ, log))
    assert r["CHK-FS-ON-INVALID"].verdict == FAIL
    assert r["CHK-FS-ON-INVALID"].reason_code == "FAILSAFE_MISMATCH"
    assert "status" in r["CHK-FS-ON-INVALID"].measured["mismatches"]
    assert r["CHK-FS-ON-INVALID"].measured["mismatches"]["status"]["first_bad_tick"] == 5


def test_missing_invalid_bit_is_a_fail():
    log = perfect_log([3.7] * 4 + [float("inf")], [3.7] * 5, [0.0] * 5)
    log.fault_mask[4] = 0xF                 # low bits only, INVALID bit dropped
    r = _by_id(evaluate_fail_safe_requirement(FS_REQ, log))
    assert r["CHK-FS-ON-INVALID"].verdict == FAIL
    assert list(r["CHK-FS-ON-INVALID"].measured["mismatches"]) == ["fault_mask_bit"]


def test_fet_left_enabled_on_invalid_tick_is_a_fail():
    log = perfect_log([3.7] * 4, [3.7] * 4, [0.0, 0.0, float("nan"), 0.0])
    log.charge_enable[2] = 1
    r = _by_id(evaluate_fail_safe_requirement(FS_REQ, log))
    assert r["CHK-FS-ON-INVALID"].verdict == FAIL
    assert "charge_enable" in r["CHK-FS-ON-INVALID"].measured["mismatches"]


def test_false_fail_safe_on_a_valid_tick_is_a_fail():
    log = perfect_log([3.7] * 6, [3.7] * 6, [0.0] * 5 + [float("nan")])
    log.status[2] = -1                      # DUT declared a valid tick invalid
    r = _by_id(evaluate_fail_safe_requirement(FS_REQ, log))
    assert r["CHK-FS-NO-FALSE"].verdict == FAIL and r["CHK-FS-NO-FALSE"].reason_code == "FALSE_FAILSAFE"
    assert r["CHK-FS-NO-FALSE"].measured["false_fail_safe_ticks"] == [2]
    assert r["CHK-FS-ON-INVALID"].verdict == PASS


def test_no_invalid_tick_is_inconclusive_unless_designed():
    log = perfect_log([3.7] * 6, [3.7] * 6, [0.0] * 6)
    checks = evaluate_fail_safe_requirement(FS_REQ, log)
    r = _by_id(checks)
    assert r["CHK-FS-ON-INVALID"].verdict == INCONCLUSIVE and r["CHK-FS-ON-INVALID"].reason_code == "CONDITION_NEVER_MET"
    designed = _by_id(reconcile(checks, "no_fail_safe"))
    assert designed["CHK-FS-ON-INVALID"].verdict == PASS and designed["CHK-FS-ON-INVALID"].reason_code == "NOT_REACHED_BY_DESIGN"
    untouched = _by_id(reconcile(checks, "fail_safe"))
    assert untouched["CHK-FS-ON-INVALID"].verdict == INCONCLUSIVE


def test_undefined_fail_safe_requirement_is_inconclusive():
    log = perfect_log([3.7] * 3, [3.7] * 3, [float("nan")] * 3)
    r = evaluate_fail_safe_requirement({"id": "REQ-FS-AFTER-01", "kind": "fail_safe", "status": "undefined"}, log)
    assert [c.verdict for c in r] == [INCONCLUSIVE] and r[0].reason_code == "REQ_UNDEFINED"


@pytest.mark.parametrize("vmax,vmin,cur,invalid", [
    (float("nan"), 3.7, 0.0, True), (3.7, float("nan"), 0.0, True), (3.7, 3.7, float("nan"), True),
    (3.7, 3.7, float("inf"), True), (float("-inf"), 3.7, 0.0, True),
    (-0.1, -0.1, 0.0, True), (3.6, 3.7, 0.0, True),
    (0.0, 0.0, 0.0, False), (3.7, 3.7, 0.0, False), (3.7, 3.7, -1e30, False),
])
def test_input_validity_classes(vmax, vmin, cur, invalid):
    assert input_invalid(vmax, vmin, cur) is invalid


@pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="DUT DLL not built")
def test_generated_fs_family_against_known_good_dut():
    from bms_core.evidence import run_suite
    from bms_core.generator import generate
    from bms_core.harness_a import DutConfig
    from bms_core.requirements import load_requirement_set, oracle_view

    rs = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    specs = generate([oracle_view(rs.by_id("REQ-FS-INPUT-01"))], families=["FS"])
    assert len(specs) == 10 and all(s.generator["family"] == "FS" for s in specs)
    cfg = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
    sr = run_suite(specs, rs, cfg, DEFAULT_DLL)
    verdicts = {r.scenario_id: (r.verdict, r.reason_codes) for r in sr.results}
    assert not [k for k, (v, _) in verdicts.items() if v == FAIL], verdicts
    # the only INCONCLUSIVE is the designed REQ-FS-AFTER-01 observation
    inc = {k: codes for k, (v, codes) in verdicts.items() if v == INCONCLUSIVE}
    assert inc == {"SCN-FS-INPUT-AFTER-01": ["REQ_UNDEFINED"]}, inc
