"""The committed closed-loop snapshot (scenarios/generated_b/<reqset>) must equal a fresh generation.
Regenerate with: python -m bms_core generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml (default stage S3).
The generation reads engine/plant/m50t_s3.json and m50t_spread.json, so a new identification
result makes the snapshot stale until it is regenerated."""

from __future__ import annotations

from pathlib import Path

import pytest

from bms_core.generator_b import generate_closed_loop
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
REQSET = "REQSET-M50T-3S4P-V0"


def test_closed_loop_snapshot_matches_fresh_generation():
    folder = ROOT / "scenarios" / "generated_b" / REQSET
    if not folder.exists() or not any(folder.glob("*.yaml")):
        pytest.skip("no closed-loop snapshot")
    rs = load_requirement_set(ROOT / "requirements" / f"{REQSET}.yaml")
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    fresh = {s.id: s.sha256() for s in generate_closed_loop(reqs, ns=3, np_cells=4, temperature_c=25.0, cell_stage="S3")}
    on_disk = {p.stem: ScenarioSpec.load(p).sha256() for p in folder.glob("*.yaml")}
    assert set(on_disk) == set(fresh)
    assert not [i for i in fresh if fresh[i] != on_disk[i]], "stale closed-loop snapshot; regenerate (see docstring)"
