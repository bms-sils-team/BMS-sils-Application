"""The heat model of the pack between the scenario, the job and the engine (pack.thermal, addition of 2026-11-16).

bms_core/pack_thermal.py computes the numbers; these tests check the wiring around it without MATLAB (the MATLAB
side has its own test, engine/tests/test_pack_thermal.m). Expectations:

* a Tier B scenario without pack.thermal, or with the model "none", gives the job it gave before: no thermal key;
* a scenario with the heat model gives a job whose pack.thermal is the section of bms_core.pack_thermal for the Ns,
  the Np and the temperature of the job; the options do not reach the job as they were;
* options the pack cannot honour stop the job with one sentence that names the scenario and pack.thermal;
* the options of a scenario and the section of a job both follow the pack.thermal definition of the job schema, and
  the definition names every key the writer writes and every option;
* the engine reads no key of pack.thermal that the writer does not write;
* the variables a harness with heat paths has are the ones the plant-port contract lists (thermal_variables): the
  harness sets them as defaults, run_job sets them per job, and neither the defaults nor the per-job variables of a
  pack without heat paths name any of them;
* the plant.csv columns and the result.json keys of a run with the heat model are the ones the contracts list;
* a pack with one cell per group gets no heat path between groups, in the writer and in the engine.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

from bms_core import pack_thermal
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = ROOT / "scenarios" / "generated_b" / "REQSET-M50T-3S4P-V0" / "SCN-CL-OCC-STEP-01.yaml"
BUILD_HARNESS_M = ROOT / "engine" / "+bms_engine" / "build_harness.m"
RUN_JOB_M = ROOT / "engine" / "+bms_engine" / "run_job.m"
CONTRACTS = ROOT / "contracts"
OPTIONS = {"thermal_model": "lumped", "topology": "hexagonal", "cell_spacing_mm": 3.0, "cooling": "forced",
           "ambient_c": 40.0, "temperature_source": "pack_max"}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _job(pack_extra: dict | None = None) -> dict:
    spec = ScenarioSpec.load(SCENARIO)
    if pack_extra is not None:
        spec.pack = {**(spec.pack or {}), **pack_extra}
    return scenario_to_job(spec, _json(ROOT / "dut" / "dut_v2_example.json"), _json(ROOT / "dut" / "dut_params_v2.json"),
                           ts_s=0.1)


def _matlab_function(path: Path, name: str) -> str:
    """The text of one function of a MATLAB file: from its ``function`` line to the next one (or the end)."""
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"(?m)^function [^\n]*\b{re.escape(name)}\(", text)
    assert m, f"{path.name} has no function {name}"
    nxt = re.search(r"(?m)^function ", text[m.end():])
    return text[m.start(): m.end() + nxt.start()] if nxt else text[m.start():]


def _set_names(fn_text: str, call: str) -> set[str]:
    """Names set with ``call(<target>, "name", ...)`` or ``call(<target>, sprintf("name_%d", k), ...)`` (-> name_<k>)."""
    out = set(re.findall(rf'{call}\(\w+, "([A-Za-z0-9_]+)"', fn_text))
    out |= {p.replace("%d", "<k>") for p in re.findall(rf'{call}\(\w+, sprintf\("([A-Za-z0-9_%]+)"', fn_text)}
    return out


def _pack_schema() -> dict:
    schema = _json(CONTRACTS / "job" / "1" / "job.schema.json")
    return {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/pack"}


# ------------------------------------------------------------------------------------------- scenario -> job
def test_a_scenario_without_the_heat_model_gives_the_job_it_gave_before():
    plain = _job()
    assert "thermal" not in plain["pack"]
    assert _job({"thermal": {"thermal_model": "none", "topology": "hexagonal"}}) == plain
    assert _job({"thermal": {}}) == plain


def test_a_scenario_with_the_heat_model_gives_the_section_of_the_pack():
    plain, job = _job(), _job({"thermal": OPTIONS})
    pack = job["pack"]
    assert {k: v for k, v in pack.items() if k != "thermal"} == plain["pack"]
    assert {k: v for k, v in job.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    assert pack["thermal"] == pack_thermal.job_thermal_section(OPTIONS, pack["ns"], pack["np"], pack["temperature_c"])
    section = pack["thermal"]
    assert section["model"] == "lumped" and "thermal_model" not in section           # the section, not the options
    assert section["ambient_c"] == 40.0 and section["initial_temperature_c"] == pack["temperature_c"]
    assert section["temperature_source"] == "pack_max" and section["topology"] == "hexagonal"
    assert len(section["r_ambient_k_per_w"]) == pack["ns"] and all(len(r) == pack["np"] for r in section["r_ambient_k_per_w"])
    assert all(1 <= k < pack["ns"] and 1 <= a <= pack["np"] and 1 <= b <= pack["np"] for k, a, b in section["intergroup_paths"])
    assert json.loads(json.dumps(job)) == job


@pytest.mark.parametrize("options, words", [
    ({"thermal_model": "lumped", "topology": "round"}, "topology must be one of"),
    ({"thermal_model": "lumped", "cell_spacing_mm": -1}, "cell_spacing_mm must be a number from 0 to 50"),
    ({"thermal_model": "none", "temperature_source": "pack_max"}, "needs the thermal_model 'lumped'"),
    ({"thermal_model": "lumped", "fins": 4}, "unknown thermal option 'fins'"),
    ("lumped", "must be a map"),
])
def test_options_the_pack_cannot_honour_stop_the_job(options, words):
    with pytest.raises(ValueError) as e:
        _job({"thermal": options})
    assert str(e.value).startswith("SCN-CL-OCC-STEP-01: pack.thermal: ") and words in str(e.value)


def test_a_pack_with_one_cell_per_group_gets_no_path_between_groups():
    job = _job({"np": 1, "initial_soc": 0.5, "thermal": {"thermal_model": "lumped"}})
    assert job["pack"]["thermal"]["intergroup_paths"] == []
    assert pack_thermal.intergroup_paths(3, 1, "square", 2.0, 0.0105) == [[1, 1, 1], [2, 1, 1]]      # the layout has them
    harness = BUILD_HARNESS_M.read_text(encoding="utf-8")
    assert re.search(r"if np == 1\n(?:\s*%[^\n]*\n)*\s*paths = zeros\(0, 3\);", _matlab_function(BUILD_HARNESS_M, "thermal_structure"))
    assert "th.paths_ignored = size(th.paths, 1);" in _matlab_function(RUN_JOB_M, "thermal_of_job") and "InterCellH" in harness


# ------------------------------------------------------------------------------------------- the job contract
def test_options_and_section_follow_the_job_schema():
    sub = _pack_schema()
    job = _job({"thermal": OPTIONS})
    jsonschema.validate(job["pack"], sub)
    for options in (OPTIONS, {"thermal_model": "none"}, {**pack_thermal.OPTION_DEFAULTS, "thermal_model": "lumped"}, {}):
        jsonschema.validate({**_job()["pack"], "thermal": options}, sub)
    for bad in ({"thermal_model": "lumped", "fins": 4}, {"model": "finite_elements"}, {"topology": "round"},
                {"intergroup_paths": [[1, 1]]}, {"r_ambient_k_per_w": "large"}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({**_job()["pack"], "thermal": bad}, sub)


def test_the_schema_names_every_option_and_every_key_the_writer_writes():
    props = set(_json(CONTRACTS / "job" / "1" / "job.schema.json")["$defs"]["pack"]["properties"]["thermal"]["properties"])
    section = set(pack_thermal.job_thermal_section({"thermal_model": "lumped"}, 3, 4, 25.0))
    # the model "network" (addition of 2026-11-20): the section of a network file with its layout, and its file options
    network = set(pack_thermal.job_thermal_section(
        {"thermal_model": "network", "network_file": "tests/fixtures/pack_layout/3s4p_grid.thermal.json",
         "layout_file": "tests/fixtures/pack_layout/3s4p_grid.layout.json", "temperature_source": "sensor",
         "temperature_sensor": "t1"}, 3, 4, 25.0))                    # with a sensor of the layout: its keys too
    # sensors on chosen cells and the air over the run (2026-11-20), and the earlier one-cell form the engine still reads
    sensing = set(pack_thermal.job_thermal_section(
        {"thermal_model": "lumped", "temperature_source": "sensor", "sensor_cells": ["2-2"],
         "ambient_profile": {"t": [0, 60], "c": [40, 30]}}, 3, 4, 25.0))
    assert props == (section | network | sensing | set(pack_thermal.OPTION_DEFAULTS) | set(pack_thermal.NETWORK_OPTION_DEFAULTS)
                     | set(pack_thermal.SENSING_OPTION_DEFAULTS) | {"temperature_cell"})
    readme = (CONTRACTS / "job" / "1" / "README.md").read_text(encoding="utf-8")
    table = readme.split("### `pack.thermal`")[1].split("### Per-cell values")[0]
    assert set(re.findall(r"(?m)^\| `([a-z_0-9]+)` \| (?:scenario|job|both) \|", table)) == props


def test_the_engine_reads_no_key_the_writer_does_not_write():
    reader = _matlab_function(RUN_JOB_M, "thermal_of_job")
    read = set(re.findall(r'\bt\.([a-z_0-9]+)', reader)) | set(re.findall(r'(?:positive|isfield)\(t, "([a-z_0-9]+)"', reader))
    section = set(pack_thermal.job_thermal_section({"thermal_model": "lumped"}, 3, 4, 25.0))
    assert read and read <= section, sorted(read - section)
    assert {"model", "thermal_mass_j_per_k", "r_ambient_k_per_w", "r_intercell_k_per_w", "r_intergroup_k_per_w",
            "intergroup_paths", "ambient_c", "initial_temperature_c", "temperature_source"} <= read
    sources = re.search(r'\["stimulus", "pack_max", "pack_min", "sensor"\]', reader)              # "sensor": 2026-11-20
    assert sources and list(pack_thermal.TEMPERATURE_SOURCES) == ["stimulus", "pack_max", "pack_min", "sensor"]  # 1..4 in the model


# ------------------------------------------------------------------------------------------- the plant port
def test_thermal_variables_are_the_ones_the_harness_and_the_job_runner_set():
    names = yaml.safe_load((CONTRACTS / "plant_port" / "1.0" / "reserved_names.yaml").read_text(encoding="utf-8"))
    listed = set(names["thermal_variables"]["names"]) | set(names["thermal_variables"]["per_group"])
    defaults = _set_names(_matlab_function(BUILD_HARNESS_M, "assign_thermal_defaults"), "assignin")
    per_job = _set_names(_matlab_function(RUN_JOB_M, "set_heat_variables"), "sv")
    assert listed == defaults == per_job
    # a pack without heat paths has none of them: neither the defaults of every harness nor the variables of every job
    assert not listed & _set_names(_matlab_function(BUILD_HARNESS_M, "assign_defaults"), "assignin")
    assert not listed & _set_names(_matlab_function(RUN_JOB_M, "run_job"), "sv")
    assert not any(v.startswith(tuple(names["reserved_prefixes"])) for v in listed)       # pack variables, not loop variables
    assert "log_t_cells" in names["logged_signals"]
    assert 'log_signal(model, "T cells/1", "log_t_cells"' in _matlab_function(BUILD_HARNESS_M, "add_heat_paths")
    # the groups of the model take them as parameters only in the branch of a pack with heat paths
    model = _matlab_function(BUILD_HARNESS_M, "build_model")
    branch = model[model.index("    if th.on\n        temperature = {"):]
    branch, other = branch[:branch.index("    else\n")], branch[branch.index("    else\n"):]
    assert '"cell_thermal_mass"' in branch and 'sprintf("pack_r_amb_%d", k)' in branch and 'sprintf("pack_temp0_%d", k)' in branch
    assert '"SimulationTemperatureCell"' in other and "SimulationTemperatureCell" not in branch     # the fixed temperature
    assert model.count('"cell_thermal_mass"') == 1 and model.count('"SimulationTemperatureCell"') == 1


def test_the_harness_of_a_pack_without_heat_paths_keeps_its_name_and_signature():
    main = BUILD_HARNESS_M.read_text(encoding="utf-8").split("\nfunction ")[0]
    assert 'model = sprintf("bms_harness_%ds%dp_%s", ns, np, name_key);' in main and "name_key = id.key;" in main
    assert re.search(r"if th\.on\n\s*sig\.thermal = ", main) and re.search(r"if th\.on\n(?:\s*%[^\n]*\n)*\s*name_key = ", main)
    assert 'opts.Thermal struct = struct()' in main
    # the library of a pack with heat paths has a name of its own; engine/tests/test_pack_thermal.m checks both names
    # on built models (this file names no internal of the pack: tests/python/test_pack_boundary.py)


# ------------------------------------------------------------------------------------------- plant.csv and result.json
def test_the_plant_csv_columns_of_the_heat_model_are_the_listed_ones():
    columns = yaml.safe_load((CONTRACTS / "plant_csv" / "1" / "columns.yaml").read_text(encoding="utf-8"))
    listed = [c.get("pattern") or c["name"] for c in columns["with_heat_model"]]
    assert listed == ["temp_cell_<k>_<j>_c", "temp_amb_c"] and set(listed) <= set(columns["reserved"]["names_1_1"])
    writer = _matlab_function(RUN_JOB_M, "run_job")
    assert 'P.(sprintf("temp_cell_%d_%d_c", k, j))' in writer and "P.temp_amb_c = " in writer
    assert writer.index('P.(sprintf("temp_cell_%d_%d_c", k, j))') > writer.index("P.i_cmd_a = ")       # after the old columns
    assert writer.index("P.temp_amb_c = ") < writer.index('writetable(P, fullfile(out_dir, "plant.csv"));')


def test_the_result_keys_of_the_heat_model_are_the_listed_ones():
    schema = _json(CONTRACTS / "result_json" / "1" / "result.schema.json")["properties"]["pack_thermal"]
    writer = _matlab_function(RUN_JOB_M, "run_job")
    call = writer[writer.index("result.pack_thermal = struct("):]
    call = call[:call.index(";\n")]
    written = set(re.findall(r'"([a-z_0-9]+)", ', call)) - {"lumped"}        # "model", "lumped": a value, not a field
    assert written == set(schema["properties"]) == set(schema["required"])
    example = {"model": "lumped", "temperature_source": "pack_max", "ambient_c": 45, "initial_temperature_c": 45,
               "cell_temperature_min_c": 45.0, "cell_temperature_max_c": 56.2, "intergroup_paths": 8}
    jsonschema.validate(example, schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**example, "verdict": "PASS"}, schema)          # engine facts only
