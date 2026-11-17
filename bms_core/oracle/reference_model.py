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

Start condition of the FETs (a condition the run declares, not a row of the requirement set). The
model above is a pack that is connected from the first tick: without a fault both enables are 1
from tick 0. A run can declare that its pack starts with its FETs off and connects by itself
within a deadline (``startup``, bms_core.oracle.applicability.startup_of). Then an enable that is
still 0 is not compared before the DUT turned it on for the first time, at most until the
deadline tick (checks.startup_not_compared); from there on every tick is compared as above, so an
enable that goes on while the model holds it off, or goes off again without a fault, is a
mismatch. One more check, CHK-STARTUP-CONNECT, says whether each enable met the deadline
(startup_window, startup_check). Trip flags, status and mask are compared on every tick in both
cases.

Responses the run declares (bms_core/oracle/responses.py): what the enables do after a command from
outside or a pack condition, each with a deadline. A rule that turns an enable off makes 0 the
expected value from the answer of the DUT on; a rule that turns it on is the start condition again,
from its trigger. CHK-PACK-RESPONSE judges each deadline. From the answer of a rule that shuts the
pack down, trip flags, status and mask are not compared any more.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .checks import (CHANNELS, FAIL, FET_ENABLES, INCONCLUSIVE, PASS, CheckResult, SignalLog, enable_masks, input_invalid,
                     startup_deadline_tick, startup_not_compared)
from .responses import response_checks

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


def startup_window(ref: dict, log: SignalLog, startup: Optional[dict], *, held_off: Optional[dict] = None) -> Optional[dict]:
    """What a run whose pack starts with its FETs off shows about its connection, per enable; None for a pack that
    starts connected (``startup`` None).

    ``startup`` is ``{"startup_s": <deadline in s>}``. Returns ``{"startup_s", "deadline_tick", "ticks", "enables":
    {enable: {"state", "first_on_tick", "first_on_s", "not_compared_ticks", "held_off_by"}}}``. The state of an enable:

    * ``connected``: its first 1 is at or before the deadline tick;
    * ``pending``: it was not turned on, and the log ends before the deadline tick (nothing is owed yet);
    * ``undefined``: not on at the deadline tick, which follows an invalid input (REQ-FS-AFTER-01: undefined);
    * ``held_off``: not on at the deadline tick, where the reference trace holds it off (``held_off_by``: the tripped
      channels of that enable, or ``invalid input``): nothing is owed while a protection inhibits it;
    * ``late``: not on at the deadline tick although the reference trace expects it on.

    ``held_off`` {enable: bool array}: the ticks on which a declared response of the pack holds the enable off
    (checks.enable_masks); such an enable is ``held_off`` at the deadline, by ``a declared response``.
    """
    if not startup:
        return None
    n = len(log.t)
    last = startup_deadline_tick(startup["startup_s"], log.ts_s)
    waiting = startup_not_compared(log, startup)
    inhibit = {"charge_enable": CHARGE_INHIBIT, "discharge_enable": DISCHARGE_INHIBIT}
    enables = {}
    for name in FET_ENABLES:
        on = np.flatnonzero(np.asarray(getattr(log, name)) == 1)
        first_on = int(on[0]) if len(on) else None
        held_by: list = []
        if first_on is not None and first_on <= last:
            state = "connected"
        elif n <= last:
            state = "pending"
        elif held_off is not None and bool(held_off[name][last]):
            state, held_by = "held_off", ["a declared response"]
        elif bool(ref["undefined"][last]):
            state = "undefined"
        elif int(ref[name][last]) == 0:
            state = "held_off"
            if int(ref["status"][last]) == -1:
                held_by = ["invalid input"]
            else:
                held_by = [ch for ch in inhibit[name] if ch in ref["tripped"] and int(ref["tripped"][ch][last]) == 1]
        else:
            state = "late"
        enables[name] = {"state": state, "first_on_tick": first_on,
                         "first_on_s": None if first_on is None else round(first_on * log.ts_s, 9),
                         "not_compared_ticks": int(waiting[name]), "held_off_by": held_by}
    return {"startup_s": float(startup["startup_s"]), "deadline_tick": int(last), "ticks": int(n), "enables": enables}


def startup_check(window: dict, rid: str, ts_s: float) -> CheckResult:
    """CHK-STARTUP-CONNECT for a run whose pack starts with its FETs off (``window``: startup_window): FAIL
    (STARTUP_LATE) when an enable is still off at the deadline tick although the reference trace expects it on; else
    INCONCLUSIVE when an enable was not turned on and nothing can be said about it: the tick of the deadline follows an
    invalid input (REQ_UNDEFINED), or the log ends before the deadline (STARTUP_PENDING); else PASS: every enable
    was turned on in time, or a protection holds it off at the deadline."""
    last, enables = window["deadline_tick"], window["enables"]
    by_state: dict = {}
    for name in FET_ENABLES:
        by_state.setdefault(enables[name]["state"], []).append(name)

    def tell(name: str) -> str:
        e = enables[name]
        if e["state"] == "connected":
            return f"{name} on from tick {e['first_on_tick']} ({e['first_on_s']:g} s)"
        if e["state"] == "held_off":
            return f"{name} held off at the deadline by {', '.join(e['held_off_by']) or 'the reference trace'}"
        if e["state"] == "late":
            later = "never on in this log" if e["first_on_tick"] is None else \
                f"first on at tick {e['first_on_tick']} ({e['first_on_s']:g} s)"
            return f"{name} still off at the deadline although nothing holds it off ({later})"
        if e["state"] == "undefined":
            return f"{name} not on at the deadline, which follows an invalid input (not specified)"
        return f"{name} not turned on before the log ends"

    told = "; ".join(tell(name) for name in FET_ENABLES)
    deadline = f"deadline {window['startup_s']:g} s (tick {last})"
    if "late" in by_state:
        verdict, code = FAIL, "STARTUP_LATE"
        reason = f"the pack starts with its FETs off and did not connect in time: {told}; {deadline}"
    elif "undefined" in by_state:
        verdict, code = INCONCLUSIVE, "REQ_UNDEFINED"
        reason = f"the connection of a pack that starts with its FETs off is not judged here: {told}; {deadline}"
    elif "pending" in by_state:
        verdict, code = INCONCLUSIVE, "STARTUP_PENDING"
        reason = (f"the log ends at tick {window['ticks'] - 1} ({(window['ticks'] - 1) * ts_s:g} s), before the {deadline}, "
                  f"and the pack had not connected: {told}; what its FETs do after the connection was not shown")
    else:
        verdict, code = PASS, "OK"
        reason = f"the pack starts with its FETs off: {told}; {deadline}"
    return CheckResult("CHK-STARTUP-CONNECT", rid, verdict,
                       expected={"initial_fets": "off", "connected_by_s": window["startup_s"], "deadline_tick": last},
                       measured={name: {k: enables[name][k] for k in ("state", "first_on_tick", "first_on_s", "held_off_by")}
                                 for name in FET_ENABLES},
                       reason_code=code, reason=reason)


def compare_trace(ref: dict, log: SignalLog, *, req_ids: list[str], latency_ticks: int = 0,
                  startup: Optional[dict] = None, responses: Optional[dict] = None) -> list[CheckResult]:
    """CHK-TRACE-REFMODEL: compare expected vs logged outputs on every defined tick.

    Mismatches within +/- latency_ticks of a transition are tolerated; ticks flagged
    undefined (after an invalid input) are reported separately as INCONCLUSIVE.
    ``startup`` (the start condition of a run whose pack starts with its FETs off, see the module
    docstring): an enable is not compared on its leading ticks of startup_not_compared, and
    CHK-STARTUP-CONNECT follows the trace check. ``responses`` (the plan of the response rules the
    run declares, bms_core.oracle.responses.response_plan): an enable a rule holds off is expected
    off, one whose answer is still due is not compared, trip flags, status and mask are not compared
    from the tick a rule shut the pack down, and one CHK-PACK-RESPONSE per trigger follows. None for
    both: every tick is compared, as before.
    """
    out: list[CheckResult] = []
    defined = ~ref["undefined"]
    rid = ",".join(req_ids) if req_ids else "REQ-TRACE"
    masks = enable_masks(log, None, responses)             # empty without declared responses
    expected = {name: np.where(masks[name][0], 0, ref[name]) if name in masks else ref[name] for name in FET_ENABLES}
    down = responses.get("shutdown_tick") if responses else None      # the pack is shut down from this tick on
    window = startup_window({**ref, **expected}, log, startup, held_off={name: m[0] for name, m in masks.items()} or None)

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
        if down is not None:
            bad[down:] = False                             # a pack that is shut down does not watch its cells
        detail[f"tripped_{ch}"] = int(bad.sum())
        total_bad += int(bad.sum())
        if bad.any():
            k = int(np.argmax(bad))
            detail[f"first_mismatch_{ch}"] = {"tick": k, "expected": int(ref["tripped"][ch][k]), "logged": int(log.tripped[ch][k])}
    for name in ("charge_enable", "discharge_enable", "status"):
        bad = _mismatch(expected.get(name, ref[name]), getattr(log, name))
        if window is not None and name in window["enables"]:
            bad[: window["enables"][name]["not_compared_ticks"]] = False     # the pack has not connected yet
        if name in masks:
            bad &= ~(masks[name][1] & (np.asarray(getattr(log, name)) == 0))     # the answer of a response is still due
        elif down is not None:
            bad[down:] = False                             # the status of a pack that is shut down
        detail[name] = int(bad.sum())
        total_bad += int(bad.sum())
    # the channel mask bits are a function of the trip flags, so compare them with the same tolerance
    bits = int(ref.get("channel_bits", 0xF))
    bad_mask = _mismatch(ref["fault_mask"] & bits, log.fault_mask & bits)
    if down is not None:
        bad_mask[down:] = False
    detail["fault_mask_channel_bits"] = int(bad_mask.sum())
    total_bad += int(bad_mask.sum())

    reason = f"{total_bad} mismatching samples on {int(defined.sum())} defined ticks"
    if window is not None:
        left_out = {name: window["enables"][name]["not_compared_ticks"] for name in FET_ENABLES}
        detail["startup_not_compared_ticks"] = left_out
        reason += ("; the pack starts with its FETs off, so an enable that is still off is not compared before its first "
                   f"turn-on or the deadline tick {window['deadline_tick']}: "
                   + ", ".join(f"{name} on its first {k} ticks" for name, k in left_out.items()))
    if responses:
        detail["declared_responses"] = {"triggers": len(responses["events"]), "shutdown_tick": down,
                                        "held_off_ticks": {name: int(np.sum(masks[name][0])) for name in FET_ENABLES}}
        if responses["events"]:
            reason += (f"; {len(responses['events'])} trigger(s) of the declared responses of the pack: an enable a rule holds "
                       "off is expected off, and one whose answer is still due is not compared")
        else:
            reason += "; no trigger of the declared responses of the pack happened in this run"
        if down is not None:
            reason += f"; the pack is shut down from tick {down}, so trip flags, status and mask are not compared from there"
    out.append(CheckResult("CHK-TRACE-REFMODEL", rid, PASS if total_bad == 0 else FAIL,
                           expected="reference trace from requirements", measured=detail,
                           tolerance={"latency_ticks": latency_ticks},
                           reason_code="OK" if total_bad == 0 else "TRACE_MISMATCH",
                           reason=reason))
    if window is not None:
        out.append(startup_check(window, rid, log.ts_s))
    out += response_checks(responses, expected, ref["undefined"], log, rid)
    if ref["undefined"].any():
        out.append(CheckResult("CHK-TRACE-AFTER-INVALID", "REQ-FS-AFTER-01", INCONCLUSIVE,
                               measured={"undefined_ticks": int(ref["undefined"].sum()),
                                         "observed_tripped_at_first_undefined": {ch: int(log.tripped[ch][int(np.argmax(ref['undefined']))]) for ch in CHANNELS if ch in log.tripped}},
                               reason_code="REQ_UNDEFINED",
                               reason="behaviour after an invalid input tick is not specified; observation recorded"))
    return out
