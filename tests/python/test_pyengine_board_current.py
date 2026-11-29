"""The current the board of a pack draws from its own cells, in closed-loop runs (decision of the lead of 2026-11-24;
job/1 ``pack.board_current_a``, bms_core/pyengine/board.py, docs/live_run.md "The board current").

The rule is that of a long run (bms_core/long_run.py): the board draws from the cells while the firmware holds its
supply, and the current does not pass the FETs. Pass criteria, set before the first run:

* without the declaration nothing changes (every other test of the engine; here: a declared 0 A gives the logs of
  the job without the key, byte for byte);
* on the shipped gauge example, which reports its supply hold, with a pack of cell stage S5: under-voltage opens the
  discharge FET, the board goes on drawing, the lowest group voltage falls on with the discharge FET off, and the
  board current ends in the tick after the firmware lets go of its supply; from there the voltage rises again;
* the firmware is given the pack current; plant.csv has what leaves the cells (``i_pack_a``) and the current of the
  FET path (``i_cmd_a``);
* CHK-PHYS-CUTOFF passes: the judge reads the FET path. The same logs read on the pack current alone would not pass,
  because the board draws more than the residual current the requirement allows;
* the same job twice gives the same bytes; a run in pieces equals the run in one piece, also with a change of the
  board current while the run goes on (the one-piece run of its recorded scenario);
* a firmware that reports no supply hold holds it always;
* the MATLAB engine is not given such a job.

The reader, writer and contract tests need no compiler; the engine tests build shipped examples with MSVC x64 and are
skipped without it.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.adapters.live import read_change_answers
from bms_core.oracle.applicability import board_current_of, tier_b_conditions
from bms_core.oracle.board import board_current, largest_board_current_a
from bms_core.oracle.checks import SignalLog
from bms_core.oracle.physical import evaluate_physical_cutoff, load_plant_csv
from bms_core.pyengine.board import BoardError, board_profile, holds_supply
from bms_core.pyengine.grid import colon
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import board_points, load_scenario, with_changes
from bms_core.tier_b import BOARD_ENGINE, engine_refusal, run_tier_b, scenario_to_job
from test_pyengine_source_changes import (LIVE, NATIVE, PARAMS, RESULT_SCHEMA, SMBUS, _json, _rows, _run, _same_logs,
                                          _write_job, at_the_end_of_a_piece, smbus_entries)  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
JOB_SCHEMA = json.loads((ROOT / "contracts" / "job" / "1" / "job.schema.json").read_text(encoding="utf-8"))
TS = 0.1
BOARD_A = 0.45                   # below the 0.5 A from which the example firmware takes its pack for one under load
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _empty_pack(board=BOARD_A, stop_time_s: float = 150.0, **pack):
    """A load of 6 A on a pack that is almost empty (0.2 % state of charge): under-voltage trips after about 10 s.
    The pack names its cell stage, S5: the times of these tests are those of its tables. On S7, the stage shipped
    since 2026-11-30, the open-circuit voltage at 0 % is 2.69 V and the same load needs 110 s to the trip."""
    spec = load_scenario("SCN-BOARD-CURRENT-CUV-01", verifies=["REQ-CUV-TRIP-01"], expect="trip", shape="constant",
                         request={"t": [0.0], "i_a": [-6.0]}, stop_time_s=stop_time_s, title="a load that empties the pack")
    spec.pack = {"ns": 3, "np": 4, "cell_stage": "S5", "initial_soc": 0.002, "temperature_c": 25.0, **pack}
    if board is not None:
        spec.pack["board_current_a"] = board
    return spec


# ----------------------------------------------------------------------------- the declaration
def test_the_declaration_is_a_number_or_a_schedule_and_both_readers_read_it():
    assert board_current(None) is None and board_current(0.04) == 0.04 and board_current(0) == 0.0
    schedule = {"t": [0.0, 5.05, 12.05], "i_a": [0.04, 0, 0.1]}
    assert board_current(schedule) == {"t": [0.0, 5.05, 12.05], "i_a": [0.04, 0.0, 0.1]}
    assert largest_board_current_a(None) is None and largest_board_current_a(0.04) == 0.04 and largest_board_current_a(schedule) == 0.1
    grid = colon(0.0, TS, 20.0)
    assert np.array_equal(board_profile(0.04, grid), np.full(201, 0.04))
    held = board_profile(schedule, grid)
    assert (held[50], held[51], held[120], held[121], held[200]) == (0.04, 0.0, 0.0, 0.1, 0.1)
    assert board_points(None) == [(0.0, 0.0)] and board_points(0.04) == [(0.0, 0.04)] and board_points(schedule)[1] == (5.05, 0.0)
    for bad in (-0.01, True, "0.04", float("nan"), float("inf"), {"t": [0.0]}, {"t": [0.0], "i_a": [0.04, 0.05]},
                {"t": [0.0, 1.0], "i_a": [0.04, -0.1]}, {"t": [0.0], "i_a": [0.04], "unit": "A"}, [0.04]):
        with pytest.raises(ValueError, match="^board_current_a"):
            board_current(bad)
        with pytest.raises(BoardError, match="^pack.board_current_a"):
            board_profile(bad, grid)
    with pytest.raises(ValueError, match="ascending"):
        board_current({"t": [0.0, 5.0, 5.0], "i_a": [0.0, 0.1, 0.2]})
    assert holds_supply(1.0) and holds_supply(None) and holds_supply(-1.0e30) and not holds_supply(0.0)


def test_the_writer_writes_it_only_when_the_scenario_declares_it(rs):
    plain = scenario_to_job(_empty_pack(None), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert "board_current_a" not in plain["pack"]
    job = scenario_to_job(_empty_pack(0.04), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert job["pack"]["board_current_a"] == 0.04 and {k: v for k, v in job["pack"].items() if k != "board_current_a"} == plain["pack"]
    assert {k: v for k, v in job.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    scheduled = scenario_to_job(_empty_pack({"t": [0, 6.05], "i_a": [0.04, 0]}), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    assert scheduled["pack"]["board_current_a"] == {"t": [0.0, 6.05], "i_a": [0.04, 0.0]}
    for candidate in (plain, job, scheduled):
        assert [e.message for e in jsonschema.Draft202012Validator(JOB_SCHEMA).iter_errors(candidate)] == []
    for bad in (-1, {"t": [0.0], "i_a": [-0.1]}, {"t": [0.0]}, "0.04"):
        assert list(jsonschema.Draft202012Validator(JOB_SCHEMA).iter_errors({**job, "pack": {**job["pack"], "board_current_a": bad}}))
        with pytest.raises(ValueError, match="^SCN-BOARD-CURRENT-CUV-01: pack.board_current_a"):
            scenario_to_job(_empty_pack(bad), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)


def test_the_conditions_record_it_and_the_matlab_engine_is_not_given_the_job(tmp_path, rs, monkeypatch):
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5}
    stim = {"mode": "plant", "ts_s": TS, "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [-6.0]}}
    plain = tier_b_conditions(pack, stim)
    assert plain.board_current_a is None and board_current_of(plain) is None and "board_current_a" not in plain.to_dict()
    cond = tier_b_conditions({**pack, "board_current_a": 0.04}, stim, source="job.json")
    assert cond.board_current_a == board_current_of(cond) == 0.04 and cond.to_dict()["board_current_a"] == 0.04
    assert cond.source["board_current_a"] == "job.json pack.board_current_a"
    odd = tier_b_conditions({**pack, "board_current_a": -1}, stim)
    assert odd.board_current_a is None and odd.not_declared["board_current_a"].startswith("not read: board_current_a must be")
    job = _json(RECORDED / "job.json")
    with_board = {**job, "pack": {**job["pack"], "board_current_a": 0.04}}
    assert engine_refusal(with_board, "python") is None
    for adapter in ("auto", "batch", "engine", "matlab"):
        assert engine_refusal(job, adapter) is None
        refused = engine_refusal(with_board, adapter)
        assert refused["error"] == BOARD_ENGINE and refused["error_identifier"] == "bms_core:boardCurrentNeedsPythonEngine"
    assert "--adapter python" in BOARD_ENGINE and "pack.board_current_a" in BOARD_ENGINE
    import bms_core.adapters as adapters

    def never(*a, **kw):
        raise AssertionError("no adapter may be chosen and no engine started for a job the engine does not model")

    for name in ("choose_adapter", "run_job_batch", "run_job_engine"):
        monkeypatch.setattr(adapters, name, never)
    rec = run_tier_b(_empty_pack(0.04), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False, host_check=False,
                     adapter="auto")
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["reason_code"]) == ("CHK-ENGINE", "SIMULATION_ERROR") and "pack.board_current_a" in check["reason"]


def test_a_board_current_that_was_changed_by_hand_is_a_schedule_of_the_scenario():
    ran = with_changes(_empty_pack(None), [{"tick": 61, "board_current_a": 0.04}, {"tick": 121, "board_current_a": 0}], TS)
    assert ran.pack["board_current_a"] == {"t": [0.0, 6.05, 12.05], "i_a": [0.0, 0.04, 0.0]}
    assert ran.title == "a load that empties the pack, board current changed by hand" and ran.stimulus == _empty_pack(None).stimulus
    assert ran.notes.endswith("The run was changed by hand while it went on: 6.1 s: the board draws 40 mA; 12.1 s: the board draws 0 mA.")
    declared = with_changes(_empty_pack(0.45), [{"tick": 61, "board_current_a": 0.1}], TS)
    assert declared.pack["board_current_a"] == {"t": [0.0, 6.05], "i_a": [0.45, 0.1]}
    all_three = with_changes(_empty_pack(None), [{"tick": 21, "source": {"kind": "none"}},
                                                 {"tick": 41, "switch": {"name": "no_data", "on": True}},
                                                 {"tick": 61, "board_current_a": 0.04}], TS)
    assert all_three.title.endswith(", source changed, faults switched and board current changed by hand")
    with pytest.raises(ValueError, match="board_current_a must not be negative"):
        with_changes(_empty_pack(None), [{"tick": 61, "board_current_a": -0.04}], TS)


def test_the_facts_of_a_result_follow_the_contract():
    result = _json(RECORDED / "result.json")
    kernel = {"name": "bms_pyengine", "version": "0.1.0", "sources_sha256": "0" * 64, "noise": [], "heat_losses": None,
              "dut_dll": {"path": "x.dll", "sha256": "0" * 64, "toolchain": "msvc"}}
    board = {"ticks": 1220, "charge_ah": 0.01525, "until_s": 121.9}
    live = {"chunk_s": 1.0, "pace": 0.0, "pieces": 30, "stop_time_requested_s": 30.0, "stopped_on_request": False,
            "changes": [{"seq": 1, "tick": 61, "t_s": 6.1, "board_current_a": 0.04}]}
    base = {**result, "solver": {"name": "bms_pyengine", "max_step_s": 0.05}}
    jsonschema.validate({**base, "kernel": {**kernel, "board": board}, "live": live}, RESULT_SCHEMA)
    jsonschema.validate({**base, "kernel": {**kernel, "board": {**board, "ticks": 0, "until_s": None}}}, RESULT_SCHEMA)
    for bad_board in ({"ticks": 1}, {**board, "ticks": -1}, {**board, "current_a": 0.04}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**base, "kernel": {**kernel, "board": bad_board}}, RESULT_SCHEMA)
    for bad_change in ({"seq": 1, "tick": 61, "t_s": 6.1, "board_current_a": -0.04},
                       {"seq": 1, "tick": 61, "t_s": 6.1, "board_current_a": 0.04, "source": {"kind": "none"}}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**base, "live": {**live, "changes": [bad_change]}}, RESULT_SCHEMA)


# ----------------------------------------------------------------------------- the engine
@needs_msvc
def test_after_an_undervoltage_trip_the_board_goes_on_drawing_until_the_firmware_lets_go_of_its_supply(tmp_path, rs, smbus_entries):  # noqa: F811
    folder = tmp_path / "run"
    res = _run(_write_job(_empty_pack(), folder, rs, entries=smbus_entries), folder)
    jsonschema.validate(res, RESULT_SCHEMA)
    signals, telemetry = _rows(folder), _rows(folder, "telemetry.csv")
    plant = _rows(folder, "plant.csv")[::2]                           # the plant log at the ticks
    n = len(signals)
    assert n == 1501
    trip = next(k for k, r in enumerate(signals) if r["trip_cuv"] == "1")
    assert 80 <= trip <= 130 and all(r["discharge_enable"] == "0" for r in signals[trip:])     # under-voltage opens the discharge FET
    let_go = next(k for k, r in enumerate(telemetry) if float(r["fw_supply_hold"]) == 0.0)
    assert 1200 <= let_go <= 1250 and all(float(r["fw_supply_hold"]) == 1.0 for r in telemetry[:let_go])
    fet = [float(r["i_cmd_a"]) for r in plant]
    pack = [float(r["i_pack_a"]) for r in plant]
    # the FET path: the load while the discharge FET is on (the enable of the tick before), nothing after it
    assert fet[:trip + 1] == [-6.0] * (trip + 1) and fet[trip + 1:] == [0.0] * (n - trip - 1)
    # the pack current: the FET path less the board, while the firmware of the tick before held its supply
    assert pack[:let_go + 1] == pytest.approx([f - BOARD_A for f in fet[:let_go + 1]], abs=1e-12)
    assert pack[let_go + 1:] == [0.0] * (n - let_go - 1)
    # the firmware is given the pack current
    assert [float(r["pack_current_a"]) for r in signals] == pytest.approx(pack, abs=1e-9)
    # with the discharge FET off the cells fall on while the board draws, and come back when it stops
    lowest = [float(r["min_group_voltage_v"]) for r in signals]
    assert lowest[600] > lowest[900] > lowest[1190] and lowest[600] - lowest[1190] > 0.002
    assert lowest[let_go + 30] > lowest[let_go] and lowest[-1] > lowest[let_go + 30]
    assert res["kernel"]["board"] == {"ticks": let_go + 1, "charge_ah": pytest.approx((let_go + 1) * TS * BOARD_A / 3600.0),
                                      "until_s": pytest.approx(let_go * TS)}
    # the same job again: the same bytes
    again = tmp_path / "again"
    _run(_write_job(_empty_pack(), again, rs, entries=smbus_entries), again)
    assert _same_logs(folder, again) == []


@needs_msvc
def test_the_judge_reads_the_fet_path_for_the_cut_off(tmp_path, rs):
    out = tmp_path / "RUN-BOARD"
    rec = run_tier_b(_empty_pack(), rs, _json(SMBUS), _json(PARAMS), out_dir=out, coverage=False, adapter="python")
    assert rec["engine"]["engine_status"] == "ok", rec["engine"].get("error")
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert checks["CHK-PHYS-CUTOFF"]["verdict"] == "PASS" and checks["CHK-PHYS-CUTOFF"]["measured"]["max_current_a"] == 0.0
    assert rec["results"]["applicability"]["conditions"]["board_current_a"] == BOARD_A
    assert _json(out / "job.json")["pack"]["board_current_a"] == BOARD_A and rec["engine"]["kernel"]["board"]["ticks"] > 1200
    # the same logs read on the pack current alone: the board draws more than the residual current the requirement allows
    log = SignalLog.from_csv(out / "signals.csv", rs.ts_s)
    plant = load_plant_csv(out / "plant.csv")
    trip, actuator = oracle_view(rs.by_id("REQ-CUV-TRIP-01")), next(oracle_view(r) for r in rs.requirements if r.kind == "actuator" and r.usable)
    (on_the_pack_current,) = [c for c in evaluate_physical_cutoff(trip, actuator, log, plant) if c.check_id == "CHK-PHYS-CUTOFF"]
    assert on_the_pack_current.verdict == "FAIL" and on_the_pack_current.measured["max_current_a"] == pytest.approx(BOARD_A, abs=1e-6)
    (on_the_fet_path,) = [c for c in evaluate_physical_cutoff(trip, actuator, log, {**plant, "i_pack_a": plant["i_cmd_a"]})
                          if c.check_id == "CHK-PHYS-CUTOFF"]
    assert on_the_fet_path.verdict == "PASS"


@needs_msvc
def test_a_run_in_pieces_equals_the_run_in_one_piece_also_with_a_change_of_the_board_current(tmp_path, rs, smbus_entries,  # noqa: F811
                                                                                           at_the_end_of_a_piece):  # noqa: F811
    spec = _empty_pack(stop_time_s=40.0)
    whole, pieces = tmp_path / "whole", tmp_path / "pieces"
    _run(_write_job(spec, whole, rs, entries=smbus_entries), whole)
    res = _run(_write_job(spec, pieces, rs, entries=smbus_entries), pieces, live=LIVE)
    assert _same_logs(whole, pieces) == [] and "changes" not in res["live"]
    # by hand: the board draws 0.2 A from tick 151 on and nothing from tick 301 on; a request that is no current is refused
    at_the_end_of_a_piece.update({15.0: {"board_current_a": 0.2}, 20.0: {"board_current_a": -0.2}, 30.0: {"board_current_a": 0}})
    changed = tmp_path / "changed"
    res = _run(_write_job(spec, changed, rs, entries=smbus_entries), changed, live=LIVE)
    assert [(c["tick"], c["board_current_a"]) for c in res["live"]["changes"]] == [(151, 0.2), (301, 0.0)]
    refused = read_change_answers(changed)[1]
    assert not refused["accepted"] and "board_current_a must be a number of amperes at or above 0" in refused["reason"]
    plant = _rows(changed, "plant.csv")[::2]
    drawn = [round(float(r["i_cmd_a"]) - float(r["i_pack_a"]), 9) for r in plant]
    assert drawn[150] == BOARD_A and drawn[151] == 0.2 and drawn[300] == 0.2 and drawn[301] == 0.0 and drawn[-1] == 0.0
    ran = with_changes(spec, res["live"]["changes"], rs.ts_s)
    assert ran.pack["board_current_a"] == {"t": [0.0, 15.05, 30.05], "i_a": [BOARD_A, 0.2, 0.0]}
    one_piece = tmp_path / "one_piece"
    again = _run(_write_job(ran, one_piece, rs, entries=smbus_entries), one_piece)
    assert _same_logs(changed, one_piece) == [] and again["kernel"]["board"] == res["kernel"]["board"]


@needs_msvc
def test_a_firmware_that_reports_no_supply_hold_holds_it_always_and_zero_changes_nothing(tmp_path, rs):
    """The native example has no telemetry entry. With 0 A declared the logs are those of the job without the key."""
    plain, zero, drawing = tmp_path / "plain", tmp_path / "zero", tmp_path / "drawing"
    without = _run(_write_job(_empty_pack(None, 20.0), plain, rs, desc=NATIVE), plain)
    with_zero = _run(_write_job(_empty_pack(0.0, 20.0), zero, rs, desc=NATIVE), zero)
    assert _same_logs(plain, zero) == [] and "board" not in without["kernel"]
    assert with_zero["kernel"]["board"] == {"ticks": 0, "charge_ah": 0.0, "until_s": None}
    res = _run(_write_job(_empty_pack(0.04, 20.0), drawing, rs, desc=NATIVE), drawing)
    plant = _rows(drawing, "plant.csv")
    assert all(float(r["i_pack_a"]) == pytest.approx(float(r["i_cmd_a"]) - 0.04, abs=1e-12) for r in plant)
    assert res["kernel"]["board"]["ticks"] == 201 and res["kernel"]["board"]["until_s"] == 20.0
