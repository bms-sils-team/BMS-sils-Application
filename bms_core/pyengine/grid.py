"""The tick grid and the held profiles of a job, as bms_engine.run_job builds them.

``colon(a, d, b)`` is MATLAB's ``a:d:b`` (the values are computed from both ends, the middle one as the mean of the two
ends), so that a breakpoint of a profile falls on the same tick as in the MATLAB engine. ``hold_profile`` is run_job's
zero-order-hold resampling (``interp1(t, v, tgrid, "previous", "extrap")``; values before the first breakpoint hold
the first one).
"""

from __future__ import annotations

import math

import numpy as np

EPS = np.finfo(float).eps


def colon(a: float, d: float, b: float) -> np.ndarray:
    """MATLAB's ``a:d:b`` for a positive step."""
    a, d, b = float(a), float(d), float(b)
    if not d > 0:
        raise ValueError("the step of the tick grid must be positive")
    if b < a:
        return np.zeros(0)
    n = round((b - a) / d)
    tol = 2.0 * EPS * max(abs(a), abs(b))
    if a + n * d - b > tol:
        n -= 1
    c = a + n * d
    if c - b > -tol:
        c = b
    v = np.zeros(n + 1)
    k = np.arange(0, n // 2 + 1)
    v[k] = a + k * d
    v[n - k] = c - k * d
    if n % 2 == 0:
        v[n // 2] = (a + c) / 2.0
    return v


def hold_profile(t, v, tgrid: np.ndarray) -> np.ndarray:
    """Zero-order hold of the breakpoints (t, v) on the tick grid; a single breakpoint is a constant."""
    t = np.asarray(t, dtype=float).ravel()
    v = np.asarray(v, dtype=float).ravel()
    if t.size == 0 or t.size != v.size:
        raise ValueError("profile t and value vectors must be non-empty and equal length")
    if t.size == 1:
        return np.full(tgrid.shape, v[0])
    if np.any(np.diff(t) <= 0):
        raise ValueError("profile breakpoints must be strictly increasing")
    k = np.searchsorted(t, tgrid, side="right") - 1
    y = v[np.clip(k, 0, t.size - 1)]
    y[tgrid < t[0]] = v[0]
    return y


def tick_time(k: int, ts: float) -> float:
    """The time of tick k as the sample hits of the harness give it."""
    return k * ts


def sub_grid(ts: float, max_step: float = 0.05) -> int:
    """Plant rows per tick: the tick and the points between two ticks, at most ``max_step`` apart."""
    return max(1, math.ceil(ts / max_step - 1e-9))
