"""Thermal numbers of the virtual pack: where the cells sit, how well each cell gives its heat to the air, how well
two neighbouring cells exchange heat, the checks of the user's options, and a picture of the layout.

The pack is Ns series groups of Np parallel LG M50T 21700 cells. In the thermal model every cell has one temperature
(a lumped thermal mass), gives its heat to the ambient air through a thermal resistance of its own, and exchanges
heat with its neighbouring cells, in its own group and in the next one, through one inter-cell resistance per pair.
MATLAB runs that model (engine/+bms_engine/build_harness.m, Thermal); this module computes the numbers the job gives
it (job_thermal_section). The cell tables do not depend on temperature, so the model changes temperatures only.
Nothing here reads a clock or draws a random number: the same input gives the same output.

This is not a validated model. The exposure model below is an assumption of the project about how the layout changes
the cooling of a cell. It has not been compared with a measured pack, and no measurement of a pack went into it. The
numbers of engine/thermal/m50t_thermal.json are assumed where the ``provenance`` of that file says so: the specific
heat and the two heat transfer coefficients are round, typical values, not measurements of this cell or of a pack.
The mass is the maximum weight of the product specification (tentative there), radius and height are the nominal
21700 format, and the conductivity is that of still air near room temperature. ``thermal_validity`` of the file is
null: there is no range in which the temperatures of this model were checked against a measurement.

The layout (cell_positions, neighbour_counts). Group k = 1 .. Ns is one row of cells and cell j = 1 .. Np its place
in the row. With the cell radius r and the spacing between the surfaces of two cells the pitch is p = 2 r + spacing,
and the centre of a cell is at

    square:     x = (j - 1) p                              y = (k - 1) p
    hexagonal:  x = (j - 1) p + ((k - 1) mod 2) p / 2      y = (k - 1) p sqrt(3) / 2

Two cells are neighbours when their centres are at most 1.01 p apart. A cell inside the pack has 4 neighbours in the
square layout and 6 in the hexagonal one, a cell at the edge has fewer, a single cell has none.

The exposure model (ambient_resistances). A cell gives heat to the air through the part of its side surface that no
neighbour blocks:

    A_side    = 2 pi r H                            the side surface; the two ends are not counted (holders cover them)
    s         = 1/4 (square) or 1/6 (hexagonal)     the share of the side surface that faces one neighbour
    b         = clamp(1 - spacing / (2 r), 0, 1)    how much of that sector the neighbour blocks: all of it when the
                                                    cells touch, nothing from a spacing of one cell diameter on
    A_exposed = A_side max(0.05, 1 - n s b)         n = the number of neighbours of the cell
    R_ambient = 1 / (h A_exposed)                   [K/W], h = the heat transfer coefficient to the air [W/(m2 K)]

The floor of 5 % keeps the resistance finite for a cell whose neighbours block every sector. h is one number for the
whole pack: the value the user sets, else the value of the data file for the cooling ("natural" or "forced").

The inter-cell resistance (intercell_resistance) is conduction through the air gap over one facing sector:

    R_intercell = max(spacing, 0.1 mm) / (k_air s A_side)        [K/W], the spacing in metres

with the conductivity of air k_air. The floor of 0.1 mm keeps it above zero for cells that touch. Every pair of
neighbours has one such path: two cells next to each other in a row (the engine places these itself) and two
neighbours of two rows (intergroup_paths lists these for the engine: in the square layout the cells of the same place,
in the hexagonal one also the cell that the shifted row brings within reach). The thermal mass of a cell is its mass
times its specific heat (thermal_mass_j_per_k).

What these formulas leave out: a temperature difference inside a cell, radiation, the air that warms up on its way
through the pack (one h and one ambient temperature hold for every cell), and the heat that the ends of a cell, the
holders, the tabs and the busbars carry.

The model "network" (addition of 2026-11-20) takes the numbers of a thermal network file of the pack repository's
layout editor instead of computing them here (network_job_section): the file holds the thermal mass of a cell, the
resistance of every cell to the ambient, one resistance per pair of cells that its model joins (in one group or in any
two groups) and, optionally, the resistance of every cell to a base plate. Those numbers are the pack repository's
estimate for comparing layouts, with the assumptions its ``assumptions`` sentence states; they were not compared with a
measured pack either. The engine joins the cells with exactly those paths (engine/+bms_engine/build_heat_paths.m) and
holds the plate at the ambient temperature.

Sensors and air (addition of 2026-11-20). A real pack carries temperature sensors on a few cells only. With a heat model
the options name the cells that carry one (``sensor_cells``, or for the model "network" the temperature sensors of the
layout file), and with the temperature source "sensor" the firmware gets the temperature of those cells: the hottest
of them while it is at or above the split temperature, the coldest below it. The firmware has one temperature input
(dut/interface/bms_dut_v2.h), so this one value serves both protections: the hottest sensor for over-temperature and
the coldest for under-temperature. The split is the middle of the OT and UT trip thresholds of the job's DUT
configuration (17.5 degC for the M50T set); the value differs from what two separate inputs would give only when the
sensors lie more than the distance from the split to a trip threshold apart (37.5 K for that set). The air may change
during a run (``ambient_profile``: linear between its points, held after the last); the base plate follows it.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import numbers
import re
from pathlib import Path
from typing import Optional

#: not in engine/plant: that folder holds the plant files of the cell stages (contract plant_file/1) and nothing else
THERMAL_FILE = Path(__file__).resolve().parents[1] / "engine" / "thermal" / "m50t_thermal.json"
#: relative file paths of the thermal options are relative to it
REPO_ROOT = Path(__file__).resolve().parents[1]
THERMAL_MODELS = ("none", "lumped", "network")
TOPOLOGIES = ("square", "hexagonal")
COOLING = ("natural", "forced")
#: the temperature source of a job: its stimulus, or the highest or the lowest cell temperature of the pack (those two
#: need the thermal model), or the temperature sensors on cells ("sensor", 2026-11-20: the hottest of them at and above
#: the split temperature, else the coldest; the options sensor_cells or, for the model "network", the temperature
#: sensors of the layout file)
TEMPERATURE_SOURCES = ("stimulus", "pack_max", "pack_min", "sensor")
#: h_w_per_m2k None: the value of the data file for ``cooling``; ambient_c None: the pack temperature of the job
OPTION_DEFAULTS = {"thermal_model": "none", "topology": "square", "cell_spacing_mm": 2.0, "cooling": "natural",
                   "h_w_per_m2k": None, "ambient_c": None, "temperature_source": "stimulus"}
LIMITS = {"cell_spacing_mm": (0.0, 50.0), "h_w_per_m2k": (1.0, 500.0), "ambient_c": (-40.0, 85.0)}
#: the options of the model "network" only: the thermal network file (required) and the layout file it was computed for
#: (optional; when given, it is checked and must be the layout the network file names), each a path, absolute or
#: relative to the repository root. With the model "network" the layout options above are not read. With the
#: temperature_source "sensor", temperature_sensor is the id of a temperature sensor of the network file that sits on a
#: cell: the firmware gets the temperature of that cell.
NETWORK_OPTION_DEFAULTS = {"network_file": None, "layout_file": None, "temperature_sensor": None}
NETWORK_FILE_OPTIONS = ("network_file", "layout_file")
#: the options of a pack with a heat model (either model): the cells that carry a temperature sensor ("k-j" or [k, j];
#: with the model "network" the temperature sensors of the layout file when none are given), and the air temperature
#: over the run {"t": [s, ...], "c": [degC, ...]} (linear between the points, held after the last; it replaces
#: ambient_c). Unknown with the model "none".
SENSING_OPTION_DEFAULTS = {"sensor_cells": None, "ambient_profile": None}
#: the split temperature of the temperature source "sensor" when the caller gives none: the middle of the OT and UT
#: trip thresholds of the M50T requirement set (55 and -20 degC)
DEFAULT_SPLIT_C = 17.5
#: the most points of an air temperature profile
MAX_PROFILE_POINTS = 200
CHOICES = {"thermal_model": THERMAL_MODELS, "topology": TOPOLOGIES, "cooling": COOLING,
           "temperature_source": TEMPERATURE_SOURCES}
#: the numbers a parameter file must hold, besides h_w_per_m2k with one value per cooling
PARAMETER_KEYS = ("mass_kg", "cp_j_per_kg_k", "radius_m", "height_m", "air_conductivity_w_per_m_k")
SECTOR_SHARE = {"square": 1.0 / 4.0, "hexagonal": 1.0 / 6.0}      # s: the side surface that faces one neighbour
NEIGHBOUR_REACH = 1.01                     # two cells are neighbours up to this many pitches between their centres
MIN_EXPOSED_SHARE = 0.05                   # the floor of the exposed share of the side surface
MIN_GAP_MM = 0.1                           # the floor of the air gap of the inter-cell resistance
SIGNIFICANT_DIGITS = 9                     # of every number of the job section
#: what the job section says about itself
ASSUMPTIONS = "layout exposure model, not validated against a measured pack"

PICTURE_DPI = 110
#: the fill of the cells of group 1, 2, ... in the picture and the ink of the number on it; the eight colours repeat
#: from group 9 on (rows next to each other never share a colour, and the number in a cell names its group)
GROUP_COLOURS = (("#2a78d6", "#ffffff"), ("#eb6834", "#ffffff"), ("#1baf7a", "#ffffff"), ("#eda100", "#0b0b0b"),
                 ("#e87ba4", "#ffffff"), ("#008300", "#ffffff"), ("#6250d6", "#ffffff"), ("#e34948", "#ffffff"))
#: the fill of the cells by temperature: one hue from the coldest cell (light) to the warmest (dark)
TEMPERATURE_RAMP = ("#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281",
                    "#0d366b")
DARK_INK_BELOW = 1.0 / 6.0                 # the light end of the ramp takes dark numbers, the rest white ones
PAGE, INK, TEXT, AXIS = "#ffffff", "#0b0b0b", "#52514e", "#c3c2b7"     # the page, the title, other text, axis lines


# ---------------------------------------------------------------------------------------------- the parameters
def _is_number(value) -> bool:
    """True for a finite number (a bool is none)."""
    return isinstance(value, numbers.Real) and not isinstance(value, bool) and math.isfinite(value)


def _shown(value) -> str:
    return "no value" if value is None else repr(value)


def _parameter_problem(data) -> Optional[str]:
    """Why ``data`` cannot be the thermal parameters, as the end of a sentence; None when it can."""
    if not isinstance(data, dict):
        return f"is not a map of names to values (it is a {type(data).__name__})"
    for key in PARAMETER_KEYS:
        if not _is_number(data.get(key)) or data[key] <= 0:
            return f"needs a positive number for {key} (it has {_shown(data.get(key))})"
    h = data.get("h_w_per_m2k")
    for name in COOLING:
        value = h.get(name) if isinstance(h, dict) else None
        if not _is_number(value) or value <= 0:
            return f"needs a positive number for h_w_per_m2k.{name} (it has {_shown(value)})"
    return None


def load_thermal_parameters(path=None) -> dict:
    """The thermal parameters of the cell from ``path`` (THERMAL_FILE when none is given): the content of the file
    plus ``sha256``, the SHA-256 of the bytes that were read. Raises ValueError with one sentence when the file cannot
    be read or a value cannot be used: mass_kg, cp_j_per_kg_k, radius_m, height_m, air_conductivity_w_per_m_k and
    h_w_per_m2k for each cooling must be positive, finite numbers. The ``provenance`` of the file says which of them
    are assumed; the file is not validated against a measured pack."""
    p = Path(path) if path is not None else THERMAL_FILE
    try:
        raw = p.read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as e:                  # a decoding error and a JSON error are ValueError
        raise ValueError(f"the thermal parameter file {p} cannot be read: {e}") from None
    problem = _parameter_problem(data)
    if problem:
        raise ValueError(f"the thermal parameter file {p} {problem}")
    return {**data, "sha256": hashlib.sha256(raw).hexdigest()}


def _parameters(parameters: Optional[dict]) -> dict:
    """The parameters a function works with: those of THERMAL_FILE when none are given, else the given ones, checked."""
    if parameters is None:
        return load_thermal_parameters()
    problem = _parameter_problem(parameters)
    if problem:
        raise ValueError(f"the thermal parameter set {problem}")
    return parameters


def _side_area_m2(parameters: dict) -> float:
    """A_side: the side surface of a cell, without its two ends."""
    return 2.0 * math.pi * parameters["radius_m"] * parameters["height_m"]


def thermal_mass_j_per_k(parameters: dict) -> float:
    """The thermal mass of one cell in J/K: its mass times its specific heat."""
    p = _parameters(parameters)
    return float(p["mass_kg"]) * float(p["cp_j_per_kg_k"])


# ---------------------------------------------------------------------------------------------- the options
def _size_problems(ns, np_cells) -> list[str]:
    return [f"{name} must be a whole number from 1 on (it is {value!r})" for name, value in (("ns", ns), ("np", np_cells))
            if not (isinstance(value, numbers.Integral) and not isinstance(value, bool) and value >= 1)]


def option_problems(options: Optional[dict], ns: int, np_cells: int) -> list[str]:
    """What is wrong with the thermal options of a pack of ``ns`` groups of ``np_cells`` cells, as English sentences;
    an empty list when nothing is. None and {} are fine: every option has a default (OPTION_DEFAULTS). A problem is
    an unknown key, a value that is not one of the allowed ones (CHOICES), a number that is not finite or lies outside
    LIMITS, a ``temperature_source`` other than "stimulus" while ``thermal_model`` is "none" (the pack then has no
    cell temperatures), and an ns or np that is no whole number from 1 on."""
    problems = []
    if options is None:
        options = {}
    if not isinstance(options, dict):
        problems.append(f"the thermal options must be a map of option names to values (they are a {type(options).__name__})")
        options = {}
    known = dict(OPTION_DEFAULTS)
    if options.get("thermal_model") in ("lumped", "network"):
        known.update(SENSING_OPTION_DEFAULTS)             # the sensors and the air: with a heat model only
    if options.get("thermal_model") == "network":
        known.update(NETWORK_OPTION_DEFAULTS)              # its file options: unknown with any other model
    for key in sorted((k for k in options if k not in known), key=str):
        problems.append(f"unknown thermal option {key!r} (the options are {', '.join(known)})")
    merged = {**OPTION_DEFAULTS, **{k: v for k, v in options.items() if k in OPTION_DEFAULTS}}
    for key, default in OPTION_DEFAULTS.items():
        value = merged[key]
        if key in CHOICES:
            if not (isinstance(value, str) and value in CHOICES[key]):
                problems.append(f"{key} must be one of {', '.join(CHOICES[key])} (it is {value!r})")
        elif not (value is None and default is None):
            low, high = LIMITS[key]
            if not _is_number(value) or not low <= value <= high:
                problems.append(f"{key} must be a number from {low:g} to {high:g} (it is {value!r})")
    if merged["thermal_model"] == "none" and merged["temperature_source"] in ("pack_max", "pack_min"):
        problems.append(f"temperature_source {merged['temperature_source']!r} needs the thermal_model 'lumped': with the "
                        "thermal_model 'none' the pack has no cell temperatures")
    model, source = merged["thermal_model"], merged["temperature_source"]
    cells = options.get("sensor_cells")
    if source == "sensor" and model == "none":
        problems.append("temperature_source 'sensor' needs a heat model (the thermal_model 'lumped' or 'network'): with "
                        "the thermal_model 'none' the pack has no cell temperatures")
    elif source == "sensor" and model == "lumped" and cells is None:
        problems.append("temperature_source 'sensor' needs sensor_cells: the cells that carry a temperature sensor, for "
                        "example ['2-2', '1-1']")
    if model in ("lumped", "network"):
        if cells is not None:
            if not _size_problems(ns, np_cells):
                try:
                    parse_cells(cells, ns, np_cells)
                except ValueError as e:
                    problems.append(str(e))
            if source != "sensor":
                problems.append("sensor_cells needs the temperature_source 'sensor'")
        profile = options.get("ambient_profile")
        if profile is not None:
            bad = profile_problem(profile)
            if bad:
                problems.append(bad)
            if options.get("ambient_c") is not None:
                problems.append("give ambient_c or ambient_profile, not both")
    if model == "network":
        for key in NETWORK_FILE_OPTIONS:
            value = options.get(key)
            if value is None and key == "network_file":
                problems.append("the thermal_model 'network' needs network_file: the thermal network file of the layout")
            elif value is not None and not (isinstance(value, str) and value.strip()):
                problems.append(f"{key} must be the path of a file (it is {value!r})")
        sensor = options.get("temperature_sensor")
        if sensor is not None and not (isinstance(sensor, str) and sensor.strip()):
            problems.append(f"temperature_sensor must be the id of a temperature sensor of the network file (it is {sensor!r})")
        elif sensor is not None and source != "sensor":
            problems.append(f"temperature_sensor {sensor!r} needs the temperature_source 'sensor'")
        elif sensor is not None and cells is not None:
            problems.append("give temperature_sensor or sensor_cells, not both")
    return problems + _size_problems(ns, np_cells)


def parse_cells(value, ns: int, np_cells: int) -> list[list[int]]:
    """The cells of ``value`` ("k-j" strings or [k, j] pairs) as [k, j] lists, in the given order. ValueError with one
    sentence for an empty list, a cell that is not written as one, a cell outside the pack, or a cell given twice."""
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"sensor_cells must be a list of cells such as ['2-2', '1-1'] (it is {value!r})")
    out = []
    for item in value:
        kj = None
        if isinstance(item, str):
            m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", item)
            kj = [int(m.group(1)), int(m.group(2))] if m else None
        elif (isinstance(item, (list, tuple)) and len(item) == 2
              and all(isinstance(v, numbers.Integral) and not isinstance(v, bool) for v in item)):
            kj = [int(item[0]), int(item[1])]
        if kj is None:
            raise ValueError(f"sensor_cells: {item!r} is no cell (write 'k-j', for example '2-2')")
        if not (1 <= kj[0] <= ns and 1 <= kj[1] <= np_cells):
            raise ValueError(f"sensor_cells: cell {kj[0]}-{kj[1]} is not in the {ns}S{np_cells}P pack")
        if kj in out:
            raise ValueError(f"sensor_cells: cell {kj[0]}-{kj[1]} is given twice")
        out.append(kj)
    return out


def profile_problem(value) -> Optional[str]:
    """Why ``value`` cannot be an air temperature profile {"t": [s, ...], "c": [degC, ...]}, as one sentence; None when
    it can: lists of the same length (1 to MAX_PROFILE_POINTS), finite numbers, t from 0 and increasing, every c within
    the limits of ambient_c."""
    if not isinstance(value, dict) or set(value) != {"t", "c"}:
        return f"ambient_profile must be a map {{t: [s, ...], c: [degC, ...]}} (it is {value!r})"
    times, temps = value["t"], value["c"]
    if not (isinstance(times, list) and isinstance(temps, list)) or not times or len(times) != len(temps) \
            or len(times) > MAX_PROFILE_POINTS:
        return f"ambient_profile needs lists t and c of the same length, 1 to {MAX_PROFILE_POINTS} points"
    if not all(_is_number(x) for x in times + temps):
        return "ambient_profile: every t and c must be a finite number"
    if times[0] != 0 or any(b <= a for a, b in zip(times, times[1:])):
        return "ambient_profile: t must start at 0 s and increase"
    low, high = LIMITS["ambient_c"]
    outside = [x for x in temps if not low <= x <= high]
    if outside:
        return f"ambient_profile: the air temperature must be from {low:g} to {high:g} degC (it has {outside[0]!r})"
    return None


def _with_sensing(section: dict, o: dict, cells: Optional[list], split_c: Optional[float]) -> dict:
    """``section`` with the keys of the sensors and of the air after temperature_source: ambient_profile (when the
    options give one; ambient_c is then its first value), temperature_cells and temperature_split_c (temperature
    source "sensor"). Without them the section is the one it was before 2026-11-20."""
    extra = {}
    if o.get("ambient_profile") is not None:
        prof = o["ambient_profile"]
        extra["ambient_profile"] = {"t": [_rounded(x) for x in prof["t"]], "c": [_rounded(x) for x in prof["c"]]}
        section["ambient_c"] = extra["ambient_profile"]["c"][0]
    if o["temperature_source"] == "sensor":
        extra["temperature_cells"] = [list(c) for c in cells]
        extra["temperature_split_c"] = _rounded(DEFAULT_SPLIT_C if split_c is None else float(split_c))
    if not extra:
        return section
    out = {}
    for key, value in section.items():
        out[key] = value
        if key == "temperature_source":
            out.update(extra)
    return out


def _resolve(options: Optional[dict], ns: int, np_cells: int, parameters: Optional[dict]) -> dict:
    """resolve_options with the h of ``parameters`` (of THERMAL_FILE when they are None and an h is needed)."""
    problems = option_problems(options, ns, np_cells)
    if problems:
        raise ValueError(problems[0])
    out = {**OPTION_DEFAULTS, **(options or {})}
    out["cell_spacing_mm"] = float(out["cell_spacing_mm"])
    if out["h_w_per_m2k"] is None:
        out["h_w_per_m2k"] = _parameters(parameters)["h_w_per_m2k"][out["cooling"]]
    out["h_w_per_m2k"] = float(out["h_w_per_m2k"])
    if out["ambient_c"] is not None:
        out["ambient_c"] = float(out["ambient_c"])
    return out


def resolve_options(options: Optional[dict], ns: int, np_cells: int) -> dict:
    """The options with the defaults filled in: every key of OPTION_DEFAULTS, the numbers as floats, and
    ``h_w_per_m2k`` as a number (the value given, else the value of the data file for the ``cooling``). ``ambient_c``
    stays None when none is given: the ambient is then the pack temperature of the job. Raises ValueError with the
    first sentence of option_problems."""
    return _resolve(options, ns, np_cells, None)


# ---------------------------------------------------------------------------------------------- the layout
def _pitch_mm(cell_spacing_mm: float, radius_m: float) -> float:
    """p: the distance between the centres of two cells next to each other in a row, in millimetres."""
    return 2000.0 * float(radius_m) + float(cell_spacing_mm)


def cell_positions(ns: int, np_cells: int, topology: str, cell_spacing_mm: float, radius_m: float) -> list[dict]:
    """The centres of the cells in millimetres, rounded to 6 decimals: one dict {"k", "j", "x_mm", "y_mm"} per cell,
    group by group (k = 1 .. ns outside, j = 1 .. np inside). The formulas are in the module docstring. Raises
    ValueError with one sentence for sizes, a topology, a spacing or a radius that give no layout."""
    problems = _size_problems(ns, np_cells)
    if not (isinstance(topology, str) and topology in TOPOLOGIES):
        problems.append(f"topology must be one of {', '.join(TOPOLOGIES)} (it is {topology!r})")
    if not _is_number(cell_spacing_mm) or cell_spacing_mm < 0:
        problems.append(f"cell_spacing_mm must be a number from 0 on (it is {cell_spacing_mm!r})")
    if not _is_number(radius_m) or radius_m <= 0:
        problems.append(f"radius_m must be a positive number (it is {radius_m!r})")
    if problems:
        raise ValueError(problems[0])
    pitch = _pitch_mm(cell_spacing_mm, radius_m)
    hexagonal = topology == "hexagonal"
    cells = []
    for k in range(1, ns + 1):
        for j in range(1, np_cells + 1):
            x = (j - 1) * pitch + (((k - 1) % 2) * pitch / 2.0 if hexagonal else 0.0)
            y = (k - 1) * pitch * math.sqrt(3.0) / 2.0 if hexagonal else (k - 1) * pitch
            cells.append({"k": k, "j": j, "x_mm": round(x, 6), "y_mm": round(y, 6)})
    return cells


def neighbour_counts(ns: int, np_cells: int, topology: str, cell_spacing_mm: float, radius_m: float) -> list[list[int]]:
    """The number of neighbours of every cell, as ns lists of np counts: the cells whose centre is at most 1.01 pitches
    away. Only the cells one row and one place away are looked at: in both layouts every other cell is more than 1.7
    pitches away."""
    cells = cell_positions(ns, np_cells, topology, cell_spacing_mm, radius_m)
    reach = NEIGHBOUR_REACH * _pitch_mm(cell_spacing_mm, radius_m)
    at = {(c["k"], c["j"]): (c["x_mm"], c["y_mm"]) for c in cells}
    around = [(dk, dj) for dk in (-1, 0, 1) for dj in (-1, 0, 1) if dk or dj]
    counts = []
    for k in range(1, ns + 1):
        row = []
        for j in range(1, np_cells + 1):
            x, y = at[(k, j)]
            others = [at[(k + dk, j + dj)] for dk, dj in around if (k + dk, j + dj) in at]
            row.append(sum(1 for ox, oy in others if math.hypot(ox - x, oy - y) <= reach))
        counts.append(row)
    return counts


def intergroup_paths(ns: int, np_cells: int, topology: str, cell_spacing_mm: float, radius_m: float) -> list[list[int]]:
    """The heat paths between neighbouring cells of two groups, as rows [k, a, b] = cell a of group k with cell b of
    group k + 1 (k = 1 .. ns - 1), sorted. The rule is that of neighbour_counts (centres at most 1.01 pitches apart):
    the square layout pairs the cells of the same place, the hexagonal one also the cell one place to the side that
    the shifted row brings within reach. Paths inside a group are not listed: the engine places one between every two
    cells next to each other in a row. A pack of one group has none."""
    cells = cell_positions(ns, np_cells, topology, cell_spacing_mm, radius_m)
    reach = NEIGHBOUR_REACH * _pitch_mm(cell_spacing_mm, radius_m)
    at = {(c["k"], c["j"]): (c["x_mm"], c["y_mm"]) for c in cells}
    paths = []
    for k in range(1, ns):
        for a in range(1, np_cells + 1):
            x, y = at[(k, a)]
            for b in (a - 1, a, a + 1):
                if (k + 1, b) in at and math.hypot(at[(k + 1, b)][0] - x, at[(k + 1, b)][1] - y) <= reach:
                    paths.append([k, a, b])
    return paths


# ---------------------------------------------------------------------------------------------- the resistances
def ambient_resistances(ns: int, np_cells: int, options: dict, parameters: dict) -> list[list[float]]:
    """The thermal resistance of every cell to the ambient air in K/W, as ns lists of np values, from the exposure
    model of the module docstring: R = 1 / (h A_side max(0.05, 1 - n s b)). ``options`` are the thermal options (the
    defaults fill what is missing; an h that is not given is that of ``parameters`` for the cooling), ``parameters``
    what load_thermal_parameters returns. An assumption, not validated against a measured pack."""
    p = _parameters(parameters)
    o = _resolve(options, ns, np_cells, p)
    share = SECTOR_SHARE[o["topology"]]
    blocked = min(1.0, max(0.0, 1.0 - o["cell_spacing_mm"] / (2000.0 * p["radius_m"])))
    conductance = o["h_w_per_m2k"] * _side_area_m2(p)                # of a cell with its whole side surface in the air
    return [[1.0 / (conductance * max(MIN_EXPOSED_SHARE, 1.0 - n * share * blocked)) for n in row]
            for row in neighbour_counts(ns, np_cells, o["topology"], o["cell_spacing_mm"], p["radius_m"])]


def intercell_resistance(options: dict, parameters: dict) -> float:
    """The thermal resistance between two neighbouring cells in K/W: conduction through the air gap over the sector
    in which they face each other, R = max(spacing, 0.1 mm) / (k_air s A_side). ``options`` and ``parameters`` as for
    ambient_resistances. An assumption, not validated against a measured pack."""
    p = _parameters(parameters)
    # resolved for a one-cell pack: only the layout options count here (not the sensors, the air or the source)
    layout = ("thermal_model", "topology", "cell_spacing_mm", "cooling", "h_w_per_m2k")
    o = _resolve({k: v for k, v in (options or {}).items() if k in layout}, 1, 1, p)
    gap_m = max(o["cell_spacing_mm"], MIN_GAP_MM) / 1000.0
    return gap_m / (p["air_conductivity_w_per_m_k"] * SECTOR_SHARE[o["topology"]] * _side_area_m2(p))


# ---------------------------------------------------------------------------------------------- the job
def _rounded(value: float) -> float:
    """``value`` with SIGNIFICANT_DIGITS significant digits, so that the JSON text of a job is stable (and 0.0, not -0.0)."""
    return float(f"{value:.{SIGNIFICANT_DIGITS}g}") + 0.0


def job_thermal_section(options: Optional[dict], ns: int, np_cells: int, pack_temperature_c: float,
                        parameters: Optional[dict] = None, *, split_c: Optional[float] = None) -> Optional[dict]:
    """The thermal section of a job, ready for JSON, or None when ``thermal_model`` is "none" (nothing is read then).

    ``pack_temperature_c`` is the pack temperature of the job: every cell starts at it, and it is the ambient
    temperature unless the options give an ``ambient_c`` (0 degC is a given value). ``parameters`` is what
    load_thermal_parameters returns (THERMAL_FILE when None); ``parameters_sha256`` names the file they were read
    from. The numbers have 9 significant digits. ``r_ambient_k_per_w`` holds ns lists of np values;
    ``r_intercell_k_per_w`` is the resistance between two neighbours of one group and ``r_intergroup_k_per_w`` the
    one between two neighbours of two groups (the same number: the model has one gap), along the ``intergroup_paths``
    [k, a, b]. A pack with one cell per group gets no such path: the engine cannot connect the cells of such groups,
    so each of its cells exchanges heat with the ambient only. ``assumptions`` says what the numbers are: the result
    of the layout exposure model, not validated against a measured pack. With the temperature source "sensor" the
    section also has ``temperature_cells`` (the cells of sensor_cells) and ``temperature_split_c`` (``split_c``, the
    middle of the OT and UT trip thresholds of the DUT configuration; DEFAULT_SPLIT_C when it is None), and with an
    ``ambient_profile`` that profile (_with_sensing). Raises ValueError with one sentence for options, a temperature or
    parameters that cannot be used."""
    problems = option_problems(options, ns, np_cells)
    if problems:
        raise ValueError(problems[0])
    if {**OPTION_DEFAULTS, **(options or {})}["thermal_model"] == "none":
        return None
    if not _is_number(pack_temperature_c):
        raise ValueError(f"the pack temperature must be a finite number (it is {pack_temperature_c!r})")
    if options["thermal_model"] == "network":
        return network_job_section(options, ns, np_cells, pack_temperature_c, split_c=split_c)
    p = _parameters(parameters)
    sha256 = p.get("sha256")
    if not (isinstance(sha256, str) and len(sha256) == 64 and set(sha256) <= set("0123456789abcdef")):
        raise ValueError("the thermal parameter set does not name the file it was read from (sha256): load it with "
                         "load_thermal_parameters")
    o = _resolve(options, ns, np_cells, p)
    temperature = float(pack_temperature_c)
    ambient = temperature if o["ambient_c"] is None else o["ambient_c"]
    between = _rounded(intercell_resistance(o, p))
    # one cell per group: the group the engine generates has no port for a heat path to another group, so such a pack
    # has none in this model (each cell exchanges heat with the ambient only) and the job names none
    paths = [] if int(np_cells) == 1 else intergroup_paths(int(ns), int(np_cells), o["topology"], o["cell_spacing_mm"],
                                                           p["radius_m"])
    section = {"model": o["thermal_model"], "topology": o["topology"], "cell_spacing_mm": _rounded(o["cell_spacing_mm"]),
               "cooling": o["cooling"], "h_w_per_m2k": _rounded(o["h_w_per_m2k"]), "ambient_c": _rounded(ambient),
               "initial_temperature_c": _rounded(temperature), "temperature_source": o["temperature_source"],
               "thermal_mass_j_per_k": _rounded(thermal_mass_j_per_k(p)),
               "r_ambient_k_per_w": [[_rounded(r) for r in row] for row in ambient_resistances(ns, np_cells, o, p)],
               "r_intercell_k_per_w": between, "r_intergroup_k_per_w": between, "intergroup_paths": paths,
               "parameters_sha256": sha256, "assumptions": ASSUMPTIONS}
    cells = parse_cells(o["sensor_cells"], ns, np_cells) if o.get("sensor_cells") is not None else None
    return _with_sensing(section, o, cells, split_c)


def _file_bytes(path_text: str, what: str, limit: int) -> tuple[Path, bytes]:
    """The bytes of the file a thermal option names (absolute, or relative to the repository root); ValueError with
    one sentence when it cannot be read or is larger than ``limit``."""
    path = Path(path_text)
    if not path.is_absolute():
        path = REPO_ROOT / path
    try:
        if path.stat().st_size > limit:
            raise ValueError(f"the {what} {path_text} is larger than {limit} bytes")
        return path, path.read_bytes()
    except OSError as e:                                 # the reason in English, not in the language of the system
        reason = "no such file" if isinstance(e, FileNotFoundError) else type(e).__name__
        raise ValueError(f"the {what} {path_text} cannot be read ({reason})") from None


def network_job_section(options: dict, ns: int, np_cells: int, pack_temperature_c: float, *,
                        split_c: Optional[float] = None) -> dict:
    """The thermal section of a job with the model "network": the numbers of the thermal network file that
    ``options["network_file"]`` names, checked for this pack (thermal_network_problems; with ``layout_file`` also that
    layout file, bms_core.pack_host.layout_problems, which must be the layout the network file names and whose sensors
    it lists). ``ambient_c`` and ``temperature_source`` are the options of OPTION_DEFAULTS; every cell starts at
    ``pack_temperature_c``, which is the ambient unless ``ambient_c`` is given; the base plate (when the file has one)
    is held at the ambient. The section names both files as the options give them and the SHA-256 of their bytes;
    the numbers are the file's, as it has them. With the temperature source "sensor" the sensors are the cells of
    ``sensor_cells``, else the cell of ``temperature_sensor``, else every temperature sensor of the file that sits on a
    cell; and the air may follow ``ambient_profile`` (_with_sensing). Raises ValueError with one sentence for options or
    files that cannot be used."""
    from bms_core.pack_host import LayoutError, layout_problems, read_layout

    problems = option_problems(options, ns, np_cells)
    if problems:
        raise ValueError(problems[0])
    o = {**OPTION_DEFAULTS, **NETWORK_OPTION_DEFAULTS, **SENSING_OPTION_DEFAULTS, **options}
    if o["thermal_model"] != "network":
        raise ValueError(f"network_job_section is for the thermal_model 'network' (it is {o['thermal_model']!r})")
    if not _is_number(pack_temperature_c):
        raise ValueError(f"the pack temperature must be a finite number (it is {pack_temperature_c!r})")
    temperature = float(pack_temperature_c)
    ambient = temperature if o["ambient_c"] is None else float(o["ambient_c"])
    path, data = _file_bytes(o["network_file"], "thermal network file", MAX_NETWORK_BYTES)
    read = read_thermal_network(data, path.name)
    header = layout_sha256 = None
    if o["layout_file"] is not None:
        from bms_core.pack_host import MAX_LAYOUT_BYTES

        lpath, ldata = _file_bytes(o["layout_file"], "layout file", MAX_LAYOUT_BYTES)
        try:
            layout = read_layout(ldata, lpath.name)
        except LayoutError as e:
            raise ValueError(f"the layout file {o['layout_file']}: {e}") from None
        bad = layout_problems(layout["header"], ns, np_cells)
        if bad:
            raise ValueError(f"the layout file {o['layout_file']}: {bad[0]}")
        header, layout_sha256 = layout["header"], layout["sha256"]
    bad = thermal_network_problems(read["network"], ns, np_cells, layout_header=header, layout_sha256=layout_sha256)
    if bad:
        raise ValueError(f"the thermal network file {o['network_file']}: {bad[0]}")
    n = read["network"]
    section = {"model": "network", "network_file": o["network_file"], "network_sha256": read["sha256"]}
    if o["layout_file"] is not None:
        section["layout_file"] = o["layout_file"]
    section.update({
        "layout_sha256": n["layout"]["sha256"], "ambient_c": _rounded(ambient), "initial_temperature_c": _rounded(temperature),
        "temperature_source": o["temperature_source"]})
    cells = None
    if o["temperature_source"] == "sensor":
        if o["sensor_cells"] is not None:
            cells = parse_cells(o["sensor_cells"], ns, np_cells)
        elif o["temperature_sensor"] is not None:
            cells = [sensor_cell(n, o["temperature_sensor"], o["network_file"])]
            section["temperature_sensor"] = o["temperature_sensor"]
        else:
            cells = [s["cell"] for s in temperature_sensors(n)]
            if not cells:
                raise ValueError(f"the thermal network file {o['network_file']} has no temperature sensor on a cell: "
                                 "name the cells with sensor_cells")
    section.update({
        "thermal_mass_j_per_k": n["thermal_mass_j_per_k"],
        "r_ambient_k_per_w": n["r_ambient_k_per_w"], "heat_paths": n["paths"], "r_plate_k_per_w": n["r_plate_k_per_w"],
        "parameters_sha256": n["parameters"]["sha256"], "assumptions": n["assumptions"]})
    return _with_sensing(section, o, cells, split_c)


def temperature_sensors(network: dict) -> list[dict]:
    """The temperature sensors of a checked thermal network that sit on a cell, in the file's order: {"id", "cell"}
    with cell [k, j]. A sensor at a free place of the layout, and a voltage sensor, are not among them."""
    return [{"id": s["id"], "cell": list(s["cell"])} for s in network.get("sensors") or []
            if s.get("kind") == "temperature" and s.get("cell") is not None]


def sensor_cell(network: dict, sensor_id: str, file_name: str = "the thermal network file") -> list[int]:
    """[k, j]: the cell the temperature sensor ``sensor_id`` of a checked network sits on. ValueError with one sentence
    for an id the file has not, a voltage sensor, or a sensor at a free place of the layout."""
    for s in network.get("sensors") or []:
        if s.get("id") != sensor_id:
            continue
        if s.get("kind") != "temperature":
            raise ValueError(f"the sensor {sensor_id!r} of {file_name} is a {s.get('kind')} sensor, not a temperature sensor")
        if s.get("cell") is None:
            raise ValueError(f"the sensor {sensor_id!r} of {file_name} sits at a free place of the layout, not on a cell: "
                             "the firmware can get the temperature of a sensor on a cell")
        return [int(s["cell"][0]), int(s["cell"][1])]
    usable = ", ".join(s["id"] for s in temperature_sensors(network)) or "none"
    raise ValueError(f"{file_name} has no sensor {sensor_id!r} (its temperature sensors on a cell: {usable})")


# ---------------------------------------------------------------------------------------------- the picture
def _temperature_rows(temperatures_c, ns: int, np_cells: int) -> list[list[float]]:
    try:
        rows = [list(row) for row in temperatures_c]
    except TypeError:
        rows = []
    if len(rows) != ns or any(len(row) != np_cells or not all(_is_number(v) for v in row) for row in rows):
        raise ValueError(f"temperatures_c needs {ns} lists of {np_cells} finite numbers (one list per series group)")
    return [[float(v) for v in row] for row in rows]


def layout_png(ns: int, np_cells: int, options: Optional[dict], parameters: Optional[dict] = None, *,
               temperatures_c=None) -> Optional[bytes]:
    """A picture of the layout as PNG bytes, or None when matplotlib is missing.

    One circle per cell at its position, with the radius of the cell, on millimetre axes of one scale; in each circle
    the number of its group and its number in the group ("k-j"). The cells of a group have one colour (GROUP_COLOURS).
    With ``temperatures_c`` (ns lists of np numbers in degC) the circles are coloured by temperature instead, a
    warmer cell darker (TEMPERATURE_RAMP), with a colour bar. The page grows with the layout, up to about 11 x 13
    inches at 110 dpi, where the cells are drawn smaller; in a layout too large for readable numbers the numbers are
    left out. ``options`` and ``parameters`` as for job_thermal_section; the picture is the same for every
    ``thermal_model``. Raises ValueError for options, parameters or temperatures that cannot be used."""
    p = _parameters(parameters)
    o = _resolve(options, ns, np_cells, p)
    temperatures = None if temperatures_c is None else _temperature_rows(temperatures_c, ns, np_cells)
    try:
        import matplotlib
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.cm import ScalarMappable
        from matplotlib.colors import LinearSegmentedColormap, Normalize
        from matplotlib.figure import Figure
        from matplotlib.patches import Circle
        from matplotlib.ticker import ScalarFormatter
    except Exception:  # noqa: BLE001 - matplotlib is missing or cannot be loaded: no picture
        return None
    radius = 1000.0 * p["radius_m"]
    cells = cell_positions(ns, np_cells, o["topology"], o["cell_spacing_mm"], p["radius_m"])
    rim = 1.35 * radius                                               # from the centre of an outer cell to the axis
    x_low, x_high = -rim, max(c["x_mm"] for c in cells) + rim
    y_low, y_high = -rim, max(c["y_mm"] for c in cells) + rim
    width, height = x_high - x_low, y_high - y_low
    # inches per millimetre: a cell is drawn 0.5 inch wide, smaller in a large layout, larger in a very small one
    scale = min(0.5 / (2.0 * radius), 9.0 / width, 12.0 / height)
    scale = max(scale, 1.8 / max(width, height))
    plot_w, plot_h = width * scale, height * scale
    if temperatures is not None and plot_h < 1.7:                     # the label of the colour bar runs along its side
        y_low, y_high = y_low - 0.5 * (1.7 - plot_h) / scale, y_high + 0.5 * (1.7 - plot_h) / scale
        plot_h = 1.7
    left, bottom, top, right = 0.72, 0.58, 0.62, (0.22 if temperatures is None else 1.15)      # the margins in inches
    page_w, page_h = max(left + plot_w + right, 4.2), bottom + plot_h + top
    on_page_pt = 2.0 * radius * scale * 72.0                          # the diameter of a cell on the page
    font = min(9.5, 0.72 * on_page_pt / (0.62 * len(f"{ns}-{np_cells}")))      # the longest number fits into the circle
    numbered = font >= 4.5
    note = "number in a cell: series group - cell of the group" if numbered else \
        "one colour per series group" if temperatures is None else ""
    with matplotlib.rc_context():                                     # the settings of the caller do not change the picture
        matplotlib.rcdefaults()
        fig = Figure(figsize=(page_w, page_h), dpi=PICTURE_DPI, facecolor=PAGE)
        FigureCanvasAgg(fig)
        ax = fig.add_axes((left / page_w, bottom / page_h, plot_w / page_w, plot_h / page_h))
        ax.set_facecolor(PAGE)
        ax.set_xlim(x_low, x_high)
        ax.set_ylim(y_low, y_high)
        ax.set_aspect("equal")
        norm = cmap = None
        if temperatures is not None:
            low, high = min(min(row) for row in temperatures), max(max(row) for row in temperatures)
            if high == low:                                           # one temperature: the middle of the ramp
                low, high = low - 0.5, high + 0.5
            norm = Normalize(low, high)
            cmap = LinearSegmentedColormap.from_list("cell_temperature", list(TEMPERATURE_RAMP))
        for c in cells:
            if temperatures is None:
                fill, ink = GROUP_COLOURS[(c["k"] - 1) % len(GROUP_COLOURS)]
            else:
                place = float(norm(temperatures[c["k"] - 1][c["j"] - 1]))
                fill, ink = cmap(place), (INK if place < DARK_INK_BELOW else "#ffffff")
            ax.add_patch(Circle((c["x_mm"], c["y_mm"]), radius, facecolor=fill, edgecolor="none"))
            if numbered:
                ax.text(c["x_mm"], c["y_mm"], f"{c['k']}-{c['j']}", ha="center", va="center", fontsize=font, color=ink)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(AXIS)
            ax.spines[side].set_linewidth(0.8)
        ax.tick_params(color=AXIS, labelcolor=TEXT, labelsize=8, length=3, width=0.8)
        ax.set_xlabel("x [mm]", fontsize=9, color=TEXT)
        ax.set_ylabel("y [mm]", fontsize=9, color=TEXT)
        fig.text(left / page_w, 1.0 - 0.16 / page_h, f"{ns}S{np_cells}P, {o['topology']}, spacing {o['cell_spacing_mm']:g} mm",
                 ha="left", va="top", fontsize=10.5, color=INK)
        fig.text(left / page_w, 1.0 - 0.38 / page_h, note, ha="left", va="top", fontsize=7.5, color=TEXT)
        if temperatures is not None:
            bar_axes = fig.add_axes(((left + plot_w + 0.18) / page_w, bottom / page_h, 0.16 / page_w, plot_h / page_h))
            bar = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=bar_axes, format=ScalarFormatter(useOffset=False))
            bar.outline.set_visible(False)
            bar.set_label("cell temperature [degC]", fontsize=9, color=TEXT)
            bar_axes.tick_params(color=AXIS, labelcolor=TEXT, labelsize=8, length=3, width=0.8)
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", dpi=PICTURE_DPI, metadata={"Software": None})
    return buffer.getvalue()


# ---------------------------------------------------------------------------------------------- files of the pack repository
#: The format of a thermal network file (``layouts/<name>.thermal.json`` of the pack repository): the numbers of the
#: heat network that the pack repository's model builds for one layout file (``thermal_model.network_from_layout``):
#: the thermal mass of a cell, the resistance of every cell to the ambient, one resistance per pair of cells that the
#: network joins, an optional base plate, and the steady state for 1 W in every cell as a reference. A draft, proposed
#: to the pack repository on 2026-11-19 (pull request #1 there); it becomes a contract of contracts/ when that
#: repository writes such files. Nothing that belongs to a run (heat, ambient, start temperature) is part of it.
NETWORK_SCHEMA_ID = "bms-sils/thermal-network/draft"
NETWORK_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": NETWORK_SCHEMA_ID,
    "title": "Thermal network of a layout (layouts/*.thermal.json), draft",
    "type": "object",
    "required": ["schema", "ns", "np", "layout", "parameters", "options", "thermal_mass_j_per_k", "r_ambient_k_per_w",
                 "paths", "r_plate_k_per_w", "sensors", "reference", "assumptions"],
    "additionalProperties": False,
    "$defs": {
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "name": {"type": "string", "pattern": "^[^/\\\\:]+$"},
        "index": {"type": "integer", "minimum": 1},
        "rows": {"type": "array", "minItems": 1,
                 "items": {"type": "array", "minItems": 1, "items": {"type": "number", "exclusiveMinimum": 0}}},
    },
    "properties": {
        "schema": {"const": NETWORK_SCHEMA_ID},
        "ns": {"$ref": "#/$defs/index"},
        "np": {"$ref": "#/$defs/index"},
        "layout": {"type": "object", "required": ["file", "sha256"], "additionalProperties": False,
                   "properties": {"file": {"$ref": "#/$defs/name"}, "sha256": {"$ref": "#/$defs/sha256"}}},
        "parameters": {"type": "object", "required": ["file", "sha256", "active"], "additionalProperties": False,
                       "properties": {"file": {"$ref": "#/$defs/name"}, "sha256": {"$ref": "#/$defs/sha256"},
                                      "active": {"enum": ["priors", "identified"]}}},
        "options": {"type": "object",
                    "required": ["cell_diameter_mm", "cell_height_mm", "gap_medium_k_w_per_m_k", "base_plate"],
                    "additionalProperties": False,
                    "properties": {"cell_diameter_mm": {"type": "number", "exclusiveMinimum": 0},
                                   "cell_height_mm": {"type": "number", "exclusiveMinimum": 0},
                                   "gap_medium_k_w_per_m_k": {"type": "number", "exclusiveMinimum": 0},
                                   "base_plate": {"type": "boolean"}}},
        "thermal_mass_j_per_k": {"type": "number", "exclusiveMinimum": 0},
        "r_ambient_k_per_w": {"$ref": "#/$defs/rows"},
        "paths": {"type": "array",
                  "items": {"type": "array", "minItems": 5, "maxItems": 5,
                            "prefixItems": [{"$ref": "#/$defs/index"}, {"$ref": "#/$defs/index"}, {"$ref": "#/$defs/index"},
                                            {"$ref": "#/$defs/index"}, {"type": "number", "exclusiveMinimum": 0}]}},
        "r_plate_k_per_w": {"type": ["number", "null"], "exclusiveMinimum": 0},
        "sensors": {"type": "array",
                    "items": {"type": "object", "required": ["id", "kind", "cell"], "additionalProperties": False,
                              "properties": {"id": {"type": "string", "minLength": 1},
                                             "kind": {"enum": ["temperature", "voltage"]},
                                             "cell": {"anyOf": [{"type": "null"},
                                                                {"type": "array", "minItems": 2, "maxItems": 2,
                                                                 "items": {"$ref": "#/$defs/index"}}]}}}},
        "reference": {"type": "object", "required": ["heat_w_per_cell", "ambient_c", "plate_c", "temp_cell_c"],
                      "additionalProperties": False,
                      "properties": {"heat_w_per_cell": {"const": 1}, "ambient_c": {"const": 25}, "plate_c": {"const": 25},
                                     "temp_cell_c": {"type": "array", "minItems": 1,
                                                     "items": {"type": "array", "minItems": 1, "items": {"type": "number"}}}}},
        "assumptions": {"type": "string", "minLength": 1},
    },
}
#: a thermal network of the largest pack (128 cells, a few hundred paths) is some 60 kB
MAX_NETWORK_BYTES = 4 * 1024 * 1024
#: how far the steady state that the numbers of a file give may lie from the reference the file states
NETWORK_TOLERANCE_K = 1e-6
#: how many paths a sentence about bad paths names
LISTED_PATHS = 6


def read_thermal_network(data, name: str = "the thermal network file") -> dict:
    """The thermal network file in ``data`` (its bytes): {"name", "bytes", "sha256", "network"}; the network is the
    JSON object as the file has it, not yet checked (thermal_network_problems). ValueError with one sentence for bytes
    that are no such file at all."""
    from bms_core.pack_host import _json_object

    network, sha256 = _json_object(data, name, MAX_NETWORK_BYTES, "thermal network file", error=ValueError)
    return {"name": name, "bytes": len(data), "sha256": sha256, "network": network}


def network_steady_state(network: dict, heat_w_per_cell, ambient_c: float, plate_c: Optional[float] = None) -> list[list[float]]:
    """The steady cell temperatures in degC of a thermal network without problems, as ns lists of np values:
    K T = Q + G_amb T_amb + G_plate T_plate with the conductance matrix K of the file's resistances. ``heat_w_per_cell``
    is one number for every cell or ns lists of np numbers; the plate (when the file has one) is at ``plate_c``, the
    ambient temperature when that is None."""
    import numpy as np

    ns, np_cells = int(network["ns"]), int(network["np"])
    n = ns * np_cells
    heat = np.full(n, float(heat_w_per_cell)) if _is_number(heat_w_per_cell) else \
        np.array(_temperature_rows(heat_w_per_cell, ns, np_cells), dtype=float).reshape(n)
    g_amb = 1.0 / np.array(network["r_ambient_k_per_w"], dtype=float).reshape(n)
    g_plate = 0.0 if network["r_plate_k_per_w"] is None else 1.0 / float(network["r_plate_k_per_w"])
    k = np.diag(g_amb + g_plate)
    for k1, j1, k2, j2, r in network["paths"]:
        a, b = (k1 - 1) * np_cells + (j1 - 1), (k2 - 1) * np_cells + (j2 - 1)
        g = 1.0 / float(r)
        k[a, a] += g
        k[b, b] += g
        k[a, b] -= g
        k[b, a] -= g
    plate = float(ambient_c) if plate_c is None else float(plate_c)
    t = np.linalg.solve(k, heat + g_amb * float(ambient_c) + g_plate * plate)
    return [[float(v) for v in t[row * np_cells:(row + 1) * np_cells]] for row in range(ns)]


def thermal_network_problems(network, ns: int, np_cells: int, *, layout_header: Optional[dict] = None,
                             layout_sha256: Optional[str] = None) -> list[str]:
    """What keeps ``network`` from being the thermal network of a pack of ``ns`` x ``np_cells`` cells, as sentences
    (empty: nothing). The schema NETWORK_SCHEMA; ns and np are the pack's; the resistances to the ambient and the
    reference have ns rows of np values; every path joins two cells of the pack, names the cell that comes first in
    the order (k, j) first, and the paths are sorted without a pair twice; with ``layout_sha256`` (of the layout file
    read with it) the file names that layout, and with ``layout_header`` (a layout without problems) its sensors are
    those of the layout; the steady state that the numbers give for 1 W in every cell lies within NETWORK_TOLERANCE_K
    of the reference the file states."""
    if not isinstance(network, dict):
        return [f"the thermal network is no JSON object (it is a {type(network).__name__})"]
    import jsonschema

    out = [f"{'/'.join(str(p) for p in e.absolute_path) or 'the file'}: {e.message}"
           for e in sorted(jsonschema.Draft202012Validator(NETWORK_SCHEMA).iter_errors(network),
                           key=lambda e: [str(p) for p in e.absolute_path])]
    if out:
        return out                                            # the rules below need the shape the schema states
    if (network["ns"], network["np"]) != (ns, np_cells):
        return [f"the thermal network is for {network['ns']}S{network['np']}P, the pack is {ns}S{np_cells}P"]
    for key, rows in (("r_ambient_k_per_w", network["r_ambient_k_per_w"]),
                      ("reference/temp_cell_c", network["reference"]["temp_cell_c"])):
        if len(rows) != ns or any(len(row) != np_cells for row in rows):
            out.append(f"{key}: needs {ns} rows of {np_cells} values")
    paths = network["paths"]
    bad = [p[:4] for p in paths if not (p[0] <= ns and p[2] <= ns and p[1] <= np_cells and p[3] <= np_cells)]
    if bad:
        out.append(f"paths that name a cell outside 1..{ns} x 1..{np_cells}: {bad[:LISTED_PATHS]}")
    backwards = [p[:4] for p in paths if not (p[0], p[1]) < (p[2], p[3])]
    if backwards:
        out.append(f"paths that do not name the cell that comes first in the order (k, j) first: {backwards[:LISTED_PATHS]}")
    pairs = [tuple(p[:4]) for p in paths]
    if pairs != sorted(pairs) or len(set(pairs)) != len(pairs):
        out.append("the paths are not sorted by (k1, j1, k2, j2), or a pair of cells appears twice")
    if layout_sha256 is not None and network["layout"]["sha256"] != layout_sha256:
        out.append(f"the thermal network was computed for the layout file {network['layout']['file']} "
                   f"(SHA-256 {network['layout']['sha256'][:12]}...), not for this one ({str(layout_sha256)[:12]}...)")
    if layout_header is not None:
        from bms_core.pack_host import layout_sensors

        expected = [{"id": s["id"], "kind": s["kind"], "cell": s["cell"]} for s in layout_sensors(layout_header)]
        if network["sensors"] != expected:
            out.append("the sensors of the thermal network are not those of the layout (id, kind and cell of each)")
    if out:
        return out
    temps = network_steady_state(network, 1.0, 25.0, 25.0)
    worst = max(abs(a - b) for row, ref in zip(temps, network["reference"]["temp_cell_c"]) for a, b in zip(row, ref))
    if worst > NETWORK_TOLERANCE_K:
        out.append(f"the numbers of the file give a steady state up to {worst:.3g} K away from the reference it states "
                   f"(at most {NETWORK_TOLERANCE_K:g} K): the reference and the numbers do not belong together")
    return out


def layout_file_png(header: dict, *, temperatures_c=None, title: str = "") -> Optional[bytes]:
    """A picture of the layout of a layout file (a header without problems, bms_core.pack_host.layout_problems) as PNG
    bytes, or None when matplotlib is missing: every cell at the position the file gives, with the diameter of its
    body (``plugin.cell_diameter_mm``) or of the parameter file, numbered "k-j" and coloured by group, or by
    temperature with ``temperatures_c`` (ns lists of np numbers); a temperature sensor drawn as a ring and a voltage
    sensor as a square, each with its id. The axes are those of the file: millimetres from the lower left inner corner
    of the housing, which is drawn when the body gives its size."""
    from bms_core.pack_host import cell_diameter_mm, layout_cells, layout_sensors

    ns, np_cells = int(header["ns"]), int(header["np"])
    temperatures = None if temperatures_c is None else _temperature_rows(temperatures_c, ns, np_cells)
    try:
        import matplotlib
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.cm import ScalarMappable
        from matplotlib.colors import LinearSegmentedColormap, Normalize
        from matplotlib.figure import Figure
        from matplotlib.patches import Circle, Rectangle
        from matplotlib.ticker import ScalarFormatter
    except Exception:  # noqa: BLE001 - matplotlib is missing or cannot be loaded: no picture
        return None
    cells, sensors = layout_cells(header), layout_sensors(header)
    radius = (cell_diameter_mm(header) or 2000.0 * _parameters(None)["radius_m"]) / 2.0
    body = header.get("plugin") if isinstance(header.get("plugin"), dict) else {}
    housing = body.get("housing") if isinstance(body.get("housing"), dict) else {}
    box = (housing.get("width_mm"), housing.get("height_mm"))
    box = box if all(_is_number(v) and v > 0 for v in box) else None
    xs = [c["x_mm"] for c in cells] + [s["x_mm"] for s in sensors]
    ys = [c["y_mm"] for c in cells] + [s["y_mm"] for s in sensors]
    rim = 1.35 * radius
    x_low, x_high = min(xs) - rim, max(xs) + rim
    y_low, y_high = min(ys) - rim, max(ys) + rim
    if box:
        x_low, x_high = min(x_low, -0.1 * rim), max(x_high, box[0] + 0.1 * rim)
        y_low, y_high = min(y_low, -0.1 * rim), max(y_high, box[1] + 0.1 * rim)
    width, height = x_high - x_low, y_high - y_low
    scale = max(min(0.5 / (2.0 * radius), 9.0 / width, 12.0 / height), 1.8 / max(width, height))
    plot_w, plot_h = width * scale, height * scale
    if temperatures is not None and plot_h < 1.7:
        y_low, y_high = y_low - 0.5 * (1.7 - plot_h) / scale, y_high + 0.5 * (1.7 - plot_h) / scale
        plot_h = 1.7
    left, bottom, top, right = 0.72, 0.58, 0.62, (0.22 if temperatures is None else 1.15)
    page_w, page_h = max(left + plot_w + right, 4.2), bottom + plot_h + top
    on_page_pt = 2.0 * radius * scale * 72.0
    font = min(9.5, 0.72 * on_page_pt / (0.62 * len(f"{ns}-{np_cells}")))
    numbered = font >= 4.5
    with matplotlib.rc_context():                                     # the settings of the caller do not change the picture
        matplotlib.rcdefaults()
        fig = Figure(figsize=(page_w, page_h), dpi=PICTURE_DPI, facecolor=PAGE)
        FigureCanvasAgg(fig)
        ax = fig.add_axes((left / page_w, bottom / page_h, plot_w / page_w, plot_h / page_h))
        ax.set_facecolor(PAGE)
        ax.set_xlim(x_low, x_high)
        ax.set_ylim(y_low, y_high)
        ax.set_aspect("equal")
        if box:
            ax.add_patch(Rectangle((0.0, 0.0), box[0], box[1], facecolor="none", edgecolor=TEXT, linewidth=1.0))
        norm = cmap = None
        if temperatures is not None:
            low, high = min(min(row) for row in temperatures), max(max(row) for row in temperatures)
            if high == low:                                           # one temperature: the middle of the ramp
                low, high = low - 0.5, high + 0.5
            norm = Normalize(low, high)
            cmap = LinearSegmentedColormap.from_list("cell_temperature", list(TEMPERATURE_RAMP))
        for c in cells:
            if temperatures is None:
                fill, ink = GROUP_COLOURS[(c["k"] - 1) % len(GROUP_COLOURS)]
            else:
                place = float(norm(temperatures[c["k"] - 1][c["j"] - 1]))
                fill, ink = cmap(place), (INK if place < DARK_INK_BELOW else "#ffffff")
            ax.add_patch(Circle((c["x_mm"], c["y_mm"]), radius, facecolor=fill, edgecolor="none"))
            if numbered:
                ax.text(c["x_mm"], c["y_mm"], f"{c['k']}-{c['j']}", ha="center", va="center", fontsize=font, color=ink)
        mark = 0.3 * radius
        for s in sensors:            # a sensor on a cell below the number of the cell, one at a free place at its place
            x, y = s["x_mm"], s["y_mm"] - (0.6 * radius if s["cell"] is not None else 0.0)
            if s["kind"] == "temperature":
                ax.add_patch(Circle((x, y), mark, facecolor=PAGE, edgecolor=INK, linewidth=0.9))
            else:
                ax.add_patch(Rectangle((x - mark, y - mark), 2 * mark, 2 * mark, facecolor=PAGE, edgecolor=INK, linewidth=0.9))
            ax.text(x, y, s["id"], ha="center", va="center", fontsize=max(4.0, 0.55 * font), color=INK)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(AXIS)
            ax.spines[side].set_linewidth(0.8)
        ax.tick_params(color=AXIS, labelcolor=TEXT, labelsize=8, length=3, width=0.8)
        ax.set_xlabel("x [mm]", fontsize=9, color=TEXT)
        ax.set_ylabel("y [mm]", fontsize=9, color=TEXT)
        fig.text(left / page_w, 1.0 - 0.16 / page_h, title or f"{ns}S{np_cells}P, layout file", ha="left", va="top",
                 fontsize=10.5, color=INK)
        fig.text(left / page_w, 1.0 - 0.38 / page_h, "ring: temperature sensor, square: voltage sensor" if sensors else "",
                 ha="left", va="top", fontsize=7.5, color=TEXT)
        if temperatures is not None:
            bar_axes = fig.add_axes(((left + plot_w + 0.18) / page_w, bottom / page_h, 0.16 / page_w, plot_h / page_h))
            bar = fig.colorbar(ScalarMappable(norm=norm, cmap=cmap), cax=bar_axes, format=ScalarFormatter(useOffset=False))
            bar.outline.set_visible(False)
            bar.set_label("cell temperature [degC]", fontsize=9, color=TEXT)
            bar_axes.tick_params(color=AXIS, labelcolor=TEXT, labelsize=8, length=3, width=0.8)
        buffer = io.BytesIO()
        fig.savefig(buffer, format="png", dpi=PICTURE_DPI, metadata={"Software": None})
    return buffer.getvalue()
