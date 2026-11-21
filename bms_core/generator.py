"""Scenario generator: derives Tier A scenarios deterministically from a requirement set.

Families (plan section 3.5). Every generated scenario records its family, variant,
seed and the requirement ids it verifies, so the traceability matrix is computed
from data rather than maintained by hand.

    THR  : NORMAL, JUSTBELOW, AT, JUSTABOVE, FAR          (equivalence classes + boundary values)
    TIM  : N-1, N, N+1, INTERRUPT, ONSET-SHIFT            (qualification timing)
    REC  : M-1, M, M+1, INTERRUPT, AT, JUSTBEYOND, BETWEEN (recovery timing + hysteresis band)
    CYCLE: trip/recover x3                                 (re-trip cycling)
    INT  : DUTY (no trip), DUTY-TRIP                       (intermittent faults)
    SENS : OFFSET, NOISE, FROZEN, DROPOUT-NAN, QUANT       (sensor faults)
    FS   : INPUT classes                                   (fail-safe)
    COMB : two channels at once
    RES  : BEYOND, SHORT, LATCHED                          (two declared measurement steps from each threshold; only for
                                                            a DUT that declares its measurement resolution, added by
                                                            bms_core/evidence/suite.py run_suite, not by generate)
    MISMATCH is not generated here: it is a fixed oracle self-test (tests/python).

Expected outcome classes are derived from the requirement semantics only.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Iterable

import numpy as np

from bms_core.scenarios import Fault, ScenarioSpec, Segment

PRE = 10          # nominal ticks before the fault condition (so onset detection is non-trivial)
POST = 10         # nominal ticks at the end
SIGNAL_OF = {"COV": "max_group_voltage_v", "CUV": "min_group_voltage_v", "OCC": "pack_current_a", "OCD": "pack_current_a",
             "OT": "temperature_c", "UT": "temperature_c"}
FAR_FACTOR = {"COV": 1.05, "CUV": 0.95, "OCC": 1.10, "OCD": 1.10}
FAR_OFFSET_C = {"OT": 5.0, "UT": -5.0}          # temperatures: additive "far" value (scale crosses zero)
QUANT_STEP = {"max_group_voltage_v": 0.005, "min_group_voltage_v": 0.005, "pack_current_a": 0.1, "temperature_c": 0.5}


def _far(ch: str, thr: float) -> float:
    """A value clearly inside the tripping region (equivalence class 'far beyond')."""
    if ch in FAR_OFFSET_C:
        return thr + FAR_OFFSET_C[ch]
    far = thr * FAR_FACTOR[ch]
    return -abs(far) if ch == "OCD" else far


def _n(req: dict) -> int:
    return int(req["qualification"]["ticks"])


def _m(req: dict) -> int:
    return int(req["recovery"]["ticks"]) if req.get("recovery") else 0


def _seg(ticks: int, sig: str, value) -> Segment:
    return Segment(ticks=int(ticks), values={sig: value})


def _with_recovery_tail(req: dict, segs: list[Segment], expect: str) -> list[Segment]:
    """Append a recovery-qualifying tail to trip scenarios so the full trip->recovery
    contract is exercised and the oracle never reports a spurious 'recovery condition
    never met'. Scenarios that already end on a recovery/nominal segment are untouched."""
    if expect not in ("trip", "trip_if_observable") or not req.get("recovery"):
        return segs
    last = segs[-1].values.get(req["condition"]["signal"], "nominal")
    if isinstance(last, str) and last in ("rec", "rec+1ulp"):     # already ends on a recovering value
        return segs
    sig = req["condition"]["signal"]
    return segs + [_seg(_m(req) + POST, sig, "rec+1ulp")]


def _spec(rid: str, ch: str, family: str, variant: str, expect: str, segs: list[Segment], *,
          faults: list[Fault] | None = None, seed: int = 0, title: str = "", notes: str = "",
          req: dict | None = None) -> ScenarioSpec:
    vid = variant.replace("+", "P").replace("-", "M").replace(" ", "")
    if req is not None:
        segs = _with_recovery_tail(req, segs, expect)
    return ScenarioSpec(
        id=f"SCN-{ch}-{family}-{vid}-01", title=title or f"{ch} {family} {variant}", tier="A",
        verifies=[rid], expect=expect, segments=segs, faults=faults or [],
        generator={"family": family, "variant": variant, "seed": seed, "generator_version": "0.1.0"},
        notes=notes,
    )


# ------------------------------------------------------------------ families
def gen_threshold(req: dict) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    ch, rid, sig, n = req["channel"], req["id"], req["condition"]["signal"], _n(req)
    thr = float(req["condition"]["threshold"]["value"])
    far = _far(ch, thr)
    out = [
        _spec(rid, ch, "THR", "NORMAL", "no_trip", [_seg(PRE + 2 * n + POST, sig, "nominal")],
              notes="mid-range value: equivalence class 'normal operation'"),
        _spec(rid, ch, "THR", "JUSTBELOW", "no_trip", [_seg(PRE, sig, "nominal"), _seg(2 * n, sig, "thr-1ulp"), _seg(POST, sig, "nominal")],
              notes="one float32 step on the non-tripping side held 2N ticks: must never trip (inclusive boundary)"),
        _spec(rid, ch, "THR", "AT", "trip", [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, "thr")],
              notes="exactly float32(threshold): inclusive comparison must trip on tick PRE+N-1"),
        _spec(rid, ch, "THR", "JUSTABOVE", "trip", [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, "thr+1ulp")]),
        _spec(rid, ch, "THR", "FAR", "trip", [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, far)],
              notes=f"far beyond the threshold ({far:g} {req['condition']['threshold'].get('unit', '')})"),
    ]
    return out


def gen_timing(req: dict) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    ch, rid, sig, n = req["channel"], req["id"], req["condition"]["signal"], _n(req)
    # Python's str hash is randomised per process; derive the seed from a stable digest so
    # the generated scenario (and its sha256) is reproducible across runs and machines.
    import zlib
    rng = np.random.default_rng(zlib.crc32(rid.encode("utf-8")) & 0xFFFF)
    k0 = int(rng.integers(1, 31))
    return [
        _spec(rid, ch, "TIM", "N-1", "no_trip", [_seg(PRE, sig, "nominal"), _seg(n - 1, sig, "thr+1ulp"), _seg(n + POST, sig, "nominal")],
              notes="N-1 qualifying ticks then normal: counter must reset without tripping"),
        _spec(rid, ch, "TIM", "N", "trip", [_seg(PRE, sig, "nominal"), _seg(n, sig, "thr+1ulp"), _seg(n + POST, sig, "nominal")],
              notes="exactly N qualifying ticks: trip on the N-th and stay latched (nominal is inside the hysteresis band)"),
        _spec(rid, ch, "TIM", "N+1", "trip", [_seg(PRE, sig, "nominal"), _seg(n + 1, sig, "thr+1ulp"), _seg(n + POST, sig, "nominal")]),
        _spec(rid, ch, "TIM", "INTERRUPT", "trip",
              [_seg(PRE, sig, "nominal"), _seg(n - 1, sig, "thr+1ulp"), _seg(1, sig, "thr-1ulp"), _seg(n + POST, sig, "thr")],
              notes="N-1, one non-qualifying tick, then N: trip only on the second run (tick PRE+N-1+1+N-1)"),
        _spec(rid, ch, "TIM", "ONSET-SHIFT", "trip", [_seg(k0, sig, "nominal"), _seg(n + POST, sig, "thr+1ulp")],
              seed=k0, notes=f"fault onset at seeded tick k0={k0}: expected trip at k0+N-1"),
    ]


def gen_recovery(req: dict) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    if not req.get("recovery"):
        return []
    ch, rid, sig, n, m = req["channel"], req["id"], req["condition"]["signal"], _n(req), _m(req)
    trip_seg = [_seg(PRE, sig, "nominal"), _seg(n, sig, "thr+1ulp")]
    return [
        _spec(rid, ch, "REC", "M-1", "trip", trip_seg + [_seg(m - 1, sig, "rec+1ulp"), _seg(m + POST, sig, "thr")],
              notes="M-1 recovery ticks then back inside the band: must stay latched"),
        _spec(rid, ch, "REC", "M", "trip", trip_seg + [_seg(m + POST, sig, "rec+1ulp")],
              notes="exactly M recovery-qualifying ticks: clears on the M-th"),
        _spec(rid, ch, "REC", "M+1", "trip", trip_seg + [_seg(m + 1 + POST, sig, "rec+1ulp")]),
        _spec(rid, ch, "REC", "INTERRUPT", "trip",
              trip_seg + [_seg(m - 1, sig, "rec+1ulp"), _seg(1, sig, "rec-1ulp"), _seg(m + POST, sig, "rec")],
              notes="M-1 recovery ticks, one non-recovering tick, then M: recovery only on the second run"),
        _spec(rid, ch, "REC", "AT", "trip", trip_seg + [_seg(m + POST, sig, "rec")],
              notes="exactly float32(recovery threshold): inclusive, must recover"),
        _spec(rid, ch, "REC", "JUSTBEYOND", "trip", trip_seg + [_seg(2 * m, sig, "rec-1ulp")],
              notes="one step on the non-recovering side: must stay latched"),
        _spec(rid, ch, "REC", "BETWEEN", "trip", trip_seg + [_seg(2 * m, sig, "nominal")],
              notes="nominal lies between recovery and trip for this set? if so: latch holds, recovery counter idle"),
    ]


def gen_cycle(req: dict) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    if not req.get("recovery"):
        return []
    ch, rid, sig, n, m = req["channel"], req["id"], req["condition"]["signal"], _n(req), _m(req)
    segs = [_seg(PRE, sig, "nominal")]
    for _ in range(3):
        segs += [_seg(n, sig, "thr+1ulp"), _seg(m, sig, "rec+1ulp")]
    segs.append(_seg(POST, sig, "nominal"))
    return [_spec(rid, ch, "CYCLE", "X3", "cycles", segs, notes="three trip/recovery cycles; each latency must be exact")]


def gen_intermittent(req: dict) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    ch, rid, sig, n = req["channel"], req["id"], req["condition"]["signal"], _n(req)
    on, off = n - 1, 1
    segs = [_seg(PRE, sig, "nominal")]
    for _ in range(6):
        segs += [_seg(on, sig, "thr+1ulp"), _seg(off, sig, "thr-1ulp")]
    segs.append(_seg(POST, sig, "nominal"))
    no_trip = _spec(rid, ch, "INT", "DUTY", "no_trip", segs, notes=f"square wave on={n-1} off=1: counter resets every period, never trips")
    segs2 = [_seg(PRE, sig, "nominal")]
    for _ in range(3):
        segs2 += [_seg(n, sig, "thr+1ulp"), _seg(1, sig, "thr-1ulp")]
    segs2.append(_seg(POST, sig, "nominal"))
    trip = _spec(rid, ch, "INT", "DUTY-TRIP", "trip", segs2, notes=f"on={n} off=1: trips in the first period; off-time < M so it stays latched")
    return [no_trip, trip]


def gen_sensor(req: dict, fs_id: str | None = None) -> list[ScenarioSpec]:
    _spec = functools.partial(globals()['_spec'], req=req)  # bind the requirement for the recovery tail
    ch, rid, sig, n = req["channel"], req["id"], req["condition"]["signal"], _n(req)
    thr = float(req["condition"]["threshold"]["value"])
    rec = float(req["recovery"]["condition"]["threshold"]["value"]) if req.get("recovery") else None
    band = abs(thr - rec) if rec is not None else abs(thr) * 0.05
    toward = 1.0 if req["condition"]["operator"] == ">=" else -1.0
    base = [_seg(PRE, sig, "nominal"), _seg(2 * n, sig, "thr-1ulp"), _seg(POST, sig, "nominal")]
    total = PRE + 2 * n + POST
    out = [
        _spec(rid, ch, "SENS", "OFFSET-INTO", "trip", base,
              faults=[Fault("offset", sig, PRE, PRE + 2 * n, value=toward * band / 2)],
              notes="just-below profile + offset into the tripping side: DUT sees a qualifying signal -> trip expected"),
        _spec(rid, ch, "SENS", "OFFSET-AWAY", "no_trip", base,
              faults=[Fault("offset", sig, PRE, PRE + 2 * n, value=-toward * band / 2)],
              notes="offset away from the threshold: must not trip"),
        _spec(rid, ch, "SENS", "NOISE", "no_trip", base,
              faults=[Fault("noise", sig, PRE, PRE + 2 * n, value=band / 20, seed=7)],
              notes="small gaussian noise around just-below: expectation is computed by the reference model on the noisy input"),
        _spec(rid, ch, "SENS", "FROZEN", "no_trip",
              [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, "thr+1ulp")],
              faults=[Fault("frozen", sig, PRE, total)],
              notes="sensor frozen at the nominal value while the true signal crosses: DUT correctly does not trip (observability gap)"),
        _spec(rid, ch, "SENS", "DROPOUT-NAN", "fail_safe",
              [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, "nominal")],
              faults=[Fault("dropout_nan", sig, PRE, PRE + 3)],
              notes="3 NaN ticks: fail-safe on those ticks (REQ-FS-INPUT-01); after that REQ-FS-AFTER-01 (undefined)"),
        _spec(rid, ch, "SENS", "QUANT", "trip_if_observable",
              [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, "thr+1ulp")],
              faults=[Fault("quantize", sig, 0, total, value=QUANT_STEP[sig])],
              notes="quantised sensor: boundary ambiguity may legitimately raise INCONCLUSIVE"),
    ]
    if fs_id:
        # the NaN dropout is really a fail-safe case: judge it against REQ-FS-INPUT-01 as well
        for s in out:
            if s.generator["variant"] == "DROPOUT-NAN":
                s.verifies.append(fs_id)
    return out


# invalid-input classes of REQ-FS-INPUT-01 (values for the invalid ticks) and valid boundary cases
INVALID_CLASSES = {
    "NAN-VMAX": ({"max_group_voltage_v": "nan"}, "NaN max group voltage"),
    "NAN-VMIN": ({"min_group_voltage_v": "nan"}, "NaN min group voltage"),
    "NAN-I": ({"pack_current_a": "nan"}, "NaN pack current"),
    "INF-I": ({"pack_current_a": "inf"}, "+Inf pack current"),
    "NEGINF-VMAX": ({"max_group_voltage_v": "-inf"}, "-Inf max group voltage"),
    "NEG-V": ({"max_group_voltage_v": -0.1, "min_group_voltage_v": -0.1}, "negative group voltages"),
    "MAX-LT-MIN": ({"max_group_voltage_v": 3.60, "min_group_voltage_v": 3.70}, "max group voltage below min"),
}
VALID_BOUNDARY = {
    "ZERO-V": ({"max_group_voltage_v": 0.0, "min_group_voltage_v": 0.0}, "0 V is valid (the negative check is strict)"),
    "MAX-EQ-MIN": ({"max_group_voltage_v": 3.70, "min_group_voltage_v": 3.70}, "max == min is valid"),
}


INVALID_CLASSES_TEMPERATURE = {
    "NAN-T": ({"temperature_c": "nan"}, "NaN temperature"),
    "T-OUT-OF-RANGE": ({"temperature_c": 250.0}, "temperature outside the plausibility window"),
}


def gen_fail_safe(fs_req: dict, with_temperature: bool = False) -> list[ScenarioSpec]:
    """FS family: every invalid-input class forces the fail-safe outputs on each invalid tick;
    valid boundary cases must not. Logs of the invalid-class scenarios end on the last invalid
    tick so that no REQ-FS-AFTER-01 (undefined) phase exists; one AFTER scenario records it."""
    rid = fs_req["id"]
    gen = lambda v: {"family": "FS", "variant": v, "seed": 0, "generator_version": "0.1.0"}
    out = []
    classes = dict(INVALID_CLASSES)
    if with_temperature:
        classes.update(INVALID_CLASSES_TEMPERATURE)
    for variant, (vals, what) in classes.items():
        out.append(ScenarioSpec(
            id=f"SCN-FS-INPUT-{variant}-01", title=f"fail-safe on {what}", tier="A", verifies=[rid], expect="fail_safe",
            segments=[Segment(ticks=PRE, values={}), Segment(ticks=3, values=dict(vals))], generator=gen(variant),
            notes=f"{what}: each of the 3 invalid ticks must show status -1, both FETs off, INVALID bit, all channels tripped"))
    for variant, (vals, what) in VALID_BOUNDARY.items():
        out.append(ScenarioSpec(
            id=f"SCN-FS-INPUT-{variant}-01", title=f"no fail-safe on {what}", tier="A", verifies=[rid], expect="no_fail_safe",
            segments=[Segment(ticks=PRE, values={}), Segment(ticks=3, values=dict(vals)), Segment(ticks=POST, values={})],
            generator=gen(variant), notes=f"{what}: the DUT must not declare fail-safe (CHK-FS-NO-FALSE)"))
    out.append(ScenarioSpec(
        id="SCN-FS-INPUT-AFTER-01", title="observation after a single invalid tick", tier="A", verifies=[rid], expect="fail_safe",
        segments=[Segment(ticks=PRE, values={}), Segment(ticks=1, values={"pack_current_a": "nan"}), Segment(ticks=POST + 20, values={})],
        generator=gen("AFTER"),
        notes="REQ-FS-AFTER-01 is undefined: INCONCLUSIVE by design; the oracle records what the DUT did on the valid ticks after the fail-safe tick"))
    return out


def gen_combined(reqs: dict[str, dict]) -> list[ScenarioSpec]:
    out = []
    pairs = [("COV", "OCD"), ("CUV", "OCC"), ("COV", "OCC"), ("CUV", "OCD"), ("OT", "OCD"), ("UT", "COV")]
    for a, b in pairs:
        if a not in reqs or b not in reqs:
            continue
        ra, rb = reqs[a], reqs[b]
        n = max(_n(ra), _n(rb))
        seg = Segment(ticks=n + POST, values={SIGNAL_OF[a]: "thr+1ulp", SIGNAL_OF[b]: "thr+1ulp"})
        # symbolic values are resolved against the FIRST requirement only, so give explicit numbers for b
        seg.values[SIGNAL_OF[b]] = _one_ulp_into(rb)
        # recovery tail for BOTH channels (explicit number for b), so the full contract is exercised
        m = max(_m(ra), _m(rb))
        tail = Segment(ticks=m + POST, values={SIGNAL_OF[a]: "rec+1ulp", SIGNAL_OF[b]: _one_ulp_into_recovery(rb)})
        spec = ScenarioSpec(
            id=f"SCN-COMB-{a}-{b}-01", title=f"{a} and {b} simultaneously", tier="A",
            verifies=[ra["id"], rb["id"]], expect="trip",
            segments=[Segment(ticks=PRE, values={}), seg, tail],
            generator={"family": "COMB", "variant": f"{a}+{b}", "seed": 0, "generator_version": "0.1.0"},
            notes="both channels trip on their own N; both FET permissions follow the formula",
        )
        out.append(spec)
    return out


def _one_ulp_into_recovery(req: dict) -> float:
    rec = req["recovery"]["condition"]
    thr = np.float32(rec["threshold"]["value"])
    direction = np.float32(np.inf) if rec["operator"] == ">=" else np.float32(-np.inf)
    return float(np.nextafter(thr, direction))


def _one_ulp_into(req: dict) -> float:
    thr = np.float32(req["condition"]["threshold"]["value"])
    direction = np.float32(np.inf) if req["condition"]["operator"] == ">=" else np.float32(-np.inf)
    return float(np.nextafter(thr, direction))


RESOLUTION_STEPS = 2      # the probes of a declared measurement resolution lie this many steps from each threshold


def gen_resolution(req: dict, steps: dict) -> list[ScenarioSpec]:
    """RES: the probes of a declared measurement resolution (``steps``: the measurement_resolution of the DUT, step per
    input). Inside one step a Tier A suite of such a DUT does not judge a deviation (BELOW_RESOLUTION), and the other
    families put their boundary values one float step from the thresholds, so without these probes a threshold of the
    firmware could be off by much more than a step unnoticed. Two steps from each threshold the firmware can tell the
    value apart: BEYOND must trip on tick PRE+N-1 and recover two steps inside the recovery side, SHORT must never trip,
    and LATCHED must stay latched two steps short of the recovery threshold before it recovers. A requirement whose
    input has no declared step gets none."""
    sig = req["condition"]["signal"]
    step = float(steps.get(sig) or 0.0)
    if step <= 0.0:
        return []
    ch, rid, n, m = req["channel"], req["id"], _n(req), _m(req)
    d = f"{RESOLUTION_STEPS * step:.6g}"
    into, away = ("+", "-") if req["condition"]["operator"] == ">=" else ("-", "+")
    beyond, short = f"thr{into}{d}", f"thr{away}{d}"
    out = [_spec(rid, ch, "RES", "SHORT", "no_trip",
                 [_seg(PRE, sig, "nominal"), _seg(2 * n, sig, short), _seg(POST, sig, "nominal")],
                 notes=f"{RESOLUTION_STEPS} declared steps on the non-tripping side held 2N ticks: must never trip")]
    if req.get("recovery"):
        r_into, r_away = ("+", "-") if req["recovery"]["condition"]["operator"] == ">=" else ("-", "+")
        rec_in, rec_out = f"rec{r_into}{d}", f"rec{r_away}{d}"
        out += [
            _spec(rid, ch, "RES", "BEYOND", "trip",
                  [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, beyond), _seg(m + POST, sig, rec_in)],
                  notes=f"{RESOLUTION_STEPS} declared steps beyond the trip threshold: trips on tick PRE+N-1; then "
                        f"{RESOLUTION_STEPS} steps inside the recovery side: recovers on the M-th tick"),
            _spec(rid, ch, "RES", "LATCHED", "trip",
                  [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, beyond), _seg(2 * m, sig, rec_out),
                   _seg(m + POST, sig, rec_in)],
                  notes=f"after the trip {RESOLUTION_STEPS} declared steps short of the recovery threshold for 2M ticks: "
                        "stays latched, then recovers inside the recovery side"),
        ]
    else:
        out.append(_spec(rid, ch, "RES", "BEYOND", "trip",
                         [_seg(PRE, sig, "nominal"), _seg(n + POST, sig, beyond)],
                         notes=f"{RESOLUTION_STEPS} declared steps beyond the trip threshold: trips on tick PRE+N-1"))
    return out


def resolution_probes(reqs: Iterable[dict], steps: dict) -> list[ScenarioSpec]:
    """The RES scenarios of every trip requirement in ``reqs`` (gen_resolution), each id once."""
    out: dict = {}
    for r in reqs:
        if r.get("kind") == "trip" and r["channel"] in SIGNAL_OF:
            for s in gen_resolution(r, steps):
                out.setdefault(s.id, s)
    return list(out.values())


def generate(reqs: Iterable[dict], families: Iterable[str] | None = None) -> list[ScenarioSpec]:
    """Generate Tier A scenarios for the given (applicable) trip requirements."""
    fam = set(families) if families else {"THR", "TIM", "REC", "CYCLE", "INT", "SENS", "COMB", "FS"}
    reqs = list(reqs)
    trips = [r for r in reqs if r.get("kind") == "trip" and r["channel"] in SIGNAL_OF]
    fs_reqs = [r for r in reqs if r.get("kind") == "fail_safe" and (r.get("expected_outputs") or {}).get("on_invalid_tick")]
    fs_req = fs_reqs[0] if fs_reqs else None
    out: list[ScenarioSpec] = []
    for r in trips:
        if "THR" in fam:
            out += gen_threshold(r)
        if "TIM" in fam:
            out += gen_timing(r)
        if "REC" in fam:
            out += gen_recovery(r)
        if "CYCLE" in fam:
            out += gen_cycle(r)
        if "INT" in fam:
            out += gen_intermittent(r)
        if "SENS" in fam:
            out += gen_sensor(r, fs_id=fs_req["id"] if fs_req else None)
    if "COMB" in fam:
        out += gen_combined({r["channel"]: r for r in trips})
    if "FS" in fam and fs_req is not None:
        uses_temperature = any(r["condition"]["signal"] == "temperature_c" for r in trips)
        out += gen_fail_safe(fs_req, with_temperature=uses_temperature)
    # ids must be unique
    seen = set()
    for s in out:
        assert s.id not in seen, f"duplicate scenario id {s.id}"
        seen.add(s.id)
    return out
