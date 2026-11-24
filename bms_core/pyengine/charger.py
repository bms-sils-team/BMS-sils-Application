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

A charger can be there for a part of the run only (``from_s`` and ``until_s``, fourth addition to job/1 of
2026-11-24), and a run can have several, one after the other: ``ChargerSchedule`` holds them by tick. In a tick without
a charger the charge request is a current source, as in a job without the key.

The charger is the surroundings of the pack. Nothing here is judged, and the record of what it did (``facts``,
result.json ``kernel.charger``) is run information.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from .pack import Pack

KEYS = ("group_voltage_v", "cutoff_a")
WINDOW_KEYS = ("from_s", "until_s")     # a charger that is there for a part of the run (ChargerSchedule)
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

    def __init__(self, declared, ns: int, ts_s: float, name: str = "stimulus.charger"):
        if not isinstance(declared, dict):
            raise ChargerError(f"{name} must be an object with group_voltage_v (and cutoff_a)")
        unknown = sorted(str(k) for k in declared if k not in KEYS)
        if unknown:
            raise ChargerError(f"{name} names {', '.join(unknown)}; its keys are {' and '.join(KEYS)}, and "
                               f"{' and '.join(WINDOW_KEYS)} for a charger that is there for a part of the run")
        volts = _number(declared.get("group_voltage_v"))
        if volts is None or not 0.0 < volts <= GROUP_VOLTAGE_MAX_V:
            raise ChargerError(f"{name}.group_voltage_v must be a number above 0 and at most "
                               f"{GROUP_VOLTAGE_MAX_V:g} V (the voltage of one series group)")
        cutoff = None
        if declared.get("cutoff_a") is not None:
            cutoff = _number(declared["cutoff_a"])
            if cutoff is None or cutoff < 0.0:
                raise ChargerError(f"{name}.cutoff_a must be a number of amperes >= 0")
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


class ChargerSchedule:
    """The chargers of one run by tick (fourth addition to job/1 of 2026-11-24): ``stimulus.charger`` is one object for
    the whole run, one object with ``from_s`` / ``until_s`` for a part of it, or a list of such objects in the order
    of time. A charger is there in the ticks whose time on the grid of the run is at or after ``from_s`` (0 without it)
    and before ``until_s`` (the end of the run without it): the hold of every profile of a job, so that a breakpoint of
    the request and a charger with the same time fall on the same tick. Each charger is a Charger of its own (one that
    comes later starts a new charge), and in a tick without one the charge request is a current source, as in a job
    without the key.

    ``change`` is for a run in pieces whose source is changed while it goes on (bms_core/pyengine/loop.py): from a
    tick on, the charger that was there ends and, when one is given, a new one begins."""

    def __init__(self, declared, ns: int, ts_s: float, tgrid):
        self.ns, self.ts_s = int(ns), float(ts_s)
        self.tgrid = np.asarray(tgrid, dtype=float)
        self.ticks = int(self.tgrid.size)
        self.windows: list = []                 # [first tick, the tick after its last one, Charger]
        self.by_tick: list = [None] * self.ticks
        #: one charger from the first to the last tick, declared without an end: its facts keep the form they had
        self.whole_run = False
        if declared is None:
            return
        in_list = isinstance(declared, (list, tuple))
        entries = list(declared) if in_list else [declared]
        if not entries:
            raise ChargerError("stimulus.charger is an empty list: a job without a charger has no such key")
        end_before: Optional[float] = 0.0
        for k, entry in enumerate(entries):
            name = f"stimulus.charger[{k}]" if in_list else "stimulus.charger"
            if not isinstance(entry, dict):
                raise ChargerError(f"{name} must be an object with group_voltage_v (and cutoff_a, from_s, until_s); "
                                   f"stimulus.charger is one such object or a list of them")
            charger = Charger({key: v for key, v in entry.items() if key not in WINDOW_KEYS}, ns, ts_s, name=name)
            start_s = 0.0 if entry.get("from_s") is None else self._seconds(entry["from_s"], f"{name}.from_s")
            if end_before is None or start_s < end_before - 1e-9:
                raise ChargerError(f"{name} starts before the charger in front of it has ended: the chargers of a run come "
                                   f"one after the other, and only the last one may go on to the end")
            end_before, end = None, self.ticks
            if entry.get("until_s") is not None:
                end_before = self._seconds(entry["until_s"], f"{name}.until_s")
                if not end_before > start_s:
                    raise ChargerError(f"{name}.until_s must be after its start at {start_s:g} s")
                end = self._first_tick(end_before)
            self._add(self._first_tick(start_s), end, charger)
        self.whole_run = len(entries) == 1 and len(self.windows) == 1 and self.windows[0][:2] == [0, self.ticks] \
            and entries[0].get("until_s") is None

    @staticmethod
    def _seconds(value, name: str) -> float:
        seconds = _number(value)
        if seconds is None or seconds < 0.0:
            raise ChargerError(f"{name} must be a number of seconds >= 0")
        return seconds

    def _first_tick(self, seconds: float) -> int:
        """The first tick whose time on the grid is at or after ``seconds`` (the hold of a profile, grid.hold_profile)."""
        return int(np.searchsorted(self.tgrid, seconds, side="left"))

    def _add(self, start: int, end: int, charger: Charger) -> None:
        end = min(end, self.ticks)
        if end <= start:
            return                              # no tick of the run lies in its time
        self.windows.append([start, end, charger])
        self.by_tick[start:end] = [charger] * (end - start)

    def change(self, tick: int, declared=None) -> None:
        """From ``tick`` on: the charger that was there ends, chargers that would have begun later never do, and with
        ``declared`` ({"group_voltage_v", "cutoff_a"}) a new charger begins."""
        tick = int(tick)
        new = None if declared is None else Charger(declared, self.ns, self.ts_s)
        self.whole_run = False
        self.windows = [w for w in self.windows if w[0] < tick]
        for w in self.windows:
            w[1] = min(w[1], tick)
        self.by_tick[tick:] = [None] * max(0, self.ticks - tick)
        if new is not None:
            self._add(tick, self.ticks, new)

    def facts(self) -> dict:
        """result.json ``kernel.charger``: the facts of the one charger of a run that has it from its first to its last
        tick, as before; for chargers that come and go the list of them, each with the time of its first tick
        (``from_s``) and of the first tick after it (``until_s``; None: it was there to the end)."""
        if self.whole_run:
            return self.windows[0][2].facts()
        return {"model": "cc_cv_per_tick",
                "chargers": [{"from_s": round(a * self.ts_s, 9), "until_s": None if b >= self.ticks else round(b * self.ts_s, 9),
                              **{k: v for k, v in c.facts().items() if k != "model"}} for a, b, c in self.windows]}
