"""Physical-outcome checks for Tier B logs (plant.csv + the tick log).

CHK-PHYS-CUTOFF : after a channel trips, once the actuator delay has elapsed the pack
                  current in the inhibited direction must stay below the residual
                  (REQ-ACT-DELAY-01 gives delay_ticks and residual_current_a).
CHK-PHYS-RESUME : after the channel recovers (if it does), current in that direction
                  flows again within the actuator delay + one tick (only when the
                  stimulus still requests it; otherwise INCONCLUSIVE). In a run whose pack
                  starts with its FETs off, a recovery that comes before the pack has
                  connected is not held against it: no current then is INCONCLUSIVE
                  (STARTUP_PENDING), not FAIL. The same holds while a declared response of the
                  pack holds the FET off or its answer is still due (PACK_HELD_OFF).
Both read only the requirement set and the logs; never the DUT or the harness config.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

import numpy as np

from .checks import FAIL, INCONCLUSIVE, PASS, CheckResult, SignalLog, _first_index, enable_masks, startup_not_compared

INHIBITS = {"COV": "charge", "OCC": "charge", "CUV": "discharge", "OCD": "discharge", "OT": "both", "UT": "both"}
DIRECTION_ENABLES = {"charge": ("charge_enable",), "discharge": ("discharge_enable",),
                     "both": ("charge_enable", "discharge_enable")}


def load_plant_csv(path: Path) -> dict:
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"empty plant log: {path}")
    out = {k: np.array([float(r[k]) for r in rows]) for k in rows[0].keys()}
    return out


def _direction_current(i: np.ndarray, direction: str) -> np.ndarray:
    if direction == "charge":
        return np.maximum(i, 0.0)
    if direction == "discharge":
        return np.maximum(-i, 0.0)
    return np.abs(i)


def evaluate_physical_cutoff(trip_req: dict, act_req: dict, log: SignalLog, plant: dict,
                             *, startup: Optional[dict] = None, responses: Optional[dict] = None) -> list[CheckResult]:
    """Physical consequence of a trip of ``trip_req``'s channel, judged with ``act_req`` (kind actuator).
    ``startup``: the start condition of a run whose pack starts with its FETs off (checks.startup_not_compared);
    ``responses``: the plan of the response rules the run declares (checks.enable_masks). None for both: a pack that
    is connected from the first tick and answers nothing, judged as before."""
    rid, ch = trip_req["id"], trip_req["channel"]
    basis = act_req.get("status", "assumed")
    delay = int(act_req.get("delay_ticks", 1))
    residual = float(act_req.get("residual_current_a", 0.1))
    direction = INHIBITS.get(ch)
    out: list[CheckResult] = []
    if direction is None or ch not in log.tripped:
        return [CheckResult("CHK-PHYS-CUTOFF", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason=f"tripped[{ch}]", basis=basis)]
    k_trip = _first_index(log.tripped[ch], 1)
    if k_trip is None:
        return [CheckResult("CHK-PHYS-CUTOFF", rid, INCONCLUSIVE, reason_code="CONDITION_NEVER_MET",
                            reason=f"{ch} never tripped in this run", basis=basis)]
    k_rec = _first_index(log.tripped[ch], 0, k_trip)
    t_from = (k_trip + delay) * log.ts_s + 1e-9
    t_to = (k_rec * log.ts_s - 1e-9) if k_rec is not None else np.inf
    t, i = plant["t"], plant["i_pack_a"]
    win = (t >= t_from) & (t <= t_to)
    if not win.any():
        out.append(CheckResult("CHK-PHYS-CUTOFF", rid, INCONCLUSIVE, reason_code="WINDOW_EMPTY",
                               reason="no plant samples between trip+delay and recovery", basis=basis))
        return out
    worst = float(np.max(_direction_current(i[win], direction)))
    ok = worst <= residual
    out.append(CheckResult("CHK-PHYS-CUTOFF", rid, PASS if ok else FAIL,
                           expected={"direction": direction, "max_current_a": residual, "from_s": round(t_from, 4), "to_s": None if k_rec is None else round(t_to, 4)},
                           measured={"max_current_a": round(worst, 4), "samples": int(win.sum())},
                           tolerance={"delay_ticks": delay}, reason_code="OK" if ok else "CURRENT_NOT_CUT", basis=basis))
    if k_rec is not None:
        t_r0 = (k_rec + delay) * log.ts_s
        t_r1 = t_r0 + 2 * log.ts_s
        win2 = (t >= t_r0) & (t <= t_r1 + 1e-9)
        cmd = plant.get("i_cmd_a")
        requested = bool(cmd is not None and win2.any() and np.max(_direction_current(cmd[win2], direction)) > residual)
        if not requested:
            out.append(CheckResult("CHK-PHYS-RESUME", rid, INCONCLUSIVE, reason_code="NOT_REQUESTED",
                                   reason="no current requested in that direction after recovery", basis=basis))
        else:
            resumed = bool(np.max(_direction_current(i[win2], direction)) > residual)
            waiting = startup_not_compared(log, startup)      # empty for a pack that starts connected
            if not resumed and any(k_rec < waiting.get(name, 0) for name in DIRECTION_ENABLES[direction]):
                out.append(CheckResult("CHK-PHYS-RESUME", rid, INCONCLUSIVE, reason_code="STARTUP_PENDING",
                                       expected={"direction": direction, "within_s": [round(t_r0, 4), round(t_r1, 4)]},
                                       measured={"max_current_a": round(float(np.max(_direction_current(i[win2], direction))), 4)},
                                       reason=f"the channel recovered at tick {k_rec}, before the pack, which starts with its "
                                              "FETs off, had connected: no current is owed yet", basis=basis))
                return out
            declared = enable_masks(log, None, responses)     # empty for a run without response rules
            if not resumed and any(name in declared and (declared[name][0][k_rec] or declared[name][1][k_rec])
                                   for name in DIRECTION_ENABLES[direction]):
                out.append(CheckResult("CHK-PHYS-RESUME", rid, INCONCLUSIVE, reason_code="PACK_HELD_OFF",
                                       expected={"direction": direction, "within_s": [round(t_r0, 4), round(t_r1, 4)]},
                                       measured={"max_current_a": round(float(np.max(_direction_current(i[win2], direction))), 4)},
                                       reason=f"the channel recovered at tick {k_rec}, while a declared response of the pack "
                                              "holds the FET of that direction off or its answer is still due: no current is "
                                              "owed", basis=basis))
                return out
            out.append(CheckResult("CHK-PHYS-RESUME", rid, PASS if resumed else FAIL,
                                   expected={"direction": direction, "within_s": [round(t_r0, 4), round(t_r1, 4)]},
                                   measured={"max_current_a": round(float(np.max(_direction_current(i[win2], direction))), 4)},
                                   reason_code="OK" if resumed else "CURRENT_NOT_RESUMED", basis=basis))
    return out


def evaluate_outcome_bound(req: dict, plant: dict) -> list[CheckResult]:
    """kind: outcome (e.g. REQ-COV-SAFE-01): ``bound`` {signal, operator, value} must hold on the
    continuous group voltages for the whole run (max_group_voltage_v -> max over groups,
    min_group_voltage_v -> min over groups)."""
    rid = req["id"]
    basis = req.get("status", "assumed")
    b = req.get("bound") or {}
    sig, op, val = b.get("signal"), b.get("operator"), b.get("value")
    cols = sorted(k for k in plant if k.startswith("v_group_"))
    if val is None or op not in (">=", "<=") or sig not in ("max_group_voltage_v", "min_group_voltage_v") or not cols:
        return [CheckResult("CHK-OUTCOME-BOUND", rid, INCONCLUSIVE, reason_code="REQ_UNDEFINED",
                            reason="outcome requirement needs bound.signal (max/min_group_voltage_v), operator and value, "
                                   "and the plant log needs v_group_* columns", basis=basis)]
    v = np.column_stack([plant[c] for c in cols])
    series = v.max(axis=1) if sig == "max_group_voltage_v" else v.min(axis=1)
    val = float(val)
    violated = bool((series > val).any()) if op == "<=" else bool((series < val).any())
    extreme = float(series.max()) if op == "<=" else float(series.min())
    k = int(np.argmax(series > val)) if (op == "<=" and violated) else (int(np.argmax(series < val)) if violated else None)
    return [CheckResult("CHK-OUTCOME-BOUND", rid, FAIL if violated else PASS,
                        expected={"always": f"{sig} {op} {val} {b.get('unit', '')}".strip()},
                        measured={"extreme_v": round(extreme, 4), "samples": int(len(series)),
                                  "first_violation_t_s": None if k is None else float(plant["t"][k])},
                        reason_code="BOUND_VIOLATED" if violated else "OK", basis=basis)]
