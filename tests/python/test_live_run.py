"""A closed-loop run in pieces on the Python side: the options, the stop request, live.csv, the two adapters'
command and what run_tier_b records for a run that a stop request ended.

The engine side (that the logs of a run in pieces are those of a run in one call) is engine/tests/test_live_run.m,
which needs MATLAB. Here MATLAB is replaced: the tests check what is handed to it and what is made of its result."""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

import jsonschema
import numpy as np
import pytest

import bms_core.adapters as adapters
import bms_core.adapters.batch as batch
from bms_core.adapters.live import DEFAULT_CHUNK_S, LIVE_CSV, STOP_REQUEST, clear_live_files, live_options, matlab_struct
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec, load_request, load_scenario, stopped_at
from bms_core.tier_b import ended_on_request, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIO = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


# ----------------------------------------------------------------------------------------------- options and files
def test_the_options_of_a_run_in_pieces():
    assert live_options(None) is None and live_options(False) is None
    assert live_options(True) == {"chunk_s": DEFAULT_CHUNK_S, "pace": 0.0}
    assert live_options({"chunk_s": 1, "pace": 8}) == {"chunk_s": 1.0, "pace": 8.0}
    assert live_options({"pace": 1}) == {"chunk_s": DEFAULT_CHUNK_S, "pace": 1.0}
    assert matlab_struct(live_options({"chunk_s": 0.5})) == "struct('chunk_s', 0.5, 'pace', 0.0)"
    for bad, why in (({"chunk_s": 0}, "longer than 0"), ({"chunk_s": -1}, "longer than 0"), ({"pace": -1}, "0 .* or positive"),
                     ({"chunk_s": "fast"}, "finite number"), ({"pace": float("inf")}, "finite number"),
                     ({"chunk_s": True}, "finite number"), ({"speed": 2}, "unknown live option"), ("yes", "True or a dict")):
        with pytest.raises(ValueError, match=why):
            live_options(bad)


def test_live_rows_are_read_without_a_line_that_is_still_being_written(tmp_path):
    assert adapters.read_live(tmp_path) is None
    p = tmp_path / LIVE_CSV
    p.write_text("t,v_group_1,i_pack_a\n", encoding="utf-8")
    assert adapters.read_live(tmp_path) is None                                  # a header and no row yet
    p.write_text("t,v_group_1,i_pack_a\n0,3.7,-25\n0.1,3.69,-25\n0.2,3.6", encoding="utf-8")
    rows = adapters.read_live(tmp_path)
    assert list(rows) == ["t", "v_group_1", "i_pack_a"] and rows["t"].tolist() == [0.0, 0.1]
    assert rows["v_group_1"].tolist() == [3.7, 3.69] and isinstance(rows["t"], np.ndarray)
    p.write_text("t,v_group_1,i_pack_a\n0,3.7,-25\n0.1,3.69\n0.2,3.68,-25\n", encoding="utf-8")
    assert adapters.read_live(tmp_path)["t"].tolist() == [0.0, 0.2]              # a row with a value missing is left out
    p.write_text("t,v_group_1,i_pack_a\n0,3.7,x\n", encoding="utf-8")
    assert adapters.read_live(tmp_path) is None                                  # no number: nothing to show, no error


def test_a_stop_request_is_an_empty_file_and_a_new_run_removes_the_old_one(tmp_path):
    p = adapters.request_stop(tmp_path / "RUN-1")
    assert p == tmp_path / "RUN-1" / STOP_REQUEST and p.read_bytes() == b""
    p.write_text("5", encoding="ascii")
    assert adapters.request_stop(tmp_path / "RUN-1").read_text(encoding="ascii") == "5"      # asked once: left as it is
    (tmp_path / "RUN-1" / LIVE_CSV).write_text("t\n0\n", encoding="utf-8")
    clear_live_files(tmp_path / "RUN-1")
    assert not p.exists() and not (tmp_path / "RUN-1" / LIVE_CSV).exists()
    clear_live_files(tmp_path / "RUN-1")                                         # nothing to remove is no error


# ----------------------------------------------------------------------------------------------- the batch adapter
class _Matlab:
    """Stand-in for the matlab -batch process: it 'runs' until the stop request appears (or at once without one to wait
    for), then writes result.json and ends."""

    def __init__(self, out_dir: Path, wait_for_stop: bool):
        self.out_dir, self.wait_for_stop, self.polls, self.cmd = out_dir, wait_for_stop, 0, None

    def popen(self, args, **kw):
        self.cmd = args[-1]
        return self

    def poll(self):
        self.polls += 1
        if self.wait_for_stop and not (self.out_dir / STOP_REQUEST).exists() and self.polls < 50:
            return None
        (self.out_dir / "result.json").write_text(json.dumps({"engine_status": "ok", "polls": self.polls}), encoding="utf-8")
        return 0


def _batch(tmp_path, monkeypatch, *, wait_for_stop: bool, **kw):
    out = tmp_path / "RUN"
    out.mkdir()
    (out / STOP_REQUEST).write_text("", encoding="ascii")                        # of an earlier run of this folder
    (out / LIVE_CSV).write_text("t\n0\n", encoding="utf-8")
    fake = _Matlab(out, wait_for_stop)
    monkeypatch.setattr(batch, "matlab_exe", lambda: Path("matlab.exe"))
    monkeypatch.setattr(batch.subprocess, "Popen", fake.popen)
    monkeypatch.setattr(batch.time, "sleep", lambda s: None)
    job = tmp_path / "job.json"
    job.write_text("{}", encoding="utf-8")
    result = batch.run_job_batch(job, out, **kw)
    return fake, out, result


def test_the_batch_adapter_hands_the_options_to_run_job_and_writes_the_stop_request(tmp_path, monkeypatch):
    stop = threading.Event()
    stop.set()
    fake, out, result = _batch(tmp_path, monkeypatch, wait_for_stop=True, live={"chunk_s": 1, "pace": 4}, stop=stop)
    assert result["engine_status"] == "ok" and result["matlab_exit"] == 0
    assert f"bms_engine.run_job('{(tmp_path / 'job.json').resolve().as_posix()}', '{out.resolve().as_posix()}', " \
           "struct('chunk_s', 1.0, 'pace', 4.0));" in fake.cmd
    assert (out / STOP_REQUEST).exists() and not (out / LIVE_CSV).exists()       # the old rows are gone, the request is new
    assert result["polls"] == 2, "the request is written in the first pass of the loop, the process ends in the second"


def test_without_the_options_the_batch_adapter_runs_the_job_as_before(tmp_path, monkeypatch):
    stop = threading.Event()
    stop.set()                                                                   # a stop without a run in pieces does nothing
    fake, out, result = _batch(tmp_path, monkeypatch, wait_for_stop=False, stop=stop)
    assert result["engine_status"] == "ok"
    assert f"r = bms_engine.run_job('{(tmp_path / 'job.json').resolve().as_posix()}', '{out.resolve().as_posix()}'); " in fake.cmd
    assert "struct(" not in fake.cmd and not (out / STOP_REQUEST).exists()


def test_a_run_in_pieces_that_nobody_stops_ends_by_itself(tmp_path, monkeypatch):
    fake, out, result = _batch(tmp_path, monkeypatch, wait_for_stop=False, live=True, stop=threading.Event())
    assert result["engine_status"] == "ok" and "struct('chunk_s', 2.0, 'pace', 0.0)" in fake.cmd
    assert not (out / STOP_REQUEST).exists()


def test_wrong_options_are_refused_before_matlab_starts(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(batch, "matlab_exe", lambda: Path("matlab.exe"))
    monkeypatch.setattr(batch.subprocess, "Popen", lambda *a, **k: started.append(a))
    with pytest.raises(ValueError, match="longer than 0"):
        batch.run_job_batch(tmp_path / "job.json", tmp_path / "RUN", live={"chunk_s": 0})
    assert started == []


# ----------------------------------------------------------------------------------------------- run_tier_b
def _recorded_engine(state: dict, *, live: dict | None, stop_time_s: float | None = None):
    def fake_batch(job_file, out_dir, **kw):
        state["kw"] = kw
        state["job"] = _json(Path(job_file))
        out = Path(out_dir)
        for name in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(RECORDED / name, out / name)
        result = _json(out / "result.json")
        if live is not None:
            result["live"] = live
        if stop_time_s is not None:
            result["stop_time_s"] = stop_time_s
        return result
    return fake_batch


def test_a_run_ended_on_request_is_recorded_as_the_scenario_with_its_stop_time_there(tmp_path, rs, monkeypatch):
    request = load_request("square", level_a=8.0, frequency_hz=0.5, stop_time_s=3600.0, ts_s=rs.ts_s)
    spec = load_scenario("SCN-LOAD-SQUARE-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", request=request,
                         stop_time_s=3600.0, shape="square")
    spec.pack = _json(RECORDED / "job.json")["pack"]
    state: dict = {}
    live = {"chunk_s": 2, "pace": 0, "pieces": 6, "stop_time_requested_s": 3600, "stopped_on_request": True}
    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", _recorded_engine(state, live=live, stop_time_s=12.0))
    stop = threading.Event()
    out = tmp_path / "RUN-L"
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=out, live={"chunk_s": 2}, stop=stop, coverage=False)
    assert state["kw"]["live"] == {"chunk_s": 2} and state["kw"]["stop"] is stop
    assert state["job"]["stimulus"]["stop_time_s"] == 3600.0                     # the job as it was handed to the engine
    cut = stopped_at(spec, 12.0)
    assert rec["engine"]["engine_status"] == "ok" and rec["engine"]["live"] == live and ended_on_request(rec["engine"]) == 12.0
    assert rec["scenario"]["sha256"] == cut.sha256() != spec.sha256()
    assert rec["scenario"]["stimulus"]["stop_time_s"] == 12.0
    assert rec["scenario"]["stimulus"]["request"]["t"] == [float(k) for k in range(13)]
    job = _json(out / "job.json")
    assert job == {**scenario_to_job(cut, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)}
    assert job["stimulus"]["stop_time_s"] == 12.0 and max(job["stimulus"]["request"]["t"]) == 12.0
    assert rec["results"]["applicability"]["conditions"] is not None and rec["results"]["verdict"] in ("PASS", "FAIL", "INCONCLUSIVE")
    assert _json(out / "run_record.json")["scenario"]["stimulus"]["stop_time_s"] == 12.0
    schema = _json(ROOT / "contracts" / "result_json" / "1" / "result.schema.json")
    result = {k: v for k, v in rec["engine"].items() if k in _json(RECORDED / "result.json") or k == "live"}
    assert [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(result)] == []


def test_a_run_in_pieces_that_ran_to_its_end_is_recorded_as_every_other_run(tmp_path, rs, monkeypatch):
    spec = ScenarioSpec.load(SCENARIO)
    state: dict = {}
    live = {"chunk_s": 2, "pace": 0, "pieces": 6, "stop_time_requested_s": 12, "stopped_on_request": False}
    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", _recorded_engine(state, live=live))
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-F", live=True, coverage=True)
    assert state["kw"]["live"] is True and state["kw"]["stop"] is None and ended_on_request(rec["engine"]) is None
    assert rec["scenario"]["sha256"] == spec.sha256()
    assert (tmp_path / "RUN-F" / "job.json").read_text(encoding="utf-8") == (RECORDED / "job.json").read_text(encoding="utf-8")


def test_without_live_the_adapter_is_called_as_before(tmp_path, rs, monkeypatch):
    spec = ScenarioSpec.load(SCENARIO)
    seen = {}

    def strict(job_file, out_dir, *, timeout_s, cancel):                         # the adapter's old signature, nothing more
        seen["called"] = True
        for name in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(RECORDED / name, Path(out_dir) / name)
        return _json(Path(out_dir) / "result.json")

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", strict)
    for live in (None, False):
        rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / f"RUN-{live}", live=live, stop=threading.Event())
        assert seen.pop("called") and rec["engine"]["engine_status"] == "ok" and "live" not in rec["engine"]


@pytest.mark.parametrize("engine, want", [
    ({"live": {"stopped_on_request": True}, "stop_time_s": 7}, 7.0),
    ({"live": {"stopped_on_request": 1}, "stop_time_s": 7.5}, 7.5),
    ({"live": {"stopped_on_request": False}, "stop_time_s": 7}, None),
    ({"live": {"stopped_on_request": True}}, None),
    ({"live": "yes", "stop_time_s": 7}, None), ({"stop_time_s": 7}, None), ({}, None), (None, None),
])
def test_only_a_stop_request_makes_a_run_an_ended_one(engine, want):
    assert ended_on_request(engine) == want
