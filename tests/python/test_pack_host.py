"""Files of the pack repository that the platform reads (bms_core/pack_host.py, bms_core/pack_thermal.py): the layout
file of the layout editor (contract C28, contracts/layout/1/) and the thermal network file of a layout (draft format
bms_core.pack_thermal.NETWORK_SCHEMA).

The test files (tests/fixtures/pack_layout/) are the two layouts of the pack repository's pull request #1, byte for
byte, and their thermal networks, computed with that pull request's own model. Expectations:

* a layout file is read from its bytes; bytes that are no layout file are refused with one sentence, and the identity
  of a file is the SHA-256 of its bytes;
* the rules of the contract hold for both layouts, and every rule that a layout can break is said: the schema (an
  unknown field of a cell or a sensor included), a pack of another size, a missing or doubled (k, j), doubled ids, a
  sensor on no cell, a SHA-256 that is not the one a job names;
* a thermal network file holds for its layout; the reference it states is the steady state its own numbers give, and
  a file whose numbers or layout do not belong together is said;
* the pictures are the same bytes for the same input.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from bms_core import pack_host as ph
from bms_core import pack_thermal as pt

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "pack_layout"
LAYOUTS = {"3s4p_grid": (3, 4), "4s3p_staggered": (4, 3)}
PNG = b"\x89PNG\r\n\x1a\n"


def _layout(name: str) -> dict:
    return ph.read_layout((FIXTURES / f"{name}.layout.json").read_bytes(), f"{name}.layout.json")


def _network(name: str) -> dict:
    return pt.read_thermal_network((FIXTURES / f"{name}.thermal.json").read_bytes(), f"{name}.thermal.json")


# ---------------------------------------------------------------------------------------------- layout files
@pytest.mark.parametrize("name", sorted(LAYOUTS))
def test_the_layouts_of_the_layout_editor_hold_the_contract(name):
    ns, np_ = LAYOUTS[name]
    layout = _layout(name)
    data = (FIXTURES / f"{name}.layout.json").read_bytes()
    assert layout["sha256"] == hashlib.sha256(data).hexdigest() and layout["bytes"] == len(data)
    assert ph.layout_problems(layout["header"], ns, np_, layout["sha256"], file_sha256=layout["sha256"]) == []
    cells = ph.layout_cells(layout["header"])
    assert [(c["k"], c["j"]) for c in cells] == [(k, j) for k in range(1, ns + 1) for j in range(1, np_ + 1)]
    assert ph.cell_diameter_mm(layout["header"]) == 21.44


def test_bytes_that_are_no_layout_file_are_refused_with_a_sentence():
    good = (FIXTURES / "3s4p_grid.layout.json").read_bytes()
    for data, words in ((b"\xef\xbb\xbf" + good, "starts with a byte-order mark"), (b"\xff\xfe{}", "is not UTF-8 text"),
                        (b'{"schema": ', "is no JSON text"), (b"[1, 2]", "is no JSON object (it is a list)"),
                        (b" " * (ph.MAX_LAYOUT_BYTES + 1), "a layout file has at most")):
        with pytest.raises(ph.LayoutError, match=re.escape(words)):
            ph.read_layout(data, "x.layout.json")
    with pytest.raises(ph.LayoutError, match="is read from its bytes"):
        ph.read_layout("{}", "x.layout.json")


def _changed(change) -> dict:
    header = copy.deepcopy(_layout("3s4p_grid")["header"])
    change(header)
    return header


@pytest.mark.parametrize("change, words", [
    (lambda h: h["cells"][0].update(note="x"), "cells/0: Additional properties are not allowed ('note' was unexpected)"),
    (lambda h: h["sensors"][0].update(range=1), "sensors/0: Additional properties are not allowed ('range' was unexpected)"),
    (lambda h: h.update(housing="box"), "the header: Additional properties are not allowed ('housing' was unexpected)"),
    (lambda h: h.update(units="cm"), "units: 'mm' was expected"),
    (lambda h: h["sensors"][0].update(kind="current"), "sensors/0/kind: 'current' is not one of ['temperature', 'voltage']"),
    (lambda h: h["cells"][1].update(k=1, j=1), "(k, j) given more than once: (1, 1)"),
    (lambda h: h["cells"].pop(5), "no cell for (k, j): (2, 2)"),
    (lambda h: h["cells"][0].update(k=4), "(k, j) outside 1..3 x 1..4: (4, 1)"),
    (lambda h: h["cells"][1].update(id=h["cells"][0]["id"]), "cell id used more than once: c1_1"),
    (lambda h: h["sensors"].append(dict(h["sensors"][0])), "sensor id used more than once: t1"),
    (lambda h: h["sensors"][0].update(at="c9_9"), "sensor on no cell of the layout: t1 ('c9_9')"),
], ids=["unknown cell field", "unknown sensor field", "unknown top-level field", "units", "sensor kind", "(k, j) twice",
        "(k, j) missing", "(k, j) outside", "cell id twice", "sensor id twice", "sensor on no cell"])
def test_every_rule_of_the_contract_that_a_layout_breaks_is_said(change, words):
    assert words in ph.layout_problems(_changed(change), 3, 4)


def test_a_layout_of_another_pack_or_another_file_is_said():
    layout = _layout("3s4p_grid")
    problems = ph.layout_problems(layout["header"], 3, 3)
    assert problems[0] == "the layout is for 3S4P, the pack is 3S3P"
    assert "(k, j) outside 1..3 x 1..3: (1, 4), (2, 4), (3, 4)" in problems
    assert ph.layout_problems(layout["header"], 3, 4, "0" * 64, file_sha256=layout["sha256"]) == [
        f"the SHA-256 of the file is {layout['sha256'][:12]}..., the run names 000000000000..."]
    assert ph.layout_problems(layout["header"], 3, 4, "0" * 64) == []        # no bytes given: nothing to compare
    assert ph.layout_problems([1], 3, 4) == ["the layout is no JSON object (it is a list)"]
    many = ph.layout_problems(_changed(lambda h: h.update(cells=h["cells"][:1])), 3, 4)
    assert "no cell for (k, j): (1, 2), (1, 3), (1, 4), (2, 1), (2, 2), (2, 3), (2, 4), (3, 1) and 3 more" in many


def test_the_sensors_of_a_layout_are_on_their_cells_or_at_their_place():
    sensors = ph.layout_sensors(_layout("3s4p_grid")["header"])
    assert [(s["id"], s["kind"], s["cell"]) for s in sensors] == [("t1", "temperature", [2, 2]), ("v1", "voltage", None)]
    cell = next(c for c in ph.layout_cells(_layout("3s4p_grid")["header"]) if (c["k"], c["j"]) == (2, 2))
    assert (sensors[0]["x_mm"], sensors[0]["y_mm"]) == (cell["x_mm"], cell["y_mm"])


# ---------------------------------------------------------------------------------------------- thermal network files
@pytest.mark.parametrize("name", ["3s4p_grid", "3s4p_grid_plate", "4s3p_staggered"])
def test_the_thermal_networks_hold_for_their_layouts(name):
    layout_name = name.replace("_plate", "")
    ns, np_ = LAYOUTS[layout_name]
    layout, net = _layout(layout_name), _network(name)
    assert pt.thermal_network_problems(net["network"], ns, np_, layout_header=layout["header"], layout_sha256=layout["sha256"]) == []
    n = net["network"]
    assert n["layout"] == {"file": f"{layout_name}.layout.json", "sha256": layout["sha256"]}
    reference = pt.network_steady_state(n, 1.0, 25.0, 25.0)
    assert max(abs(a - b) for r, s in zip(reference, n["reference"]["temp_cell_c"]) for a, b in zip(r, s)) < 1e-6


def test_the_numbers_of_the_networks_are_those_of_the_pack_repositorys_model():
    """The values the brief to the pack repository states (computed with its pull request #1, commit 78aebf1)."""
    grid, staggered = _network("3s4p_grid")["network"], _network("4s3p_staggered")["network"]
    assert grid["thermal_mass_j_per_k"] == 67.1472 and grid["r_ambient_k_per_w"][1][1] == 16.9352547
    assert len(grid["paths"]) == 29 and grid["paths"][0] == [1, 1, 1, 2, 74.1210184] and grid["paths"][2] == [1, 1, 2, 2, 173.368192]
    assert grid["reference"]["temp_cell_c"][1][1] == 38.6767084
    assert len(staggered["paths"]) == 38 and sum(1 for p in staggered["paths"] if abs(p[0] - p[2]) > 1) == 6
    assert staggered["reference"]["temp_cell_c"][1][1] == 42.3139781
    assert _network("3s4p_grid_plate")["network"]["r_plate_k_per_w"] == 7.1942446
    # the heat of 1 W in every cell leaves through the ambient (and the plate): the network loses nothing
    for name in ("3s4p_grid", "3s4p_grid_plate", "4s3p_staggered"):
        n = _network(name)["network"]
        temps = pt.network_steady_state(n, 1.0, 25.0)
        plate = 0.0 if n["r_plate_k_per_w"] is None else 1.0 / n["r_plate_k_per_w"]
        out = sum((t - 25.0) * (1.0 / r + plate) for row_t, row_r in zip(temps, n["r_ambient_k_per_w"]) for t, r in zip(row_t, row_r))
        assert out == pytest.approx(n["ns"] * n["np"], rel=1e-9)


def _net_changed(change, name: str = "3s4p_grid") -> dict:
    n = copy.deepcopy(_network(name)["network"])
    change(n)
    return n


@pytest.mark.parametrize("change, words", [
    (lambda n: n.update(extra=1), "the file: Additional properties are not allowed ('extra' was unexpected)"),
    (lambda n: n["paths"][0].__setitem__(4, -1.0), "paths/0/4: -1.0 is less than or equal to the minimum of 0"),
    (lambda n: n["r_ambient_k_per_w"].pop(), "r_ambient_k_per_w: needs 3 rows of 4 values"),
    (lambda n: n["paths"][0].__setitem__(2, 9), "paths that name a cell outside 1..3 x 1..4: [[1, 1, 9, 2]]"),
    (lambda n: n["paths"].__setitem__(0, [1, 2, 1, 1, 74.1210184]), "paths that do not name the cell that comes first"),
    (lambda n: n["paths"].reverse(), "the paths are not sorted by (k1, j1, k2, j2), or a pair of cells appears twice"),
    (lambda n: n["sensors"].pop(), "the sensors of the thermal network are not those of the layout"),
    (lambda n: n["paths"][0].__setitem__(4, 7.41210184), "the reference and the numbers do not belong together"),
    (lambda n: n["layout"].update(sha256="0" * 64), "the thermal network was computed for the layout file 3s4p_grid.layout.json"),
], ids=["unknown key", "negative resistance", "rows", "path outside", "path backwards", "paths unsorted", "sensors",
        "reference", "other layout"])
def test_a_thermal_network_that_does_not_belong_together_is_said(change, words):
    layout = _layout("3s4p_grid")
    problems = pt.thermal_network_problems(_net_changed(change), 3, 4, layout_header=layout["header"],
                                           layout_sha256=layout["sha256"])
    assert any(words in p for p in problems), problems


def test_a_thermal_network_of_another_pack_is_said():
    n = _network("4s3p_staggered")["network"]
    assert pt.thermal_network_problems(n, 3, 4) == ["the thermal network is for 4S3P, the pack is 3S4P"]
    assert pt.thermal_network_problems("x", 3, 4) == ["the thermal network is no JSON object (it is a str)"]
    with pytest.raises(ValueError, match="is no JSON object"):
        pt.read_thermal_network(b"[]", "x.thermal.json")


def test_the_steady_state_follows_heat_ambient_and_plate():
    n = _network("3s4p_grid_plate")["network"]
    at_25 = pt.network_steady_state(n, 1.0, 25.0)
    warmer = pt.network_steady_state(n, 1.0, 35.0)
    assert all(abs((b - a) - 10.0) < 1e-9 for ra, rb in zip(at_25, warmer) for a, b in zip(ra, rb))   # a linear network
    cold_plate = pt.network_steady_state(n, 1.0, 25.0, 15.0)
    assert all(b < a for ra, rb in zip(at_25, cold_plate) for a, b in zip(ra, rb))
    double = pt.network_steady_state(n, [[2.0] * 4] * 3, 25.0)
    assert all(abs((d - 25.0) - 2.0 * (a - 25.0)) < 1e-9 for ra, rd in zip(at_25, double) for a, d in zip(ra, rd))


# ---------------------------------------------------------------------------------------------- pictures
def test_the_picture_of_a_layout_file_is_the_same_for_the_same_input():
    header = _layout("4s3p_staggered")["header"]
    png = pt.layout_file_png(header)
    if png is None:
        pytest.skip("matplotlib is not installed")
    assert png[:8] == PNG and png == pt.layout_file_png(header)
    temps = pt.network_steady_state(_network("4s3p_staggered")["network"], 1.0, 25.0)
    warm = pt.layout_file_png(header, temperatures_c=temps)
    assert warm[:8] == PNG and warm != png and warm == pt.layout_file_png(header, temperatures_c=temps)
    with pytest.raises(ValueError, match="temperatures_c needs 4 lists of 3 finite numbers"):
        pt.layout_file_png(header, temperatures_c=[[1.0]])


def test_the_test_files_are_documented():
    readme = (FIXTURES / "README.md").read_text(encoding="utf-8")
    for f in sorted(FIXTURES.glob("*.json")):
        assert f.name in readme, f.name
        assert hashlib.sha256(f.read_bytes()).hexdigest()[:12] in readme, f.name
    assert json.loads((FIXTURES / "3s4p_grid.thermal.json").read_text(encoding="utf-8"))["schema"] == pt.NETWORK_SCHEMA_ID
