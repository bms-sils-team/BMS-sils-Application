"""Plant validity gate for Tier B verdicts.

A closed-loop verdict is only as good as the plant it was produced with. Every cell
parameter stage declares the envelope in which it was validated (SOC, current C-rate,
temperature). If a run leaves that envelope the verdict is INCONCLUSIVE
(PLANT_OUT_OF_VALIDITY), never PASS or FAIL. The check reads the envelope the engine
recorded for the run, the job (pack / stimulus) and the plant log; it never reads the DUT.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .checks import INCONCLUSIVE, PASS, CheckResult


def _coulomb_soc(t: np.ndarray, i: np.ndarray, soc0: float, capacity_ah: float, np_cells: int) -> np.ndarray:
    q = capacity_ah * np_cells * 3600.0
    dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(t))])
    return soc0 + dq / q


def evaluate_plant_validity(validity: Optional[dict], capacity_ah: Optional[float], job: dict, plant: Optional[dict],
                            req_ids: list[str]) -> list[CheckResult]:
    rid = ",".join(req_ids) if req_ids else "PLANT"
    if not validity:
        return [CheckResult("CHK-PLANT-VALIDITY", rid, INCONCLUSIVE, reason_code="PLANT_UNVALIDATED",
                            reason="the cell parameter stage declares no validity envelope", basis="unvalidated")]
    basis = str(validity.get("basis", "unvalidated"))
    pack = job.get("pack", {})
    np_cells = int(pack.get("np", 1))
    issues = []
    measured = {}

    t_lo, t_hi = validity.get("temperature_c", [-np.inf, np.inf])
    temp = float(pack.get("temperature_c", 25.0))
    # the plant is simulated at the fixed pack temperature; a temperature *profile* in the
    # stimulus only changes what the DUT's sensor reports (decision 2: no thermal model)
    t_min = t_max = temp
    measured["temperature_c"] = [t_min, t_max]
    if t_min < t_lo - 1e-9 or t_max > t_hi + 1e-9:
        issues.append(f"temperature {t_min:g}..{t_max:g} C outside [{t_lo:g}, {t_hi:g}]")

    if plant is not None and capacity_ah:
        i = np.asarray(plant["i_pack_a"], float)
        tt = np.asarray(plant["t"], float)
        c_rate = i / (capacity_ah * np_cells)
        c_lo, c_hi = validity.get("current_c_rate", [-np.inf, np.inf])
        measured["c_rate"] = [round(float(c_rate.min()), 3), round(float(c_rate.max()), 3)]
        if c_rate.min() < c_lo - 1e-6 or c_rate.max() > c_hi + 1e-6:
            issues.append(f"current {c_rate.min():+.2f}..{c_rate.max():+.2f} C outside [{c_lo:+g}, {c_hi:+g}] C")
        s_lo, s_hi = validity.get("soc", [0.0, 1.0])
        soc0 = pack.get("initial_soc", 0.5)
        groups = soc0 if isinstance(soc0, list) else [[soc0]]
        soc_min, soc_max = np.inf, -np.inf
        for g in groups:
            g0 = float(np.mean(g)) if isinstance(g, list) else float(g)
            s = _coulomb_soc(tt, i, g0, capacity_ah, np_cells)
            soc_min, soc_max = min(soc_min, float(s.min())), max(soc_max, float(s.max()))
        measured["soc"] = [round(soc_min, 4), round(soc_max, 4)]
        if soc_min < s_lo - 1e-6 or soc_max > s_hi + 1e-6:
            issues.append(f"SOC {soc_min:.3f}..{soc_max:.3f} outside [{s_lo:g}, {s_hi:g}]")

    if issues:
        return [CheckResult("CHK-PLANT-VALIDITY", rid, INCONCLUSIVE, reason_code="PLANT_OUT_OF_VALIDITY",
                            reason="; ".join(issues), expected={k: validity.get(k) for k in ("soc", "current_c_rate", "temperature_c")},
                            measured=measured, basis=basis)]
    return [CheckResult("CHK-PLANT-VALIDITY", rid, PASS, expected={k: validity.get(k) for k in ("soc", "current_c_rate", "temperature_c")},
                        measured=measured, reason_code="OK", reason=f"plant stage validity basis: {basis}", basis=basis)]
