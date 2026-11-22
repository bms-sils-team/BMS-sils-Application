"""The heat model of a pack in the Python closed-loop engine (job ``pack.thermal``), as bms_engine.run_job reads it.

Every cell is one thermal mass ``thermal_mass_j_per_k`` heated by its own losses, with a resistance to the air of its
own (``r_ambient_k_per_w``, a scalar or ns x np). The model ``lumped`` adds a resistance ``r_intercell_k_per_w`` between
neighbours of a group (the cells of a group sit in one row) and ``r_intergroup_k_per_w`` for the paths [k a b] between
cell a of group k and cell b of group k + 1. The model ``network`` (a thermal network file of the pack repository) has
the resistances of its file between any two cells, [k1 j1 k2 j2 r], and with ``r_plate_k_per_w`` one resistance from
every cell to a base plate held at the air temperature; the row neighbours are then 1e9 K/W apart, as in the harness.
A pack with one cell per group has no port for paths or a plate: they are left out and a warning says so.

The air follows ``ambient_profile`` {t, c} (linear between the points, held after the last) or stays at ``ambient_c``.
The network is linear, so its temperatures advance exactly over a step of the plant grid with the mean heat of the
step; the heat comes from the cell currents and RC voltages of the group solver (bms_core/pyengine/pack.py).

The firmware's temperature (``temperature_source``): "stimulus" the profile of the job, "pack_max" / "pack_min" the
hottest / coldest cell, "sensor" the hottest of the cells ``temperature_cells`` while it is at or above
``temperature_split_c`` (default 17.5 degC), else the coldest of them; computed in K and given in degC (- 273.15), as
the harness does.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .pack import job_matrix

SOURCES = ("stimulus", "pack_max", "pack_min", "sensor")
NEIGHBOUR_OFF_K_PER_W = 1e9
LOSSES = {"r0_rc": "i^2 R0 + v1^2/R1 + v2^2/R2 (the ohmic losses of the equivalent circuit)",
          "r0": "i^2 R0 (the losses of the series resistance only)"}


class HeatError(ValueError):
    """pack.thermal content this model refuses (bms_engine:runJob:thermal in the MATLAB engine)."""


def _positive(t: dict, name: str) -> float:
    v = t.get(name)
    if v is None or isinstance(v, (list, dict)):
        raise HeatError(f"pack.thermal needs {name}" if v is None else f"pack.thermal.{name} must be a positive number")
    v = float(v)
    if not (np.isfinite(v) and v > 0):
        raise HeatError(f"pack.thermal.{name} must be a positive number")
    return v


def _expm(a: np.ndarray) -> np.ndarray:
    """exp(a) of a symmetric-like real matrix through its eigen decomposition (a = C^-1 times a symmetric matrix)."""
    w, v = np.linalg.eig(a)
    return np.real(v @ np.diag(np.exp(w)) @ np.linalg.inv(v))


class HeatModel:
    def __init__(self, thermal: dict, ns: int, np_: int, pack_temperature_c: float, losses: str = "r0_rc"):
        t = dict(thermal or {})
        self.model = str(t.get("model") or "")
        if self.model not in ("lumped", "network"):
            raise HeatError(f"pack.thermal.model '{self.model}' is unknown (lumped | network | none)")
        if losses not in LOSSES:
            raise HeatError(f"heat losses '{losses}' are unknown ({' | '.join(LOSSES)})")
        self.losses = losses
        self.ns, self.np = ns, np_
        n = ns * np_
        self.mass = _positive(t, "thermal_mass_j_per_k")
        if t.get("r_ambient_k_per_w") is None:
            raise HeatError("pack.thermal needs r_ambient_k_per_w")
        r_amb = job_matrix(t["r_ambient_k_per_w"], ns, np_, "thermal.r_ambient_k_per_w")
        if not (np.all(np.isfinite(r_amb)) and np.all(r_amb > 0)):
            raise HeatError("pack.thermal.r_ambient_k_per_w must be positive")
        self.ambient_c = float(t["ambient_c"]) if t.get("ambient_c") is not None else float(pack_temperature_c)
        self.initial_c = (float(t["initial_temperature_c"]) if t.get("initial_temperature_c") is not None
                          else float(pack_temperature_c))
        self.source_name = str(t.get("temperature_source") or "stimulus")
        if self.source_name not in SOURCES:
            raise HeatError(f"pack.thermal.temperature_source '{self.source_name}' is unknown ({' | '.join(SOURCES)})")
        self.sense = np.ones(n, dtype=bool)
        self.split_k = 17.5 + 273.15
        if self.source_name == "sensor":
            cells = t.get("temperature_cells")
            if not cells and t.get("temperature_cell") is not None and len(t["temperature_cell"]) == 2:
                cells = [t["temperature_cell"]]
            if not cells:
                raise HeatError("pack.thermal.temperature_source 'sensor' needs temperature_cells (rows [k, j])")
            c = np.asarray(cells, dtype=float).reshape(-1, 2)
            if not (np.all(c == np.round(c)) and np.all((c[:, 0] >= 1) & (c[:, 0] <= ns)) and np.all((c[:, 1] >= 1)
                                                                                                & (c[:, 1] <= np_))):
                raise HeatError(f"pack.thermal.temperature_cells must be cells of the {ns}S{np_}P pack")
            self.sense = np.zeros(n, dtype=bool)
            self.sense[((c[:, 0] - 1) * np_ + c[:, 1] - 1).astype(int)] = True
            if t.get("temperature_split_c") is not None:
                self.split_k = float(t["temperature_split_c"]) + 273.15
        # the air over the run
        self.amb_t, self.amb_c = np.array([0.0]), np.array([self.ambient_c])
        prof = t.get("ambient_profile")
        if prof:
            tt, cc = np.asarray(prof.get("t"), float).ravel(), np.asarray(prof.get("c"), float).ravel()
            if not (tt.size == cc.size and tt.size and tt[0] == 0 and np.all(np.diff(tt) > 0) and np.all(np.isfinite(cc))):
                raise HeatError("pack.thermal.ambient_profile needs t from 0 s, increasing, and c of the same length")
            self.amb_t, self.amb_c = tt, cc
            self.ambient_c = float(cc[0])
        # the conductances
        g = np.zeros((n, n))
        g_amb = (1.0 / r_amb).ravel()
        self.warnings: list = []
        self.intergroup_count = 0

        def link(a: int, b: int, r: float) -> None:
            g[a, b] += 1.0 / r
            g[b, a] += 1.0 / r

        idx = lambda k, j: (k - 1) * np_ + (j - 1)                                 # noqa: E731 - cell (k, j), 1-based
        if self.model == "lumped":
            r_cell = _positive(t, "r_intercell_k_per_w")
            r_group = _positive(t, "r_intergroup_k_per_w") if t.get("r_intergroup_k_per_w") is not None else r_cell
            paths = np.asarray(t.get("intergroup_paths") or [], dtype=float).reshape(-1, 3)
            if np_ == 1 and paths.size:
                self.warnings.append(f"pack.thermal names {paths.shape[0]} heat path(s) between groups, but a pack with "
                                     f"one cell per group has none in this model: each cell exchanges heat with the "
                                     f"ambient only.")
                paths = np.zeros((0, 3))
            if np_ > 1:
                for k in range(1, ns + 1):
                    for j in range(1, np_):
                        link(idx(k, j), idx(k, j + 1), r_cell)
                for k, a, b in paths.astype(int):
                    link(idx(k, a), idx(k + 1, b), r_group)
            self.intergroup_count = int(paths.shape[0])
        else:
            hp = np.asarray(t.get("heat_paths") or [], dtype=float).reshape(-1, 5)
            if hp.size and not (np.all(np.isfinite(hp)) and np.all(hp[:, 4] > 0)):
                raise HeatError("pack.thermal.heat_paths must be rows [k1, j1, k2, j2, r] with a positive resistance r in K/W")
            r_plate = _positive(t, "r_plate_k_per_w") if t.get("r_plate_k_per_w") is not None else None
            if np_ == 1 and (hp.size or r_plate is not None):
                self.warnings.append(f"pack.thermal names {hp.shape[0] + (r_plate is not None)} heat path(s) or a base "
                                     f"plate, but a pack with one cell per group has no port for them in this model: "
                                     f"each cell exchanges heat with the ambient only.")
                hp, r_plate = np.zeros((0, 5)), None
            if np_ > 1:
                for k in range(1, ns + 1):
                    for j in range(1, np_):
                        link(idx(k, j), idx(k, j + 1), NEIGHBOUR_OFF_K_PER_W)
                for k1, j1, k2, j2, r in hp:
                    link(idx(int(k1), int(j1)), idx(int(k2), int(j2)), float(r))
            if r_plate is not None:
                g_amb = g_amb + 1.0 / r_plate                                  # the plate is held at the air temperature
            self.intergroup_count = int(np.count_nonzero(hp[:, 0] != hp[:, 2])) if hp.size else 0
        lap = np.diag(g.sum(axis=1)) - g
        self.a = -(np.diag(g_amb) + lap) / self.mass                            # dT/dt = a T + (Q + g_amb T_air) / C
        self.g_amb = g_amb
        self.temp_k = np.full(n, self.initial_c + 273.15)
        self._steps: dict = {}

    # -- the air --------------------------------------------------------------------------------------------
    def air_c(self, t: float) -> float:
        """The air temperature at t (degC): linear between the points of the profile, held after the last."""
        if self.amb_t.size == 1:
            return float(self.amb_c[0])
        return float(np.interp(min(t, float(self.amb_t[-1])), self.amb_t, self.amb_c))

    # -- a step -----------------------------------------------------------------------------------------------
    def _step_matrices(self, h: float):
        key = round(h, 12)
        if key not in self._steps:
            phi = _expm(self.a * h)
            gam = np.linalg.solve(self.a, phi - np.eye(self.a.shape[0]))
            self._steps[key] = (phi, gam)
        return self._steps[key]

    def advance(self, heat_w: np.ndarray, span: float, t0: float) -> None:
        """Advance over ``span`` seconds from t0 with the mean heat ``heat_w`` (W per cell, ns x np) of the span and the
        air at the middle of the span."""
        if span <= 0:
            return
        phi, gam = self._step_matrices(span)
        u = (np.asarray(heat_w, float).ravel() + self.g_amb * (self.air_c(t0 + span / 2.0) + 273.15)) / self.mass
        self.temp_k = phi @ self.temp_k + gam @ u

    # -- the firmware's temperature ---------------------------------------------------------------------------
    def dut_temperature_c(self, stimulus_c: float) -> float:
        tk = self.temp_k
        if self.source_name == "stimulus":
            return float(stimulus_c)
        if self.source_name == "pack_max":
            return float(np.max(tk)) - 273.15
        if self.source_name == "pack_min":
            return float(np.min(tk)) - 273.15
        hi = float(np.max(tk + (self.sense.astype(float) - 1.0) * 1000.0))
        lo = float(np.min(tk + (1.0 - self.sense.astype(float)) * 1000.0))
        return (hi if hi >= self.split_k else lo) - 273.15

    def cells_c(self) -> list:
        return [float(v) - 273.15 for v in self.temp_k]

    def facts(self, cell_min_c: float, cell_max_c: Optional[float]) -> dict:
        """result.json ``pack_thermal``, as bms_engine.run_job writes it."""
        return {"model": self.model, "temperature_source": self.source_name, "ambient_c": self.ambient_c,
                "initial_temperature_c": self.initial_c, "cell_temperature_min_c": cell_min_c,
                "cell_temperature_max_c": cell_max_c, "intergroup_paths": self.intergroup_count}
