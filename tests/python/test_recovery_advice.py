"""Recovery advice and body diode use on made logs (bms_core/oracle/recovery_advice.py, body_diode.body_diode_use).

What these tests hold:

* a channel that tripped and did not recover: how far the signal stayed short of the recovery level, and the current
  that passed the body diode of the FET the protection holds off, with the same reading as CHK-BODY-DIODE;
* a channel that recovered: the tick, which is the one of the platform's reference model;
* the table of other recovery levels: for every row the tick is the one at which the reference model recovers when
  its requirement carries that level, on the same inputs; the highest level the run would have recovered at recovers,
  and a level one resolution step further does not;
* the other side: what the signal returned to by itself after the trip cut a load, and a level on the wrong side of it
  makes the channel trip again and again;
* an invalid input ends what is read; a run in which nothing tripped, a requirement without a recovery and a channel
  that is no voltage channel give nothing;
* the body diode use of a run with and without a declared diode, equal to what CHK-BODY-DIODE measures.

The logs are made here and their DUT outputs come from the reference model (a DUT that does what the requirement
says), so no test needs a DUT or an engine.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from bms_core.oracle.body_diode import body_diode_check, body_diode_limit, body_diode_use
from bms_core.oracle.checks import CHANNELS, SignalLog
from bms_core.oracle.recovery_advice import LEVEL_RESOLUTION, LEVEL_STEP, advice_of_run, recovery_advice
from bms_core.oracle.reference_model import reference_trace, rules_from_requirements
from bms_core.recovery import level_rows
from bms_core.requirements import load_requirement_set, oracle_view

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
TS = 0.1
DIODE = {"forward_voltage_v": 1.0, "max_power_w": 2.5}


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _req(rs, rid: str, *, n: int = 3, m: int = 4, level=None) -> dict:
    """A requirement of the shipped set as the oracle sees it, with a qualification of ``n`` ticks, a recovery time of
    ``m`` ticks and, when given, another recovery level: short times for made logs."""
    r = copy.deepcopy(oracle_view(rs.by_id(rid)))
    r["qualification"] = {"time_s": n * TS, "ticks": n, "basis": "assumed"}
    r["recovery"].update(time_s=m * TS, ticks=m)
    if level is not None:
        r["recovery"]["condition"]["threshold"]["value"] = float(level)
    return r


def _inputs(n: int, *, vmin=None, vmax=None, current=None) -> SignalLog:
    """A log of ``n`` ticks with the given inputs (a pack at rest where none is given) and no output yet."""
    signals = {"max_group_voltage_v": np.full(n, 3.70) if vmax is None else np.asarray(vmax, float),
               "min_group_voltage_v": np.full(n, 3.60) if vmin is None else np.asarray(vmin, float),
               "pack_current_a": np.zeros(n) if current is None else np.asarray(current, float),
               "temperature_c": np.full(n, 25.0)}
    return SignalLog(t=np.arange(n) * TS, ts_s=TS, signals=signals, tripped={ch: np.zeros(n, dtype=int) for ch in CHANNELS},
                     charge_enable=np.ones(n, dtype=int), discharge_enable=np.ones(n, dtype=int), status=np.zeros(n, dtype=int),
                     fault_mask=np.zeros(n, dtype=np.int64))


def _dut(inputs: SignalLog, reqs: list) -> SignalLog:
    """The log of a DUT that does what ``reqs`` say on these inputs: the outputs of the reference model."""
    ref = reference_trace(rules_from_requirements(reqs), inputs)
    return replace(inputs, tripped=ref["tripped"], charge_enable=ref["charge_enable"], discharge_enable=ref["discharge_enable"],
                   status=ref["status"], fault_mask=ref["fault_mask"])


def _plant(n: int, current) -> dict:
    """A plant log on the 0.05 s grid whose current is ``current`` (one value per tick) held over each tick."""
    t = np.arange(2 * n - 1) * (TS / 2)
    return {"t": t, "i_pack_a": np.repeat(np.asarray(current, dtype=float), 2)[: len(t)]}


def _first_recovery(ref_tripped, k_trip: int):
    back = np.flatnonzero(np.asarray(ref_tripped)[k_trip:] == 0)
    return k_trip + int(back[0]) if len(back) else None


def _cuv_then_charge(n: int = 80, end_v: float = 2.66):
    """Inputs of a CUV trip under load (ticks 5 to 7 at 2.45 V, the trip on tick 7 with three ticks), the load cut one
    tick later, and a charge of 4 A from tick 20 that raises the lowest cell to ``end_v``."""
    vmin = np.full(n, 2.60)
    vmin[5:8] = 2.45
    vmin[8:20] = 2.58
    vmin[20:] = np.linspace(2.59, end_v, n - 20)
    current = np.zeros(n)
    current[0:8] = -10.0                     # the load, cut from the tick after the trip
    current[20:] = 4.0
    return vmin, current


# ----------------------------------------------------------------------------- a trip that does not recover
def test_a_trip_that_does_not_recover_says_how_far_the_signal_stayed_short(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _cuv_then_charge()
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    e = recovery_advice(req, log, _plant(len(vmin), current), body_diode_limit(DIODE))
    assert e["req_id"] == "REQ-CUV-TRIP-01" and e["channel"] == "CUV" and e["signal"] == "min_group_voltage_v" and e["unit"] == "V"
    assert e["trip"] == {"level": 2.5, "operator": "<=", "tick": 7, "time_s": 0.7} and e["trips_in_run"] == 1
    assert e["recovery"] == {"level": 2.7, "operator": ">=", "time_s": 0.4, "ticks": 4, "recovered": False, "tick": None,
                             "at_s": None, "after_trip_s": None}
    assert e["read"] == {"first_tick": 8, "last_tick": 79, "last_time_s": 7.9, "ends_with": "the end of the run"}
    assert e["closest"]["name"] == "highest lowest-cell voltage" and e["closest"]["tick"] == 79
    assert e["closest"]["value"] == pytest.approx(2.66, abs=1e-6) and e["closest"]["short_by"] == pytest.approx(0.04, abs=1e-6)
    assert e["closest"]["level_held_for_s"] == 0.0
    # the discharge FET is held off; the charge of ticks 20 to 79 passed its body diode
    assert e["held_off"] == {"enable": "discharge_enable", "fet": "discharge"}
    d = e["diode"]
    assert d["direction"] == "charge" and d["current_from"] == "the plant log"
    assert d["conducting_s"] == 6.0 and d["first_time_s"] == 2.0 and d["last_time_s"] == 7.9
    assert d["mean_current_a"] == 4.0 and d["peak_current_a"] == 4.0
    assert d["declared"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert d["peak_power_w"] == 4.0 and d["heat_j"] == pytest.approx(1.0 * 4.0 * 6.0) and d["over_limit_s"] == 6.0
    # the present level is the first row of the table and was not reached
    assert e["levels"][0] == {"level": 2.7, "reached": False, "recovery_tick": None, "recovery_time_s": None, "after_trip_s": None,
                              "diode": {"conducting_s": 6.0, "heat_j": pytest.approx(24.0)}, "present": True}


def test_the_diode_of_an_entry_is_what_the_body_diode_check_measures(rs):
    """The same log read by CHK-BODY-DIODE: the time, the currents, the power and the time above the limit agree."""
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _cuv_then_charge()
    current[30:40] = 6.5                                      # a higher stretch: mean and peak differ
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    plant, limit = _plant(len(vmin), current), body_diode_limit(DIODE)
    d = recovery_advice(req, log, plant, limit)["diode"]
    seen = body_diode_check(log, plant, limit, "REQ-CUV-TRIP-01").measured["by_fet"]["discharge"]
    for key in ("conducting_s", "peak_current_a", "mean_current_a", "peak_power_w", "over_limit_s"):
        assert d[key] == seen[key], key
    assert d["heat_j"] == pytest.approx(1.0 * (4.0 * 50 + 6.5 * 10) * TS)


def test_without_a_declared_diode_there_is_time_and_current_and_no_power(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _cuv_then_charge()
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    e = recovery_advice(req, log, _plant(len(vmin), current), None)
    assert e["diode"]["declared"] is None and e["diode"]["conducting_s"] == 6.0 and e["diode"]["mean_current_a"] == 4.0
    assert not {"heat_j", "peak_power_w", "mean_power_w", "over_limit_s"} & set(e["diode"])
    assert all("heat_j" not in r["diode"] for r in e["levels"])
    # without a plant log the current the DUT got is read, and the entry says so
    e = recovery_advice(req, log, None, None)
    assert e["diode"]["current_from"].startswith("the pack current the DUT got") and e["diode"]["conducting_s"] == 6.0


# ----------------------------------------------------------------------------- a trip that recovers
def test_a_trip_that_recovers_gives_the_tick_of_the_reference_model(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _cuv_then_charge(end_v=2.80)
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    e = recovery_advice(req, log, _plant(len(vmin), current), body_diode_limit(DIODE))
    k_rec = _first_recovery(log.tripped["CUV"], 7)
    assert k_rec is not None and e["recovery"]["recovered"] and e["recovery"]["tick"] == k_rec
    assert e["recovery"]["at_s"] == pytest.approx(k_rec * TS) and e["recovery"]["after_trip_s"] == pytest.approx((k_rec - 7) * TS)
    assert e["read"]["last_tick"] == k_rec and e["read"]["ends_with"] == "the recovery"
    assert e["levels"][0]["present"] and e["levels"][0]["reached"] and e["levels"][0]["recovery_tick"] == k_rec
    # the charge passed the diode up to the tick of the recovery: the enable is back on that tick, the current of the
    # tick still flowed with the FET off
    assert e["diode"]["last_time_s"] == pytest.approx(k_rec * TS)
    assert e["diode"]["conducting_s"] == pytest.approx((k_rec - 19) * TS)


# ----------------------------------------------------------------------------- the table of other levels
def _rising_with_ripple(n: int, seed: int) -> tuple:
    rng = np.random.default_rng(seed)
    vmin = np.full(n, 2.60)
    vmin[5:8] = 2.45
    ramp = np.linspace(2.52, 2.93, n - 8)
    vmin[8:] = ramp + rng.uniform(-0.035, 0.035, n - 8)       # crossings that break a run of qualifying ticks
    current = np.zeros(n)
    current[0:8] = -10.0
    current[12:] = 3.0
    return vmin, current


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_every_row_of_the_table_is_the_tick_at_which_the_reference_model_recovers(rs, seed):
    """The pass criterion of the table: a level of the table, put into the requirement, makes the platform's reference
    model recover at the predicted tick on the same inputs (and not at all when the row says it was not reached)."""
    n = 220
    vmin, current = _rising_with_ripple(n, seed)
    req = _req(rs, "REQ-CUV-TRIP-01", level=3.2)
    inputs = _inputs(n, vmin=vmin, current=current)
    e = recovery_advice(req, _dut(inputs, [req]), _plant(n, current), body_diode_limit(DIODE))
    rows = e["levels"]
    assert rows[0]["present"] and rows[0]["level"] == 3.2 and not rows[0]["reached"]
    assert len(rows) >= 6 and [r["level"] for r in rows[1:]] == sorted((r["level"] for r in rows[1:]), reverse=True)
    step = LEVEL_STEP["V"]
    for r in rows:
        with_level = _req(rs, "REQ-CUV-TRIP-01", level=r["level"])
        ref = reference_trace(rules_from_requirements([with_level]), inputs)
        assert int(np.flatnonzero(ref["tripped"]["CUV"] == 1)[0]) == e["trip"]["tick"] == 7      # the trip does not depend on the level
        assert _first_recovery(ref["tripped"]["CUV"], 7) == r["recovery_tick"], r
        assert r["reached"] == (r["recovery_tick"] is not None)
        if not (r.get("present") or r.get("highest")):
            assert abs(r["level"] / step - round(r["level"] / step)) < 1e-6 and 2.5 < r["level"] < 3.2
    ticks = [r["recovery_tick"] for r in rows[1:]]
    assert ticks == sorted(ticks, reverse=True)                # a level nearer to the trip level is reached no later
    # the highest level that recovers, as a number a person types: it recovers, one step of its resolution further does not
    top = e["highest_level_shown"]
    assert top is not None and [r["level"] for r in rows if r.get("highest")] == [top] and rows[1]["highest"]
    assert e["highest_level_recovering"] - LEVEL_RESOLUTION["V"] < top <= e["highest_level_recovering"] + 1e-9
    for level, recovers in ((top, True), (round(top + LEVEL_RESOLUTION["V"], 6), False)):
        ref = reference_trace(rules_from_requirements([_req(rs, "REQ-CUV-TRIP-01", level=level)]), inputs)
        assert (_first_recovery(ref["tripped"]["CUV"], 7) is not None) == recovers, level
    # the diode time of a row ends with its recovery tick; that of a row that was not reached is all of it
    for r in rows:
        until = r["recovery_tick"] if r["reached"] else n - 1
        assert r["diode"]["conducting_s"] == pytest.approx((until - 11) * TS)
        assert r["diode"]["heat_j"] == pytest.approx(3.0 * (until - 11) * TS)


def test_the_same_for_cov_with_a_discharge_after_the_trip(rs):
    """COV: the charge FET is held off, a discharge passes its body diode, the recovery side is below the level."""
    n = 200
    rng = np.random.default_rng(7)
    vmax = np.full(n, 4.15)
    vmax[5:8] = 4.23                                          # at or above 4.2 on three ticks: the trip on tick 7
    vmax[8:] = np.linspace(4.19, 4.02, n - 8) + rng.uniform(-0.02, 0.02, n - 8)
    current = np.zeros(n)
    current[0:8] = 8.0                                        # the charge, cut from the tick after the trip
    current[15:] = -5.0
    req = _req(rs, "REQ-COV-TRIP-01", level=3.9)
    inputs = _inputs(n, vmax=vmax, current=current)
    log = _dut(inputs, [req])
    e = recovery_advice(req, log, _plant(n, current), body_diode_limit(DIODE))
    assert e["channel"] == "COV" and e["trip"]["tick"] == 7 and not e["recovery"]["recovered"]
    assert e["closest"]["name"] == "lowest highest-cell voltage"
    assert e["closest"]["value"] == pytest.approx(float(np.min(vmax[8:])), abs=1e-6)
    assert e["closest"]["short_by"] == pytest.approx(float(np.min(vmax[8:])) - 3.9, abs=1e-6)
    assert e["held_off"] == {"enable": "charge_enable", "fet": "charge"} and e["diode"]["direction"] == "discharge"
    assert e["diode"]["conducting_s"] == pytest.approx((n - 15) * TS) and e["diode"]["mean_current_a"] == 5.0
    seen = body_diode_check(log, _plant(n, current), body_diode_limit(DIODE), "REQ-COV-TRIP-01").measured["by_fet"]["charge"]
    assert e["diode"]["conducting_s"] == seen["conducting_s"] and e["diode"]["peak_power_w"] == seen["peak_power_w"]
    rows = e["levels"]
    assert rows[0]["level"] == 3.9 and not rows[0]["reached"]
    assert [r["level"] for r in rows[1:]] == sorted(r["level"] for r in rows[1:])          # from the present level towards the trip level
    assert all(3.9 < r["level"] < 4.2 for r in rows[1:]) and len(rows) >= 4
    for r in rows:
        ref = reference_trace(rules_from_requirements([_req(rs, "REQ-COV-TRIP-01", level=r["level"])]), inputs)
        assert _first_recovery(ref["tripped"]["COV"], 7) == r["recovery_tick"], r
    top = e["highest_level_shown"]
    assert top is not None and e["highest_level_recovering"] - 1e-9 <= top < e["highest_level_recovering"] + LEVEL_RESOLUTION["V"]
    # the marked row is the level furthest from the trip level that recovers: for COV the lowest one, and the table says so
    assert [r["level"] for r in rows if r.get("highest")] == [top] and rows[1]["highest"]
    assert level_rows(e)[1]["recovery level"] == f"{top:.3f} V (lowest)" and level_rows(e)[0]["recovery level"] == "3.900 V (now)"
    for level, recovers in ((top, True), (round(top - LEVEL_RESOLUTION["V"], 6), False)):
        ref = reference_trace(rules_from_requirements([_req(rs, "REQ-COV-TRIP-01", level=level)]), inputs)
        assert (_first_recovery(ref["tripped"]["COV"], 7) is not None) == recovers, level


def test_a_level_of_the_step_that_is_the_furthest_one_carries_the_mark(rs):
    """The cell returns to 2.65 V and stays there: 2.65 V is a level of the step and the highest level that recovers,
    in one row."""
    req = _req(rs, "REQ-CUV-TRIP-01")
    n = 60
    vmin = np.full(n, 2.60)
    vmin[5:8] = 2.45
    vmin[8:] = 2.65
    e = recovery_advice(req, _dut(_inputs(n, vmin=vmin), [req]), None, None)
    assert not e["recovery"]["recovered"] and e["highest_level_shown"] == 2.65
    assert [(r["level"], r.get("highest", False)) for r in e["levels"]] == [(2.7, False), (2.65, True), (2.6, False), (2.55, False)]
    assert [row["recovery level"] for row in level_rows(e)] == ["2.700 V (now)", "2.650 V (highest)", "2.600 V", "2.550 V"]


def test_a_run_that_reaches_no_level_has_only_the_present_row(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    n = 40
    vmin = np.full(n, 2.60)
    vmin[5:] = 2.45                                           # it stays below the trip level to the end
    log = _dut(_inputs(n, vmin=vmin), [req])
    e = recovery_advice(req, log, None, None)
    assert [r.get("present") for r in e["levels"]] == [True] and not e["levels"][0]["reached"]
    assert e["highest_level_recovering"] is None and e["highest_level_shown"] is None
    assert e["closest"]["short_by"] == pytest.approx(0.25, abs=1e-6)


# ----------------------------------------------------------------------------- the other side
def _load_cut(n: int = 120, back_to: float = 2.62) -> tuple:
    """Inputs of a load of 20 A that CUV cuts on tick 7, after which the lowest cell returns to ``back_to`` by itself."""
    vmin = np.full(n, 2.45)
    vmin[:5] = 2.60
    current = np.zeros(n)
    current[0:8] = -20.0
    vmin[8:] = back_to
    vmin[8], vmin[9], vmin[10] = back_to - 0.04, back_to - 0.02, back_to - 0.01      # the return takes four ticks
    return vmin, current


def test_what_the_signal_returned_to_by_itself_after_the_trip_cut_a_load(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _load_cut()
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    e = recovery_advice(req, log, _plant(len(vmin), current), None)
    assert not e["recovery"]["recovered"]
    assert e["return"] == {"cut_current_a": -20.0, "value": pytest.approx(2.62, abs=1e-6), "after_s": pytest.approx(0.4),
                           "stretch_s": pytest.approx((len(vmin) - 8) * TS), "still_moving": False, "past_the_level": False}
    assert e["diode"]["conducting_s"] == 0.0 and "mean_current_a" not in e["diode"]
    # a signal that is still on its way back when the run ends says so
    vmin[8:] = np.linspace(2.50, 2.62, len(vmin) - 8)
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    assert recovery_advice(req, log, _plant(len(vmin), current), None)["return"]["still_moving"] is True


def test_a_recovery_level_below_the_return_makes_the_channel_trip_again_and_again(rs):
    """The other side of the choice: with the level at 2.6 V the cell is back above it by itself, the channel recovers,
    the load comes back and it trips again. The entry counts the trips and says the return is past the level."""
    req = _req(rs, "REQ-CUV-TRIP-01", level=2.6)
    n = 60
    vmin = np.full(n, 2.62)
    current = np.zeros(n)
    for start in (5, 25, 45):                                 # the load pulls the cell down three times
        vmin[start:start + 3] = 2.45
        current[start - 5:start + 3] = -20.0
    log = _dut(_inputs(n, vmin=vmin, current=current), [req])
    e = recovery_advice(req, log, _plant(n, current), None)
    assert e["trips_in_run"] == 3 and e["trip"]["tick"] == 7
    assert e["recovery"]["recovered"] and e["recovery"]["tick"] == 11          # four ticks at or above 2.6 V from tick 8
    assert e["return"]["past_the_level"] is True and e["return"]["cut_current_a"] == -20.0
    assert e["return"]["value"] == pytest.approx(2.62, abs=1e-6)


def test_a_trip_that_cut_no_current_has_no_return(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    n = 40
    vmin = np.full(n, 2.60)
    vmin[5:8] = 2.45
    log = _dut(_inputs(n, vmin=vmin), [req])
    assert recovery_advice(req, log, None, None)["return"] is None


# ----------------------------------------------------------------------------- what is read, and what gives nothing
def test_an_invalid_input_ends_what_is_read(rs):
    req = _req(rs, "REQ-CUV-TRIP-01")
    vmin, current = _cuv_then_charge(end_v=2.90)
    vmin[40] = np.nan                                         # REQ-FS-INPUT-01: every channel tripped from here
    log = _dut(_inputs(len(vmin), vmin=vmin, current=current), [req])
    assert log.status[40] == -1
    e = recovery_advice(req, log, _plant(len(vmin), current), None)
    assert e["read"] == {"first_tick": 8, "last_tick": 39, "last_time_s": 3.9, "ends_with": "an invalid input"}
    assert e["closest"]["tick"] == 39 and not e["recovery"]["recovered"]
    assert e["diode"]["conducting_s"] == pytest.approx(2.0)   # ticks 20 to 39


def test_what_gives_no_entry(rs):
    cuv = _req(rs, "REQ-CUV-TRIP-01")
    n = 30
    quiet = _dut(_inputs(n), [cuv])
    assert recovery_advice(cuv, quiet) is None                               # nothing tripped
    vmin = np.full(n, 2.60)
    vmin[-3:] = 2.45
    assert recovery_advice(cuv, _dut(_inputs(n, vmin=vmin), [cuv])) is None  # the log ends with the trip tick
    vmin = np.full(n, 2.60)
    vmin[5:8] = 2.45
    tripped = _dut(_inputs(n, vmin=vmin), [cuv])
    assert recovery_advice(cuv, tripped) is not None
    latched = copy.deepcopy(cuv)
    latched["recovery"] = None
    assert recovery_advice(latched, tripped) is None                         # a requirement without a recovery
    ocd = _req(rs, "REQ-OCD-TRIP-01")
    assert recovery_advice(ocd, tripped) is None                             # no voltage channel
    assert recovery_advice(oracle_view(rs.by_id("REQ-FET-LOGIC-01")), tripped) is None
    no_signal = replace(tripped, signals={k: v for k, v in tripped.signals.items() if k != "min_group_voltage_v"})
    assert recovery_advice(cuv, no_signal) is None
    assert recovery_advice(cuv, replace(tripped, tripped={})) is None
    # of several requirements only those with something to say are given, in their order
    cov = _req(rs, "REQ-COV-TRIP-01")
    assert [e["req_id"] for e in advice_of_run([cov, ocd, cuv], tripped)] == ["REQ-CUV-TRIP-01"]


# ----------------------------------------------------------------------------- body diode use of a run
def _two_stretches(n: int = 600) -> tuple:
    """A run in the pattern of the refused-charge runs: the charge FET off and the discharge FET on from tick 50, and a
    discharge of up to 10 A in two stretches of 24.8 s."""
    charge = np.ones(n)
    charge[50:] = 0
    current = np.zeros(n)
    current[60:308] = -10.0
    current[340:588] = -6.0
    current[400] = -10.0
    log = replace(_inputs(n, current=current), charge_enable=charge.astype(int))
    return log, current


def test_the_body_diode_use_of_a_run_that_declares_no_diode():
    log, current = _two_stretches()
    use = body_diode_use(log, _plant(len(current), current))
    assert use["declared"] is None and use["current_from"] == "the plant log" and list(use["by_fet"]) == ["charge"]
    e = use["by_fet"]["charge"]
    assert e == {"conducting_s": 49.6, "stretches": 2, "longest_stretch_s": 24.8, "longest_stretch_from_s": 6.0,
                 "first_time_s": 6.0, "peak_current_a": 10.0, "peak_tick": 60,
                 "mean_current_a": pytest.approx((248 * 10.0 + 247 * 6.0 + 10.0) / 496, abs=1e-6)}
    # nothing passed a diode: no entry at all
    assert body_diode_use(_inputs(40, current=np.full(40, -5.0)), None) is None
    assert body_diode_use(replace(_inputs(40), charge_enable=np.zeros(40, dtype=int)), None) is None
    assert body_diode_use(replace(_inputs(1), signals={}), None) is None


def test_with_a_declared_diode_the_use_equals_what_the_check_measures():
    log, current = _two_stretches()
    plant, limit = _plant(len(current), current), body_diode_limit({"forward_voltage_v": 0.8, "max_power_w": 6.0, "for_s": 1.0})
    use = body_diode_use(log, plant, limit)
    seen = body_diode_check(log, plant, limit, "REQ-A").measured
    assert use["current_from"] == seen["current_from"]
    assert use["declared"] == {"forward_voltage_v": 0.8, "max_power_w": 6.0, "for_s": 1.0}
    mine, theirs = use["by_fet"]["charge"], seen["by_fet"]["charge"]
    for key in ("conducting_s", "longest_stretch_s", "peak_current_a", "peak_power_w", "peak_tick", "mean_current_a", "over_limit_s"):
        assert mine[key] == theirs[key], key
    assert mine["heat_j"] == pytest.approx(0.8 * (248 * 10.0 + 247 * 6.0 + 10.0) * TS)
    assert mine["over_limit_s"] == pytest.approx(24.9)        # 8 W above 6 W: the first stretch and the one tick at 10 A
    # both diodes of one run
    n = 100
    charge, discharge, current = np.ones(n), np.ones(n), np.zeros(n)
    charge[10:40] = 0
    current[15:35] = -3.0
    discharge[50:90] = 0
    current[60:80] = 2.0
    both = replace(_inputs(n, current=current), charge_enable=charge.astype(int), discharge_enable=discharge.astype(int))
    use = body_diode_use(both, _plant(n, current), limit)
    seen = body_diode_check(both, _plant(n, current), limit, "REQ-A").measured["by_fet"]
    assert set(use["by_fet"]) == {"charge", "discharge"}
    for fet in ("charge", "discharge"):
        assert use["by_fet"][fet]["conducting_s"] == seen[fet]["conducting_s"] == 2.0
        assert use["by_fet"][fet]["peak_power_w"] == seen[fet]["peak_power_w"]
