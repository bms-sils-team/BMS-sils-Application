"""The charger a closed-loop run declares: what the writer of a job checks and the judge records.

Until 2026-11-24 the charge current of a closed-loop run was the requested current as it is: a current source without
a voltage limit. A run can now declare a charger with a voltage setting (``stimulus.charger`` of a scenario and of its
job, job/1): the positive part of the requested current is then the current setting of a charger that also holds a
voltage, constant current first and constant voltage after (CC-CV). The engine makes the current
(bms_core/pyengine/charger.py; the MATLAB engine does not model it and such a job is not given to it,
bms_core/tier_b.py). Nothing here judges it: a charger is the surroundings of the pack, not the DUT.

    group_voltage_v   the voltage setting per series group, V: the charger holds group_voltage_v x Ns at the pack
                      terminals (4.2 for a cell that is charged to 4.2 V)
    cutoff_a          optional, A: once the current of the charger in its voltage-limited phase is at or below this
                      value the charger stops, until the request has been 0 and rises again (a new charge). Without
                      it the charger goes on holding its voltage

    from_s, until_s   optional, s (fourth addition of 2026-11-24): the charger is there from ``from_s`` (0 without it)
                      until ``until_s`` (the end of the run without it). The declaration is then one such object or
                      a list of them in the order of time: the source of a run can be changed while it goes on
                      (bms_core/scenarios.py:with_source_changes), and a charger that was connected for a part of
                      the run is recorded with its time. Outside these times a charge request is a current source

``charger_setting`` reads the declaration in one form; ``regeneration_note`` writes the one information line a run
gets when it charges with more current than its load draws and declares no charger.

Independence: this module reads declared conditions only. It imports nothing from outside the oracle package.
"""

from __future__ import annotations

import math
from typing import Optional

KEYS = ("group_voltage_v", "cutoff_a")
#: the two keys of a charger that is there for a part of the run only (fourth addition to job/1 of 2026-11-24)
WINDOW_KEYS = ("from_s", "until_s")
#: the voltage of one series group: a number above it is most likely the voltage of a whole pack
GROUP_VOLTAGE_MAX_V = 10.0
RESIDUAL_A = 1e-9


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def charger_setting(raw):
    """The charger a run declares, checked and in one form. None for a run that declares none (``raw`` None).

    * One charger for the whole run: ``{"group_voltage_v": V}`` and, when the run names one, ``"cutoff_a": A``.
    * Chargers that are there for a part of the run (fourth addition to job/1 of 2026-11-24: an object with ``from_s``
      or ``until_s``, or a list of objects): a list in the order of time, each entry with ``group_voltage_v``, its
      ``cutoff_a`` when it names one, ``from_s`` (0 when it names none) and ``until_s`` when it ends before the run
      does. Outside these times a charge request is a current source, as in a run without a charger.

    Raises ValueError (its text starts with ``charger``) for a declaration that is no map and no list of maps, names
    another key, has no ``group_voltage_v``, a ``group_voltage_v`` that is no finite number above 0 and at most
    GROUP_VOLTAGE_MAX_V (it is the voltage of one series group, not of the pack), a ``cutoff_a`` that is no finite
    number >= 0, a time that is no finite number >= 0, an end that is not after its start, an empty list, and chargers
    that are not in the order of time or overlap."""
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        if not raw:
            raise ValueError("charger is an empty list: a run without a charger has no such key")
        return _one_form(_windows(list(raw), in_list=True))
    if isinstance(raw, dict) and any(k in raw for k in WINDOW_KEYS):
        return _one_form(_windows([raw], in_list=False))
    return _one(raw, KEYS)


def _one_form(windows: list):
    """One charger from the start to the end of the run is the charger of the whole run, whatever way it was written:
    the form without a time, which is the one a job had before chargers could come and go."""
    if len(windows) == 1 and windows[0]["from_s"] == 0.0 and "until_s" not in windows[0]:
        return {k: v for k, v in windows[0].items() if k != "from_s"}
    return windows


def _windows(entries: list, in_list: bool) -> list:
    """The chargers of a run that come and go, each checked (``charger_setting``)."""
    out, end_before = [], 0.0
    for k, entry in enumerate(entries):
        name = f"charger[{k}]" if in_list else "charger"
        one = _one(entry, KEYS + WINDOW_KEYS, name)
        start = 0.0 if entry.get("from_s") is None else _number(entry["from_s"])
        if start is None or start < 0.0:
            raise ValueError(f"{name}.from_s must be a number of seconds >= 0, not {entry.get('from_s')!r}")
        if end_before is None or start < end_before - 1e-9:
            raise ValueError(f"{name} starts at {start:g} s, before the charger in front of it has ended: the chargers of "
                             f"a run come one after the other, and only the last one may go on to the end")
        one["from_s"] = start
        end_before = None
        if entry.get("until_s") is not None:
            end = _number(entry["until_s"])
            if end is None or not end > start:
                raise ValueError(f"{name}.until_s must be a number of seconds after its start at {start:g} s, not "
                                 f"{entry['until_s']!r}")
            one["until_s"] = end_before = end
        out.append(one)
    return out


def _one(raw, keys: tuple, name: str = "charger") -> dict:
    """One charger of a declaration: its voltage setting and its cut-off current, checked."""
    if not isinstance(raw, dict):
        raise ValueError(f"{name} must be a map with {' and '.join(KEYS)}, not {type(raw).__name__}")
    unknown = sorted(str(k) for k in raw if k not in keys)
    if unknown:
        raise ValueError(f"{name} names {', '.join(unknown)}; its keys are {' and '.join(KEYS)}, and "
                         f"{' and '.join(WINDOW_KEYS)} for a charger that is there for a part of the run")
    if raw.get("group_voltage_v") is None:
        raise ValueError(f"{name} needs group_voltage_v, the voltage setting of the charger per series group in V")
    volts = _number(raw["group_voltage_v"])
    if volts is None or not 0.0 < volts <= GROUP_VOLTAGE_MAX_V:
        raise ValueError(f"{name}.group_voltage_v must be a number above 0 and at most {GROUP_VOLTAGE_MAX_V:g} V, not "
                         f"{raw['group_voltage_v']!r}: it is the voltage of one series group, and the charger holds that "
                         f"times the number of groups in series at the pack terminals")
    out = {"group_voltage_v": volts}
    if raw.get("cutoff_a") is not None:
        cutoff = _number(raw["cutoff_a"])
        if cutoff is None or cutoff < 0.0:
            raise ValueError(f"{name}.cutoff_a must be a number of amperes >= 0, not {raw['cutoff_a']!r}")
        out["cutoff_a"] = cutoff
    return out


def regeneration_ratio(levels) -> Optional[float]:
    """The largest charge current of the requested levels (A, + charge) over the largest discharge current: None
    when no level charges, infinity when one charges and none discharges."""
    try:
        values = [float(v) for v in (levels or [])]
    except (TypeError, ValueError):
        return None
    charge = max((v for v in values if v > RESIDUAL_A), default=0.0)
    if charge <= 0.0:
        return None
    discharge = max((-v for v in values if v < -RESIDUAL_A), default=0.0)
    return math.inf if discharge <= 0.0 else charge / discharge


def regeneration_note(levels, charger: Optional[dict]) -> Optional[str]:
    """One information line for the conditions of a run whose request both discharges and charges, charges with more
    current than it discharges with, and declares no charger: a load that regenerates returns at most the current it
    draws, so such a charge current is more than a load alone gives back. None for every other run: a run with a
    charger (the charge current is the charger's), a run that only charges or only discharges, and a load whose charge
    current stays within its discharge current. It is information: no check reads it and no verdict changes."""
    if charger:
        return None
    ratio = regeneration_ratio(levels)
    if ratio is None or math.isinf(ratio) or ratio <= 1.0 + 1e-9:
        return None
    values = [float(v) for v in levels]
    charge, discharge = max(values), -min(values)
    return (f"the request charges with up to {charge:g} A and discharges with up to {discharge:g} A, and the run declares "
            f"no charger: a load that regenerates returns at most the current it draws, so {charge:g} A is more than "
            f"this load alone gives back (ratio {ratio:.3g}). The pack model takes the requested current as it is")
