"""Series groups of parallel cells: the plant of the Python closed-loop engine.

A port of the group reference of ``engine/tests/test_parallel_group_equivalence.m`` (``group_sim`` and
``group_out``), which the MATLAB tests hold within 0.0003 mV of the Simscape pack of the harness:

* every series group carries the pack current (+charge);
* the cells of a group share one terminal voltage and their currents sum to the group current;
* over a sub-step of at most ``dt_max`` the OCV is linearised over the step, and the two RC pairs and the one-state
  hysteresis advance exactly for the cell current of that sub-step;
* the tables are looked up linearly in the SOC of each cell and held beyond their ends (the Simscape table lookup);
* the per-cell deviations scale the stage values by (1 + pct / 100) (capacity, R0, OCV, RC resistances, RC time
  constants), as the pack library of the harness does.

The terminal voltage of a cell is OCV + v1 + v2 + h * Mmax + R0 * i (i > 0 charges). The instantaneous hysteresis
term sign(i) * Minst is not modelled; a stage with a nonzero Minst is refused (the MATLAB engine refuses it for np > 1).
"""

from __future__ import annotations

import math

import numpy as np

from .cells import CellTables

DT_MAX_S = 0.002                 # the sub-step of the group reference (test_parallel_group_equivalence.m)


class PackError(ValueError):
    """A pack the plant cannot simulate (job content)."""


def job_matrix(value, ns: int, np_: int, name: str) -> np.ndarray:
    """An ns x np array from a scalar, an ns x np nested list, or ns * np values in MATLAB's column order
    (the reader of the initial state of bms_engine.run_job: reshape(v, ns, np))."""
    a = np.asarray(value, dtype=float)
    if a.size == 1:
        return np.full((ns, np_), float(a.ravel()[0]))
    if a.shape == (ns, np_):
        return a.copy()
    if a.ndim == 1 and a.size == ns * np_:
        return a.reshape((ns, np_), order="F")
    raise PackError(f"pack.{name} must be a scalar or {ns} x {np_} values, got shape {a.shape}")


class Pack:
    """The cells of an ns x np pack and their states (charge, two RC voltages, hysteresis state)."""

    def __init__(self, cell: CellTables, ns: int, np_: int, *, soc0: np.ndarray, hyst0: np.ndarray, deviation: dict,
                 temperature_k: float, dt_max: float = DT_MAX_S):
        if cell.has_hysteresis and np.any(cell.hyst_inst_v != 0):
            raise PackError(f"stage {cell.stage}: a nonzero instantaneous hysteresis voltage is not modelled by the "
                            f"Python engine")
        self.ns, self.np = int(ns), int(np_)
        self.cell = cell
        self.dt_max = float(dt_max)
        self.bp = np.asarray(cell.soc_bp, dtype=float)
        self.tab = cell.column(temperature_k)                    # N x 8
        self.dtab = np.diff(self.tab, axis=0) / np.diff(self.bp)[:, None]
        self.with_hyst = cell.has_hysteresis
        self.hy = 1.0 if self.with_hyst else 0.0
        self.rate_const = bool(np.all(self.tab[:, 7] == self.tab[0, 7]))
        dev = {k: np.zeros((self.ns, self.np)) if v is None else np.asarray(v, dtype=float) for k, v in deviation.items()}
        zero = np.zeros((self.ns, self.np))
        self.Q = 3600.0 * cell.capacity_ah * (1.0 + dev.get("capacity_pct", zero) / 100.0)
        self.f_ocv = 1.0 + dev.get("ocv_pct", zero) / 100.0
        self.f_r0 = 1.0 + dev.get("r0_pct", zero) / 100.0
        self.f_rc = 1.0 + dev.get("rc_pct", zero) / 100.0
        self.f_tau = 1.0 + dev.get("tau_pct", zero) / 100.0
        self.q = np.asarray(soc0, dtype=float) * self.Q
        self.v1 = np.zeros((self.ns, self.np))
        self.v2 = np.zeros((self.ns, self.np))
        self.h = np.asarray(hyst0, dtype=float).copy()
        self.heat_mode: str | None = None
        self.heat_j = np.zeros((self.ns, self.np))

    # -- heat ----------------------------------------------------------------------------------------------------
    def track_heat(self, mode: str) -> None:
        """Count the losses of every cell from now on: "r0" i^2 R0, "r0_rc" also v1^2/R1 + v2^2/R2 (thermal.LOSSES)."""
        self.heat_mode = mode

    def take_heat(self) -> np.ndarray:
        """The heat (J per cell, ns x np) counted since the last call."""
        out, self.heat_j = self.heat_j, np.zeros((self.ns, self.np))
        return out

    # -- tables ------------------------------------------------------------------------------------------------
    def _lookup(self, s: np.ndarray):
        """Every table column at the SOC values ``s`` (clamped to the breakpoints) and the slope of the segment that
        holds each value (MATLAB discretize: a value on the last breakpoint is in the last segment)."""
        bp = self.bp
        sc = np.minimum(np.maximum(s, bp[0]), bp[-1])
        k = np.clip(np.searchsorted(bp, sc, side="right") - 1, 0, bp.size - 2)
        x0 = bp[k]
        w = (sc - x0) / (bp[k + 1] - x0)
        v0 = self.tab[k]
        y = v0 + w[..., None] * (self.tab[k + 1] - v0)
        return y, self.dtab[k]

    # -- the instant -------------------------------------------------------------------------------------------
    def group_out(self, current_a: float):
        """Group voltages (ns), cell currents and cell SOCs (ns x np) at the present states with the pack current
        ``current_a`` (the current that flows from this instant on)."""
        s = self.q / self.Q
        y, _ = self._lookup(s)
        e = y[..., 0] * self.f_ocv + self.v1 + self.v2 + self.h * (self.hy * y[..., 6])
        r0 = y[..., 1] * self.f_r0
        v = (current_a + np.sum(e / r0, axis=1)) / np.sum(1.0 / r0, axis=1)
        ic = (v[:, None] - e) / r0
        return v, ic, s

    def terminal_line(self) -> tuple[float, float]:
        """The voltage at the pack terminals (the sum of the group voltages) at the present states as a line in the
        pack current: ``(volts at 0 A, ohm)``, so that the terminal voltage with the current i is volts + ohm * i.
        It is ``group_out`` summed over the groups, and like it changes no state. A charger that holds a voltage
        solves it for its current (bms_core/pyengine/charger.py)."""
        s = self.q / self.Q
        y, _ = self._lookup(s)
        e = y[..., 0] * self.f_ocv + self.v1 + self.v2 + self.h * (self.hy * y[..., 6])
        r0 = y[..., 1] * self.f_r0
        g = np.sum(1.0 / r0, axis=1)
        return float(np.sum(np.sum(e / r0, axis=1) / g)), float(np.sum(1.0 / g))

    # -- a span with one current -------------------------------------------------------------------------------
    def advance(self, current_a: float, span_s: float) -> None:
        """Advance every cell over ``span_s`` seconds with the pack current ``current_a`` held over the span."""
        if span_s <= 0:
            return
        nsub = max(1, math.ceil(span_s / self.dt_max - 1e-9))
        dt = span_s / nsub
        I = float(current_a)
        for _ in range(nsub):
            s = self.q / self.Q
            y, dy = self._lookup(s)
            ocv = y[..., 0] * self.f_ocv
            docv = dy[..., 0] * self.f_ocv
            r0 = y[..., 1] * self.f_r0
            R1 = y[..., 2] * self.f_rc
            T1 = y[..., 3] * self.f_tau
            R2 = y[..., 4] * self.f_rc
            T2 = y[..., 5] * self.f_tau
            mmax = self.hy * y[..., 6]
            a1 = np.exp(-dt / T1)
            a2 = np.exp(-dt / T2)
            E = ocv + self.v1 * a1 + self.v2 * a2 + self.h * mmax
            Z = r0 + R1 * (1.0 - a1) + R2 * (1.0 - a2) + docv * dt / self.Q
            V = (I + np.sum(E / Z, axis=1)) / np.sum(1.0 / Z, axis=1)
            i = (V[:, None] - E) / Z
            v1s, v2s = self.v1, self.v2
            self.v1 = a1 * self.v1 + R1 * (1.0 - a1) * i
            self.v2 = a2 * self.v2 + R2 * (1.0 - a2) * i
            if self.heat_mode is not None:
                loss = i * i * r0
                if self.heat_mode == "r0_rc":
                    loss = loss + 0.5 * (v1s * v1s + self.v1 * self.v1) / R1 + 0.5 * (v2s * v2s + self.v2 * self.v2) / R2
                self.heat_j = self.heat_j + loss * dt
            if self.with_hyst:
                if self.rate_const:
                    rate = self.tab[0, 7]
                else:
                    ym, _ = self._lookup(s + 0.5 * i * dt / self.Q)
                    rate = ym[..., 7]
                sg = np.sign(i)
                self.h = sg + (self.h - sg) * np.exp(-rate * np.abs(i) * dt / self.Q)
            self.q = self.q + i * dt
