"""Tier A regression anchors: drive the unmodified DUT DLL and pin its tick semantics.

These tests document DUT *behaviour* (what the code does), not requirements. They
are the baseline that every later DUT change (interface v2, user firmware) is
compared against. Requires build/dut/bms_protection.dll (tools/build_dut_dll.ps1).
"""

from __future__ import annotations

import numpy as np
import pytest

from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import DEFAULT_DLL, to_signal_log
from bms_core.oracle import PASS, aggregate, evaluate_trip_requirement
from bms_core.requirements import load_requirement_set, oracle_view

needs_dll = pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="DUT DLL not built")

POC_CFG = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
NOMINAL = (3.70, 3.70, 0.0)


@pytest.fixture(scope="module")
def dll():
    return DutDll()


def _first(arr, value, after=-1):
    idx = np.where(arr == value)[0]
    idx = idx[idx > after]
    return int(idx[0]) if len(idx) else None


@needs_dll
def test_trip_on_nth_consecutive_tick_and_counter_reset(dll):
    seq = [NOMINAL] * 10 + [(4.21, 3.70, 0.0)] * 60 + [(4.05, 3.70, 0.0)] * 40
    log = run_sequence(dll, POC_CFG, np.array(seq))
    k_trip = _first(log["trip_cov"], 1)
    assert k_trip == 10 + 50 - 1                      # N-th qualifying tick, inclusive
    assert log["count_cov"][k_trip - 1] == 49 and log["count_cov"][k_trip] == 0
    assert _first(log["trip_cov"], 0, after=k_trip) == 70 + 20 - 1   # recovery onset at tick 70, M=20
    assert (log["status"] == 0).all()


@needs_dll
def test_n_minus_one_ticks_do_not_trip_and_interruption_resets(dll):
    seq = [NOMINAL] * 5 + [(4.21, 3.70, 0.0)] * 49 + [NOMINAL] + [(4.21, 3.70, 0.0)] * 49 + [NOMINAL] * 5
    log = run_sequence(dll, POC_CFG, np.array(seq))
    assert not log["trip_cov"].any()                   # two runs of 49 never qualify
    assert log["count_cov"][5 + 48] == 49 and log["count_cov"][5 + 49] == 0   # reset on the interrupting tick


@needs_dll
def test_exact_threshold_counts_as_qualifying_float32(dll):
    """Inclusive comparison at the float32-rounded threshold (4.20 is not exactly representable)."""
    thr32 = float(np.float32(4.20))
    seq = [(thr32, 3.70, 0.0)] * 50
    log = run_sequence(dll, POC_CFG, np.array(seq))
    assert _first(log["trip_cov"], 1) == 49
    just_below = float(np.nextafter(np.float32(thr32), np.float32(0.0)))
    log2 = run_sequence(dll, POC_CFG, np.array([(just_below, 3.70, 0.0)] * 60))
    assert not log2["trip_cov"].any()


@needs_dll
def test_fail_safe_tick_then_all_channels_latched(dll):
    """DUT behaviour on and after an invalid sample (REQ-FS-INPUT-01 / REQ-FS-AFTER-01 observation)."""
    seq = [NOMINAL] * 5 + [(float("nan"), 3.70, 0.0)] + [NOMINAL] * 30
    log = run_sequence(dll, POC_CFG, np.array(seq))
    k = 5
    assert log["status"][k] == -1
    assert int(log["fault_mask"][k]) == 0x8000000F
    assert log["charge_enable"][k] == 0 and log["discharge_enable"][k] == 0
    # observation: the next valid tick starts from the all-tripped state and begins recovery qualification
    assert log["status"][k + 1] == 0
    assert all(log[f"trip_{c}"][k + 1] == 1 for c in ("cov", "cuv", "occ", "ocd"))
    # Every channel then re-qualifies recovery from the nominal sample: 3.70 V satisfies COV (<= 4.10)
    # and CUV (>= 3.20) recovery, 0 A satisfies OCC (<= 5) and OCD (>= -5). Each clears on its M-th tick.
    assert _first(log["trip_occ"], 0, after=k) == k + 1 + 10 - 1
    assert _first(log["trip_ocd"], 0, after=k) == k + 1 + 10 - 1
    assert _first(log["trip_cov"], 0, after=k) == k + 1 + 20 - 1
    assert _first(log["trip_cuv"], 0, after=k) == k + 1 + 20 - 1


@needs_dll
def test_two_faults_combine_in_fet_formula(dll):
    """COV + OCD together: both direction permissions off; mask has both bits."""
    seq = [(4.21, 3.70, -41.0)] * 60
    log = run_sequence(dll, POC_CFG, np.array(seq))
    k_occ_free = 59
    assert log["trip_cov"][k_occ_free] == 1 and log["trip_ocd"][k_occ_free] == 1
    assert log["charge_enable"][k_occ_free] == 0 and log["discharge_enable"][k_occ_free] == 0
    assert int(log["fault_mask"][k_occ_free]) & 0b1001 == 0b1001


@needs_dll
def test_oracle_passes_tier_a_log_against_shipped_requirement(dll):
    seq = [NOMINAL] * 10 + [(4.21, 3.70, 0.0)] * 60 + [(4.05, 3.70, 0.0)] * 40
    log = run_sequence(dll, POC_CFG, np.array(seq))
    rs = load_requirement_set(DEFAULT_DLL.parents[2] / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    checks = evaluate_trip_requirement(oracle_view(rs.by_id("REQ-COV-TRIP-01-ILL")), to_signal_log(log), tier="A")
    assert aggregate(checks) == PASS, [(c.check_id, c.reason_code) for c in checks]


@needs_dll
def test_mismatch_dut_4p25_vs_requirement_4p20_fails(dll):
    """Tool-qualification evidence: a DUT configured at 4.25 V must FAIL a 4.20 V requirement.

    Stimulus exactly at the requirement threshold (4.20) so a 4.25 V DUT never trips.
    """
    bad_cfg = DutConfig.from_flat([4.25, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
    thr32 = float(np.float32(4.20))
    seq = [NOMINAL] * 5 + [(thr32, 3.70, 0.0)] * 60 + [NOMINAL] * 5
    log = run_sequence(dll, bad_cfg, np.array(seq))
    assert not log["trip_cov"].any()
    rs = load_requirement_set(DEFAULT_DLL.parents[2] / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    checks = evaluate_trip_requirement(oracle_view(rs.by_id("REQ-COV-TRIP-01-ILL")), to_signal_log(log), tier="A")
    assert aggregate(checks) == "FAIL"
    assert any(c.reason_code == "MISSED_TRIP" for c in checks)


@needs_dll
def test_caller_and_step_entries_agree():
    """The flat caller_step wrapper (the Simulink C Caller entry) and the struct API must agree
    tick for tick, fail-safe ticks included. Tier A drives the caller entry by default so the
    wrapper's slot mapping is under test as well."""
    rng = np.random.default_rng(3)
    n = 3000
    vmax = rng.choice([3.70, 4.10, 4.15, 4.20, 4.21], size=n)
    vmin = np.minimum(vmax, rng.choice([2.90, 3.00, 3.20, 3.70], size=n))
    cur = rng.choice([-45.0, -40.0, -5.0, 0.0, 5.0, 40.0, 45.0], size=n)
    vmax[rng.choice(n, 5, replace=False)] = np.nan
    stim = np.column_stack([vmax, vmin, cur])
    a = run_sequence(DutDll(entry="caller"), POC_CFG, stim)
    b = run_sequence(DutDll(entry="step"), POC_CFG, stim)
    assert a.keys() == b.keys()
    for key in a:
        if key == "ts_s":
            continue
        assert np.array_equal(a[key], b[key], equal_nan=True), key
    assert (a["status"] == -1).sum() == 5
