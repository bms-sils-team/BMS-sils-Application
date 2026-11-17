"""A closed-loop run in pieces: the options, the stop request and the rows it writes while it runs.

bms_engine.run_job takes a third argument for this (engine/+bms_engine/run_job.m). The simulation is then paused
after every piece, the ticks of the piece are appended to ``live.csv`` in the run folder, and the file
``stop.request`` in that folder ends the run at the end of the piece in which it appears. Such a run is the
simulation of the job and nothing else: its signals.csv and plant.csv are, byte for byte, those of the same job run
in one call with stimulus.stop_time_s at the time the run ended (engine/tests/test_live_run.m).

live.csv is a view of the run while it runs. Nothing reads it for a verdict: the verdict comes from signals.csv and
plant.csv when the run has ended, as for every run.
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Optional

import numpy as np

LIVE_CSV = "live.csv"
STOP_REQUEST = "stop.request"
DEFAULT_CHUNK_S = 2.0          # simulated seconds per piece: a pause costs about 0.07 s, so short pieces slow a run
DEFAULT_PACE = 0.0             # simulated seconds per second of the clock; 0: as fast as this PC simulates


def live_options(live) -> Optional[dict]:
    """The options of a run in pieces, {"chunk_s", "pace"}, from what a caller gives: None or False (a run in one
    call) gives None, True the defaults, a dict its own values over the defaults. ValueError for a value that is no
    number, a piece that is not longer than 0 or a negative pace."""
    if live is None or live is False:
        return None
    given = {} if live is True else live
    if not isinstance(given, dict):
        raise ValueError(f"live must be True or a dict of options, not {type(live).__name__}")
    unknown = sorted(set(given) - {"chunk_s", "pace"})
    if unknown:
        raise ValueError(f"unknown live option(s): {', '.join(unknown)}")
    out = {}
    for name, default in (("chunk_s", DEFAULT_CHUNK_S), ("pace", DEFAULT_PACE)):
        value = given.get(name, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"live {name} must be a finite number, not {value!r}")
        out[name] = float(value)
    if out["chunk_s"] <= 0:
        raise ValueError("live chunk_s must be longer than 0 s")
    if out["pace"] < 0:
        raise ValueError("live pace must be 0 (as fast as possible) or positive")
    return out


def matlab_struct(options: dict) -> str:
    """The options as the MATLAB expression of the third argument of bms_engine.run_job."""
    return f"struct('chunk_s', {options['chunk_s']!r}, 'pace', {options['pace']!r})"


def clear_live_files(out_dir) -> None:
    """Removes a stop request and the rows of an earlier run of this folder: a new run must not end on an old request."""
    for name in (STOP_REQUEST, LIVE_CSV):
        try:
            (Path(out_dir) / name).unlink()
        except FileNotFoundError:
            pass


def request_stop(out_dir) -> Path:
    """Asks the run in pieces of this folder to end at the end of its piece (writes the stop request)."""
    p = Path(out_dir) / STOP_REQUEST
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text("", encoding="ascii")
    return p


def read_live(out_dir) -> Optional[dict]:
    """The rows a run in pieces has written so far, {column: numpy array}; None when the folder has no live.csv yet or
    no complete row. A last line that the engine is still writing is left out."""
    p = Path(out_dir) / LIVE_CSV
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = text.split("\n")
    if lines and lines[-1] != "":
        lines = lines[:-1]                      # no line end yet: the row is not complete
    lines = [ln for ln in lines if ln.strip()]
    if len(lines) < 2:
        return None
    names = [n.strip() for n in lines[0].split(",")]
    rows = [ln for ln in lines[1:] if ln.count(",") == len(names) - 1]
    if not rows:
        return None
    try:
        data = np.loadtxt(io.StringIO("\n".join(rows)), delimiter=",", ndmin=2)
    except ValueError:
        return None
    return {name: data[:, k] for k, name in enumerate(names)}
