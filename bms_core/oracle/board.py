"""The current the board of a pack draws from its own cells: what the writer of a job checks and the judge records.

A closed-loop run can declare it (``pack.board_current_a`` of a scenario and of its job, job/1): the electronics of
the pack draw it from the cells while the firmware holds its supply, and it does not pass the FETs
(bms_core/pyengine/board.py; the same rule as ``board_current_a`` of a long run, bms_core/long_run.py). Nothing here
judges it: it is a condition of the run, like the charger.

    board_current_a     one number, A, at or above 0; or a schedule {"t": [...], "i_a": [...]} held from each
                        breakpoint (the board current of a run that goes on can be changed by hand)

What it means for the judge (bms_core/tier_b.py:judge_tier_b_full): with a board current the pack current of the
plant log (``i_pack_a``, what leaves the cells) is no longer the current through the FETs (``i_cmd_a``). A check that
asks whether a FET cut the current, or what passed a body diode, reads the FET path; a check about the cells (the
validity of the cell model, an outcome bound) reads the pack current.

Independence: this module reads declared conditions only. It imports nothing from outside the oracle package.
"""

from __future__ import annotations

import math
from typing import Optional


def _amps(x, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
        raise ValueError(f"{name} must be a number of amperes at or above 0, not {x!r}")
    return float(x)


def board_current(raw):
    """The board current a run declares, checked and in one form: a number (A), or for a schedule ``{"t": [...],
    "i_a": [...]}`` with as many times as currents, the times ascending and not negative. None for a run that
    declares none (``raw`` None).

    Raises ValueError (its text starts with ``board_current_a``) for a current that is no finite number at or above
    0, and for a schedule that is none."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        return _amps(raw, "board_current_a")
    unknown = sorted(str(k) for k in raw if k not in ("t", "i_a"))
    t, values = raw.get("t"), raw.get("i_a")
    if unknown or not isinstance(t, (list, tuple)) or not isinstance(values, (list, tuple)) or not t or len(t) != len(values):
        raise ValueError("board_current_a as a schedule holds the lists t and i_a, of the same length and not empty, and "
                         "nothing else")
    times = []
    for x in t:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
            raise ValueError(f"board_current_a.t must hold times at or above 0, not {x!r}")
        times.append(float(x))
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("board_current_a.t must be ascending")
    return {"t": times, "i_a": [_amps(v, "board_current_a.i_a") for v in values]}


def largest_board_current_a(declared) -> Optional[float]:
    """The largest board current a declaration (board_current) holds, A; None for no declaration."""
    if declared is None:
        return None
    return max(declared["i_a"]) if isinstance(declared, dict) else float(declared)
