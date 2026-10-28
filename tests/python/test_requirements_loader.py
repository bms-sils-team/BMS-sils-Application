"""Requirement-set loader: schema validation, semantic rules, derived fields, approvals."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from bms_core.requirements import load_requirement_set, oracle_view

ROOT = Path(__file__).resolve().parents[2]
M50T = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"


@pytest.mark.parametrize("path", [M50T, POC])
def test_shipped_sets_load_clean(path):
    rs = load_requirement_set(path)
    bad = [(r.id, r.problems) for r in rs.requirements if r.problems and r.effective_status != "undefined"]
    assert not bad, bad
    assert rs.sha256 and len(rs.sha256) == 64
    assert rs.ts_s == 0.1


def test_derived_fields_and_float32():
    rs = load_requirement_set(M50T)
    cov = rs.by_id("REQ-COV-TRIP-01").data
    assert cov["qualification"]["ticks"] == 50
    assert cov["recovery"]["ticks"] == 20
    # 4.20 is not representable in float32; the canonical value is what the DUT compares against
    c32 = cov["condition"]["threshold"]["canonical_float32"]
    assert c32 != 4.20 and abs(c32 - 4.20) < 1e-6


def test_undefined_requirement_is_unusable_but_not_an_error():
    rs = load_requirement_set(M50T)
    r = rs.by_id("REQ-FS-AFTER-01")
    assert r.usable is False and r.effective_status == "undefined"


def test_applicability_filter_picks_one_current_row_per_temperature():
    rs = load_requirement_set(M50T)
    ids = {r.id for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="B")}
    assert "REQ-OCC-TRIP-01" in ids and "REQ-OCC-TRIP-02" not in ids       # 25 C -> upper region
    assert "REQ-OCD-TRIP-01" in ids and "REQ-OCD-TRIP-02" not in ids
    ids_cold = {r.id for r in rs.applicable_trips(temperature_c=5.0, np_cells=4, tier="B")}
    assert "REQ-OCC-TRIP-02" in ids_cold and "REQ-OCD-TRIP-03" in ids_cold
    assert "REQ-OCC-TRIP-01" not in ids_cold


def _mutated(path: Path, mutate, tmp_path: Path) -> Path:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(doc)
    out = tmp_path / path.name
    out.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out


def test_schema_rejects_unknown_channel(tmp_path):
    def m(doc):
        doc["requirements"][0]["channel"] = "XYZ"
    with pytest.raises(ValueError, match="schema validation failed"):
        load_requirement_set(_mutated(M50T, m, tmp_path))


def test_semantic_rule_non_integer_ticks(tmp_path):
    def m(doc):
        doc["requirements"][0]["qualification"] = {"time_s": 5.05, "basis": "assumed"}
    rs = load_requirement_set(_mutated(M50T, m, tmp_path))
    r = rs.requirements[0]
    assert r.usable is False and any("integer number of ticks" in p for p in r.problems)


def test_semantic_rule_recovery_on_wrong_side(tmp_path):
    def m(doc):
        doc["requirements"][0]["recovery"]["condition"]["threshold"]["value"] = 4.30  # above COV trip
    rs = load_requirement_set(_mutated(M50T, m, tmp_path))
    assert any("below the trip threshold" in p for p in rs.requirements[0].problems)


def test_semantic_rule_ocd_sign(tmp_path):
    def m(doc):
        r = next(x for x in doc["requirements"] if x["id"] == "REQ-OCD-TRIP-01")
        r["condition"]["threshold"]["value"] = 26.19
        r["recovery"]["condition"]["threshold"]["value"] = 30.0
    rs = load_requirement_set(_mutated(M50T, m, tmp_path))
    r = rs.by_id("REQ-OCD-TRIP-01")
    assert r.usable is False and any("must be negative" in p for p in r.problems)


def test_approved_requires_dated_scope_entry(tmp_path):
    def unapproved(doc):
        doc["requirements"][0]["status"] = "approved"          # no approvals entry
    rs = load_requirement_set(_mutated(M50T, unapproved, tmp_path))
    r = rs.requirements[0]
    assert r.effective_status == "assumed" and r.usable is False

    def approved(doc):
        doc["requirements"][0]["status"] = "approved"
        doc["reqset"]["approvals"] = [{"by": "team", "role": "test lead", "date": "2026-11-05", "scope": "REQ-COV-*"}]
    rs2 = load_requirement_set(_mutated(M50T, approved, tmp_path))
    r2 = rs2.requirements[0]
    assert r2.effective_status == "approved" and r2.usable is True


def test_oracle_view_carries_no_dut_information():
    rs = load_requirement_set(M50T)
    v = oracle_view(rs.by_id("REQ-COV-TRIP-01"))
    flat = str(v).lower()
    assert "dut" not in flat and "thresholds[" not in flat and "delays[" not in flat
    assert v["status"] == "assumed"
