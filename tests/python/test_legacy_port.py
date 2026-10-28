"""Port of legacy/tests/test_{cov,cuv,occ,ocd}.c to Tier A tables.

The legacy programs step one channel at a time through: normal operation, an
opposite-direction current (OCC/OCD), an N-1 excursion with interruption, a trip on
exactly the N-th threshold tick, latch behaviour between recovery and trip, an M-1
recovery with interruption, and recovery on exactly the M-th tick; then a list of
configuration / state / measurement / NULL rejections. Here the same sequences are
tables run through the unified DUT (both entries). OCD uses the unified signed
convention (trip -40 A, recovery -5 A) instead of the legacy magnitudes.
"""

from __future__ import annotations

import numpy as np
import pytest

from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import DEFAULT_DLL, _State

needs_dll = pytest.mark.skipif(not DEFAULT_DLL.exists(), reason="DUT DLL not built")

THR = [4.20, 4.10, 3.00, 3.20, 40.0, 5.0, -40.0, -5.0]
DLY = [50, 20, 50, 20, 20, 10, 20, 10]
CFG = DutConfig.from_flat(THR, DLY)
NOMINAL = (3.70, 3.70, 0.0)
FAILSAFE_MASK = 0x8000000F

# channel -> stimulus levels and expectations copied from the legacy test programs
CASES = {
    "COV": dict(col=0, normal=4.15, fault=4.21, thr=4.20, between=4.15, rec=4.10, N=50, M=20, fet="charge_enable", normal_ticks=60),
    "CUV": dict(col=1, normal=3.30, fault=2.95, thr=3.00, between=3.10, rec=3.20, N=50, M=20, fet="discharge_enable", normal_ticks=60),
    "OCC": dict(col=2, normal=10.0, fault=45.0, thr=40.0, between=20.0, rec=5.0, N=20, M=10, fet="charge_enable", normal_ticks=30, opposite=-50.0),
    "OCD": dict(col=2, normal=-10.0, fault=-45.0, thr=-40.0, between=-20.0, rec=-5.0, N=20, M=10, fet="discharge_enable", normal_ticks=30, opposite=45.0),
}


def _row(col: int, value: float) -> list[float]:
    r = list(NOMINAL)
    r[col] = value
    return r


@pytest.fixture(scope="module", params=["caller", "step"])
def dll(request):
    return DutDll(entry=request.param)


@needs_dll
@pytest.mark.parametrize("ch", list(CASES))
def test_legacy_sequence(dll, ch):
    c = CASES[ch]
    col, N, M = c["col"], c["N"], c["M"]
    rows: list[list[float]] = []
    marks: dict[str, tuple[int, int]] = {}     # phase -> [start, end) tick range

    def phase(name: str, ticks: int, value: float) -> None:
        marks[name] = (len(rows), len(rows) + ticks)
        rows.extend([_row(col, value)] * ticks)

    phase("normal", c["normal_ticks"], c["normal"])
    if "opposite" in c:
        phase("opposite", N + 2, c["opposite"])                 # other-direction current never trips this channel
    phase("excursion", N - 1, c["fault"])                        # N-1 qualifying ticks ...
    phase("interrupt", 1, c["between"])                          # ... then one non-qualifying tick resets the counter
    phase("qualify", N - 1, c["thr"])                            # exactly at the threshold (inclusive comparison)
    phase("trip", 1, c["thr"])                                   # N-th tick -> trip
    if ch == "OCC":
        phase("opposite_while_tripped", 1, c["opposite"])        # -50 A qualifies recovery (<= +5 A): count 1
    phase("latched", 1, c["between"])                            # inside the band: stays tripped, recovery count reset
    phase("rec_partial", M - 1, c["rec"])
    phase("rec_interrupt", 1, c["between"])                      # resets the recovery counter
    phase("rec_qualify", M - 1, c["rec"])
    phase("recover", 1, c["rec"])                                # M-th tick -> recovered

    log = run_sequence(dll, CFG, np.array(rows))
    trip, count, fet = log[f"trip_{ch.lower()}"], log[f"count_{ch.lower()}"], log[c["fet"]]
    assert (log["status"] == 0).all(), "every input in the legacy sequence is valid"

    def during(name: str, *, tripped: int, enable: int | None = None) -> None:
        a, b = marks[name]
        assert (trip[a:b] == tripped).all(), f"{ch} {name}: tripped != {tripped} at {np.where(trip[a:b] != tripped)[0][:5] + a}"
        if enable is not None:
            assert (fet[a:b] == enable).all(), f"{ch} {name}: {c['fet']} != {enable}"

    def at_end(name: str, **want) -> None:
        k = marks[name][1] - 1
        got = {"tripped": int(trip[k]), "count": int(count[k]), "enable": int(fet[k])}
        for key, val in want.items():
            assert got[key] == val, f"{ch} {name} (tick {k}): {key} = {got[key]}, expected {val}; got {got}"

    during("normal", tripped=0, enable=1)
    if "opposite" in c:
        during("opposite", tripped=0, enable=1)
    during("excursion", tripped=0, enable=1)
    at_end("interrupt", count=0, tripped=0)
    during("qualify", tripped=0)
    at_end("trip", tripped=1, enable=0)
    if ch == "OCC":
        at_end("opposite_while_tripped", count=1, tripped=1)
    at_end("latched", tripped=1, enable=0, count=0)
    during("rec_partial", tripped=1, enable=0)
    at_end("rec_interrupt", count=0, tripped=1)
    during("rec_qualify", tripped=1)
    at_end("recover", count=0, tripped=0, enable=1)
    # Cross-channel behaviour of the unified DUT (the legacy programs stepped one channel only):
    # the voltage channels never trip, but the N+2 opposite-direction ticks of the OCC/OCD
    # sequences (|45..50| A, beyond the other current channel's 40 A threshold) trip the OTHER
    # current channel on its N-th tick, and it recovers M ticks into the excursion phase.
    other_current = {"OCC": "ocd", "OCD": "occ"}.get(ch)
    for other in ("cov", "cuv", "occ", "ocd"):
        if other == ch.lower():
            continue
        got = log[f"trip_{other}"]
        if other == other_current:
            oc = CASES[other.upper()]
            exp = np.zeros(len(rows), dtype=int)
            exp[marks["opposite"][0] + oc["N"] - 1: marks["excursion"][0] + oc["M"] - 1] = 1
            assert np.array_equal(got, exp), f"{other} trip pattern during the {ch} sequence: first mismatch at tick {int(np.argmax(got != exp))}"
        else:
            assert (got == 0).all(), f"{other} tripped during the {ch} sequence"


def _flat_with(**changes) -> tuple[list, list]:
    t, d = list(THR), list(DLY)
    for k, v in changes.items():
        kind, idx = k[0], int(k[1:])
        (t if kind == "t" else d)[idx] = v
    return t, d


# legacy "must be rejected" cases, expressed as single-field config edits (t<slot>=threshold, d<slot>=delay)
REJECTED_CONFIGS = {
    "cov_zero_trip_delay": dict(d0=0), "cov_zero_recovery_delay": dict(d1=0),
    "cuv_reversed_thresholds": dict(t2=3.20, t3=3.00), "cuv_equal_thresholds": dict(t3=3.00),
    "cuv_zero_trip_delay": dict(d2=0), "cuv_zero_recovery_delay": dict(d3=0),
    "cuv_negative_trip_voltage": dict(t2=-0.01), "cuv_infinite_recovery": dict(t3=float("inf")),
    "occ_reversed_thresholds": dict(t4=5.0, t5=40.0), "occ_equal_thresholds": dict(t5=40.0),
    "occ_negative_recovery_current": dict(t5=-1.0), "occ_infinite_trip": dict(t4=float("inf")),
    "occ_zero_trip_delay": dict(d4=0), "occ_zero_recovery_delay": dict(d5=0),
    "ocd_reversed_thresholds": dict(t6=-5.0, t7=-40.0), "ocd_equal_thresholds": dict(t7=-40.0),
    "ocd_positive_recovery_current": dict(t7=1.0), "ocd_infinite_trip": dict(t6=float("-inf")),
    "ocd_zero_trip_delay": dict(d6=0), "ocd_zero_recovery_delay": dict(d7=0),
}


def _assert_fail_safe_tick(log: dict, k: int = 0) -> None:
    assert log["status"][k] == -1
    assert int(log["fault_mask"][k]) == FAILSAFE_MASK
    assert log["charge_enable"][k] == 0 and log["discharge_enable"][k] == 0
    assert all(log[f"trip_{c}"][k] == 1 for c in ("cov", "cuv", "occ", "ocd"))
    assert all(log[f"count_{c}"][k] == 0 for c in ("cov", "cuv", "occ", "ocd"))


@needs_dll
@pytest.mark.parametrize("name", list(REJECTED_CONFIGS))
def test_legacy_rejected_configuration(dll, name):
    t, d = _flat_with(**REJECTED_CONFIGS[name])
    log = run_sequence(dll, DutConfig.from_flat(t, d), np.array([NOMINAL]))
    _assert_fail_safe_tick(log)


@needs_dll
@pytest.mark.parametrize("ch,field,value", [
    (ch, f, v) for ch in ("cov", "cuv", "occ", "ocd")
    for f, v in (("completed_trip_counter", "N"), ("completed_recovery_counter", "M"), ("invalid_tripped_value", 2))
])
def test_legacy_rejected_input_state(dll, ch, field, value):
    """count == delay (a completed counter) or tripped not in {0,1} must not be accepted as input state."""
    st = _State()
    chan = getattr(st, ch)
    i = ("cov", "cuv", "occ", "ocd").index(ch)
    if field == "completed_trip_counter":
        chan.count, chan.tripped = DLY[2 * i], 0
    elif field == "completed_recovery_counter":
        chan.count, chan.tripped = DLY[2 * i + 1], 1
    else:
        chan.count, chan.tripped = 0, 2
    log = run_sequence(dll, CFG, np.array([NOMINAL]), initial_state=st)
    _assert_fail_safe_tick(log)


@needs_dll
@pytest.mark.parametrize("sample", [
    (float("nan"), 3.70, 0.0), (3.70, 3.70, float("nan")), (-0.01, -0.01, 0.0), (3.70, 3.70, float("inf")),
])
def test_legacy_rejected_measurement(dll, sample):
    log = run_sequence(dll, CFG, np.array([NOMINAL, sample]))
    assert log["status"][0] == 0
    _assert_fail_safe_tick(log, 1)


@needs_dll
def test_legacy_null_pointers_are_rejected(dll):
    import ctypes as C
    lib = dll._lib
    assert lib.bms_protection_step(None, None, None, None, None) == -1
    thr = (C.c_float * 8)(*THR)
    dly = (C.c_uint32 * 8)(*DLY)
    cnt, trp = (C.c_uint32 * 4)(), (C.c_int32 * 4)()
    ce, de, fm = C.c_int32(), C.c_int32(), C.c_uint32()
    call = dll._caller
    assert call(3.7, 3.7, 0.0, None, dly, cnt, trp, cnt, trp, C.byref(ce), C.byref(de), C.byref(fm)) == -1
    assert call(3.7, 3.7, 0.0, thr, dly, cnt, trp, None, trp, C.byref(ce), C.byref(de), C.byref(fm)) == -1
    assert call(3.7, 3.7, 0.0, thr, dly, cnt, trp, cnt, trp, None, C.byref(de), C.byref(fm)) == -1
    # and a valid call through the same pointer still works
    assert call(3.7, 3.7, 0.0, thr, dly, cnt, trp, cnt, trp, C.byref(ce), C.byref(de), C.byref(fm)) == 0
    assert ce.value == 1 and de.value == 1 and fm.value == 0
