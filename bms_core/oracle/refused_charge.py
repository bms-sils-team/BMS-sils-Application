"""A charge current that the open charge FET refuses: the voltage it builds, judged on a declared limit.

When the charge FET of a pack is off (after an overvoltage trip, for example), a current in the charge direction has
no way into the pack: the channel is off, and the body diode of the charge FET points the other way. The pack model
does what a pack does: the current does not flow. For a charger that is the end of it: it holds its voltage and its
current falls to zero. A load that regenerates (a motor drive that brakes) is a source that does not stop by itself.
Its current goes on into whatever capacitance sits at the pack terminals, and the voltage there climbs: dV/dt = I / C.
That voltage lies across the open charge FET (the discharge FET is on, or its body diode conducts in this direction),
and a FET takes only so much between drain and source. The pack model has no bus, so nothing of this is simulated. A
run can declare the two numbers the estimate needs and is then judged on them; a run that declares none is not judged:

    pack.regeneration
        bus_capacitance_f    capacitance between the pack terminals on the load side of the FETs [F]
        max_fet_voltage_v    the largest voltage the open charge FET takes between drain and source [V], the person's
                             limit from the data sheet of the FET

The declaration says two things: that the source of the charge current of this run does not stop by itself, and with
which numbers to judge that. It is a statement of the person who makes it, like the body diode limit and the response
rules of the pack, and it is recorded with the conditions of the run. A run with a charger declares nothing.

A pack with separate charge and discharge paths (pack.fet_arrangement "parallel") is not judged, whatever the run
declares (since 2026-11-29, decided by the lead). With a path of its own for each direction every path has one FET,
the load sits on the discharge path, and the current it returns comes back through that path. A FET conducts both
ways while it is on, and through its body diode in the reverse direction while it is off, so the discharge path
does not block that current: it charges the pack whatever the charge FET does, the open charge FET refuses nothing,
and no voltage builds across it. That charge is not in the pack model either, which has one path and lets a charge
current vanish while the charge FET is off; what a run folder keeps says so (bms_core/recovery.py). A pack whose
discharge path does block a charge current (a diode or a second FET in it) behaves like a pack with one path for
this check: declare it without the arrangement. Until 2026-11-29 a run with separate paths was judged like any
other.

Judging (refused_charge_check): one CHK-REFUSED-CHARGE for a closed-loop run that declares the two numbers.

* The request of tick k met the enables the DUT gave in tick k - 1: the plant applies an enable from the tick after
  the one that gave it. So tick k counts as refused when the charge enable of tick k - 1 was off and the scenario asks
  for a charge current at tick k (above the residual level). The first tick has no tick before it and is not judged.
* A request counts from the tick at which a load can be on the pack. A pack that starts with its FETs on (the default
  start state) is connected from the first tick, so every request counts, also against a charge FET that the DUT never
  turned on: firmware that keeps its charge FET off while a load runs (on only with a charger, for example) refuses
  the regeneration of that load from the start. A pack that starts with its FETs off (``starts_off``: the run declares
  pack.initial_fets "off") counts from the first tick after the DUT had one of its two FETs on: with the discharge FET
  on a load runs and can return current, whatever the charge FET does. A request before that is not judged, because
  no load was on the pack that it could have cut off; the reason says for how long such a request stood.
  (Until 2026-11-29 a request counted only after the DUT had turned its charge FET on once, whatever the start state:
  a DUT that never turned it on was not judged at all. Changed on the lead's decision.)
* The request is the one the job gives the pack (stimulus.request on the tick grid, as the run conditions hold it).
* The log is the one of the whole run, also of a run that gave its DUT a command from outside the pack, whose
  requirements are judged on the part before that command: like CHK-BODY-DIODE, this check reads the FET states and
  the current, not a requirement row (decided by the lead on 2026-12-05; until then it got the part before the
  command).
* The estimate is a capacitor at the terminals that is level with the pack while the charge FET is on. A refused tick
  adds request x tick period / C to its voltage above the pack. A tick in which the scenario asks for a discharge takes
  that much off again (the load takes from the capacitor first), never below zero. A tick with the charge FET on sets
  it to zero.
* FAIL REFUSED_CHARGE_OVER_VOLTAGE when that voltage is above max_fet_voltage_v at any tick; the reason says how long
  after the refusal began the limit is reached. PASS otherwise, also for a run in which no request was refused.
  INCONCLUSIVE MISSING_SIGNAL when the conditions of the run hold no requested current on the tick grid.

What the check does not know: whether the source stops. A motor drive with an overvoltage limit of its own, a brake
resistor and a suppressor diode at the terminals all change what happens, and none of them is in the declaration: the
estimate is the case in which nothing takes the current. The moment of the turn-off (the energy of the inductance in
the path when the FET opens under current) is not estimated either. With the capacitance of a real load the limit is
reached within milliseconds, far below one tick, so the check says whether the limit is reached and how soon, never
how high the voltage goes.

Independence: this module reads a log, the request of the run and a declared limit. It reads nothing of the DUT side
of the platform.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .body_diode import RESIDUAL_A
from .checks import FAIL, INCONCLUSIVE, PASS, CheckResult, SignalLog

KEYS = ("bus_capacitance_f", "max_fet_voltage_v")
BUS_CAPACITANCE_MAX_F = 10.0         # a larger number is no capacitance at the terminals of a pack: microfarads typed as farads
FET_VOLTAGE_MAX_V = 2000.0           # a larger number is no drain-source voltage of a FET of a pack: a typing slip


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if np.isfinite(v) else None


def regeneration_limit(raw) -> Optional[dict]:
    """The declaration of a source that regenerates, checked and in one form: ``{"bus_capacitance_f",
    "max_fet_voltage_v"}`` (module docstring). None for a run that declares none. Raises ValueError that says what is
    wrong."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("regeneration must be a map with bus_capacitance_f and max_fet_voltage_v")
    unknown = sorted(set(raw) - set(KEYS))
    if unknown:
        raise ValueError(f"regeneration has the unknown key {unknown[0]!r} (it has {', '.join(KEYS)})")
    cap = _number(raw.get("bus_capacitance_f"))
    if cap is None or not 0.0 < cap <= BUS_CAPACITANCE_MAX_F:
        raise ValueError(f"regeneration.bus_capacitance_f must be a capacitance above 0 and at most {BUS_CAPACITANCE_MAX_F:g} F "
                         f"(farads: 1000 uF is 0.001), not {raw.get('bus_capacitance_f')!r}")
    volt = _number(raw.get("max_fet_voltage_v"))
    if volt is None or not 0.0 < volt <= FET_VOLTAGE_MAX_V:
        raise ValueError(f"regeneration.max_fet_voltage_v must be a voltage above 0 and at most {FET_VOLTAGE_MAX_V:g} V, "
                         f"not {raw.get('max_fet_voltage_v')!r}")
    return {"bus_capacitance_f": cap, "max_fet_voltage_v": volt}


def request_at_ticks(schedule, t) -> Optional[np.ndarray]:
    """The current the scenario asks of the pack at every time of ``t``, from the schedule of the run conditions
    (``[{"from_s": <start of the level>, "a": <level>}]`` in time order, one entry per change); None when there is no
    schedule or it cannot be read."""
    try:
        start = np.array([float(e["from_s"]) for e in schedule], dtype=float)
        level = np.array([float(e["a"]) for e in schedule], dtype=float)
    except (TypeError, KeyError, ValueError):
        return None
    if not len(start) or not np.all(np.isfinite(start)) or not np.all(np.isfinite(level)) or np.any(np.diff(start) < 0):
        return None
    at = np.clip(np.searchsorted(start, np.asarray(t, dtype=float) + 1e-9, side="right") - 1, 0, len(start) - 1)
    return level[at]


def _stretches(mask: np.ndarray) -> list:
    """The runs of true values of ``mask`` as (first index, last index)."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return [(int(a), int(b) - 1) for a, b in zip(edges[0::2], edges[1::2])]


def _time_text(seconds: float) -> str:
    return f"{seconds * 1000.0:.3g} ms" if seconds < 1.0 else f"{seconds:.3g} s"


def _which_ticks(log: SignalLog, request: np.ndarray, starts_off: bool) -> tuple:
    """(off, connected, req, refused) for the requests of ticks 1 to n - 1 (module docstring, "A request counts from"):
    the charge FET was off for that request, a load could be on the pack, the request itself, and the requests that
    count as refused."""
    n = len(log.t)
    charge_on = np.asarray(log.charge_enable, float)[:-1] > 0.5       # the charge enable in force for the request of tick k
    if starts_off:                                                    # connected once the DUT had one of its FETs on
        connected = np.maximum.accumulate(charge_on | (np.asarray(log.discharge_enable, float)[:-1] > 0.5))
    else:                                                             # the pack is connected from the first tick
        connected = np.ones(n - 1, dtype=bool)
    req = request[1:]
    return ~charge_on, connected, req, connected & ~charge_on & (req > RESIDUAL_A)


def returns_current(levels) -> bool:
    """True when a requested current (its levels in A, + charge) has a discharge part and a charge part: the request of
    a load that also returns current, a drive that brakes. A request that only charges is a charging source, and one
    that only discharges returns nothing. Levels below the residual level are no current."""
    values = [v for v in (_number(x) for x in (levels or [])) if v is not None]
    return any(v > RESIDUAL_A for v in values) and any(v < -RESIDUAL_A for v in values)


def _early_text(early_s: float) -> str:
    return (f"; {early_s:g} s of charge request before the DUT first connected the pack (it starts with its FETs off) "
            "are not judged" if early_s else "")


def refused_charge_use(log: SignalLog, schedule, *, starts_off: bool = False) -> Optional[dict]:
    """What a run shows of charge requests that met an open charge FET, without a limit and without a verdict: for how
    long in all and without a break, the largest refused request and the charge that found no way into the pack. None
    when no request was refused, when the request of the run is not known on the tick grid, or when the run has one
    tick. The ticks are the ones CHK-REFUSED-CHARGE counts (_which_ticks). For the information a run folder keeps when
    the run declares no source that does not stop by itself (bms_core/recovery.py)."""
    n = len(log.t)
    request = request_at_ticks(schedule, log.t) if schedule else None
    if request is None or n < 2:
        return None
    ts = float(log.ts_s)
    _off, connected, req, refused = _which_ticks(log, request, starts_off)
    if not refused.any():
        return None
    spans = _stretches(refused)
    longest = max(spans, key=lambda s: s[1] - s[0])
    peak = int(np.flatnonzero(refused)[np.argmax(req[refused])])
    return {"request_from": "the job", "refused_s": round(float(refused.sum()) * ts, 9),
            "stretches": len(spans), "longest_stretch_s": round((longest[1] - longest[0] + 1) * ts, 9),
            "longest_stretch_from_s": round(float(log.t[longest[0] + 1]), 9),
            "first_time_s": round(float(log.t[spans[0][0] + 1]), 9),
            "peak_refused_a": round(float(req[peak]), 6), "peak_tick": peak + 1,
            "refused_charge_as": round(float(req[refused].sum()) * ts, 6),
            "before_first_connection_s": round(float((~connected & (req > RESIDUAL_A)).sum()) * ts, 9)}


def refused_charge_check(log: SignalLog, schedule, limit: dict, rid: str, *, starts_off: bool = False) -> CheckResult:
    """CHK-REFUSED-CHARGE of a run that declares ``limit`` (regeneration_limit): module docstring. ``schedule`` is the
    requested current of the run as its conditions hold it (RunConditions.current_schedule). ``starts_off``: the run
    declares a pack that starts with its FETs off (pack.initial_fets "off"); such a pack counts as connected from the
    first turn-on of one of its FETs, every other pack from the first tick."""
    cap, v_max = float(limit["bus_capacitance_f"]), float(limit["max_fet_voltage_v"])
    expected = {"bus_capacitance_f": cap, "max_fet_voltage_v": v_max, "charge_at_the_limit_as": round(cap * v_max, 9)}
    n = len(log.t)
    request = request_at_ticks(schedule, log.t) if schedule else None
    if request is None or n < 2:
        return CheckResult("CHK-REFUSED-CHARGE", rid, INCONCLUSIVE, expected=expected, reason_code="MISSING_SIGNAL",
                           reason="the current the scenario asks of the pack on the tick grid (stimulus.request of the job)"
                           if request is None else "the run has one tick: no tick has an enable before it")
    ts = float(log.ts_s)
    off, connected, req, refused = _which_ticks(log, request, starts_off)
    early_s = round(float((~connected & (req > RESIDUAL_A)).sum()) * ts, 9)
    early = _early_text(early_s)
    limit_text = f"limit {v_max:g} V across the open charge FET, {cap * 1e6:g} uF at the terminals"
    if not refused.any():
        return CheckResult("CHK-REFUSED-CHARGE", rid, PASS, expected=expected,
                           measured={"request_from": "the job", "refused_s": 0.0, "before_first_connection_s": early_s},
                           reason_code="OK",
                           reason="no charge request met a charge FET that was off" + early
                                  + f" ({limit_text}; request from the job)")
    # the capacitor at the terminals: its voltage above the pack after every tick, and before the request of the tick
    rise, before, v = np.zeros(n - 1), np.zeros(n - 1), 0.0
    for k in range(n - 1):
        if not off[k] or not connected[k]:
            v = 0.0
        before[k] = v
        if refused[k]:
            v += req[k] * ts / cap
        elif connected[k] and off[k] and req[k] < -RESIDUAL_A:
            v = max(0.0, v + req[k] * ts / cap)
        rise[k] = v
    spans = _stretches(refused)
    peak = int(np.flatnonzero(refused)[np.argmax(req[refused])])
    measured = {"request_from": "the job", "refused_s": round(float(refused.sum()) * ts, 9),
                "longest_stretch_s": round(max(b - a + 1 for a, b in spans) * ts, 9),
                "peak_refused_a": round(float(req[peak]), 6), "peak_tick": peak + 1,
                "refused_charge_as": round(float(req[refused].sum()) * ts, 6), "before_first_connection_s": early_s}
    told = (f"the charge FET was off while the scenario asked to charge: up to {measured['peak_refused_a']:.2f} A for "
            f"{measured['refused_s']:g} s in all, {measured['longest_stretch_s']:g} s without a break "
            f"({measured['refused_charge_as']:g} A s that found no way into the pack)")
    over = np.flatnonzero(rise > v_max * (1.0 + 1e-12))
    if len(over):
        k = int(over[0])                                               # the first tick whose request takes it above the limit
        begin = next(a for a, b in spans if a <= k <= b)
        to_limit = (k - begin) * ts + (v_max - before[k]) * cap / req[k]
        measured.update(first_over_tick=k + 1, first_over_time_s=round(float(log.t[k + 1]), 9),
                        refusal_began_tick=begin + 1, refusal_began_time_s=round(float(log.t[begin + 1]), 9),
                        time_to_limit_s=round(float(to_limit), 9))
        return CheckResult("CHK-REFUSED-CHARGE", rid, FAIL, expected=expected, measured=measured,
                           reason_code="REFUSED_CHARGE_OVER_VOLTAGE",
                           reason=told + f"; a source that does not stop raises the terminals by {v_max:g} V above the pack "
                                  f"{_time_text(to_limit)} after the refusal that began at tick {begin + 1} "
                                  f"({measured['refusal_began_time_s']:g} s)" + early
                                  + f" ({limit_text}; request from the job)")
    measured["max_rise_v"] = round(float(rise.max()), 6)
    return CheckResult("CHK-REFUSED-CHARGE", rid, PASS, expected=expected, measured=measured, reason_code="OK",
                       reason=told + f"; on the declared capacitance that raises the terminals by at most "
                              f"{measured['max_rise_v']:.3g} V above the pack" + early
                              + f" ({limit_text}, not exceeded; request from the job)")
