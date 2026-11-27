"""The heat model "network" between the scenario, the job and the engine (addition of 2026-11-20): the numbers of a
thermal network file of the pack repository's layout editor (tests/fixtures/pack_layout: the files of the pack
repository at 4aade65, its command export_thermal_network.py).

bms_core/pack_thermal.py writes the section; these tests check it and the wiring around it without MATLAB (the
MATLAB side has its own test, engine/tests/test_heat_paths.m). Expectations:

* a scenario with the model "network" gives a job whose pack.thermal holds the numbers of the file as the file has
  them, the names and the SHA-256 of both files, the ambient and the start temperature of the pack, and follows the
  job schema; the layout options are not part of it, and the rest of the job is the job without the heat model;
* a file that cannot be read, that is for another pack, that does not belong to the layout named with it, or whose
  numbers do not give its reference stops the job with one sentence that names the scenario; the file options belong
  to the model "network" only;
* a job of the model "lumped" has none of the keys of the model "network";
* the engine reads no key of such a section that the writer does not write, and reads the paths and the plate;
* the harness takes the pairs and the plate as structure and the block "Heat paths" takes the two variables the job
  runner sets; the resistance the library places between neighbours of a group is the same (almost open) number in
  the defaults of the harness and in the job runner;
* a result.json of such a run follows the result schema;
* page ① gives the closed-loop runs the network only when it is chosen and the heat model is on, and keeps the two
  files where the job finds them.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import jsonschema
import pytest

from bms_core import pack_thermal
from bms_core.scenarios import ScenarioSpec
from bms_core.tier_b import scenario_to_job

ROOT = Path(__file__).resolve().parents[2]
SCENARIO = ROOT / "scenarios" / "generated_b" / "REQSET-M50T-3S4P-V0" / "SCN-CL-OCC-STEP-01.yaml"
BUILD_HARNESS_M = ROOT / "engine" / "+bms_engine" / "build_harness.m"
RUN_JOB_M = ROOT / "engine" / "+bms_engine" / "run_job.m"
CONTRACTS = ROOT / "contracts"
APP = ROOT / "app" / "streamlit_app.py"
FIXTURES = ROOT / "tests" / "fixtures" / "pack_layout"
NET = "tests/fixtures/pack_layout/3s4p_grid_plate.thermal.json"
LAYOUT = "tests/fixtures/pack_layout/3s4p_grid.layout.json"
OPTIONS = {"thermal_model": "network", "network_file": NET, "layout_file": LAYOUT, "ambient_c": 30.0,
           "temperature_source": "pack_max"}
NETWORK_KEYS = {"network_file", "layout_file", "network_sha256", "layout_sha256", "heat_paths", "r_plate_k_per_w"}


def _json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _job(pack_extra: dict | None = None) -> dict:
    spec = ScenarioSpec.load(SCENARIO)
    if pack_extra is not None:
        spec.pack = {**(spec.pack or {}), **pack_extra}
    return scenario_to_job(spec, _json(ROOT / "dut" / "dut_v2_example.json"), _json(ROOT / "dut" / "dut_params_v2.json"),
                           ts_s=0.1)


def _pack_schema() -> dict:
    schema = _json(CONTRACTS / "job" / "1" / "job.schema.json")
    return {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": "#/$defs/pack"}


def _matlab_function(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"(?m)^function [^\n]*\b{re.escape(name)}\(", text)
    assert m, f"{path.name} has no function {name}"
    nxt = re.search(r"(?m)^function ", text[m.end():])
    return text[m.start(): m.end() + nxt.start()] if nxt else text[m.start():]


def _reads(text: str) -> set[str]:
    return set(re.findall(r"\bt\.([a-z_0-9]+)", text)) | set(re.findall(r'(?:positive|isfield)\(t, "([a-z_0-9]+)"', text))


# ------------------------------------------------------------------------------------------- scenario -> job
def test_a_scenario_with_a_network_file_gives_its_numbers():
    plain, job = _job(), _job({"thermal": OPTIONS})
    pack, sec = job["pack"], job["pack"]["thermal"]
    file = _json(ROOT / NET)
    assert {k: v for k, v in pack.items() if k != "thermal"} == plain["pack"]
    assert {k: v for k, v in job.items() if k != "pack"} == {k: v for k, v in plain.items() if k != "pack"}
    assert sec["model"] == "network" and "thermal_model" not in sec
    assert not {"topology", "cell_spacing_mm", "cooling", "h_w_per_m2k", "intergroup_paths", "r_intercell_k_per_w"} & set(sec)
    assert sec["heat_paths"] == file["paths"] and len(sec["heat_paths"]) == 29
    assert sec["r_ambient_k_per_w"] == file["r_ambient_k_per_w"] and sec["thermal_mass_j_per_k"] == file["thermal_mass_j_per_k"]
    assert sec["r_plate_k_per_w"] == file["r_plate_k_per_w"] == 7.1942446
    assert sec["network_file"] == NET and sec["layout_file"] == LAYOUT
    assert sec["network_sha256"] == hashlib.sha256((ROOT / NET).read_bytes()).hexdigest()
    assert sec["layout_sha256"] == file["layout"]["sha256"] == hashlib.sha256((ROOT / LAYOUT).read_bytes()).hexdigest()
    assert sec["ambient_c"] == 30.0 and sec["initial_temperature_c"] == pack["temperature_c"]
    assert sec["temperature_source"] == "pack_max"
    assert sec["parameters_sha256"] == file["parameters"]["sha256"] and sec["assumptions"] == file["assumptions"]
    jsonschema.validate(pack, _pack_schema())
    jsonschema.validate({**plain["pack"], "thermal": OPTIONS}, _pack_schema())          # the options of a scenario too
    assert json.loads(json.dumps(job)) == job
    # without the layout file, and without a plate
    other = _job({"thermal": {"thermal_model": "network", "network_file": "tests/fixtures/pack_layout/3s4p_grid.thermal.json"}})
    sec = other["pack"]["thermal"]
    assert "layout_file" not in sec and sec["r_plate_k_per_w"] is None and sec["ambient_c"] == pack["temperature_c"]
    jsonschema.validate(other["pack"], _pack_schema())


def _write(path: Path, data: dict, indent: int = 2) -> str:
    path.write_text(json.dumps(data, indent=indent) + "\n", encoding="utf-8", newline="\n")
    return str(path)


@pytest.mark.parametrize("case", ["no file", "missing", "other pack", "other layout pack", "lumped with a file",
                                  "not its layout", "reference off", "not a path"])
def test_files_that_do_not_fit_stop_the_job(case, tmp_path):
    grid = "tests/fixtures/pack_layout/3s4p_grid.thermal.json"
    if case == "no file":
        options, words = {"thermal_model": "network"}, "the thermal_model 'network' needs network_file"
    elif case == "missing":
        options = {"thermal_model": "network", "network_file": "tests/fixtures/pack_layout/missing.thermal.json"}
        words = "the thermal network file tests/fixtures/pack_layout/missing.thermal.json cannot be read (no such file)"
    elif case == "other pack":
        options = {"thermal_model": "network", "network_file": "tests/fixtures/pack_layout/4s3p_staggered.thermal.json"}
        words = "the thermal network is for 4S3P, the pack is 3S4P"
    elif case == "other layout pack":
        options = {"thermal_model": "network", "network_file": grid,
                   "layout_file": "tests/fixtures/pack_layout/4s3p_staggered.layout.json"}
        words = "the layout file tests/fixtures/pack_layout/4s3p_staggered.layout.json: the layout is for 4S3P, the pack is 3S4P"
    elif case == "lumped with a file":
        options, words = {"thermal_model": "lumped", "network_file": grid}, "unknown thermal option 'network_file'"
    elif case == "not its layout":
        # the same layout written with other bytes: another SHA-256 than the one the network file names
        layout = _write(tmp_path / "3s4p_grid.layout.json", _json(ROOT / LAYOUT), indent=4)
        options = {"thermal_model": "network", "network_file": grid, "layout_file": layout}
        words = "the thermal network file tests/fixtures/pack_layout/3s4p_grid.thermal.json: "
    elif case == "reference off":
        net = _json(ROOT / grid)
        net["reference"]["temp_cell_c"][1][1] += 0.5
        options = {"thermal_model": "network", "network_file": _write(tmp_path / "off.thermal.json", net)}
        words = "off.thermal.json: "
    else:
        options, words = {"thermal_model": "network", "network_file": 7}, "network_file must be the path of a file (it is 7)"
    with pytest.raises(ValueError) as e:
        _job({"thermal": options})
    assert str(e.value).startswith("SCN-CL-OCC-STEP-01: pack.thermal: ") and words in str(e.value), str(e.value)


def test_a_lumped_job_has_none_of_the_network_keys():
    sec = _job({"thermal": {"thermal_model": "lumped"}})["pack"]["thermal"]
    assert sec["model"] == "lumped" and not NETWORK_KEYS & set(sec)
    assert sec == pack_thermal.job_thermal_section({"thermal_model": "lumped"}, 3, 4, sec["initial_temperature_c"])


# ------------------------------------------------------------------------------------------- sensors and air
SENSOR = {**OPTIONS, "temperature_source": "sensor", "temperature_sensor": "t1"}
LUMPED_SENSORS = {"thermal_model": "lumped", "temperature_source": "sensor", "sensor_cells": ["2-2", "1-1"],
                  "ambient_profile": {"t": [0, 420, 421], "c": [60, 60, 30]}}


def _without(options: dict, *keys) -> dict:
    return {k: v for k, v in options.items() if k not in keys}


def test_the_sensors_of_the_layout_give_the_firmware_their_cells():
    job = _job({"thermal": SENSOR})
    sec = job["pack"]["thermal"]
    assert sec["temperature_source"] == "sensor" and sec["temperature_sensor"] == "t1" and sec["temperature_cells"] == [[2, 2]]
    assert sec["temperature_split_c"] == 17.5         # the middle of the OT and UT trip thresholds of the DUT (55, -20)
    assert "temperature_cell" not in sec              # the earlier one-cell form: read by the engine, no longer written
    jsonschema.validate(job["pack"], _pack_schema())
    jsonschema.validate({**_job()["pack"], "thermal": SENSOR}, _pack_schema())
    # without an id: every temperature sensor of the layout file that sits on a cell
    default = pack_thermal.job_thermal_section(_without(SENSOR, "temperature_sensor"), 3, 4, 25.0)
    assert default["temperature_cells"] == [[2, 2]] and "temperature_sensor" not in default
    # the user's own cells, in the order given
    own = pack_thermal.job_thermal_section({**_without(SENSOR, "temperature_sensor"), "sensor_cells": ["1-1", [3, 4]]},
                                           3, 4, 25.0)
    assert own["temperature_cells"] == [[1, 1], [3, 4]]
    other = pack_thermal.job_thermal_section(
        {"thermal_model": "network", "network_file": "tests/fixtures/pack_layout/4s3p_staggered.thermal.json",
         "temperature_source": "sensor", "temperature_sensor": "t1"}, 4, 3, 25.0)
    assert other["temperature_cells"] == [[1, 1]]
    # another source: no sensor keys
    assert not {"temperature_sensor", "temperature_cells", "temperature_split_c"} & set(_job({"thermal": OPTIONS})["pack"]["thermal"])
    assert pack_thermal.temperature_sensors(_json(ROOT / NET)) == [{"id": "t1", "cell": [2, 2]}]   # v1: a voltage sensor


def test_a_lumped_pack_takes_sensors_on_chosen_cells_and_the_air_over_the_run():
    job = _job({"thermal": LUMPED_SENSORS})
    sec = job["pack"]["thermal"]
    keys = list(sec)
    at = keys.index("temperature_source")
    assert keys[at + 1: at + 4] == ["ambient_profile", "temperature_cells", "temperature_split_c"]
    assert sec["temperature_cells"] == [[2, 2], [1, 1]] and sec["temperature_split_c"] == 17.5
    assert sec["ambient_profile"] == {"t": [0.0, 420.0, 421.0], "c": [60.0, 60.0, 30.0]} and sec["ambient_c"] == 60.0
    jsonschema.validate(job["pack"], _pack_schema())
    jsonschema.validate({**_job()["pack"], "thermal": LUMPED_SENSORS}, _pack_schema())
    # the split follows the DUT configuration
    spec = ScenarioSpec.load(SCENARIO)
    spec.pack = {**(spec.pack or {}), "thermal": LUMPED_SENSORS}
    params = _json(ROOT / "dut" / "dut_params_v2.json")
    params["thresholds"][8], params["thresholds"][10] = 60.0, -10.0
    moved = scenario_to_job(spec, _json(ROOT / "dut" / "dut_v2_example.json"), params, ts_s=0.1)["pack"]["thermal"]
    assert moved["temperature_split_c"] == 25.0
    # a section without them is the one it was
    plain = _job({"thermal": {"thermal_model": "lumped"}})["pack"]["thermal"]
    assert not {"ambient_profile", "temperature_cells", "temperature_split_c"} & set(plain)


@pytest.mark.parametrize("case", ["voltage", "unknown", "none on a cell", "free place", "lumped without cells",
                                  "no heat model", "cell outside", "cell twice", "cells without the source",
                                  "id and cells", "id without the source", "profile from 5 s", "profile too hot",
                                  "profile and ambient", "profile without a heat model"])
def test_sensors_or_air_that_do_not_fit_stop_the_job(case, tmp_path):
    free = _json(ROOT / NET)
    free["sensors"] = [{"id": "t1", "kind": "temperature", "cell": None}]
    lumped = {"thermal_model": "lumped", "temperature_source": "sensor"}
    profile = {"t": [0, 420, 421], "c": [60, 60, 30]}
    cases = {
        "voltage": ({**SENSOR, "temperature_sensor": "v1"},
                    "the sensor 'v1' of tests/fixtures/pack_layout/3s4p_grid_plate.thermal.json is a voltage sensor"),
        "unknown": ({**SENSOR, "temperature_sensor": "t9"}, "has no sensor 't9' (its temperature sensors on a cell: t1)"),
        "none on a cell": ({"thermal_model": "network", "network_file": _write(tmp_path / "free.thermal.json", free),
                            "temperature_source": "sensor"}, "has no temperature sensor on a cell: name the cells with sensor_cells"),
        "free place": ({"thermal_model": "network", "network_file": _write(tmp_path / "free.thermal.json", free),
                        "temperature_source": "sensor", "temperature_sensor": "t1"},
                       "sits at a free place of the layout, not on a cell"),
        "lumped without cells": (lumped, "temperature_source 'sensor' needs sensor_cells"),
        "no heat model": ({"temperature_source": "sensor"}, "temperature_source 'sensor' needs a heat model"),
        "cell outside": ({**lumped, "sensor_cells": ["4-1"]}, "sensor_cells: cell 4-1 is not in the 3S4P pack"),
        "cell twice": ({**lumped, "sensor_cells": ["2-2", [2, 2]]}, "sensor_cells: cell 2-2 is given twice"),
        "cells without the source": ({"thermal_model": "lumped", "sensor_cells": ["2-2"]},
                                     "sensor_cells needs the temperature_source 'sensor'"),
        "id and cells": ({**SENSOR, "sensor_cells": ["1-1"]}, "give temperature_sensor or sensor_cells, not both"),
        "id without the source": ({**SENSOR, "temperature_source": "pack_max"},
                                  "temperature_sensor 't1' needs the temperature_source 'sensor'"),
        "profile from 5 s": ({"thermal_model": "lumped", "ambient_profile": {"t": [5, 10], "c": [30, 40]}},
                             "ambient_profile: t must start at 0 s and increase"),
        "profile too hot": ({"thermal_model": "lumped", "ambient_profile": {"t": [0, 10], "c": [30, 90]}},
                            "ambient_profile: the air temperature must be from -40 to 85 degC (it has 90)"),
        "profile and ambient": ({"thermal_model": "lumped", "ambient_c": 30.0, "ambient_profile": profile},
                                "give ambient_c or ambient_profile, not both"),
        "profile without a heat model": ({"ambient_profile": profile}, "unknown thermal option 'ambient_profile'"),
    }
    options, words = cases[case]
    with pytest.raises(ValueError) as e:
        _job({"thermal": options})
    assert str(e.value).startswith("SCN-CL-OCC-STEP-01: pack.thermal: ") and words in str(e.value), str(e.value)


def test_the_engine_gives_the_firmware_the_sensors_and_the_air():
    lumped = set(pack_thermal.job_thermal_section(LUMPED_SENSORS, 3, 4, 25.0))
    network = set(pack_thermal.job_thermal_section(SENSOR, 3, 4, 25.0))
    reader = _matlab_function(RUN_JOB_M, "sensor_cells_of_job")
    assert _reads(reader) == {"temperature_cells", "temperature_cell", "temperature_split_c"}
    assert {"temperature_cells", "temperature_split_c"} <= lumped & network     # temperature_cell: the earlier form, read only
    assert "mask((cells(:, 1) - 1) * np + cells(:, 2)) = 1;" in reader           # the order of log_t_cells: group by group
    air = _matlab_function(RUN_JOB_M, "ambient_of_job")
    assert _reads(air) == {"ambient_profile"} and "ambient_profile" in lumped
    paths = _matlab_function(BUILD_HARNESS_M, "add_heat_paths")
    for line in ('"Criteria", "u2 >= Threshold", "Threshold", "temp_split_k"', '"Value", "(temp_sense_mask - 1) * 1000"',
                 '"Value", "(1 - temp_sense_mask) * 1000"', 'add_line(model, "T sensed degC/1", "T source/5", "autorouting", "on");',
                 '"/T source", "Inputs", "4"', '"VariableName", "ambient_ts"', 'simscape.addConnection(groups(k), "AmbH", amb, "B");'):
        assert line in paths, line
    variables = _matlab_function(RUN_JOB_M, "set_heat_variables")
    for line in ('in = sv(in, "temp_sense_mask", th.sense_mask);', 'in = sv(in, "temp_split_k", th.split_k);',
                 'in = sv(in, "ambient_ts", th.ambient_ts);'):
        assert line in variables, line
    main = BUILD_HARNESS_M.read_text(encoding="utf-8").split("\nfunction ")[0]
    assert 'builder_version = "0.4.2";' in main                      # a harness-structure change: every model is rebuilt


# ------------------------------------------------------------------------------------------- the engine
def test_the_engine_reads_only_what_the_network_writer_writes():
    section = set(pack_thermal.job_thermal_section(OPTIONS, 3, 4, 25.0))
    network = _matlab_function(RUN_JOB_M, "network_of_job")
    assert _reads(network) <= section and {"heat_paths", "r_plate_k_per_w"} <= _reads(network)
    reader = _matlab_function(RUN_JOB_M, "thermal_of_job")
    common = reader[:reader.index("th = network_of_job(")]
    lumped = common[common.index('if th.model == "lumped"\n'):]
    lumped = lumped[:lumped.index("\nend\n")]
    assert _reads(lumped) == {"r_intercell_k_per_w", "r_intergroup_k_per_w"}          # read for the model "lumped" only
    shared = _reads(common.replace(lumped, ""))
    assert shared <= section and {"model", "thermal_mass_j_per_k", "r_ambient_k_per_w", "ambient_c",
                                  "initial_temperature_c", "temperature_source"} <= shared


def test_the_harness_takes_the_pairs_and_the_plate_as_structure():
    structure = _matlab_function(BUILD_HARNESS_M, "network_structure")
    assert 'th.signature = "thermal network|"' in structure and '"|plate "' in structure
    # the name of a harness of the model "lumped" is made as before (engine/tests/test_pack_thermal.m checks it built)
    lumped = _matlab_function(BUILD_HARNESS_M, "thermal_structure")
    assert 'th.signature = "thermal lumped|" + ns + "s" + np + "p|" + string(sprintf("%d-%d-%d;", paths.\'));' in lumped
    paths = _matlab_function(BUILD_HARNESS_M, "add_heat_paths")
    assert 'set_param(blk, "Resistance", "pack_r_paths");' in paths
    assert 'set_param(blk, "PlateResistance", "pack_r_plate");' in paths
    assert 'simscape.addConnection(groups(k), "InterCellH", blk, "G" + k);' in paths
    assert "bms_engine.build_heat_paths(ns, np, th.pairs, th.plate, lib.dir)" in _matlab_function(BUILD_HARNESS_M,
                                                                                                    "thermal_components")
    variables = _matlab_function(RUN_JOB_M, "set_heat_variables")
    assert 'in = sv(in, "pack_r_paths", r_paths);' in variables and 'in = sv(in, "pack_r_plate", r_plate);' in variables
    # the resistance between neighbours of a group: the same almost open number in the defaults and in every job
    defaults = _matlab_function(BUILD_HARNESS_M, "assign_thermal_defaults")
    assert 'assignin(mws, "cell_r_intercell", 1e9);' in defaults and "th.r_intercell = 1e9;" in network_text()


def network_text() -> str:
    return _matlab_function(RUN_JOB_M, "network_of_job")


def test_a_result_of_a_network_run_follows_the_schema():
    schema = _json(CONTRACTS / "result_json" / "1" / "result.schema.json")["properties"]["pack_thermal"]
    example = {"model": "network", "temperature_source": "pack_max", "ambient_c": 30, "initial_temperature_c": 25,
               "cell_temperature_min_c": 25.0, "cell_temperature_max_c": 31.4, "intergroup_paths": 20}
    jsonschema.validate(example, schema)
    for bad in ({**example, "model": "finite_elements"}, {**example, "heat_paths": 29}):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, schema)


# ------------------------------------------------------------------------------------------- page ①
st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest


def _texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


@pytest.fixture
def app_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("BMS_SILS_UI_DIR", str(tmp_path / "ui"))
    monkeypatch.setenv("BMS_SILS_PACK_FILES", str(tmp_path / "pack_files"))
    yield tmp_path
    import streamlit as st

    st.cache_data.clear()            # the pictures this test drew must not stand in for the drawing of a later test


def _page1_with_files() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["dut_choice"] = "native v2 example (dut/examples/protection_v2)"   # the example these tests run; a new session starts with team firmware
    at.run()
    assert not at.exception, at.exception
    at.sidebar.radio[0].set_value("① Pack & cell").run()
    assert not at.exception, at.exception
    if not hasattr(at, "file_uploader"):
        pytest.skip("this Streamlit's AppTest cannot drive st.file_uploader")
    for key, name in (("pack_layout_file", "3s4p_grid.layout.json"), ("pack_thermal_network_file", "3s4p_grid_plate.thermal.json")):
        at.file_uploader(key=key).set_value((name, (FIXTURES / name).read_bytes(), "application/json")).run()
        assert not at.exception, at.exception
    return at


def _heat(at) -> dict:
    return json.loads(json.dumps(at.session_state["pack"].get("thermal") or {}))


def test_page_1_gives_the_runs_the_network_only_when_it_is_chosen(app_dirs):
    at = _page1_with_files()
    assert _heat(at).get("thermal_model", "none") == "none"
    model = _texts(at.info)                                                    # the box "Model of the closed-loop runs"
    assert "**Existing model (fixed temperature).** The M50T cell model identified from measured data" in model
    at.checkbox(key="pack_use_network").check().run()                        # the heat model is still off
    assert not at.exception, at.exception
    assert "Turn the heat model on above" in _texts(at.caption) and _heat(at)["thermal_model"] == "none"
    at.checkbox(key="pack_thermal_on").check().run()
    assert not at.exception, at.exception
    heat = _heat(at)
    assert heat["thermal_model"] == "network"
    kept = app_dirs / "pack_files" / hashlib.sha256((FIXTURES / "3s4p_grid_plate.thermal.json").read_bytes()).hexdigest()[:12]
    assert Path(heat["network_file"]) == (kept / "3s4p_grid_plate.thermal.json").resolve()
    assert Path(heat["layout_file"]) == (kept / "3s4p_grid.layout.json").resolve()
    assert Path(heat["network_file"]).read_bytes() == (FIXTURES / "3s4p_grid_plate.thermal.json").read_bytes()
    assert "Closed-loop runs use 3s4p_grid_plate.thermal.json: 29 heat path(s) between cells, base plate yes" in _texts(at.success)
    assert "Closed-loop runs take the numbers of the thermal network file below" in _texts(at.caption)
    assert ("**Existing model + heat model from the thermal network file 3s4p_grid_plate.thermal.json.** The same cell "
            "model with the same voltages and currents") in _texts(at.info)
    # the options of the page give the section of a job (what the closed loop queues)
    options = {k: heat[k] for k in (*pack_thermal.OPTION_DEFAULTS, *pack_thermal.NETWORK_OPTION_DEFAULTS)}
    sec = pack_thermal.job_thermal_section(options, 3, 4, 25.0)
    assert sec["model"] == "network" and len(sec["heat_paths"]) == 29 and sec["r_plate_k_per_w"] == 7.1942446
    # the temperature sensors: those of the layout file by default, more cells of the user's choice
    at.selectbox(key="pack_temperature_source").set_value("the temperature sensors below (hottest for OT, coldest for UT)").run()
    assert not at.exception, at.exception
    assert at.multiselect(key="pack_sensor_cells").value == ["2-2"]
    heat = _heat(at)
    assert heat["temperature_source"] == "sensor" and heat["sensor_cells"] == ["2-2"]
    assert "it gets the hottest of 2-2 (t1) while that is at or above 17.5 °C" in _texts(at.caption)
    assert "The firmware gets the temperature sensors on cell 2-2 (the hottest of them for over-temperature" in _texts(at.info)
    at.multiselect(key="pack_sensor_cells").select("1-1").run()
    assert not at.exception, at.exception
    heat = _heat(at)
    assert heat["sensor_cells"] == ["2-2", "1-1"]
    options = {k: heat[k] for k in (*pack_thermal.OPTION_DEFAULTS, *pack_thermal.NETWORK_OPTION_DEFAULTS, "sensor_cells")}
    assert pack_thermal.job_thermal_section(options, 3, 4, 25.0)["temperature_cells"] == [[2, 2], [1, 1]]
    # the air over the run
    at.checkbox(key="pack_ambient_profile_on").check().run()
    assert not at.exception, at.exception
    assert _heat(at)["ambient_profile"] == {"t": [0.0, 420.0, 421.0], "c": [60.0, 60.0, 30.0]} and _heat(at)["ambient_c"] is None
    assert "The air starts at 60 °C and ends at 30 °C (from 421 s on)." in _texts(at.caption)
    at.text_input(key="pack_ambient_profile").input("0=60, 300=").run()
    assert "Air temperature: '300=' has no numbers" in _texts(at.error) and _heat(at).get("ambient_profile") is None
    at.checkbox(key="pack_ambient_profile_on").uncheck().run()
    at.selectbox(key="pack_temperature_source").set_value("the temperature of the scenario (as before)").run()
    assert not at.exception, at.exception
    assert _heat(at)["temperature_source"] == "stimulus" and _heat(at).get("sensor_cells") is None
    assert _heat(at).get("ambient_profile") is None
    # not chosen any more: the model of the layout options again
    at.checkbox(key="pack_use_network").uncheck().run()
    assert not at.exception, at.exception
    assert _heat(at)["thermal_model"] == "lumped"
    assert "**Existing model + heat model from the layout by numbers.**" in _texts(at.info)
