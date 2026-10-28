"""Reference model: hand-computed tables (independent of the DUT) and back-to-back vs the DUT DLL."""

from __future__ import annotations

import numpy as np
import pytest

from bms_core.oracle.checks import SignalLog
from bms_core.oracle.reference_model import ChannelRule, compare_trace, reference_trace, rules_from_requirements
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.harness_a.dll_runner import DEFAULT_DLL

ROOT = DEFAULT_DLL.parents[2]
TS = 0.1


def _log(vmax, vmin, cur, tripped=None):
    n = len(vmax)
    z = np.zeros(n, dtype=np.int64)
    return SignalLog(
        t=np.arange(n) * TS, ts_s=TS,
        signals={"max_group_voltage_v": np.asarray(vmax, float), "min_group_voltage_v": np.asarray(vmin, float),
                 "pack_current_a": np.asarray(cur, float)},
        tripped=tripped or {ch: z.copy() for ch in ("COV", "CUV", "OCC", "OCD")},
        charge_enable=np.ones(n, dtype=np.int64), discharge_enable=np.ones(n, dtype=np.int64),
        status=z.copy(), fault_mask=z.copy(),
    )


COV_RULE = {"COV": ChannelRule("COV", "max_group_voltage_v", ">=", 4.20, 5, "<=", 4.10, 3)}


def test_hand_table_trip_latch_recovery():
    # ticks:      0    1    2    3    4    5    6    7    8    9    10   11   12
    vmax = [4.21, 4.21, 4.21, 4.21, 4.21, 4.21, 4.00, 4.00, 4.00, 4.00, 4.21, 4.21, 4.21]
    #  count:     1    2    3    4    5->T  (T)  r1   r2   r3->R  0    1    2    3
    exp_trip = [0, 0, 0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0]
    ref = reference_trace(COV_RULE, _log(vmax, [3.7] * 13, [0.0] * 13))
    assert ref["tripped"]["COV"].tolist() == exp_trip
    assert ref["charge_enable"].tolist() == [1 - x for x in exp_trip]
    assert ref["discharge_enable"].tolist() == [1] * 13


def test_hand_table_interrupted_qualification_resets():
    vmax = [4.21, 4.21, 4.21, 4.21, 3.70, 4.21, 4.21, 4.21, 4.21, 4.21]
    ref = reference_trace(COV_RULE, _log(vmax, [3.7] * 10, [0.0] * 10))
    assert ref["tripped"]["COV"].tolist() == [0, 0, 0, 0, 0, 0, 0, 0, 0, 1]   # second run trips on its 5th tick


def test_hand_table_hysteresis_band_keeps_latch():
    # trip, then voltage between recovery (4.10) and trip (4.20): stays tripped forever
    vmax = [4.21] * 5 + [4.15] * 10
    ref = reference_trace(COV_RULE, _log(vmax, [3.7] * 15, [0.0] * 15))
    assert ref["tripped"]["COV"][4:].tolist() == [1] * 11


def test_invalid_tick_and_undefined_after():
    vmax = [3.7, 3.7, float("nan"), 3.7, 3.7]
    ref = reference_trace(COV_RULE, _log(vmax, [3.7] * 5, [0.0] * 5))
    assert ref["status"].tolist() == [0, 0, -1, 0, 0]
    assert int(ref["fault_mask"][2]) == 0xF | (1 << 31)
    assert ref["charge_enable"][2] == 0 and ref["discharge_enable"][2] == 0
    assert ref["undefined"].tolist() == [False, False, False, True, True]


def test_compare_trace_flags_a_one_tick_late_trip():
    vmax = [4.21] * 8
    ref = reference_trace(COV_RULE, _log(vmax, [3.7] * 8, [0.0] * 8))
    late = {ch: ref["tripped"][ch].copy() for ch in ref["tripped"]}
    late["COV"] = np.array([0, 0, 0, 0, 0, 1, 1, 1])          # DUT trips at tick 5 instead of 4
    log = _log(vmax, [3.7] * 8, [0.0] * 8, tripped=late)
    log.charge_enable = 1 - late["COV"]
    log.fault_mask = late["COV"].astype(np.int64)        # bit 0 follows the COV flag, as a real log would
    res = compare_trace(ref, log, req_ids=["REQ-COV-TRIP-01"])
    assert res[0].verdict == "FAIL" and res[0].measured["tripped_COV"] == 1
    # with a 1-tick latency tolerance the same log passes
    res2 = compare_trace(ref, log, req_ids=["REQ-COV-TRIP-01"], latency_ticks=1)
    assert res2[0].verdict == "PASS"


def test_rules_from_requirement_set_reject_two_rows_per_channel():
    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    with pytest.raises(ValueError, match="more than one"):
        rules_from_requirements([oracle_view(r) for r in rs.trips()])
    rules = rules_from_requirements([oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")])
    assert set(rules) == {"COV", "CUV", "OCC", "OCD", "OT", "UT"}   # one applicable trip per channel at 25 C / Np=4
    assert rules["OCD"].trip_thr == pytest.approx(-26.19) and rules["OCD"].m_ticks == 10


@pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="DUT DLL not built")
def test_back_to_back_reference_model_vs_dut_random_stimulus():
    """Tool-qualification evidence: the requirement-derived model and the DUT agree
    tick-for-tick on seeded random stimulus around the thresholds (defined ticks only)."""
    from bms_core.harness_a import DutConfig, DutDll, run_sequence
    from bms_core.harness_a.dll_runner import to_signal_log

    rs = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    reqs = [oracle_view(rs.by_id(i)) for i in ("REQ-COV-TRIP-01-ILL", "REQ-CUV-TRIP-02-ILL", "REQ-OCC-TRIP-01-ILL", "REQ-OCD-TRIP-01-ILL")]
    rules = rules_from_requirements(reqs)
    # DUT configured to the SAME values (this is a conformance run, not a mismatch run)
    cfg = DutConfig.from_flat([4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0], [50, 20, 50, 20, 20, 10, 20, 10])
    dll = DutDll()
    rng = np.random.default_rng(20261027)
    n = 4000
    # piecewise-constant random levels straddling every threshold, held for random durations
    def pw(levels, lo_hold=1, hi_hold=70):
        out = []
        while len(out) < n:
            out += [float(rng.choice(levels))] * int(rng.integers(lo_hold, hi_hold))
        return np.array(out[:n])
    vmax = pw([3.70, 4.05, 4.10, 4.15, 4.20, 4.21, 4.30])
    vmin = np.minimum(vmax, pw([2.90, 3.00, 3.10, 3.20, 3.30, 3.70]))
    cur = pw([-45.0, -40.0, -20.0, -5.0, -1.0, 0.0, 4.0, 5.0, 20.0, 40.0, 45.0])
    # inject a few NaN ticks to exercise the fail-safe/undefined masking
    nan_at = rng.choice(n, size=3, replace=False)
    vmax[nan_at] = np.nan
    log = to_signal_log(run_sequence(dll, cfg, np.column_stack([vmax, vmin, cur])))
    ref = reference_trace(rules, log)
    res = compare_trace(ref, log, req_ids=[r["id"] for r in reqs])
    assert res[0].verdict == "PASS", res[0].measured
    # every NaN tick itself is compared (status -1, mask): REQ-FS-INPUT-01 is a per-tick statement.
    # Only the VALID ticks after the first NaN are undefined (REQ-FS-AFTER-01), so the two later
    # NaN ticks are subtracted from the undefined count.
    assert ref["undefined"].sum() == n - 1 - int(np.min(nan_at)) - 2
