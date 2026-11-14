"""The closed loop and the optional entries of the DUT interface (reset, telemetry): the Python side.

The job names the optional entries the sources define, read from the record of the host compile check. The engine
(engine/+bms_engine/run_job.m, build_harness.m; engine/tests/test_dut_optional_entries.m) then calls the reset entry
when the simulation starts and the telemetry entry after every step, and writes telemetry.csv. Expectations here:

* the job of a DUT without optional entries has the bytes it had before; the job of a DUT with them gets the keys
  ``reset_entry`` and ``telemetry_entry`` and follows the job contract;
* without an ok host compile check the job names no optional entry;
* the run record names telemetry.csv only when the engine wrote it, and the note about internal state says whether
  the engine called the reset entry;
* the job and result contracts accept the new optional keys and refuse a name that is no C identifier.

The engine is replaced by a fake adapter that copies a recorded run folder, so no MATLAB is needed. The host compile
check needs MSVC x64; without it those tests are skipped.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import pytest

from bms_core import dut_build as db
from bms_core.dut_build import closed_loop_note_where, internal_state_note
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import optional_dut_entries, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIO = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
SMBUS = ROOT / "dut" / "dut_gauge_host_smbus_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
HAVE_MSVC = db.find_vcvars()[0] is not None
needs_msvc = pytest.mark.skipif(not HAVE_MSVC, reason="MSVC x64 not found (vswhere / BMS_VCVARS64)")
BOTH = {"reset_entry": "bms_dut_reset_v2", "telemetry_entry": "bms_dut_telemetry_v2"}
# the SMBus example also defines the command and report entries (tests/python/test_tier_b_commands.py)
FOUR = {**BOTH, "command_entry": "bms_dut_command_v2", "report_entry": "bms_dut_report_v2"}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


@pytest.fixture
def fake_engine(monkeypatch):
    """Replaces the MATLAB adapter: copies the recorded run of SCN-COV-CL-301 into the run folder and answers with its
    result.json; with ``state["telemetry"]`` it also writes a telemetry.csv and names it, as run_job.m does for a job
    that names the telemetry entry. ``state["jobs"]`` collects the jobs it was given."""
    import bms_core.adapters as adapters

    state = {"telemetry": None, "jobs": []}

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
        wrote = state["telemetry"] if state["telemetry"] is not None else "telemetry_entry" in job["dut"]
        if wrote:
            ticks = (out / "signals.csv").read_text(encoding="utf-8").splitlines()[1:]
            header = "t,fw_max_group_voltage_v,fw_min_group_voltage_v,fw_pack_current_a,fw_temperature_c,fw_soc_pct,fw_status,fw_supply_hold,fw_spare"
            rows = [f"{line.split(',')[0]},4.2,4.1,8,25.05,96,0,1,{k + 1}" for k, line in enumerate(ticks)]
            (out / "telemetry.csv").write_text("\r\n".join([header, *rows]) + "\r\n", encoding="utf-8", newline="")
            result["artifacts"]["telemetry_csv"] = "telemetry.csv"
        return result

    monkeypatch.setattr(adapters, "choose_adapter", lambda a: "batch")
    monkeypatch.setattr(adapters, "run_job_batch", fake_batch)
    return state


# ----------------------------------------------------------------------------- which entries the job names
def test_the_optional_entries_come_from_the_record_of_an_ok_host_build():
    record = {"internal_state": {"analysed": True, "objects": [], "reset_entry": "bms_dut_reset_v2"},
              "telemetry": {"entry": "bms_dut_telemetry_v2", "values": []}}
    assert optional_dut_entries({"status": "ok", "record": record}) == BOTH
    assert optional_dut_entries({"status": "ok", "record": {**record, "telemetry": None}}) == {"reset_entry": "bms_dut_reset_v2"}
    assert optional_dut_entries({"status": "ok", "record": {"internal_state": {"reset_entry": None}, "telemetry": record["telemetry"]}}) == \
        {"telemetry_entry": "bms_dut_telemetry_v2"}
    # a record of an older builder has neither block; a DUT without the entries has empty ones
    assert optional_dut_entries({"status": "ok", "record": {}}) == {}
    assert optional_dut_entries({"status": "ok", "record": {"internal_state": {"reset_entry": None}, "telemetry": None}}) == {}
    # without an ok host build the closed loop runs the DUT as it did before
    for host_build in (None, {}, {"status": "skipped", "record": None}, {"status": "toolchain_missing", "record": None},
                       {"status": "build_failed", "record": record}, {"status": "ok", "record": None}):
        assert optional_dut_entries(host_build) == {}, host_build


def test_the_job_of_a_dut_without_optional_entries_keeps_its_bytes(tmp_path, rs, fake_engine):
    spec = ScenarioSpec.load(SCENARIO)
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-N", coverage=True)
    assert rec["engine"]["engine_status"] == "ok"
    written = (tmp_path / "RUN-N" / "job.json").read_text(encoding="utf-8")
    assert written == json.dumps(scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=True), indent=2)
    assert written == (RECORDED / "job.json").read_text(encoding="utf-8")            # the job recorded on 2026-11-10
    assert not set(BOTH) & set(_json(tmp_path / "RUN-N" / "job.json")["dut"])
    assert rec["artifacts"] == {"job": "job.json", "signals_csv": "signals.csv", "plant_csv": "plant.csv",
                                "engine_result": "result.json"}
    assert not (tmp_path / "RUN-N" / "telemetry.csv").exists()


@needs_msvc
def test_the_job_of_the_smbus_example_names_both_entries_and_the_record_names_the_telemetry(tmp_path, rs, fake_engine):
    spec = ScenarioSpec.load(SCENARIO)
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN-S", coverage=False)
    job = _json(tmp_path / "RUN-S" / "job.json")
    assert {k: job["dut"][k] for k in FOUR} == FOUR
    assert list(job["dut"]) == ["entry", "sources", "include_dirs", "params", "reset_entry", "telemetry_entry", "command_entry",
                                "report_entry"]
    assert fake_engine["jobs"] == [job] and _errors("job/1/job.schema.json", job) == []
    plain = scenario_to_job(spec, _json(SMBUS), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert {**job, "dut": {k: v for k, v in job["dut"].items() if k not in FOUR}} == plain   # nothing else differs
    assert rec["engine"]["engine_status"] == "ok" and rec["results"]["verdict"] in ("PASS", "INCONCLUSIVE")
    assert rec["artifacts"]["telemetry_csv"] == "telemetry.csv" and (tmp_path / "RUN-S" / "telemetry.csv").is_file()
    assert rec["engine"]["dut"]["reset_entry"] == "bms_dut_reset_v2"
    # the note of the result says that the engine called the reset entry
    state = rec["dut"]["host_build"]["record"]["internal_state"]
    assert closed_loop_note_where(rec) == "closed_loop_reset"
    assert "The closed loop called its reset entry bms_dut_reset_v2 when the simulation started." in \
        internal_state_note(state, where=closed_loop_note_where(rec))


@needs_msvc
def test_without_the_host_compile_check_the_job_names_no_optional_entry(tmp_path, rs, fake_engine):
    spec = ScenarioSpec.load(SCENARIO)
    rec = run_tier_b(spec, rs, _json(SMBUS), _json(PARAMS), out_dir=tmp_path / "RUN-H", coverage=False, host_check=False)
    job = _json(tmp_path / "RUN-H" / "job.json")
    assert not set(FOUR) & set(job["dut"])
    assert "telemetry_csv" not in rec["artifacts"] and closed_loop_note_where(rec) == "closed_loop"


def test_the_record_names_telemetry_csv_only_when_the_engine_wrote_it(tmp_path, rs, fake_engine):
    spec = ScenarioSpec.load(SCENARIO)
    fake_engine["telemetry"] = True                       # an engine that wrote the file for this job
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-T", coverage=False)
    assert rec["artifacts"]["telemetry_csv"] == "telemetry.csv"
    # a file left in the folder that the engine did not name is not an artifact of the run
    fake_engine["telemetry"] = False
    stale = tmp_path / "RUN-U"
    stale.mkdir()
    (stale / "telemetry.csv").write_text("t\n", encoding="utf-8")
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=stale, coverage=False)
    assert "telemetry_csv" not in rec["artifacts"]


def test_the_run_plot_of_a_closed_loop_run_reads_the_telemetry_matlab_wrote(tmp_path, rs, fake_engine, monkeypatch):
    """telemetry.csv as MATLAB writes it (CRLF line ends, whole numbers without a decimal point) is drawn like the one
    of the host runner."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from bms_core.report.render import plot_run

    labels: list[str] = []
    real_close = plt.close
    monkeypatch.setattr(plt, "close", lambda fig=None: (labels.extend(ln.get_label() for a in fig.axes for ln in a.get_lines()),
                                                        real_close(fig))[1])
    fake_engine["telemetry"] = True
    rec = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN-P", coverage=False)
    assert plot_run(tmp_path / "RUN-P", rec, None)
    for label in ("vmax as the firmware has it", "current as the firmware has it", "temperature as the firmware has it",
                  "state of charge as the firmware has it", "vmax [mV]"):
        assert label in labels, label


# ----------------------------------------------------------------------------- the contracts
def test_the_job_contract_accepts_the_optional_entries_and_refuses_other_names():
    job = _json(RECORDED / "job.json")
    assert _errors("job/1/job.schema.json", job) == []
    assert _errors("job/1/job.schema.json", {**job, "dut": {**job["dut"], **BOTH}}) == []
    assert _errors("job/1/job.schema.json", {**job, "dut": {**job["dut"], "reset_entry": "bms_dut_reset_v2(); x"}})
    assert _errors("job/1/job.schema.json", {**job, "dut": {**job["dut"], "telemetry_entry": ""}})
    assert _errors("job/1/job.schema.json", {**job, "dut": {**job["dut"], "telemetry": "bms_dut_telemetry_v2"}})   # no such key


def test_the_result_contract_accepts_the_optional_keys():
    result = _json(RECORDED / "result.json")
    assert _errors("result_json/1/result.schema.json", result) == []
    with_entries = {**result, "dut": {**result["dut"], **BOTH},
                    "artifacts": {**result["artifacts"], "telemetry_csv": "telemetry.csv"}}
    assert _errors("result_json/1/result.schema.json", with_entries) == []
    assert _errors("result_json/1/result.schema.json", {**result, "artifacts": {**result["artifacts"], "telemetry_csv": "t.csv"}})
    assert _errors("result_json/1/result.schema.json", {**result, "dut": {**result["dut"], "reset_entry": "1bad"}})


def test_the_engine_and_the_contract_name_the_same_telemetry_columns():
    """run_job.m writes the columns of contracts/signals_csv/1/telemetry_columns.yaml, in the order of the loader."""
    import re

    import yaml

    from bms_core.harness_a.dll_runner import TELEMETRY_COLUMNS
    run_job = (ROOT / "engine" / "+bms_engine" / "run_job.m").read_text(encoding="utf-8")
    block = re.search(r"tname = \[(.*?)\];", run_job, re.S).group(1)
    assert tuple(re.findall(r'"(fw_[a-z_]+)"', block)) == TELEMETRY_COLUMNS
    rules = yaml.safe_load((CONTRACTS / "signals_csv" / "1" / "telemetry_columns.yaml").read_text(encoding="utf-8"))
    assert rules["layouts"]["tier_b"]["columns"] == ["t", *TELEMETRY_COLUMNS] == rules["layouts"]["tier_a"]["columns"]
    harness = (ROOT / "engine" / "+bms_engine" / "build_harness.m").read_text(encoding="utf-8")
    assert 'tps.InputArguments(2).Size = "8";' in harness and "float values[8]" in harness     # eight values per tick
