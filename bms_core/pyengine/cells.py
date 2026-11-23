"""Cell tables of the Python closed-loop engine.

The same tables the MATLAB plant gets from ``bms_engine.m50t_cell_params``: a stage file of ``engine/plant``
(``m50t_<stage>.json``, or the job's ``pack.cell_file``), or the S0 datasheet baseline that MATLAB builds in code.
Every cell has two RC pairs and the one-state hysteresis model: a part a stage does not use gets the negligible
placeholder values of the MATLAB plant (R 1e-7 Ohm, tau 1 s; hysteresis voltages 0 V, rate 1).

The tables are read once per run. ``CellTables.column(temperature_k)`` gives, per SOC breakpoint, the eight values the
group solver needs: OCV, R0, R1, tau1, R2, tau2, Mmax and the hysteresis rate. OCV and R0 have a temperature axis in the
files (linear between the breakpoints, held beyond them, as the Simscape table lookup); the shipped stages repeat the
25 degC column there, so a run does not depend on the temperature.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
PLANT_DIR = ROOT / "engine" / "plant"

R_NEGLIGIBLE_OHM = 1e-7      # an RC pair the stage does not use (bms_engine.m50t_cell_params)
TAU_NEGLIGIBLE_S = 1.0

S0_SOURCE = ("M50T spec Rev.0 (2018-07-16): 18.2 Wh at 3.63 V (5.0 Ah nominal), 2.50-4.20 V, AC impedance "
             "<= 25 mOhm")


class CellError(ValueError):
    """A cell table that cannot be used (the MATLAB plant raises bms_engine:cellParams for the same files)."""


@dataclass
class CellTables:
    stage: str
    source: str
    capacity_ah: float
    soc_bp: np.ndarray                      # N
    temp_bp_k: np.ndarray                   # M
    ocv_v: np.ndarray                       # N x M
    r0_ohm: np.ndarray                      # N x M
    n_rc: int
    r1_ohm: np.ndarray                      # N (placeholder when unused)
    tau1_s: np.ndarray
    r2_ohm: np.ndarray
    tau2_s: np.ndarray
    hyst_model: str                         # "none" | "oneStateModel"
    hyst_max_v: np.ndarray                  # N
    hyst_inst_v: np.ndarray                 # N
    hyst_rate: np.ndarray                   # N
    hyst_initial_state: float
    v_range_v: tuple = (0.0, math.inf)
    validity: dict = field(default_factory=dict)
    notes: str = ""
    file: Optional[str] = None
    file_sha256: Optional[str] = None
    source_citation: str = ""

    @property
    def has_rc(self) -> bool:
        return self.n_rc >= 1

    @property
    def has_hysteresis(self) -> bool:
        return self.hyst_model == "oneStateModel"

    def column(self, temperature_k: float) -> np.ndarray:
        """N x 8: OCV, R0, R1, tau1, R2, tau2, Mmax and rate at one cell temperature (OCV and R0 interpolated
        linearly over the temperature breakpoints and held beyond them)."""
        tk = self.temp_bp_k
        if tk.size == 1:
            ocv, r0 = self.ocv_v[:, 0], self.r0_ohm[:, 0]
        else:
            t = min(max(float(temperature_k), float(tk[0])), float(tk[-1]))
            k = int(np.clip(np.searchsorted(tk, t, side="right") - 1, 0, tk.size - 2))
            w = (t - tk[k]) / (tk[k + 1] - tk[k])
            ocv = self.ocv_v[:, k] + w * (self.ocv_v[:, k + 1] - self.ocv_v[:, k])
            r0 = self.r0_ohm[:, k] + w * (self.r0_ohm[:, k + 1] - self.r0_ohm[:, k])
        return np.column_stack([ocv, r0, self.r1_ohm, self.tau1_s, self.r2_ohm, self.tau2_s, self.hyst_max_v,
                                self.hyst_rate]).astype(float)

    def result_facts(self) -> dict:
        """The cell facts of result.json, as bms_engine.run_job writes them."""
        out = {"cell_stage": self.stage, "cell_source": self.source, "cell_capacity_ah": self.capacity_ah,
               "cell_has_rc": self.has_rc, "cell_n_rc": self.n_rc, "cell_hysteresis_model": self.hyst_model}
        if self.file is not None:
            out["cell_file"] = self.file
        if self.source_citation:
            out["cell_source_citation"] = self.source_citation
        if self.file_sha256 is not None:
            out["cell_file_sha256"] = self.file_sha256
        out["cell_validity"] = self.validity
        return out


def _nm_table(value, n: int, m: int, name: str) -> np.ndarray:
    a = np.asarray(value, dtype=float)
    if a.ndim == 1 and a.size == n:
        a = np.repeat(a[:, None], m, axis=1)
    if a.shape != (n, m):
        raise CellError(f"{name} must be N x M ({n} x {m}), got {a.shape}")
    return a


def _rows(value, n: int, name: str) -> np.ndarray:
    a = np.asarray(value, dtype=float)
    if a.ndim == 1:
        a = a[None, :]
    if a.shape[1] != n:
        raise CellError(f"{name} must have N = {n} columns, got {a.shape}")
    return a


def _vec(src: dict, name: str, n: int, default: float) -> np.ndarray:
    v = src.get(name)
    if v is None or (isinstance(v, list) and not v):
        return np.full(n, float(default))
    a = np.asarray(v, dtype=float).ravel()
    if a.size == 1:
        return np.full(n, float(a[0]))
    if a.size != n:
        raise CellError(f"hysteresis.{name} must be a scalar or N = {n} values, got {a.size}")
    return a


def _rc_tables(d: dict, n: int):
    if d.get("n_rc") is not None:
        n_rc = int(d["n_rc"])
    elif d.get("has_rc") and "r1_ohm" in d and "tau1_s" in d:
        n_rc = 1
    else:
        n_rc = 0
    if n_rc not in (0, 1, 2):
        raise CellError(f"n_rc must be 0, 1 or 2 (got {n_rc})")
    placeholder_r, placeholder_tau = np.full(n, R_NEGLIGIBLE_OHM), np.full(n, TAU_NEGLIGIBLE_S)
    r1, tau1, r2, tau2 = placeholder_r.copy(), placeholder_tau.copy(), placeholder_r.copy(), placeholder_tau.copy()
    if n_rc >= 1:
        if d.get("r_rc_ohm"):
            r, tau = _rows(d["r_rc_ohm"], n, "r_rc_ohm"), _rows(d["tau_rc_s"], n, "tau_rc_s")
        else:
            if n_rc != 1:
                raise CellError(f"n_rc = {n_rc} needs r_rc_ohm / tau_rc_s (n_rc x N)")
            r, tau = _rows(d["r1_ohm"], n, "r1_ohm"), _rows(d["tau1_s"], n, "tau1_s")
        if r.shape[0] != n_rc or r.shape != tau.shape:
            raise CellError(f"r_rc_ohm / tau_rc_s must be n_rc x N (n_rc = {n_rc}, N = {n})")
        if not (np.all(np.isfinite(r)) and np.all(r > 0) and np.all(np.isfinite(tau)) and np.all(tau > 0)):
            raise CellError("RC resistances and time constants must be finite and positive")
        r1, tau1 = r[0].copy(), tau[0].copy()
        if n_rc >= 2:
            r2, tau2 = r[1].copy(), tau[1].copy()
    return n_rc, r1, tau1, r2, tau2


def _hysteresis(d: dict, n: int):
    model, mmax, minst, rate, h0 = "none", np.zeros(n), np.zeros(n), np.ones(n), 0.0
    src = d.get("hysteresis")
    if isinstance(src, dict) and str(src.get("model") or "") not in ("none", ""):
        if str(src["model"]) != "oneStateModel":
            raise CellError(f'hysteresis.model must be "none" or "oneStateModel" (got {src["model"]})')
        model = "oneStateModel"
        mmax, minst, rate = _vec(src, "max_v", n, 0.0), _vec(src, "instantaneous_v", n, 0.0), _vec(src, "rate", n, 1.0)
        if src.get("initial_state") is not None:
            h0 = float(src["initial_state"])
        if not (np.all(np.isfinite(np.r_[mmax, minst, rate])) and np.all(mmax >= 0) and np.all(minst >= 0)
                and np.all(rate > 0)):
            raise CellError("hysteresis: max_v and instantaneous_v must be >= 0 V, rate > 0")
        if abs(h0) > 1:
            raise CellError("hysteresis.initial_state must be in [-1, 1]")
    return model, mmax, minst, rate, h0


def s0_tables() -> CellTables:
    """The S0 datasheet baseline of bms_engine.m50t_cell_params (not identified, no validity envelope)."""
    soc_bp = np.array([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
    temp_bp_k = np.array([273.15, 298.15, 318.15])
    ocv = 2.50 + (4.20 - 2.50) * soc_bp
    n, m = soc_bp.size, temp_bp_k.size
    ph_r, ph_tau = np.full(n, R_NEGLIGIBLE_OHM), np.full(n, TAU_NEGLIGIBLE_S)
    return CellTables(stage="S0", source=S0_SOURCE, capacity_ah=5.0, soc_bp=soc_bp, temp_bp_k=temp_bp_k,
                      ocv_v=np.repeat(ocv[:, None], m, axis=1), r0_ohm=np.full((n, m), 0.025), n_rc=0,
                      r1_ohm=ph_r, tau1_s=ph_tau, r2_ohm=ph_r.copy(), tau2_s=ph_tau.copy(), hyst_model="none",
                      hyst_max_v=np.zeros(n), hyst_inst_v=np.zeros(n), hyst_rate=np.ones(n), hyst_initial_state=0.0,
                      validity={}, notes="S0 baseline; replaced by identified tables (S1..S4) from Imperial M50T data")


def load_cell(stage: str = "S0", cell_file: Optional[Path] = None) -> CellTables:
    """The cell tables of a job: ``cell_file`` when given, else ``engine/plant/m50t_<stage>.json``, else (stage S0)
    the datasheet baseline. Raises CellError for a missing or unusable file."""
    stage = str(stage or "S0")
    path = Path(cell_file) if cell_file else PLANT_DIR / f"m50t_{stage.lower()}.json"
    if not path.is_file():
        if cell_file:
            raise CellError(f"plant file {path} not found")
        if stage != "S0":
            raise CellError(f"Stage {stage} not available yet ({path} missing). Run the identification study first.")
        return s0_tables()
    raw = path.read_bytes()
    d = json.loads(raw.decode("utf-8"))
    soc_bp = np.asarray(d["soc_bp"], dtype=float).ravel()
    temp_bp_k = np.asarray(d["temp_bp_k"], dtype=float).ravel()
    n, m = soc_bp.size, temp_bp_k.size
    vr = [math.inf if v is None else float(v) for v in (d.get("v_range_v") or [0, None])]
    n_rc, r1, tau1, r2, tau2 = _rc_tables(d, n)
    model, mmax, minst, rate, h0 = _hysteresis(d, n)
    citation = str(d.get("source") or "")
    return CellTables(stage=stage, source=f"file:{path}", capacity_ah=float(d["capacity_ah"]), soc_bp=soc_bp,
                      temp_bp_k=temp_bp_k, ocv_v=_nm_table(d["ocv_v"], n, m, "ocv_v"),
                      r0_ohm=_nm_table(d["r0_ohm"], n, m, "r0_ohm"), n_rc=n_rc, r1_ohm=r1, tau1_s=tau1, r2_ohm=r2,
                      tau2_s=tau2, hyst_model=model, hyst_max_v=mmax, hyst_inst_v=minst, hyst_rate=rate,
                      hyst_initial_state=h0, v_range_v=(vr[0], vr[1] if len(vr) > 1 else math.inf),
                      validity=d.get("validity") if isinstance(d.get("validity"), dict) else {},
                      notes=str(d.get("notes") or ""), file=str(path), file_sha256=hashlib.sha256(raw).hexdigest(),
                      source_citation=citation)
