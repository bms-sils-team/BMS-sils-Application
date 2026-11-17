"""The state of the FETs when a run starts (decision of the team lead, 2026-11-17).

The reference trace is a pack that is connected from the first tick: without a fault both enables are 1 from tick 0.
Firmware that keeps its FETs off after a reset until it has decided to connect was therefore a FAIL on every tick
before its connection, in every scenario. A run can now declare its start condition: ``initial_fets`` "on" (the
default) or "off", and for "off" the time ``startup_s`` by which the pack has connected by itself.

Expectations:

* a run that declares nothing, or "on", is judged and recorded exactly as before: the same checks, reason texts and
  keys of the run conditions;
* with "off" an enable that is still 0 is not compared before the DUT turned it on for the first time, at most until
  the deadline tick; from there on every tick is compared, so an enable that goes on while the reference holds it off,
  or goes off again without a fault, is a mismatch;
* CHK-STARTUP-CONNECT follows the trace check: PASS when every enable was turned on in time or is held off by a
  protection at the deadline, FAIL (STARTUP_LATE) when one is still off there although nothing holds it off,
  INCONCLUSIVE when the log ends before the deadline (STARTUP_PENDING) or the deadline follows an invalid input
  (REQ_UNDEFINED);
* the enable checks of a trip and the resume check of the plant use the same rule;
* a Tier A run of such a pack begins with a lead-in of nominal input as long as the deadline, because Tier A gives
  the DUT its inputs whatever the FETs do; the scenario itself and its evidence key do not change;
* a closed-loop job carries ``pack.initial_fets`` and ``pack.startup_s`` only for "off", and the judge reads them from
  the job; the command line and the contracts know the keys.

The oracle tests use two hand-made rules with short times (over-voltage: 4.2 V for 3 ticks, back at 4.1 V for 2
ticks; under-voltage: 2.5 V for 3 ticks, back at 2.7 V for 2 ticks), a tick of 0.1 s and a deadline of 1.0 s, which
is tick 10. The engine side is engine/tests/test_initial_fets.m. No MATLAB is needed here; the tests with the
shipped example need its DLL.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import numpy as np
import pytest
import yaml

from bms_core.cli import main
from bms_core.evidence import run_suite
from bms_core.evidence.suite import evaluate_scenario
from bms_core.harness_a import DutConfig, DutDll
from bms_core.harness_a import run_sequence as run_sequence_here
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, evaluate_trip_requirement
from bms_core.oracle.applicability import (STARTUP_S_DEFAULT, lead_in_ticks, startup_condition, startup_of, tier_a_conditions,
                                           tier_b_conditions)
from bms_core.oracle.checks import SignalLog, startup_deadline_tick, startup_not_compared
from bms_core.oracle.physical import evaluate_physical_cutoff
from bms_core.oracle.reference_model import ChannelRule, compare_trace, reference_trace
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import Fault, ScenarioSpec, Segment, with_lead_in
from bms_core.tier_b import judge_tier_b_full, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
GENERATED = ROOT / "scenarios" / "generated" / "REQSET-M50T-3S4P-V0"
CL_SCENARIO = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")

TS = 0.1
OFF = {"startup_s": 1.0}                         # the start condition of the oracle tests: deadline tick 10
CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
RULES = {"COV": ChannelRule("COV", "max_group_voltage_v", ">=", 4.2, 3, "<=", 4.1, 2),
         "CUV": ChannelRule("CUV", "min_group_voltage_v", "<=", 2.5, 3, ">=", 2.7, 2)}
OLD_CONDITION_KEYS = ["tier", "ns", "np", "temperature_c", "current_a", "soc", "source", "not_declared", "current_schedule"]


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


# ----------------------------------------------------------------------------- hand-made logs
def _log(n: int, *, vmax=None, vmin=None, current=None) -> SignalLog:
    """A log of n ticks whose outputs are the ones of the reference trace for the two rules: a DUT that does what the
    rules say and is connected from the first tick. ``vmax`` / ``vmin`` / ``current``: per-tick inputs (default 3.7 V,
    3.7 V, 0 A)."""
    def series(x, default):
        return np.full(n, default) if x is None else np.asarray(x, dtype=float)

    blank = np.zeros(n, dtype=np.int64)
    log = SignalLog(t=np.arange(n) * TS, ts_s=TS,
                    signals={"max_group_voltage_v": series(vmax, 3.7), "min_group_voltage_v": series(vmin, 3.7),
                             "pack_current_a": series(current, 0.0), "temperature_c": np.full(n, 25.0)},
                    tripped={ch: blank.copy() for ch in CHANNELS}, charge_enable=blank.copy(), discharge_enable=blank.copy(),
                    status=blank.copy(), fault_mask=blank.copy())
    ref = reference_trace(RULES, log)
    log.tripped = {ch: ref["tripped"][ch].copy() for ch in CHANNELS}
    log.charge_enable, log.discharge_enable = ref["charge_enable"].copy(), ref["discharge_enable"].copy()
    log.status, log.fault_mask = ref["status"].copy(), ref["fault_mask"].copy()
    return log


def _starts_off(log: SignalLog, *, charge_from, discharge_from) -> SignalLog:
    """The log of a DUT that keeps its charge enable off before tick ``charge_from`` and its discharge enable off
    before tick ``discharge_from`` (None: on every tick); everything else as it was."""
    n = len(log.t)
    log.charge_enable[: n if charge_from is None else charge_from] = 0
    log.discharge_enable[: n if discharge_from is None else discharge_from] = 0
    return log


def _trace(log: SignalLog, startup=None) -> list:
    ref = reference_trace(RULES, log)
    return compare_trace(ref, log, req_ids=["REQ-A", "REQ-B"], **({} if startup is None else {"startup": startup}))


def _ids(checks) -> list[tuple]:
    return [(c.check_id, c.verdict, c.reason_code) for c in checks]


# ----------------------------------------------------------------------------- the rule of the leading ticks
def test_the_deadline_tick_is_the_last_tick_at_which_a_first_turn_on_is_in_time():
    assert startup_deadline_tick(1.0, 0.1) == 10 and startup_deadline_tick(5.0, 0.1) == 50
    assert startup_deadline_tick(0.95, 0.1) == 9 and startup_deadline_tick(0.0, 0.1) == 0
    assert startup_deadline_tick(0.3, 0.1) == 3          # 0.3 / 0.1 is 2.9999999999999996 in floating point


@pytest.mark.parametrize("charge_from, discharge_from, n, expected", [
    (6, 6, 30, {"charge_enable": 6, "discharge_enable": 6}),          # before the first turn-on
    (0, 4, 30, {"charge_enable": 0, "discharge_enable": 4}),          # each enable by itself
    (10, 11, 30, {"charge_enable": 10, "discharge_enable": 10}),      # never on the deadline tick or after it
    (None, 25, 30, {"charge_enable": 10, "discharge_enable": 10}),
    (None, None, 8, {"charge_enable": 8, "discharge_enable": 8}),     # a log that ends before the deadline
])
def test_an_enable_is_not_compared_before_its_first_turn_on_and_at_most_until_the_deadline(charge_from, discharge_from, n, expected):
    log = _starts_off(_log(n), charge_from=charge_from, discharge_from=discharge_from)
    assert startup_not_compared(log, OFF) == expected
    assert startup_not_compared(log, None) == {}          # a pack that starts connected: every tick is compared


def test_a_run_that_declares_nothing_is_compared_on_every_tick_as_before():
    log = _starts_off(_log(30), charge_from=6, discharge_from=6)
    (check,) = _trace(log)
    assert (check.check_id, check.verdict, check.reason_code) == ("CHK-TRACE-REFMODEL", FAIL, "TRACE_MISMATCH")
    assert check.reason == "12 mismatching samples on 30 defined ticks"
    assert check.measured == {"tripped_COV": 0, "tripped_CUV": 0, "tripped_OCC": 0, "tripped_OCD": 0, "tripped_OT": 0,
                              "tripped_UT": 0, "charge_enable": 6, "discharge_enable": 6, "status": 0,
                              "fault_mask_channel_bits": 0}
    assert check.req_id == "REQ-A,REQ-B" and check.tolerance == {"latency_ticks": 0}


def test_a_pack_that_starts_off_and_connects_in_time_passes():
    log = _starts_off(_log(30), charge_from=6, discharge_from=4)
    trace, connect = _trace(log, OFF)
    assert _ids([trace, connect]) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-STARTUP-CONNECT", PASS, "OK")]
    assert trace.measured["startup_not_compared_ticks"] == {"charge_enable": 6, "discharge_enable": 4}
    assert trace.measured["charge_enable"] == 0 and trace.measured["discharge_enable"] == 0
    assert trace.reason.startswith("0 mismatching samples on 30 defined ticks; the pack starts with its FETs off")
    assert connect.req_id == trace.req_id == "REQ-A,REQ-B"
    assert connect.expected == {"initial_fets": "off", "connected_by_s": 1.0, "deadline_tick": 10}
    assert connect.measured == {
        "charge_enable": {"state": "connected", "first_on_tick": 6, "first_on_s": 0.6, "held_off_by": []},
        "discharge_enable": {"state": "connected", "first_on_tick": 4, "first_on_s": 0.4, "held_off_by": []}}
    assert "charge_enable on from tick 6 (0.6 s)" in connect.reason and "deadline 1 s (tick 10)" in connect.reason


@pytest.mark.parametrize("charge_from, verdict, code, mismatches", [
    (0, PASS, "OK", 0),                       # a DUT that is connected from the first tick also meets the condition
    (10, PASS, "OK", 0),                      # on the deadline tick: in time
    (11, FAIL, "STARTUP_LATE", 1),            # one tick late: tick 10 is a mismatch
    (25, FAIL, "STARTUP_LATE", 15),           # ticks 10..24
    (None, FAIL, "STARTUP_LATE", 20),         # never: ticks 10..29
])
def test_the_deadline_is_judged_to_the_tick(charge_from, verdict, code, mismatches):
    log = _starts_off(_log(30), charge_from=charge_from, discharge_from=6)
    trace, connect = _trace(log, OFF)
    assert (connect.check_id, connect.verdict, connect.reason_code) == ("CHK-STARTUP-CONNECT", verdict, code)
    assert trace.measured["charge_enable"] == mismatches and trace.measured["discharge_enable"] == 0
    assert trace.verdict == (PASS if mismatches == 0 else FAIL)
    state = connect.measured["charge_enable"]
    assert state["state"] == ("connected" if verdict == PASS else "late") and state["first_on_tick"] == charge_from
    if verdict == FAIL:
        assert "charge_enable still off at the deadline although nothing holds it off" in connect.reason
        assert ("never on in this log" if charge_from is None else f"first on at tick {charge_from}") in connect.reason


@pytest.mark.parametrize("n", [8, 10])
def test_a_log_that_ends_before_the_deadline_leaves_the_connection_open(n):
    """Ticks 0..n-1 with the deadline at tick 10: the tick of the deadline is not in the log."""
    log = _starts_off(_log(n), charge_from=None, discharge_from=None)
    trace, connect = _trace(log, OFF)
    assert _ids([trace, connect]) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-STARTUP-CONNECT", INCONCLUSIVE, "STARTUP_PENDING")]
    assert connect.measured["charge_enable"]["state"] == connect.measured["discharge_enable"]["state"] == "pending"
    assert f"the log ends at tick {n - 1}" in connect.reason and "had not connected" in connect.reason
    # with the deadline tick in the log, the same DUT is late
    late = _trace(_starts_off(_log(11), charge_from=None, discharge_from=None), OFF)
    assert _ids(late) == [("CHK-TRACE-REFMODEL", FAIL, "TRACE_MISMATCH"), ("CHK-STARTUP-CONNECT", FAIL, "STARTUP_LATE")]
    assert late[0].measured["charge_enable"] == 1 and late[0].measured["discharge_enable"] == 1


def test_an_enable_that_goes_off_again_without_a_fault_is_a_mismatch():
    log = _starts_off(_log(30), charge_from=6, discharge_from=6)
    log.charge_enable[15:18] = 0                          # connected at tick 6, off again on ticks 15, 16 and 17
    trace, connect = _trace(log, OFF)
    assert (trace.verdict, trace.reason_code, trace.measured["charge_enable"]) == (FAIL, "TRACE_MISMATCH", 3)
    assert connect.verdict == PASS                        # it had connected in time: the trace holds the rest against it


def test_an_enable_that_goes_on_while_a_protection_holds_it_off_is_a_mismatch():
    """Over-voltage from tick 2: tripped from tick 4 (the third tick), so the charge enable is 0 from tick 4 on."""
    vmax = [3.7, 3.7] + [4.3] * 28
    good = _log(30, vmax=vmax)
    assert list(good.tripped["COV"][:6]) == [0, 0, 0, 0, 1, 1] and list(good.charge_enable[:6]) == [1, 1, 1, 1, 0, 0]
    log = _starts_off(_log(30, vmax=vmax), charge_from=None, discharge_from=6)
    log.charge_enable[6:] = 1                             # the DUT connects its charge FET at tick 6, during the trip
    trace, connect = _trace(log, OFF)
    assert (trace.verdict, trace.measured["charge_enable"]) == (FAIL, 24)       # ticks 6..29
    assert trace.measured["startup_not_compared_ticks"] == {"charge_enable": 6, "discharge_enable": 6}
    assert connect.measured["charge_enable"]["state"] == "connected"            # it did turn the FET on in time


def test_a_protection_that_holds_an_enable_off_at_the_deadline_owes_no_connection():
    vmax = [3.7, 3.7] + [4.3] * 28
    log = _starts_off(_log(30, vmax=vmax), charge_from=None, discharge_from=6)   # charge: off for the trip, as the rule says
    trace, connect = _trace(log, OFF)
    assert _ids([trace, connect]) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-STARTUP-CONNECT", PASS, "OK")]
    assert connect.measured["charge_enable"] == {"state": "held_off", "first_on_tick": None, "first_on_s": None,
                                                 "held_off_by": ["COV"]}
    assert "charge_enable held off at the deadline by COV" in connect.reason


def test_a_pack_that_never_connects_is_caught_when_the_protection_lets_go():
    """Over-voltage on ticks 2..13, then 4.0 V: tripped on ticks 4..14, recovered from tick 15 (the second tick)."""
    vmax = [3.7, 3.7] + [4.3] * 12 + [4.0] * 16
    good = _log(30, vmax=vmax)
    assert list(np.flatnonzero(good.tripped["COV"])) == list(range(4, 15)) and list(good.charge_enable[13:17]) == [0, 0, 1, 1]
    log = _starts_off(_log(30, vmax=vmax), charge_from=None, discharge_from=6)
    trace, connect = _trace(log, OFF)
    assert connect.verdict == PASS and connect.measured["charge_enable"]["state"] == "held_off"   # at tick 10: tripped
    assert (trace.verdict, trace.measured["charge_enable"]) == (FAIL, 15)                         # ticks 15..29


def test_a_deadline_after_an_invalid_input_is_not_judged():
    """A NaN at tick 3: that tick is the fail-safe tick, and the valid ticks after it are not specified."""
    vmax = [3.7, 3.7, 3.7, float("nan")] + [3.7] * 26
    log = _starts_off(_log(30, vmax=vmax), charge_from=None, discharge_from=None)
    checks = _trace(log, OFF)
    assert _ids(checks) == [("CHK-TRACE-REFMODEL", PASS, "OK"), ("CHK-STARTUP-CONNECT", INCONCLUSIVE, "REQ_UNDEFINED"),
                            ("CHK-TRACE-AFTER-INVALID", INCONCLUSIVE, "REQ_UNDEFINED")]
    assert checks[0].reason.startswith("0 mismatching samples on 4 defined ticks")
    assert checks[1].measured["charge_enable"]["state"] == "undefined"


def test_trip_flags_status_and_mask_are_compared_on_every_tick_of_a_pack_that_starts_off():
    vmax = [3.7, 3.7] + [4.3] * 28
    log = _starts_off(_log(30, vmax=vmax), charge_from=None, discharge_from=6)
    log.tripped["COV"][4] = 0                             # the DUT trips one tick late, inside its start-up
    log.fault_mask[4] = 0
    trace, _ = _trace(log, OFF)
    assert trace.verdict == FAIL and trace.measured["tripped_COV"] == 1 and trace.measured["fault_mask_channel_bits"] == 1
    assert trace.measured["first_mismatch_COV"] == {"tick": 4, "expected": 1, "logged": 0}


# ----------------------------------------------------------------------------- the enables while tripped, and the plant
def _cuv_log(n: int = 120) -> SignalLog:
    """Under-voltage of the shipped set (2.5 V for 50 ticks): 2.4 V from tick 10, tripped from tick 59; the DUT keeps
    its discharge enable off from the trip on and turns its charge enable on at tick 80 only."""
    blank = np.zeros(n, dtype=np.int64)
    tripped = {ch: blank.copy() for ch in CHANNELS}
    tripped["CUV"][59:] = 1
    charge = np.ones(n, dtype=np.int64)
    charge[:80] = 0
    discharge = blank.copy()
    mask = blank.copy()
    mask[59:] = 1 << 1
    vmin = np.full(n, 3.7)
    vmin[10:] = 2.4
    return SignalLog(t=np.arange(n) * TS, ts_s=TS,
                     signals={"max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": vmin,
                              "pack_current_a": np.zeros(n), "temperature_c": np.full(n, 25.0)},
                     tripped=tripped, charge_enable=charge, discharge_enable=discharge, status=blank.copy(), fault_mask=mask)


def test_the_enables_while_tripped_are_compared_from_the_connection_on(rs):
    req = oracle_view(rs.by_id("REQ-CUV-TRIP-01"))
    assert req["expected_outputs"]["while_tripped"]["charge_enable"] == "unchanged"
    log = _cuv_log()
    before = {c.check_id: c for c in evaluate_trip_requirement(req, log, tier="A")}
    assert before["CHK-TRIP-LATENCY"].verdict == PASS and before["CHK-TRIP-LATENCY"].measured["trip_tick"] == 59
    assert (before["CHK-FET-CHARGE_ENABLE-DURING"].verdict, before["CHK-FET-CHARGE_ENABLE-DURING"].reason_code) == (FAIL, "FET_MISMATCH")
    assert before["CHK-FET-CHARGE_ENABLE-DURING"].measured == {"charge_enable": [0, 1]}
    # the pack starts off with a deadline of 10 s (tick 100) and connects its charge FET at tick 80
    after = {c.check_id: c for c in evaluate_trip_requirement(req, log, tier="A", startup={"startup_s": 10.0})}
    assert after["CHK-FET-CHARGE_ENABLE-DURING"].verdict == PASS
    assert after["CHK-FET-CHARGE_ENABLE-DURING"].measured == {"charge_enable": [0, 1], "not_compared_before_tick": 80}
    assert after["CHK-FET-DISCHARGE_ENABLE-DURING"].verdict == before["CHK-FET-DISCHARGE_ENABLE-DURING"].verdict == PASS
    assert "not_compared_before_tick" not in after["CHK-FET-DISCHARGE_ENABLE-DURING"].measured   # 0 is what is expected there
    # a deadline of 6 s (tick 60): the charge enable is still off there, and the ticks from 60 on count
    late = {c.check_id: c for c in evaluate_trip_requirement(req, log, tier="A", startup={"startup_s": 6.0})}
    assert late["CHK-FET-CHARGE_ENABLE-DURING"].verdict == FAIL
    assert late["CHK-FET-CHARGE_ENABLE-DURING"].measured["not_compared_before_tick"] == 60
    # no start condition: the checks are the ones of the call without the argument, key for key
    assert [c.to_dict() for c in evaluate_trip_requirement(req, log, tier="A", startup=None)] == \
        [c.to_dict() for c in evaluate_trip_requirement(req, log, tier="A")]


def _recovered_cov(n: int = 100, *, charge_from) -> SignalLog:
    """Over-voltage tripped on ticks 20..39 and recovered from tick 40; the charge enable is off before ``charge_from``."""
    blank = np.zeros(n, dtype=np.int64)
    tripped = {ch: blank.copy() for ch in CHANNELS}
    tripped["COV"][20:40] = 1
    charge = np.ones(n, dtype=np.int64)
    charge[20:40] = 0
    charge[:charge_from] = 0
    return SignalLog(t=np.arange(n) * TS, ts_s=TS,
                     signals={"max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.7),
                              "pack_current_a": np.zeros(n), "temperature_c": np.full(n, 25.0)},
                     tripped=tripped, charge_enable=charge, discharge_enable=np.ones(n, dtype=np.int64),
                     status=blank.copy(), fault_mask=blank.copy())


def _plant(n: int, *, current_from_s: float) -> dict:
    """A plant log every 0.05 s: a charge of 5 A is requested all the time and flows from ``current_from_s`` on."""
    t = np.arange(0, n * 2) * 0.05
    return {"t": t, "i_cmd_a": np.full(len(t), 5.0), "i_pack_a": np.where(t >= current_from_s - 1e-9, 5.0, 0.0)}


def test_a_recovery_before_the_connection_does_not_owe_the_current_yet(rs):
    cov, act = oracle_view(rs.by_id("REQ-COV-TRIP-01")), oracle_view(rs.by_id("REQ-ACT-DELAY-01"))
    assert act["delay_ticks"] == 1
    # the pack connects its charge FET at tick 70; the channel recovered at tick 40, and the current flows from 7.1 s
    log, plant = _recovered_cov(charge_from=70), _plant(100, current_from_s=7.1)
    plain = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant)}
    assert (plain["CHK-PHYS-RESUME"].verdict, plain["CHK-PHYS-RESUME"].reason_code) == (FAIL, "CURRENT_NOT_RESUMED")
    off = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant, startup={"startup_s": 8.0})}
    assert (off["CHK-PHYS-RESUME"].verdict, off["CHK-PHYS-RESUME"].reason_code) == (INCONCLUSIVE, "STARTUP_PENDING")
    assert "recovered at tick 40" in off["CHK-PHYS-RESUME"].reason
    assert off["CHK-PHYS-CUTOFF"].to_dict() == plain["CHK-PHYS-CUTOFF"].to_dict()
    # a deadline of 3 s (tick 30) lies before the recovery: the pack owes the current, as a connected pack does
    due = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant, startup={"startup_s": 3.0})}
    assert (due["CHK-PHYS-RESUME"].verdict, due["CHK-PHYS-RESUME"].reason_code) == (FAIL, "CURRENT_NOT_RESUMED")
    # a current that did flow again is a PASS whatever the start condition
    log, plant = _recovered_cov(charge_from=0), _plant(100, current_from_s=4.1)
    for startup in (None, {"startup_s": 8.0}):
        resumed = {c.check_id: c for c in evaluate_physical_cutoff(cov, act, log, plant, startup=startup)}
        assert (resumed["CHK-PHYS-RESUME"].verdict, resumed["CHK-PHYS-RESUME"].reason_code) == (PASS, "OK")


# ----------------------------------------------------------------------------- the conditions a run declares
def test_the_start_condition_is_checked():
    assert startup_condition(None, None) == (None, None)
    assert startup_condition("on", None) == ("on", None)
    assert startup_condition("off", None) == ("off", STARTUP_S_DEFAULT) == ("off", 5.0)
    assert startup_condition("off", 3) == ("off", 3.0) and startup_condition("off", 0) == ("off", 0.0)
    for state, deadline, why in (("open", None, "must be 'on' or 'off'"), (1, None, "must be 'on' or 'off'"),
                                 ("off", -1, "a number of seconds >= 0"), ("off", "soon", "a number of seconds >= 0"),
                                 ("off", True, "a number of seconds >= 0"), ("off", float("inf"), "a number of seconds >= 0"),
                                 ("on", 3, "initial_fets is not 'off'"), (None, 3, "initial_fets is not 'off'")):
        with pytest.raises(ValueError, match=why):
            startup_condition(state, deadline)


def test_a_run_that_declares_no_start_condition_keeps_the_keys_of_its_conditions():
    a = tier_a_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "source": "x"})
    b = tier_b_conditions({"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5},
                          {"mode": "plant", "request": {"t": [0], "i_a": [1.0]}, "stop_time_s": 10, "ts_s": 0.1})
    for cond in (a, b):
        assert list(cond.to_dict()) == OLD_CONDITION_KEYS
        assert startup_of(cond) is None and lead_in_ticks(cond, 0.1) == 0
        assert not {"initial_fets", "startup_s", "lead_in_s"} & (set(cond.source) | set(cond.not_declared))
    on = tier_a_conditions({"ns": 3, "initial_fets": "on"})
    assert on.initial_fets == "on" and startup_of(on) is None and lead_in_ticks(on, 0.1) == 0
    assert list(on.to_dict()) == OLD_CONDITION_KEYS + ["initial_fets"]


def test_a_tier_a_run_of_a_pack_that_starts_off_gets_the_deadline_as_its_lead_in():
    cond = tier_a_conditions({"ns": 3, "np": 4, "initial_fets": "off", "source": "declared on the command line"})
    assert (cond.initial_fets, cond.startup_s, cond.lead_in_s) == ("off", 5.0, 5.0)
    assert cond.source["initial_fets"] == "declared on the command line"
    assert cond.source["startup_s"] == "the default of 5 s (no startup_s given)" and "startup_s" in cond.source["lead_in_s"]
    assert startup_of(cond) == {"startup_s": 5.0} and lead_in_ticks(cond, 0.1) == 50
    assert list(cond.to_dict()) == OLD_CONDITION_KEYS + ["initial_fets", "startup_s", "lead_in_s"]
    # a deadline and a lead-in of the run's own
    own = tier_a_conditions({"initial_fets": "off", "startup_s": 3.0, "lead_in_s": 0})
    assert (own.startup_s, own.lead_in_s, lead_in_ticks(own, 0.1)) == (3.0, 0.0, 0) and startup_of(own) == {"startup_s": 3.0}
    assert lead_in_ticks(tier_a_conditions({"lead_in_s": 1.25}), 0.1) == 12          # the whole ticks that fit
    # values that cannot be read are recorded as not declared, never raised: the run is then judged as before
    bad = tier_a_conditions({"initial_fets": "open", "lead_in_s": -1})
    assert bad.initial_fets is None and bad.lead_in_s is None and startup_of(bad) is None
    assert "must be 'on' or 'off'" in bad.not_declared["initial_fets"] and ">= 0" in bad.not_declared["lead_in_s"]


def test_a_closed_loop_run_reads_the_start_condition_from_the_pack_of_its_job():
    stim = {"mode": "plant", "request": {"t": [0], "i_a": [1.0]}, "stop_time_s": 10, "ts_s": 0.1}
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5, "initial_fets": "off", "startup_s": 3.0}
    cond = tier_b_conditions(pack, stim, source="job.json")
    assert (cond.initial_fets, cond.startup_s, cond.lead_in_s) == ("off", 3.0, None)      # no lead-in: the loop is closed
    assert cond.source["initial_fets"] == "job.json pack.initial_fets" and cond.source["startup_s"] == "job.json pack.startup_s"
    assert startup_of(cond) == {"startup_s": 3.0} and lead_in_ticks(cond, 0.1) == 0
    assert startup_of(tier_b_conditions({**pack, "initial_fets": "on", "startup_s": None}, stim)) is None
    bad = tier_b_conditions({**pack, "initial_fets": "open"}, stim)
    assert bad.initial_fets is None and "not read" in bad.not_declared["initial_fets"]


# ----------------------------------------------------------------------------- the lead-in of a Tier A scenario
def test_a_lead_in_puts_nominal_ticks_in_front_of_a_scenario_and_moves_its_faults(rs):
    spec = ScenarioSpec(id="SCN-TEST-LEAD", tier="A", verifies=["REQ-COV-TRIP-01"], expect="trip",
                        segments=[Segment(ticks=10, values={"max_group_voltage_v": "nominal"}),
                                  Segment(ticks=60, values={"max_group_voltage_v": "thr"})],
                        faults=[Fault("offset", "max_group_voltage_v", 10, 20, value=0.01)], generator={"family": "THR"})
    led = with_lead_in(spec, 50)
    assert [s.ticks for s in led.segments] == [50, 10, 60] and led.segments[0].values == {} and led.segments[0].commands == {}
    assert (led.faults[0].t0_tick, led.faults[0].t1_tick) == (60, 70) and led.generator == {"family": "THR", "lead_in_ticks": 50}
    assert (spec.faults[0].t0_tick, len(spec.segments), spec.generator) == (10, 2, {"family": "THR"})    # the scenario is untouched
    assert led.sha256() != spec.sha256() and with_lead_in(spec, 0) is spec
    from bms_core.scenarios import realise_tier_a
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    plain, moved = realise_tier_a(spec, req_by_id), realise_tier_a(led, req_by_id)
    assert moved.shape == (120, 4) and np.array_equal(moved[50:], plain)
    assert np.array_equal(moved[:50], np.tile([3.70, 3.70, 0.0, 25.0], (50, 1)))
    with pytest.raises(ValueError, match="a lead-in is for a Tier A scenario"):
        with_lead_in(ScenarioSpec.load(CL_SCENARIO), 10)


# ----------------------------------------------------------------------------- Tier A with the shipped example
class StartsOff:
    """The shipped v2 example as the DUT of a pack that starts with its FETs off: its two enables are 0 on the first
    ``ticks`` ticks of every run, everything else is what the example gives. evaluate_scenario runs a DUT that says
    ``isolated`` through its own run_sequence."""

    isolated = True

    def __init__(self, ticks: int):
        self.dll, self.ticks = DutDll(DEFAULT_DLL_V2), ticks

    def run_sequence(self, cfg, stim, **kw):
        log = run_sequence_here(self.dll, cfg, stim, **kw)
        log["charge_enable"][: self.ticks] = 0
        log["discharge_enable"][: self.ticks] = 0
        return log


@pytest.fixture(scope="module")
def tier_a(rs):
    params = _json(PARAMS)
    return (DutConfig.from_flat(params["thresholds"], params["delays"]), {r.id: oracle_view(r) for r in rs.requirements})


def _evaluate(dut, tier_a, rs, scenario: str, conditions):
    cfg, req_by_id = tier_a
    spec = ScenarioSpec.load(GENERATED / f"{scenario}.yaml")
    verdict, checks, log = evaluate_scenario(dut, cfg, spec, req_by_id, rs, ts_s=rs.ts_s, conditions=conditions)
    return verdict, checks, log, spec


@needs_v2
def test_firmware_that_connects_after_three_seconds_fails_every_scenario_until_the_run_says_so(tier_a, rs):
    dut, pack = StartsOff(30), {"ns": 3, "np": 4, "temperature_c": 25.0}
    verdict, checks, log, spec = _evaluate(dut, tier_a, rs, "SCN-COV-THR-AT-01", pack)
    assert verdict == FAIL and len(log["t"]) == 100
    assert [(c.check_id, c.reason_code) for c in checks if c.verdict == FAIL] == [("CHK-TRACE-REFMODEL", "TRACE_MISMATCH")]
    assert "60 mismatching samples on 100 defined ticks" == checks[-1].reason

    verdict, checks, log, _ = _evaluate(dut, tier_a, rs, "SCN-COV-THR-AT-01", {**pack, "initial_fets": "off", "startup_s": 5.0})
    assert verdict == PASS and len(log["t"]) == 150                  # 50 ticks of lead-in, then the 100 of the scenario
    assert np.all(log["max_group_voltage_v"][:60] == np.float32(3.70)) and int(np.argmax(log["trip_cov"])) == 50 + 59
    by_id = {c.check_id: c for c in checks}
    assert [c.check_id for c in checks][-2:] == ["CHK-TRACE-REFMODEL", "CHK-STARTUP-CONNECT"]
    assert by_id["CHK-TRIP-LATENCY"].measured["trip_tick"] == 109 and by_id["CHK-TRIP-LATENCY"].verdict == PASS
    assert by_id["CHK-STARTUP-CONNECT"].measured["charge_enable"]["first_on_tick"] == 30
    assert by_id["CHK-TRACE-REFMODEL"].measured["startup_not_compared_ticks"] == {"charge_enable": 30, "discharge_enable": 30}

    # a deadline of 2 s: the same firmware is late, in the lead-in already
    verdict, checks, log, _ = _evaluate(dut, tier_a, rs, "SCN-COV-THR-AT-01", {**pack, "initial_fets": "off", "startup_s": 2.0})
    assert verdict == FAIL and len(log["t"]) == 120
    assert {(c.check_id, c.reason_code) for c in checks if c.verdict == FAIL} == {("CHK-TRACE-REFMODEL", "TRACE_MISMATCH"),
                                                                                  ("CHK-STARTUP-CONNECT", "STARTUP_LATE")}
    assert next(c for c in checks if c.check_id == "CHK-TRACE-REFMODEL").measured["charge_enable"] == 10      # ticks 20..29


@needs_v2
def test_without_a_lead_in_a_short_scenario_ends_before_the_pack_has_connected(tier_a, rs):
    """The over-current scenario has 10 nominal ticks and then the current: with no lead-in the DUT is given a current
    while its FETs are off, and the run ends at tick 49, before the deadline."""
    dut, off = StartsOff(60), {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_fets": "off", "startup_s": 8.0, "lead_in_s": 0}
    verdict, checks, log, _ = _evaluate(dut, tier_a, rs, "SCN-OCD-REC-AT-01", off)
    assert len(log["t"]) == 50 and verdict == INCONCLUSIVE
    connect = next(c for c in checks if c.check_id == "CHK-STARTUP-CONNECT")
    assert (connect.verdict, connect.reason_code) == (INCONCLUSIVE, "STARTUP_PENDING")
    # with the lead-in of the deadline the pack has connected before the scenario begins, and all of it is judged
    verdict, checks, log, _ = _evaluate(dut, tier_a, rs, "SCN-OCD-REC-AT-01", {**off, "lead_in_s": None})
    assert len(log["t"]) == 130 and verdict == PASS
    assert next(c for c in checks if c.check_id == "CHK-STARTUP-CONNECT").measured["discharge_enable"]["first_on_tick"] == 60


@needs_v2
def test_the_shipped_example_is_judged_as_before_whatever_the_run_declares(tier_a, rs):
    example = DutDll(DEFAULT_DLL_V2)
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0}
    for scenario in ("SCN-COV-THR-AT-01", "SCN-OCD-REC-AT-01", "SCN-CUV-CYCLE-X3-01", "SCN-COV-SENS-DROPOUTMNAN-01"):
        verdict, checks, log, _ = _evaluate(example, tier_a, rs, scenario, pack)
        v_on, c_on, log_on, _ = _evaluate(example, tier_a, rs, scenario, {**pack, "initial_fets": "on"})
        assert v_on == verdict and [c.to_dict() for c in c_on] == [c.to_dict() for c in checks]
        assert all(np.array_equal(log_on[k], log[k], equal_nan=True) for k in log if k != "ts_s")
        # declared as a pack that starts off, the example (connected from its first tick) keeps its verdict
        v_off, c_off, log_off, _ = _evaluate(example, tier_a, rs, scenario, {**pack, "initial_fets": "off"})
        assert v_off == verdict and len(log_off["t"]) == len(log["t"]) + 50
        connect = [c for c in c_off if c.check_id == "CHK-STARTUP-CONNECT"]
        assert len(connect) == 1 and connect[0].measured["charge_enable"]["first_on_tick"] == 0
        assert [(c.check_id, c.verdict, c.reason_code) for c in c_off if c.check_id != "CHK-STARTUP-CONNECT"] == \
            [(c.check_id, c.verdict, c.reason_code) for c in checks]


@needs_v2
def test_a_suite_records_the_start_condition_only_when_one_is_declared(tier_a, rs):
    cfg, _ = tier_a
    specs = [ScenarioSpec.load(GENERATED / f"{name}.yaml") for name in ("SCN-COV-THR-AT-01", "SCN-FS-INPUT-NAN-I-01")]
    plain = run_suite(specs, rs, cfg, DEFAULT_DLL_V2, conditions={"ns": 3, "np": 4, "temperature_c": 25.0})
    assert list(plain.run_conditions) == OLD_CONDITION_KEYS and list(plain.applicability["conditions"]) == OLD_CONDITION_KEYS
    off = run_suite(specs, rs, cfg, DEFAULT_DLL_V2, conditions={"ns": 3, "np": 4, "temperature_c": 25.0, "initial_fets": "off"})
    assert (off.run_conditions["initial_fets"], off.run_conditions["startup_s"], off.run_conditions["lead_in_s"]) == ("off", 5.0, 5.0)
    assert [r.verdict for r in off.results] == [r.verdict for r in plain.results] == [PASS, PASS]
    assert [r.ticks for r in off.results] == [r.ticks + 50 for r in plain.results]
    assert [r.scenario_sha256 for r in off.results] == [s.sha256() for s in specs]       # the scenario is the one of the file
    ids = [[c["check_id"] for c in r.checks] for r in off.results]
    assert "CHK-STARTUP-CONNECT" in ids[0] and "CHK-STARTUP-CONNECT" not in ids[1]        # no trip requirement: no trace


# ----------------------------------------------------------------------------- the command line
@needs_v2
def test_the_command_line_declares_the_start_condition_of_a_tier_a_run(tmp_path, capsys):
    scenario = GENERATED / "SCN-COV-THR-AT-01.yaml"
    base = ["run", str(scenario), "--reqset", str(M50T), "--dut-params", str(PARAMS), "--ns", "3", "--np", "4",
            "--temperature", "25"]

    def run(name: str, *more):
        out = tmp_path / name
        code = main(base + ["--out", str(out), *more])
        (folder,) = [p for p in out.iterdir() if p.is_dir()]
        return code, _json(folder / "run_record.json")

    code, plain = run("plain")
    conditions = plain["results"]["applicability"]["conditions"]
    assert code == 0 and list(conditions) == OLD_CONDITION_KEYS and plain["scenario"]["ticks"] == 100
    code, off = run("off", "--initial-fets", "off", "--startup-s", "3")
    conditions = off["results"]["applicability"]["conditions"]
    assert code == 0 and off["results"]["verdict"] == "PASS" and off["scenario"]["ticks"] == 130
    assert (conditions["initial_fets"], conditions["startup_s"], conditions["lead_in_s"]) == ("off", 3.0, 3.0)
    assert off["scenario"]["sha256"] == plain["scenario"]["sha256"]
    assert [c["check_id"] for c in off["results"]["checks"]][-1] == "CHK-STARTUP-CONNECT"
    code, own = run("own_lead_in", "--initial-fets", "off", "--lead-in-s", "1")
    assert code == 0 and own["scenario"]["ticks"] == 110 and own["results"]["applicability"]["conditions"]["lead_in_s"] == 1.0
    capsys.readouterr()
    for bad in (["--startup-s", "3"], ["--initial-fets", "on", "--startup-s", "3"], ["--initial-fets", "off", "--startup-s", "-1"],
                ["--lead-in-s", "-2"]):
        assert main(base + ["--out", str(tmp_path / "refused"), *bad]) == 2
        assert "ERROR" in capsys.readouterr().err
    assert not (tmp_path / "refused").exists()             # a start condition that cannot be read starts no run


def test_the_command_line_writes_the_start_condition_into_the_pack_of_a_closed_loop_scenario():
    from argparse import Namespace

    from bms_core.cli import UsageError, _with_start_condition

    spec = ScenarioSpec.load(CL_SCENARIO)
    assert _with_start_condition(spec, Namespace(initial_fets=None, startup_s=None)) is spec
    off = _with_start_condition(spec, Namespace(initial_fets="off", startup_s=None))
    assert (off.pack["initial_fets"], off.pack["startup_s"]) == ("off", 5.0) and "initial_fets" not in spec.pack
    assert {k: v for k, v in off.pack.items() if k not in ("initial_fets", "startup_s")} == spec.pack
    assert _with_start_condition(off, Namespace(initial_fets="off", startup_s=2.5)).pack["startup_s"] == 2.5
    on = _with_start_condition(off, Namespace(initial_fets="on", startup_s=None))       # "on" takes the keys out
    assert on.pack == spec.pack and on.sha256() == spec.sha256()
    with pytest.raises(UsageError, match="initial_fets is not 'off'"):
        _with_start_condition(spec, Namespace(initial_fets=None, startup_s=2.0))


# ----------------------------------------------------------------------------- the closed loop: job, judge, contracts
def _cl_spec(**pack) -> ScenarioSpec:
    spec = ScenarioSpec.load(CL_SCENARIO)
    spec.pack = {**spec.pack, **pack}
    return spec


def test_a_job_carries_the_start_condition_only_for_a_pack_that_starts_off(rs):
    def job(**pack):
        return scenario_to_job(_cl_spec(**pack), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True)

    plain = job()
    assert json.dumps(plain, indent=2) == (RECORDED / "job.json").read_text(encoding="utf-8")     # the recorded job, byte for byte
    assert job(initial_fets="on") == plain                                                        # "on" is the job without the key
    off = job(initial_fets="off")
    assert (off["pack"]["initial_fets"], off["pack"]["startup_s"]) == ("off", 5.0)
    assert {k: v for k, v in off["pack"].items() if k not in ("initial_fets", "startup_s")} == plain["pack"]
    assert {k: v for k, v in off.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    assert job(initial_fets="off", startup_s=3)["pack"]["startup_s"] == 3.0
    assert _errors("job/1/job.schema.json", off) == [] and _errors("job/1/job.schema.json", plain) == []
    assert _errors("job/1/job.schema.json", {**off, "pack": {**off["pack"], "initial_fets": "open"}})
    assert _errors("job/1/job.schema.json", {**off, "pack": {**off["pack"], "startup_s": -1}})


@pytest.mark.parametrize("pack, why", [
    ({"initial_fets": "open"}, "pack.initial_fets must be 'on' or 'off'"),
    ({"initial_fets": "off", "startup_s": -1}, "pack.startup_s must be a number of seconds >= 0"),
    ({"initial_fets": "off", "startup_s": "soon"}, "pack.startup_s must be a number of seconds >= 0"),
    ({"startup_s": 3}, "pack.startup_s is the deadline of the connection"),
    ({"initial_fets": "on", "startup_s": 3}, "pack.startup_s is the deadline of the connection"),
])
def test_a_start_condition_the_closed_loop_cannot_use_is_refused_before_matlab(rs, tmp_path, fake_engine, pack, why):
    with pytest.raises(ValueError, match=why):
        scenario_to_job(_cl_spec(**pack), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    rec = run_tier_b(_cl_spec(**pack), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False)
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["verdict"], check["reason_code"]) == ("CHK-SCENARIO", "INCONCLUSIVE", "SCENARIO_INVALID")
    assert why in check["reason"] and "SCN-COV-CL-301" in check["reason"] and fake_engine["jobs"] == []


@pytest.fixture
def fake_engine(monkeypatch):
    """Replaces the MATLAB adapter: copies the recorded run of SCN-COV-CL-301 (its DUT is connected from the first tick
    and trips over-voltage at tick 49) into the run folder. For a job whose pack starts with its FETs off it writes
    what a DUT that connects at tick ``state["connects_at"]`` logs: both enables 0 before that tick, and
    ``pack_initial_fets`` in the result as run_job.m does."""
    import bms_core.adapters as adapters

    state = {"jobs": [], "connects_at": 30}

    def fake_batch(job_file, out_dir, **kw):
        job = _json(Path(job_file))
        state["jobs"].append(job)
        out = Path(out_dir)
        for name in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(RECORDED / name, out / name)
        result = _json(out / "result.json")
        if job["pack"].get("initial_fets") == "off":
            _enables_off_before(out / "signals.csv", state["connects_at"])
            result["pack_initial_fets"] = "off"
        return result

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    return state


def _enables_off_before(signals: Path, tick: int) -> None:
    lines = signals.read_text(encoding="utf-8").splitlines()
    header = lines[0].split(",")
    ce, de = header.index("charge_enable"), header.index("discharge_enable")
    rows = [line.split(",") for line in lines[1:]]
    for row in rows[:tick]:
        row[ce], row[de] = "0", "0"
    signals.write_text("\r\n".join([lines[0]] + [",".join(r) for r in rows]) + "\r\n", encoding="utf-8", newline="")


def _checks(rec: dict) -> list[tuple]:
    return [(c["check_id"], c["req_id"], c["verdict"], c["reason_code"]) for c in rec["results"]["checks"]]


def test_a_closed_loop_run_of_a_pack_that_starts_off_is_judged_with_its_start_condition(rs, tmp_path, fake_engine):
    plain = run_tier_b(_cl_spec(), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-PLAIN", coverage=False)
    assert "pack_initial_fets" not in plain["engine"] and "initial_fets" not in _json(tmp_path / "RUN-PLAIN" / "job.json")["pack"]
    assert list(plain["results"]["applicability"]["conditions"]) == OLD_CONDITION_KEYS
    assert "CHK-STARTUP-CONNECT" not in [c[0] for c in _checks(plain)]

    off = run_tier_b(_cl_spec(initial_fets="off", startup_s=5.0), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-OFF",
                     coverage=False)
    job = _json(tmp_path / "RUN-OFF" / "job.json")
    assert (job["pack"]["initial_fets"], job["pack"]["startup_s"]) == ("off", 5.0) and off["scenario"]["pack"] == job["pack"]
    assert _errors("job/1/job.schema.json", job) == [] and _errors("result_json/1/result.schema.json", off["engine"]) == []
    assert off["engine"]["pack_initial_fets"] == "off"
    conditions = off["results"]["applicability"]["conditions"]
    assert (conditions["initial_fets"], conditions["startup_s"]) == ("off", 5.0) and "lead_in_s" not in conditions
    # every check of the run of the connected pack, with the same verdict, and the connection after the trace
    others = [c for c in _checks(off) if c[0] != "CHK-STARTUP-CONNECT"]
    assert others == _checks(plain)
    ids = [c[0] for c in _checks(off)]
    assert ids[ids.index("CHK-TRACE-REFMODEL") + 1] == "CHK-STARTUP-CONNECT"
    connect = next(c for c in off["results"]["checks"] if c["check_id"] == "CHK-STARTUP-CONNECT")
    assert (connect["verdict"], connect["reason_code"], connect["req_id"]) == ("PASS", "OK", "REQ-COV-TRIP-01")
    assert connect["measured"]["charge_enable"] == {"state": "connected", "first_on_tick": 30, "first_on_s": 3.0, "held_off_by": []}
    assert off["results"]["verdict"] == plain["results"]["verdict"]

    # the same logs judged as a pack that is connected from the first tick: the 30 ticks are held against the DUT
    as_before, checks, _ = judge_tier_b_full(_cl_spec(), rs, tmp_path / "RUN-OFF",
                                             conditions=tier_b_conditions(plain["scenario"]["pack"], job["stimulus"]))
    trace = next(c for c in checks if c.check_id == "CHK-TRACE-REFMODEL")
    assert as_before == "FAIL" and trace.reason == "60 mismatching samples on 121 defined ticks"
    # judged again from the folder alone, the start condition comes from job.json
    again, checks, _ = judge_tier_b_full(_cl_spec(initial_fets="off", startup_s=5.0), rs, tmp_path / "RUN-OFF")
    assert again == off["results"]["verdict"] and [c.to_dict() for c in checks] == off["results"]["checks"]


def test_a_closed_loop_pack_that_connects_after_its_deadline_fails(rs, tmp_path, fake_engine):
    fake_engine["connects_at"] = 30
    late = run_tier_b(_cl_spec(initial_fets="off", startup_s=2.0), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN",
                      coverage=False)
    by_id = {c["check_id"]: c for c in late["results"]["checks"]}
    assert late["results"]["verdict"] == "FAIL"
    assert (by_id["CHK-STARTUP-CONNECT"]["verdict"], by_id["CHK-STARTUP-CONNECT"]["reason_code"]) == ("FAIL", "STARTUP_LATE")
    assert by_id["CHK-TRACE-REFMODEL"]["measured"]["charge_enable"] == 10 and by_id["CHK-TRACE-REFMODEL"]["verdict"] == "FAIL"
    assert by_id["CHK-TRIP-LATENCY"]["verdict"] == "PASS"            # the trip itself is judged as it was


def test_the_result_contract_knows_the_start_state_of_a_run():
    result = _json(RECORDED / "result.json")
    assert _errors("result_json/1/result.schema.json", result) == []
    assert _errors("result_json/1/result.schema.json", {**result, "pack_initial_fets": "off"}) == []
    assert _errors("result_json/1/result.schema.json", {**result, "pack_initial_fets": "on"})        # written for "off" only


def test_matlab_reads_the_key_the_job_writes_and_tells_the_result():
    text = (ROOT / "engine" / "+bms_engine" / "run_job.m").read_text(encoding="utf-8")
    assert 'isfield(job.pack, "initial_fets")' in text and 'result.pack_initial_fets = "off";' in text
    assert text.count('"InitialCondition", "int32(0)"') == 2 and '"/CE delay"' in text and '"/DE delay"' in text
    assert "startup_s" not in text.split("try", 1)[1]        # the deadline is the judge's: the engine code does not read it
    harness = (ROOT / "engine" / "+bms_engine" / "build_harness.m").read_text(encoding="utf-8")
    for block in ("/CE delay", "/DE delay"):                  # the blocks whose initial value the job sets, as built: 1
        assert f'model + "{block}", "InitialCondition", "int32(1)"' in harness


def test_the_scenario_contract_takes_a_pack_with_the_start_condition():
    spec = _cl_spec(initial_fets="off", startup_s=5.0)
    assert _errors("scenario/1/scenario.schema.json", spec.to_dict()) == []
    text = yaml.safe_dump(spec.to_dict(), sort_keys=False)
    assert ScenarioSpec.from_dict(yaml.safe_load(text)).sha256() == spec.sha256() != ScenarioSpec.load(CL_SCENARIO).sha256()
