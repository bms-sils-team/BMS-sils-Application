"""Plant validity gate for Tier B verdicts (dependency-aware).

Every cell parameter stage declares the envelope in which its model was validated
against hold-out measurements (SOC, per-cell C-rate, temperature). Whether a verdict
depends on that envelope depends on what the verdict is about:

* Plant-dependent checks: the checks of requirements with kind ``outcome`` (bounds on
  true plant quantities, e.g. max_group_voltage_v <= 4.25 V on the continuous plant
  log). Their value is a prediction of the cell model, so outside the envelope (or
  with an unvalidated stage) each CHK-OUTCOME-BOUND becomes INCONCLUSIVE
  (PLANT_OUT_OF_VALIDITY / PLANT_UNVALIDATED) with its measured value kept as evidence,
  and one run-level CHK-PLANT-VALIDITY (req_id = the outcome requirement ids) records the
  envelope verdict: INCONCLUSIVE outside, PASS inside.
* DUT-behaviour checks (trip / recovery timing, FET formula, fault mask, fail-safe,
  reference trace, condition reached) are judged on the DUT inputs that were logged, so
  they hold for those inputs whatever the plant accuracy. Physical cutoff / resume
  depends on the actuator model, not on the cell parameters. Neither is gated.

A run without outcome requirements gets no CHK-PLANT-VALIDITY check; its envelope status
is run information (run record ``results.plant_envelope``, report column, limitations
line), never a PASS check.

``evaluate_plant_validity`` is the pure envelope evaluation; ``gate_plant_dependent``
applies it to the checks. Neither reads the DUT.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable, Optional

import numpy as np

from .checks import INCONCLUSIVE, PASS, CheckResult

INSIDE, OUTSIDE, UNVALIDATED, UNKNOWN = "inside", "outside", "unvalidated", "unknown"
ENVELOPE_KEYS = ("soc", "current_c_rate", "temperature_c")
GATED_CHECKS = ("CHK-OUTCOME-BOUND",)


def _cell_soc_bounds(soc0) -> tuple[float, float]:
    """min / max initial cell SOC of a pack.initial_soc entry (scalar, per group or per cell)."""
    vals = np.asarray(soc0 if soc0 is not None else 0.5, dtype=float).ravel()
    return float(vals.min()), float(vals.max())


def evaluate_plant_validity(validity: Optional[dict], capacity_ah: Optional[float], job: dict, plant: Optional[dict],
                            *, stage: Optional[str] = None) -> dict:
    """Envelope status of one closed-loop run (pure evaluation, no verdict).

    Returns ``{"status": inside|outside|unvalidated|unknown, "stage", "basis", "declared",
    "measured": {"soc", "c_rate", "temperature_c"}, "issues": [...]}``.

    SOC is Coulomb-counted per cell from the run's initial SOC with the pack current shared
    equally by the Np cells (min over the emptiest cell, max over the fullest one); the
    C-rate is the per-cell current relative to the stage capacity; the temperature is the
    fixed pack temperature (the plant has no thermal model; a temperature profile in the
    stimulus only changes what the DUT's sensor reports).
    """
    pack = job.get("pack", {}) or {}
    stage = stage if stage is not None else pack.get("cell_stage")
    env = {"status": UNKNOWN, "stage": stage, "basis": "", "declared": None, "measured": {}, "issues": []}
    if not validity:
        env.update(status=UNVALIDATED, basis="unvalidated",
                   issues=["the cell parameter stage declares no validity envelope"])
        return env
    env["basis"] = str(validity.get("basis", "unvalidated"))
    env["declared"] = {k: validity.get(k) for k in ENVELOPE_KEYS}
    if validity.get("empty") is True:
        # derive_envelope found no passing hold-out pair: the placeholder box soc [0 0] /
        # current [0 0] is not an envelope (a rested run at SOC 0 would otherwise be "inside")
        env.update(status=UNVALIDATED, issues=["the stage's derived envelope is empty: no hold-out meets the criteria"])
        return env
    np_cells = int(pack.get("np", 1))
    issues = env["issues"]
    measured = env["measured"]

    t_lo, t_hi = validity.get("temperature_c", [-np.inf, np.inf])
    temp = float(pack.get("temperature_c", 25.0))
    measured["temperature_c"] = [temp, temp]
    if temp < t_lo - 1e-9 or temp > t_hi + 1e-9:
        issues.append(f"temperature {temp:g} C outside [{t_lo:g}, {t_hi:g}] C")

    if plant is None or not capacity_ah:
        outside = bool(issues)
        issues.append("no plant log or stage capacity: SOC and current not evaluated")
        env["status"] = OUTSIDE if outside else UNKNOWN
        return env

    i = np.asarray(plant["i_pack_a"], float)
    tt = np.asarray(plant["t"], float)
    c_rate = i / (float(capacity_ah) * np_cells)
    c_lo, c_hi = validity.get("current_c_rate", [-np.inf, np.inf])
    measured["c_rate"] = [round(float(c_rate.min()), 3), round(float(c_rate.max()), 3)]
    if c_rate.min() < c_lo - 1e-6 or c_rate.max() > c_hi + 1e-6:
        issues.append(f"current {c_rate.min():+.2f}..{c_rate.max():+.2f} C outside [{c_lo:+g}, {c_hi:+g}] C")

    s_lo, s_hi = validity.get("soc", [0.0, 1.0])
    s0_min, s0_max = _cell_soc_bounds(pack.get("initial_soc", 0.5))
    dq = np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(tt))]) / (float(capacity_ah) * np_cells * 3600.0)
    soc_min, soc_max = s0_min + float(dq.min()), s0_max + float(dq.max())
    measured["soc"] = [round(soc_min, 4), round(soc_max, 4)]
    if soc_min < s_lo - 1e-6 or soc_max > s_hi + 1e-6:
        issues.append(f"SOC {soc_min:.3f}..{soc_max:.3f} outside [{s_lo:g}, {s_hi:g}]")

    env["status"] = OUTSIDE if issues else INSIDE
    return env


def envelope_summary(env: Optional[dict]) -> str:
    """One-line human-readable envelope status (report column, CLI)."""
    if not env:
        return "n/a"
    m = env.get("measured") or {}
    head = str(env.get("status", "?")) + (f" ({env['stage']})" if env.get("stage") else "")
    parts = [head]
    if m.get("soc"):
        parts.append(f"SOC {m['soc'][0]:.3f}..{m['soc'][1]:.3f}")
    if m.get("c_rate"):
        parts.append(f"{m['c_rate'][0]:+.2f}..{m['c_rate'][1]:+.2f} C")
    if m.get("temperature_c"):
        parts.append(f"{m['temperature_c'][0]:g} degC")
    out = ", ".join(parts)
    if env.get("issues"):
        out += ": " + "; ".join(env["issues"])
    return out


def gate_plant_dependent(checks: Iterable[CheckResult], env: Optional[dict], outcome_req_ids: list[str]) -> list[CheckResult]:
    """Apply the envelope to the plant-dependent checks only.

    ``outcome_req_ids``: the scenario's usable requirements of kind ``outcome``. Without
    any, the checks are returned unchanged and no CHK-PLANT-VALIDITY is added. Outside
    the envelope (or unvalidated / unknown) every PASS or FAIL CHK-OUTCOME-BOUND becomes
    INCONCLUSIVE with its expected / measured evidence kept; an outcome check that is
    already INCONCLUSIVE (undefined bound, missing plant log) keeps its own, more specific
    reason.
    """
    checks = list(checks)
    if not outcome_req_ids:
        return checks
    env = env or {"status": UNKNOWN, "basis": "", "issues": ["the engine recorded no cell validity envelope for this run"]}
    status = env.get("status", UNKNOWN)
    rid = ",".join(outcome_req_ids)
    basis = env.get("basis") or "unvalidated"
    declared, measured = env.get("declared"), env.get("measured") or {}
    if status == INSIDE:
        return checks + [CheckResult("CHK-PLANT-VALIDITY", rid, PASS, expected=declared, measured=measured, reason_code="OK",
                                     reason=f"run inside the validity envelope of stage {env.get('stage')}: {basis}", basis=basis)]
    code = "PLANT_OUT_OF_VALIDITY" if status == OUTSIDE else "PLANT_UNVALIDATED"
    why = "; ".join(env.get("issues") or []) or status
    out = []
    for c in checks:
        if c.check_id in GATED_CHECKS and c.req_id in outcome_req_ids and c.verdict != INCONCLUSIVE:
            c = replace(c, verdict=INCONCLUSIVE, reason_code=code,
                        reason=f"plant-dependent bound not judged, the cell model is not validated for this run ({why}); "
                               f"the plant log alone gave {c.verdict} ({c.reason_code})")
        out.append(c)
    out.append(CheckResult("CHK-PLANT-VALIDITY", rid, INCONCLUSIVE, expected=declared, measured=measured, reason_code=code,
                           reason=why, basis=basis))
    return out
