"""The current the board of a pack draws from its own cells (``pack.board_current_a`` of the job, job/1).

The electronics of a pack (the MCU, its regulator, the gauge) are supplied by the cells and go on drawing a small
current whatever the FETs do. That is what empties a pack nobody uses, and what the low-voltage cut of a firmware is
for: after an under-voltage trip has opened the discharge FET the board still draws, the cells fall on, and the
firmware lets go of its supply before they are harmed. A long run has had this current from the start
(``board_current_a`` of bms_core/long_run.py); with the key a closed-loop run has it too, by the same rule:

* the board current is drawn from the cells while the firmware holds its supply: the supply hold the firmware reported
  in the tick before (telemetry ``fw_supply_hold``; a firmware without the telemetry entry, or one that does not
  report the value, holds its supply always). It holds in the first tick;
* it does not pass the FETs. The current of the FET path of a tick is what the request and the enables of the tick
  before give, as without the key; the pack current, what leaves the cells, is that current less the board current;
* the firmware is given the pack current, as in a long run.

plant.csv keeps its columns: ``i_pack_a`` is the pack current and ``i_cmd_a`` the current of the FET path, so the two
can be told apart. Without the key both hold the same number, as before, and nothing of a run changes.

The declaration is one number (A, at or above 0), or a schedule ``{"t": [...], "i_a": [...]}`` that is held from each
breakpoint to the next as every profile of a job (the board current of a run that goes on can be changed by hand, and
such a run is recorded with the schedule). The MATLAB engine does not model it and is not given such a job
(bms_core/tier_b.py:engine_refusal).
"""

from __future__ import annotations

import math

import numpy as np

from .grid import hold_profile

NONE_BELOW = -1.0e29             # a telemetry value below this is "not given" (loop.NONE_BELOW)


class BoardError(ValueError):
    """A board current this engine cannot use (job content)."""


def _amps(x, name: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
        raise BoardError(f"{name} must be a number of amperes at or above 0, not {x!r}")
    return float(x)


def board_profile(declared, tgrid: np.ndarray) -> np.ndarray:
    """The board current of every tick of the grid, A (>= 0), from ``pack.board_current_a``: one number, or a schedule
    {"t", "i_a"} held from each breakpoint."""
    if isinstance(declared, dict):
        unknown = sorted(str(k) for k in declared if k not in ("t", "i_a"))
        if unknown or not isinstance(declared.get("t"), (list, tuple)) or not isinstance(declared.get("i_a"), (list, tuple)):
            raise BoardError("pack.board_current_a as a schedule holds the lists t and i_a, and nothing else")
        values = [_amps(v, "pack.board_current_a.i_a") for v in declared["i_a"]]
        try:
            return hold_profile([float(x) for x in declared["t"]], values, tgrid)
        except (TypeError, ValueError) as e:
            raise BoardError(f"pack.board_current_a: {e}") from None
    return np.full(tgrid.shape, _amps(declared, "pack.board_current_a"))


def holds_supply(reported) -> bool:
    """Whether a firmware that reported ``reported`` as its supply hold (telemetry) holds its supply: it does unless it
    reports 0. A value that is not given is a firmware that holds it."""
    return True if reported is None or reported < NONE_BELOW else float(reported) != 0.0
