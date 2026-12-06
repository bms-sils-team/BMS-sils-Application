"""The body diodes of a back-to-back FET pair: a limit that a run declares, judged on the current of the run.

A pack whose charge FET and discharge FET sit in series, back to back, has a state that no row of the requirement set
describes: one FET is off, the other one is on, and a current flows in the direction the open FET does not block.
That current passes the open FET through its body diode. After an overvoltage trip the charge FET is off and the pack
still discharges: the discharge current passes the body diode of the charge FET until the charge FET is turned on
again, which a pack does only when the cell voltage has come down to the recovery level. The diode drops its forward
voltage, far more than the channel of a FET that is on, so it heats: P = forward voltage x current. Whether that is
within what the FET takes depends on the FET, and its data sheet says it (source-drain diode: forward voltage; the
power the package dissipates). A pack whose FETs are not back to back has no such state, so a run declares the limit
or it is not judged at all:

    pack.body_diode
        forward_voltage_v   forward voltage of the body diode [V], from the data sheet of the FET
        max_power_w         the largest power a body diode may dissipate [W], the person's limit from that data sheet
        for_s               optional: for how long the power may be above the limit [s] (default 0: for no tick)

The declaration is a statement of the person who makes it, like the start condition of the FETs and the response
rules of the pack. It is recorded with the conditions of the run.

Judging (body_diode_check): one CHK-BODY-DIODE for a closed-loop run that declares the limit.

* The current of tick k flowed with the enables the DUT gave in tick k - 1: the plant applies an enable from the tick
  after the one that gave it. So tick k counts as "through a body diode" when exactly one enable of tick k - 1 was on
  and the pack current of tick k has the direction the other FET would block when both were off: a discharge current
  with the charge FET off, a charge current with the discharge FET off. The first tick has no tick before it and is
  not judged.
* The current is that of the plant log at the tick (its last sample at or before the tick), the current that really
  flowed. Without a plant log it is the pack current the DUT got, and the reason says so.
* The power of such a tick is forward_voltage_v times the size of the current. FAIL BODY_DIODE_OVER_LIMIT when it is
  above max_power_w on consecutive ticks that span more than for_s; PASS otherwise, also for a run in which no
  current ever passed a body diode. INCONCLUSIVE MISSING_SIGNAL when the logs hold no pack current.
* The logs are those of the whole run. A run that gave its DUT a command from outside the pack (a charger told to the
  firmware, a shutdown request) has its requirements judged on the part before that command (bms_core/tier_b.py,
  CHK-COMMAND-RESPONSE), but a current through a body diode heats the FET whatever the pack was told, so the judge
  hands this check the logs to the end (decided by the lead on 2026-12-05; until then it got the part before the
  command, and a run whose diode went over its limit only after the command was PASS).

What the check does not know: the pack model has no diode, so the forward voltage is the declared number, constant
over current and temperature; no heat of a FET is simulated, so the limit is a power, not a temperature; and the
voltage at the load is not lowered by the diode. The check says how much current passed a body diode and for how
long. That is what a person needs to choose a recovery level or a FET.

A run that declares no limit is not judged, and a current passes its body diodes all the same. ``body_diode_use``
gives the same reading as information for every run, with or without a declaration (which FET, for how long in all
and without a break, how much current); bms_core/recovery.py writes it next to the logs of a run. It is no check.

Independence: this module reads logs and a declared limit. It reads nothing of the DUT side of the platform.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .checks import FAIL, INCONCLUSIVE, PASS, CheckResult, SignalLog

KEYS = ("forward_voltage_v", "max_power_w", "for_s")
#: how the charge FET and the discharge FET of a pack are arranged (``pack.fet_arrangement`` of a job): "series", the
#: two back to back in one path, where the body diode of the FET that is off carries the current the other one lets
#: through; "parallel", a charge path and a discharge path of their own, where no body diode carries the pack current.
#: A run that says nothing is read as it was before the key existed: its diodes are named, and judged when it declares
#: their limit
FET_ARRANGEMENTS = ("series", "parallel")
FORWARD_VOLTAGE_MAX_V = 5.0          # a larger number is not the forward voltage of a silicon body diode: a typing slip
RESIDUAL_A = 0.005                   # a current below this is no current (the picture of the run uses the same level)


def fet_arrangement(raw) -> Optional[str]:
    """The FET arrangement a run declares (``pack.fet_arrangement``), checked: "series" or "parallel"; None for a run
    that declares none. Raises ValueError that says what is wrong."""
    if raw is None:
        return None
    if not isinstance(raw, str) or raw not in FET_ARRANGEMENTS:
        raise ValueError(f"fet_arrangement must be one of {', '.join(FET_ARRANGEMENTS)}, not {raw!r}")
    return raw


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if np.isfinite(v) else None


def body_diode_limit(raw) -> Optional[dict]:
    """The body diode limit a run declares, checked and in one form: ``{"forward_voltage_v", "max_power_w",
    "for_s"}`` (module docstring). None for a run that declares none. Raises ValueError that says what is wrong."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("body_diode must be a map with forward_voltage_v and max_power_w")
    unknown = sorted(set(raw) - set(KEYS))
    if unknown:
        raise ValueError(f"body_diode has the unknown key {unknown[0]!r} (it has {', '.join(KEYS)})")
    forward = _number(raw.get("forward_voltage_v"))
    if forward is None or not 0.0 < forward <= FORWARD_VOLTAGE_MAX_V:
        raise ValueError(f"body_diode.forward_voltage_v must be a voltage above 0 and at most {FORWARD_VOLTAGE_MAX_V:g} V, "
                         f"not {raw.get('forward_voltage_v')!r}")
    power = _number(raw.get("max_power_w"))
    if power is None or not power > 0.0:
        raise ValueError(f"body_diode.max_power_w must be a power above 0 W, not {raw.get('max_power_w')!r}")
    for_s = 0.0 if raw.get("for_s") is None else _number(raw.get("for_s"))
    if for_s is None or for_s < 0.0:
        raise ValueError(f"body_diode.for_s must be a number of seconds >= 0, not {raw.get('for_s')!r}")
    return {"forward_voltage_v": forward, "max_power_w": power, "for_s": for_s}


def _current_at_ticks(log: SignalLog, plant: Optional[dict]) -> tuple:
    """(pack current at every tick, where it comes from); (None, "") when no log holds it."""
    if isinstance(plant, dict) and "i_pack_a" in plant and "t" in plant and len(plant["t"]):
        at = np.clip(np.searchsorted(np.asarray(plant["t"], float), np.asarray(log.t, float) + 1e-9, side="right") - 1,
                     0, len(plant["t"]) - 1)
        return np.asarray(plant["i_pack_a"], float)[at], "the plant log"
    seen = (log.signals or {}).get("pack_current_a")
    if seen is not None and len(seen) == len(log.t):
        return np.asarray(seen, float), "the pack current the DUT got (the run has no plant log)"
    return None, ""


def _stretches(mask: np.ndarray) -> list:
    """The runs of true values of ``mask`` as (first tick, last tick)."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return [(int(a), int(b) - 1) for a, b in zip(edges[0::2], edges[1::2])]


def body_diode_use(log: SignalLog, plant: Optional[dict], limit: Optional[dict] = None) -> Optional[dict]:
    """What passed the body diodes of a run, as information for a person: no verdict, no check, also for a run that
    declares no diode (2026-11-24).

    The reading is the one of body_diode_check (module docstring): tick k counts when exactly one enable of tick k - 1
    was on and the current of tick k has the direction the other FET would block; the current is that of the plant log,
    else the pack current the DUT got; a current below RESIDUAL_A is none. Returns ``{"current_from", "declared",
    "by_fet": {fet: entry}}`` with an entry only for a FET whose diode carried a current, or None when none did (or
    the logs hold no pack current, or the run has one tick). An entry: ``conducting_s`` (in all), ``stretches``,
    ``longest_stretch_s`` and ``longest_stretch_from_s`` (when the longest time without a break began),
    ``first_time_s``, ``peak_current_a`` with ``peak_tick``, ``mean_current_a``; with ``limit`` (body_diode_limit) also
    ``peak_power_w``, ``heat_j`` (forward voltage times current, summed over the ticks), ``over_limit_s``,
    ``longest_over_limit_s`` and ``limit_exceeded`` (above the limit as the check counts it: on consecutive ticks that
    span more than ``for_s``), and ``tripped_while``: the protection flags of the log that were set in a tick whose
    enables left the diode to carry the current (empty when none was: the log then does not say why the FET was off).
    The entry of a run without a limit is the one it was. The
    values it shares with the check are worked out the same way and equal those of CHK-BODY-DIODE."""
    current, source = _current_at_ticks(log, plant)
    n = len(log.t)
    if current is None or n < 2:
        return None
    ts = float(log.ts_s)
    charge = np.asarray(log.charge_enable, float)[:-1] > 0.5
    discharge = np.asarray(log.discharge_enable, float)[:-1] > 0.5
    i = current[1:]
    through = {"charge": ~charge & discharge & (i < -RESIDUAL_A), "discharge": charge & ~discharge & (i > RESIDUAL_A)}
    forward = None if limit is None else float(limit["forward_voltage_v"])
    by_fet = {}
    for fet, mask in through.items():
        if not mask.any():
            continue
        spans = _stretches(mask)
        longest = max(spans, key=lambda s: (s[1] - s[0], -s[0]))              # the first of the longest
        peak = int(np.flatnonzero(mask)[np.argmax(np.abs(i[mask]))])
        entry = {"conducting_s": round(float(mask.sum()) * ts, 9), "stretches": len(spans),
                 "longest_stretch_s": round((longest[1] - longest[0] + 1) * ts, 9),
                 "longest_stretch_from_s": round(float(log.t[longest[0] + 1]), 9),
                 "first_time_s": round(float(log.t[spans[0][0] + 1]), 9),
                 "peak_current_a": round(float(abs(i[peak])), 6), "peak_tick": peak + 1,
                 "mean_current_a": round(float(np.mean(np.abs(i[mask]))), 6)}
        if forward is not None:
            power = forward * np.abs(i)
            # the protection flags that were set in a tick whose enables left this diode to carry the current
            entry["tripped_while"] = [ch for ch, flag in log.tripped.items() if np.any(np.asarray(flag)[:-1][mask] == 1)]
            entry.update(peak_power_w=round(float(power[peak]), 6), heat_j=round(float(np.sum(power[mask])) * ts, 6),
                         over_limit_s=round(float((mask & (power > float(limit["max_power_w"]))).sum()) * ts, 9))
            # above the limit as body_diode_check counts it: consecutive ticks that span more than for_s
            over = [(b - a + 1) * ts for a, b in _stretches(mask & (power > float(limit["max_power_w"])))]
            entry.update(longest_over_limit_s=round(max(over, default=0.0), 9),
                         limit_exceeded=bool(any(span > float(limit.get("for_s") or 0.0) + 1e-9 for span in over)))
        by_fet[fet] = entry
    if not by_fet:
        return None
    return {"current_from": source,
            "declared": None if limit is None else {k: float(limit[k]) for k in KEYS if limit.get(k) is not None},
            "by_fet": by_fet}


def body_diode_check(log: SignalLog, plant: Optional[dict], limit: dict, rid: str) -> CheckResult:
    """CHK-BODY-DIODE of a run that declares ``limit`` (body_diode_limit): module docstring."""
    forward, power_max, for_s = float(limit["forward_voltage_v"]), float(limit["max_power_w"]), float(limit.get("for_s") or 0.0)
    expected = {"forward_voltage_v": forward, "max_power_w": power_max, "for_s": for_s,
                "current_at_the_limit_a": round(power_max / forward, 6)}
    current, source = _current_at_ticks(log, plant)
    n = len(log.t)
    if current is None or n < 2:
        return CheckResult("CHK-BODY-DIODE", rid, INCONCLUSIVE, expected=expected, reason_code="MISSING_SIGNAL",
                           reason="pack current" if current is None else "the run has one tick: no tick has an enable before it")
    ts = float(log.ts_s)
    charge = np.asarray(log.charge_enable, float)[:-1] > 0.5          # the enables in force for the current of tick k
    discharge = np.asarray(log.discharge_enable, float)[:-1] > 0.5
    i = current[1:]
    through = {"charge": ~charge & discharge & (i < -RESIDUAL_A),     # the pack discharges through the diode of the charge FET
               "discharge": charge & ~discharge & (i > RESIDUAL_A)}   # it is charged through the diode of the discharge FET
    power = forward * np.abs(i)
    measured, worst = {"current_from": source, "by_fet": {}}, None
    for fet, mask in through.items():
        if not mask.any():
            measured["by_fet"][fet] = {"conducting_s": 0.0}
            continue
        spans = _stretches(mask)
        peak = int(np.flatnonzero(mask)[np.argmax(np.abs(i[mask]))])
        over = [(a, b) for a, b in _stretches(mask & (power > power_max)) if (b - a + 1) * ts > for_s + 1e-9]
        entry = {"conducting_s": round(float(mask.sum()) * ts, 9),
                 "longest_stretch_s": round(max(b - a + 1 for a, b in spans) * ts, 9),
                 "peak_current_a": round(float(abs(i[peak])), 6), "peak_power_w": round(float(power[peak]), 6),
                 "peak_tick": peak + 1, "mean_current_a": round(float(np.mean(np.abs(i[mask]))), 6),
                 "over_limit_s": round(float((mask & (power > power_max)).sum()) * ts, 9)}
        if over:
            a, b = over[0]
            entry.update(first_over_tick=a + 1, first_over_time_s=round(float(log.t[a + 1]), 9),
                         first_over_stretch_s=round((b - a + 1) * ts, 9))
            if worst is None or entry["peak_power_w"] > measured["by_fet"][worst]["peak_power_w"]:
                worst = fet
        measured["by_fet"][fet] = entry
    told = []
    for fet, other, flow in (("charge", "discharge", "discharged"), ("discharge", "charge", "was charged")):
        e = measured["by_fet"][fet]
        if not e["conducting_s"]:
            continue
        text = (f"the {fet} FET was off and the {other} FET on while the pack {flow}: its body diode carried up to "
                f"{e['peak_current_a']:.2f} A ({e['peak_power_w']:.2f} W at {forward:g} V) for {e['conducting_s']:g} s in all, "
                f"{e['longest_stretch_s']:g} s without a break")
        if "first_over_tick" in e:
            text += (f"; above the declared {power_max:g} W for {e['first_over_stretch_s']:g} s from tick "
                     f"{e['first_over_tick']} ({e['first_over_time_s']:g} s), {e['over_limit_s']:g} s in all")
        told.append(text)
    limit_text = f"limit {power_max:g} W" + (f" for longer than {for_s:g} s" if for_s > 0 else "")
    if worst is not None:
        return CheckResult("CHK-BODY-DIODE", rid, FAIL, expected=expected, measured=measured, reason_code="BODY_DIODE_OVER_LIMIT",
                           reason="; ".join(told) + f" ({limit_text}; current from {source})")
    if told:
        return CheckResult("CHK-BODY-DIODE", rid, PASS, expected=expected, measured=measured, reason_code="OK",
                           reason="; ".join(told) + f" ({limit_text}, not exceeded; current from {source})")
    return CheckResult("CHK-BODY-DIODE", rid, PASS, expected=expected, measured=measured, reason_code="OK",
                       reason=f"no current passed a body diode: no tick had one FET off, the other on and a current in the "
                              f"direction the open FET does not block ({limit_text}; current from {source})")
