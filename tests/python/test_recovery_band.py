"""A recovery whose condition holds only inside the threshold tolerance band is not judged (decided on 2026-11-28).

The tolerance band of a requirement (in Tier B 2 mV, 50 mA and 0.5 degC for the shipped set) says how well the value
the DUT saw is known. A sample inside the band decides nothing: from the start a trip whose condition qualifies only
inside the band has been INCONCLUSIVE with ONSET_AMBIGUOUS. The recovery was judged the other way: when the recovery
condition held only inside the band and the DUT recovered, CHK-RECOVERY-LATENCY was a FAIL with EARLY_RECOVERY. A
closed-loop run of 2026-11-22 showed it: after an over-temperature trip the pack cooled to 49.91 degC and stayed
there, the firmware recovered on the 50th tick at or below its 50.0 degC, exactly as the requirement asks, the
reference trace matched in every tick, and the run was a FAIL. Expectations:

* such a recovery is INCONCLUSIVE with RECOVERY_AMBIGUOUS, at the first tick the band allows and at any later tick
  (inside the band there is no tick by which the DUT must have recovered);
* one tick sooner than the band allows it is still an EARLY_RECOVERY, and so is a recovery without one sample that
  could qualify;
* the latency tolerance of the requirement moves the first allowed tick as it moves every other window;
* a DUT that stays tripped inside the band is judged as before (CHK-RECOVERY-COND, CONDITION_NEVER_MET), and a
  recovery condition that qualifies for certain is judged against its window as before, also when the samples
  passed through the band on their way;
* the designed outcome of a scenario does not turn the new result into a PASS;
* Tier A has no band in the shipped requirement sets (its threshold tolerance is 0), so nothing of it changes; the
  measurement resolution a DUT declares keeps its own reason code, BELOW_RESOLUTION.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from bms_core.evidence.suite import reconcile
from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, aggregate, evaluate_trip_requirement
from bms_core.oracle.checks import CHANNELS, SignalLog
from bms_core.requirements import load_requirement_set, oracle_view

ROOT = Path(__file__).resolve().parents[2]
REQSETS = sorted((ROOT / "requirements").glob("REQSET-*.yaml"))
TRIP_AT, HOT, AFTER = 10, 100, 110          # the hot part starts at tick 10 and lasts 100 ticks; then the last part


@pytest.fixture(scope="module")
def ot():
    """REQ-OT-TRIP-01 of the shipped set: trip at 55 degC after 50 ticks, recovery at 50 degC after 50 ticks, 0.5 degC
    of Tier B tolerance, no latency tolerance."""
    req = oracle_view(load_requirement_set(ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml").by_id("REQ-OT-TRIP-01"))
    assert (req["condition"]["threshold"]["value"], req["recovery"]["condition"]["threshold"]["value"]) == (55.0, 50.0)
    assert (req["qualification"]["ticks"], req["recovery"]["ticks"]) == (50, 50)
    assert req["tolerance"] == {"latency_ticks": 0, "threshold_abs_tierA": 0.0, "threshold_abs_tierB": 0.5}
    return req


def _log(req: dict, after, recover_at=None) -> SignalLog:
    """10 ticks at 40 degC, 100 at 57 degC (above the band of the trip: the trip on its 50th tick), then the last part:
    ``after`` degC (one number for 200 ticks, or one value per tick). The logged DUT trips as the requirement asks and
    recovers on the ``recover_at``-th tick of the last part (None: it stays tripped)."""
    last = np.full(200, float(after)) if np.isscalar(after) else np.asarray(after, dtype=float)
    temp = np.concatenate([np.full(TRIP_AT, 40.0), np.full(HOT, 57.0), last])
    n = len(temp)
    tripped = {ch: np.zeros(n, dtype=int) for ch in CHANNELS}
    k_trip = TRIP_AT + req["qualification"]["ticks"] - 1
    tripped["OT"][k_trip:(n if recover_at is None else AFTER + recover_at - 1)] = 1
    enable = 1 - tripped["OT"]
    bit = int(req["expected_outputs"]["while_tripped"]["fault_mask_bit"])
    return SignalLog(t=np.arange(n) * 0.1, ts_s=0.1,
                     signals={"max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.69),
                              "pack_current_a": np.zeros(n), "temperature_c": temp},
                     tripped=tripped, charge_enable=enable, discharge_enable=enable.copy(),
                     status=np.zeros(n, dtype=int), fault_mask=(tripped["OT"].astype(np.int64) << bit))


def _recovery(checks) -> tuple:
    found = [c for c in checks if c.check_id.startswith("CHK-RECOVERY")]
    assert len(found) == 1, [c.check_id for c in checks]
    return found[0].check_id, found[0].verdict, found[0].reason_code


def test_a_recovery_inside_the_band_is_not_judged(ot):
    # 49.9 degC: at or below the 50.0 of the requirement, not below the 49.5 the band asks for a certain recovery
    checks = evaluate_trip_requirement(ot, _log(ot, 49.9, recover_at=50))
    by_id = {c.check_id: c for c in checks}
    c = by_id["CHK-RECOVERY-LATENCY"]
    assert (c.verdict, c.reason_code) == (INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
    assert c.measured == {"recovery_tick": AFTER + 49, "possible_from_tick": AFTER + 49}
    assert c.reason == "the recovery condition holds only inside the tolerance band"
    # the trip itself and what the DUT did while tripped are judged as before, and the run has no FAIL
    assert [(x.check_id, x.verdict) for x in checks if x is not c] == [
        ("CHK-TRIP-LATENCY", PASS), ("CHK-FET-CHARGE_ENABLE-DURING", PASS), ("CHK-FET-DISCHARGE_ENABLE-DURING", PASS),
        ("CHK-FAULTMASK", PASS)]
    assert aggregate(checks) == INCONCLUSIVE
    # inside the band no tick says "by now": a DUT that recovers later is not judged either
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.9, recover_at=150))) == (
        "CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
    # both edges of the band: 50.5 degC could still be 50.0 for the DUT, 49.5 degC is certain (see the last test)
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 50.5, recover_at=50))) == (
        "CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")


def test_a_recovery_sooner_than_the_band_allows_is_still_early(ot):
    # one tick before the 50th tick that could qualify
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.9, recover_at=49))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")
    # 50.6 degC: no sample could qualify, whatever the band
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 50.6, recover_at=50))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 50.6, recover_at=150))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")
    # samples that could qualify, but never 50 of them in a row: 49 at 49.9 degC, one at 51, and again
    broken = np.tile(np.concatenate([np.full(49, 49.9), [51.0]]), 4)
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, broken, recover_at=120))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")


def test_the_latency_tolerance_moves_the_first_allowed_tick(ot):
    loose = {**ot, "tolerance": {**ot["tolerance"], "latency_ticks": 2}}
    assert _recovery(evaluate_trip_requirement(loose, _log(ot, 49.9, recover_at=48))) == (
        "CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
    assert _recovery(evaluate_trip_requirement(loose, _log(ot, 49.9, recover_at=47))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")


def test_a_dut_that_stays_tripped_inside_the_band_is_judged_as_before(ot):
    checks = evaluate_trip_requirement(ot, _log(ot, 49.9))
    assert _recovery(checks) == ("CHK-RECOVERY-COND", INCONCLUSIVE, "CONDITION_NEVER_MET")
    # a scenario designed to stay latched takes that as its designed outcome; a recovery inside the band is none
    assert _recovery(reconcile(checks, "trip_latched")) == ("CHK-RECOVERY-COND", PASS, "NOT_REACHED_BY_DESIGN")
    recovered = reconcile(evaluate_trip_requirement(ot, _log(ot, 49.9, recover_at=50)), "trip_latched")
    assert _recovery(recovered) == ("CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
    assert aggregate(recovered) == INCONCLUSIVE


def test_a_certain_recovery_condition_is_judged_against_its_window_as_before(ot):
    # 49.0 degC: below the band, so the 50th tick is the tick
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.0, recover_at=50))) == ("CHK-RECOVERY-LATENCY", PASS, "OK")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.5, recover_at=50))) == ("CHK-RECOVERY-LATENCY", PASS, "OK")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.0, recover_at=49))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.0, recover_at=51))) == (
        "CHK-RECOVERY-LATENCY", FAIL, "LATE_RECOVERY")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.0))) == ("CHK-RECOVERY-LATENCY", FAIL, "MISSED_RECOVERY")
    # through the band on the way down: 60 ticks at 49.9 degC, then 49.0. The window opens with the first tick the
    # band allows (the 50th of the last part) and closes with the 50th certain one (the 110th)
    through = np.concatenate([np.full(60, 49.9), np.full(140, 49.0)])
    for recover_at, verdict, code in ((49, FAIL, "EARLY_RECOVERY"), (50, PASS, "OK"), (110, PASS, "OK"),
                                      (111, FAIL, "LATE_RECOVERY")):
        assert _recovery(evaluate_trip_requirement(ot, _log(ot, through, recover_at=recover_at))) == (
            "CHK-RECOVERY-LATENCY", verdict, code), recover_at


def test_the_trip_and_the_recovery_are_judged_alike_inside_the_band(ot):
    """The same 0.4 degC inside the band, once on the way up and once on the way down: neither is judged."""
    n = 200
    temp = np.concatenate([np.full(10, 40.0), np.full(n - 10, 55.4)])     # 55.4: at or above 55.0, not above 55.5
    tripped = {ch: np.zeros(n, dtype=int) for ch in CHANNELS}
    tripped["OT"][59:] = 1                                                # a DUT that trips on its 50th tick
    enable = 1 - tripped["OT"]
    up = SignalLog(t=np.arange(n) * 0.1, ts_s=0.1,
                   signals={"max_group_voltage_v": np.full(n, 3.7), "min_group_voltage_v": np.full(n, 3.69),
                            "pack_current_a": np.zeros(n), "temperature_c": temp},
                   tripped=tripped, charge_enable=enable, discharge_enable=enable.copy(),
                   status=np.zeros(n, dtype=int), fault_mask=np.zeros(n, dtype=np.int64))
    onset = evaluate_trip_requirement(ot, up)
    assert [(c.check_id, c.verdict, c.reason_code) for c in onset] == [("CHK-ONSET", INCONCLUSIVE, "ONSET_AMBIGUOUS")]
    down = evaluate_trip_requirement(ot, _log(ot, 49.6, recover_at=50))   # 49.6: at or below 50.0, not below 49.5
    assert _recovery(down) == ("CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
    assert aggregate(onset) == aggregate(down) == INCONCLUSIVE


def test_tier_a_has_no_band_in_the_shipped_sets_and_the_declared_resolution_keeps_its_code(ot):
    assert len(REQSETS) >= 3
    for path in REQSETS:                        # the rule can change a Tier A result only where a set gives it a band
        trips = load_requirement_set(path).trips()
        assert trips and {float(oracle_view(r)["tolerance"].get("threshold_abs_tierA", 0.0)) for r in trips} == {0.0}, path.name
    # Tier A, exact: 49.9 degC is at or below 50.0, so the 50th tick is the tick, and there is no band to be inside
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 49.9, recover_at=50), tier="A")) == (
        "CHK-RECOVERY-LATENCY", PASS, "OK")
    assert _recovery(evaluate_trip_requirement(ot, _log(ot, 50.1, recover_at=50), tier="A")) == (
        "CHK-RECOVERY-LATENCY", FAIL, "EARLY_RECOVERY")
    # the band of a declared measurement resolution (bms_core/evidence/suite.py): the same outcome, its own code
    banded = {**ot, "tolerance": {**ot["tolerance"], "threshold_abs_tierA": 0.1}}
    log = _log(ot, 50.04, recover_at=50)        # a 0.1 degC reading says 50.0
    assert _recovery(evaluate_trip_requirement(banded, log, tier="A", ambiguous_recovery=True)) == (
        "CHK-RECOVERY-LATENCY", INCONCLUSIVE, "BELOW_RESOLUTION")
    assert _recovery(evaluate_trip_requirement(banded, log, tier="A")) == (
        "CHK-RECOVERY-LATENCY", INCONCLUSIVE, "RECOVERY_AMBIGUOUS")
