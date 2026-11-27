"""The charger in the job contract, in the writer of a job, in the conditions of a run, and the engine that is not
started for it (job/1 ``stimulus.charger``, addition of 2026-11-24; docs/charger_model.md).

* the job schema takes the key and refuses what the writer refuses;
* ``scenario_to_job`` writes it checked and in one form, only when the scenario declares it, and refuses a charger it
  cannot use, a charger outside the mode ``plant`` and a charger together with ``pack.regeneration``;
* the judge records the declaration with the conditions of the run and reads nothing else from it;
* the MATLAB engine does not model the charger, so a run with one and an adapter other than ``python`` ends before
  an adapter is chosen, with a sentence that names ``--adapter python``;
* result.json takes ``kernel.charger`` and refuses another key in it.

No engine runs here: the adapters are replaced by functions that fail the test when they are called.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from bms_core.oracle.applicability import DECLARED_KEYS, charger_of, tier_b_conditions
from bms_core.oracle.charger import GROUP_VOLTAGE_MAX_V, charger_setting
from bms_core.requirements import load_requirement_set
from bms_core.scenarios import ScenarioSpec, charge_scenario
from bms_core.tier_b import CHARGER_ENGINE, engine_refusal, run_tier_b, scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "contracts"
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCENARIO = ROOT / "scenarios" / "examples" / "SCN-COV-CL-301.yaml"
RECORDED = ROOT / "tests" / "fixtures" / "closed_loop_baseline" / "runb" / "RUN-20261110-0001"
NATIVE = ROOT / "dut" / "dut_v2_example.json"
PARAMS = ROOT / "dut" / "dut_params_v2.json"
FACTS = {"model": "cc_cv_per_tick", "group_voltage_v": 4.2, "voltage_v": 12.6, "cutoff_a": None,
         "ticks": {"current_limited": 10, "voltage_limited": 5, "stopped": 0, "charge_fet_off": 1},
         "first_voltage_limited_s": 1.1, "stopped_at_s": []}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _errors(schema_rel: str, instance) -> list[str]:
    schema = _json(CONTRACTS / schema_rel)
    return [e.message for e in jsonschema.Draft202012Validator(schema).iter_errors(instance)]


@pytest.fixture(scope="module")
def rs():
    return load_requirement_set(M50T)


def _with_charger(charger, **stimulus) -> ScenarioSpec:
    spec = ScenarioSpec.load(SCENARIO)
    spec.stimulus = {**spec.stimulus, "charger": charger, **stimulus}
    return spec


# ----------------------------------------------------------------------------- the schema
def test_the_job_schema_takes_the_charger_and_refuses_what_the_writer_refuses():
    job = _json(RECORDED / "job.json")
    assert "charger" not in job["stimulus"] and _errors("job/1/job.schema.json", job) == []
    for charger in ({"group_voltage_v": 4.2}, {"group_voltage_v": 3.65, "cutoff_a": 0.0}, {"group_voltage_v": 10, "cutoff_a": 1.5}):
        assert _errors("job/1/job.schema.json", {**job, "stimulus": {**job["stimulus"], "charger": charger}}) == [], charger
    for bad in ({}, {"cutoff_a": 1.0}, {"group_voltage_v": 0}, {"group_voltage_v": -4.2}, {"group_voltage_v": 16.8},
                {"group_voltage_v": "4.2"}, {"group_voltage_v": 4.2, "cutoff_a": -1}, {"group_voltage_v": 4.2, "voltage_v": 16.8},
                4.2, [4.2]):
        assert _errors("job/1/job.schema.json", {**job, "stimulus": {**job["stimulus"], "charger": bad}}), bad
    # a charger gives the requested current of the pack: not in a synthetic run
    synthetic = {"ts_s": 0.1, "stop_time_s": 1.0, "mode": "synthetic",
                 "synthetic": {"t": [0.0], "vmax": [3.7], "vmin": [3.7], "i": [0.0], "temp": [25.0]}}
    assert _errors("job/1/job.schema.json", {**job, "stimulus": synthetic}) == []
    assert _errors("job/1/job.schema.json", {**job, "stimulus": {**synthetic, "charger": {"group_voltage_v": 4.2}}})
    # a charger stops by itself; pack.regeneration declares a source that does not: one of them at most
    regenerating = {**job["pack"], "regeneration": {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}}
    assert _errors("job/1/job.schema.json", {**job, "pack": regenerating}) == []
    both = {**job, "pack": regenerating, "stimulus": {**job["stimulus"], "charger": {"group_voltage_v": 4.2}}}
    assert _errors("job/1/job.schema.json", both)


def test_the_result_schema_takes_the_facts_of_the_charger_and_refuses_another_key():
    kernel = {"name": "bms_pyengine", "version": "0.1.0", "sources_sha256": "0" * 64, "noise": [], "heat_losses": None,
              "dut_dll": {"path": "build/pyengine/0123456789abcdef/bms_dut_v2.dll", "sha256": "1" * 64, "toolchain": "msvc"}}
    result = {**_json(RECORDED / "result.json"), "kernel": kernel}
    assert _errors("result_json/1/result.schema.json", result) == []
    with_facts = {**result, "kernel": {**result["kernel"], "charger": FACTS}}
    assert _errors("result_json/1/result.schema.json", with_facts) == []
    stopped = {**FACTS, "cutoff_a": 0.5, "stopped_at_s": [12.3], "first_voltage_limited_s": None}
    assert _errors("result_json/1/result.schema.json", {**result, "kernel": {**result["kernel"], "charger": stopped}}) == []
    for bad in ({**FACTS, "extra": 1}, {k: v for k, v in FACTS.items() if k != "ticks"}, {**FACTS, "model": "ideal"},
                {**FACTS, "ticks": {**FACTS["ticks"], "current_limited": -1}}, {**FACTS, "cutoff_a": -0.5}):
        assert _errors("result_json/1/result.schema.json", {**result, "kernel": {**result["kernel"], "charger": bad}}), bad


# ----------------------------------------------------------------------------- the writer
def test_the_writer_puts_the_charger_into_the_job_in_one_form(rs):
    plain = scenario_to_job(ScenarioSpec.load(SCENARIO), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False)
    assert "charger" not in plain["stimulus"]
    job = scenario_to_job(_with_charger({"group_voltage_v": 4, "cutoff_a": 1}), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s,
                          coverage=False)
    assert job["stimulus"]["charger"] == {"group_voltage_v": 4.0, "cutoff_a": 1.0}
    assert all(isinstance(v, float) for v in job["stimulus"]["charger"].values())
    assert _errors("job/1/job.schema.json", job) == []
    # everything else is the job of the scenario without a charger
    assert {k: v for k, v in job["stimulus"].items() if k != "charger"} == plain["stimulus"]
    assert {k: v for k, v in job.items() if k != "stimulus"} == {k: v for k, v in plain.items() if k != "stimulus"}
    without_cutoff = scenario_to_job(_with_charger({"group_voltage_v": 4.2}), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    assert without_cutoff["stimulus"]["charger"] == {"group_voltage_v": 4.2}
    # a key without a value declares nothing: the job of the scenario without the key
    assert scenario_to_job(_with_charger(None), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s, coverage=False) == plain


@pytest.mark.parametrize("charger, why", [
    ({}, "needs group_voltage_v"),
    ({"group_voltage_v": 0}, "above 0"),
    ({"group_voltage_v": 16.8}, "voltage of one series group"),
    ({"group_voltage_v": True}, "above 0"),
    ({"group_voltage_v": "4.2"}, "above 0"),
    ({"group_voltage_v": 4.2, "cutoff_a": -0.5}, "cutoff_a"),
    ({"group_voltage_v": 4.2, "pack_voltage_v": 16.8}, "names pack_voltage_v"),
    (4.2, "must be a map"),
])
def test_the_writer_refuses_a_charger_it_cannot_use(rs, charger, why):
    with pytest.raises(ValueError, match=why) as e:
        scenario_to_job(_with_charger(charger), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    assert str(e.value).startswith("SCN-COV-CL-301: stimulus.charger")


def test_the_writer_refuses_a_charger_outside_plant_mode_and_together_with_regeneration(rs):
    synthetic = {"mode": "synthetic", "synthetic": {"t": [0.0], "vmax": [3.7], "vmin": [3.7], "i": [0.0], "temp": [25.0]}}
    with pytest.raises(ValueError, match="stimulus.charger needs the mode 'plant'"):
        scenario_to_job(_with_charger({"group_voltage_v": 4.2}, **synthetic), _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    spec = _with_charger({"group_voltage_v": 4.2})
    spec.pack = {**spec.pack, "regeneration": {"bus_capacitance_f": 0.001, "max_fet_voltage_v": 40.0}}
    with pytest.raises(ValueError, match="stimulus.charger and pack.regeneration are both declared"):
        scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)
    spec.stimulus.pop("charger")                          # either of them alone is a job
    assert scenario_to_job(spec, _json(NATIVE), _json(PARAMS), ts_s=rs.ts_s)["pack"]["regeneration"]


# ----------------------------------------------------------------------------- the conditions of the run
def test_the_conditions_record_the_declared_charger_and_nothing_else_changes():
    pack = {"ns": 3, "np": 4, "temperature_c": 25.0, "initial_soc": 0.5}
    stim = {"mode": "plant", "ts_s": 0.1, "stop_time_s": 10.0, "request": {"t": [0.0], "i_a": [8.0]}}
    plain = tier_b_conditions(pack, stim)
    assert plain.charger is None and charger_of(plain) is None and "charger" not in plain.to_dict()
    cond = tier_b_conditions(pack, {**stim, "charger": {"group_voltage_v": 4.2, "cutoff_a": 0.5}})
    assert cond.charger == charger_of(cond) == {"group_voltage_v": 4.2, "cutoff_a": 0.5}
    assert cond.source["charger"] == "job.json stimulus.charger" and "charger" in DECLARED_KEYS
    # the request stays the request: the current setting of the charger is what the applicability compares
    assert cond.current_a == plain.current_a == [8.0] and cond.current_schedule == plain.current_schedule
    assert {k: v for k, v in cond.to_dict().items() if k not in ("charger", "source")} == \
           {k: v for k, v in plain.to_dict().items() if k != "source"}
    # a declaration that cannot be read is recorded as not declared with the reason, never raised
    odd = tier_b_conditions(pack, {**stim, "charger": {"group_voltage_v": 16.8}})
    assert odd.charger is None and odd.not_declared["charger"].startswith("not read: charger.group_voltage_v")
    # a synthetic run has no requested current and so no charger
    synthetic = tier_b_conditions(pack, {"mode": "synthetic", "charger": {"group_voltage_v": 4.2}})
    assert synthetic.charger is None


def test_the_reader_of_the_declaration():
    assert charger_setting(None) is None
    assert charger_setting({"group_voltage_v": 4, "cutoff_a": None}) == {"group_voltage_v": 4.0}
    assert charger_setting({"group_voltage_v": GROUP_VOLTAGE_MAX_V, "cutoff_a": 0}) == {"group_voltage_v": 10.0, "cutoff_a": 0.0}
    for bad in ({"group_voltage_v": GROUP_VOLTAGE_MAX_V + 0.001}, {"group_voltage_v": float("inf")}, {"cutoff_a": 1.0},
                {"group_voltage_v": 4.2, "cutoff_a": float("nan")}, [], "4.2"):
        with pytest.raises(ValueError, match="^charger"):
            charger_setting(bad)


# ----------------------------------------------------------------------------- the engine that does not model it
def test_only_the_python_engine_is_given_a_job_with_a_charger():
    job = _json(RECORDED / "job.json")
    with_charger = {**job, "stimulus": {**job["stimulus"], "charger": {"group_voltage_v": 4.2}}}
    for adapter in ("auto", "batch", "engine", "python"):
        assert engine_refusal(job, adapter) is None
    assert engine_refusal(with_charger, "python") is None and engine_refusal(None, "auto") is None
    for adapter in ("auto", "batch", "engine", "matlab"):
        refused = engine_refusal(with_charger, adapter)
        assert refused == {"engine_status": "error", "error": CHARGER_ENGINE, "error_class": "engine_error",
                           "error_reason": CHARGER_ENGINE, "error_identifier": "bms_core:chargerNeedsPythonEngine"}
    assert "--adapter python" in CHARGER_ENGINE and "stimulus.charger" in CHARGER_ENGINE


@pytest.mark.parametrize("adapter", ["auto", "batch", "engine"])
def test_a_run_with_a_charger_does_not_start_the_matlab_engine(tmp_path, rs, monkeypatch, adapter):
    import bms_core.adapters as adapters

    def never(*a, **kw):
        raise AssertionError("no adapter may be chosen and no engine started for a job the engine does not model")

    for name in ("choose_adapter", "run_job_batch", "run_job_engine"):
        monkeypatch.setattr(adapters, name, never)
    spec = charge_scenario("SCN-CHARGE-NEEDS-PYTHON-01", verifies=["REQ-COV-TRIP-01"], expect="no_trip", current_a=4.0,
                           stop_time_s=5.0, ts_s=rs.ts_s, group_voltage_v=4.2)
    rec = run_tier_b(spec, rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False, host_check=False,
                     adapter=adapter)
    checks = [(c["check_id"], c["req_id"], c["verdict"], c["reason_code"]) for c in rec["results"]["checks"]]
    assert checks == [("CHK-ENGINE", "REQ-COV-TRIP-01", "INCONCLUSIVE", "SIMULATION_ERROR")]
    assert rec["results"]["checks"][0]["reason"] == CHARGER_ENGINE and rec["results"]["verdict"] == "INCONCLUSIVE"
    assert rec["engine"]["engine_status"] == "error" and rec["engine"]["error_identifier"] == "bms_core:chargerNeedsPythonEngine"
    assert rec["harness"]["adapter"] is None and rec["dut"]["problem"] is None
    # the job was written, with the charger, and the conditions of the run carry it
    assert _json(tmp_path / "RUN" / "job.json")["stimulus"]["charger"] == {"group_voltage_v": 4.2}
    assert rec["results"]["applicability"]["conditions"]["charger"] == {"group_voltage_v": 4.2}
    assert not (tmp_path / "RUN" / "signals.csv").exists() and (tmp_path / "RUN" / "run_record.json").is_file()


def test_a_run_without_a_charger_chooses_its_adapter_as_before(tmp_path, rs, monkeypatch):
    import bms_core.adapters as adapters
    asked = []
    monkeypatch.setattr(adapters, "choose_adapter", lambda a: asked.append(a) or "batch")
    monkeypatch.setattr(adapters, "run_job_batch", lambda job_file, out_dir, **kw: {"engine_status": "error", "error": "no MATLAB here"})
    rec = run_tier_b(ScenarioSpec.load(SCENARIO), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN", coverage=False,
                     host_check=False)
    assert asked == ["auto"] and rec["harness"]["adapter"] == "batch"
    assert rec["results"]["checks"][0]["reason"] == "no MATLAB here" and "charger" not in rec["results"]["applicability"]["conditions"]


def test_a_scenario_whose_charger_cannot_be_used_ends_before_any_engine(tmp_path, rs, monkeypatch):
    import bms_core.adapters as adapters

    def never(*a, **kw):
        raise AssertionError("the job cannot be built: nothing may run")

    for name in ("choose_adapter", "run_job_batch", "run_job_engine"):
        monkeypatch.setattr(adapters, name, never)
    rec = run_tier_b(_with_charger({"group_voltage_v": 16.8}), rs, _json(NATIVE), _json(PARAMS), out_dir=tmp_path / "RUN",
                     coverage=False, host_check=False, adapter="python")
    check = rec["results"]["checks"][0]
    assert (check["check_id"], check["reason_code"], check["verdict"]) == ("CHK-SCENARIO", "SCENARIO_INVALID", "INCONCLUSIVE")
    assert "stimulus.charger.group_voltage_v" in check["reason"] and "voltage of one series group" in check["reason"]
    assert rec["engine"]["engine_status"] == "not_run" and not (tmp_path / "RUN" / "job.json").exists()
