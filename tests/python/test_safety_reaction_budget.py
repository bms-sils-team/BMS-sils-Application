"""CHK-REACTION-BUDGET (bms_core/oracle/safety_checks.py): design 4.5 T2 in its Tier A and Tier B forms, judged in
integer ticks (design 9.5 test 7). Synthetic tick logs and plant logs; the requirement rows are restated here, and
the tier-2 rows of the decision record (docs/safety/requirements_draft.yaml, Document 2) are run as well.

Budget arithmetic used throughout: qualification N = 3, actuator delay d = 1, budget B = 4 ticks. A protection that
trips on the N-th qualifying sample has k_trip = k_first + 2, so n = (k_trip - k_first) + 1 + d = 4 (Tier A); in the
closed loop the current is cut one tick later, k_cut = k_trip + 1, so n = (k_cut - k_first) + 1 = 4 (Tier B).
"""

from __future__ import annotations

import ast
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, SignalLog
from bms_core.oracle.safety_checks import CHECK_ID, FORMULA, evaluate_reaction_budget, plant_sample_ticks

ROOT = Path(__file__).resolve().parents[2]
TS = 0.1
CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
ACT = {"id": "REQ-ACT-DELAY-01", "channel": "ACT", "kind": "actuator", "delay_ticks": 1, "residual_current_a": 0.1,
       "status": "assumed"}
NOMINAL = {"max_group_voltage_v": 3.70, "min_group_voltage_v": 3.60, "pack_current_a": 0.0, "temperature_c": 25.0}
FETS = {"COV": ("charge_enable",), "OCC": ("charge_enable",), "CUV": ("discharge_enable",),
        "OCD": ("discharge_enable",), "OT": ("charge_enable", "discharge_enable"),
        "UT": ("charge_enable", "discharge_enable")}


def _row(ch="COV", signal="max_group_voltage_v", op=">=", thr=4.23, *, n=3, budget=4, tol_b=0.002, status="approved"):
    return {
        "id": f"REQ-{ch}S-TRIP-01", "channel": ch, "kind": "trip", "status": status,
        "condition": {"signal": signal, "operator": op, "threshold": {"value": thr, "unit": "V"}},
        "qualification": {"time_s": round(n * TS, 3), "ticks": n, "basis": "assumed"},
        "reaction_budget": {"ticks": budget, "basis": "assumed"},
        "tolerance": {"latency_ticks": 0, "threshold_abs_tierA": 0.0, "threshold_abs_tierB": tol_b},
    }


def _log(n_ticks=40, *, signal="max_group_voltage_v", values=None, channel="COV", trip_from=None, trip_to=None,
         perm_from="trip", perm_to="trip", status_from=None, t=None):
    """A tick log: ``values`` for ``signal`` (others nominal), ``channel`` tripped on [trip_from, trip_to), its
    permissions 0 on [perm_from, perm_to) (default: the trip ticks), status -1 from ``status_from``."""
    sig = {k: np.full(n_ticks, v, dtype=float) for k, v in NOMINAL.items()}
    if values is not None:
        sig[signal] = np.asarray(values, dtype=float)
    tripped = {ch: np.zeros(n_ticks, dtype=int) for ch in CHANNELS}
    ce = np.ones(n_ticks, dtype=int)
    de = np.ones(n_ticks, dtype=int)
    if trip_from is not None:
        tripped[channel][trip_from:trip_to] = 1
        p0 = trip_from if perm_from == "trip" else perm_from
        p1 = trip_to if perm_to == "trip" else perm_to
        if p0 is not None:
            for name in FETS[channel]:
                (ce if name == "charge_enable" else de)[p0:p1] = 0
    status = np.zeros(n_ticks, dtype=int)
    if status_from is not None:
        status[status_from:] = -1
    return SignalLog(t=np.arange(n_ticks) * TS if t is None else np.asarray(t, dtype=float), ts_s=TS, signals=sig,
                     tripped=tripped, charge_enable=ce, discharge_enable=de, status=status,
                     fault_mask=np.zeros(n_ticks, dtype=np.int64))


def _step(n_ticks=40, at=10, low=4.10, high=4.25):
    v = np.full(n_ticks, low)
    v[at:] = high
    return v


def _plant(cut_t, *, t_end=4.0, dt=0.01, current=5.0, after=0.0, spike=None):
    """Plant log on a 10 ms grid: ``current`` until ``cut_t`` (inclusive), ``after`` from then on."""
    t = np.round(np.arange(0.0, t_end + dt / 2, dt), 6)
    i = np.where(t <= cut_t + 1e-12, current, after)
    if spike is not None:
        i = np.where(np.abs(t - spike) < dt / 2, current, i)
    return {"t": t, "i_pack_a": i}


def _one(checks):
    assert len(checks) == 1 and checks[0].check_id == CHECK_ID
    return checks[0]


# ----------------------------------------------------------------------------------------------- scope
def test_rows_without_reaction_budget_get_no_result():
    from bms_core.requirements import load_requirement_set, oracle_view

    rs = load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml")
    log = _log(values=_step(), trip_from=12)
    for lr in rs.requirements:
        r = oracle_view(lr)
        assert "reaction_budget" not in r
        assert evaluate_reaction_budget(r, ACT, log, tier="A") == []
        assert evaluate_reaction_budget(r, ACT, log, tier="B", plant=_plant(1.3)) == []
    row = _row()
    del row["reaction_budget"]
    assert evaluate_reaction_budget(row, ACT, log) == []


# ----------------------------------------------------------------------------------------------- Tier A
def test_tier_a_pass_at_exactly_the_budget():
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=12), tier="A"))
    assert c.verdict == PASS and c.reason_code == "OK"
    assert c.expected == {"budget_ticks": 4, "formula": FORMULA["A"]} == {"budget_ticks": 4,
                                                                          "formula": "(k_trip - k_first) + 1 + d"}
    assert c.measured == {"k_first": 10, "k_trip": 12, "d": 1, "n_ticks": 4}
    assert isinstance(c.measured["n_ticks"], int) and c.basis == "approved" and c.req_id == "REQ-COVS-TRIP-01"


def test_tier_a_fail_one_tick_late():
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=13), tier="A"))
    assert c.verdict == FAIL and c.reason_code == "REACTION_BUDGET_EXCEEDED"
    assert c.measured["n_ticks"] == 5 and c.measured["k_trip"] == 13


def test_tier_a_counts_until_the_permission_is_zero():
    # the channel flag rises on time, but the charge permission follows one tick later
    log = _log(values=_step(at=10), trip_from=12, perm_from=13)
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="A"))
    assert c.verdict == FAIL and c.measured["k_trip"] == 13 and c.measured["n_ticks"] == 5
    # a permission already 0 does not count before the channel itself trips
    log = _log(values=_step(at=10), trip_from=13, perm_from=5)
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="A"))
    assert c.verdict == FAIL and c.measured["k_trip"] == 13


def test_missing_trip_after_a_qualifying_run_fails():
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10)), tier="A"))
    assert c.verdict == FAIL and c.reason_code == "REACTION_BUDGET_EXCEEDED"
    assert c.measured["k_trip"] is None and c.measured["n_ticks"] is None


def test_actuator_delay_comes_from_the_actuator_row():
    log = _log(values=_step(at=10), trip_from=12)
    c = _one(evaluate_reaction_budget(_row(), {**ACT, "delay_ticks": 2}, log, tier="A"))
    assert c.verdict == FAIL and c.measured["d"] == 2 and c.measured["n_ticks"] == 5
    c = _one(evaluate_reaction_budget(_row(budget=5), {**ACT, "delay_ticks": 2}, log, tier="A"))
    assert c.verdict == PASS and c.expected["budget_ticks"] == 5


def test_trip_held_from_before_the_onset_meets_the_budget():
    """The budget judges lateness only; an early trip is CHK-TRIP-LATENCY's EARLY_TRIP."""
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=8), tier="A"))
    assert c.verdict == PASS and c.measured["k_trip"] == 10 and c.measured["n_ticks"] == 2


def test_first_qualifying_run_counts_interrupted_runs_do_not():
    v = np.full(40, 4.10)
    v[5:7] = 4.25            # 2 samples: no qualifying run
    v[15:] = 4.25
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=17), tier="A"))
    assert c.verdict == PASS and c.measured["k_first"] == 15
    v2 = v.copy()
    v2[25:28] = 4.0          # a later dip does not move k_first
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v2, trip_from=17, trip_to=26), tier="A"))
    assert c.verdict == PASS and c.measured["k_first"] == 15


def test_integer_ticks_on_long_logs():
    n = 3000
    v = np.full(n, 4.10)
    v[2468:] = 4.23          # exactly on the threshold: inclusive
    log = _log(n, values=v, trip_from=2470)
    assert log.check_grid() is None
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="A"))
    assert c.verdict == PASS and c.measured == {"k_first": 2468, "k_trip": 2470, "d": 1, "n_ticks": 4}


# ----------------------------------------------------------------------------------------------- INCONCLUSIVE paths
def test_condition_never_met():
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=np.full(40, 4.229)), tier="A"))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "CONDITION_NEVER_MET"
    # a trip without a qualifying run is CHK-FALSE-TRIP's FAIL; the budget is not defined
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=np.full(40, 4.10), trip_from=20), tier="A"))
    assert c.reason_code == "CONDITION_NEVER_MET" and "CHK-FALSE-TRIP" in c.reason


def test_failsafe_before_condition():
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), status_from=5), tier="A"))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "FAILSAFE_BEFORE_CONDITION"
    # the qualifying run must complete before the fail-safe (as in CHK-TRIP-LATENCY)
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), status_from=11), tier="A"))
    assert c.reason_code == "FAILSAFE_BEFORE_CONDITION"
    # a run that completes before the fail-safe is judged; ticks from the fail-safe on are not searched
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=12, status_from=13), tier="A"))
    assert c.verdict == PASS
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=13, status_from=13), tier="A"))
    assert c.verdict == FAIL and c.measured["k_trip"] is None


def test_no_actuator_model():
    log = _log(values=_step(at=10), trip_from=12)
    for act in (None, {**ACT, "delay_ticks": None}, {k: v for k, v in ACT.items() if k != "delay_ticks"},
                {**ACT, "delay_ticks": 1.5}, {**ACT, "delay_ticks": float("nan")}, {**ACT, "delay_ticks": float("inf")},
                {**ACT, "delay_ticks": True}, {**ACT, "delay_ticks": "1"}, {**ACT, "delay_ticks": -1},
                {**ACT, "delay_ticks": -1.0}):
        c = _one(evaluate_reaction_budget(_row(), act, log, tier="A"))
        assert c.verdict == INCONCLUSIVE and c.reason_code == "NO_ACTUATOR_MODEL", act
    c = _one(evaluate_reaction_budget(_row(), None, log, tier="B", plant=_plant(1.3)))
    assert c.reason_code == "NO_ACTUATOR_MODEL"
    # the condition is decided first, so a designed no-trip scenario keeps its designed outcome
    c = _one(evaluate_reaction_budget(_row(), None, _log(values=np.full(40, 4.0)), tier="A"))
    assert c.reason_code == "CONDITION_NEVER_MET"


def test_missing_signal():
    log = _log(values=_step(at=10), trip_from=12)
    del log.signals["max_group_voltage_v"]
    assert _one(evaluate_reaction_budget(_row(), ACT, log)).reason_code == "MISSING_SIGNAL"
    log = _log(values=_step(at=10), trip_from=12)
    del log.tripped["COV"]
    assert _one(evaluate_reaction_budget(_row(), ACT, log)).reason_code == "MISSING_SIGNAL"
    log = _log(values=_step(at=10), trip_from=12)
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=None))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "MISSING_SIGNAL" and c.reason == "plant.csv"
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant={"t": np.arange(10) * 0.1}))
    assert c.reason_code == "MISSING_SIGNAL"


def test_onset_ambiguous_inside_the_tolerance_band():
    # Tier B band 0.002 V: samples between 4.228 and 4.232 V may or may not qualify
    v = np.full(40, 4.10)
    v[10:] = 4.2305          # only inside the band
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=12), tier="B", plant=_plant(1.3)))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "ONSET_AMBIGUOUS"
    # possible from tick 10, certain from tick 12
    v = np.full(40, 4.10)
    v[10:12] = 4.2305
    v[12:] = 4.25
    plant = _plant(1.5)      # cut after t = 1.5 s: k_cut = 15
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=14), tier="B", plant=plant))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "ONSET_AMBIGUOUS"
    assert c.measured["n_ticks"] == 6 and c.measured["n_ticks_min"] == 4 and c.measured["k_first_latest"] == 12
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=12), tier="B", plant=_plant(1.3)))
    assert c.verdict == PASS and c.measured["n_ticks"] == 4                    # holds for the earliest onset
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=17), tier="B", plant=_plant(1.8)))
    assert c.verdict == FAIL and c.measured["n_ticks_min"] == 7                # exceeded even for the latest
    # Tier A has no band (threshold_abs_tierA 0): 4.2305 >= 4.23 qualifies from tick 10
    c = _one(evaluate_reaction_budget(_row(), ACT, _log(values=v, trip_from=12), tier="A"))
    assert c.verdict == PASS and c.measured == {"k_first": 10, "k_trip": 12, "d": 1, "n_ticks": 4}


def test_tick_grid_and_malformed_budget():
    log = _log(values=_step(at=10), trip_from=12, t=np.arange(40) * 0.1 + np.r_[0.0, 0.05, np.zeros(38)])
    assert _one(evaluate_reaction_budget(_row(), ACT, log)).reason_code == "TICK_GRID"
    log = _log(values=_step(at=10), trip_from=12)
    for rb in ({"ticks": 0}, {"ticks": 0.0}, {"ticks": "4"}, {"ticks": 4.5}, {"ticks": float("nan")},
               {"ticks": float("inf")}, {"ticks": True}, {"ticks": np.bool_(True)}, {}, None):
        row = _row()
        row["reaction_budget"] = rb
        c = _one(evaluate_reaction_budget(row, ACT, log))
        assert c.verdict == INCONCLUSIVE and c.reason_code == "REQ_UNDEFINED", rb
    row = {**_row(), "kind": "fail_safe"}
    assert _one(evaluate_reaction_budget(row, ACT, log)).reason_code == "REQ_UNDEFINED"
    with pytest.raises(ValueError):
        evaluate_reaction_budget(_row(), ACT, log, tier="C")


@pytest.mark.parametrize("budget, delay", [(4.0, 1), (4, 1.0), (4.0, 1.0), (np.int64(4), np.float64(1.0))])
def test_integral_floats_count_as_their_integers(budget, delay):
    """Schema 1.1 ('integer') accepts reaction_budget.ticks 4.0 and delay_ticks 1.0, and CHK-PHYS-CUTOFF reads
    delay_ticks with int(): the check judges them exactly as 4 and 1 (review of 2026-11-10), in both tiers."""
    act = {**ACT, "delay_ticks": delay}
    for trip_from, tier, plant, verdict in ((12, "A", None, PASS), (13, "A", None, FAIL),
                                            (12, "B", _plant(1.3), PASS), (12, "B", _plant(1.4), FAIL)):
        ref = _one(evaluate_reaction_budget(_row(), ACT, _log(values=_step(at=10), trip_from=trip_from), tier=tier,
                                            plant=plant))
        c = _one(evaluate_reaction_budget(_row(budget=budget), act, _log(values=_step(at=10), trip_from=trip_from),
                                          tier=tier, plant=plant))
        assert c.verdict == ref.verdict == verdict and c.measured == ref.measured, (trip_from, tier)
        assert c.reason == ref.reason and c.reason_code == ref.reason_code
        assert c.expected == ref.expected and type(c.expected["budget_ticks"]) is int
        assert all(type(v) is int for v in c.measured.values() if v is not None), c.measured


def test_schema_and_check_agree_on_integral_tick_counts():
    """What the requirement-set schema accepts as a tick count the check judges as that integer; a fraction or a bool
    is refused by both."""
    from bms_core.requirements import _schema_validate

    doc = yaml.safe_load((ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml").read_text(encoding="utf-8"))
    rid = next(r["id"] for r in doc["requirements"] if "reaction_budget" in r)
    aid = next(r["id"] for r in doc["requirements"] if r["kind"] == "actuator")
    log = _log(values=_step(at=10), trip_from=12)
    for ticks, delay, ok in ((4, 1, True), (4.0, 1.0, True), (4.5, 1, False), (4, 1.5, False), (True, 1, False),
                             (4, False, False)):
        d = copy.deepcopy(doc)
        r = next(x for x in d["requirements"] if x["id"] == rid)
        a = next(x for x in d["requirements"] if x["id"] == aid)
        r["reaction_budget"]["ticks"], a["delay_ticks"] = ticks, delay
        assert (_schema_validate(d) == []) is ok, (ticks, delay)
        c = _one(evaluate_reaction_budget(_row(budget=ticks), {**ACT, "delay_ticks": delay}, log, tier="A"))
        assert (c.verdict == PASS) is ok, (ticks, delay, c.reason_code)


# ----------------------------------------------------------------------------------------------- Tier B
def test_tier_b_pass_with_the_cut_one_tick_after_the_trip():
    log = _log(values=_step(at=10), trip_from=12)
    # the permission at tick 12 is applied at tick 13: current flows up to t = 1.3 s and is cut after it
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3)))
    assert c.verdict == PASS and c.reason_code == "OK"
    assert c.expected == {"budget_ticks": 4, "formula": "(k_cut - k_first) + 1"}
    assert c.measured == {"k_first": 10, "k_trip": 12, "k_cut": 13, "n_ticks": 4}
    assert c.tolerance["residual_current_a"] == 0.1


def test_tier_b_fail_with_the_cut_two_ticks_after_the_trip():
    log = _log(values=_step(at=10), trip_from=12)
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.4)))
    assert c.verdict == FAIL and c.reason_code == "REACTION_BUDGET_EXCEEDED"
    assert c.measured["k_cut"] == 14 and c.measured["n_ticks"] == 5


def test_tier_b_tick_mapping_follows_the_physical_cutoff_window():
    # a sample exactly on a tick instant belongs to the previous tick's window (t >= k*ts + 1e-9)
    assert plant_sample_ticks(np.array([0.0, 1e-9, 0.1, 0.1 + 2e-9, 0.25, 1.3, 1.3000001]), TS).tolist() == \
        [-1, 0, 0, 1, 2, 12, 13]
    # a current residual at or below 0.1 A counts as cut; above it does not
    log = _log(values=_step(at=10), trip_from=12)
    assert _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3, after=0.1))).verdict == PASS
    assert _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3, after=0.11))).verdict == FAIL
    # current of the other direction is not the inhibited path
    assert _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3, after=-3.0))).verdict == PASS


def test_tier_b_current_must_stay_cut_until_recovery():
    log = _log(values=_step(at=10), trip_from=12, trip_to=30)
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3, spike=2.0)))
    assert c.verdict == FAIL and c.measured["k_cut"] == 20                     # the spike at 2.0 s is tick 19's window
    # current flowing again after the recovery tick is outside the window
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(1.3, spike=3.5)))
    assert c.verdict == PASS and c.measured["k_cut"] == 13


def test_tier_b_window_empty_and_unobserved_cut():
    log = _log(values=_step(at=10), trip_from=12)
    # the plant log ends before the trip
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(9.0, t_end=1.1)))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "WINDOW_EMPTY"
    # the plant log ends inside tick 12's window with current flowing: the cut may still come on time
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(9.0, t_end=1.25)))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "WINDOW_EMPTY"
    # current still flowing at the last sample, past the budget deadline: certainly too late
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=_plant(9.0, t_end=3.0)))
    assert c.verdict == FAIL and c.reason_code == "REACTION_BUDGET_EXCEEDED" and c.measured["k_cut"] is None


def test_tier_b_a_non_finite_plant_current_never_counts_as_cut():
    """A plant current that is NaN cannot be seen at the residual level: it counts as not cut (fail safe), as
    CHK-PHYS-CUTOFF does, which FAILs on the same data. Before this rule a NaN made 'cur > residual' False, so a
    current that was never cut PASSed with k_cut = k_trip (review of 2026-11-10)."""
    from bms_core.oracle.physical import evaluate_physical_cutoff

    log = _log(values=_step(at=10), trip_from=12)
    never_cut = _plant(99.0, t_end=3.0)
    nan_tail = dict(never_cut, i_pack_a=np.where(never_cut["t"] >= 1.2, np.nan, never_cut["i_pack_a"]))
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=nan_tail))
    assert c.verdict == FAIL and c.reason_code == "REACTION_BUDGET_EXCEEDED" and c.measured["k_cut"] is None
    assert c.measured["nonfinite_current_samples"] > 0 and "not finite and count as not cut" in c.reason
    phys = evaluate_physical_cutoff(_row(), ACT, log, nan_tail)[0]
    assert phys.verdict == FAIL                                                 # the two checks agree
    # a NaN sample before an otherwise timely cut moves the cut after it
    cut = _plant(1.3)
    one_nan = dict(cut, i_pack_a=np.where(np.abs(cut["t"] - 1.45) < 0.005, np.nan, cut["i_pack_a"]))
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=one_nan))
    assert c.verdict == FAIL and c.measured["k_cut"] == 15 and c.measured["nonfinite_current_samples"] == 1
    # a NaN outside the window (before the trip) changes nothing
    early_nan = dict(cut, i_pack_a=np.where(np.abs(cut["t"] - 0.5) < 0.005, np.nan, cut["i_pack_a"]))
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=early_nan))
    assert c.verdict == PASS and c.measured == {"k_first": 10, "k_trip": 12, "k_cut": 13, "n_ticks": 4}
    # +inf is above any residual
    inf_tail = dict(cut, i_pack_a=np.where(cut["t"] >= 2.0, np.inf, cut["i_pack_a"]))
    assert _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant=inf_tail)).verdict == FAIL


def test_tier_b_a_non_finite_plant_time_is_a_missing_signal():
    log = _log(values=_step(at=10), trip_from=12)
    cut = _plant(1.3)
    for bad in (np.nan, np.inf):
        t = cut["t"].copy()
        t[150] = bad
        c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant={"t": t, "i_pack_a": cut["i_pack_a"]}))
        assert c.verdict == INCONCLUSIVE and c.reason_code == "MISSING_SIGNAL", bad
        assert "1 of" in c.reason and "not finite" in c.reason
    c = _one(evaluate_reaction_budget(_row(), ACT, log, tier="B", plant={"t": cut["t"], "i_pack_a": cut["i_pack_a"][:-1]}))
    assert c.verdict == INCONCLUSIVE and c.reason_code == "MISSING_SIGNAL" and "differ in length" in c.reason


def test_tier_b_other_channels_and_directions():
    # CUV: discharge path, negative current
    row = _row("CUV", "min_group_voltage_v", "<=", 2.44)
    v = np.full(40, 3.0)
    v[10:] = 2.40
    log = _log(signal="min_group_voltage_v", values=v, channel="CUV", trip_from=12)
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="B", plant=_plant(1.3, current=-20.0))).verdict == PASS
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="B", plant=_plant(1.4, current=-20.0))).verdict == FAIL
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="A")).verdict == PASS
    # OT: both permissions must be 0 at k_trip, both directions must be cut
    row = _row("OT", "temperature_c", ">=", 57.0)
    temp = np.full(40, 25.0)
    temp[10:] = 58.0
    log = _log(signal="temperature_c", values=temp, channel="OT", trip_from=12)
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="A")).verdict == PASS
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="B", plant=_plant(1.3, current=-8.0))).verdict == PASS
    log.discharge_enable[12] = 1                                               # one permission late
    assert _one(evaluate_reaction_budget(row, ACT, log, tier="A")).verdict == FAIL


# ----------------------------------------------------------------------------------------------- the tier-2 rows
def _safety_rows() -> tuple[list[dict], dict]:
    docs = list(yaml.safe_load_all((ROOT / "docs" / "safety" / "requirements_draft.yaml").read_text(encoding="utf-8")))
    reqs = docs[1]["requirements"]
    rows = [r for r in reqs if "reaction_budget" in r]
    act = next(r for r in reqs if r["kind"] == "actuator")
    return rows, act


def test_the_tier2_rows_of_the_decision_record():
    rows, act = _safety_rows()
    assert len(rows) == 8 and {r["channel"] for r in rows} == {"COV", "CUV", "OCC", "OCD", "OT"}
    assert act["delay_ticks"] == 1
    for r in rows:
        n_q = r["qualification"]["ticks"]
        assert (n_q, r["reaction_budget"]["ticks"]) == (3, 4), r["id"]
        cond = r["condition"]
        thr = float(cond["threshold"]["value"])
        far = thr + (1.0 if cond["operator"] == ">=" else -1.0) * max(0.05 * abs(thr), 0.1)
        idle = thr - (1.0 if cond["operator"] == ">=" else -1.0) * max(0.05 * abs(thr), 0.1)
        v = np.full(40, idle)
        v[10:] = far
        on_time = _log(signal=cond["signal"], values=v, channel=r["channel"], trip_from=10 + n_q - 1)
        late = _log(signal=cond["signal"], values=v, channel=r["channel"], trip_from=10 + n_q)
        a = _one(evaluate_reaction_budget(r, act, on_time, tier="A"))
        assert a.verdict == PASS and a.measured["n_ticks"] == 4 and a.basis == r["status"], r["id"]
        assert _one(evaluate_reaction_budget(r, act, late, tier="A")).verdict == FAIL, r["id"]
        sign = {"COV": 1.0, "OCC": 1.0, "CUV": -1.0, "OCD": -1.0, "OT": 1.0}[r["channel"]]
        cut_t = (10 + n_q - 1 + act["delay_ticks"]) * TS
        b = _one(evaluate_reaction_budget(r, act, on_time, tier="B", plant=_plant(cut_t, current=sign * 5.0)))
        assert b.verdict == PASS and b.measured["n_ticks"] == 4, r["id"]


# ----------------------------------------------------------------------------------------------- purity
def test_inputs_are_not_modified():
    row = _row()
    log = _log(values=_step(at=10), trip_from=12, status_from=30)
    plant = _plant(1.3)
    before = (copy.deepcopy(row), {k: v.copy() for k, v in log.tripped.items()}, log.status.copy(),
              log.charge_enable.copy(), plant["i_pack_a"].copy())
    first = evaluate_reaction_budget(row, ACT, log, tier="B", plant=plant)
    again = evaluate_reaction_budget(row, ACT, log, tier="B", plant=plant)
    assert [c.to_dict() for c in first] == [c.to_dict() for c in again]
    assert row == before[0] and all(np.array_equal(log.tripped[k], v) for k, v in before[1].items())
    assert np.array_equal(log.status, before[2]) and np.array_equal(log.charge_enable, before[3])
    assert np.array_equal(plant["i_pack_a"], before[4])
    json.dumps(first[0].to_dict())                                             # serialisable as written to records


def test_check_module_stays_inside_the_oracle_rules():
    """Imports: standard library, numpy and the oracle's own modules only; no concept, settings, vocabulary, report,
    DUT or harness module, directly or indirectly; no path of the safety concept or of a DUT configuration."""
    src = ROOT / "bms_core" / "oracle" / "safety_checks.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(("." * node.level) + (node.module or ""))
    assert imported <= {"__future__", "typing", "numpy", ".checks", ".physical"}, imported
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for bad in ("requirements/safety", "SC-M50T", "dut_params.json"):
                assert bad not in node.value, node.value
            assert not node.value.startswith("dut/")
    code = ("import sys, json\nimport bms_core.oracle.safety_checks\n"
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith(('bms_core', 'yaml', 'streamlit')))))\n")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True, env=env, cwd=str(ROOT),
                         timeout=120)
    assert out.returncode == 0, out.stderr
    mods = json.loads(out.stdout.strip().splitlines()[-1])
    banned = ("bms_core.safety", "bms_core.safety_rollup", "bms_core.settings", "bms_core.recommend",
              "bms_core.report", "bms_core.safety_vocab", "bms_core.dut", "bms_core.harness_a", "bms_core.requirements",
              "streamlit", "yaml")
    assert not [m for m in mods if m.startswith(banned)], mods
