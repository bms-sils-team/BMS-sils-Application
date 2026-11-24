"""The picture keeps a body diode limit that was exceeded (bms_core/report/circuit.py; asked for by the lead on
2026-11-24 after the replay of a pulsed load: the warning showed only while a current passed the diode, so in the
rest half of every period the pack looked fine again although the limit had been exceeded long before).

Expectations, each worked out by hand from the rows handed in:

* from the tick in which the declared limit is exceeded by the rule of CHK-BODY-DIODE (the power above max_power_w on
  consecutive ticks that span more than for_s) the state says so to the end of the run, also while no current flows:
  the FET whose diode exceeded it, the tick and its time, the limit and the largest power a diode has carried so far;
* the picture of such a state: the lamp BODY DIODE is lit in the colour of a hazard and says FAIL with that time and
  the largest power against the limit; the FET keeps its frame; while a current passes the diode its tag is the one
  it was (the current and the time), and while none passes a tag says that the limit was exceeded and when;
* before the limit is exceeded, within the limit and without a declaration nothing of this shows;
* the picture and the check cannot disagree: on made logs and on random ones, with a time of 0 and with a time, a run
  is FAIL by the check exactly when its last tick has the limit as exceeded, and with the time 0 the tick is the one
  the check names;
* a saved run folder gives the same state from its job file.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from bms_core.oracle.body_diode import body_diode_check, body_diode_limit
from bms_core.oracle.checks import FAIL, PASS, SignalLog
from bms_core.report.circuit import HAZARD, WARN, circuit_svg, live_view, load_run_view, state_at
from test_circuit_diode import DARK, DIODE, SVG, TS, _rows, _run_folder, _texts, _view


def _pulsed(n: int = 200, **kw):
    """The charge FET is off from tick 10. A pulsed load: 6 A in the ticks 11 to 30 and 51 to 70, 9 A in the ticks 91
    to 110, and no current in between and after (the rest halves). With 1.0 V that is 6 W and 9 W through the body
    diode of the charge FET."""
    current = np.zeros(n)
    current[11:31] = current[51:71] = -6.0
    current[91:111] = -9.0
    return _view(n, charge=[1.0] * 10 + [0.0] * (n - 10), current=current, **kw)


def _marks(svg: str) -> dict:
    """The marks of the diode in a picture: the lamp (fill, hazard, fail), every frame (FET, stroke), and the fills of
    the tag of a current and of the tag of an exceeded limit."""
    out = {"frames": [], "tag": None, "exceeded": None}
    root = ET.fromstring(svg)
    for el in root.iter(f"{SVG}circle"):
        if el.get("data-lamp") == "BODY DIODE":
            out["lamp"] = (el.get("fill"), el.get("data-hazard"), el.get("data-fail"))
    for el in root.iter(f"{SVG}rect"):
        if el.get("data-diode") == "frame":
            out["frames"].append((el.get("data-fet"), el.get("stroke")))
        elif el.get("data-diode") in ("tag", "exceeded"):
            out[el.get("data-diode")] = el.get("fill")
    return out


def _judged(charge, discharge, current, limit: dict):
    n = len(current)
    log = SignalLog(t=np.arange(n) * TS, ts_s=TS, signals={"pack_current_a": np.asarray(current, float)}, tripped={},
                    charge_enable=np.asarray(charge, float), discharge_enable=np.asarray(discharge, float), status=np.zeros(n),
                    fault_mask=np.zeros(n))
    return body_diode_check(log, {"t": np.arange(n) * TS, "i_pack_a": np.asarray(current, float)}, body_diode_limit(limit), "REQ-A")


# ----------------------------------------------------------------------------- the state
def test_the_limit_stays_exceeded_to_the_end_of_the_run_also_while_no_current_flows():
    view = _pulsed(pack={"body_diode": DIODE})
    assert view["body_diode"] == {"forward_voltage_v": 1.0, "max_power_w": 2.5, "for_s": 0.0}
    assert [state_at(view, k)["diode_exceeded"] for k in (0, 5, 10)] == [None, None, None]     # tick 10 gave the enable; no current yet
    first = {"fet": "charge", "tick": 11, "t_s": pytest.approx(1.1), "limit_w": 2.5, "worst_w": pytest.approx(6.0)}
    for k in (11, 20, 30, 31, 40, 50, 51, 70, 71, 90):          # pulses and rest halves alike
        assert state_at(view, k)["diode_exceeded"] == first, k
    assert state_at(view, 40)["diode"] is None and state_at(view, 60)["diode"]["current_a"] == 6.0
    # the largest power a diode has carried so far: 9 W from the third pulse on, and to the last tick
    for k in (91, 110, 111, 150, 199):
        assert state_at(view, k)["diode_exceeded"] == {**first, "worst_w": pytest.approx(9.0)}, k


def test_before_the_limit_within_it_and_without_a_declaration_nothing_shows():
    for pack in ({}, {"body_diode": {**DIODE, "max_power_w": 20.0}}, {"body_diode": {"forward_voltage_v": "1"}},
                 {"body_diode": {**DIODE, "for_s": -1.0}}):
        view = _pulsed(pack=pack)
        assert all(state_at(view, k)["diode_exceeded"] is None for k in range(0, 200, 7)), pack
        rest, pulse = _marks(circuit_svg(state_at(view, 40))), _marks(circuit_svg(state_at(view, 60)))
        assert rest == {"frames": [], "tag": None, "exceeded": None, "lamp": (DARK, None, None)}, pack
        assert pulse["frames"] == [("CHG FET", WARN)] and pulse["tag"] == WARN and pulse["exceeded"] is None, pack
        assert pulse["lamp"] == (WARN, "0", None) and not any(t.startswith("FAIL") for t in _texts(circuit_svg(state_at(view, 60))))
    # exactly the limit is not above it
    at_the_limit = _view(200, charge=[1.0] * 10 + [0.0] * 190, current=np.full(200, -2.5), pack={"body_diode": DIODE})
    assert state_at(at_the_limit, 199)["diode_exceeded"] is None


# ----------------------------------------------------------------------------- the picture
def test_the_lamp_says_fail_and_the_fet_keeps_its_frame():
    view = _pulsed(pack={"body_diode": DIODE})
    before = circuit_svg(state_at(view, 10))
    assert _marks(before) == {"frames": [], "tag": None, "exceeded": None, "lamp": (DARK, None, None)}

    rest = circuit_svg(state_at(view, 40))                      # a rest half: no current anywhere
    assert _marks(rest) == {"frames": [("CHG FET", HAZARD)], "tag": None, "exceeded": HAZARD, "lamp": (HAZARD, "1", "1")}
    texts = _texts(rest)
    assert "BODY DIODE" in texts and "FAIL at 1.1 s" in texts and "6.0 W > limit 2.5 W" in texts
    assert "! limit exceeded at 1.1 s" in texts and not any(t.startswith("! body diode") for t in texts)

    pulse = circuit_svg(state_at(view, 60))                     # a pulse: the tag is that of the current, as it was
    assert _marks(pulse) == {"frames": [("CHG FET", HAZARD)], "tag": HAZARD, "exceeded": None, "lamp": (HAZARD, "1", "1")}
    texts = _texts(pulse)
    assert "! body diode 6.00 A · 1.0 s" in texts and "FAIL at 1.1 s" in texts and "6.0 W > limit 2.5 W" in texts
    assert "! limit exceeded at 1.1 s" not in texts and "6.00 A for 1.0 s" not in texts      # the lamp says FAIL, not the current

    last = circuit_svg(state_at(view, 199))                     # long after the last pulse
    assert _marks(last)["lamp"] == (HAZARD, "1", "1") and "9.0 W > limit 2.5 W" in _texts(last) and "FAIL at 1.1 s" in _texts(last)


def test_a_pulse_within_the_limit_after_the_limit_was_exceeded_keeps_the_hazard_colour():
    n = 120
    current = np.zeros(n)
    current[11:31] = -6.0                                       # above 2.5 W
    current[51:71] = -2.0                                       # within it
    view = _view(n, charge=[1.0] * 10 + [0.0] * (n - 10), current=current, pack={"body_diode": DIODE})
    state = state_at(view, 60)
    assert state["diode"]["hazard"] is False and state["diode_exceeded"]["worst_w"] == pytest.approx(6.0)
    marks = _marks(circuit_svg(state))
    assert marks["frames"] == [("CHG FET", HAZARD)] and marks["tag"] == HAZARD and marks["lamp"] == (HAZARD, "1", "1")


def test_the_other_fet_is_not_marked_by_the_limit_the_first_one_exceeded():
    n = 200
    charge, discharge, current = np.ones(n), np.ones(n), np.zeros(n)
    charge[10:60] = 0.0
    current[11:41] = -6.0                                       # the diode of the charge FET, above the limit
    discharge[100:160] = 0.0
    current[101:151] = 2.0                                      # later a charge through the diode of the discharge FET, within it
    view = live_view(_rows(n, charge=charge, discharge=discharge, current=current), {"ns": 3, "np": 4, "body_diode": DIODE})
    state = state_at(view, 120)
    assert state["diode"]["fet"] == "discharge" and state["diode_exceeded"]["fet"] == "charge"
    marks = _marks(circuit_svg(state))
    assert sorted(marks["frames"]) == [("CHG FET", HAZARD), ("DSG FET", WARN)]
    assert marks["tag"] == WARN and marks["exceeded"] == HAZARD and marks["lamp"] == (HAZARD, "1", "1")
    texts = _texts(circuit_svg(state))
    assert "! body diode 2.00 A · 2.0 s" in texts and "! limit exceeded at 1.1 s" in texts


# ----------------------------------------------------------------------------- the picture and the check
def test_the_time_the_declaration_allows_is_the_time_of_the_check():
    n = 200
    limit = {**DIODE, "for_s": 1.0}
    charge = np.array([1.0] * 10 + [0.0] * (n - 10))
    short = np.zeros(n)
    short[11:21] = short[51:61] = -6.0                          # twice above the limit for 10 ticks: 1.0 s, not longer
    view = live_view(_rows(n, charge=charge, current=short), {"ns": 3, "np": 4, "body_diode": limit})
    assert view["body_diode"]["for_s"] == 1.0 and state_at(view, n - 1)["diode_exceeded"] is None
    assert _judged(charge, np.ones(n), short, limit).verdict == PASS
    longer = short.copy()
    longer[91:102] = -6.0                                       # 11 ticks: 1.1 s
    view = live_view(_rows(n, charge=charge, current=longer), {"ns": 3, "np": 4, "body_diode": limit})
    assert state_at(view, 100)["diode_exceeded"] is None        # its tenth tick: 1.0 s, not longer yet
    found = state_at(view, 101)["diode_exceeded"]
    assert (found["fet"], found["tick"], found["t_s"]) == ("charge", 101, pytest.approx(10.1))
    assert state_at(view, n - 1)["diode_exceeded"] == found
    judged = _judged(charge, np.ones(n), longer, limit)
    assert judged.verdict == FAIL and judged.measured["by_fet"]["charge"]["first_over_tick"] == 91     # where that stretch began


def test_a_run_is_fail_by_the_check_exactly_when_its_last_tick_has_the_limit_as_exceeded():
    rng = np.random.default_rng(20261124)
    seen = {True: 0, False: 0}
    for case in range(60):
        n = 240
        charge, discharge, current = np.ones(n), np.ones(n), np.zeros(n)
        for _ in range(4):                                      # stretches with one FET off and a current of some size and sign
            a, length = int(rng.integers(1, n - 30)), int(rng.integers(3, 30))
            (charge if rng.random() < 0.5 else discharge)[a:a + length] = 0.0
            b, span = int(rng.integers(1, n - 30)), int(rng.integers(3, 30))
            current[b:b + span] = float(rng.choice([-6.0, -2.6, -2.5, -1.0, 0.004, 3.0, 8.0]))
        limit = {**DIODE, "for_s": float(rng.choice([0.0, 0.3, 1.0]))}
        view = live_view(_rows(n, charge=charge, discharge=discharge, current=current), {"ns": 3, "np": 4, "body_diode": limit})
        found, judged = state_at(view, n - 1)["diode_exceeded"], _judged(charge, discharge, current, limit)
        assert (found is not None) == (judged.verdict == FAIL), (case, limit, found, judged.reason)
        seen[found is not None] += 1
        if found is None:
            continue
        over = {fet: e for fet, e in judged.measured["by_fet"].items() if "first_over_tick" in e}
        need = int(np.floor((limit["for_s"] + 1e-9) / TS)) + 1  # the ticks whose span is longer than the time
        assert found["tick"] == min(e["first_over_tick"] for e in over.values()) + need - 1, (case, found, over)
        assert found["worst_w"] == pytest.approx(max(e["peak_power_w"] for e in judged.measured["by_fet"].values() if "peak_power_w" in e))
        if limit["for_s"] == 0.0:                               # with no time the tick is the one the check names
            assert found["t_s"] == pytest.approx(min(e["first_over_time_s"] for e in over.values()))
            assert found["fet"] == min(over, key=lambda fet: over[fet]["first_over_tick"])
        # once exceeded it stays: every tick from there on says the same first tick
        assert all(state_at(view, k)["diode_exceeded"]["tick"] == found["tick"] for k in range(found["tick"], n, 13))
        assert state_at(view, found["tick"] - 1)["diode_exceeded"] is None
    assert seen[True] >= 10 and seen[False] >= 10               # both kinds of runs were made


# ----------------------------------------------------------------------------- a saved run
def test_a_saved_run_folder_gives_the_same_state(tmp_path):
    declared = load_run_view(_run_folder(tmp_path / "declared", {"body_diode": {**DIODE, "for_s": 0.0}}))
    found = state_at(declared, 59)["diode_exceeded"]
    assert found == {"fet": "charge", "tick": 11, "t_s": pytest.approx(1.1), "limit_w": 2.5, "worst_w": pytest.approx(5.0)}
    texts = _texts(circuit_svg(state_at(declared, 59)))
    assert "FAIL at 1.1 s" in texts and "5.0 W > limit 2.5 W" in texts
    plain = load_run_view(_run_folder(tmp_path / "plain", {}))
    assert state_at(plain, 59)["diode_exceeded"] is None and not any(t.startswith("FAIL") for t in _texts(circuit_svg(state_at(plain, 59))))
