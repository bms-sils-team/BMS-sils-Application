"""Committed scenario snapshots must equal a fresh generation (one folder per requirement set).

Regenerate with
    python -m bms_core generate --reqset requirements/REQSET-POC-ILLUSTRATIVE.yaml --req REQ-COV-TRIP-01-ILL REQ-CUV-TRIP-02-ILL REQ-OCC-TRIP-01-ILL REQ-OCD-TRIP-01-ILL REQ-FS-INPUT-01
    python -m bms_core generate --reqset requirements/REQSET-M50T-3S4P-V0.yaml     # 25 C / Np=4 applicable trips + fail-safe
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bms_core.generator import generate
from bms_core.requirements import load_requirement_set, oracle_view
from bms_core.scenarios import ScenarioSpec

ROOT = Path(__file__).resolve().parents[2]
GEN = ROOT / "scenarios" / "generated"
POC_IDS = ("REQ-COV-TRIP-01-ILL", "REQ-CUV-TRIP-02-ILL", "REQ-OCC-TRIP-01-ILL", "REQ-OCD-TRIP-01-ILL", "REQ-FS-INPUT-01")


def _poc_reqs(rs):
    return [oracle_view(rs.by_id(i)) for i in POC_IDS]


def _m50t_reqs(rs):
    return ([oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
            + [oracle_view(rs.by_id("REQ-FS-INPUT-01"))])


@pytest.mark.parametrize("reqset,select,expected_count", [
    ("REQSET-POC-ILLUSTRATIVE", _poc_reqs, 118),
    ("REQSET-M50T-3S4P-V0", _m50t_reqs, 174),
])
def test_snapshot_matches_fresh_generation(reqset, select, expected_count):
    folder = GEN / reqset
    if not folder.exists() or not any(folder.glob("*.yaml")):
        pytest.skip(f"no snapshot for {reqset}")
    rs = load_requirement_set(ROOT / "requirements" / f"{reqset}.yaml")
    fresh = {s.id: s.sha256() for s in generate(select(rs))}
    assert len(fresh) == expected_count
    on_disk = {p.stem: ScenarioSpec.load(p).sha256() for p in folder.glob("*.yaml")}
    assert set(on_disk) == set(fresh), {"missing_on_disk": set(fresh) - set(on_disk), "stale_on_disk": set(on_disk) - set(fresh)}
    changed = [i for i in fresh if fresh[i] != on_disk[i]]
    assert not changed, f"stale snapshot for {len(changed)} scenarios, e.g. {changed[:5]}; regenerate (see module docstring)"
