"""A charger with a voltage setting: the charge current of a tick (``stimulus.charger`` of the job, job/1).

Without the key the charge current of a tick is the requested current as it is, a current source. With it, the
positive part of the request is the current setting of a charger that also holds a voltage (CC-CV):

* the voltage setting is ``group_voltage_v`` times the number of series groups, at the pack terminals;
* for the states of the pack at the tick, the terminal voltage is a line in the pack current (Pack.terminal_line:
  every cell is an EMF behind its ohmic resistance). The charger gives the smaller of the request and the current
  at which that line reaches its voltage setting, and never less than 0: it does not discharge the pack;
* the current then passes the charge FET as before: the loop multiplies it by the charge permission of the tick
  before. While that permission is 0 the charger has no pack at its terminals and gives nothing;
* with ``cutoff_a``: once the current of a tick in which the voltage limits it is at or below that value, the charger
  stops and gives nothing, until the request has been 0 and rises again (a new charge).

The current is decided once per tick, from the states at the start of the tick, and held over the tick as every pack
current of this engine is. Within the tick the pack goes on charging, so its terminal voltage ends the tick a little
above the setting (the open-circuit voltage rises by the charge of one tick and the RC voltages move on); the next
tick takes that back. A real charger regulates continuously and has dynamics, a cable and a ripple of its own: none
of that is modelled.

The charger is the surroundings of the pack. Nothing here is judged, and the record of what it did (``facts``,
result.json ``kernel.charger``) is run information.
"""

from __future__ import annotations

import math
from typing import Optional

from .pack import Pack

KEYS = ("group_voltage_v", "cutoff_a")
GROUP_VOLTAGE_MAX_V = 10.0       # one series group; a larger number is most likely the voltage of a pack


class ChargerError(ValueError):
    """A charger declaration this engine cannot use (job content)."""


def _number(x) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    v = float(x)
    return v if math.isfinite(v) else None


class Charger:
    """The charger of one run: its settings, whether it has stopped, and what it did in every tick."""

    def __init__(self, declared, ns: int, ts_s: float):
        if not isinstance(declared, dict):
            raise ChargerError("stimulus.charger must be an object with group_voltage_v (and cutoff_a)")
        unknown = sorted(str(k) for k in declared if k not in KEYS)
        if unknown:
            raise ChargerError(f"stimulus.charger names {', '.join(unknown)}; its keys are {' and '.join(KEYS)}")
        volts = _number(declared.get("group_voltage_v"))
        if volts is None or not 0.0 < volts <= GROUP_VOLTAGE_MAX_V:
            raise ChargerError(f"stimulus.charger.group_voltage_v must be a number above 0 and at most "
                               f"{GROUP_VOLTAGE_MAX_V:g} V (the voltage of one series group)")
        cutoff = None
        if declared.get("cutoff_a") is not None:
            cutoff = _number(declared["cutoff_a"])
            if cutoff is None or cutoff < 0.0:
                raise ChargerError("stimulus.charger.cutoff_a must be a number of amperes >= 0")
        self.group_voltage_v = volts
        self.voltage_v = volts * int(ns)
        self.cutoff_a = cutoff
        self.ts_s = float(ts_s)
        self.stopped = False
        self.ticks = {"current_limited": 0, "voltage_limited": 0, "stopped": 0, "charge_fet_off": 0}
        self.first_voltage_limited_tick: Optional[int] = None
        self.stopped_at_ticks: list[int] = []

    def current(self, request_a: float, pack: Pack, connected: bool, tick: int) -> float:
        """The current the charger gives in this tick (A, >= 0), before the charge FET: 0 unless ``request_a`` is
        above 0 and ``connected`` (the charge permission of the tick before) lets a current in."""
        if not request_a > 0.0:
            self.stopped = False                # no charge is asked for: one that follows is a new charge
            return 0.0
        if self.stopped:
            self.ticks["stopped"] += 1
            return 0.0
        if not connected:
            self.ticks["charge_fet_off"] += 1   # no pack at the terminals of the charger
            return 0.0
        at_zero_v, ohm = pack.terminal_line()
        if not (math.isfinite(at_zero_v) and math.isfinite(ohm) and ohm > 0.0):
            raise ChargerError("the pack has no ohmic resistance at this state: the current of a charger that holds a "
                               "voltage is not defined")
        at_setting_a = (self.voltage_v - at_zero_v) / ohm
        if at_setting_a >= request_a:
            self.ticks["current_limited"] += 1
            return float(request_a)
        if self.first_voltage_limited_tick is None:
            self.first_voltage_limited_tick = int(tick)
        given = max(at_setting_a, 0.0)
        if self.cutoff_a is not None and given <= self.cutoff_a:
            self.stopped = True
            self.stopped_at_ticks.append(int(tick))
            self.ticks["stopped"] += 1
            return 0.0
        self.ticks["voltage_limited"] += 1
        return given

    def facts(self) -> dict:
        """result.json ``kernel.charger``: the settings and what the charger did, tick by tick counted."""
        first = self.first_voltage_limited_tick
        return {"model": "cc_cv_per_tick", "group_voltage_v": self.group_voltage_v, "voltage_v": self.voltage_v,
                "cutoff_a": self.cutoff_a, "ticks": dict(self.ticks),
                "first_voltage_limited_s": None if first is None else round(first * self.ts_s, 9),
                "stopped_at_s": [round(k * self.ts_s, 9) for k in self.stopped_at_ticks]}
