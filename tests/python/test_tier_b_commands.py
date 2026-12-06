"""Commands and reports of a DUT in the closed loop: the Python side.

A Tier B scenario gives commands from outside the pack through ``stimulus.commands``; the job carries the schedule and
names the command and report entries the sources define. The engine (engine/+bms_engine/build_harness.m, run_job.m;
engine/tests/test_dut_commands.m) hands the DUT the command values of every tick before its step, asks for its report
after it, and writes commands.csv and report.csv. Expectations here:

* MATLAB and Python name the same sixteen commands, defaults and report values;
* the schedule of a scenario is checked and written into the job; a job without one keeps the form it had;
* the job names the command and report entries only when an ok host build defines them;
* a closed-loop run that gave its DUT a command is judged on the part before it, DUT log and plant log alike, and one
  CHK-COMMAND-RESPONSE INCONCLUSIVE says so; a DUT without the command entry is judged over the whole run;
  CHK-BODY-DIODE and CHK-REFUSED-CHARGE judge the whole run in either case (since 2026-12-05: test_body_diode.py,
  test_refused_charge.py);
* the run record names commands.csv and report.csv only when the engine wrote them;
* the job and result contracts accept the new keys and refuse a wrong name.

The engine is replaced by a fake adapter that copies a recorded run folder, so no MATLAB is needed. The host compile
check needs MSVC x64; without it those tests are skipped.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from bms_core import dut_build as db
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import job_commands, optional_dut_entries, run_command_onset, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIO = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
EXAMPLE_SCENARIO = ROOT / "dut" / "examples" / "gauge_host_smbus" / "scenarios" / "SCN-EXAMPLE-CL-SHUTDOWN-REQUEST-01.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
SMBUS = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
SLOTS_M = ROOT / "engine" / "+bms_engine" / "dut_command_slots.m"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
SHUTDOWN_AT_8_S = {"t": [0.0, 8.0], "values": {"shutdown_request": [0, 1]}}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _with_commands(schedule) -> ScenarioSpec:
    spec = ScenarioSpec.load(SCENARIO)
    spec.stimulus = {**spec.stimulus, "commands": schedule}
    return spec


def _held(schedule: dict, name: str, default: float, times: list[float]) -> list[float]:
    """Zero-order hold of one command of a schedule on the tick times, as engine/+bms_engine/run_job.m:hold_profile."""
    if name not in schedule["values"]:
        return [default] * len(times)
    t, v = schedule["t"], schedule["values"][name]
    return [v[max([k for k, tk in enumerate(t) if tk <= x + 1e-12] or [0])] for x in times]


@pytest.fixture
def fake_engine(monkeypatch):
    """Replaces the MATLAB adapter: copies the recorded run of SCN-COV-CL-301 into the run folder and answers with its
    result.json. For a job that names the command entry it writes commands.csv from the job's schedule, and for one
    that names the report entry a report.csv, both as run_job.m does (CRLF, NaN). ``state["jobs"]`` collects the jobs."""
    import bms_core.adapters as adapters

    state = {"jobs": []}

    def fake_batch(job_file, out_dir, **kw):
        job = _json(Path(job_file))
        state["jobs"].append(job)
        out = Path(out_dir)
        for name in ("signals.csv", "plant.csv", "result.json"):
            shutil.copyfile(RECORDED / name, out / name)
        result = _json(out / "result.json")
        for key in ("reset_entry", "telemetry_entry", "command_entry", "report_entry"):
            if key in job["dut"]:
                result["dut"][key] = job["dut"][key]
        times = [float(line.split(",")[0]) for line in (out / "signals.csv").read_text(encoding="utf-8").splitlines()[1:]]
        if "command_entry" in job["dut"]:
            schedule = job["stimulus"].get("commands") or {"t": [0.0], "values": {}}
            columns = [_held(schedule, name, float("nan") if default is None else default, times)
                       for name, default in zip(db.COMMAND_NAMES, db.COMMAND_DEFAULTS)]
            rows = [",".join([repr(t)] + ["NaN" if c[k] != c[k] else repr(float(c[k])) for c in columns]) for k, t in enumerate(times)]
            header = ",".join(["t"] + ["cmd_" + n for n in db.COMMAND_NAMES])
            (out / "commands.csv").write_text("\r\n".join([header, *rows]) + "\r\n", encoding="utf-8", newline="")
            result["artifacts"]["commands_csv"] = "commands.csv"
        if "report_entry" in job["dut"]:
            header = ",".join(["t"] + ["rpt_" + n for n in db.REPORT_NAMES])
            rows = [",".join([repr(t), "12.6", "3.888", "9.72", "19.44", str(k + 1), "0", "0"] + ["NaN"] * 9) for k, t in enumerate(times)]
            (out / "report.csv").write_text("\r\n".join([header, *rows]) + "\r\n", encoding="utf-8", newline="")
            result["artifacts"]["report_csv"] = "report.csv"
        return result

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    return state


# ----------------------------------------------------------------------------- MATLAB and Python agree
def test_matlab_and_python_name_the_same_commands_defaults_and_report_values():
    text = SLOTS_M.read_text(encoding="utf-8")

    def strings(field: str) -> list[str]:
        block = re.search(rf"c\.{field} = \[(.*?)\];", text, flags=re.S).group(1)
        return re.findall(r'"([a-z0-9_]+)"', block)

    assert tuple(strings("names")) == db.COMMAND_NAMES and tuple(strings("report_names")) == db.REPORT_NAMES
    none = float(re.search(r"c\.none = (-[0-9.e+]+);", text).group(1))
    assert none == -1.0e30
    tokens = [x.strip() for x in re.search(r"c\.defaults = \[(.*?)\];", text, flags=re.S).group(1).split(",")]
    assert [None if x == "c.none" else float(x) for x in tokens] == list(db.COMMAND_DEFAULTS)
    header = db.strip_c_comments((ROOT / "dut" / "interface" / "bms_dut_v2_command.h").read_text(encoding="utf-8"))
    assert float(re.search(r"#define\s+BMS_DUT_V2_CMD_NONE\s+\(([^)]+)f\)", header).group(1)) == none


# ----------------------------------------------------------------------------- the schedule of a scenario
def test_the_schedule_of_a_scenario_is_written_into_the_job(rs):
    spec = _with_commands({"t": [0, 3], "values": {"shutdown_request": [0, 1], "spare_10": [2, 2.5]}})
    job = scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert job["stimulus"]["commands"] == {"t": [0.0, 3.0], "values": {"shutdown_request": [0.0, 1.0], "spare_10": [2.0, 2.5]}}
    assert _errors("job/1/job.schema.json", job) == []
    # a scenario without a schedule, or with an empty one, gives the job it gave before
    plain = scenario_to_job(ScenarioSpec.load(SCENARIO), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True)
    assert json.dumps(plain, indent=2) == (RECORDED / "job.json").read_text(encoding="utf-8")
    for empty in ({}, None):
        assert scenario_to_job(_with_commands(empty), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True) == plain


@pytest.mark.parametrize("schedule, why", [
    ({"t": [0, 3], "values": {"shutdown": [0, 1]}}, "which is no command"),
    ({"t": [0, 3], "values": {"button": [1]}}, "one number per breakpoint"),
    ({"t": [3, 1], "values": {"button": [0, 1]}}, "ascending"),
    ({"t": [-1, 1], "values": {"button": [0, 1]}}, "not negative"),
    ({"t": [0, 3], "values": {}}, "needs a list 't' and a map 'values'"),
    ({"values": {"button": [0]}}, "needs a list 't' and a map 'values'"),
    ({"t": [0, "x"], "values": {"button": [0, 1]}}, "must hold numbers"),
    ({"t": [0, 1], "values": {"button": [0, "on"]}}, "must hold numbers"),
    ([[0, 1]], "needs a list 't' and a map 'values'"),
])
def test_a_schedule_the_closed_loop_cannot_give_is_refused(rs, tmp_path, fake_engine, schedule, why):
    with pytest.raises(ValueError, match=re.escape(why)):
        job_commands("SCN-X", schedule)
    rec = run_tier_b(_with_commands(schedule), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False)
    (check,) = rec["results"]["checks"]
    assert (check["check_id"], check["verdict"], check["reason_code"]) == ("CHK-SCENARIO", "INCONCLUSIVE", "SCENARIO_INVALID")
    assert why in check["reason"] and fake_engine["jobs"] == []                     # MATLAB was not started


def test_the_job_names_the_command_and_report_entries_of_an_ok_host_build():
    record = {"internal_state": {"reset_entry": None}, "telemetry": None,
              "command": {"entry": "bms_dut_command_v2", "values": list(db.COMMAND_NAMES)},
              "report": {"entry": "bms_dut_report_v2", "values": list(db.REPORT_NAMES)}}
    assert optional_dut_entries({"status": "ok", "record": record}) == {"command_entry": "bms_dut_command_v2",
                                                                        "report_entry": "bms_dut_report_v2"}
    assert optional_dut_entries({"status": "ok", "record": {**record, "report": None}}) == {"command_entry": "bms_dut_command_v2"}
    assert optional_dut_entries({"status": "build_failed", "record": record}) == {}
    assert optional_dut_entries({"status": "ok", "record": {"internal_state": {"reset_entry": None}}}) == {}    # an older record


# ----------------------------------------------------------------------------- judging and the run record
def _checks(rec: dict) -> list[tuple]:
    return [(c["check_id"], c["req_id"], c["verdict"], c["reason_code"]) for c in rec["results"]["checks"]]


@needs_msvc
def test_a_closed_loop_run_with_a_command_is_judged_on_the_part_before_it(tmp_path, rs, fake_engine):
    """The recorded run trips over-voltage at tick 49 and cuts the current one tick later; the request comes at 8.0 s."""
    plain = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN-P", coverage=False)
    rec = run_tier_b(_with_commands(SHUTDOWN_AT_8_S), rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN-C", coverage=False)
    job = _json(tmp_path / "RUN-C" / "job.json")
    assert job["dut"]["command_entry"] == "bms_dut_command_v2" and job["dut"]["report_entry"] == "bms_dut_report_v2"
    assert job["stimulus"]["commands"] == {"t": [0.0, 8.0], "values": {"shutdown_request": [0.0, 1.0]}}
    assert _errors("job/1/job.schema.json", job) == [] and _errors("result_json/1/result.schema.json", rec["engine"]) == []
    assert rec["artifacts"]["commands_csv"] == "commands.csv" and rec["artifacts"]["report_csv"] == "report.csv"
    assert run_command_onset(tmp_path / "RUN-C") == (80, ["shutdown_request"]) and run_command_onset(tmp_path / "RUN-P") is None

    answer = [c for c in rec["results"]["checks"] if c["check_id"] == "CHK-COMMAND-RESPONSE"]
    assert len(answer) == 1 and (answer[0]["verdict"], answer[0]["reason_code"]) == ("INCONCLUSIVE", "REQ_UNDEFINED")
    assert answer[0]["req_id"] == "REQ-COV-TRIP-01,REQ-COV-SAFE-01"
    assert answer[0]["measured"] == {"first_command_tick": 80, "ticks_judged": 80, "ticks_recorded_only": 41,
                                     "commands": ["shutdown_request"]}
    # every other check is the one of the run without a command: trip, FETs and current cut-off lie before the request
    others = [c for c in _checks(rec) if c[0] != "CHK-COMMAND-RESPONSE"]
    assert others == _checks(plain) and ("CHK-TRIP-LATENCY", "REQ-COV-TRIP-01", "PASS", "OK") in others
    trace = next(c for c in rec["results"]["checks"] if c["check_id"] == "CHK-TRACE-REFMODEL")
    assert "80 defined ticks" in trace["reason"]
    assert "121 defined ticks" in next(c for c in plain["results"]["checks"] if c["check_id"] == "CHK-TRACE-REFMODEL")["reason"]
    assert rec["results"]["verdict"] == "INCONCLUSIVE" and "CHK-COMMAND-RESPONSE" not in [c[0] for c in _checks(plain)]
    assert plain["artifacts"]["commands_csv"] == "commands.csv"          # the DUT has the entry: the defaults are recorded


@needs_msvc
def test_a_command_before_the_trip_leaves_the_trip_unjudged(tmp_path, rs, fake_engine):
    """With the request at 2.0 s the 20 judged ticks hold no trip: the trip of tick 49 is recorded, not judged."""
    rec = run_tier_b(_with_commands({"t": [0, 2.0], "values": {"shutdown_request": [0, 1]}}), rs, _json(SMBUS), _json(PARAMS),
                     out_dir=tmp_path / "RUN-E", coverage=False)
    checks = {c["check_id"]: c for c in rec["results"]["checks"]}
    assert checks["CHK-COMMAND-RESPONSE"]["measured"]["first_command_tick"] == 20
    assert "CHK-TRIP-LATENCY" not in checks and checks["CHK-COND-REACHED"]["reason_code"] == "CONDITION_NEVER_MET"
    assert "20 defined ticks" in checks["CHK-TRACE-REFMODEL"]["reason"] and rec["results"]["verdict"] == "INCONCLUSIVE"


@needs_msvc
def test_a_command_in_the_first_tick_leaves_no_tick_to_judge(tmp_path, rs):
    """A charger that is there from the start is a command off its default in tick 0: nothing describes the answer, so
    no tick is judged. The run ends with its CHK-COMMAND-RESPONSE and an envelope that says the judged part holds no
    plant sample. Until 2026-11-24 the envelope of a stage with a validity map took the range of an empty array there,
    and the command ended with a traceback instead of a run record. Run with the Python engine (no MATLAB)."""
    from bms_core.scenarios import load_scenario
    spec = load_scenario("SCN-CHARGER-FROM-THE-START-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", shape="constant",
                         request={"t": [0.0], "i_a": [2.0]}, stop_time_s=3.0,
                         commands={"t": [0.0], "values": {"charger_present": [1.0]}})
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN-F", coverage=False, adapter="python")
    assert rec["engine"]["engine_status"] == "ok" and rec["harness"]["adapter"] == "python", rec["engine"].get("error")
    assert run_command_onset(tmp_path / "RUN-F") == (0, ["charger_present"])
    assert _checks(rec) == [("CHK-COMMAND-RESPONSE", "REQ-COV-TRIP-01", "INCONCLUSIVE", "REQ_UNDEFINED")]
    assert rec["results"]["checks"][0]["measured"] == {"first_command_tick": 0, "ticks_judged": 0, "ticks_recorded_only": 31,
                                                       "commands": ["charger_present"]}
    env = rec["results"]["plant_envelope"]
    assert rec["engine"]["cell_validity"]["map"], "the stage of this run must have a validity map (the case that failed)"
    assert env["status"] == "unknown" and "soc" not in env["measured"] and "c_rate" not in env["measured"]
    assert env["issues"] == ["the judged part of the run holds no plant sample: SOC and current not evaluated"]
    assert rec["results"]["verdict"] == "INCONCLUSIVE" and (tmp_path / "RUN-F" / "run_record.json").is_file()


def test_a_dut_without_the_command_entry_is_not_given_the_schedule(tmp_path, rs, fake_engine):
    plain = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-P", coverage=False)
    rec = run_tier_b(_with_commands(SHUTDOWN_AT_8_S), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-N", coverage=False)
    job = _json(tmp_path / "RUN-N" / "job.json")
    assert "command_entry" not in job["dut"] and job["stimulus"]["commands"]["values"] == {"shutdown_request": [0.0, 1.0]}
    assert not (tmp_path / "RUN-N" / "commands.csv").exists() and "commands_csv" not in rec["artifacts"]
    assert _checks(rec) == _checks(plain) and rec["results"]["verdict"] == plain["results"]["verdict"]     # judged over the whole run


def test_the_first_command_of_a_run_is_read_from_the_file_the_engine_wrote(tmp_path):
    header = ",".join(["t"] + ["cmd_" + n for n in db.COMMAND_NAMES])
    defaults = ["NaN" if d is None else repr(float(d)) for d in db.COMMAND_DEFAULTS]

    def write(rows: list[list[str]]) -> Path:
        (tmp_path / "commands.csv").write_text("\r\n".join([header] + [",".join([str(0.1 * k)] + r) for k, r in enumerate(rows)]) + "\r\n",
                                               encoding="utf-8", newline="")
        return tmp_path

    assert run_command_onset(tmp_path) is None                                   # no file: the DUT has no command entry
    assert run_command_onset(write([defaults] * 6)) is None                      # every command at its default
    off = list(defaults)
    off[db.COMMAND_NAMES.index("heartbeat")] = "0"
    spare = list(off)
    spare[db.COMMAND_NAMES.index("spare_12")] = "7.5"
    assert run_command_onset(write([defaults] * 4 + [off] * 2 + [spare] * 3)) == (4, ["heartbeat", "spare_12"])
    assert run_command_onset(write([spare])) == (0, ["heartbeat", "spare_12"])


def test_the_record_names_the_files_only_when_the_engine_wrote_them(tmp_path, rs, fake_engine):
    stale = tmp_path / "RUN-S"
    stale.mkdir()
    (stale / "report.csv").write_text("t\n", encoding="utf-8")                   # left in the folder, not named by the engine
    rec = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(NATIVE), _json(PARAMS), out_dir=stale, coverage=False)
    assert "report_csv" not in rec["artifacts"] and "commands_csv" not in rec["artifacts"]


# ----------------------------------------------------------------------------- contracts
def test_the_job_and_result_contracts_accept_the_new_keys_and_refuse_a_wrong_name():
    job = _json(RECORDED / "job.json")
    job["dut"].update(command_entry="bms_dut_command_v2", report_entry="bms_dut_report_v2")
    job["stimulus"]["commands"] = {"t": [0.0, 3.0], "values": {"shutdown_request": [0.0, 1.0]}}
    assert _errors("job/1/job.schema.json", job) == []
    for bad in ({"t": [0.0], "values": {"shutdown": [1.0]}}, {"t": [0.0], "values": {}}, {"values": {"button": [1.0]}},
                {"t": [0.0], "values": {"button": [1.0]}, "extra": 1}):
        assert _errors("job/1/job.schema.json", {**job, "stimulus": {**job["stimulus"], "commands": bad}}), bad
    assert _errors("job/1/job.schema.json", {**job, "dut": {**job["dut"], "command_entry": "system(1)"}})
    result = _json(RECORDED / "result.json")
    result["dut"].update(command_entry="bms_dut_command_v2", report_entry="bms_dut_report_v2")
    result["artifacts"].update(commands_csv="commands.csv", report_csv="report.csv")
    assert _errors("result_json/1/result.schema.json", result) == []
    assert _errors("result_json/1/result.schema.json", {**result, "artifacts": {**result["artifacts"], "commands_csv": "c.csv"}})
    assert _errors("result_json/1/result.schema.json", {**result, "dut": {**result["dut"], "report_entry": "a b"}})


def test_the_closed_loop_scenario_of_the_example_gives_a_job_with_a_schedule(rs):
    import yaml
    schema = _json(CONTRACTS / "scenario" / "1" / "scenario.schema.json")
    jsonschema.validators.validator_for(schema)(schema).validate(yaml.safe_load(EXAMPLE_SCENARIO.read_text(encoding="utf-8")))
    spec = ScenarioSpec.load(EXAMPLE_SCENARIO)
    assert (spec.id, spec.tier, spec.expect, spec.verifies) == (EXAMPLE_SCENARIO.stem, "B", "no_trip", ["REQ-OCD-TRIP-01"])
    job = scenario_to_job(spec, _json(SMBUS), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert job["stimulus"]["commands"] == {"t": [0.0, 3.0], "values": {"shutdown_request": [0.0, 1.0]}}
    assert job["stimulus"]["request"] == {"t": [0.0], "i_a": [-5.0]} and job["stimulus"]["stop_time_s"] == 6.0
    assert _errors("job/1/job.schema.json", job) == []
    assert _json(SMBUS)["sources"] == job["dut"]["sources"] and len(job["dut"]["sources"]) == 8
    assert np.isclose(job["pack"]["initial_soc"], 0.60)
