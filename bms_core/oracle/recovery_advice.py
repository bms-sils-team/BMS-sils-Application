"""Recovery advice: what a tripped voltage protection did until it recovered or the run ended, and what another
recovery level would have done in the same run.

A protection that has tripped holds one FET off until its recovery condition is complete: the signal on the recovery
side of the recovery level for the recovery time, without a break. Where that level sits is a choice of the person who
sets the pack up, and a run shows both of its sides:

* Too far from the trip level, and the pack does not come back when it should. After an under-voltage trip the
  discharge FET is off; a charger then charges the pack through the body diode of that FET until the lowest cell has
  reached the recovery level. The diode drops its forward voltage and heats for all of that time
  (bms_core/oracle/body_diode.py). The same holds after an over-voltage trip, with the charge FET and a discharge.
* Too near, and the pack switches on and off by itself. A trip cuts the current, the cell voltage returns towards its
  rest value, and a recovery level on the wrong side of that value is reached without anything having changed.

``recovery_advice`` reads one run for one trip requirement and says, for the first trip of its channel:

* when it tripped, whether it recovered in the run and when, and how many times it tripped in all;
* the recovery level and time of the requirement, the value the signal came closest to after the trip on the recovery
  side (the highest lowest-group voltage for CUV, the lowest highest-group voltage for COV), and how far it stayed
  short of the level when the channel did not recover;
* the current that passed the body diode of the FET the protection holds off, as bms_core/oracle/body_diode.py reads it
  (the current of tick k flowed with the enables of tick k - 1; a current below its residual level is no current): for
  how long, how much, and with a declared ``pack.body_diode`` the power, the heat and the time above the declared limit;
* a table of other recovery levels between the trip level and the present one, on a fixed step, and the level furthest
  from the trip level at which the run would have recovered (the highest one for CUV, the lowest one for COV; the row
  marked ``highest``): the tick at which the recovery condition would have been complete with that level and the
  requirement's recovery time, and the diode time and heat until then;
* the other side: when the trip cut a current and ticks without current follow, the value the signal returned to by
  itself, after how long, and whether it was still moving when that stretch ended.

The table is exact for the run. Until a channel recovers, nothing the pack does depends on its recovery level: the
FET stays off, and the signal and the current are what the scenario and the cells make them. So the tick at which
another level would have been reached is read from the log, with the comparison the platform's reference model uses
(the float32 value the DUT got, the level inclusive, a run of ticks without a break that starts after the trip tick).
It says nothing about what follows that recovery: with the FET back on, the run would have gone on differently.

It is information for a person who chooses a recovery level. It is no verdict: it has no check id and no reason
code, it is not part of the checks of a run, and nothing gates on it.

Independence: this module reads logs, a requirement as the oracle sees it and a declared diode. It reads nothing of
the DUT side of the platform, and never the DUT configuration.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .body_diode import RESIDUAL_A, _current_at_ticks
from .checks import FET_ENABLES, SignalLog, _ticks

#: the channels the advice is given for: a voltage that a current through the pack moves back towards its recovery level
VOLTAGE_CHANNELS = ("COV", "CUV")
#: the step of the table of other recovery levels, by the unit of the signal
LEVEL_STEP = {"V": 0.05}
#: the unit to which the highest level a run would have recovered at is rounded (towards the trip level)
LEVEL_RESOLUTION = {"V": 0.001}
FET_OF_ENABLE = {"charge_enable": "charge", "discharge_enable": "discharge"}
#: what the signal of a voltage channel is called where a sentence names its closest value to the recovery level
CLOSEST_NAME = {"CUV": "highest lowest-cell voltage", "COV": "lowest highest-cell voltage"}


def _holds(x: np.ndarray, operator: str, level: float) -> np.ndarray:
    """``x <operator> level`` in float32, the comparison of the reference model (the DUT gets float32 values)."""
    lv = np.float32(level)
    if operator == ">=":
        return x >= lv
    if operator == "<=":
        return x <= lv
    raise ValueError(f"unsupported operator {operator!r}")


def _complete_tick(mask: np.ndarray, m_ticks: int, after: int, last: int) -> Optional[int]:
    """The tick at which a condition is complete: the last tick of the first run of at least ``m_ticks`` true values of
    ``mask`` that starts after tick ``after`` and whose m-th tick is at or before ``last``. None when there is none."""
    if last - after < m_ticks:
        return None
    seg = np.asarray(mask[after + 1: last + 1], dtype=bool)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], seg.astype(np.int8), [0]])))
    for a, b in zip(edges[0::2], edges[1::2]):                # runs [a, b) inside the segment
        if b - a >= m_ticks:
            return after + 1 + int(a) + m_ticks - 1
    return None


def _longest_run(mask: np.ndarray) -> int:
    seg = np.asarray(mask, dtype=bool)
    if not seg.any():
        return 0
    edges = np.flatnonzero(np.diff(np.concatenate([[0], seg.astype(np.int8), [0]])))
    return int(np.max(edges[1::2] - edges[0::2]))


def _highest_level(x: np.ndarray, operator: str, m_ticks: int) -> Optional[float]:
    """The level furthest on the recovery side that ``x`` holds for ``m_ticks`` ticks without a break: for ">=" the
    largest of the smallest values of every window of that length, for "<=" the smallest of the largest. None when
    ``x`` is shorter than one window."""
    if len(x) < m_ticks or m_ticks < 1:
        return None
    windows = np.lib.stride_tricks.sliding_window_view(x, m_ticks)
    return float(np.max(np.min(windows, axis=1))) if operator == ">=" else float(np.min(np.max(windows, axis=1)))


def _grid(lo: float, hi: float, step: float) -> list:
    """The multiples of ``step`` strictly between ``lo`` and ``hi``, ascending."""
    first, last = math.floor(lo / step + 1e-9) + 1, math.ceil(hi / step - 1e-9) - 1
    return [round(k * step, 9) for k in range(first, last + 1)]


def _held_off(req: dict) -> Optional[str]:
    """The enable the protection of ``req`` holds off while it is tripped, when it is exactly one of the two."""
    while_tripped = (req.get("expected_outputs") or {}).get("while_tripped") or {}
    off = [name for name in FET_ENABLES if name in while_tripped and str(while_tripped[name]) == "0"]
    return off[0] if len(off) == 1 else None


def recovery_advice(req: dict, log: SignalLog, plant: Optional[dict] = None, diode: Optional[dict] = None) -> Optional[dict]:
    """The recovery advice of one run for one trip requirement (module docstring), or None when there is nothing to
    say: the requirement is no trip requirement of a voltage channel with a recovery, the log lacks its signal or its
    trip flag or has no even tick grid, the channel did not trip, or the log ends with the trip tick.

    ``req``: a requirement as the oracle sees it (bms_core.requirements.oracle_view). ``log``: the DUT log of the run.
    ``plant``: its plant log (bms_core.oracle.physical.load_plant_csv), for the current that really flowed; without it
    the pack current the DUT got is used. ``diode``: the body diode the run declares (body_diode.body_diode_limit), or
    None. The result holds plain numbers, lists and strings only."""
    if req.get("kind") != "trip" or req.get("channel") not in VOLTAGE_CHANNELS or not req.get("recovery"):
        return None
    ch, cond, rec = req["channel"], req["condition"], req["recovery"]
    rcond = rec["condition"]
    sig, flags = log.signals.get(rcond["signal"]), log.tripped.get(ch)
    if sig is None or flags is None or log.check_grid():
        return None
    n, ts = len(log.t), float(log.ts_s)
    # an invalid input trips every channel (REQ-FS-INPUT-01) and what follows it is undefined: the advice ends before it
    invalid = np.flatnonzero(np.asarray(log.status) == -1)
    k_stop = int(invalid[0]) if len(invalid) else n
    flags = np.asarray(flags)[:k_stop]
    tripped = np.flatnonzero(flags == 1)
    if not len(tripped):
        return None
    k_trip = int(tripped[0])
    back = np.flatnonzero(flags[k_trip:] == 0)
    k_rec = k_trip + int(back[0]) if len(back) else None
    k_end = k_rec if k_rec is not None else k_stop - 1           # the last tick the advice reads
    if k_end <= k_trip:
        return None
    unit = str(rcond["threshold"].get("unit") or cond["threshold"].get("unit") or "")
    trip_level, level = float(cond["threshold"]["value"]), float(rcond["threshold"]["value"])
    rop, m_ticks = rcond["operator"], _ticks(rec, ts)
    x = np.asarray(sig, float).astype(np.float32)
    up = rop == ">="                                             # the recovery side is above the level

    after = x[k_trip + 1: k_end + 1]
    k_close = k_trip + 1 + int(np.argmax(after) if up else np.argmin(after))
    closest = float(x[k_close])
    gap = (float(np.float32(level)) - closest) if up else (closest - float(np.float32(level)))
    present_mask = _holds(x, rop, level)
    out = {
        "req_id": req["id"], "channel": ch, "signal": rcond["signal"], "unit": unit, "ts_s": ts,
        "trip": {"level": trip_level, "operator": cond["operator"], "tick": k_trip, "time_s": round(k_trip * ts, 9)},
        "trips_in_run": int(np.sum(np.diff(np.concatenate([[0], flags])) == 1)),
        "recovery": {"level": level, "operator": rop, "time_s": round(m_ticks * ts, 9), "ticks": m_ticks,
                     "recovered": k_rec is not None, "tick": k_rec,
                     "at_s": None if k_rec is None else round(k_rec * ts, 9),
                     "after_trip_s": None if k_rec is None else round((k_rec - k_trip) * ts, 9)},
        "read": {"first_tick": k_trip + 1, "last_tick": k_end, "last_time_s": round(k_end * ts, 9),
                 "ends_with": "the recovery" if k_rec is not None else ("an invalid input" if k_stop < n else "the end of the run")},
        "closest": {"name": CLOSEST_NAME.get(ch, "closest value"), "value": round(closest, 6), "tick": k_close,
                    "time_s": round(k_close * ts, 9), "short_by": round(max(gap, 0.0), 6),
                    "level_held_for_s": round(_longest_run(present_mask[k_trip + 1: k_end + 1]) * ts, 9)},
    }

    # ---- the body diode of the FET the protection holds off
    enable = _held_off(req)
    current, source = _current_at_ticks(log, plant)
    conducting = np.zeros(n, dtype=bool)                         # by tick
    out["held_off"] = None if enable is None else {"enable": enable, "fet": FET_OF_ENABLE[enable]}
    if enable is not None and current is not None and n >= 2:
        held = np.asarray(getattr(log, enable), float)[:-1] > 0.5              # the enables in force for the current of tick k
        other = np.asarray(getattr(log, next(e for e in FET_ENABLES if e != enable)), float)[:-1] > 0.5
        i = np.asarray(current, float)[1:]
        passes = (i > RESIDUAL_A) if enable == "discharge_enable" else (i < -RESIDUAL_A)
        conducting[1:] = ~held & other & passes
        conducting[: k_trip + 1] = False
        conducting[k_end + 1:] = False

    def diode_until(tick: int) -> dict:
        ticks = np.flatnonzero(conducting[: tick + 1])
        d = {"conducting_s": round(len(ticks) * ts, 9)}
        if diode is not None:
            d["heat_j"] = round(float(np.sum(np.abs(np.asarray(current, float)[ticks]))) * float(diode["forward_voltage_v"]) * ts, 6)
        return d

    if enable is None or current is None:
        out["diode"] = None
    else:
        ticks = np.flatnonzero(conducting)
        size = np.abs(np.asarray(current, float)[ticks])
        d = {"direction": "charge" if enable == "discharge_enable" else "discharge", "current_from": source,
             "declared": None if diode is None else {k: float(diode[k]) for k in ("forward_voltage_v", "max_power_w", "for_s") if k in diode},
             **diode_until(k_end)}
        if len(ticks):
            d.update(first_time_s=round(int(ticks[0]) * ts, 9), last_time_s=round(int(ticks[-1]) * ts, 9),
                     mean_current_a=round(float(np.mean(size)), 6), peak_current_a=round(float(np.max(size)), 6))
            if diode is not None:
                forward, limit = float(diode["forward_voltage_v"]), float(diode["max_power_w"])
                d.update(mean_power_w=round(forward * float(np.mean(size)), 6), peak_power_w=round(forward * float(np.max(size)), 6),
                         over_limit_s=round(int(np.sum(forward * size > limit)) * ts, 9))
        out["diode"] = d

    # ---- other recovery levels: the tick at which the recovery condition would have been complete
    def row(lv: float, **marks) -> dict:
        tick = _complete_tick(_holds(x, rop, lv), m_ticks, k_trip, k_end)
        r = {"level": round(float(lv), 9), "reached": tick is not None, "recovery_tick": tick,
             "recovery_time_s": None if tick is None else round(tick * ts, 9),
             "after_trip_s": None if tick is None else round((tick - k_trip) * ts, 9)}
        if out["diode"] is not None:
            r["diode"] = diode_until(k_end if tick is None else tick)
        r.update(marks)
        return r

    rows = [row(level, present=True)]
    step, resolution = LEVEL_STEP.get(unit), LEVEL_RESOLUTION.get(unit)
    highest = _highest_level(after, rop, m_ticks)
    if highest is not None and not (highest > trip_level if up else highest < trip_level):
        highest = None                                           # only a level on the recovery side of the trip level
    out["highest_level_recovering"] = None if highest is None else round(highest, 6)
    # the same level as a number a person types: rounded towards the trip level, so that it still recovers
    shown = None
    if highest is not None and resolution:
        shown = round((math.floor(highest / resolution + 1e-9) if up else math.ceil(highest / resolution - 1e-9)) * resolution, 9)
        if not ((shown > trip_level) if up else (shown < trip_level)) or not row(shown)["reached"]:
            shown = None
    out["highest_level_shown"] = shown
    if step:
        lo, hi = (trip_level, level) if up else (level, trip_level)
        grid = [row(lv) for lv in _grid(lo, hi, step)]
        rows += [r for r in grid if r["reached"]]
    if shown is not None and not rows[0]["reached"]:
        between = (trip_level < shown < level) if up else (level < shown < trip_level)
        same = [r for r in rows[1:] if abs(r["level"] - shown) <= 1e-9]
        if same:
            same[0]["highest"] = True                            # a level of the step is that level
        elif between:
            rows.append(row(shown, highest=True))
    rows[1:] = sorted(rows[1:], key=lambda r: r["level"], reverse=up)      # from the present level towards the trip level
    out["levels"] = rows

    # ---- the other side: what the signal returned to by itself after the trip cut a current
    out["return"] = None
    if enable is not None and current is not None:
        i_all = np.asarray(current, float)
        cut = float(i_all[k_trip])
        was_load = cut < -RESIDUAL_A if enable == "discharge_enable" else cut > RESIDUAL_A
        quiet = np.abs(i_all[k_trip + 1: k_end + 1]) <= RESIDUAL_A
        length = int(len(quiet) if quiet.all() else np.argmin(quiet))        # the ticks without current right after the cut
        if was_load and length >= 1:
            stretch = x[k_trip + 1: k_trip + 1 + length]
            j = int(np.argmax(stretch) if up else np.argmin(stretch))
            value = float(stretch[j])
            out["return"] = {"cut_current_a": round(cut, 6), "value": round(value, 6), "after_s": round((j + 1) * ts, 9),
                             "stretch_s": round(length * ts, 9), "still_moving": bool(j == length - 1 and length > 1),
                             "past_the_level": bool(_holds(np.asarray([value], np.float32), rop, level)[0])}
    return out


def advice_of_run(reqs: list, log: SignalLog, plant: Optional[dict] = None, diode: Optional[dict] = None) -> list:
    """``recovery_advice`` for every requirement of ``reqs`` that has one, in their order."""
    out = []
    for req in reqs:
        entry = recovery_advice(req, log, plant, diode)
        if entry is not None:
            out.append(entry)
    return out
