"""The thermal numbers of the virtual pack (bms_core/pack_thermal.py): layout, resistances, option checks, picture.

MATLAB runs the thermal model (one temperature per cell); this module computes the numbers that go into the job. The
formulas are an assumption of the project that has not been compared with a measured pack, and the module, the data
file and the job section say so. Expectations:

* the data file engine/thermal/m50t_thermal.json loads: every number is positive, both cooling names have an h, the
  provenance says what is assumed, and the loaded parameters carry the SHA-256 of the bytes that were read; a file
  that cannot be read, or that holds a value that cannot be used, is refused with one sentence;
* no option is needed: the defaults are fine. Every problem of the options gives one sentence that names the key: an
  unknown key, a value that is not allowed, a number outside its limits or not finite, the temperature of the pack
  as a source without a thermal model, an ns or np that is no whole number from 1 on. resolve_options raises the
  first sentence, fills the defaults in and takes h from the cooling name unless an h is given;
* the layout puts one series group per row and runs group by group: the pitch is the cell diameter plus the spacing;
  the hexagonal layout shifts every second row by half a pitch and brings the rows closer;
* a cell inside the pack has 4 neighbours in the square layout and 6 in the hexagonal one, a cell at the edge has
  fewer, a single cell has none;
* the resistance to the ambient air: a single cell gives heat through its whole side surface, 1 / (h 2 pi r H); in a
  pack an inner cell is cooled worse than a cell at the edge, and that one worse than a cell at a corner; from a
  spacing of one cell diameter on every cell is as free as a single cell; a larger h gives a smaller resistance; the
  exposed share of the surface never falls below 5 %;
* the resistance between two cells grows with the spacing, has a floor at 0.1 mm, and is larger in the hexagonal
  layout, where two cells face each other over a smaller sector;
* the heat paths between two groups follow the same neighbour rule: the cells of the same place in the square
  layout, and in the hexagonal one also the cell the shifted row brings within reach; with the paths inside the
  rows they are exactly the neighbour pairs the counts are made of;
* the thermal section of a job: none without a thermal model; with one, the documented keys in their order, ns lists
  of np resistances, numbers of 9 significant digits, the ambient equal to the pack temperature unless one is given,
  the SHA-256 of the parameter file, and the same output for the same input;
* the picture of the layout is a PNG that grows with the layout: every cell at its place with its number, coloured
  by group or by temperature; without matplotlib there is no picture;
* the module needs only the standard library until a picture is drawn, and its texts and the data file use none of
  the words the repository keeps out.

The numbers are calculated with a parameter file of the tests' own (CELL), so a new value in the shipped data file
changes no expectation here; the shipped file is checked on its own. The pictures need matplotlib; without it those
tests are skipped, the others run.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import struct
import sys
from pathlib import Path

import pytest

import bms_core.pack_thermal as pt
from bms_core.pack_thermal import (COOLING, LIMITS, OPTION_DEFAULTS, THERMAL_FILE, TOPOLOGIES, ambient_resistances,
                                   cell_positions, intercell_resistance, intergroup_paths, job_thermal_section, layout_png,
                                   load_thermal_parameters, neighbour_counts, option_problems, resolve_options,
                                   thermal_mass_j_per_k)
from bms_core.safety_vocab import DEFAULT_LISTS, find_forbidden

ROOT = Path(__file__).resolve().parents[2]
#: the parameter file these tests calculate with
CELL = {"mass_kg": 0.070, "cp_j_per_kg_k": 1000.0, "radius_m": 0.0105, "height_m": 0.070,
        "air_conductivity_w_per_m_k": 0.026, "h_w_per_m2k": {"natural": 8.0, "forced": 30.0}}
R_M, H_M = 0.0105, 0.070                         # radius and height of that cell
A_SIDE = 2 * math.pi * R_M * H_M                 # its side surface [m2]
FREE = 1 / (8.0 * A_SIDE)                        # a single cell in still air: resistance to the ambient [K/W]
LUMPED = {"thermal_model": "lumped"}
PNG = b"\x89PNG\r\n\x1a\n"
SQUARE_3X4 = [[2, 3, 3, 2], [3, 4, 4, 3], [2, 3, 3, 2]]
SECTION_KEYS = ["model", "topology", "cell_spacing_mm", "cooling", "h_w_per_m2k", "ambient_c", "initial_temperature_c",
                "temperature_source", "thermal_mass_j_per_k", "r_ambient_k_per_w", "r_intercell_k_per_w",
                "r_intergroup_k_per_w", "intergroup_paths", "parameters_sha256", "assumptions"]


def written(folder, content, name: str = "thermal.json") -> Path:
    """A parameter file with this content."""
    f = Path(folder) / name
    f.write_text(json.dumps(content), encoding="utf-8")
    return f


def with_values(**changes):
    return lambda content: content | changes


def without(key: str):
    return lambda content: {k: v for k, v in content.items() if k != key}


@pytest.fixture(scope="module")
def params(tmp_path_factory) -> dict:
    """The parameters of CELL, loaded from a file as the module loads them."""
    return load_thermal_parameters(written(tmp_path_factory.mktemp("thermal_parameters"), CELL))


@pytest.fixture(scope="module")
def shipped() -> dict:
    """The parameters of the shipped data file."""
    return load_thermal_parameters()


# ============================================================================================ the data file
def test_the_shipped_data_file_loads_with_positive_values_and_both_cooling_names(shipped):
    assert THERMAL_FILE == ROOT / "engine" / "thermal" / "m50t_thermal.json" and THERMAL_FILE.is_file()
    raw = THERMAL_FILE.read_bytes()
    assert b"\r" not in raw and raw.decode("utf-8")                                             # UTF-8 with LF line endings
    assert shipped == json.loads(raw) | {"sha256": hashlib.sha256(raw).hexdigest()}             # what was read, and its hash
    assert set(shipped["h_w_per_m2k"]) == set(COOLING) == {"natural", "forced"}
    numbers = [shipped[key] for key in pt.PARAMETER_KEYS] + list(shipped["h_w_per_m2k"].values())
    assert len(numbers) == 7 and all(isinstance(v, float) and math.isfinite(v) and v > 0 for v in numbers)
    assert shipped["h_w_per_m2k"]["forced"] > shipped["h_w_per_m2k"]["natural"]                 # moving air cools better
    assert all(LIMITS["h_w_per_m2k"][0] <= h <= LIMITS["h_w_per_m2k"][1] for h in shipped["h_w_per_m2k"].values())
    provenance = shipped["provenance"]
    assert set(provenance) == set(pt.PARAMETER_KEYS) | {"h_w_per_m2k"}                          # where every number is from
    assert provenance["cp_j_per_kg_k"].startswith("assumed") and provenance["h_w_per_m2k"].startswith("assumed")
    assert shipped["thermal_validity"] is None and "not validated against a measured pack" in shipped["notes"]
    assert thermal_mass_j_per_k(shipped) == pytest.approx(shipped["mass_kg"] * shipped["cp_j_per_kg_k"], rel=1e-12)


def test_a_parameter_file_loads_with_the_hash_of_its_own_bytes(tmp_path, params):
    f = written(tmp_path, CELL)
    loaded = load_thermal_parameters(f)
    assert loaded == CELL | {"sha256": hashlib.sha256(f.read_bytes()).hexdigest()} == params    # the same bytes, the same hash
    assert load_thermal_parameters(str(f)) == loaded and re.fullmatch(r"[0-9a-f]{64}", loaded["sha256"])
    other_bytes = tmp_path / "indented.json"
    other_bytes.write_text(json.dumps(CELL, indent=2), encoding="utf-8")
    assert load_thermal_parameters(other_bytes)["sha256"] != loaded["sha256"]                   # the hash is that of the bytes
    assert thermal_mass_j_per_k(loaded) == pytest.approx(70.0, rel=1e-12)                       # 70 g at 1000 J/(kg K)
    lighter = load_thermal_parameters(written(tmp_path, with_values(mass_kg=0.068)(CELL), "lighter.json"))
    assert thermal_mass_j_per_k(lighter) == pytest.approx(68.0, rel=1e-12)


@pytest.mark.parametrize("change, words", [
    (without("mass_kg"), "needs a positive number for mass_kg (it has no value)"),
    (with_values(mass_kg=True), "needs a positive number for mass_kg (it has True)"),
    (with_values(cp_j_per_kg_k="1000"), "needs a positive number for cp_j_per_kg_k (it has '1000')"),
    (with_values(radius_m=0), "needs a positive number for radius_m (it has 0)"),
    (with_values(height_m=-0.07), "needs a positive number for height_m (it has -0.07)"),
    (with_values(air_conductivity_w_per_m_k=float("nan")), "needs a positive number for air_conductivity_w_per_m_k (it has nan)"),
    (with_values(air_conductivity_w_per_m_k=float("inf")), "needs a positive number for air_conductivity_w_per_m_k (it has inf)"),
    (without("h_w_per_m2k"), "needs a positive number for h_w_per_m2k.natural (it has no value)"),
    (with_values(h_w_per_m2k=8.0), "needs a positive number for h_w_per_m2k.natural (it has no value)"),
    (with_values(h_w_per_m2k={"natural": 8.0}), "needs a positive number for h_w_per_m2k.forced (it has no value)"),
    (with_values(h_w_per_m2k={"natural": 8.0, "forced": -30.0}), "needs a positive number for h_w_per_m2k.forced (it has -30.0)"),
    (lambda content: [content], "is not a map of names to values (it is a list)"),
])
def test_a_parameter_file_with_a_value_that_cannot_be_used_is_refused_with_one_sentence(tmp_path, change, words):
    broken = written(tmp_path, change(CELL))
    with pytest.raises(ValueError) as e:
        load_thermal_parameters(broken)
    assert str(e.value) == f"the thermal parameter file {broken} {words}"


def test_a_parameter_file_that_cannot_be_read_is_refused_with_one_sentence(tmp_path):
    cut = tmp_path / "cut.json"
    cut.write_bytes(written(tmp_path, CELL).read_bytes()[:60])
    other_encoding = tmp_path / "latin.json"
    other_encoding.write_bytes('{"cell": "M50T \xe9"}'.encode("latin-1"))
    for f in (tmp_path / "missing.json", cut, other_encoding, tmp_path):
        with pytest.raises(ValueError) as e:
            load_thermal_parameters(f)
        assert str(e.value).startswith(f"the thermal parameter file {f} cannot be read: ") and "\n" not in str(e.value)


def test_parameters_that_were_not_loaded_are_checked_as_well(params):
    bad = params | {"radius_m": -0.0105}
    for call in (lambda: ambient_resistances(3, 4, {}, bad), lambda: intercell_resistance({}, bad),
                 lambda: thermal_mass_j_per_k(bad), lambda: job_thermal_section(LUMPED, 3, 4, 25.0, bad),
                 lambda: layout_png(3, 4, {}, bad)):
        with pytest.raises(ValueError) as e:
            call()
        assert str(e.value) == "the thermal parameter set needs a positive number for radius_m (it has -0.0105)"
    with pytest.raises(ValueError, match="the thermal parameter set is not a map of names to values"):
        thermal_mass_j_per_k([0.070, 1000.0])


# ============================================================================================ the options
def test_the_options_and_their_limits_are_the_documented_ones():
    assert OPTION_DEFAULTS == {"thermal_model": "none", "topology": "square", "cell_spacing_mm": 2.0, "cooling": "natural",
                               "h_w_per_m2k": None, "ambient_c": None, "temperature_source": "stimulus"}
    assert LIMITS == {"cell_spacing_mm": (0.0, 50.0), "h_w_per_m2k": (1.0, 500.0), "ambient_c": (-40.0, 85.0)}
    assert (TOPOLOGIES, COOLING) == (("square", "hexagonal"), ("natural", "forced"))
    assert pt.CHOICES["thermal_model"] == ("none", "lumped", "network")          # "network": addition of 2026-11-20
    assert pt.CHOICES["temperature_source"] == ("stimulus", "pack_max", "pack_min", "sensor")   # "sensor": 2026-11-20


def test_no_option_is_needed(shipped):
    assert option_problems(None, 3, 4) == [] == option_problems({}, 3, 4)
    assert option_problems(dict(OPTION_DEFAULTS), 16, 8) == [] == option_problems(None, 1, 1)
    resolved = resolve_options(None, 3, 4)
    assert resolved == OPTION_DEFAULTS | {"h_w_per_m2k": shipped["h_w_per_m2k"]["natural"]} == resolve_options({}, 3, 4)
    assert list(resolved) == list(OPTION_DEFAULTS) and isinstance(resolved["h_w_per_m2k"], float)
    for key, (low, high) in LIMITS.items():                                                     # the limits themselves are fine
        assert option_problems({key: low}, 3, 4) == [] == option_problems({key: high}, 3, 4), key
    assert option_problems({"thermal_model": "lumped", "topology": "hexagonal", "cell_spacing_mm": 0, "cooling": "forced",
                            "h_w_per_m2k": 45, "ambient_c": -10, "temperature_source": "pack_min"}, 16, 8) == []


@pytest.mark.parametrize("options, ns, np_cells, sentence", [
    ({"colour": "red"}, 3, 4, "unknown thermal option 'colour' (the options are thermal_model, topology, cell_spacing_mm, "
                              "cooling, h_w_per_m2k, ambient_c, temperature_source)"),
    ({"thermal_model": "detailed"}, 3, 4, "thermal_model must be one of none, lumped, network (it is 'detailed')"),
    ({"thermal_model": None}, 3, 4, "thermal_model must be one of none, lumped, network (it is None)"),
    ({"topology": "triangular"}, 3, 4, "topology must be one of square, hexagonal (it is 'triangular')"),
    ({"topology": ["square"]}, 3, 4, "topology must be one of square, hexagonal (it is ['square'])"),
    ({"cooling": "liquid"}, 3, 4, "cooling must be one of natural, forced (it is 'liquid')"),
    ({"temperature_source": "pack_mean"}, 3, 4, "temperature_source must be one of stimulus, pack_max, pack_min, sensor "
                                                "(it is 'pack_mean')"),
    ({"cell_spacing_mm": -0.1}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is -0.1)"),
    ({"cell_spacing_mm": 50.5}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is 50.5)"),
    ({"cell_spacing_mm": float("nan")}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is nan)"),
    ({"cell_spacing_mm": "2"}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is '2')"),
    ({"cell_spacing_mm": None}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is None)"),
    ({"cell_spacing_mm": True}, 3, 4, "cell_spacing_mm must be a number from 0 to 50 (it is True)"),
    ({"h_w_per_m2k": 0.5}, 3, 4, "h_w_per_m2k must be a number from 1 to 500 (it is 0.5)"),
    ({"h_w_per_m2k": 501}, 3, 4, "h_w_per_m2k must be a number from 1 to 500 (it is 501)"),
    ({"h_w_per_m2k": float("inf")}, 3, 4, "h_w_per_m2k must be a number from 1 to 500 (it is inf)"),
    ({"ambient_c": -40.5}, 3, 4, "ambient_c must be a number from -40 to 85 (it is -40.5)"),
    ({"ambient_c": 86}, 3, 4, "ambient_c must be a number from -40 to 85 (it is 86)"),
    ({"ambient_c": "25"}, 3, 4, "ambient_c must be a number from -40 to 85 (it is '25')"),
    ({}, 0, 4, "ns must be a whole number from 1 on (it is 0)"),
    ({}, 2.5, 4, "ns must be a whole number from 1 on (it is 2.5)"),
    ({}, True, 4, "ns must be a whole number from 1 on (it is True)"),
    (None, 3, -1, "np must be a whole number from 1 on (it is -1)"),
    (None, 3, "4", "np must be a whole number from 1 on (it is '4')"),
    (["lumped"], 3, 4, "the thermal options must be a map of option names to values (they are a list)"),
])
def test_every_problem_of_the_options_gives_one_sentence_that_names_the_key(options, ns, np_cells, sentence):
    assert option_problems(options, ns, np_cells) == [sentence]
    with pytest.raises(ValueError) as e:
        resolve_options(options, ns, np_cells)
    assert str(e.value) == sentence
    with pytest.raises(ValueError) as e:                                 # a job is not built from such options either
        job_thermal_section(options, ns, np_cells, 25.0)
    assert str(e.value) == sentence


def test_the_temperature_of_the_pack_is_a_source_only_with_a_thermal_model():
    for source in ("pack_max", "pack_min"):
        sentence = (f"temperature_source {source!r} needs the thermal_model 'lumped': with the thermal_model 'none' the pack "
                    "has no cell temperatures")
        assert option_problems({"temperature_source": source}, 3, 4) == [sentence]              # the default model is "none"
        assert option_problems({"temperature_source": source, "thermal_model": "none"}, 3, 4) == [sentence]
        assert option_problems({"temperature_source": source, "thermal_model": "lumped"}, 3, 4) == []
        with pytest.raises(ValueError) as e:
            resolve_options({"temperature_source": source}, 3, 4)
        assert str(e.value) == sentence
    assert option_problems({"temperature_source": "stimulus", "thermal_model": "none"}, 3, 4) == []
    assert option_problems({"thermal_model": "none", "topology": "hexagonal", "h_w_per_m2k": 12.0}, 3, 4) == []


def test_all_problems_are_listed_and_the_first_one_is_raised():
    options = {"zeta": 1, "alpha": 2, "topology": "ring", "cell_spacing_mm": 80, "temperature_source": "pack_min"}
    problems = option_problems(options, 0, 0)
    starts = ("unknown thermal option 'alpha'", "unknown thermal option 'zeta'", "topology must be one of",
              "cell_spacing_mm must be a number", "temperature_source 'pack_min' needs", "ns must be", "np must be")
    assert len(problems) == len(starts) and all(p.startswith(s) for p, s in zip(problems, starts)), problems
    assert all("\n" not in p for p in problems)
    with pytest.raises(ValueError) as e:
        resolve_options(options, 0, 0)
    assert str(e.value) == problems[0]


def test_h_comes_from_the_cooling_name_unless_one_is_given(shipped):
    for cooling in COOLING:
        assert resolve_options({"cooling": cooling}, 3, 4)["h_w_per_m2k"] == shipped["h_w_per_m2k"][cooling]
    given = {"thermal_model": "lumped", "cooling": "forced", "h_w_per_m2k": 12.5, "temperature_source": "pack_max"}
    before = dict(given)
    resolved = resolve_options(given, 3, 4)
    assert resolved == {"thermal_model": "lumped", "topology": "square", "cell_spacing_mm": 2.0, "cooling": "forced",
                        "h_w_per_m2k": 12.5, "ambient_c": None, "temperature_source": "pack_max"}
    assert given == before and list(resolved) == list(OPTION_DEFAULTS)                          # the input is left as it was
    whole = resolve_options({"cell_spacing_mm": 3, "h_w_per_m2k": 12, "ambient_c": 30}, 3, 4)   # whole numbers become floats
    assert (whole["cell_spacing_mm"], whole["h_w_per_m2k"], whole["ambient_c"]) == (3.0, 12.0, 30.0)
    assert all(isinstance(whole[key], float) for key in ("cell_spacing_mm", "h_w_per_m2k", "ambient_c"))
    assert resolve_options(resolved, 3, 4) == resolved                                          # resolved options stay the same


# ============================================================================================ the layout
def at(cells: list) -> dict:
    return {(c["k"], c["j"]): (c["x_mm"], c["y_mm"]) for c in cells}


def test_the_square_layout_puts_one_series_group_per_row():
    cells = cell_positions(3, 4, "square", 2.0, R_M)
    assert [(c["k"], c["j"]) for c in cells] == [(k, j) for k in (1, 2, 3) for j in (1, 2, 3, 4)]     # group by group
    assert all(list(c) == ["k", "j", "x_mm", "y_mm"] for c in cells)
    place = at(cells)
    assert place[(1, 1)] == (0.0, 0.0) and place[(1, 2)] == (23.0, 0.0) and place[(1, 4)] == (69.0, 0.0)   # pitch: 21 mm + 2 mm
    assert place[(2, 1)] == (0.0, 23.0) and place[(2, 3)] == (46.0, 23.0) and place[(3, 4)] == (69.0, 46.0)
    assert cell_positions(1, 2, "square", 0.0, R_M)[1] == {"k": 1, "j": 2, "x_mm": 21.0, "y_mm": 0.0}     # cells that touch
    assert cell_positions(2, 1, "square", 4.5, 0.009)[1] == {"k": 2, "j": 1, "x_mm": 0.0, "y_mm": 22.5}   # 18 mm + 4.5 mm
    assert cell_positions(1, 1, "square", 2.0, R_M) == [{"k": 1, "j": 1, "x_mm": 0.0, "y_mm": 0.0}]


def test_the_hexagonal_layout_shifts_every_second_row_by_half_a_pitch():
    cells = cell_positions(3, 4, "hexagonal", 2.0, R_M)
    assert [(c["k"], c["j"]) for c in cells] == [(k, j) for k in (1, 2, 3) for j in (1, 2, 3, 4)]
    place = at(cells)
    assert place[(1, 1)] == (0.0, 0.0) and place[(1, 2)] == (23.0, 0.0) and place[(1, 4)] == (69.0, 0.0)
    assert place[(2, 1)] == (11.5, 19.918584) and place[(2, 2)] == (34.5, 19.918584) and place[(2, 4)] == (80.5, 19.918584)
    assert place[(3, 1)] == (0.0, 39.837169) and place[(3, 4)] == (69.0, 39.837169)                # the third row is not shifted
    assert place[(2, 1)][1] == round(23.0 * math.sqrt(3) / 2, 6) and place[(3, 1)][1] == round(2 * 23.0 * math.sqrt(3) / 2, 6)
    assert math.dist(place[(1, 1)], place[(2, 1)]) == pytest.approx(23.0, abs=1e-6)                # one pitch to the row above
    assert math.dist(place[(1, 2)], place[(2, 1)]) == pytest.approx(23.0, abs=1e-6)
    assert all(v == round(v, 6) for c in cells for v in (c["x_mm"], c["y_mm"]))                    # 6 decimals of a millimetre


@pytest.mark.parametrize("arguments, sentence", [
    ((3, 4, "triangular", 2.0, R_M), "topology must be one of square, hexagonal (it is 'triangular')"),
    ((0, 4, "square", 2.0, R_M), "ns must be a whole number from 1 on (it is 0)"),
    ((3, 1.5, "square", 2.0, R_M), "np must be a whole number from 1 on (it is 1.5)"),
    ((3, 4, "square", -1.0, R_M), "cell_spacing_mm must be a number from 0 on (it is -1.0)"),
    ((3, 4, "square", float("nan"), R_M), "cell_spacing_mm must be a number from 0 on (it is nan)"),
    ((3, 4, "hexagonal", 2.0, 0.0), "radius_m must be a positive number (it is 0.0)"),
])
def test_sizes_that_give_no_layout_are_refused_with_one_sentence(arguments, sentence):
    for function in (cell_positions, neighbour_counts):
        with pytest.raises(ValueError) as e:
            function(*arguments)
        assert str(e.value) == sentence


def test_neighbour_counts_of_the_square_and_the_hexagonal_layout():
    assert neighbour_counts(3, 4, "square", 2.0, R_M) == SQUARE_3X4
    assert neighbour_counts(1, 1, "square", 2.0, R_M) == [[0]] == neighbour_counts(1, 1, "hexagonal", 2.0, R_M)
    hexagonal = neighbour_counts(3, 3, "hexagonal", 2.0, R_M)
    assert hexagonal[1][1] == 6 and hexagonal == [[2, 4, 3], [5, 6, 3], [2, 4, 3]]
    assert neighbour_counts(3, 3, "square", 2.0, R_M) == [[2, 3, 2], [3, 4, 3], [2, 3, 2]]
    assert neighbour_counts(1, 4, "square", 2.0, R_M) == [[1, 2, 2, 1]] == neighbour_counts(1, 4, "hexagonal", 2.0, R_M)
    assert neighbour_counts(4, 1, "square", 2.0, R_M) == [[1], [2], [2], [1]] == neighbour_counts(4, 1, "hexagonal", 2.0, R_M)
    for spacing in (0.0, 30.0):                                           # the counts follow the pitch, not the width of the gap
        assert neighbour_counts(3, 4, "square", spacing, R_M) == SQUARE_3X4


@pytest.mark.parametrize("topology", TOPOLOGIES)
def test_the_neighbours_of_a_cell_are_the_cells_at_most_1_01_pitches_away(topology):
    ns, np_cells, spacing = 5, 6, 3.5
    cells = cell_positions(ns, np_cells, topology, spacing, R_M)
    reach = 1.01 * (2000 * R_M + spacing)
    by_distance = [[sum(1 for o in cells if o is not c and math.dist((o["x_mm"], o["y_mm"]), (c["x_mm"], c["y_mm"])) <= reach)
                    for c in cells if c["k"] == k] for k in range(1, ns + 1)]
    assert neighbour_counts(ns, np_cells, topology, spacing, R_M) == by_distance
    assert max(max(row) for row in by_distance) == (4 if topology == "square" else 6)
    assert by_distance[2][2] == (4 if topology == "square" else 6) and min(min(row) for row in by_distance) == 2


# ============================================================================================ the resistances
def test_a_single_cell_gives_heat_through_its_whole_side_surface(params):
    assert ambient_resistances(1, 1, LUMPED, params) == [[pytest.approx(1 / (8.0 * 2 * math.pi * 0.0105 * 0.070), rel=1e-12)]]
    assert ambient_resistances(1, 1, {}, params)[0][0] == pytest.approx(27.0671672, rel=1e-8)             # K/W in still air
    for topology in TOPOLOGIES:                                                    # no neighbour: the layout does not matter
        alone = ambient_resistances(1, 1, {"topology": topology, "cell_spacing_mm": 0.0}, params)
        assert alone == [[pytest.approx(FREE, rel=1e-12)]]


def test_inner_cells_are_cooled_worse_than_cells_at_the_edge_and_those_worse_than_cells_at_a_corner(params):
    r = ambient_resistances(3, 4, {"topology": "square", "cell_spacing_mm": 2.0}, params)
    assert [len(row) for row in r] == [4, 4, 4]
    corner, edge, inner = r[0][0], r[0][1], r[1][1]
    assert inner > edge > corner > FREE
    blocked = 1 - 2.0 / 21.0                                 # of a facing sector, by a neighbour 2 mm away from a 21 mm cell
    assert corner == pytest.approx(FREE / (1 - 2 * 0.25 * blocked), rel=1e-12)
    assert edge == pytest.approx(FREE / (1 - 3 * 0.25 * blocked), rel=1e-12)
    assert inner == pytest.approx(FREE / (1 - 4 * 0.25 * blocked), rel=1e-12)
    assert (corner, edge, inner) == pytest.approx((49.4270010, 84.2089646, 284.205256), rel=1e-8)
    assert r == [[corner, edge, edge, corner], [edge, inner, inner, edge], [corner, edge, edge, corner]]
    assert ambient_resistances(3, 4, None, params) == r                           # square and 2 mm are the defaults


@pytest.mark.parametrize("topology", TOPOLOGIES)
def test_from_a_spacing_of_one_cell_diameter_on_every_cell_is_as_free_as_a_single_cell(params, topology):
    for spacing in (21.0, 30.0, 50.0):
        r = ambient_resistances(3, 4, {"topology": topology, "cell_spacing_mm": spacing}, params)
        assert [len(row) for row in r] == [4, 4, 4], spacing
        assert all(v == pytest.approx(FREE, rel=1e-12) for row in r for v in row), spacing
    closer = ambient_resistances(3, 4, {"topology": topology, "cell_spacing_mm": 20.0}, params)
    assert all(v > FREE for row in closer for v in row)


def test_a_larger_h_gives_a_smaller_resistance(params):
    natural = ambient_resistances(3, 4, {"cooling": "natural"}, params)
    forced = ambient_resistances(3, 4, {"cooling": "forced"}, params)
    given = ambient_resistances(3, 4, {"cooling": "natural", "h_w_per_m2k": 100.0}, params)
    for k in range(3):
        for j in range(4):
            assert natural[k][j] > forced[k][j] > given[k][j] > 0
            assert forced[k][j] == pytest.approx(natural[k][j] * 8.0 / 30.0, rel=1e-12)
            assert given[k][j] == pytest.approx(natural[k][j] * 8.0 / 100.0, rel=1e-12)
    assert ambient_resistances(3, 4, {"h_w_per_m2k": 8.0}, params) == natural


def test_h_is_that_of_the_parameters_that_are_given(tmp_path, params):
    other = load_thermal_parameters(written(tmp_path, with_values(h_w_per_m2k={"natural": 16.0, "forced": 30.0})(CELL)))
    assert ambient_resistances(1, 1, {}, other) == [[pytest.approx(FREE / 2, rel=1e-12)]]
    section = job_thermal_section(LUMPED, 1, 1, 25.0, other)
    assert section["h_w_per_m2k"] == 16.0 and section["r_ambient_k_per_w"] == [[pytest.approx(FREE / 2, rel=1e-8)]]
    assert section["parameters_sha256"] == other["sha256"] != params["sha256"]


def test_the_exposed_share_of_the_surface_never_falls_below_five_percent(params):
    hexagonal = ambient_resistances(3, 3, {"topology": "hexagonal", "cell_spacing_mm": 0.0}, params)
    assert hexagonal[1][1] == pytest.approx(FREE / 0.05, rel=1e-12)               # six neighbours that touch block every sector
    assert hexagonal[1][0] == pytest.approx(FREE * 6, rel=1e-9)                   # five of them leave one sector of six
    square = ambient_resistances(3, 3, {"topology": "square", "cell_spacing_mm": 0.0}, params)
    assert square[1][1] == pytest.approx(FREE / 0.05, rel=1e-12) and square[0][0] == pytest.approx(FREE / 0.5, rel=1e-12)
    assert max(v for row in hexagonal + square for v in row) == pytest.approx(20 * FREE, rel=1e-12)


def test_the_resistance_between_two_cells_grows_with_the_spacing_and_has_a_floor(params):
    at_2_mm = intercell_resistance({"cell_spacing_mm": 2.0}, params)
    assert at_2_mm == pytest.approx(0.002 / (0.026 * 0.25 * A_SIDE), rel=1e-12)   # the gap over k_air and a quarter of A_side
    assert at_2_mm == pytest.approx(66.6268731, rel=1e-8) and intercell_resistance(None, params) == at_2_mm
    values = [intercell_resistance({"cell_spacing_mm": s}, params) for s in (0.5, 1.0, 2.0, 5.0, 50.0)]
    assert values == sorted(values) and len(set(values)) == 5
    assert values[1] == pytest.approx(at_2_mm / 2, rel=1e-12)                     # in proportion to the gap
    floor = intercell_resistance({"cell_spacing_mm": 0.1}, params)
    for touching in (0.0, 0.05):                                                  # below 0.1 mm the gap counts as 0.1 mm
        assert intercell_resistance({"cell_spacing_mm": touching}, params) == floor
    assert floor == pytest.approx(0.0001 / (0.026 * 0.25 * A_SIDE), rel=1e-12) and floor == pytest.approx(3.33134365, rel=1e-8)
    hexagonal = intercell_resistance({"topology": "hexagonal", "cell_spacing_mm": 2.0}, params)
    assert hexagonal == pytest.approx(1.5 * at_2_mm, rel=1e-12)                   # a sixth of the surface, not a quarter
    assert intercell_resistance({"cell_spacing_mm": 2.0, "h_w_per_m2k": 100.0, "cooling": "forced"}, params) == at_2_mm


# ============================================================================================ the job
def test_no_thermal_section_without_a_thermal_model(monkeypatch, tmp_path):
    assert job_thermal_section(None, 3, 4, 25.0) is None and job_thermal_section({}, 3, 4, 25.0) is None
    assert job_thermal_section({"thermal_model": "none", "topology": "hexagonal", "h_w_per_m2k": 12.0}, 3, 4, 25.0) is None
    monkeypatch.setattr(pt, "THERMAL_FILE", tmp_path / "no_such_file.json")       # the data file is not read for that
    assert job_thermal_section(None, 3, 4, 25.0) is None
    with pytest.raises(ValueError, match="cannot be read"):
        job_thermal_section(LUMPED, 3, 4, 25.0)


def test_the_thermal_section_of_a_job(params):
    section = job_thermal_section(LUMPED, 3, 4, 25.0, params)
    corner, edge, inner = 49.427001, 84.2089646, 284.205256
    assert section == {
        "model": "lumped", "topology": "square", "cell_spacing_mm": 2.0, "cooling": "natural", "h_w_per_m2k": 8.0,
        "ambient_c": 25.0, "initial_temperature_c": 25.0, "temperature_source": "stimulus", "thermal_mass_j_per_k": 70.0,
        "r_ambient_k_per_w": [[corner, edge, edge, corner], [edge, inner, inner, edge], [corner, edge, edge, corner]],
        "r_intercell_k_per_w": 66.6268731, "r_intergroup_k_per_w": 66.6268731,
        "intergroup_paths": [[1, 1, 1], [1, 2, 2], [1, 3, 3], [1, 4, 4], [2, 1, 1], [2, 2, 2], [2, 3, 3], [2, 4, 4]],
        "parameters_sha256": params["sha256"],
        "assumptions": "layout exposure model, not validated against a measured pack"}
    assert list(section) == SECTION_KEYS and re.fullmatch(r"[0-9a-f]{64}", section["parameters_sha256"])
    assert json.loads(json.dumps(section)) == section                             # ready for JSON


def test_without_parameters_the_section_is_that_of_the_shipped_data_file(shipped):
    section = job_thermal_section(LUMPED, 3, 4, 25.0)
    assert section == job_thermal_section(LUMPED, 3, 4, 25.0, shipped) and list(section) == SECTION_KEYS
    assert section["parameters_sha256"] == hashlib.sha256(THERMAL_FILE.read_bytes()).hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", section["parameters_sha256"])
    assert section["h_w_per_m2k"] == shipped["h_w_per_m2k"]["natural"]
    assert [len(row) for row in section["r_ambient_k_per_w"]] == [4, 4, 4]


@pytest.mark.parametrize("ns, np_cells, topology", [(1, 1, "square"), (3, 4, "hexagonal"), (16, 8, "hexagonal"),
                                                    (2, 7, "square")])
def test_the_section_has_one_resistance_per_cell_and_numbers_of_nine_significant_digits(params, ns, np_cells, topology):
    options = {"thermal_model": "lumped", "topology": topology, "cell_spacing_mm": 1.7, "cooling": "forced", "ambient_c": 31.25,
               "temperature_source": "pack_max"}
    section = job_thermal_section(options, ns, np_cells, 22.123456789123, params)
    assert list(section) == SECTION_KEYS
    r = section["r_ambient_k_per_w"]
    assert len(r) == ns and all(len(row) == np_cells for row in r)
    exact = ambient_resistances(ns, np_cells, options, params)
    assert all(r[k][j] == pytest.approx(exact[k][j], rel=1e-8) for k in range(ns) for j in range(np_cells))
    assert section["r_intercell_k_per_w"] == pytest.approx(intercell_resistance(options, params), rel=1e-8)
    numbers = [section[key] for key in ("cell_spacing_mm", "h_w_per_m2k", "ambient_c", "initial_temperature_c",
                                        "thermal_mass_j_per_k", "r_intercell_k_per_w")] + [v for row in r for v in row]
    assert all(isinstance(v, float) and float(f"{v:.9g}") == v for v in numbers)
    assert (section["topology"], section["cooling"], section["h_w_per_m2k"]) == (topology, "forced", 30.0)
    assert (section["ambient_c"], section["initial_temperature_c"]) == (31.25, 22.1234568)
    assert (section["temperature_source"], section["cell_spacing_mm"]) == ("pack_max", 1.7)


def test_the_ambient_is_the_pack_temperature_unless_one_is_given(params):
    section = job_thermal_section(LUMPED, 3, 4, 40.0, params)
    assert (section["ambient_c"], section["initial_temperature_c"]) == (40.0, 40.0)
    section = job_thermal_section(LUMPED | {"ambient_c": 10}, 3, 4, 40.0, params)
    assert (section["ambient_c"], section["initial_temperature_c"]) == (10.0, 40.0)
    section = job_thermal_section(LUMPED | {"ambient_c": 0.0}, 3, 4, 40.0, params)             # 0 degC is a given ambient
    assert (section["ambient_c"], section["initial_temperature_c"]) == (0.0, 40.0)
    section = job_thermal_section(LUMPED | {"ambient_c": None}, 3, 4, -20, params)
    assert (section["ambient_c"], section["initial_temperature_c"]) == (-20.0, -20.0)
    assert isinstance(section["ambient_c"], float) and isinstance(section["initial_temperature_c"], float)


def test_the_same_input_gives_the_same_section(tmp_path, params):
    options = {"thermal_model": "lumped", "topology": "hexagonal", "cell_spacing_mm": 3.3, "h_w_per_m2k": 17.0}
    first = job_thermal_section(options, 16, 8, 23.4, params)
    second = job_thermal_section(dict(options), 16, 8, 23.4, dict(params))
    assert json.dumps(first) == json.dumps(second) and first is not second
    assert job_thermal_section(options | {"cell_spacing_mm": 3.4}, 16, 8, 23.4, params) != first
    other_bytes = tmp_path / "indented.json"                                      # the same numbers in a file of other bytes
    other_bytes.write_text(json.dumps(CELL, indent=2), encoding="utf-8")
    same_values = load_thermal_parameters(other_bytes)
    other = job_thermal_section(options, 16, 8, 23.4, same_values)
    assert other["parameters_sha256"] == same_values["sha256"] != first["parameters_sha256"]
    assert other | {"parameters_sha256": ""} == first | {"parameters_sha256": ""}                # everything else is the same


def test_a_section_needs_a_usable_temperature_and_parameters_that_name_their_file(params):
    for temperature in (float("nan"), float("inf"), "25", None, True):
        with pytest.raises(ValueError) as e:
            job_thermal_section(LUMPED, 3, 4, temperature, params)
        assert str(e.value) == f"the pack temperature must be a finite number (it is {temperature!r})"
    for not_loaded in (dict(CELL), params | {"sha256": "abc"}):
        with pytest.raises(ValueError) as e:
            job_thermal_section(LUMPED, 3, 4, 25.0, not_loaded)
        assert "does not name the file it was read from (sha256)" in str(e.value) and "load_thermal_parameters" in str(e.value)
    assert ambient_resistances(3, 4, LUMPED, dict(CELL)) == ambient_resistances(3, 4, LUMPED, params)   # no hash is needed there


def test_numbers_of_numpy_are_numbers_as_well(params):
    np = pytest.importorskip("numpy")
    options = {"thermal_model": "lumped", "cell_spacing_mm": np.float64(2.0), "ambient_c": np.int64(20)}
    section = job_thermal_section(options, np.int64(3), np.int32(4), np.float32(25.0), params)
    plain = {"thermal_model": "lumped", "cell_spacing_mm": 2.0, "ambient_c": 20}
    assert section == job_thermal_section(plain, 3, 4, 25.0, params)
    assert json.loads(json.dumps(section)) == section and type(section["ambient_c"]) is float
    assert all(type(v) is float for row in section["r_ambient_k_per_w"] for v in row)
    cells = cell_positions(np.int64(3), np.int64(4), "hexagonal", np.float64(2.0), np.float64(R_M))
    assert cells == cell_positions(3, 4, "hexagonal", 2.0, R_M)
    assert {type(v) for c in cells for v in c.values()} == {int, float}


# ============================================================================================ the picture
def png_size(png: bytes) -> tuple:
    """(width, height) in pixels, from the header of a PNG."""
    return struct.unpack(">II", png[16:24])


def drawn(monkeypatch, *arguments, **keywords):
    """(the matplotlib figure layout_png draws, the PNG it returns): the figure is caught when it is saved."""
    from matplotlib.figure import Figure
    figures, save = [], Figure.savefig

    def catch(self, *a, **k):
        figures.append(self)
        return save(self, *a, **k)
    monkeypatch.setattr(Figure, "savefig", catch)
    png = layout_png(*arguments, **keywords)
    (figure,) = figures
    return figure, png


def test_the_picture_of_the_layout_is_a_png_that_grows_with_the_layout(params, shipped):
    pytest.importorskip("matplotlib")
    small, large = layout_png(3, 4, {"topology": "square"}, params), layout_png(16, 8, {"topology": "hexagonal"}, params)
    assert small[:8] == PNG and large[:8] == PNG
    (width, height), (large_width, large_height) = png_size(small), png_size(large)
    assert large_width > width >= 400 and large_height > 2 * height             # 16 rows of 8 cells need more page than 3 of 4
    assert large_width <= 1250 and large_height <= 1500
    assert layout_png(3, 4, {"topology": "square"}, params) == small            # the same layout, the same bytes
    assert layout_png(3, 4, None, params) == small == layout_png(3, 4, LUMPED, params)     # the thermal model changes nothing
    assert layout_png(3, 4, {"topology": "hexagonal"}, params) != small != layout_png(3, 4, {"cell_spacing_mm": 6.0}, params)
    far_apart = layout_png(16, 8, {"topology": "hexagonal", "cell_spacing_mm": 50.0}, params)  # the page has an upper size
    assert far_apart[:8] == PNG and png_size(far_apart)[0] <= 1250 and png_size(far_apart)[1] <= 1500
    assert layout_png(3, 4, None) == layout_png(3, 4, None, shipped) and layout_png(3, 4, None)[:8] == PNG


def test_the_picture_shows_every_cell_at_its_place_with_its_number_in_the_colour_of_its_group(monkeypatch, params):
    pytest.importorskip("matplotlib")
    from matplotlib.colors import to_hex
    figure, png = drawn(monkeypatch, 3, 4, {"topology": "hexagonal"}, params)
    assert png[:8] == PNG and figure.dpi == 110
    (axes,) = figure.axes
    assert (axes.get_xlabel(), axes.get_ylabel(), axes.get_aspect()) == ("x [mm]", "y [mm]", 1.0)
    assert figure.texts[0].get_text() == "3S4P, hexagonal, spacing 2 mm"
    cells = cell_positions(3, 4, "hexagonal", 2.0, R_M)
    centres = [(p["x_mm"], p["y_mm"]) for p in cells]
    assert [(tuple(c.center), c.radius) for c in axes.patches] == [(centre, 10.5) for centre in centres]
    assert [t.get_position() for t in axes.texts] == centres
    assert [t.get_text() for t in axes.texts] == [f"{p['k']}-{p['j']}" for p in cells]
    fills = [to_hex(c.get_facecolor()) for c in axes.patches]
    assert fills == [pt.GROUP_COLOURS[p["k"] - 1][0] for p in cells] and len(set(fills)) == 3    # one colour per group
    (x_low, x_high), (y_low, y_high) = axes.get_xlim(), axes.get_ylim()
    assert x_low < -10.5 and x_high > 80.5 + 10.5 and y_low < -10.5 and y_high > 39.837169 + 10.5   # every cell is on the page


def test_a_large_pack_fits_into_the_picture_and_the_group_colours_repeat(monkeypatch, params):
    pytest.importorskip("matplotlib")
    from matplotlib.colors import to_hex
    figure, png = drawn(monkeypatch, 16, 8, {"topology": "hexagonal", "cell_spacing_mm": 2.5}, params)
    (axes,) = figure.axes
    assert png[:8] == PNG and figure.texts[0].get_text() == "16S8P, hexagonal, spacing 2.5 mm"
    assert len(axes.patches) == 16 * 8 and [t.get_text() for t in axes.texts][::127] == ["1-1", "16-8"]
    by_group = [to_hex(axes.patches[8 * k].get_facecolor()) for k in range(16)]
    assert len(pt.GROUP_COLOURS) == 8 and len({fill for fill, _ink in pt.GROUP_COLOURS}) == 8
    assert by_group == [fill for fill, _ink in pt.GROUP_COLOURS] * 2              # group 9 has the colour of group 1 again
    assert all(a != b for a, b in zip(by_group, by_group[1:]))                    # rows next to each other differ
    assert min(t.get_fontsize() for t in axes.texts) >= 6.0                       # the numbers stay readable


def test_the_picture_colours_the_cells_by_temperature_when_temperatures_are_given(monkeypatch, params):
    pytest.importorskip("matplotlib")
    from matplotlib.colors import to_hex
    temperatures = [[25.0 + 0.4 * k + 0.1 * j for j in range(4)] for k in range(3)]             # rising from cell to cell
    by_group = layout_png(3, 4, LUMPED, params)
    figure, png = drawn(monkeypatch, 3, 4, LUMPED, params, temperatures_c=temperatures)
    assert png[:8] == PNG and png != by_group
    axes, bar = figure.axes
    assert bar.get_ylabel() == "cell temperature [degC]" and (axes.get_xlabel(), axes.get_ylabel()) == ("x [mm]", "y [mm]")
    assert figure.texts[0].get_text() == "3S4P, square, spacing 2 mm"
    assert [t.get_text() for t in axes.texts] == [f"{k}-{j}" for k in (1, 2, 3) for j in (1, 2, 3, 4)]
    fills = [c.get_facecolor() for c in axes.patches]
    assert to_hex(fills[0]) == pt.TEMPERATURE_RAMP[0] and to_hex(fills[-1]) == pt.TEMPERATURE_RAMP[-1]
    light = [sum(fill[:3]) for fill in fills]
    assert all(a > b for a, b in zip(light, light[1:]))                           # a warmer cell is darker
    assert (axes.texts[0].get_color(), axes.texts[-1].get_color()) == ("#0b0b0b", "#ffffff")   # numbers that can be read on both
    assert layout_png(3, 4, LUMPED, params, temperatures_c=tuple(tuple(row) for row in temperatures)) == png
    one_temperature = layout_png(1, 4, {"cell_spacing_mm": 0.0}, params, temperatures_c=[[30.0] * 4])
    assert one_temperature[:8] == PNG
    warm_rows = [[20.0 + k + 0.1 * j for j in range(8)] for k in range(16)]
    large = layout_png(16, 8, {"topology": "hexagonal"}, params, temperatures_c=warm_rows)
    assert large[:8] == PNG and large != layout_png(16, 8, {"topology": "hexagonal"}, params)


@pytest.mark.parametrize("temperatures", [[[25.0] * 4] * 2, [[25.0] * 3] * 3, [[25.0, 25.0, 25.0, float("nan")]] * 3,
                                          [[25.0, "26", 25.0, 25.0]] * 3, [25.0] * 3, 25.0])
def test_temperatures_that_do_not_fit_the_pack_are_refused(params, temperatures):
    with pytest.raises(ValueError) as e:
        layout_png(3, 4, None, params, temperatures_c=temperatures)
    assert str(e.value) == "temperatures_c needs 3 lists of 4 finite numbers (one list per series group)"


def test_there_is_no_picture_without_matplotlib(monkeypatch, params):
    monkeypatch.setitem(sys.modules, "matplotlib", None)                          # importing matplotlib fails from here on
    assert layout_png(3, 4, None, params) is None
    assert layout_png(16, 8, {"topology": "hexagonal"}, params, temperatures_c=[[25.0] * 8] * 16) is None
    with pytest.raises(ValueError, match="topology must be one of"):              # the options are checked before that
        layout_png(3, 4, {"topology": "ring"}, params)


# ============================================================================================ the texts
def test_the_module_needs_only_the_standard_library_until_a_picture_is_drawn():
    tree = ast.parse(Path(pt.__file__).read_text(encoding="utf-8"))
    imported = {(node.module if isinstance(node, ast.ImportFrom) else name.name).split(".")[0]
                for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom)) for name in node.names}
    assert imported and imported <= set(sys.stdlib_module_names), imported


def test_the_texts_say_what_the_model_is_and_use_no_word_the_repository_keeps_out():
    text = " ".join(pt.__doc__.split())
    for words in ("This is not a validated model", "is an assumption of the project",
                  "It has not been compared with a measured pack", "are assumed where the ``provenance`` of that file says so",
                  "A_side = 2 pi r H", "b = clamp(1 - spacing / (2 r), 0, 1)", "A_exposed = A_side max(0.05, 1 - n s b)",
                  "R_ambient = 1 / (h A_exposed)", "R_intercell = max(spacing, 0.1 mm) / (k_air s A_side)"):
        assert words in text, words
    for function in (ambient_resistances, intercell_resistance, job_thermal_section, load_thermal_parameters):
        assert "not validated against a measured pack" in " ".join(function.__doc__.split()), function.__name__
    assert pt.ASSUMPTIONS == "layout exposure model, not validated against a measured pack"
    kept_out = {"anywhere_en": DEFAULT_LISTS["anywhere_en"] + DEFAULT_LISTS["near_reference_en"],
                "anywhere_ko": DEFAULT_LISTS["anywhere_ko"]}                      # also far from a standard or a regulation
    for file in (Path(pt.__file__), THERMAL_FILE, Path(__file__)):
        assert find_forbidden(file.read_text(encoding="utf-8"), lists=kept_out) == [], file.name


# ---------------------------------------------------------------------------------------------- paths between groups
def test_the_square_layout_pairs_the_cells_of_the_same_place():
    assert intergroup_paths(3, 4, "square", 2.0, R_M) == [[k, j, j] for k in (1, 2) for j in (1, 2, 3, 4)]
    assert intergroup_paths(1, 4, "square", 2.0, R_M) == [] and intergroup_paths(2, 1, "square", 0.0, R_M) == [[1, 1, 1]]


def test_the_hexagonal_layout_also_pairs_the_cell_the_shifted_row_brings_within_reach():
    # row 2 is shifted by half a pitch to the right: a cell of row 1 also touches the cell one place to the left in
    # row 2, and a cell of row 2 the cell one place to the right in row 3
    assert intergroup_paths(3, 3, "hexagonal", 2.0, R_M) == [
        [1, 1, 1], [1, 2, 1], [1, 2, 2], [1, 3, 2], [1, 3, 3],
        [2, 1, 1], [2, 1, 2], [2, 2, 2], [2, 2, 3], [2, 3, 3]]
    assert intergroup_paths(2, 1, "hexagonal", 2.0, R_M) == [[1, 1, 1]]


@pytest.mark.parametrize("topology", TOPOLOGIES)
@pytest.mark.parametrize("ns, np_cells", [(1, 1), (1, 5), (4, 1), (3, 4), (5, 3), (16, 8)])
def test_the_paths_are_the_neighbour_pairs_the_counts_are_made_of(topology, ns, np_cells):
    """Every neighbour pair is one path: next to each other in a row (the engine places those) or in two rows."""
    paths = intergroup_paths(ns, np_cells, topology, 1.5, R_M)
    assert paths == sorted(paths) and len({tuple(p) for p in paths}) == len(paths)
    ends = [[0] * np_cells for _ in range(ns)]
    for k in range(ns):
        for j in range(np_cells - 1):                    # the paths inside a row
            ends[k][j] += 1
            ends[k][j + 1] += 1
    for k, a, b in paths:
        assert 1 <= k < ns and 1 <= a <= np_cells and 1 <= b <= np_cells
        ends[k - 1][a - 1] += 1
        ends[k][b - 1] += 1
    assert ends == neighbour_counts(ns, np_cells, topology, 1.5, R_M)


def test_the_section_of_a_hexagonal_pack_names_its_paths(params):
    section = job_thermal_section(LUMPED | {"topology": "hexagonal"}, 2, 2, 25.0, params)
    assert section["intergroup_paths"] == [[1, 1, 1], [1, 2, 1], [1, 2, 2]]
    assert section["r_intergroup_k_per_w"] == section["r_intercell_k_per_w"]
    assert job_thermal_section(LUMPED, 1, 4, 25.0, params)["intergroup_paths"] == []
    # one cell per group: the layout has neighbours in the next group, but the job names no path (the engine has no
    # port for one in a group of one cell)
    assert intergroup_paths(4, 1, "square", 2.0, R_M) == [[1, 1, 1], [2, 1, 1], [3, 1, 1]]
    assert job_thermal_section(LUMPED, 4, 1, 25.0, params)["intergroup_paths"] == []
