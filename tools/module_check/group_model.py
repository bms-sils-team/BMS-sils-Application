"""N different cells in parallel: the group solver of the platform's plant with one table set per cell.

The plant of the Python engine (``bms_core/pyengine/pack.py``) builds every group from one cell file and scales its
cells by deviations. The cells of a measured module differ in every table, so ``ParallelGroup`` repeats the cell
equations and the state update of that plant with one ``CellTables`` per cell:

* the voltage of cell k is OCV_k(soc_k) + v1_k + v2_k + h_k * Mmax_k(soc_k) + R0_k(soc_k) * i_k (i > 0 charges) and
  dSOC_k/dt = i_k / Q_k; the two RC pairs and the one-state hysteresis are those of the plant;
* the tables are looked up linearly in the SOC of each cell and held beyond their ends;
* the cell currents sum to the group current. Without links every cell voltage equals the terminal voltage. With a
  link resistance the group is a ladder: position 1 sits at the terminals, ``link_ohm`` sits between position m - 1
  and m (m = 2..N) and carries S_m = the sum of i_j over j >= m, so v_k = v_term - link_ohm * (S_2 + ... + S_k);
* over a sub-step of at most ``dt_max`` the OCV is linearised over the step, and the two RC pairs and the hysteresis
  advance exactly for the cell current of that sub-step (``Pack.advance``, statement for statement);
* the per-cell deviations scale the values of a cell by (1 + pct / 100), as the plant does (capacity, R0, OCV, RC
  resistances, RC time constants).

With identical tables, the same deviations and no link resistance the group gives the numbers of
``Pack(cell, 1, N, ...)``; tests/python/test_module_check.py holds the two against each other. ``PlatformGroup`` is that
``Pack`` itself behind the same two calls, ``simulate`` drives either one with a sampled current, and ``initial_soc``
gives the SOC of every cell from a rested terminal voltage.

Like the plant, the group does not model the instantaneous hysteresis term sign(i) * Minst and refuses a cell with a
nonzero one. Two things of the plant are not repeated here because a check of a measured record does not need them:
the heat it counts for the heat model, and ``terminal_line`` for a charger that holds a voltage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from bms_core.pyengine.cells import CellTables
from bms_core.pyengine.pack import DT_MAX_S, Pack

T_REF_K = 298.15                 # 25 degC: the temperature of a group when none is given
DEVIATION_KEYS = ("capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct")      # the deviations ``Pack`` takes


class GroupError(ValueError):
    """A group the tool cannot simulate, or a value it cannot use."""


def per_cell(value, n: int, name: str) -> np.ndarray:
    """N values from a scalar or from N values (a 1 x N array, the shape the plant takes for one group, included)."""
    a = np.asarray(value, dtype=float)
    if a.size == 1:
        out = np.full(n, float(a.ravel()[0]))
    elif a.shape in ((n,), (1, n)):
        out = a.reshape(n).copy()
    else:
        raise GroupError(f"{name} must be a scalar or {n} values, got shape {a.shape}")
    if not np.all(np.isfinite(out)):
        raise GroupError(f"{name} must be finite")
    return out


def cell_deviation(deviation: Optional[dict], n: int) -> dict:
    """The five deviations of the plant (percent) as N values each; an entry that is missing, None or empty is zero.
    A value of -100 or less is refused: the scaled capacity, resistance, voltage or time constant must stay positive."""
    dev = dict(deviation or {})
    unknown = sorted(set(dev) - set(DEVIATION_KEYS))
    if unknown:
        raise GroupError(f"unknown deviation {', '.join(unknown)} (known: {', '.join(DEVIATION_KEYS)})")
    out = {}
    for key in DEVIATION_KEYS:
        v = dev.get(key)
        empty = v is None or (isinstance(v, (list, tuple)) and not v)
        out[key] = np.zeros(n) if empty else per_cell(v, n, f"deviation.{key}")
        if np.any(out[key] <= -100.0):
            raise GroupError(f"deviation.{key} must be > -100")
    return out


def _ladder_matrix(n: int, link_ohm: float) -> np.ndarray:
    """The equations of the ladder without the branch impedances, (n + 1) x (n + 1): row k < n is the voltage of
    position k + 1, z_k i_k + link_ohm * sum_j min(j, k) i_j - v_term = -e_k (j, k counted from 0: the links between
    the terminals and position k carry i_j once per link that lies before both), row n is sum_j i_j = total."""
    idx = np.arange(n)
    a = np.zeros((n + 1, n + 1))
    a[:n, :n] = link_ohm * np.minimum.outer(idx, idx)
    a[:n, n] = -1.0
    a[n, :n] = 1.0
    return a


def _solve_ladder(matrix: np.ndarray, e: np.ndarray, z: np.ndarray, total_a: float):
    n = e.size
    a = matrix.copy()
    a[np.arange(n), np.arange(n)] += z
    rhs = np.empty(n + 1)
    rhs[:n] = -e
    rhs[n] = total_a
    x = np.linalg.solve(a, rhs)
    return float(x[n]), x[:n]


def split_current(e_v, z_ohm, total_a: float, link_ohm: float = 0.0):
    """Terminal voltage and branch currents of N branches v_k = e_k + z_k * i_k in parallel whose currents sum to
    ``total_a`` (+charge). ``link_ohm`` = 0: every branch sits at the terminals, the closed form of the plant.
    ``link_ohm`` > 0: the ladder of the module docstring (branch 1 at the terminals), a linear system."""
    e = np.asarray(e_v, dtype=float)
    z = np.asarray(z_ohm, dtype=float)
    if link_ohm == 0.0:
        v = (total_a + np.sum(e / z)) / np.sum(1.0 / z)
        return float(v), (v - e) / z
    return _solve_ladder(_ladder_matrix(e.size, float(link_ohm)), e, z, float(total_a))


class ParallelGroup:
    """N cells in parallel, each with its own tables, and their states (charge, two RC voltages, hysteresis state).
    Cell 1 (index 0) sits at the terminals."""

    def __init__(self, cells: Sequence[CellTables], *, soc0, hyst0=None, deviation: Optional[dict] = None,
                 link_ohm: float = 0.0, temperature_k: float = T_REF_K, dt_max: float = DT_MAX_S):
        cells = list(cells)
        n = len(cells)
        if n < 1:
            raise GroupError("a group needs at least one cell")
        if not (float(dt_max) > 0 and math.isfinite(float(dt_max))):
            raise GroupError("dt_max must be a positive number of seconds")
        if not (float(link_ohm) >= 0 and math.isfinite(float(link_ohm))):
            raise GroupError("link_ohm must be zero or positive")
        self.n = n
        self.cells = cells
        self.dt_max = float(dt_max)
        self.link_ohm = float(link_ohm)
        self.temperature_k = float(temperature_k)

        # the tables of every cell side by side: the cells may have different breakpoints, so a shorter table is
        # padded (breakpoints with +inf, which no SOC reaches; values that are never read)
        tabs, bps = [], []
        for k, c in enumerate(cells):
            if c.has_hysteresis and np.any(c.hyst_inst_v != 0):
                raise GroupError(f"cell {k + 1} ({c.stage}): a nonzero instantaneous hysteresis voltage is not "
                                 f"modelled")
            bp = np.asarray(c.soc_bp, dtype=float).ravel()
            tab = np.asarray(c.column(self.temperature_k), dtype=float)          # breakpoints x 8
            if bp.size < 2 or np.any(np.diff(bp) <= 0) or tab.shape != (bp.size, 8):
                raise GroupError(f"cell {k + 1} ({c.stage}): the SOC breakpoints must be at least two, increasing, "
                                 f"and every table must have one value per breakpoint")
            if not np.all(tab[:, 1:6] > 0):                  # R0, R1, tau1, R2, tau2: the split divides by them
                raise GroupError(f"cell {k + 1} ({c.stage}): R0, the RC resistances and the RC time constants must "
                                 f"be positive at every breakpoint")
            bps.append(bp)
            tabs.append(tab)
        width = max(bp.size for bp in bps)
        self._bp = np.full((n, width), np.inf)
        self._tab = np.zeros((n, width, 8))
        self._dtab = np.zeros((n, width, 8))
        for k, (bp, tab) in enumerate(zip(bps, tabs)):
            self._bp[k, :bp.size] = bp
            self._tab[k, :bp.size] = tab
            self._dtab[k, :bp.size - 1] = np.diff(tab, axis=0) / np.diff(bp)[:, None]
        self._lo = np.array([bp[0] for bp in bps])
        self._hi = np.array([bp[-1] for bp in bps])
        self._last = np.array([bp.size - 2 for bp in bps])                       # the last segment of every cell
        self._rows = np.arange(n)

        self.with_hyst = np.array([c.has_hysteresis for c in cells])
        self.hy = self.with_hyst.astype(float)
        self._any_hyst = bool(self.with_hyst.any())
        self._rate0 = np.array([tab[0, 7] for tab in tabs])
        self._rate_const = np.array([bool(np.all(tab[:, 7] == tab[0, 7])) for tab in tabs])
        self._all_rate_const = bool(np.all(self._rate_const | ~self.with_hyst))

        dev = cell_deviation(deviation, n)
        capacity_ah = np.array([float(c.capacity_ah) for c in cells])
        self.Q = 3600.0 * capacity_ah * (1.0 + dev["capacity_pct"] / 100.0)
        self.f_ocv = 1.0 + dev["ocv_pct"] / 100.0
        self.f_r0 = 1.0 + dev["r0_pct"] / 100.0
        self.f_rc = 1.0 + dev["rc_pct"] / 100.0
        self.f_tau = 1.0 + dev["tau_pct"] / 100.0
        if not np.all(self.Q > 0):
            raise GroupError("every cell needs a positive capacity")
        self.q = per_cell(soc0, n, "soc0") * self.Q
        self.v1 = np.zeros(n)
        self.v2 = np.zeros(n)
        if hyst0 is None:
            self.h = np.array([float(c.hyst_initial_state) for c in cells])
        else:
            self.h = per_cell(hyst0, n, "hyst0")
        if np.any(np.abs(self.h) > 1):
            raise GroupError("the initial hysteresis state must be in [-1, 1]")
        self._ladder = None if self.link_ohm == 0.0 else _ladder_matrix(n, self.link_ohm)

    # -- tables ------------------------------------------------------------------------------------------------
    def _lookup(self, s: np.ndarray):
        """Every table column of every cell at its SOC in ``s`` (clamped to the breakpoints of the cell) and the slope
        of the segment that holds the value (a value on the last breakpoint is in the last segment), as the plant."""
        sc = np.minimum(np.maximum(s, self._lo), self._hi)
        k = np.minimum(np.maximum((self._bp <= sc[:, None]).sum(axis=1) - 1, 0), self._last)
        x0 = self._bp[self._rows, k]
        w = (sc - x0) / (self._bp[self._rows, k + 1] - x0)
        v0 = self._tab[self._rows, k]
        y = v0 + w[:, None] * (self._tab[self._rows, k + 1] - v0)
        return y, self._dtab[self._rows, k]

    def _split(self, e: np.ndarray, z: np.ndarray, total_a: float):
        if self._ladder is None:
            v = (total_a + np.sum(e / z)) / np.sum(1.0 / z)
            return v, (v - e) / z
        return _solve_ladder(self._ladder, e, z, total_a)

    # -- the instant -------------------------------------------------------------------------------------------
    def outputs(self, current_a: float):
        """Terminal voltage, cell currents, cell voltages and cell SOCs (N values each) at the present states with the
        group current ``current_a`` (the current that flows from this instant on). It changes no state."""
        s = self.q / self.Q
        y, _ = self._lookup(s)
        e = y[:, 0] * self.f_ocv + self.v1 + self.v2 + self.h * (self.hy * y[:, 6])
        r0 = y[:, 1] * self.f_r0
        v, ic = self._split(e, r0, current_a)
        vc = np.full(self.n, float(v)) if self._ladder is None else e + r0 * ic
        return float(v), ic, vc, s

    # -- a span with one current -------------------------------------------------------------------------------
    def advance(self, current_a: float, span_s: float) -> None:
        """Advance every cell over ``span_s`` seconds with the group current ``current_a`` held over the span."""
        if span_s <= 0:
            return
        nsub = max(1, math.ceil(span_s / self.dt_max - 1e-9))
        dt = span_s / nsub
        total = float(current_a)
        for _ in range(nsub):
            s = self.q / self.Q
            y, dy = self._lookup(s)
            ocv = y[:, 0] * self.f_ocv
            docv = dy[:, 0] * self.f_ocv
            r0 = y[:, 1] * self.f_r0
            r1 = y[:, 2] * self.f_rc
            t1 = y[:, 3] * self.f_tau
            r2 = y[:, 4] * self.f_rc
            t2 = y[:, 5] * self.f_tau
            mmax = self.hy * y[:, 6]
            a1 = np.exp(-dt / t1)
            a2 = np.exp(-dt / t2)
            e = ocv + self.v1 * a1 + self.v2 * a2 + self.h * mmax        # the cell voltage at the end of the sub-step
            z = r0 + r1 * (1.0 - a1) + r2 * (1.0 - a2) + docv * dt / self.Q      # is e + z * i for a held current i
            _v, i = self._split(e, z, total)
            self.v1 = a1 * self.v1 + r1 * (1.0 - a1) * i
            self.v2 = a2 * self.v2 + r2 * (1.0 - a2) * i
            if self._any_hyst:
                if self._all_rate_const:
                    rate = self._rate0
                else:
                    ym, _ = self._lookup(s + 0.5 * i * dt / self.Q)
                    rate = np.where(self._rate_const, self._rate0, ym[:, 7])
                sg = np.sign(i)
                moved = sg + (self.h - sg) * np.exp(-rate * np.abs(i) * dt / self.Q)
                self.h = np.where(self.with_hyst, moved, self.h)         # a cell without the model keeps its state
            self.q = self.q + i * dt


class PlatformGroup:
    """The platform's own plant behind the calls of ``ParallelGroup``: ``Pack`` with one cell file, one series group
    and N parallel cells that differ by deviations only, built as the engine builds it (bms_core/pyengine/loop.py:
    every deviation an array, the hysteresis state of the cell file unless one is given)."""

    def __init__(self, cell: CellTables, n: int, *, soc0, hyst0=None, deviation: Optional[dict] = None,
                 temperature_k: float = T_REF_K, dt_max: float = DT_MAX_S):
        n = int(n)
        if n < 1:
            raise GroupError("a group needs at least one cell")
        dev = cell_deviation(deviation, n)
        h0 = np.full(n, float(cell.hyst_initial_state)) if hyst0 is None else per_cell(hyst0, n, "hyst0")
        if np.any(np.abs(h0) > 1):
            raise GroupError("the initial hysteresis state must be in [-1, 1]")
        self.n = n
        self.link_ohm = 0.0                                              # the plant has no link resistance
        self.dt_max = float(dt_max)
        self.pack = Pack(cell, 1, n, soc0=per_cell(soc0, n, "soc0").reshape(1, n), hyst0=h0.reshape(1, n),
                         deviation={k: v.reshape(1, n) for k, v in dev.items()}, temperature_k=float(temperature_k),
                         dt_max=float(dt_max))

    def outputs(self, current_a: float):
        """As ``ParallelGroup.outputs``; every cell voltage is the group voltage of the plant."""
        v, ic, s = self.pack.group_out(float(current_a))
        return float(v[0]), ic[0].copy(), np.full(self.n, float(v[0])), s[0].copy()

    def advance(self, current_a: float, span_s: float) -> None:
        self.pack.advance(float(current_a), float(span_s))


@dataclass
class Simulation:
    """What ``simulate`` returns: one row per sample time; the cell columns are in the order of the cells."""
    t_s: np.ndarray                  # n
    i_total_a: np.ndarray            # n: the group current held from each sample to the next
    v_term_v: np.ndarray             # n
    i_cell_a: np.ndarray             # n x N
    v_cell_v: np.ndarray             # n x N
    soc: np.ndarray                  # n x N


def simulate(group, t_s, i_total_a) -> Simulation:
    """Drive ``group`` (a ``ParallelGroup`` or a ``PlatformGroup``) with a sampled group current (+charge).

    Zero-order hold: the current of sample k is held from ``t_s[k]`` to ``t_s[k + 1]``, the way the engine holds the
    pack current of a tick and the identification holds a measured current (ecm_simulate). The values of row k are
    those at ``t_s[k]`` with the current of sample k flowing: the states have been advanced with the currents of the
    samples before, and the terminal voltage already holds the step of R0 to the current of sample k. Two samples at
    the same time advance nothing. The sub-step is the ``dt_max`` the group was built with. The group is left in its
    state at the last sample."""
    t = np.asarray(t_s, dtype=float).ravel()
    cur = np.asarray(i_total_a, dtype=float).ravel()
    if t.size == 0 or t.size != cur.size:
        raise GroupError("the time and the current need the same number of samples, at least one")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(cur))):
        raise GroupError("the time and the current must be finite")
    if np.any(np.diff(t) < 0):
        raise GroupError("the sample times must not decrease")
    n, m = t.size, int(group.n)
    out = Simulation(t_s=t.copy(), i_total_a=cur.copy(), v_term_v=np.zeros(n), i_cell_a=np.zeros((n, m)),
                     v_cell_v=np.zeros((n, m)), soc=np.zeros((n, m)))
    for k in range(n):
        v, ic, vc, s = group.outputs(float(cur[k]))
        out.v_term_v[k], out.i_cell_a[k], out.v_cell_v[k], out.soc[k] = v, ic, vc, s
        if k < n - 1:
            group.advance(float(cur[k]), float(t[k + 1] - t[k]))
    return out


def soc_from_rest_voltage(cell: CellTables, voltage_v: float, *, hyst_state: Optional[float] = None,
                          ocv_pct: float = 0.0, temperature_k: float = T_REF_K) -> float:
    """The SOC at which a rested cell (no current, RC voltages zero) shows ``voltage_v``: the inverse of its rest
    voltage over the SOC breakpoints, linear between them, clamped to the ends of the table and then to [0, 1].

    A cell without hysteresis rests on its OCV table (scaled by ``ocv_pct`` as the plant scales it). A cell with the
    one-state hysteresis rests on OCV(soc) + h * Mmax(soc), so the branch is set by the hysteresis state h:
    ``hyst_state`` when given, else the initial state of the cell file, which is also the state a group starts from
    (h = 0 is the OCV table itself, +1 the charge branch, -1 the discharge branch). The curve that is inverted must
    rise with the SOC at every breakpoint; a table where it does not is refused, because the inverse would not be
    one value."""
    bp = np.asarray(cell.soc_bp, dtype=float).ravel()
    col = np.asarray(cell.column(float(temperature_k)), dtype=float)
    rest = col[:, 0] * (1.0 + float(ocv_pct) / 100.0)
    if cell.has_hysteresis:
        h = float(cell.hyst_initial_state) if hyst_state is None else float(hyst_state)
        if abs(h) > 1:
            raise GroupError("the hysteresis state must be in [-1, 1]")
        rest = rest + h * col[:, 6]
    if not np.all(np.diff(rest) > 0):
        raise GroupError(f"cell {cell.stage}: the rest voltage does not rise with the SOC at every breakpoint, so it "
                         f"has no inverse")
    if not math.isfinite(float(voltage_v)):
        raise GroupError("the rested voltage must be finite")
    return float(min(max(float(np.interp(float(voltage_v), rest, bp)), 0.0), 1.0))


def initial_soc(cells: Sequence[CellTables], voltage_v: float, *, hyst0=None, deviation: Optional[dict] = None,
                temperature_k: float = T_REF_K) -> np.ndarray:
    """The SOC of every cell of a rested group whose terminals show ``voltage_v`` (``soc_from_rest_voltage`` per
    cell, with the hysteresis state and the OCV deviation the group will be built with)."""
    cells = list(cells)
    n = len(cells)
    dev = cell_deviation(deviation, n)
    h0 = [None] * n if hyst0 is None else list(per_cell(hyst0, n, "hyst0"))
    return np.array([soc_from_rest_voltage(c, voltage_v, hyst_state=h0[k], ocv_pct=float(dev["ocv_pct"][k]),
                                           temperature_k=temperature_k) for k, c in enumerate(cells)])
