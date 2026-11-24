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

``charger_setting`` reads the declaration in one form; ``regeneration_note`` writes the one information line a run
gets when it charges with more current than its load draws and declares no charger.

Independence: this module reads declared conditions only. It imports nothing from outside the oracle package.
"""

from __future__ import annotations

import math
from typing import Optional

KEYS = ("group_voltage_v", "cutoff_a")
#: the voltage of one series group: a number above it is most likely the voltage of a whole pack
GROUP_VOLTAGE_MAX_V = 10.0
RESIDUAL_A = 1e-9


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if math.isfinite(v) else None


def charger_setting(raw) -> Optional[dict]:
    """The charger a run declares, checked and in one form: ``{"group_voltage_v": V}`` and, when the run names one,
    ``"cutoff_a": A``. None for a run that declares none (``raw`` None).

    Raises ValueError (its text starts with ``charger``) for a declaration that is no map, names another key, has no
    ``group_voltage_v``, a ``group_voltage_v`` that is no finite number above 0 and at most GROUP_VOLTAGE_MAX_V (it is
    the voltage of one series group, not of the pack), or a ``cutoff_a`` that is no finite number >= 0."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"charger must be a map with {' and '.join(KEYS)}, not {type(raw).__name__}")
    unknown = sorted(str(k) for k in raw if k not in KEYS)
    if unknown:
        raise ValueError(f"charger names {', '.join(unknown)}; its keys are {' and '.join(KEYS)}")
    if raw.get("group_voltage_v") is None:
        raise ValueError("charger needs group_voltage_v, the voltage setting of the charger per series group in V")
    volts = _number(raw["group_voltage_v"])
    if volts is None or not 0.0 < volts <= GROUP_VOLTAGE_MAX_V:
        raise ValueError(f"charger.group_voltage_v must be a number above 0 and at most {GROUP_VOLTAGE_MAX_V:g} V, not "
                         f"{raw['group_voltage_v']!r}: it is the voltage of one series group, and the charger holds that "
                         f"times the number of groups in series at the pack terminals")
    out = {"group_voltage_v": volts}
    if raw.get("cutoff_a") is not None:
        cutoff = _number(raw["cutoff_a"])
        if cutoff is None or cutoff < 0.0:
            raise ValueError(f"charger.cutoff_a must be a number of amperes >= 0, not {raw['cutoff_a']!r}")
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
