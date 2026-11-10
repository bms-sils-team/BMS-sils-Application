"""CHK-REACTION-BUDGET: the measured software reaction of a trip requirement against its reaction budget.

Design 4.3.1 and 4.5 (T2), decision D-04. A requirement row may carry ``reaction_budget: {ticks: B, basis}``
(schema 1.1). The check measures, in integer ticks, how long the protection took from the first qualifying sample
to the safe state:

* Tier A (open loop, the actuator is the requirement set's model):
  ``n = (k_trip - k_first) + 1 + d``
* Tier B (closed loop, the plant shows the cut):
  ``n = (k_cut - k_first) + 1``

and judges ``n <= B`` in integers (no comparison of times). The ``+ 1`` is the worst-case sampling phase (the true
crossing may lie up to one tick before the first sample that sees it), so a protection with qualification N and
actuator delay d needs ``n_sw = N + d`` ticks: B_sw = 4 for N = 3 and d = 1.

* ``k_first``: the start of the first qualifying run of at least N samples, with the same masks and tolerance band
  as CHK-TRIP-LATENCY (float32 comparison, ``tolerance.threshold_abs_tierA`` / ``threshold_abs_tierB``), searched
  before the first fail-safe tick (status -1). With a tolerance band the onset lies between the earliest possible
  run start and the earliest certain one: the check PASSes only when the budget holds for the earliest (worst
  case), FAILs only when it is exceeded even for the latest, and is INCONCLUSIVE (ONSET_AMBIGUOUS) in between.
  ``measured.k_first`` and ``measured.n_ticks`` are the worst case.
* ``k_trip``: the first tick at or after ``k_first``, before the first fail-safe tick, at which the requirement's
  channel is tripped and every permission it inhibits is 0 (charge for COV / OCC, discharge for CUV / OCD, both for
  OT / UT).
* ``d``: ``delay_ticks`` of the requirement set's actuator row (kind ``actuator``), handed in as ``act_req``.
* ``k_cut``: the first tick k >= ``k_trip`` from which the plant current in the inhibited direction stays at or
  below ``residual_current_a`` of the actuator row until the channel recovers (or the log ends). The plant times
  are mapped onto the tick grid as CHK-PHYS-CUTOFF does: a plant sample at time t lies in the window of tick k when
  ``t >= k * ts + 1e-9``. With the actuator delay d this is CHK-PHYS-CUTOFF's own window, so a run that passes
  CHK-PHYS-CUTOFF has ``k_cut <= k_trip + d``. A plant current that is not a finite number (NaN) is never at the
  residual level: it counts as not cut (fail safe; CHK-PHYS-CUTOFF FAILs on it as well), and ``measured`` then
  names the count (``nonfinite_current_samples``). A plant time that is not finite cannot be placed on the tick
  grid: MISSING_SIGNAL.
* Tick counts (``reaction_budget.ticks``, ``delay_ticks``) are integers; a float with an integral value (4.0) counts
  as that integer, as the schema's "integer" accepts it.

Reason codes: OK (PASS); REACTION_BUDGET_EXCEEDED (FAIL, also when the channel never trips, or the current is
never cut, within the log after a qualifying run); CONDITION_NEVER_MET, ONSET_AMBIGUOUS, FAILSAFE_BEFORE_CONDITION,
NO_ACTUATOR_MODEL, MISSING_SIGNAL, WINDOW_EMPTY (INCONCLUSIVE). Two more INCONCLUSIVE codes cover inputs the check
cannot judge at all: TICK_GRID (the log is not on the tick grid) and REQ_UNDEFINED (a malformed reaction_budget).

The check reads only the requirement, the requirement set's actuator row and the logs. It never receives the
device's own configuration or any classification data (goal, ASIL, credit). It is a pure function; the evidence
layer calls it only for rows that carry ``reaction_budget``, so rows without it (every row of the tier-1 sets) get
no result and their verdicts are unchanged.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .checks import FAIL, INCONCLUSIVE, PASS, CheckResult, SignalLog, _first_run_start, _mask, _ticks
from .physical import INHIBITS, _direction_current

CHECK_ID = "CHK-REACTION-BUDGET"
FORMULA = {"A": "(k_trip - k_first) + 1 + d", "B": "(k_cut - k_first) + 1"}
#: Permission outputs that a trip of a channel with this inhibited direction must set to 0.
PERMISSIONS = {"charge": ("charge_enable",), "discharge": ("discharge_enable",),
               "both": ("charge_enable", "discharge_enable")}
#: Same offset as CHK-PHYS-CUTOFF: a plant sample belongs to the window of tick k when t >= k * ts + TIME_EPS_S.
TIME_EPS_S = 1e-9
#: Residual current when the actuator row gives none (the default of CHK-PHYS-CUTOFF).
DEFAULT_RESIDUAL_A = 0.1


def _is_int(x) -> bool:
    """An integer tick count: an int, or a float with an integral value such as 4.0 (the schema's "integer" accepts
    both, and CHK-PHYS-CUTOFF reads delay_ticks with int()); never a bool, a non-integral float, NaN or infinity."""
    if isinstance(x, (bool, np.bool_)):
        return False
    if isinstance(x, (int, np.integer)):
        return True
    return isinstance(x, (float, np.floating)) and bool(np.isfinite(x)) and float(x).is_integer()


def plant_sample_ticks(t: np.ndarray, ts_s: float) -> np.ndarray:
    """For each plant sample time, the last tick k whose window it lies in: the largest k with
    ``k * ts_s + TIME_EPS_S <= t`` (the bound CHK-PHYS-CUTOFF uses). Integer array; -1 for samples before tick 0's
    window."""
    t = np.asarray(t, dtype=float)
    k = np.floor((t - TIME_EPS_S) / ts_s).astype(np.int64)
    over = (k * ts_s + TIME_EPS_S) > t           # float rounding of the division: settle on the exact bound
    k[over] -= 1
    under = ((k + 1) * ts_s + TIME_EPS_S) <= t
    k[under] += 1
    return k


def evaluate_reaction_budget(req: dict, act_req: Optional[dict], log: SignalLog, *, tier: str = "A",
                             plant: Optional[dict] = None) -> list[CheckResult]:
    """CHK-REACTION-BUDGET for one trip requirement in one scenario (Tier A or Tier B form of design 4.5 T2).

    ``req`` is the oracle view of the requirement; without ``reaction_budget`` the result is ``[]``. ``act_req`` is
    the oracle view of the set's actuator row (``delay_ticks`` for Tier A, ``residual_current_a`` for Tier B), or
    None. ``plant`` is the Tier B plant log (``t``, ``i_pack_a``) as load_plant_csv returns it.
    """
    if "reaction_budget" not in req:
        return []
    if tier not in FORMULA:
        raise ValueError(f"tier must be 'A' or 'B', not {tier!r}")
    rid = req.get("id", "?")
    basis = req.get("status", "assumed")
    rb = req.get("reaction_budget")
    budget = rb.get("ticks") if isinstance(rb, dict) else None

    def result(verdict: str, code: str, reason: str, measured: Optional[dict] = None,
               tolerance: Optional[dict] = None) -> list[CheckResult]:
        return [CheckResult(CHECK_ID, rid, verdict, expected={"budget_ticks": budget, "formula": FORMULA[tier]},
                            measured=measured, tolerance=tolerance, reason_code=code, reason=reason, basis=basis)]

    if not _is_int(budget) or budget < 1:
        return result(INCONCLUSIVE, "REQ_UNDEFINED", "reaction_budget.ticks must be an integer >= 1")
    budget = int(budget)
    if req.get("kind") != "trip":
        return result(INCONCLUSIVE, "REQ_UNDEFINED",
                      f"reaction_budget needs a trip requirement, not kind {req.get('kind')!r}")
    ch = req.get("channel")
    direction = INHIBITS.get(ch)
    if direction is None:
        return result(INCONCLUSIVE, "REQ_UNDEFINED", f"channel {ch!r} inhibits no current direction")

    grid_err = log.check_grid()
    if grid_err:
        return result(INCONCLUSIVE, "TICK_GRID", grid_err)
    cond = req["condition"]
    sig = log.signals.get(cond["signal"])
    if sig is None:
        return result(INCONCLUSIVE, "MISSING_SIGNAL", cond["signal"])
    if ch not in log.tripped:
        return result(INCONCLUSIVE, "MISSING_SIGNAL", f"tripped[{ch}]")

    # k_first: the same masks, tolerance band and fail-safe cut-off as CHK-TRIP-LATENCY
    n_q = _ticks(req["qualification"], log.ts_s)
    tol = req.get("tolerance") or {}
    thr_tol = float(tol.get("threshold_abs_tierA", 0.0) if tier == "A" else tol.get("threshold_abs_tierB", 0.0))
    thr = float(cond["threshold"]["value"])
    certain, possible = _mask(sig, cond["operator"], thr, thr_tol)
    inv = np.where(log.status == -1)[0]
    k_stop = int(inv[0]) if len(inv) else len(log.t)
    certain = certain.copy()
    possible = possible.copy()
    certain[k_stop:] = False
    possible[k_stop:] = False
    k_early = _first_run_start(possible, n_q)
    k_late = _first_run_start(certain, n_q)
    tripped = np.asarray(log.tripped[ch]).astype(np.int64).copy()
    tripped[k_stop:] = 0
    flag_idx = np.where(tripped == 1)[0]
    k_flag = int(flag_idx[0]) if len(flag_idx) else None
    tolerance = {"threshold_abs": thr_tol}

    if k_stop < len(log.t) and k_early is None and k_flag is None:
        return result(INCONCLUSIVE, "FAILSAFE_BEFORE_CONDITION",
                      f"fail-safe at tick {k_stop} before the condition qualified; see REQ-FS-INPUT-01 checks",
                      tolerance=tolerance)
    if k_early is None:
        note = "" if k_flag is None else f" (the channel tripped at tick {k_flag}: see CHK-FALSE-TRIP)"
        return result(INCONCLUSIVE, "CONDITION_NEVER_MET",
                      f"{cond['signal']} {cond['operator']} {thr} never held for {n_q} ticks{note}", tolerance=tolerance)
    if k_late is None:
        return result(INCONCLUSIVE, "ONSET_AMBIGUOUS", "qualifying samples lie only inside the tolerance band",
                      measured={"k_first": k_early}, tolerance=tolerance)

    if act_req is None:
        return result(INCONCLUSIVE, "NO_ACTUATOR_MODEL",
                      "the requirement set has no usable actuator row (kind actuator)",
                      measured={"k_first": k_early}, tolerance=tolerance)
    if tier == "A":
        d = act_req.get("delay_ticks")
        if not _is_int(d) or d < 0:
            return result(INCONCLUSIVE, "NO_ACTUATOR_MODEL",
                          f"the actuator row {act_req.get('id', '?')} gives no integer delay_ticks",
                          measured={"k_first": k_early}, tolerance=tolerance)
        d = int(d)
        extra = d
    else:
        d = None
        extra = 0
        residual = float(act_req.get("residual_current_a", DEFAULT_RESIDUAL_A))
        tolerance = {**tolerance, "residual_current_a": residual}

    # k_trip: the channel tripped and its permissions at 0, at or after k_first, before the fail-safe
    reacted = tripped == 1
    for name in PERMISSIONS[direction]:
        reacted &= np.asarray(getattr(log, name)) == 0
    reacted[:k_early] = False
    trip_idx = np.where(reacted)[0]
    k_trip = int(trip_idx[0]) if len(trip_idx) else None
    k_last = k_stop - 1                                    # last tick the trip search can see

    def base(**more) -> dict:
        m = {"k_first": k_early, "k_trip": k_trip}
        if tier == "A":
            m["d"] = d
        else:
            m["k_cut"] = None
        m.update(more)
        if k_late != k_early:
            m["k_first_latest"] = k_late
        return m

    if k_trip is None:
        # the latest tick at which a trip could still keep n within the budget, for the latest possible onset
        deadline = k_late + budget - 1 - extra
        if k_last >= deadline:
            return result(FAIL, "REACTION_BUDGET_EXCEEDED",
                          f"no trip of {ch} with its permissions at 0 by tick {deadline} (the log is judged up to tick "
                          f"{k_last}) after the qualifying run from tick {k_early}",
                          measured=base(n_ticks=None), tolerance=tolerance)
        return result(INCONCLUSIVE, "WINDOW_EMPTY",
                      f"the log ends at tick {k_last} before the budget deadline (tick {deadline}) and shows no trip",
                      measured=base(n_ticks=None), tolerance=tolerance)

    nonfinite, note = 0, ""
    if tier == "A":
        k_end = k_trip
    else:
        if plant is None:
            return result(INCONCLUSIVE, "MISSING_SIGNAL", "plant.csv", measured=base(n_ticks=None), tolerance=tolerance)
        if plant.get("t") is None or plant.get("i_pack_a") is None:
            return result(INCONCLUSIVE, "MISSING_SIGNAL", "plant.csv columns t and i_pack_a",
                          measured=base(n_ticks=None), tolerance=tolerance)
        t = np.asarray(plant["t"], dtype=float)
        i_raw = np.asarray(plant["i_pack_a"], dtype=float)
        if t.shape != i_raw.shape or not np.isfinite(t).all():
            # a sample without a finite time cannot be placed on the tick grid: the plant log cannot be judged
            return result(INCONCLUSIVE, "MISSING_SIGNAL",
                          f"plant.csv column t: {int((~np.isfinite(t)).sum())} of {t.size} times are not finite"
                          if t.shape == i_raw.shape else "plant.csv columns t and i_pack_a differ in length",
                          measured=base(n_ticks=None), tolerance=tolerance)
        cur = _direction_current(i_raw, direction)
        rec_idx = np.where(np.asarray(log.tripped[ch])[k_trip:] == 0)[0]
        k_rec = k_trip + int(rec_idx[0]) if len(rec_idx) else None
        in_trip = t <= (k_rec * log.ts_s - TIME_EPS_S) if k_rec is not None else np.ones(len(t), dtype=bool)
        kk = plant_sample_ticks(t, log.ts_s)
        window = in_trip & (kk >= k_trip)
        if not window.any():
            return result(INCONCLUSIVE, "WINDOW_EMPTY",
                          "no plant samples between the trip and the recovery of the channel",
                          measured=base(n_ticks=None), tolerance=tolerance)
        # a current that is not a finite number (NaN) is never seen at the residual level: it counts as not cut, as in
        # CHK-PHYS-CUTOFF, whose maximum over its window is then NaN and FAILs
        above = window & ~(cur <= residual)
        nonfinite = int((window & ~np.isfinite(cur)).sum())
        note = (f"; {nonfinite} plant current sample(s) in the window are not finite and count as not cut"
                if nonfinite else "")
        flagged = {"nonfinite_current_samples": nonfinite} if nonfinite else {}
        k_cut = k_trip if not above.any() else max(k_trip, int(kk[above].max()) + 1)
        if not (window & (kk >= k_cut)).any():
            # the current is still above the residual level at the last plant sample of the window
            t_last = float(t[window].max())
            if (k_cut - k_late) + 1 > budget:
                return result(FAIL, "REACTION_BUDGET_EXCEEDED",
                              f"the {direction} current is above {residual} A until the last plant sample while tripped "
                              f"(t = {t_last:.4f} s): no cut by tick {k_late + budget - 1}{note}",
                              measured=base(n_ticks=None, **flagged), tolerance=tolerance)
            return result(INCONCLUSIVE, "WINDOW_EMPTY",
                          f"the plant log (while {ch} is tripped) ends at t = {t_last:.4f} s before the current is seen "
                          f"at the residual level{note}",
                          measured=base(n_ticks=None, **flagged), tolerance=tolerance)
        k_end = k_cut

    n_worst = (k_end - k_early) + 1 + extra
    n_best = (k_end - k_late) + 1 + extra
    more = {"k_cut": k_end} if tier == "B" else {}
    measured = base(**more, n_ticks=n_worst)
    if k_late != k_early:
        measured["n_ticks_min"] = n_best
    if nonfinite:
        measured["nonfinite_current_samples"] = nonfinite
    if n_worst <= budget:
        return result(PASS, "OK", f"n = {n_worst} <= {budget} ticks{note}", measured=measured, tolerance=tolerance)
    if n_best > budget:
        n_text = str(n_best) if n_best == n_worst else f"{n_best}..{n_worst}"
        return result(FAIL, "REACTION_BUDGET_EXCEEDED", f"n = {n_text} > {budget} ticks{note}", measured=measured,
                      tolerance=tolerance)
    return result(INCONCLUSIVE, "ONSET_AMBIGUOUS",
                  f"the onset lies inside the tolerance band (ticks {k_early}..{k_late}): n = {n_best}..{n_worst} "
                  f"against {budget} ticks{note}", measured=measured, tolerance=tolerance)
