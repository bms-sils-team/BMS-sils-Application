"""Tick-level reference model derived from the requirement set.

This is the *completeness* layer of the oracle: for every tick it computes what a
correct implementation of the requirements would output, given only the inputs
the DUT saw. The event checks in ``checks.py`` give readable metrics (trip tick,
latency); this trace catches everything else (re-trip cycles, interrupted
recoveries, ordering effects between channels).

Independence: written from the requirement text, never from the DUT source, and
takes no DUT configuration. Its own unit tests use hand-computed tables.

Model (from the requirement set):
* a channel qualifies on tick k when its condition holds for the DUT input sample
  of tick k; after N consecutive qualifying ticks it is tripped on the N-th;
* while tripped, it recovers after M consecutive recovery-qualifying ticks;
* counters reset on any non-qualifying tick;
* charge_enable = NOT(COV OR OCC), discharge_enable = NOT(CUV OR OCD) (REQ-FET-LOGIC);
* an invalid input tick (REQ-FS-INPUT-01) yields status -1, all channels tripped,
  both FETs off, mask 0xF | bit31; valid ticks *after* an invalid tick are REQ-FS-AFTER-01
  (undefined) and are masked out of the comparison; further invalid ticks stay defined.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .checks import CHANNELS, FAIL, INCONCLUSIVE, PASS, CheckResult, SignalLog, input_invalid

INVALID_BIT = 1 << 31
MASK_BIT = {"COV": 0, "CUV": 1, "OCC": 2, "OCD": 3, "OT": 4, "UT": 5}
SIGNAL_OF = {"COV": "max_group_voltage_v", "CUV": "min_group_voltage_v", "OCC": "pack_current_a", "OCD": "pack_current_a",
             "OT": "temperature_c", "UT": "temperature_c"}
CHARGE_INHIBIT = ("COV", "OCC", "OT", "UT")      # REQ-FET-LOGIC-01
DISCHARGE_INHIBIT = ("CUV", "OCD", "OT", "UT")   # REQ-FET-LOGIC-02


@dataclass
class ChannelRule:
    channel: str
    signal: str
    trip_op: str
    trip_thr: float
    n_ticks: int
    rec_op: Optional[str]
    rec_thr: Optional[float]
    m_ticks: Optional[int]


def rules_from_requirements(reqs: list[dict]) -> dict[str, ChannelRule]:
    """Pick one trip requirement per channel (the caller passes only applicable ones)."""
    rules: dict[str, ChannelRule] = {}
    for r in reqs:
        if r.get("kind") != "trip" or r["channel"] not in CHANNELS:
            continue
        if r["channel"] in rules:
            raise ValueError(f"more than one applicable trip requirement for {r['channel']}: {rules[r['channel']]}, {r['id']}")
        c = r["condition"]
        rec = r.get("recovery")
        rules[r["channel"]] = ChannelRule(
            channel=r["channel"], signal=c["signal"], trip_op=c["operator"], trip_thr=float(c["threshold"]["value"]),
            n_ticks=int(r["qualification"].get("ticks") or round(r["qualification"]["time_s"] / 0.1)),
            rec_op=rec["condition"]["operator"] if rec else None,
            rec_thr=float(rec["condition"]["threshold"]["value"]) if rec else None,
            m_ticks=(int(rec.get("ticks")) if rec and rec.get("ticks") else None),
        )
    return rules


def _holds(x: np.float32, op: str, thr: float) -> bool:
    t = np.float32(thr)
    return bool(x >= t) if op == ">=" else bool(x <= t)


# The validity classes are shared with the event-level fail-safe check so both oracle
# layers agree on which ticks REQ-FS-INPUT-01 governs.
_input_invalid = input_invalid


def reference_trace(rules: dict[str, ChannelRule], log: SignalLog, *, ts_s: Optional[float] = None) -> dict:
    """Expected per-tick outputs for the inputs in ``log``.

    Returns dict with 'tripped' {ch: array}, 'charge_enable', 'discharge_enable',
    'status', 'fault_mask', and 'undefined' (bool mask of ticks after an invalid tick).
    """
    n = len(log.t)
    vmax = log.signals["max_group_voltage_v"].astype(np.float32)
    vmin = log.signals["min_group_voltage_v"].astype(np.float32)
    cur = log.signals["pack_current_a"].astype(np.float32)
    sig = {"max_group_voltage_v": vmax, "min_group_voltage_v": vmin, "pack_current_a": cur}
    temp = log.signals["temperature_c"].astype(np.float32) if "temperature_c" in log.signals else None
    if temp is not None:
        sig["temperature_c"] = temp
    # the channels the DUT provides (v1: 4, v2: 6); a fail-safe tick trips all of them
    channels = [ch for ch in CHANNELS if ch in log.tripped]
    all_bits = sum(1 << MASK_BIT[ch] for ch in channels)

    tripped = {ch: np.zeros(n, dtype=np.int64) for ch in channels}
    status = np.zeros(n, dtype=np.int64)
    mask = np.zeros(n, dtype=np.int64)
    undefined = np.zeros(n, dtype=bool)
    state = {ch: [0, 0] for ch in channels}   # [count, tripped]
    seen_invalid = False

    for k in range(n):
        invalid_k = _input_invalid(float(vmax[k]), float(vmin[k]), float(cur[k]),
                                   None if temp is None else float(temp[k]))
        # REQ-FS-INPUT-01 is a per-tick statement, so every invalid tick is fully defined.
        # Only VALID ticks that follow an invalid one fall under REQ-FS-AFTER-01 (undefined).
        if seen_invalid and not invalid_k:
            undefined[k] = True
        if invalid_k:
            status[k] = -1
            for ch in channels:
                state[ch] = [0, 1]
                tripped[ch][k] = 1
            mask[k] = all_bits | INVALID_BIT
            seen_invalid = True
            continue
        m = 0
        for ch in channels:
            rule = rules.get(ch)
            cnt, trp = state[ch]
            if rule is None:
                tripped[ch][k] = trp
                if trp:
                    m |= 1 << MASK_BIT[ch]
                continue
            x = sig[rule.signal][k]
            if not trp:
                cnt = cnt + 1 if _holds(x, rule.trip_op, rule.trip_thr) else 0
                if cnt >= rule.n_ticks:
                    trp, cnt = 1, 0
            else:
                if rule.rec_op is None:
                    cnt = 0
                else:
                    cnt = cnt + 1 if _holds(x, rule.rec_op, rule.rec_thr) else 0
                    if cnt >= rule.m_ticks:
                        trp, cnt = 0, 0
            state[ch] = [cnt, trp]
            tripped[ch][k] = trp
            if trp:
                m |= 1 << MASK_BIT[ch]
        mask[k] = m

    def _nor(names):
        acc = np.zeros(n, dtype=np.int64)
        for ch in names:
            if ch in tripped:
                acc |= tripped[ch]
        return np.where(acc == 1, 0, 1)

    charge = _nor(CHARGE_INHIBIT)
    discharge = _nor(DISCHARGE_INHIBIT)
    inv = status == -1
    charge[inv] = 0
    discharge[inv] = 0
    return {"tripped": tripped, "charge_enable": charge, "discharge_enable": discharge,
            "status": status, "fault_mask": mask, "undefined": undefined, "channel_bits": all_bits}


def compare_trace(ref: dict, log: SignalLog, *, req_ids: list[str], latency_ticks: int = 0) -> list[CheckResult]:
    """CHK-TRACE-REFMODEL: compare expected vs logged outputs on every defined tick.

    Mismatches within +/- latency_ticks of a transition are tolerated; ticks flagged
    undefined (after an invalid input) are reported separately as INCONCLUSIVE.
    """
    out: list[CheckResult] = []
    defined = ~ref["undefined"]
    rid = ",".join(req_ids) if req_ids else "REQ-TRACE"

    def _mismatch(exp: np.ndarray, got: np.ndarray) -> np.ndarray:
        bad = (exp != got) & defined
        if latency_ticks > 0 and bad.any():
            # tolerate a mismatch if the expected signal transitions within the window
            trans = np.zeros_like(bad)
            d = np.where(np.diff(exp) != 0)[0] + 1
            for k in d:
                trans[max(0, k - latency_ticks): k + latency_ticks + 1] = True
            bad &= ~trans
        return bad

    total_bad = 0
    detail = {}
    for ch in CHANNELS:
        if ch not in log.tripped or ch not in ref["tripped"]:
            continue
        bad = _mismatch(ref["tripped"][ch], log.tripped[ch])
        detail[f"tripped_{ch}"] = int(bad.sum())
        total_bad += int(bad.sum())
        if bad.any():
            k = int(np.argmax(bad))
            detail[f"first_mismatch_{ch}"] = {"tick": k, "expected": int(ref["tripped"][ch][k]), "logged": int(log.tripped[ch][k])}
    for name in ("charge_enable", "discharge_enable", "status"):
        bad = _mismatch(ref[name], getattr(log, name))
        detail[name] = int(bad.sum())
        total_bad += int(bad.sum())
    # the channel mask bits are a function of the trip flags, so compare them with the same tolerance
    bits = int(ref.get("channel_bits", 0xF))
    bad_mask = _mismatch(ref["fault_mask"] & bits, log.fault_mask & bits)
    detail["fault_mask_channel_bits"] = int(bad_mask.sum())
    total_bad += int(bad_mask.sum())

    out.append(CheckResult("CHK-TRACE-REFMODEL", rid, PASS if total_bad == 0 else FAIL,
                           expected="reference trace from requirements", measured=detail,
                           tolerance={"latency_ticks": latency_ticks},
                           reason_code="OK" if total_bad == 0 else "TRACE_MISMATCH",
                           reason=f"{total_bad} mismatching samples on {int(defined.sum())} defined ticks"))
    if ref["undefined"].any():
        out.append(CheckResult("CHK-TRACE-AFTER-INVALID", "REQ-FS-AFTER-01", INCONCLUSIVE,
                               measured={"undefined_ticks": int(ref["undefined"].sum()),
                                         "observed_tripped_at_first_undefined": {ch: int(log.tripped[ch][int(np.argmax(ref['undefined']))]) for ch in CHANNELS if ch in log.tripped}},
                               reason_code="REQ_UNDEFINED",
                               reason="behaviour after an invalid input tick is not specified; observation recorded"))
    return out
