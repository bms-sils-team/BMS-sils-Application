"""Plant validity gate for Tier B verdicts (dependency-aware).

Every identified cell parameter stage declares where its model was validated against
hold-out measurements. Two forms are accepted:

* v2 map (rule "strict-per-bin v2", engine/plant/m50t_<stage>.json written from
  2026-11-02): ``validity.map`` is a list of validated SOC bins
  ``{soc_lo, soc_hi, c_rate_lo, c_rate_hi, n_counted, holdouts}``; a bin is listed only when
  every counted hold-out with >= 60 s in it meets the criteria there, and its C-rate range is
  the per-cell C-rate range those hold-outs covered in that bin. ``validity.empty`` is true
  when no bin is validated. ``validity.temperature_c`` is the validated temperature range.
* v1 box (older plant files and results): ``soc``, ``current_c_rate``, ``temperature_c``
  ranges, optionally ``empty``.

Whether a verdict depends on the validity depends on what the verdict is about:

* Plant-dependent checks: the checks of requirements with kind ``outcome`` (bounds on
  true plant quantities, e.g. max_group_voltage_v <= 4.25 V on the continuous plant
  log). Their value is a prediction of the cell model, so outside the validated region (or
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

``evaluate_plant_validity`` is the pure evaluation; ``gate_plant_dependent`` applies it to
the checks. Neither reads the DUT.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable, Optional

import numpy as np

from .checks import INCONCLUSIVE, PASS, CheckResult

INSIDE, OUTSIDE, UNVALIDATED, UNKNOWN = "inside", "outside", "unvalidated", "unknown"
ENVELOPE_KEYS = ("soc", "current_c_rate", "temperature_c")
GATED_CHECKS = ("CHK-OUTCOME-BOUND",)
MAP_RULE = "strict-per-bin v2"
TOL = 1e-6                      # SOC and C-rate tolerance at the bin / box edges
TOL_TEXT = "1e-6"               # TOL as written in the texts
EDGE_TEXT = f"closed intervals, as the gate checks them: SOC and C-rate edges inclusive within {TOL_TEXT}"


# ----------------------------------------------------------------------------- declared validity
def _dict_list(x) -> list[dict]:
    """jsonencode writes a 1-element MATLAB struct array as an object: normalise to a list of dicts."""
    if x is None:
        return []
    if isinstance(x, dict):
        return [x]
    return [v for v in x if isinstance(v, dict)]


def _f(x, default: float) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return default if np.isnan(v) else v


def validity_kind(validity: Optional[dict]) -> str:
    """"none" (no validity declared), "map" (v2 per-bin map) or "box" (v1 ranges)."""
    if not validity:
        return "none"
    if "map" in validity or str(validity.get("rule", "")).startswith("strict-per-bin"):
        return "map"
    return "box"


def map_bins(validity: Optional[dict]) -> list[dict]:
    """Validated bins of a v2 map, normalised and sorted by SOC.

    A bin without a C-rate bound in one direction allows 0 there (rule 2: "charge limit 0 if
    none charges there"); holdouts is always a list of strings; entries explicitly marked
    ``validated: false`` are not bins of the map."""
    out = []
    for b in _dict_list((validity or {}).get("map")):
        if b.get("validated") is False:
            continue
        try:
            lo, hi = float(b["soc_lo"]), float(b["soc_hi"])
        except (KeyError, TypeError, ValueError):
            continue
        clo, chi = _f(b.get("c_rate_lo"), 0.0), _f(b.get("c_rate_hi"), 0.0)
        hold = b.get("holdouts")
        hold = [hold] if isinstance(hold, str) else list(hold or [])
        out.append({"soc_lo": lo, "soc_hi": hi, "c_rate_lo": min(clo, chi), "c_rate_hi": max(clo, chi),
                    "n_counted": int(_f(b.get("n_counted"), len(hold))), "holdouts": [str(h) for h in hold]})
    return sorted(out, key=lambda b: (b["soc_lo"], b["soc_hi"]))


def map_is_empty(validity: Optional[dict]) -> bool:
    return bool((validity or {}).get("empty") is True or not map_bins(validity))


def map_coverage(validity: Optional[dict]) -> float:
    """Rule 3 coverage: sum over validated bins of bin width x C-rate range width."""
    if map_is_empty(validity):
        return 0.0
    return float(sum((b["soc_hi"] - b["soc_lo"]) * (b["c_rate_hi"] - b["c_rate_lo"]) for b in map_bins(validity)))


def in_map(bins: list[dict], soc, c_rate, tol: float = TOL) -> np.ndarray:
    """Element-wise: is (soc, c_rate) inside a validated bin, with the C-rate in that bin's range?
    Bin edges are closed with the tolerance, so a sample on the edge between a validated and an
    unvalidated bin counts as inside the validated one."""
    soc, c = np.broadcast_arrays(np.asarray(soc, float), np.asarray(c_rate, float))
    ok = np.zeros(soc.shape, bool)
    for b in bins:
        ok |= ((soc >= b["soc_lo"] - tol) & (soc <= b["soc_hi"] + tol)
               & (c >= b["c_rate_lo"] - tol) & (c <= b["c_rate_hi"] + tol))
    return ok


def map_violation(bins: list[dict], soc: float, c_rate: float, tol: float = TOL) -> Optional[str]:
    """None when the point is inside the map, else why not (for the issues and the generator notes)."""
    if bool(in_map(bins, soc, c_rate, tol)):
        return None
    holding = [b for b in bins if b["soc_lo"] - tol <= soc <= b["soc_hi"] + tol]
    if not holding:
        return f"SOC {soc:.4f} is in no validated bin"
    ranges = ", ".join(f"[{b['c_rate_lo']:+.3f}, {b['c_rate_hi']:+.3f}] C in bin [{b['soc_lo']:.2f}, {b['soc_hi']:.2f}]"
                       for b in holding)
    return f"C-rate {c_rate:+.3f} C outside {ranges}"


def validity_text(validity: Optional[dict]) -> str:
    """One-line description of the declared validity (CLI, app, generator notes, report).

    v2 map bins are written as the closed intervals the gate checks ([soc_lo, soc_hi] and
    [c_rate_lo, c_rate_hi], each edge inclusive within TOL), and the text says so; the
    identification assigns samples to half-open SOC bins [lo, hi) (last bin closed), which is
    how the report's per-bin table writes them. C-rates are written with 3 decimals, as in the
    report's per-bin table and in map_violation."""
    kind = validity_kind(validity)
    if kind == "none":
        return "no validity envelope declared"
    t = validity.get("temperature_c")
    temp = f", {_f(t[0], np.nan):g}..{_f(t[1], np.nan):g} degC" if isinstance(t, (list, tuple)) and len(t) == 2 else ""
    if kind == "map":
        rule = validity.get("rule") or MAP_RULE
        if map_is_empty(validity):
            return f"validity map ({rule}) empty: no SOC bin is validated"
        bins = "; ".join(f"SOC [{b['soc_lo']:.2f}, {b['soc_hi']:.2f}] {b['c_rate_lo']:+.3f}..{b['c_rate_hi']:+.3f} C"
                         for b in map_bins(validity))
        return f"validity map ({rule}): {bins}{temp} ({EDGE_TEXT})"
    if validity.get("empty") is True:
        return "validity box empty"
    s, c = validity.get("soc", [0, 1]), validity.get("current_c_rate", [None, None])
    return f"validity box SOC [{_f(s[0], 0):g}, {_f(s[1], 1):g}], current [{_f(c[0], -np.inf):+g}, {_f(c[1], np.inf):+g}] C{temp}"


# ----------------------------------------------------------------------------- run evaluation
def _cell_soc_bounds(soc0) -> tuple[float, float]:
    """min / max initial cell SOC of a pack.initial_soc entry (scalar, per group or per cell)."""
    vals = np.asarray(soc0 if soc0 is not None else 0.5, dtype=float).ravel()
    return float(vals.min()), float(vals.max())


def group_initial_socs(pack: dict) -> list[tuple[int, list[float]]]:
    """[(group number from 1, distinct initial cell SOCs of that group)] from pack.initial_soc:
    a scalar (every cell), a list (one value per group, cycled over Ns) or Ns x Np rows."""
    raw = pack.get("initial_soc", 0.5)
    raw = 0.5 if raw is None else raw
    if isinstance(raw, (int, float, np.floating, np.integer)):
        rows = [[float(raw)]]
    else:
        rows = [[float(v) for v in (r if isinstance(r, (list, tuple, np.ndarray)) else [r])] for r in raw] or [[0.5]]
    ns = int(pack.get("ns") or len(rows))
    return [(k + 1, sorted(set(rows[k % len(rows)]))) for k in range(ns)]


DEVIATION_KEYS = ("capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct")


def _cell_rows(x, ns: int, np_cells: int) -> Optional[np.ndarray]:
    """A pack entry as the engine reads it (run_job expand_pack): a scalar for every cell, Ns x Np rows, or (initial SOC)
    one value per group cycled over Ns; a flat list of Ns x Np values in MATLAB column order. None when unreadable."""
    try:
        a = np.asarray(0.0 if x is None else x, dtype=float)
    except (TypeError, ValueError):
        return None
    if a.ndim == 0:
        return np.full((ns, np_cells), float(a))
    if a.ndim == 1:
        if a.size == ns * np_cells and np_cells > 1 and a.size != ns:
            return a.reshape((ns, np_cells), order="F")
        return np.array([[float(a[k % a.size])] * np_cells for k in range(ns)]) if a.size else None
    if a.ndim == 2 and a.shape[1] == np_cells and a.shape[0] >= 1:
        return np.array([a[k % a.shape[0]] for k in range(ns)])
    return None


def unequal_cells(pack: dict) -> tuple[list[str], list[str]]:
    """Parallel groups whose cells differ, from the job's pack: (``circulating``, ``split``).

    ``circulating``: cells of a group start at different SOCs or have different OCV deviations, so currents circulate
    between them even at zero pack current; the logged pack current then bounds no cell current. ``split``: cells differ
    only in capacity, R0, RC resistance or time constant, so they share the pack current unequally (by about the size of
    the deviations: a few percent with the measured spread, more with the larger spreads the app allows). The gate's
    per-cell C-rate and SOC are the equal split of the pack current (plant.csv logs no cell current), exact only for
    identical cells."""
    np_cells = int(pack.get("np", 1) or 1)
    ns = int(pack.get("ns") or 1)
    if np_cells <= 1:
        return [], []
    circ, split = [], []

    def _spread(rows: Optional[np.ndarray], what: str, out: list, unit: str = "") -> None:
        if rows is None:
            out.append(f"{what} unreadable")
            return
        for k, row in enumerate(rows, 1):
            lo, hi = float(np.min(row)), float(np.max(row))
            if hi - lo > 1e-9:
                out.append(f"group {k} {what} {lo:g}..{hi:g}{unit}")

    _spread(_cell_rows(pack.get("initial_soc", 0.5), ns, np_cells), "initial SOC", circ)
    dev = pack.get("deviation") or {}
    for key in DEVIATION_KEYS:
        _spread(_cell_rows(dev.get(key), ns, np_cells), key, circ if key == "ocv_pct" else split, " %")
    return circ, split


def _unequal_cells_check(pack: dict, env: dict) -> None:
    """Applied by the evaluation once its status is known: cells of a parallel group that differ in initial SOC or OCV make
    the per-cell current unbounded by the log, so a run cannot be shown inside (status unknown, gated PLANT_UNVALIDATED);
    cells that differ only in capacity / resistance / time constant make the equal split approximate (``approximation``,
    shown with the status, which is kept)."""
    circ, split = unequal_cells(pack)
    if circ:
        why = ("cells of a parallel group differ in initial SOC or OCV (" + "; ".join(circ) + "): currents circulate between "
               "them, which plant.csv does not log, so the per-cell C-rate cannot be checked against the validity (the equal "
               "split of the pack current is not a bound)")
        if env["status"] == INSIDE:
            env["status"] = UNKNOWN
        env["issues"].append(why)
    elif split:
        env["approximation"] = ("unequal cells (" + "; ".join(split) + "): the per-cell C-rate and SOC are the equal split of "
                                "the pack current; with these deviations the cells' own currents differ from it (plant.csv "
                                "logs no cell current)")


def _charge_fraction(plant: dict, capacity_ah: float, np_cells: int) -> np.ndarray:
    """Coulomb-counted SOC change per cell (pack current shared equally by the Np cells)."""
    i = np.asarray(plant["i_pack_a"], float)
    tt = np.asarray(plant["t"], float)
    return np.concatenate([[0.0], np.cumsum(0.5 * (i[1:] + i[:-1]) * np.diff(tt))]) / (float(capacity_ah) * np_cells * 3600.0)


NO_SAMPLE = "the judged part of the run holds no plant sample: SOC and current not evaluated"


def _no_sample(plant: dict) -> bool:
    """True for a plant log without a sample: the judged part of a run that is judged on no tick, because its first
    command from outside came in its first tick (bms_core.tier_b.judge_tier_b_full cuts both logs there). Such a part
    has no SOC and no current to place in the validity: the evaluation says so, as it does without a plant log."""
    return np.size(plant.get("t", ())) == 0 or np.size(plant.get("i_pack_a", ())) == 0


def _not_evaluated(env: dict, why: str) -> dict:
    """The envelope of a run whose SOC and current cannot be evaluated: outside when the temperature already is, else
    unknown, with the reason as its last issue."""
    outside = bool(env["issues"])
    env["issues"].append(why)
    env["status"] = OUTSIDE if outside else UNKNOWN
    return env


def _check_temperature(validity: dict, pack: dict, env: dict) -> None:
    t_lo, t_hi = validity.get("temperature_c") or [-np.inf, np.inf]
    t_lo, t_hi = _f(t_lo, -np.inf), _f(t_hi, np.inf)
    temp = float(pack.get("temperature_c", 25.0))
    env["measured"]["temperature_c"] = [temp, temp]
    if temp < t_lo - 1e-9 or temp > t_hi + 1e-9:
        env["issues"].append(f"temperature {temp:g} C outside [{t_lo:g}, {t_hi:g}] C")


def evaluate_plant_validity(validity: Optional[dict], capacity_ah: Optional[float], job: dict, plant: Optional[dict],
                            *, stage: Optional[str] = None) -> dict:
    """Envelope status of one closed-loop run (pure evaluation, no verdict).

    Returns ``{"status": inside|outside|unvalidated|unknown, "stage", "basis", "declared",
    "measured": {"soc", "c_rate", "temperature_c"}, "issues": [...]}`` plus, for a v2 map
    run that leaves it, ``first_violation`` {t_s, group, soc0, soc, c_rate, reason}.

    SOC is Coulomb-counted per cell from the job's initial SOC (every distinct initial SOC of
    every group) with the pack current shared equally by the Np cells and the stage capacity;
    the C-rate is that per-cell current relative to the stage capacity; the temperature is
    the fixed pack temperature (the plant has no thermal model; a temperature profile in the
    stimulus only changes what the DUT's sensor reports). The equal split is exact for
    identical cells; for a parallel group whose cells differ (unequal_cells): in initial SOC
    or OCV, currents circulate between them and the run cannot be shown inside (an inside
    result becomes ``unknown`` with the reason in the issues); in capacity, resistance or time
    constant only, the result is kept and ``approximation`` says that it is approximate.

    v2 map: inside when every plant sample of every group lies in a validated SOC bin with its
    C-rate in that bin's range (TOL at the edges); the first violating sample is reported.
    v1 box: inside when the SOC, C-rate and temperature ranges of the run lie in the box.
    """
    pack = job.get("pack", {}) or {}
    stage = stage if stage is not None else pack.get("cell_stage")
    env = {"status": UNKNOWN, "stage": stage, "basis": "", "declared": None, "measured": {}, "issues": []}
    kind = validity_kind(validity)
    if kind == "none":
        env.update(status=UNVALIDATED, basis="unvalidated",
                   issues=["the cell parameter stage declares no validity envelope"])
        return env
    if kind == "map":
        return _evaluate_map(validity, capacity_ah, pack, plant, env)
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
    _check_temperature(validity, pack, env)

    if plant is None or not capacity_ah:
        return _not_evaluated(env, "no plant log or stage capacity: SOC and current not evaluated")
    if _no_sample(plant):
        return _not_evaluated(env, NO_SAMPLE)

    i = np.asarray(plant["i_pack_a"], float)
    c_rate = i / (float(capacity_ah) * np_cells)
    c_lo, c_hi = validity.get("current_c_rate", [-np.inf, np.inf])
    measured["c_rate"] = [round(float(c_rate.min()), 3), round(float(c_rate.max()), 3)]
    if c_rate.min() < c_lo - TOL or c_rate.max() > c_hi + TOL:
        issues.append(f"current {c_rate.min():+.2f}..{c_rate.max():+.2f} C outside [{c_lo:+g}, {c_hi:+g}] C")

    s_lo, s_hi = validity.get("soc", [0.0, 1.0])
    s0_min, s0_max = _cell_soc_bounds(pack.get("initial_soc", 0.5))
    dq = _charge_fraction(plant, capacity_ah, np_cells)
    soc_min, soc_max = s0_min + float(dq.min()), s0_max + float(dq.max())
    measured["soc"] = [round(soc_min, 4), round(soc_max, 4)]
    if soc_min < s_lo - TOL or soc_max > s_hi + TOL:
        issues.append(f"SOC {soc_min:.3f}..{soc_max:.3f} outside [{s_lo:g}, {s_hi:g}]")

    env["status"] = OUTSIDE if issues else INSIDE
    _unequal_cells_check(pack, env)
    return env


def _evaluate_map(validity: dict, capacity_ah: Optional[float], pack: dict, plant: Optional[dict], env: dict) -> dict:
    bins = map_bins(validity)
    rule = validity.get("rule") or MAP_RULE
    env["basis"] = str(validity.get("basis") or rule)
    env["declared"] = {"rule": rule, "map": bins, "temperature_c": validity.get("temperature_c"), "empty": map_is_empty(validity)}
    if map_is_empty(validity):
        env.update(status=UNVALIDATED,
                   issues=[f"the stage's validity map ({rule}) is empty: no SOC bin is validated by every counted hold-out"])
        return env
    np_cells = int(pack.get("np", 1))
    issues, measured = env["issues"], env["measured"]
    _check_temperature(validity, pack, env)
    if plant is None or not capacity_ah:
        return _not_evaluated(env, "no plant log or stage capacity: SOC and current not evaluated")
    if _no_sample(plant):
        return _not_evaluated(env, NO_SAMPLE)

    t = np.asarray(plant["t"], float)
    c_rate = np.asarray(plant["i_pack_a"], float) / (float(capacity_ah) * np_cells)
    dq = _charge_fraction(plant, capacity_ah, np_cells)
    measured["c_rate"] = [round(float(c_rate.min()), 3), round(float(c_rate.max()), 3)]
    first = None
    soc_min, soc_max = np.inf, -np.inf
    for group, socs in group_initial_socs(pack):
        for s0 in socs:
            soc = s0 + dq
            soc_min, soc_max = min(soc_min, float(soc.min())), max(soc_max, float(soc.max()))
            ok = in_map(bins, soc, c_rate)
            if ok.all():
                continue
            k = int(np.argmin(ok))                        # first sample outside for this cell
            if first is None or t[k] < first["t_s"] - 1e-12:
                first = {"t_s": float(t[k]), "group": group, "soc0": s0, "soc": float(soc[k]), "c_rate": float(c_rate[k]),
                         "reason": map_violation(bins, float(soc[k]), float(c_rate[k])),
                         "n_outside": int((~ok).sum()), "n_samples": int(ok.size)}
    measured["soc"] = [round(soc_min, 4), round(soc_max, 4)]
    if first is not None:
        env["first_violation"] = first
        issues.append(f"first sample outside the validity map at t = {first['t_s']:.2f} s, group {first['group']} "
                      f"(initial SOC {first['soc0']:g}): SOC {first['soc']:.4f}, C-rate {first['c_rate']:+.3f} C "
                      f"({first['reason']}); {first['n_outside']} of {first['n_samples']} samples of that cell outside")
    env["status"] = OUTSIDE if issues else INSIDE
    _unequal_cells_check(pack, env)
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
    if env.get("approximation"):
        out += f" (approximate: {env['approximation']})"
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
        approx = f" (approximate: {env['approximation']})" if env.get("approximation") else ""
        return checks + [CheckResult("CHK-PLANT-VALIDITY", rid, PASS, expected=declared, measured=measured, reason_code="OK",
                                     reason=f"run inside the validity envelope of stage {env.get('stage')}{approx}: {basis}",
                                     basis=basis)]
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
