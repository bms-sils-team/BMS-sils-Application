"""Event-level oracle checks for tick-based protection requirements.

Semantics are pinned from the requirement text and the published DUT contract
(dut/Core/Inc/bms_protection.h), never from the DUT's own configuration:

* One tick per sample. A channel trips on the N-th consecutive qualifying tick
  (inclusive comparison), i.e. at tick ``onset + N - 1`` where ``onset`` is the
  start of the first run of at least N qualifying ticks. The counter resets on
  any non-qualifying tick, so shorter runs never count.
* Recovery is detected from its own onset: the first run of at least M
  recovery-qualifying ticks strictly after the trip tick. It is not assumed to
  begin one tick after the trip (that was an artefact of the PoC actuator model).
* A sample inside the threshold tolerance band of a requirement decides nothing. A
  trip whose condition qualifies only inside the band is not judged (CHK-ONSET,
  ONSET_AMBIGUOUS), and neither is a recovery whose condition does
  (CHK-RECOVERY-LATENCY, RECOVERY_AMBIGUOUS; since 2026-11-28).
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

import numpy as np

PASS = "PASS"
FAIL = "FAIL"
INCONCLUSIVE = "INCONCLUSIVE"

CHANNELS = ("COV", "CUV", "OCC", "OCD", "OT", "UT")
TEMPERATURE_RANGE_C = (-100.0, 200.0)   # REQ-FS-INPUT-01 plausibility window for a v2 temperature input


@dataclass
class CheckResult:
    check_id: str
    req_id: str
    verdict: str
    expected: Any = None
    measured: Any = None
    tolerance: Any = None
    reason_code: str = "OK"
    reason: str = ""
    evidence: list = field(default_factory=list)
    basis: str = "assumed"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SignalLog:
    """Tick-sampled signals exactly as the DUT saw them; all arrays share ``t``."""

    t: np.ndarray
    ts_s: float
    signals: dict
    tripped: dict
    charge_enable: np.ndarray
    discharge_enable: np.ndarray
    status: np.ndarray
    fault_mask: np.ndarray

    @classmethod
    def from_csv(cls, path, ts_s: float) -> "SignalLog":
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        if not rows:
            raise ValueError(f"empty signal log: {path}")

        def col(name: str) -> np.ndarray:
            return np.array([float(r[name]) for r in rows])

        header = rows[0].keys()
        return cls(
            t=col("t"),
            ts_s=ts_s,
            signals={
                k: col(k)
                for k in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a", "temperature_c")
                if k in header
            },
            tripped={ch: col(f"trip_{ch.lower()}").astype(int) for ch in CHANNELS if f"trip_{ch.lower()}" in header},
            charge_enable=col("charge_enable").astype(int),
            discharge_enable=col("discharge_enable").astype(int),
            status=col("status").astype(int),
            fault_mask=col("fault_mask").astype(np.int64),
        )

    def head(self, k: int) -> "SignalLog":
        """The first ``k`` ticks of the log."""
        return SignalLog(t=self.t[:k], ts_s=self.ts_s, signals={n: v[:k] for n, v in self.signals.items()},
                         tripped={ch: v[:k] for ch, v in self.tripped.items()}, charge_enable=self.charge_enable[:k],
                         discharge_enable=self.discharge_enable[:k], status=self.status[:k], fault_mask=self.fault_mask[:k])

    def check_grid(self) -> Optional[str]:
        if len(self.t) < 2:
            return "fewer than 2 ticks"
        k = np.arange(len(self.t))
        if np.max(np.abs(self.t - k * self.ts_s)) > 1e-9:
            return "tick grid does not equal k*ts_s"
        return None


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _mask(x: np.ndarray, operator: str, thr: float, tol: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (certain, possible) masks for ``x <op> thr`` under a +/- tol band.

    Comparison is done in float32 because that is what the DUT receives.
    """
    xf = x.astype(np.float32)
    t32 = np.float32(thr)
    tol32 = np.float32(tol)
    if operator == ">=":
        return (xf >= t32 + tol32), (xf >= t32 - tol32)
    if operator == "<=":
        return (xf <= t32 - tol32), (xf <= t32 + tol32)
    raise ValueError(f"unsupported operator {operator!r}")


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Maximal runs of True as (start_index, length)."""
    out: list[tuple[int, int]] = []
    start: Optional[int] = None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        elif not m and start is not None:
            out.append((start, i - start))
            start = None
    if start is not None:
        out.append((start, len(mask) - start))
    return out


def _first_run_start(mask: np.ndarray, n: int, after: int = -1) -> Optional[int]:
    for s, length in _runs(mask):
        if s > after and length >= n:
            return s
    return None


def _first_index(x: np.ndarray, value: int, after: int = -1) -> Optional[int]:
    idx = np.where(x == value)[0]
    idx = idx[idx > after]
    return int(idx[0]) if len(idx) else None


def _ticks(spec: dict, ts_s: float) -> int:
    if spec.get("ticks"):
        return int(spec["ticks"])
    return int(round(spec["time_s"] / ts_s))


# --------------------------------------------------------------------------
# a pack that starts with its FETs off
# --------------------------------------------------------------------------
FET_ENABLES = ("charge_enable", "discharge_enable")


def startup_deadline_tick(startup_s: float, ts_s: float) -> int:
    """The last tick at which a first turn-on is still in time for the deadline ``startup_s``: tick k is at
    ``k * ts_s``, and it is in time when ``k * ts_s <= startup_s``."""
    return int(np.floor(float(startup_s) / float(ts_s) + 1e-9))


def startup_not_compared(log: SignalLog, startup: Optional[dict]) -> dict:
    """{enable: n} for a run whose pack starts with its FETs off: the number of leading ticks of ``log`` on which that
    enable is not compared with what the requirements expect.

    ``startup`` is the start condition the run declares, ``{"startup_s": <deadline in s>}``
    (bms_core.oracle.applicability.startup_of); None is a pack that starts connected, and the result is then empty: every
    tick is compared, as before. A pack that starts with its FETs off connects by itself: an enable that is still off
    is not held against the DUT before the DUT turned it on for the first time, and at most until the deadline. So an
    enable is not compared on the ticks before its first 1, and never on the deadline tick or after it. On those ticks
    the logged value is 0 by construction, so nothing the DUT switched on is left out. Reads the log only."""
    if not startup:
        return {}
    n = len(log.t)
    last = startup_deadline_tick(startup["startup_s"], log.ts_s)
    out = {}
    for name in FET_ENABLES:
        on = np.flatnonzero(np.asarray(getattr(log, name)) == 1)
        first_on = int(on[0]) if len(on) else n
        out[name] = max(0, min(first_on, last, n))
    return out


def enable_masks(log: SignalLog, startup: Optional[dict] = None, responses: Optional[dict] = None) -> dict:
    """{enable: (held_off, excused_off)} for a run that declares how its pack connects and answers: two bool arrays
    over the ticks of ``log``. ``held_off``: a declared response expects the enable off there, whatever the protections
    say. ``excused_off``: an enable that is off there is not held against the DUT (the pack has not connected yet after
    its start, or the answer of a response that turns the enable on is still due).

    ``startup``: the start condition (startup_not_compared); ``responses``: the plan of the declared response rules
    for this log or for a longer log it is the head of (bms_core.oracle.responses.response_plan). Empty when the run
    declares neither: every tick is compared with what the requirements expect, as before."""
    if not startup and not responses:
        return {}
    n = len(log.t)
    waiting = startup_not_compared(log, startup)
    out = {}
    for name in FET_ENABLES:
        held = np.zeros(n, dtype=bool)
        excused = np.zeros(n, dtype=bool)
        excused[: waiting.get(name, 0)] = True
        if responses:
            held |= np.asarray(responses["held_off"][name][:n], dtype=bool)
            excused |= np.asarray(responses["excused_off"][name][:n], dtype=bool)
        out[name] = (held, excused)
    return out


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------
def evaluate_trip_requirement(req: dict, log: SignalLog, *, tier: str = "B", startup: Optional[dict] = None,
                              responses: Optional[dict] = None, ambiguous_recovery: bool = False) -> list[CheckResult]:
    """Evaluate one ``kind: trip`` requirement (with optional ``recovery``).

    ``req`` is a validated requirement from the requirement set. The DUT's own
    configuration is deliberately not an input. ``startup``: the start condition of a run whose pack starts with its
    FETs off (startup_not_compared); the enables while tripped are then compared from the tick on at which the pack
    has connected or its deadline is reached. ``responses``: the plan of the response rules the run declares
    (enable_masks); an enable a rule holds off is expected off while tripped, and one whose answer is still due is
    not compared. None for both: every tick, as before.
    A recovery whose condition holds only inside the tolerance band, and that came no earlier than that band allows,
    is not judged: CHK-RECOVERY-LATENCY is INCONCLUSIVE with RECOVERY_AMBIGUOUS, as an onset inside the band is
    INCONCLUSIVE with ONSET_AMBIGUOUS for the trip (decided on 2026-11-28; it was an EARLY_RECOVERY FAIL before).
    ``ambiguous_recovery`` (the measurement resolution a DUT declares, bms_core/evidence/suite.py
    excuse_below_resolution): the band is then the step of the DUT's input, and the same outcome carries
    BELOW_RESOLUTION.
    """
    rid = req["id"]
    ch = req["channel"]
    basis = req.get("status", "assumed")
    out: list[CheckResult] = []

    grid_err = log.check_grid()
    if grid_err:
        return [CheckResult("CHK-TICKGRID", rid, INCONCLUSIVE, reason_code="TICK_GRID", reason=grid_err, basis=basis)]

    cond = req["condition"]
    sig = log.signals.get(cond["signal"])
    if sig is None:
        return [CheckResult("CHK-SIGNAL", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason=cond["signal"], basis=basis)]
    if ch not in log.tripped:
        return [CheckResult("CHK-SIGNAL", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason=f"tripped[{ch}]", basis=basis)]

    n_ticks = _ticks(req["qualification"], log.ts_s)
    tol = req.get("tolerance", {})
    thr_tol = float(tol.get("threshold_abs_tierA", 0.0) if tier == "A" else tol.get("threshold_abs_tierB", 0.0))
    lat_tol = int(tol.get("latency_ticks", 0))
    thr = float(cond["threshold"]["value"])

    certain, possible = _mask(sig, cond["operator"], thr, thr_tol)
    # Fail-safe ticks (status -1) force every channel tripped by REQ-FS-INPUT-01, and the
    # ticks after them are REQ-FS-AFTER-01 (undefined). Neither is evidence about THIS
    # requirement, so the trip search is confined to the defined, pre-fail-safe region.
    inv = np.where(log.status == -1)[0]
    k_stop = int(inv[0]) if len(inv) else len(log.t)
    certain = certain.copy(); possible = possible.copy()
    certain[k_stop:] = False
    possible[k_stop:] = False
    k_early = _first_run_start(possible, n_ticks)
    k_late = _first_run_start(certain, n_ticks)
    tripped = log.tripped[ch].copy()
    tripped[k_stop:] = 0
    k_trip = _first_index(tripped, 1)
    if k_stop < len(log.t) and k_early is None and k_trip is None:
        out.append(CheckResult("CHK-COND-REACHED", rid, INCONCLUSIVE, reason_code="FAILSAFE_BEFORE_CONDITION",
                               reason=f"fail-safe at tick {k_stop} before the condition qualified; see REQ-FS-INPUT-01 checks",
                               basis=basis))
        return out

    if k_early is None:
        if k_trip is not None:
            out.append(CheckResult("CHK-FALSE-TRIP", rid, FAIL, expected="no trip: condition never qualified",
                                   measured={"trip_tick": k_trip}, reason_code="FALSE_TRIP", basis=basis))
        else:
            out.append(CheckResult("CHK-COND-REACHED", rid, INCONCLUSIVE, reason_code="CONDITION_NEVER_MET",
                                   reason=f"{cond['signal']} {cond['operator']} {thr} never held for {n_ticks} ticks",
                                   basis=basis))
        return out
    if k_late is None:
        out.append(CheckResult("CHK-ONSET", rid, INCONCLUSIVE, reason_code="ONSET_AMBIGUOUS",
                               reason="qualifying samples lie only inside the tolerance band", basis=basis))
        return out

    exp_lo = k_early + n_ticks - 1
    exp_hi = k_late + n_ticks - 1
    window = (exp_lo - lat_tol, exp_hi + lat_tol)
    if k_trip is None:
        verdict, code = FAIL, "MISSED_TRIP"
    elif window[0] <= k_trip <= window[1]:
        verdict, code = PASS, "OK"
    elif k_trip < window[0]:
        verdict, code = FAIL, "EARLY_TRIP"
    else:
        verdict, code = FAIL, "LATE_TRIP"
    out.append(CheckResult(
        "CHK-TRIP-LATENCY", rid, verdict,
        expected={"trip_tick": [exp_lo, exp_hi], "trip_time_s": [exp_lo * log.ts_s, exp_hi * log.ts_s],
                  "qualification_ticks": n_ticks},
        measured={"trip_tick": k_trip, "trip_time_s": None if k_trip is None else k_trip * log.ts_s,
                  "onset_tick": k_late, "latency_ticks": None if k_trip is None else k_trip - k_late},
        tolerance={"latency_ticks": lat_tol, "threshold_abs": thr_tol},
        reason_code=code, basis=basis))

    # FET permissions while tripped
    while_tripped = req.get("expected_outputs", {}).get("while_tripped", {})
    if k_trip is not None and while_tripped:
        k_rec_any = _first_index(tripped, 0, k_trip)
        end = len(tripped) if k_rec_any is None else k_rec_any
        waiting = startup_not_compared(log, startup)      # empty for a pack that starts connected
        declared = enable_masks(log, None, responses)     # empty for a run without response rules
        for name, want in while_tripped.items():
            if name not in ("charge_enable", "discharge_enable"):
                continue
            arr = getattr(log, name)
            seg = arr[k_trip:end]
            if want == "unchanged":
                # "unchanged" means: not affected by THIS channel. Another channel on the same
                # FET may legitimately trip, so compare against the FET formula (REQ-FET-LOGIC)
                # instead of a frozen pre-trip value.
                pair = ("COV", "OCC", "OT", "UT") if name == "charge_enable" else ("CUV", "OCD", "OT", "UT")
                formula = np.ones(len(arr), dtype=np.int64)
                for other in pair:
                    if other in log.tripped:
                        formula &= (log.tripped[other] == 0).astype(np.int64)
                wanted = formula[k_trip:end]
            else:
                wanted = np.full(len(seg), int(want), dtype=np.int64)
            held, due = (m[k_trip:end] for m in declared[name]) if name in declared else (None, None)
            if held is not None:                           # a declared response holds the enable off
                wanted = np.where(held, 0, wanted)
            differs = seg != wanted
            # a pack that starts with its FETs off: before it has connected its enable is 0, and that is not held
            # against it (never for a pack that starts connected: waiting is empty)
            excused = differs & (np.arange(k_trip, k_trip + len(seg)) < waiting.get(name, 0))
            answering = differs & due & (seg == 0) if due is not None else np.zeros(len(seg), dtype=bool)
            ok = not bool(np.any(differs & ~excused & ~answering))
            measured = {name: sorted({int(v) for v in seg})}
            if np.any(excused):
                measured["not_compared_before_tick"] = int(waiting[name])
            if held is not None and (np.any(held) or np.any(answering)):
                measured["declared_responses"] = {"held_off_ticks": int(np.sum(held)), "answer_due_ticks": int(np.sum(answering))}
            out.append(CheckResult(f"CHK-FET-{name.upper()}-DURING", rid, PASS if ok else FAIL,
                                   expected={name: want},
                                   measured=measured,
                                   reason_code="OK" if ok else "FET_MISMATCH", basis=basis))
        bit = while_tripped.get("fault_mask_bit")
        if bit is not None:
            ok = bool((int(log.fault_mask[k_trip]) >> int(bit)) & 1)
            out.append(CheckResult("CHK-FAULTMASK", rid, PASS if ok else FAIL, expected={"bit": int(bit)},
                                   measured={"fault_mask_at_trip": int(log.fault_mask[k_trip])},
                                   reason_code="OK" if ok else "FAULTMASK_BIT_MISSING", basis=basis))

    # recovery (optional)
    rec = req.get("recovery")
    if rec and k_trip is not None:
        m_ticks = _ticks(rec, log.ts_s)
        rcond = rec["condition"]
        rsig = log.signals.get(rcond["signal"])
        if rsig is None:
            out.append(CheckResult("CHK-RECOVERY-COND", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL",
                                   reason=rcond["signal"], basis=basis))
            return out
        rc, rp = _mask(rsig, rcond["operator"], float(rcond["threshold"]["value"]), thr_tol)
        rc[: k_trip + 1] = False
        rp[: k_trip + 1] = False
        r_early = _first_run_start(rp, m_ticks)
        r_late = _first_run_start(rc, m_ticks)
        k_rec = _first_index(tripped, 0, k_trip)
        if r_late is None:
            # The recovery condition holds only inside the tolerance band, or never. Inside the band the samples do
            # not say whether the DUT had to recover, so a recovery that came no earlier than the band allows is not
            # judged, as an onset inside the band is not for the trip (CHK-ONSET above). Sooner than that, or without
            # a sample that could qualify, it is still an EARLY_RECOVERY.
            if k_rec is not None and r_early is not None and k_rec >= r_early + m_ticks - 1 - lat_tol:
                out.append(CheckResult("CHK-RECOVERY-LATENCY", rid, INCONCLUSIVE,
                                       reason_code="BELOW_RESOLUTION" if ambiguous_recovery else "RECOVERY_AMBIGUOUS",
                                       expected="recovery only if its condition qualifies",
                                       measured={"recovery_tick": k_rec, "possible_from_tick": r_early + m_ticks - 1},
                                       reason="the recovery condition holds only inside the tolerance band", basis=basis))
            elif k_rec is not None:
                out.append(CheckResult("CHK-RECOVERY-LATENCY", rid, FAIL, reason_code="EARLY_RECOVERY",
                                       expected="latched: recovery condition never qualified",
                                       measured={"recovery_tick": k_rec}, basis=basis))
            else:
                out.append(CheckResult("CHK-RECOVERY-COND", rid, INCONCLUSIVE, reason_code="CONDITION_NEVER_MET",
                                       reason="recovery condition never held for M ticks within the log", basis=basis))
        else:
            rlo = r_early + m_ticks - 1
            rhi = r_late + m_ticks - 1
            if k_rec is None:
                v, code = FAIL, "MISSED_RECOVERY"
            elif rlo - lat_tol <= k_rec <= rhi + lat_tol:
                v, code = PASS, "OK"
            elif k_rec < rlo - lat_tol:
                v, code = FAIL, "EARLY_RECOVERY"
            else:
                v, code = FAIL, "LATE_RECOVERY"
            out.append(CheckResult(
                "CHK-RECOVERY-LATENCY", rid, v,
                expected={"recovery_tick": [rlo, rhi], "recovery_time_s": [rlo * log.ts_s, rhi * log.ts_s]},
                measured={"recovery_tick": k_rec, "recovery_time_s": None if k_rec is None else k_rec * log.ts_s,
                          "recovery_onset_tick": r_late},
                tolerance={"latency_ticks": lat_tol}, reason_code=code, basis=basis))
    return out


def aggregate(checks: list[CheckResult]) -> str:
    verdicts = {c.verdict for c in checks}
    if FAIL in verdicts:
        return FAIL
    if INCONCLUSIVE in verdicts:
        return INCONCLUSIVE
    return PASS


# --------------------------------------------------------------------------
# fail-safe (REQ-FS-INPUT-01)
# --------------------------------------------------------------------------
def input_invalid(v_max: float, v_min: float, i: float, temperature: Optional[float] = None) -> bool:
    """Input validity classes of REQ-FS-INPUT-01, evaluated on the samples the DUT received:
    a non-finite value, a negative group voltage, max < min, or (when the DUT receives a
    temperature) a temperature outside TEMPERATURE_RANGE_C is invalid."""
    if any(not np.isfinite(v) for v in (v_max, v_min, i)):
        return True
    if v_max < 0 or v_min < 0 or v_max < v_min:
        return True
    if temperature is not None:
        if not np.isfinite(temperature) or not (TEMPERATURE_RANGE_C[0] <= temperature <= TEMPERATURE_RANGE_C[1]):
            return True
    return False


def invalid_input_mask(log: SignalLog) -> np.ndarray:
    """Boolean mask of ticks whose input sample is invalid (float32, as the DUT saw it)."""
    vmax = log.signals["max_group_voltage_v"].astype(np.float32)
    vmin = log.signals["min_group_voltage_v"].astype(np.float32)
    cur = log.signals["pack_current_a"].astype(np.float32)
    if "temperature_c" in log.signals:
        temp = log.signals["temperature_c"].astype(np.float32)
        return np.array([input_invalid(float(a), float(b), float(c), float(t)) for a, b, c, t in zip(vmax, vmin, cur, temp)], dtype=bool)
    return np.array([input_invalid(float(a), float(b), float(c)) for a, b, c in zip(vmax, vmin, cur)], dtype=bool)


def evaluate_fail_safe_requirement(req: dict, log: SignalLog) -> list[CheckResult]:
    """Evaluate a ``kind: fail_safe`` requirement carrying ``expected_outputs.on_invalid_tick``.

    The expected-invalid ticks are derived from the logged input samples alone (the
    requirement lists the invalid classes); on every such tick the DUT must show the
    fail-safe outputs (CHK-FS-ON-INVALID). Valid ticks before the first invalid one must
    not be declared fail-safe (CHK-FS-NO-FALSE). Valid ticks after an invalid one are
    REQ-FS-AFTER-01 (undefined) and are not judged here.
    """
    rid = req["id"]
    basis = req.get("status", "assumed")
    want = (req.get("expected_outputs") or {}).get("on_invalid_tick")
    if not want:
        return [CheckResult("CHK-FS-SPEC", rid, INCONCLUSIVE, reason_code="REQ_UNDEFINED",
                            reason="requirement has no expected_outputs.on_invalid_tick", basis=basis)]
    grid_err = log.check_grid()
    if grid_err:
        return [CheckResult("CHK-TICKGRID", rid, INCONCLUSIVE, reason_code="TICK_GRID", reason=grid_err, basis=basis)]
    for s in ("max_group_voltage_v", "min_group_voltage_v", "pack_current_a"):
        if s not in log.signals:
            return [CheckResult("CHK-SIGNAL", rid, INCONCLUSIVE, reason_code="MISSING_SIGNAL", reason=s, basis=basis)]

    inv = invalid_input_mask(log)
    first = int(np.argmax(inv)) if inv.any() else len(inv)
    out: list[CheckResult] = []

    # 1) no false fail-safe on the valid ticks before the first invalid tick
    fs_status = int(want.get("status", -1))
    false_fs = np.where(log.status[:first] == fs_status)[0]
    out.append(CheckResult("CHK-FS-NO-FALSE", rid, FAIL if len(false_fs) else PASS,
                           expected={"status_on_valid_ticks": f"!= {fs_status}"},
                           measured={"valid_ticks_checked": first, "false_fail_safe_ticks": [int(k) for k in false_fs[:10]]},
                           reason_code="FALSE_FAILSAFE" if len(false_fs) else "OK", basis=basis))

    # 2) fail-safe outputs on every invalid tick
    if not inv.any():
        out.append(CheckResult("CHK-FS-ON-INVALID", rid, INCONCLUSIVE, reason_code="CONDITION_NEVER_MET",
                               reason="no invalid input sample in the log", basis=basis))
        return out
    ks = np.where(inv)[0]
    bad: dict = {}
    for name, exp in want.items():
        if name == "status":
            got = log.status[ks]
            ok = got == int(exp)
        elif name in ("charge_enable", "discharge_enable"):
            got = getattr(log, name)[ks]
            ok = got == int(exp)
        elif name == "fault_mask_bit":
            got = (log.fault_mask[ks] >> int(exp)) & 1
            ok = got == 1
        elif name == "all_channels_tripped":
            if not exp:
                continue
            got = np.array([all(int(log.tripped[ch][k]) == 1 for ch in log.tripped) for k in ks], dtype=bool)
            ok = got
        else:
            continue
        ok = np.asarray(ok, dtype=bool)
        if not ok.all():
            j = int(np.argmax(~ok))
            bad[name] = {"first_bad_tick": int(ks[j]), "expected": exp, "logged": int(np.asarray(got)[j])}
    out.append(CheckResult("CHK-FS-ON-INVALID", rid, FAIL if bad else PASS, expected=want,
                           measured={"invalid_ticks": int(inv.sum()), "first_invalid_tick": int(ks[0]), "mismatches": bad},
                           reason_code="FAILSAFE_MISMATCH" if bad else "OK", basis=basis))

    # 3) valid ticks after an invalid one: REQ-FS-AFTER-01 is undefined -> INCONCLUSIVE, observation recorded
    after = np.where(~inv & (np.arange(len(inv)) > ks[0]))[0]
    if len(after):
        k0 = int(after[0])
        obs = {"status": int(log.status[k0]), "charge_enable": int(log.charge_enable[k0]),
               "discharge_enable": int(log.discharge_enable[k0]),
               "tripped": {ch: int(log.tripped[ch][k0]) for ch in log.tripped}}
        clears = {}
        for ch in log.tripped:
            z = np.where(log.tripped[ch][k0:] == 0)[0]
            clears[ch] = int(k0 + z[0]) if len(z) else None
        out.append(CheckResult("CHK-FS-AFTER", "REQ-FS-AFTER-01", INCONCLUSIVE, reason_code="REQ_UNDEFINED",
                               reason="behaviour on valid ticks after an invalid tick is not specified; observation recorded",
                               measured={"valid_ticks_after": int(len(after)), "first_valid_tick_after": k0,
                                         "observed_at_first_valid_tick": obs, "observed_clear_tick": clears},
                               basis="undefined"))
    return out
