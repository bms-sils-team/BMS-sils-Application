"""A charger with a voltage setting in the Python closed-loop engine (job/1 ``stimulus.charger``, addition of 2026-11-24).

Until then the charge current of a closed-loop run was the requested current as it is. With the key the positive part
of the request is the current setting of a charger that also holds a voltage (bms_core/pyengine/charger.py,
docs/charger_model.md). Expectations, fixed before the first run:

* the voltage at the pack terminals is a line in the pack current for the states of an instant, and reading it changes
  no state;
* while the terminal voltage is below the setting the pack current equals the request (constant current);
* in the voltage-limited phase the terminal voltage at the tick stays within 2 mV of the setting, and the current is
  between 0 and the request and falls for a constant request (constant voltage);
* an open charge FET gives 0 A, and the charger does not take that for the end of its charge;
* with a cut-off current the charger stops there and starts again only after the request was 0;
* the same job twice gives the same bytes, and a run in pieces equals the run in one piece;
* a charger that never limits gives the logs of the job without the key, byte for byte;
* result.json says how the charge current was made (``kernel.charger``) and follows its contract.

The pack tests need no compiler. The engine tests build the shipped native example with MSVC x64 and are skipped
without it.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.pyengine.adapter import dut_dll_for_job, run_job_python
from bms_core.pyengine.cells import load_cell
from bms_core.pyengine.charger import Charger, ChargerError
from bms_core.pyengine.loop import run_job_file
from bms_core.pyengine.pack import Pack
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import charge_scenario, charger_settings, load_scenario
from bms_core.tier_b import run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
SPREAD = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "suite1" / "runs" / "RUN-20261110-0002"
RESULT_SCHEMA = json.loads((ROOT / "contracts" / "result_json" / "1" / "result.schema.json").read_text(encoding="utf-8"))
JOB_SCHEMA = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
STAGE = "S5"
NS, NP = 3, 4
REQUEST_A = 8.0
TOL_SETTING_V = 2e-3            # the pass criterion: the terminal voltage at the tick within 2 mV of the setting
BETWEEN_TICKS_V = 0.5e-3        # what the voltage may be above the setting between two ticks (measured: 0.06 mV)

HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def _ocv(soc: float) -> float:
    """The open-circuit voltage of the stage at 25 degC, V."""
    cell = load_cell(STAGE)
    col = int(np.argmin(np.abs(np.asarray(cell.temp_bp_k, float) - 298.15)))
    return float(np.interp(soc, np.asarray(cell.soc_bp, float), np.asarray(cell.ocv_v, float)[:, col]))


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


# ----------------------------------------------------------------------------- the pack: the line of the terminal voltage
def _pack(soc=0.5, uneven: bool = False) -> Pack:
    cell = load_cell(STAGE)
    soc0 = np.full((NS, NP), float(soc))
    dev = {k: np.zeros((NS, NP)) for k in ("capacity_pct", "r0_pct", "ocv_pct", "rc_pct", "tau_pct")}
    if uneven:
        soc0 = soc0 + np.linspace(-0.03, 0.03, NS * NP).reshape(NS, NP)
        dev["r0_pct"] = np.linspace(-8.0, 8.0, NS * NP).reshape(NS, NP)
        dev["capacity_pct"] = np.linspace(3.0, -3.0, NS * NP).reshape(NS, NP)
    return Pack(cell, NS, NP, soc0=soc0, hyst0=np.full((NS, NP), cell.hyst_initial_state), deviation=dev,
                temperature_k=298.15)


def _states(pack: Pack) -> tuple:
    return tuple(a.copy() for a in (pack.q, pack.v1, pack.v2, pack.h))


@pytest.mark.parametrize("uneven", [False, True], ids=["equal cells", "unequal cells"])
def test_the_terminal_voltage_is_a_line_in_the_current_and_reading_it_changes_no_state(uneven):
    pack = _pack(uneven=uneven)
    pack.advance(6.0, 30.0)                               # RC voltages that are not zero
    pack.advance(-3.0, 5.0)
    before = _states(pack)
    volts, ohm = pack.terminal_line()
    assert ohm > 0 and np.isfinite(volts)
    for amps in (-7.5, 0.0, 3.2, 20.0):
        groups, cell_currents, _ = pack.group_out(amps)
        assert float(np.sum(groups)) == pytest.approx(volts + ohm * amps, abs=1e-11)
        assert np.sum(cell_currents, axis=1) == pytest.approx(np.full(NS, amps), abs=1e-9)
    for a, b in zip(before, _states(pack)):               # neither reader moved a state
        assert np.array_equal(a, b)


def test_the_charger_gives_the_request_below_its_voltage_and_holds_the_voltage_at_it():
    pack = _pack(uneven=True)
    volts, ohm = pack.terminal_line()
    request = 8.0
    at_request_v = volts + ohm * request
    # the setting is above what the request needs: constant current
    high = Charger({"group_voltage_v": (at_request_v + 0.030) / NS}, NS, 0.1)
    assert high.current(request, pack, True, 0) == request
    # the setting lies between the voltage at rest and the one the request needs: the charger holds it
    setting = volts + 0.4 * ohm * request
    held = Charger({"group_voltage_v": setting / NS}, NS, 0.1)
    given = held.current(request, pack, True, 0)
    assert 0.0 < given < request and given == pytest.approx(0.4 * request, rel=1e-9)
    assert float(np.sum(pack.group_out(given)[0])) == pytest.approx(setting, abs=1e-10)
    # the pack is above the setting already: nothing, and never a discharge
    low = Charger({"group_voltage_v": (volts - 0.050) / NS}, NS, 0.1)
    assert low.current(request, pack, True, 0) == 0.0
    assert (high.facts()["ticks"], held.facts()["ticks"], low.facts()["ticks"]) == (
        {"current_limited": 1, "voltage_limited": 0, "stopped": 0, "charge_fet_off": 0},
        {"current_limited": 0, "voltage_limited": 1, "stopped": 0, "charge_fet_off": 0},
        {"current_limited": 0, "voltage_limited": 1, "stopped": 0, "charge_fet_off": 0})
    assert held.facts()["first_voltage_limited_s"] == 0.0 and high.facts()["first_voltage_limited_s"] is None
    assert held.facts()["voltage_v"] == pytest.approx(setting) and held.facts()["cutoff_a"] is None


def test_no_request_and_an_open_charge_fet_give_nothing_and_do_not_end_the_charge():
    pack = _pack()
    volts, ohm = pack.terminal_line()
    charger = Charger({"group_voltage_v": (volts + ohm * 4.0) / NS, "cutoff_a": 1.0}, NS, 0.1)
    assert charger.current(0.0, pack, True, 0) == 0.0 and charger.current(-12.0, pack, True, 1) == 0.0
    assert charger.current(8.0, pack, False, 2) == 0.0 and not charger.stopped     # no pack at its terminals: no end
    assert charger.current(8.0, pack, True, 3) == pytest.approx(4.0, rel=1e-9)
    assert charger.facts()["ticks"] == {"current_limited": 0, "voltage_limited": 1, "stopped": 0, "charge_fet_off": 1}
    assert charger.facts()["stopped_at_s"] == []


def test_the_cut_off_stops_the_charger_until_the_request_was_zero():
    pack = _pack()
    volts, ohm = pack.terminal_line()
    charger = Charger({"group_voltage_v": (volts + ohm * 2.0) / NS, "cutoff_a": 3.0}, NS, 0.1)
    assert charger.current(8.0, pack, True, 10) == 0.0 and charger.stopped      # 2 A in the voltage-limited phase <= 3 A
    assert charger.current(8.0, pack, True, 11) == 0.0                          # it stays off while the request stays
    pack.advance(-20.0, 120.0)                                                  # a load in between takes charge out
    assert charger.current(8.0, pack, True, 12) == 0.0                          # still the same charge
    assert charger.current(0.0, pack, True, 13) == 0.0 and not charger.stopped  # the request was 0: a new charge may start
    assert charger.current(8.0, pack, True, 14) == 8.0                          # the pack is below the setting now
    facts = charger.facts()
    assert facts["stopped_at_s"] == [1.0] and facts["cutoff_a"] == 3.0
    assert facts["ticks"] == {"current_limited": 1, "voltage_limited": 0, "stopped": 3, "charge_fet_off": 0}
    # a cut-off of 0 stops the charger only when its voltage leaves no current at all
    zero = Charger({"group_voltage_v": (volts - 0.1) / NS, "cutoff_a": 0.0}, NS, 0.1)
    fresh = _pack()
    assert zero.current(8.0, fresh, True, 0) == 0.0 and zero.stopped


@pytest.mark.parametrize("declared, why", [
    (4.2, "must be an object"),
    ({}, "group_voltage_v"),
    ({"group_voltage_v": 0.0}, "above 0"),
    ({"group_voltage_v": -4.2}, "above 0"),
    ({"group_voltage_v": 16.8}, "one series group"),
    ({"group_voltage_v": True}, "above 0"),
    ({"group_voltage_v": float("nan")}, "above 0"),
    ({"group_voltage_v": "4.2"}, "above 0"),
    ({"group_voltage_v": 4.2, "cutoff_a": -0.1}, "cutoff_a"),
    ({"group_voltage_v": 4.2, "cutoff_a": False}, "cutoff_a"),
    ({"group_voltage_v": 4.2, "voltage_v": 16.8}, "names voltage_v"),
])
def test_a_declaration_the_engine_cannot_use_is_refused(declared, why):
    with pytest.raises(ChargerError, match=why):
        Charger(declared, NS, 0.1)


# ----------------------------------------------------------------------------- the engine
def _job(tmp: Path, spec, rs, *, pack: dict | None = None) -> Path:
    spec.pack = {"ns": NS, "np": NP, "cell_stage": STAGE, "initial_soc": 0.5, **(pack or {})}
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    jsonschema.validate(job, JOB_SCHEMA)
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    return tmp / "job.json"


def _charge(scenario_id: str, extra_v: float, *, stop_time_s: float, cutoff_a=None, soc: float = 0.5, request=REQUEST_A):
    """A charge of ``request`` A whose voltage setting is the open-circuit voltage at ``soc`` plus ``extra_v`` per group."""
    return charge_scenario(scenario_id, verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=request,
                           stop_time_s=stop_time_s, ts_s=0.1, group_voltage_v=round(_ocv(soc) + extra_v, 6), cutoff_a=cutoff_a)


def _plant(run: Path) -> tuple:
    """(t, terminal voltage, pack current) of every row of plant.csv: the ticks are the even rows."""
    with open(run / "plant.csv", newline="", encoding="ascii") as fh:
        rows = list(csv.DictReader(fh))
    t = np.array([float(r["t"]) for r in rows])
    volts = np.array([sum(float(r[f"v_group_{g}"]) for g in range(1, NS + 1)) for r in rows])
    return t, volts, np.array([float(r["i_pack_a"]) for r in rows])


def _signals(run: Path, name: str) -> np.ndarray:
    with open(run / "signals.csv", newline="", encoding="ascii") as fh:
        return np.array([float(r[name]) for r in csv.DictReader(fh)])


@needs_msvc
def test_constant_current_below_the_setting_then_the_voltage_is_held_and_the_current_falls(tmp_path, rs):
    """3S4P at 50 % with 8 A and a setting 70 mV per group above the open-circuit voltage: the request needs about 52 mV
    at first, so the charge starts with constant current, and the RC voltages bring the pack to the setting later."""
    job = _job(tmp_path / "cccv", _charge("SCN-CHARGE-CCCV-01", 0.070, stop_time_s=60.0), rs)
    res = run_job_python(job, job.parent, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    jsonschema.validate(res, RESULT_SCHEMA)
    setting = _json(job)["stimulus"]["charger"]["group_voltage_v"] * NS
    facts = res["kernel"]["charger"]
    assert facts["model"] == "cc_cv_per_tick" and facts["voltage_v"] == pytest.approx(setting) and facts["cutoff_a"] is None
    t, volts, amps = _plant(job.parent)
    tick_v, tick_a = volts[::2], amps[::2]
    assert len(tick_a) == res["ticks"] == 601
    first = int(round(facts["first_voltage_limited_s"] / 0.1))
    assert 100 < first < 590, "the run must hold both phases"
    # constant current: the request, while the terminal voltage is below the setting
    assert np.all(tick_a[:first] == REQUEST_A) and np.all(tick_v[:first] < setting)
    # constant voltage: the setting at the tick, a current between 0 and the request that falls
    assert np.max(np.abs(tick_v[first:] - setting)) <= TOL_SETTING_V
    assert np.max(np.abs(tick_v[first:] - setting)) < 1e-9          # by construction it is the setting itself
    assert np.all(tick_a[first:] > 0.0) and np.all(tick_a[first:] < REQUEST_A) and np.all(np.diff(tick_a[first:]) < 0.0)
    # between two ticks the pack goes on charging with the held current: slightly above the setting, never far
    assert 0.0 < np.max(volts[1::2] - setting) < BETWEEN_TICKS_V
    assert facts["ticks"] == {"current_limited": first, "voltage_limited": 601 - first, "stopped": 0, "charge_fet_off": 0}
    assert facts["stopped_at_s"] == []
    # what the firmware saw is that current
    assert np.array_equal(_signals(job.parent, "pack_current_a"), tick_a)


@needs_msvc
def test_an_open_charge_fet_gives_no_current(tmp_path, rs):
    # a pack that starts with its FETs off: nothing in the first tick although the charger asks from the start
    job = _job(tmp_path / "off", _charge("SCN-CHARGE-FETS-OFF-01", 0.070, stop_time_s=3.0), rs, pack={"initial_fets": "off"})
    res = run_job_python(job, job.parent, in_process=True)
    assert res["engine_status"] == "ok" and res["pack_initial_fets"] == "off", res.get("error_reason")
    amps = _plant(job.parent)[2][::2]
    assert amps[0] == 0.0 and amps[1] == REQUEST_A                  # the firmware turned the FETs on in tick 0
    assert res["kernel"]["charger"]["ticks"] == {"current_limited": 30, "voltage_limited": 0, "stopped": 0, "charge_fet_off": 1}
    # a charger whose setting is above the over-voltage level: the firmware trips and turns the charge FET off
    spec = _charge("SCN-CHARGE-COV-01", 0.200, stop_time_s=12.0, soc=0.98)
    job = _job(tmp_path / "cov", spec, rs, pack={"initial_soc": 0.98})
    res = run_job_python(job, job.parent, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    amps = _plant(job.parent)[2][::2]
    enable, trip = _signals(job.parent, "charge_enable"), _signals(job.parent, "trip_cov")
    k = int(np.argmax(trip > 0.5))
    assert 0 < k < 110 and enable[k] == 0.0, "the over-voltage protection must trip in this run"
    assert np.all(amps[: k + 1] == REQUEST_A) and np.all(amps[k + 1:] == 0.0)      # the permission acts one tick later
    facts = res["kernel"]["charger"]
    assert facts["ticks"] == {"current_limited": k + 1, "voltage_limited": 0, "stopped": 0, "charge_fet_off": 121 - (k + 1)}
    assert facts["stopped_at_s"] == []                               # an open FET is not the end of the charge


@needs_msvc
def test_the_cut_off_ends_the_charge_and_a_request_after_zero_starts_a_new_one(tmp_path, rs):
    """12 A asked with a setting 60 mV per group above the open-circuit voltage: the voltage limits the current from
    the start (about 9.1 A, falling). At 8 A the charger stops. The request stays until 40 s, is 0 until 70 s and
    comes back: the second charge starts above 8 A, because the pack has rested, and stops again."""
    cutoff = 8.0
    spec = load_scenario("SCN-CHARGE-CUTOFF-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", shape="square",
                         request={"t": [0.0, 40.0, 70.0], "i_a": [12.0, 0.0, 12.0]}, stop_time_s=80.0,
                         charger=charger_settings(round(_ocv(0.5) + 0.060, 6), cutoff))
    job = _job(tmp_path / "cutoff", spec, rs)
    res = run_job_python(job, job.parent, in_process=True)
    assert res["engine_status"] == "ok", res.get("error_reason")
    jsonschema.validate(res, RESULT_SCHEMA)
    facts = res["kernel"]["charger"]
    amps = _plant(job.parent)[2][::2]
    assert len(facts["stopped_at_s"]) == 2 and facts["cutoff_a"] == cutoff
    k1, k2 = (int(round(s / 0.1)) for s in facts["stopped_at_s"])
    assert 20 < k1 < 400 and 700 < k2 < 800
    assert np.all(amps[:k1] > cutoff) and np.all(np.diff(amps[:k1]) < 0.0)          # the first charge, down to the cut-off
    assert np.all(amps[k1:700] == 0.0)                # stopped: also while the request is still 12 A (until 40 s)
    assert np.all(amps[700:k2] > cutoff) and amps[700] > cutoff + 0.2               # the new charge after the request was 0
    assert np.all(amps[k2:] == 0.0)
    asked = 400 + 101                                 # ticks with a request above 0: 0 .. 39.9 s and 70 .. 80 s
    assert facts["ticks"]["current_limited"] == 0 and facts["ticks"]["charge_fet_off"] == 0
    assert facts["ticks"]["voltage_limited"] == k1 + (k2 - 700)
    assert facts["ticks"]["voltage_limited"] + facts["ticks"]["stopped"] == asked


@needs_msvc
def test_the_same_job_gives_the_same_bytes_and_a_run_in_pieces_equals_the_run_in_one_piece(tmp_path, rs):
    spec = _charge("SCN-CHARGE-PIECES-01", 0.060, stop_time_s=20.0, cutoff_a=7.5)
    runs = {name: _job(tmp_path / name, spec, rs) for name in ("one", "again", "pieces", "stopped")}
    for name in ("one", "again"):
        assert run_job_python(runs[name], runs[name].parent, in_process=True)["engine_status"] == "ok"
    live = run_job_python(runs["pieces"], runs["pieces"].parent, in_process=True, live={"chunk_s": 3.0, "pace": 0})
    assert live["engine_status"] == "ok" and live["live"]["pieces"] >= 6 and not live["live"]["stopped_on_request"]
    for name in ("again", "pieces"):
        for log in ("signals.csv", "plant.csv"):
            assert (runs[name].parent / log).read_bytes() == (runs["one"].parent / log).read_bytes(), (name, log)
    one, pieces = _json(runs["one"].parent / "result.json"), _json(runs["pieces"].parent / "result.json")
    assert one["kernel"]["charger"] == pieces["kernel"]["charger"] and one["kernel"]["charger"]["stopped_at_s"]
    # a run in pieces that a stop request ends is the run of the same job with its stop time there
    out = runs["stopped"].parent
    dll, problem = dut_dll_for_job(_json(runs["stopped"]))
    assert problem is None
    (out / "stop.request").write_text("6", encoding="ascii")
    res = run_job_file(runs["stopped"], out, dll, live={"chunk_s": 3.0, "pace": 0})
    assert res["live"]["stopped_on_request"] and res["stop_time_s"] == pytest.approx(6.0)
    short = _job(tmp_path / "short", _charge("SCN-CHARGE-PIECES-01", 0.060, stop_time_s=6.0, cutoff_a=7.5), rs)
    assert run_job_python(short, short.parent, in_process=True)["engine_status"] == "ok"
    for log in ("signals.csv", "plant.csv"):
        assert (out / log).read_bytes() == (short.parent / log).read_bytes(), log
    assert res["kernel"]["charger"] == _json(short.parent / "result.json")["kernel"]["charger"]


@needs_msvc
def test_a_charger_that_never_limits_gives_the_logs_of_the_job_without_the_key(tmp_path):
    """The recorded job of the closed-loop baseline (3S4P with cell deviations, 8 A until the over-voltage trip) with a
    charger whose setting the pack never reaches: the charge part is then the request, as without a charger."""
    logs = {}
    for name, charger in (("plain", None), ("null", "null"), ("charger", {"group_voltage_v": 10.0})):
        out = tmp_path / name
        out.mkdir()
        job = _json(SPREAD / "job.json")
        if charger == "null":
            job["stimulus"]["charger"] = None              # a key without a value is no charger
        elif charger is not None:
            job["stimulus"]["charger"] = charger
        (out / "job.json").write_text(json.dumps(job), encoding="utf-8")
        res = run_job_python(out / "job.json", out, in_process=True)
        assert res["engine_status"] == "ok", res.get("error_reason")
        jsonschema.validate(res, RESULT_SCHEMA)
        assert ("charger" in res["kernel"]) == (name == "charger")
        logs[name] = [(out / log).read_bytes() for log in ("signals.csv", "plant.csv")]
    assert logs["plain"] == logs["null"] == logs["charger"]


@needs_msvc
@pytest.mark.parametrize("change, why", [
    ({"stimulus.charger": {"group_voltage_v": 16.8}}, "one series group"),
    ({"stimulus.charger": {"cutoff_a": 1.0}}, "group_voltage_v"),
    ({"stimulus.charger": [4.2]}, "must be an object"),
])
def test_the_engine_refuses_a_job_whose_charger_it_cannot_use(tmp_path, change, why):
    job = _json(SPREAD / "job.json")
    for key, value in change.items():
        section, name = key.split(".")
        job[section][name] = value
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = run_job_python(tmp_path / "job.json", tmp_path, in_process=True)
    assert res["engine_status"] == "error" and res["error_class"] == "engine_error"
    assert res["error_identifier"] == "bms_pyengine:charger" and why in res["error_reason"]
    assert not (tmp_path / "signals.csv").exists()


@needs_msvc
def test_a_charger_in_a_synthetic_run_is_refused_by_the_engine(tmp_path):
    synth = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "suite2" / "runs" / "RUN-20261110-0022"
    job = _json(synth / "job.json")
    assert job["stimulus"]["mode"] == "synthetic"
    job["stimulus"]["charger"] = {"group_voltage_v": 4.2}
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    res = run_job_python(tmp_path / "job.json", tmp_path, in_process=True)
    assert res["engine_status"] == "error" and "needs the mode 'plant'" in res["error_reason"]


@needs_msvc
def test_a_judged_run_records_the_charger_with_its_conditions(tmp_path, rs):
    """Through run_tier_b with the Python engine: the record carries the declaration with the conditions of the run and
    what the engine did, no check is about the charger, and the charge stays below the over-voltage level."""
    spec = charge_scenario("SCN-CHARGE-JUDGED-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=REQUEST_A,
                           stop_time_s=20.0, ts_s=rs.ts_s, group_voltage_v=4.15)
    spec.pack = {"ns": NS, "np": NP, "cell_stage": STAGE, "initial_soc": 0.97}
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-C", coverage=False, adapter="python")
    assert rec["engine"]["engine_status"] == "ok" and rec["harness"]["adapter"] == "python", rec["engine"].get("error")
    assert _json(tmp_path / "RUN-C" / "job.json")["stimulus"]["charger"] == {"group_voltage_v": 4.15}
    cond = rec["results"]["applicability"]["conditions"]
    assert cond["charger"] == {"group_voltage_v": 4.15} and cond["source"]["charger"] == "job.json stimulus.charger"
    assert "notes" not in cond and cond["current_a"] == [REQUEST_A]              # the request is the current setting
    facts = rec["engine"]["kernel"]["charger"]
    assert facts["voltage_v"] == pytest.approx(4.15 * NS) and facts["ticks"]["voltage_limited"] > 0
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert not [c for c in checks if "CHARGER" in c] and "CHK-ENGINE" not in checks
    assert checks["CHK-COND-REACHED"]["reason_code"] == "NOT_REACHED_BY_DESIGN"     # 4.15 V per group: no over-voltage
    assert float(np.max(_signals(tmp_path / "RUN-C", "max_group_voltage_v"))) < 4.2
    assert rec["results"]["verdict"] == "PASS"
