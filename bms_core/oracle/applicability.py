"""Requirement applicability guard: does a verified requirement apply to the run being judged?

A requirement's ``applicability`` (requirements/schema/requirement_set.schema.json) states the
conditions under which it holds: ``tiers`` and the ranges ``ns``, ``np``, ``temperature_c``,
``current_a`` and ``soc``. Judged outside them, a verdict would be read as
evidence for a pack the requirement was not written for: in the capability check of 2026-11-03
the OCD trip requirement written for 4 cells in parallel was reported PASS on 1P, 2P, 3P and 8P
packs (docs/capability_status.md, gap G7).

Rule (both tiers, applied before any check of a requirement is evaluated):

* a range is judged by ``bms_core.requirements.in_range``, the one range rule of the platform (also
  used by ``RequirementSet.applicable_trips``): closed, ``min <= value <= max``, or half-open,
  ``min <= value < max``, when the range sets ``max_exclusive: true`` (printed ``[min, max)``; the
  temperature regions of one channel tile the axis this way without overlap);
  ``tiers`` lists the tiers the requirement may be judged in;
* the run's value of a dimension is what the run declares, never a DUT input sample and never
  DUT configuration:

  - ``tiers``: the tier that judges the run;
  - ``ns``, ``np``, ``temperature_c``: in Tier B the job's pack (``pack.temperature_c`` is the
    cell temperature; a temperature profile in the stimulus is what the DUT's sensor reports,
    not an operating condition); in Tier A the conditions declared for the run (CLI ``--ns``,
    ``--np``, ``--temperature``), because Tier A drives the DUT inputs directly and has no pack;
  - ``current_a``: in Tier B plant mode the levels of the requested pack current
    (``stimulus.request``, +charge / -discharge) that are in force during the run: the request
    is held from each breakpoint to the next on the tick grid ``0 : ts_s : stop_time_s``, as
    bms_engine.run_job applies it, so a level scheduled at or after the end of the run is never
    in force and does not count; not known in Tier A or in synthetic mode, where the current is
    a DUT input chosen to exercise the thresholds;
  - ``soc``: in Tier B every initial cell SOC of the pack (``pack.initial_soc``); not known in
    Tier A (the SOC during the run is the plant validity gate's business);

* a requirement applies when every dimension it constrains, and the run declares, lies in its
  range. A dimension the run does not declare is not checked, and the record says why;
* the requested current is a schedule, so it is judged by time: when the level in force at the
  start of the run lies in the range but a later level does not (a charge-then-discharge
  profile against a charge-only COV requirement), the requirement applies to the run up to the
  first tick whose level is outside its range (``judged_until_s``), and its checks are evaluated
  on that leading part of the logs only (the reference trace follows the logged flag of its
  channel from there on); what comes after is not judged for it. A level outside the range at
  the start makes the requirement not applicable;
* a requirement that does not apply gets exactly one check, CHK-APPLICABILITY, INCONCLUSIVE with
  reason code NOT_APPLICABLE, instead of a verdict. None of its own checks is evaluated, so
  nothing about it is counted as PASS or FAIL;
* a requirement that applies gets no extra check: matching conditions are not evidence about
  the DUT. The per-requirement result is run information (``results.applicability`` of a run
  record, ``applicability`` of a Tier A suite result).

The reference trace of the applicable trip requirements of a scenario takes the trip flag of a
channel whose (verified) requirement does not apply from the log, without judging it
(``follow_logged_channels``), as the FET check "unchanged" does for the other channels, so a
channel that is out of scope never produces a FAIL of the requirements that are in scope.

Independence: this module reads requirements and the run's declared conditions only; it never
reads DUT configuration, and from outside the oracle package it imports only the range rule
``bms_core.requirements.in_range`` (tests/python/test_oracle_poc_replay.py enforces the import ban).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Iterable, Optional

import numpy as np

from bms_core.requirements import in_range

from .checks import INCONCLUSIVE, CheckResult, SignalLog
from .reference_model import CHARGE_INHIBIT, DISCHARGE_INHIBIT, MASK_BIT

CHECK_ID = "CHK-APPLICABILITY"
NOT_APPLICABLE = "NOT_APPLICABLE"
RANGE_DIMENSIONS = ("ns", "np", "temperature_c", "current_a", "soc")
DIMENSIONS = ("tiers",) + RANGE_DIMENSIONS
LABEL = {"tiers": "tier", "ns": "ns", "np": "np", "temperature_c": "temperature", "current_a": "requested current",
         "soc": "initial cell SOC"}
UNIT = {"temperature_c": " degC", "current_a": " A"}
RULE = ("a verified requirement is judged only when every applicability dimension it constrains and the run declares lies "
        "in its range ([min, max], or [min, max) when the range sets max_exclusive; tiers: the judging tier; ns, np, "
        "temperature: the pack of a Tier B job or the conditions "
        "declared for a Tier A run; current: every requested pack-current level in force on the tick grid until the end of "
        "a Tier B plant-mode job; soc: every initial cell SOC of a Tier B job); otherwise it gets one CHK-APPLICABILITY "
        "INCONCLUSIVE NOT_APPLICABLE and none of its checks; when only a later current level lies outside the range, the "
        "requirement is judged on the run up to that level (judged_until_s); a dimension the run does not declare is not "
        "checked")


@dataclass
class RunConditions:
    """What a run declares about its pack and operating conditions (None: not declared)."""

    tier: Optional[str] = None
    ns: Optional[int] = None
    np: Optional[int] = None
    temperature_c: Optional[float] = None
    current_a: Optional[list] = None          # requested pack-current levels in force during the run, A (+charge)
    soc: Optional[list] = None                # initial cell SOCs
    source: dict = field(default_factory=dict)        # dimension -> where the value comes from
    not_declared: dict = field(default_factory=dict)  # dimension -> why the run has no value for it
    # the requested current in time order: [{"from_s", "a"}], one entry per level change on the tick grid (Tier B plant
    # mode with stop_time_s); None when the run gives no schedule (then every requested level counts)
    current_schedule: Optional[list] = None

    def value(self, dim: str):
        return self.tier if dim == "tiers" else getattr(self, dim)

    def to_dict(self) -> dict:
        return asdict(self)


def _num(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _int(x) -> Optional[int]:
    v = _num(x)
    return int(round(v)) if v is not None and abs(v - round(v)) < 1e-9 else None


def _values(x) -> Optional[list]:
    """Finite numbers of a scalar, list or nested list (rows), sorted and distinct; None when there are none."""
    if x is None:
        return None
    try:
        arr = np.asarray(x, dtype=float).ravel()
    except (TypeError, ValueError):
        return None
    vals = sorted({float(v) for v in arr if math.isfinite(float(v))})
    return vals or None


def tier_a_conditions(declared: Optional[dict] = None) -> RunConditions:
    """Run conditions of a Tier A run: the tier, plus what the caller declares for the run (``ns``, ``np``,
    ``temperature_c``; e.g. the CLI's --ns / --np / --temperature). The stimulus values are DUT inputs and are
    never read as conditions; the requested current and the SOC are not known in Tier A."""
    if isinstance(declared, RunConditions):
        return declared
    d = dict(declared or {})
    c = RunConditions(tier="A")
    c.ns, c.np = _int(d.get("ns")), _int(d.get("np"))
    c.temperature_c = _num(d.get("temperature_c", d.get("temperature")))
    for dim in ("ns", "np", "temperature_c"):
        if getattr(c, dim) is not None:
            c.source[dim] = str(d.get("source") or "declared for the run")
        else:
            c.not_declared[dim] = "not declared for this Tier A run (Tier A has no pack; declare it, e.g. with --ns / --np / --temperature)"
    c.not_declared["current_a"] = "Tier A drives the DUT inputs directly: the stimulus current is a DUT input, not an operating condition"
    c.not_declared["soc"] = "Tier A has no plant: no SOC"
    c.source["tiers"] = "the judging tier"
    return c


def hold_schedule(t, levels, stop_time_s, ts_s) -> Optional[list]:
    """The requested levels in force on the tick grid ``0 : ts_s : stop_time_s`` as bms_engine.run_job applies a request
    (zero-order hold from each breakpoint to the next, the first value before the first breakpoint, the last one after
    the last): [(start time of the level, level)] in time order, one entry per change; None when the inputs do not give
    a schedule (no stop time, unequal or empty lists, non-finite values)."""
    stop, ts = _num(stop_time_s), _num(ts_s)
    try:
        tt = np.atleast_1d(np.asarray(t, dtype=float)).ravel()
        vv = np.atleast_1d(np.asarray(levels, dtype=float)).ravel()
    except (TypeError, ValueError):
        return None
    if stop is None or ts is None or ts <= 0 or stop < 0 or not len(vv) or len(tt) != len(vv) \
            or not np.all(np.isfinite(tt)) or not np.all(np.isfinite(vv)):
        return None
    n = int(math.floor(stop / ts + 1e-9)) + 1
    grid = np.arange(n) * ts
    if len(tt) == 1:
        held = np.full(n, vv[0])
    else:
        order = np.argsort(tt, kind="stable")
        tt, vv = tt[order], vv[order]
        idx = np.clip(np.searchsorted(tt, grid + 1e-9, side="right") - 1, 0, len(tt) - 1)
        held = vv[idx]
    out: list = []
    for k in range(n):
        if not out or held[k] != out[-1][1]:
            out.append((round(float(grid[k]), 9), float(held[k])))
    return out


def tier_b_conditions(pack: Optional[dict], stimulus: Optional[dict], *, source: str = "job.json") -> RunConditions:
    """Run conditions of a Tier B run from its job (``pack`` and ``stimulus``, as handed to bms_engine.run_job)."""
    pack = pack if isinstance(pack, dict) else {}
    stimulus = stimulus if isinstance(stimulus, dict) else {}
    c = RunConditions(tier="B")
    c.source["tiers"] = "the judging tier"
    c.ns, c.np = _int(pack.get("ns")), _int(pack.get("np"))
    c.temperature_c = _num(pack.get("temperature_c"))
    for dim, key in (("ns", "pack.ns"), ("np", "pack.np"), ("temperature_c", "pack.temperature_c (cell temperature)")):
        if getattr(c, dim) is not None:
            c.source[dim] = f"{source} {key}"
        else:
            c.not_declared[dim] = f"{source} has no {key}"
    mode = str(stimulus.get("mode") or "plant")
    if mode != "plant":
        c.not_declared["current_a"] = f"stimulus mode '{mode}': the current is a DUT input, not a requested pack current"
    else:
        req = stimulus.get("request") if isinstance(stimulus.get("request"), dict) else {}
        sched = hold_schedule(req.get("t", [0.0]), req.get("i_a"), stimulus.get("stop_time_s"), stimulus.get("ts_s", 0.1)) \
            if req.get("i_a") is not None else None
        if sched is not None:
            c.current_a = sorted({lvl for _, lvl in sched})
            c.current_schedule = [{"from_s": t0, "a": lvl} for t0, lvl in sched]
            c.source["current_a"] = (f"{source} stimulus.request (the levels in force on the tick grid until stop_time_s "
                                     f"{_fmt(_num(stimulus.get('stop_time_s')))} s)")
        else:
            c.current_a = _values(req.get("i_a"))
            if c.current_a is not None:
                c.source["current_a"] = f"{source} stimulus.request.i_a (every requested level: no schedule to place them in time)"
        if c.current_a is None:
            c.not_declared["current_a"] = f"{source} has no stimulus.request.i_a"
    if "initial_soc" in pack:
        c.soc = _values(pack.get("initial_soc"))
    if c.soc is not None:
        c.source["soc"] = f"{source} pack.initial_soc (every initial cell SOC)"
    else:
        c.not_declared["soc"] = f"{source} has no pack.initial_soc"
    return c


def _fmt(x) -> str:
    return f"{x:g}" if isinstance(x, (int, float)) else str(x)


def _has_bounds(spec) -> bool:
    """A range with at least one numeric bound (a missing bound is unbounded on that side)."""
    return isinstance(spec, dict) and (_num(spec.get("min")) is not None or _num(spec.get("max")) is not None)


def _range_text(spec: dict) -> str:
    """``[min, max]``, or ``[min, max)`` for a half-open range (``max_exclusive: true``)."""
    close = ")" if spec.get("max_exclusive") is True else "]"
    return f"[{_fmt(spec.get('min'))}, {_fmt(spec.get('max'))}{close}"


def assess_requirement(req: dict, cond: RunConditions) -> dict:
    """Applicability of one requirement (its oracle view) to a run.

    Returns ``{"applicable", "violations" [str], "checked" [dims], "not_checked" {dim: why}, "declared" {dim: spec},
    "measured" {dim: run value}}``, plus ``"judged_until_s"`` and ``"partial"`` [str] when the requested current starts
    inside the requirement's range and a later level leaves it: the requirement then applies to the run before that time
    only. A requirement without applicability applies everywhere."""
    app = req.get("applicability") if isinstance(req.get("applicability"), dict) else {}
    out = {"applicable": True, "violations": [], "checked": [], "not_checked": {}, "declared": {}, "measured": {}}
    for dim in DIMENSIONS:
        if dim not in app:
            continue
        spec = app[dim]
        out["declared"][dim] = spec
        run = cond.value(dim)
        if run is None:
            out["not_checked"][dim] = cond.not_declared.get(dim, "not declared by the run")
            continue
        if dim == "tiers":
            allowed = [str(t) for t in spec] if isinstance(spec, (list, tuple)) else [str(spec)]
            out["checked"].append(dim)
            out["measured"][dim] = run
            if str(run) not in allowed:
                out["violations"].append(f"tier {run} not in [{', '.join(allowed)}]")
            continue
        if not _has_bounds(spec):
            out["not_checked"][dim] = "the requirement's range has neither min nor max"
            continue
        out["checked"].append(dim)
        out["measured"][dim] = run
        vals = run if isinstance(run, list) else [run]
        outside = [v for v in vals if not in_range(spec, float(v))]
        first_out = None
        if outside and dim == "current_a" and cond.current_schedule:
            first_out = next((s for s in cond.current_schedule if not in_range(spec, float(s["a"]))), None)
        if first_out is not None:
            if float(first_out["from_s"]) > 0.0:
                # in range at the start, outside from first_out on: judged on the run before that time only
                until = float(first_out["from_s"])
                if out.get("judged_until_s") is None or until < out["judged_until_s"]:
                    out["judged_until_s"] = until
                out.setdefault("partial", []).append(
                    f"{LABEL[dim]} {_fmt(float(first_out['a']))}{UNIT[dim]} outside {_range_text(spec)} "
                    f"from t = {_fmt(until)} s: judged on t < {_fmt(until)} s only")
                continue
            outside = [float(first_out["a"])] + [v for v in outside if float(v) != float(first_out["a"])]
        if outside:
            out["violations"].append(f"{LABEL[dim]} {', '.join(_fmt(v) for v in outside[:4])}{UNIT.get(dim, '')} "
                                     f"outside {_range_text(spec)}")
    out["applicable"] = not out["violations"]
    return out


def judged_until_tick(result: dict, t: np.ndarray) -> Optional[int]:
    """The number of leading ticks of a log (``t`` in s) on which a requirement with this assess_requirement result is
    judged, or None when it is judged on the whole log."""
    until = result.get("judged_until_s") if isinstance(result, dict) else None
    if until is None:
        return None
    return int(np.searchsorted(np.asarray(t, dtype=float), float(until) - 1e-9, side="left"))


def assess(reqs: Iterable[dict], cond: RunConditions) -> dict:
    """{requirement id: assess_requirement(...)} for the given requirements (oracle views)."""
    return {r["id"]: assess_requirement(r, cond) for r in reqs}


def not_applicable_check(req: dict, result: dict) -> CheckResult:
    """The one check a requirement that does not apply to the run gets instead of a verdict."""
    rid = req["id"]
    return CheckResult(
        CHECK_ID, rid, INCONCLUSIVE,
        expected={dim: result["declared"][dim] for dim in result["checked"]},
        measured={dim: result["measured"][dim] for dim in result["checked"]},
        reason_code=NOT_APPLICABLE,
        reason=f"{rid} does not apply to this run: {'; '.join(result['violations'])}; none of its checks is evaluated",
        basis=req.get("status", "assumed"))


def applicability_record(results: dict, cond: RunConditions) -> dict:
    """Run information for a run record or a suite result: the conditions and the per-requirement result."""
    return {"rule": RULE, "conditions": cond.to_dict(), "requirements": results,
            "not_applicable": sorted(rid for rid, r in results.items() if not r["applicable"])}


def follow_logged_channels(ref: dict, log: SignalLog, channels) -> dict:
    """A reference trace (bms_core.oracle.reference_model.reference_trace) in which the trip flag of each channel in
    ``channels`` is taken from the log instead of being modelled: the channels of verified requirements that do not
    apply to the run. ``channels`` is an iterable of channel names (followed on every tick) or a dict {channel: first
    tick followed} (a requirement judged on the leading part of the run only: modelled before that tick, followed from
    it). The FET permissions and the fault-mask bits are recomputed with those flags (REQ-FET-LOGIC), so a channel that
    is out of scope never makes the trace of the requirements in scope FAIL. Fail-safe ticks (status -1) keep the
    reference's all-tripped outputs (REQ-FS-INPUT-01)."""
    starts = dict(channels) if isinstance(channels, dict) else {ch: 0 for ch in channels}
    chans = [ch for ch in starts if ch in ref["tripped"] and ch in log.tripped]
    if not chans:
        return ref
    out = dict(ref)
    out["tripped"] = dict(ref["tripped"])
    inv = np.asarray(ref["status"]) == -1
    mask = np.asarray(ref["fault_mask"], dtype=np.int64).copy()
    for ch in chans:
        follow = np.arange(len(inv)) >= max(0, int(starts[ch] or 0))
        logged = np.asarray(log.tripped[ch], dtype=np.int64)
        flags = np.where(inv | ~follow, ref["tripped"][ch], logged).astype(np.int64)
        out["tripped"][ch] = flags
        bit = np.int64(1 << MASK_BIT[ch])
        mask = np.where(inv, mask, (mask & ~bit) | (flags * bit))
    n = len(inv)

    def _nor(names):
        acc = np.zeros(n, dtype=np.int64)
        for ch in names:
            if ch in out["tripped"]:
                acc |= out["tripped"][ch]
        return np.where(acc == 1, 0, 1)

    charge, discharge = _nor(CHARGE_INHIBIT), _nor(DISCHARGE_INHIBIT)
    charge[inv] = 0
    discharge[inv] = 0
    out.update(charge_enable=charge, discharge_enable=discharge, fault_mask=mask)
    return out
