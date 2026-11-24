"""The sensor-fault injector of the Python closed-loop engine, as bms_engine.injector_code.

One injector per DUT input (vmax, vmin, i, temp), at the tick rate, after the zero-order hold: active while
t0 <= t < t1. offset adds ``value``; frozen gives the sample of the tick before the fault began (the held value follows
the input on every tick the fault is not active); nan_dropout gives NaN; quantize rounds ``x / step`` half away from
zero (MATLAB ``round``) and scales back; noise adds the value of a precomputed sequence (``sigma`` times standard normal
numbers over the tick grid, from ``seed``).

Several faults for one input (fifth addition to job/1 of 2026-11-24) are composed in the order of the list, as Tier A
composes them: each acts on what the one before it gives, inside its own time, so outside its time an earlier fault
shows through, and where two are active the later one has the last word (a ``nan_dropout`` that comes last gives
NaN whatever stands before it). The MATLAB engine applies one fault per input, the last entry, so a job with more
than one entry for an input is a job of this engine only (bms_core/tier_b.py:engine_refusal). With at most one entry
per input, which is every job until then, nothing changes.

The noise sequence of the MATLAB engine comes from MATLAB's ``rng(seed, "twister")`` and ``randn``, which numpy does not
reproduce; this engine draws its own from numpy's MT19937 with the same seed and says so in result.json
(``kernel.noise``). A test can hand the injector the sequence of a MATLAB run instead (``noise_override``).
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

SIGNALS = ("vmax", "vmin", "i", "temp")
TYPES = {"none": 0, "offset": 1, "frozen": 2, "nan_dropout": 3, "quantize": 4, "noise": 5}
NOISE_SOURCE = "numpy RandomState(seed).standard_normal (MT19937); not the sequence of MATLAB randn"


def matlab_round(x: float) -> float:
    """MATLAB round: halves away from zero."""
    if x != x or math.isinf(x):
        return x
    return math.copysign(math.floor(abs(x) + 0.5), x)


class Injector:
    def __init__(self, ftype: int = 0, t0: float = 0.0, t1: float = 0.0, value: float = 0.0, step: float = 1.0,
                 noise: Optional[np.ndarray] = None):
        self.ftype, self.t0, self.t1 = int(ftype), float(t0), float(t1)
        self.value, self.step = float(value), float(step)
        self.noise = noise
        self.held: Optional[float] = None

    def __call__(self, x: float, t: float, k: int) -> float:
        if self.held is None:
            self.held = x
        if not (t >= self.t0 and t < self.t1):
            self.held = x
            return x
        f = self.ftype
        if f == 1:
            return x + self.value
        if f == 2:
            return self.held
        if f == 3:
            return float("nan")
        if f == 4:
            return matlab_round(x / self.step) * self.step
        if f == 5:
            n = self.noise
            return x + (float(n[min(k, n.size - 1)]) if n is not None and n.size else 0.0)
        return x


class Chain:
    """The faults of one DUT input, composed in the order of the job's list (module text)."""

    def __init__(self):
        self.parts: list[Injector] = []

    def __call__(self, x: float, t: float, k: int) -> float:
        for part in self.parts:
            x = part(x, t, k)
        return x


def injectors(faults, ngrid: int, noise_override: Optional[dict] = None) -> tuple[dict, list]:
    """The injector of every DUT input for the job's ``faults`` (several entries for an input are composed in the
    order of the list) and the notes on the noise of the run: [{signal, seed, sigma, source}]."""
    inj = {s: Chain() for s in SIGNALS}
    notes = []
    for fl in faults or []:
        sig = str(fl.get("signal"))
        if sig not in SIGNALS:
            raise ValueError(f"fault signal '{sig}' is unknown ({' | '.join(SIGNALS)})")
        ftype = str(fl.get("type"))
        if ftype not in TYPES:
            raise ValueError(f"fault type '{ftype}' is unknown ({' | '.join(TYPES)})")
        value = fl.get("value")
        step = fl.get("step")
        noise = None
        if ftype == "noise":
            seed = int(fl.get("seed") or 0)
            sigma = float(fl.get("sigma") or 0.0)
            if noise_override and sig in noise_override:
                noise = np.asarray(noise_override[sig], dtype=float)
                source = "replayed"
            else:
                noise = sigma * np.random.RandomState(seed).standard_normal(ngrid)
                source = NOISE_SOURCE
            notes.append({"signal": sig, "seed": seed, "sigma": sigma, "source": source})
        inj[sig].parts.append(Injector(TYPES[ftype], float(fl.get("t0_s") or 0.0), float(fl.get("t1_s") or 0.0),
                                       0.0 if value is None else float(value), 1.0 if step is None else float(step), noise))
    return inj, notes


def inputs_with_several_faults(faults) -> list:
    """The DUT inputs that the job's ``faults`` name more than once, in the order of SIGNALS: what only this engine
    composes ([] for every job with at most one fault per input)."""
    named = [str(fl.get("signal")) for fl in faults or [] if isinstance(fl, dict)]
    return [s for s in SIGNALS if named.count(s) > 1]
