"""Comparison metrics of a simulated parallel group against a measured record: pure functions on arrays.

Nothing here reads or writes a file, and nothing here holds a threshold of a criterion: the thresholds come in with
the criteria (``apply_criteria``). The numbers that are part of how a quantity is defined are arguments: the SOC
window of the core, the width of a SOC bin and the seconds a bin needs default to those of the platform's
identification (bms_engine.ident.validate_ecm and derive_validity_map), the current below which a ratio to the group
current is not defined to 1 A, and the part of it the branch currents must sum to, to 0.5. ``definitions`` writes
them into a result.

Conventions
* An error is simulated minus measured (or simulated minus reconciled). Voltages in V, errors of a voltage in mV,
  currents in A (+charge), shares in percentage points.
* A mask picks the samples of a quantity. The seconds of a mask are the forward steps t[k + 1] - t[k] of its samples
  whose next sample is in the mask too (``sample_seconds``): the last sample of a stretch stands for 0 s, as in
  validate_ecm, and no time outside the mask is counted.
* SOC means the mean of the simulated cell SOCs of a sample. A bin of width 0.1 holds lo <= SOC < hi, the last one
  also SOC 1. The core of a set of samples are those whose SOC lies in the core window; the voltage, the closure and
  the branch currents are each given for all samples of a mask (``all``) and for its core (``core``).
* The group current I is the current the simulation was driven with: the caller hands it in (the module current of
  the record, or one made from the branch currents). The measured branch currents do not sum to it exactly.
  ``closure`` reports that difference, and the branch currents are compared after one of two reconciliations with
  the group current: multiplicative (i_k * I / sum_j i_j: a common gain error of the branch sensors) and additive
  (i_k - (sum_j i_j - I) / N: a common offset). Both sum to I. Where the branch currents handed in already sum to
  I, the closure is zero and both reconciliations leave them as they are.
* A value that cannot be computed is None and its block says why under ``not_assessable``; ``apply_criteria`` turns
  that into the verdict "not assessable" with the reason.
* ``worst_cell`` and ``worst_bin`` hold the largest value over the cells, or over the assessed SOC bins, so that a
  criterion can name one number for "every cell" or "every bin".
"""

from __future__ import annotations

import math
import re
from typing import Optional

import numpy as np

SCHEMA = "bms-sils/module-check/1"
WITHIN, OUTSIDE, NOT_ASSESSABLE = "within", "outside", "not assessable"

CORE_SOC = (0.1, 0.9)            # the core window of the model SOC (validate_ecm SocWindow)
SOC_BIN_WIDTH = 0.1              # validate_ecm BinWidth
MIN_BIN_SECONDS = 60.0           # derive_validity_map MinDurationS: a bin with less is not assessed
MIN_CURRENT_A = 1.0              # below this group current a ratio to the current (a share, the gain) is not defined
MIN_SUM_FRACTION = 0.5           # ... nor where the measured branch currents sum to less than this part of it

_NO_SAMPLE = "no sample in the mask"         # the reason of every block whose mask picks nothing


# ----------------------------------------------------------------------------------------------- arrays and masks
def _vector(x, name: str) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    if a.ndim != 1:
        raise ValueError(f"{name} must be one value per sample, got shape {a.shape}")
    return a


def _matrix(x, n: int, name: str) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    if a.ndim != 2 or a.shape[0] != n or a.shape[1] < 1:
        raise ValueError(f"{name} must be {n} samples x N cells, got shape {a.shape}")
    return a


def _mask(mask, n: int) -> np.ndarray:
    if mask is None:
        return np.ones(n, dtype=bool)
    m = np.asarray(mask)
    if m.dtype != bool or m.shape != (n,):
        raise ValueError(f"a mask must be {n} booleans, got {m.dtype} of shape {m.shape}")
    return m


def _finite(a: np.ndarray, m: np.ndarray, name: str) -> None:
    if not np.all(np.isfinite(a[m])):
        raise ValueError(f"{name} holds a value that is not finite in the samples of the mask")


def sample_seconds(t_s, mask=None) -> np.ndarray:
    """Seconds every sample stands for inside ``mask``: the forward step to the next sample when that one is in the
    mask too, else 0 (a sample outside the mask: 0)."""
    t = _vector(t_s, "t_s")
    m = _mask(mask, t.size)
    out = np.zeros(t.size)
    if t.size > 1:
        both = m[:-1] & m[1:]
        out[:-1][both] = np.diff(t)[both]
    return out


def core_mask(soc_mean, core=CORE_SOC) -> np.ndarray:
    """The samples whose SOC lies in the core window, both ends included."""
    s = _vector(soc_mean, "soc_mean")
    return (s >= core[0]) & (s <= core[1])


def soc_bin_index(soc_mean, bin_width: float = SOC_BIN_WIDTH) -> np.ndarray:
    """The 0-based SOC bin of every sample: bin b holds b * width <= SOC < (b + 1) * width; a SOC below 0 falls in the
    first bin, SOC 1 and above in the last (validate_ecm: floor(soc / width + 1e-9))."""
    nb = int(round(1.0 / bin_width))
    return np.clip(np.floor(_vector(soc_mean, "soc_mean") / bin_width + 1e-9).astype(int), 0, nb - 1)


# ----------------------------------------------------------------------------------------------- voltage
def voltage_error(v_sim_v, v_meas_v, mask=None, t_s=None) -> dict:
    """RMSE, largest |error| and mean error of the terminal voltage (simulated minus measured, mV) over the samples
    of ``mask``, with their count and, when ``t_s`` is given, their seconds."""
    sim, meas = _vector(v_sim_v, "v_sim_v"), _vector(v_meas_v, "v_meas_v")
    if sim.shape != meas.shape:
        raise ValueError("the simulated and the measured voltage need the same number of samples")
    m = _mask(mask, sim.size)
    n = int(np.count_nonzero(m))
    out = {"n": n, "seconds": None if t_s is None else float(sample_seconds(t_s, m).sum()),
           "rmse_mv": None, "max_abs_mv": None, "mean_mv": None}
    if n == 0:
        out["not_assessable"] = _NO_SAMPLE
        return out
    _finite(sim, m, "v_sim_v")
    _finite(meas, m, "v_meas_v")
    err = 1e3 * (sim[m] - meas[m])
    out.update(rmse_mv=float(np.sqrt(np.mean(err * err))), max_abs_mv=float(np.max(np.abs(err))),
               mean_mv=float(np.mean(err)))
    return out


def voltage_by_soc_bin(t_s, v_sim_v, v_meas_v, soc_mean, mask=None, *, bin_width: float = SOC_BIN_WIDTH,
                       min_seconds: float = MIN_BIN_SECONDS) -> list:
    """``voltage_error`` per SOC bin of width ``bin_width``: one entry per bin, in order (entry b is bin b). A bin is
    assessed when the samples of the mask that fall in it stand for at least ``min_seconds``; a bin with less keeps
    its count and its seconds, and its errors are None."""
    s = _vector(soc_mean, "soc_mean")
    m = _mask(mask, s.size)
    _finite(s, m, "soc_mean")
    seconds = sample_seconds(t_s, m)
    index = soc_bin_index(np.where(m, s, 0.0), bin_width)
    out = []
    for b in range(int(round(1.0 / bin_width))):
        inside = m & (index == b)
        sec = float(seconds[inside].sum())
        entry = {"soc_lo": round(b * bin_width, 12), "soc_hi": round((b + 1) * bin_width, 12),
                 "n": int(np.count_nonzero(inside)), "seconds": sec, "assessed": sec >= min_seconds,
                 "rmse_mv": None, "max_abs_mv": None, "mean_mv": None}
        if entry["assessed"]:
            err = voltage_error(v_sim_v, v_meas_v, inside)
            entry.update(rmse_mv=err["rmse_mv"], max_abs_mv=err["max_abs_mv"], mean_mv=err["mean_mv"])
        else:
            entry["not_assessable"] = (f"{sec:g} s of samples in the bin, fewer than {min_seconds:g} s"
                                       if entry["n"] else "no sample in the bin")
        out.append(entry)
    return out


def worst_bin(bins: list, soc_range: Optional[tuple] = None, *, min_seconds: float = MIN_BIN_SECONDS) -> dict:
    """The largest RMSE and the largest |error| over the assessed bins of ``voltage_by_soc_bin`` (only the bins that
    lie inside ``soc_range`` when it is given), with the number of bins they come from."""
    used = [b for b in bins if b["assessed"] and (soc_range is None or (b["soc_lo"] >= soc_range[0] - 1e-9
                                                                         and b["soc_hi"] <= soc_range[1] + 1e-9))]
    out = {"n_assessed": len(used), "rmse_mv": None, "max_abs_mv": None}
    if used:
        out.update(rmse_mv=max(b["rmse_mv"] for b in used), max_abs_mv=max(b["max_abs_mv"] for b in used))
    else:
        out["not_assessable"] = f"no SOC bin with at least {min_seconds:g} s of samples"
    return out


# ----------------------------------------------------------------------------------------------- branch currents
def closure(i_branch_meas_a, i_group_a, mask=None) -> dict:
    """How far the measurement is from closing: the sum of the N measured branch currents minus the group current,
    over the samples of ``mask``: mean, RMS and largest absolute value (A)."""
    group = _vector(i_group_a, "i_group_a")
    branch = _matrix(i_branch_meas_a, group.size, "i_branch_meas_a")
    m = _mask(mask, group.size)
    out = {"n": int(np.count_nonzero(m)), "mean_a": None, "rms_a": None, "max_abs_a": None}
    if out["n"] == 0:
        out["not_assessable"] = _NO_SAMPLE
        return out
    _finite(group, m, "i_group_a")
    _finite(branch, m, "i_branch_meas_a")
    c = branch[m].sum(axis=1) - group[m]
    out.update(mean_a=float(np.mean(c)), rms_a=float(np.sqrt(np.mean(c * c))), max_abs_a=float(np.max(np.abs(c))))
    return out


def reconcile_multiplicative(i_branch_meas_a, i_group_a, *, min_current_a: float = MIN_CURRENT_A,
                             min_sum_fraction: float = MIN_SUM_FRACTION):
    """The measured branch currents scaled to sum to the group current, i_k * I / sum_j i_j, and the samples where
    that is defined: |I| >= ``min_current_a`` and |sum_j i_j| >= ``min_sum_fraction`` * |I|. Elsewhere the result
    is NaN."""
    group = _vector(i_group_a, "i_group_a")
    branch = _matrix(i_branch_meas_a, group.size, "i_branch_meas_a")
    total = branch.sum(axis=1)
    with np.errstate(invalid="ignore"):
        defined = (np.abs(group) >= min_current_a) & (np.abs(total) >= min_sum_fraction * np.abs(group))
    out = np.full(branch.shape, np.nan)
    out[defined] = branch[defined] * group[defined][:, None] / total[defined][:, None]
    return out, defined


def reconcile_additive(i_branch_meas_a, i_group_a) -> np.ndarray:
    """The measured branch currents shifted to sum to the group current: i_k - (sum_j i_j - I) / N."""
    group = _vector(i_group_a, "i_group_a")
    branch = _matrix(i_branch_meas_a, group.size, "i_branch_meas_a")
    return branch - ((branch.sum(axis=1) - group) / branch.shape[1])[:, None]


def equal_split(i_group_a, n_cells: int) -> np.ndarray:
    """The baseline a result is read against: every cell carries I / N."""
    group = _vector(i_group_a, "i_group_a")
    return np.repeat((group / int(n_cells))[:, None], int(n_cells), axis=1)


_CELL_KEYS = ("rmse_a", "max_abs_a", "rmse_fraction", "max_abs_fraction", "share_rmse_pp", "share_max_abs_pp")


def current_error(i_test_a, i_ref_a, i_group_a, mask=None, *, min_current_a: float = MIN_CURRENT_A) -> dict:
    """Branch currents ``i_test_a`` (simulated, or a baseline) against the reference ``i_ref_a`` (reconciled measured
    currents), per cell over the samples of ``mask``:

    * ``rmse_a``, ``max_abs_a``, ``mean_a``: RMSE, largest |error| and mean of test minus reference, A;
    * ``rmse_fraction``, ``max_abs_fraction``: the first two divided by the mean branch current, which is the mean of
      |I| / N over the same samples (``mean_branch_current_a``; I is ``i_group_a``);
    * ``share_rmse_pp``, ``share_max_abs_pp``: RMSE and largest |error| of the share i_k / sum_j i_j (each array over
      its own sum), in percentage points, over the samples of the mask with |I| >= ``min_current_a`` (``n_share``).

    ``worst_cell`` holds the largest value over the cells of each of these, except the mean."""
    group = _vector(i_group_a, "i_group_a")
    test = _matrix(i_test_a, group.size, "i_test_a")
    ref = _matrix(i_ref_a, group.size, "i_ref_a")
    if test.shape != ref.shape:
        raise ValueError("the two sets of branch currents need the same shape")
    m = _mask(mask, group.size)
    n, cells = int(np.count_nonzero(m)), test.shape[1]
    out = {"n": n, "mean_branch_current_a": None, "n_share": 0,
           "cells": [{"cell": k + 1, "rmse_a": None, "max_abs_a": None, "mean_a": None, "rmse_fraction": None,
                      "max_abs_fraction": None, "share_rmse_pp": None, "share_max_abs_pp": None}
                     for k in range(cells)],
           "worst_cell": {key: None for key in _CELL_KEYS}}
    if n == 0:
        out["not_assessable"] = _NO_SAMPLE
        return out
    _finite(group, m, "i_group_a")
    _finite(test, m, "i_test_a")
    _finite(ref, m, "i_ref_a")
    err = test[m] - ref[m]
    rmse = np.sqrt(np.mean(err * err, axis=0))
    peak = np.max(np.abs(err), axis=0)
    mean = np.mean(err, axis=0)
    base = float(np.mean(np.abs(group[m]))) / cells
    out["mean_branch_current_a"] = base
    sm = m & (np.abs(np.where(m, group, 0.0)) >= min_current_a)
    share_rmse = share_peak = None
    if np.any(sm):
        t_sum, r_sum = test[sm].sum(axis=1), ref[sm].sum(axis=1)
        if np.all(t_sum != 0) and np.all(r_sum != 0):
            d = 100.0 * (test[sm] / t_sum[:, None] - ref[sm] / r_sum[:, None])
            share_rmse, share_peak = np.sqrt(np.mean(d * d, axis=0)), np.max(np.abs(d), axis=0)
            out["n_share"] = int(np.count_nonzero(sm))
    for k, cell in enumerate(out["cells"]):
        cell.update(rmse_a=float(rmse[k]), max_abs_a=float(peak[k]), mean_a=float(mean[k]))
        if base > 0:
            cell.update(rmse_fraction=float(rmse[k] / base), max_abs_fraction=float(peak[k] / base))
        if share_rmse is not None:
            cell.update(share_rmse_pp=float(share_rmse[k]), share_max_abs_pp=float(share_peak[k]))
    for key in _CELL_KEYS:
        values = [cell[key] for cell in out["cells"]]
        out["worst_cell"][key] = None if any(v is None for v in values) else max(values)
    reasons = []
    if not base > 0:
        reasons.append("the fractions: the mean branch current is 0 A")
    if share_rmse is None:
        reasons.append(f"the shares: no sample with a group current of at least {min_current_a:g} A"
                       if not np.any(sm) else "the shares: a set of branch currents sums to 0 A")
    if reasons:
        out["not_assessable"] = "; ".join(reasons)
    return out


def error_ratio(test: dict, baseline: dict) -> dict:
    """Two results of ``current_error`` on the same reference as ratios, test over baseline, per cell: below 1 the
    test is closer to the reference than the baseline in that cell. ``worst_cell`` holds the largest ratio over the
    cells. A ratio to an error of 0 is None."""
    keys = ("rmse_a", "max_abs_a", "share_rmse_pp")

    def ratio(a, b):
        return None if a is None or b is None or not b > 0 else a / b

    cells = [{"cell": t["cell"], **{f"{key}_ratio": ratio(t[key], b[key]) for key in keys}}
             for t, b in zip(test["cells"], baseline["cells"])]
    worst = {}
    for key in keys:
        values = [c[f"{key}_ratio"] for c in cells]
        worst[f"{key}_ratio"] = None if any(v is None for v in values) else max(values)
    out = {"cells": cells, "worst_cell": worst}
    if any(v is None for v in worst.values()):
        out["not_assessable"] = "an error of the baseline is 0 or was not computed"
    return out


def branch_current_metrics(i_sim_a, i_branch_meas_a, i_group_a, mask=None, *,
                           min_current_a: float = MIN_CURRENT_A, min_sum_fraction: float = MIN_SUM_FRACTION) -> dict:
    """The simulated branch currents and the equal-split baseline against the measured branch currents, once per
    reconciliation with the group current ``i_group_a``. ``multiplicative`` uses the samples of the mask where that
    reconciliation is defined (``n_not_defined`` counts the others), ``additive`` every sample of the mask."""
    group = _vector(i_group_a, "i_group_a")
    branch = _matrix(i_branch_meas_a, group.size, "i_branch_meas_a")
    sim = _matrix(i_sim_a, group.size, "i_sim_a")
    m = _mask(mask, group.size)
    scaled, defined = reconcile_multiplicative(branch, group, min_current_a=min_current_a,
                                               min_sum_fraction=min_sum_fraction)
    baseline = equal_split(group, branch.shape[1])
    out = {}
    for name, ref, used in (("multiplicative", scaled, m & defined),
                            ("additive", reconcile_additive(branch, group), m)):
        simulated = current_error(sim, ref, group, used, min_current_a=min_current_a)
        equal = current_error(baseline, ref, group, used, min_current_a=min_current_a)
        block = {"n": simulated["n"], "n_not_defined": int(np.count_nonzero(m & ~used)), "simulated": simulated,
                 "equal_split": equal, "simulated_over_equal_split": error_ratio(simulated, equal)}
        if simulated["n"] == 0:
            block["not_assessable"] = (_NO_SAMPLE if not np.any(m) else
                                       f"the reconciliation is defined in no sample of the mask (|I| >= "
                                       f"{min_current_a:g} A and |sum| >= {min_sum_fraction:g} |I|)")
            simulated["not_assessable"] = equal["not_assessable"] = block["not_assessable"]
        out[name] = block
    return out


# ----------------------------------------------------------------------------------------------- one segment
def definitions(*, core=CORE_SOC, bin_width: float = SOC_BIN_WIDTH, min_bin_seconds: float = MIN_BIN_SECONDS,
                min_current_a: float = MIN_CURRENT_A, min_sum_fraction: float = MIN_SUM_FRACTION) -> dict:
    """The numbers and the wording the metrics of a report were computed with."""
    return {"error": "simulated minus measured (voltage) or simulated minus reconciled measured (branch currents)",
            "soc": "mean of the simulated cell SOCs", "core_soc": [float(core[0]), float(core[1])],
            "all_and_core": "all: every sample of the stretch; core: its samples whose SOC lies in core_soc",
            "soc_bin_width": float(bin_width), "min_bin_seconds": float(min_bin_seconds),
            "seconds": "forward steps of the samples whose next sample belongs to the same set",
            "group_current": "I: the current the simulation was driven with",
            "closure": "sum of the measured branch currents minus the group current",
            "multiplicative": "i_k * I / sum_j i_j, where |I| >= min_current_a and |sum_j i_j| >= min_sum_fraction "
                              "* |I|",
            "additive": "i_k - (sum_j i_j - I) / N",
            "min_current_a": float(min_current_a), "min_sum_fraction": float(min_sum_fraction),
            "fraction": "error divided by the mean of |I| / N over the same samples",
            "share": "i_k / sum_j i_j in percentage points, where |I| >= min_current_a",
            "equal_split": "every cell carries I / N",
            "ratio": "error of the simulation divided by the error of the equal split, per cell"}


def _say(node, old: str, new: str) -> None:
    """Put a more exact reason in the place of ``old`` in every block below ``node``."""
    if isinstance(node, dict):
        if node.get("not_assessable") == old:
            node["not_assessable"] = new
        for value in node.values():
            _say(value, old, new)
    elif isinstance(node, list):
        for value in node:
            _say(value, old, new)


def segment_metrics(t_s, v_sim_v, v_meas_v, i_group_a, i_cell_sim_a, i_branch_meas_a, soc_sim, mask=None, *,
                    core=CORE_SOC, bin_width: float = SOC_BIN_WIDTH, min_bin_seconds: float = MIN_BIN_SECONDS,
                    min_current_a: float = MIN_CURRENT_A, min_sum_fraction: float = MIN_SUM_FRACTION) -> dict:
    """Every metric of one stretch of a record, the samples of ``mask`` (None: every sample).

    ``t_s``: the sample times, s. ``v_sim_v``, ``v_meas_v``: the simulated and the measured terminal voltage, V.
    ``i_group_a``: the group current of every sample, A (+charge): the current the simulation was driven with. The
    closure, both reconciliations, the mean branch current of the fractions and the equal-split baseline are taken
    against it. ``i_cell_sim_a``: the simulated cell currents, samples x N. ``i_branch_meas_a``: the measured branch
    currents, samples x N, column k being cell k of the simulation (with the factor of the sensors applied when the
    caller uses one). ``soc_sim``: the simulated cell SOCs, samples x N; their mean per sample is the SOC of the core
    window and of the bins.

    The result holds the terminal voltage (``voltage``: ``all``, ``core``, per SOC bin, the worst bin), the closure
    of the measured currents (``closure``: ``all``, ``core``) and the branch currents (``currents``: ``all`` and
    ``core``, each under both reconciliations with the equal-split baseline beside the simulation). ``all`` are the
    samples of the mask, ``core`` those of them whose SOC lies in ``core``."""
    t = _vector(t_s, "t_s")
    m = _mask(mask, t.size)
    soc = _matrix(soc_sim, t.size, "soc_sim")
    soc_mean = soc.mean(axis=1)
    n = int(np.count_nonzero(m))
    out = {"n": n, "seconds": float(sample_seconds(t, m).sum()), "soc": None}
    if n:
        _finite(soc_mean, m, "soc_sim")
        out["soc"] = {"first": float(soc_mean[m][0]), "last": float(soc_mean[m][-1]),
                      "min": float(soc_mean[m].min()), "max": float(soc_mean[m].max())}
    else:
        out["not_assessable"] = _NO_SAMPLE
    soc_mean = np.where(m, soc_mean, 0.0)                    # a sample outside the mask takes part in nothing below
    bins = voltage_by_soc_bin(t, v_sim_v, v_meas_v, soc_mean, m, bin_width=bin_width, min_seconds=min_bin_seconds)
    in_core = m & core_mask(soc_mean, core)
    limits = {"min_current_a": min_current_a, "min_sum_fraction": min_sum_fraction}
    out["voltage"] = {"all": voltage_error(v_sim_v, v_meas_v, m, t),
                      "core": voltage_error(v_sim_v, v_meas_v, in_core, t),
                      "soc_bins": bins, "worst_bin": worst_bin(bins, min_seconds=min_bin_seconds),
                      "worst_core_bin": worst_bin(bins, core, min_seconds=min_bin_seconds)}
    out["closure"] = {"all": closure(i_branch_meas_a, i_group_a, m),
                      "core": closure(i_branch_meas_a, i_group_a, in_core)}
    out["currents"] = {"all": branch_current_metrics(i_cell_sim_a, i_branch_meas_a, i_group_a, m, **limits),
                       "core": branch_current_metrics(i_cell_sim_a, i_branch_meas_a, i_group_a, in_core, **limits)}
    if n and not np.any(in_core):                            # the mask has samples, its core has none: say that
        for block in (out["voltage"]["core"], out["closure"]["core"], out["currents"]["core"]):
            _say(block, _NO_SAMPLE, f"no sample of the mask has a SOC in {core[0]:g}..{core[1]:g}")
    return out


# ----------------------------------------------------------------------------------------------- criteria
def _number(x) -> bool:
    return isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, (bool, np.bool_))


def check_criteria(criteria: dict) -> dict:
    """The limits of a criteria dict, checked for their form: ``{"limits": {quantity: {"max": x, "min": y}}}`` with
    at least one of ``max`` and ``min`` per quantity (finite numbers, min <= max) and an optional text ``note``.
    A quantity is a dotted path into the metrics, list entries by their 0-based index
    ("judged.voltage.core.rmse_mv", "judged.voltage.soc_bins.3.rmse_mv"). Other top-level keys of the dict are free
    (a title, the day the criteria were fixed) and are not read. Raises ValueError for a form it does not know, so
    that a mistyped key is not taken for a criterion that was never set."""
    if not isinstance(criteria, dict) or not isinstance(criteria.get("limits"), dict):
        raise ValueError('the criteria need a "limits" object: {"limits": {"<quantity>": {"max": <number>}}}')
    for quantity, limit in criteria["limits"].items():
        if not isinstance(quantity, str) or not quantity.strip():
            raise ValueError("a quantity of the criteria must be a dotted path into the metrics")
        if not isinstance(limit, dict):
            raise ValueError(f'criterion {quantity}: must be an object with "max", "min" or both')
        unknown = sorted(set(limit) - {"max", "min", "note"})
        if unknown:
            raise ValueError(f"criterion {quantity}: unknown key {', '.join(unknown)} (known: max, min, note)")
        if not ({"max", "min"} & set(limit)):
            raise ValueError(f'criterion {quantity}: needs "max", "min" or both')
        for key in ("max", "min"):
            if key in limit and not (_number(limit[key]) and math.isfinite(float(limit[key]))):
                raise ValueError(f"criterion {quantity}: {key} must be a finite number")
        if "max" in limit and "min" in limit and float(limit["min"]) > float(limit["max"]):
            raise ValueError(f"criterion {quantity}: min is above max")
        if "note" in limit and not isinstance(limit["note"], str):
            raise ValueError(f"criterion {quantity}: note must be text")
    return criteria["limits"]


def _resolve(metrics, quantity: str):
    """(value, None) of a dotted path, or (None, why it has no value). The reason is the ``not_assessable`` text of
    the innermost block on the way that has one."""
    node, why = metrics, None
    for part in quantity.split("."):
        if isinstance(node, dict):
            why = node.get("not_assessable", why) if isinstance(node.get("not_assessable"), str) else why
            if part not in node:
                return None, f"the metrics hold no quantity {quantity} (no {part} there)"
            node = node[part]
        elif isinstance(node, (list, tuple)):
            if not part.isdigit() or int(part) >= len(node):
                return None, f"the metrics hold no quantity {quantity} (no entry {part} there)"
            node = node[int(part)]
        else:
            return None, why or f"the metrics hold no quantity {quantity} (nothing below {part})"
    if isinstance(node, dict) and isinstance(node.get("not_assessable"), str):
        why = node["not_assessable"]
    if node is None:
        return None, why or "the value was not computed"
    if not _number(node):
        return None, f"{quantity} is not a number"
    if not math.isfinite(float(node)):
        return None, why or "the value is not a finite number"
    return float(node), None


def apply_criteria(metrics: dict, criteria: dict) -> dict:
    """What every criterion says about its quantity: ``{quantity: {"verdict", "value", "min", "max", "reason"}}`` in
    the order of the criteria. The verdict is "within" (min <= value <= max, the ends included), "outside", or
    "not assessable" when the metrics hold no finite value for the quantity; the reason says which limit decided, or
    why there is no value. Every threshold comes from ``criteria`` (form: ``check_criteria``)."""
    out = {}
    for quantity, limit in check_criteria(criteria).items():
        lo = float(limit["min"]) if "min" in limit else None
        hi = float(limit["max"]) if "max" in limit else None
        value, why = _resolve(metrics, quantity.strip())
        row = {"verdict": NOT_ASSESSABLE, "value": value, "min": lo, "max": hi, "reason": why}
        if value is not None:
            if hi is not None and value > hi:
                row.update(verdict=OUTSIDE, reason=f"{value:.6g} is above the maximum {hi:.6g}")
            elif lo is not None and value < lo:
                row.update(verdict=OUTSIDE, reason=f"{value:.6g} is below the minimum {lo:.6g}")
            else:
                parts = ([f"at or above the minimum {lo:.6g}"] if lo is not None else []) + \
                        ([f"at or below the maximum {hi:.6g}"] if hi is not None else [])
                row.update(verdict=WITHIN, reason=f"{value:.6g} is " + " and ".join(parts))
        out[quantity] = row
    return out


# ----------------------------------------------------------------------------------------------- report
# a drive letter with a separator, a network share, or a rooted path of at least two parts ("/home/x", "file:/a/b")
_MACHINE_PATH = re.compile(r"""(?<![A-Za-z])[A-Za-z]:[\\/]|^\\\\|(?:^|[\s:=("'])/(?:[^/\s]+/)+[^/\s]*""")


def _plain(obj, where: str):
    """``obj`` with numpy values as plain numbers and lists, and every float that is not finite as None."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return float(obj) if math.isfinite(float(obj)) else None
    if isinstance(obj, np.ndarray):
        return _plain(obj.tolist(), where)
    if isinstance(obj, dict):
        return {str(k): _plain(v, f"{where}.{k}") for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v, f"{where}.{i}") for i, v in enumerate(obj)]
    raise TypeError(f"{where}: a report cannot hold a {type(obj).__name__}")


def _machine_paths(obj, where: str) -> list:
    if isinstance(obj, str):
        return [where] if _MACHINE_PATH.search(obj) else []
    if isinstance(obj, dict):
        return [hit for k, v in obj.items() for hit in _machine_paths(v, f"{where}.{k}")]
    if isinstance(obj, list):
        return [hit for i, v in enumerate(obj) for hit in _machine_paths(v, f"{where}.{i}")]
    return []


def build_report(inputs: dict, criteria: dict, metrics: dict, verdicts: dict) -> dict:
    """One report of a check as plain data that ``json.dumps`` writes as it is: the inputs (what was compared and
    how), the criteria as they were given, the metrics, what every criterion says (``apply_criteria``) and how many
    quantities are within, outside and not assessable.

    The same inputs give the same report on every machine and every day: the function adds no time, and it refuses
    inputs that hold the path of a file on a machine (name a file by its name and the SHA-256 of its bytes). Numbers
    keep their full precision; a float that is not finite becomes null."""
    report = _plain({"schema": SCHEMA, "inputs": inputs, "criteria": criteria, "metrics": metrics,
                     "verdicts": verdicts}, "report")
    hits = _machine_paths(report["inputs"], "inputs")
    if hits:
        raise ValueError(f"the inputs of a report must hold no path of a machine: {', '.join(hits)}")
    counts = {name: 0 for name in (WITHIN, OUTSIDE, NOT_ASSESSABLE)}
    for row in report["verdicts"].values():
        counts[row["verdict"]] += 1
    report["summary"] = counts
    return report
