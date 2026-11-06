"""The committed closed-loop snapshot (scenarios/generated_b/<reqset>) must equal a fresh generation.
Regenerate with: python -m bms_core generate-b --reqset requirements/REQSET-M50T-3S4P-V0.yaml (default stage =
the shipped stage of engine/plant/shipped_stage.json, fallback S3), then rerun the closed-loop suite.
The generation reads engine/plant/m50t_<stage>.json and m50t_spread.json, so a new identification
result makes the snapshot stale until it is regenerated. A snapshot written by another generator
version, or designed on a stage other than the shipped one, FAILS (it is stale: regenerate it); the
generator itself is tested on fixture plant files in test_generator_b.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from bms_core.generator_b import GEN_VERSION, default_stage, generate_closed_loop
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
REQSET = "REQSET-M50T-3S4P-V0"


def test_closed_loop_snapshot_matches_fresh_generation():
    folder = ROOT / "scenarios" / "generated_b" / REQSET
    if not folder.exists() or not any(folder.glob("*.yaml")):
        pytest.skip("no closed-loop snapshot")
    on_disk_specs = {p.stem: ScenarioSpec.load(p) for p in folder.glob("*.yaml")}
    versions = {str((s.generator or {}).get("generator_version")) for s in on_disk_specs.values()}
    assert versions == {GEN_VERSION}, (f"closed-loop snapshot written by generator {sorted(versions)}, current {GEN_VERSION}: "
                                       "regenerate it (see docstring) and rerun the closed-loop suite")
    stages = {((s.generator or {}).get("plant") or {}).get("stage") for s in on_disk_specs.values()}
    assert len(stages) == 1, f"snapshot mixes cell stages {stages}"
    stage = stages.pop()
    assert stage == default_stage(), (f"snapshot designed on {stage}, but the shipped stage is {default_stage()}: "
                                      "regenerate it (see docstring) and rerun the closed-loop suite")
    rs = load_requirement_set(ROOT / "requirements" / f"{REQSET}.yaml")
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="B")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "outcome"]
    fresh = {s.id: s.sha256() for s in generate_closed_loop(reqs, ns=3, np_cells=4, temperature_c=25.0, cell_stage=stage)}
    on_disk = {k: s.sha256() for k, s in on_disk_specs.items()}
    assert set(on_disk) == set(fresh)
    assert not [i for i in fresh if fresh[i] != on_disk[i]], "stale closed-loop snapshot; regenerate (see docstring)"
