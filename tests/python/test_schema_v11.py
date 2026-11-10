"""Requirement-set schema 1.1 (requirements/schema/requirement_set.schema.json; design 9.2, decision D-12).

1.1 is additive: every required list and enum of 1.0 is unchanged, both committed sets still validate and load to
exactly the rows they gave under 1.0 (usable, problems, effective status, oracle view; pinned below from the loader
dumps of the baseline taken on main 90ef9a5). New: reqset.derived_from, reqset.safety_concept, range.max_exclusive,
requirement.reaction_budget / copied_from / mission and the version-bound approval keys; range, approval and the new
objects are closed, so a misspelt key fails instead of being ignored.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from bms_core.requirements import SCHEMA_PATH, SCHEMA_VERSION, canonical_json, load_requirement_set, oracle_view

ROOT = Path(__file__).resolve().parents[2]
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
FIX = ROOT / "tests" / "fixtures" / "safety" / "schema"
FEATURES = FIX / "reqset_v11_features.yaml"
BASELINE = ROOT / "runs" / "_safety_impl" / "baseline"

# sha256 of canonical_json({id: {usable, problems, effective_status, oracle_view}}) of the 1.0 loader on main 90ef9a5
LOADED_ROWS_SHA256 = {
    "V0": "31153f6c1a792ffaeb4f25763843a7cfa3ca96e11b7d62cad87f68d433f98a53",
    "POC": "ae0c7878769f445e2113968b61ae508889a029c52f834ccca985e1bee8488312",
}

# every required list and enum of schema 1.0 (path -> value); 1.1 must keep each one as it is
SCHEMA_1_0_REQUIRED_AND_ENUMS = {
    "/required": ["reqset", "requirements"],
    "/properties/reqset/required": ["id", "version", "ts_s", "cell", "sign_convention"],
    "/properties/reqset/properties/cell/required": ["name"],
    "/properties/reqset/properties/sign_convention/required": ["current"],
    "/$defs/approval/required": ["by", "role", "date", "scope"],
    "/$defs/source/required": ["doc"],
    "/$defs/threshold/required": ["value", "unit", "source", "derivation"],
    "/$defs/threshold/properties/unit/enum": ["V", "A", "degC"],
    "/$defs/condition/required": ["signal", "operator", "threshold"],
    "/$defs/condition/properties/signal/enum": ["max_group_voltage_v", "min_group_voltage_v", "pack_current_a",
                                                "temperature_c"],
    "/$defs/condition/properties/operator/enum": [">=", "<="],
    "/$defs/qualification/required": ["time_s", "basis"],
    "/$defs/qualification/properties/basis/enum": ["datasheet", "assumed", "assumed-illustrative", "approved"],
    "/$defs/recovery/required": ["condition", "time_s", "basis"],
    "/$defs/applicability/properties/tiers/items/enum": ["A", "B"],
    "/$defs/range/required": ["min", "max"],
    "/$defs/requirement/required": ["id", "channel", "kind", "status", "rationale"],
    "/$defs/requirement/properties/channel/enum": ["COV", "CUV", "OCC", "OCD", "OT", "UT", "FET", "FS", "OUTCOME", "ACT"],
    "/$defs/requirement/properties/kind/enum": ["trip", "recovery", "fet", "fail_safe", "outcome", "actuator",
                                                "no_false_trip"],
    "/$defs/requirement/properties/status/enum": ["assumed", "approved", "rejected", "superseded", "undefined"],
    "/$defs/requirement/properties/verification_methods/items/enum": ["requirements_based", "boundary_value",
                                                                      "equivalence_class", "error_guessing",
                                                                      "fault_injection", "back_to_back"],
    "/$defs/requirement/allOf/0/then/required": ["condition", "qualification", "expected_outputs", "applicability"],
    "/$defs/requirement/allOf/1/then/required": ["formula"],
    "/$defs/requirement/allOf/2/then/required": ["bound"],
    "/$defs/requirement/allOf/3/then/required": ["delay_ticks", "residual_current_a"],
}


def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _at(obj, path: str):
    for part in path.strip("/").split("/"):
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj


def _rows(rs) -> dict:
    return {r.id: {"usable": r.usable, "problems": list(r.problems), "effective_status": r.effective_status,
                   "oracle_view": oracle_view(r)} for r in rs.requirements}


def _dump(doc: dict, tmp_path: Path, name: str = "set.yaml") -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return p


def _doc(path: Path = FEATURES) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _rejected(doc: dict, tmp_path: Path, *fragments: str) -> str:
    with pytest.raises(ValueError, match="schema validation failed") as e:
        load_requirement_set(_dump(doc, tmp_path))
    text = str(e.value)
    for f in fragments:
        assert f in text, text
    return text


# ----------------------------------------------------------------------------- version and backward compatibility
def test_schema_is_version_1_1_at_the_same_path():
    s = _schema()
    assert SCHEMA_VERSION == "1.1" and s["$id"] == "bms-sils/requirement_set/1.1"
    assert SCHEMA_PATH == ROOT / "requirements" / "schema" / "requirement_set.schema.json"


def test_no_required_list_or_enum_of_1_0_changed():
    s = _schema()
    for path, value in SCHEMA_1_0_REQUIRED_AND_ENUMS.items():
        assert _at(s, path) == value, path


@pytest.mark.parametrize("name, path", [("V0", V0), ("POC", POC)])
def test_committed_sets_load_under_1_1_exactly_as_under_1_0(name, path):
    rs = load_requirement_set(path)
    rows = _rows(rs)
    assert hashlib.sha256(canonical_json(rows).encode("utf-8")).hexdigest() == LOADED_ROWS_SHA256[name]
    dump = BASELINE / f"loader_dump_{name}.json"
    if dump.is_file():                              # the git-ignored baseline gives a readable difference when present
        assert json.loads(json.dumps(rows)) == json.loads(dump.read_text(encoding="utf-8"))["rows"]
    assert all(not r.notes and r.approval is None and r.approval_stale is None for r in rs.requirements)


def test_the_1_1_features_fixture_validates_and_loads_clean():
    rs = load_requirement_set(FEATURES)
    assert rs.meta["derived_from"]["id"] == "REQSET-M50T-3S4P-V0"
    assert rs.meta["safety_concept"] == {"id": "SC-TEST-FIXTURE", "version": "0.0.1"}
    assert [r.id for r in rs.requirements if not r.usable or r.problems] == []
    assert rs.by_id("REQ-OCCS-TRIP-02").data["applicability"]["temperature_c"]["max_exclusive"] is True
    assert rs.by_id("REQ-COVS-TRIP-01").data["reaction_budget"] == {"ticks": 4, "basis": "assumed"}
    assert oracle_view(rs.by_id("REQ-NFT-MISSION-01"))["mission"]["seeds"] == [0, 1]


def test_approval_entries_in_the_d12_form_validate(tmp_path):
    doc = _doc()
    doc["reqset"]["approvals"] = [
        {"by": "team lead", "role": "requirements owner (team role)", "date": "2026-11-09", "scope": "REQ-COVS-TRIP-01",
         "reqset_version": "0.0.1", "content_sha256": "a" * 64, "decision": ["D-03", "D-04"]},
        {"by": "team lead", "role": "requirements owner (team role)", "date": "2026-11-09", "scope": "REQ-OCCS-*",
         "decision": "D-13"},
        {"by": "team lead", "role": "requirements owner (team role)", "date": None, "scope": "REQ-OCDS-TRIP-01",
         "reqset_version": "0.0.1", "content_sha256": "b" * 64, "decision": ["D-03"]},
    ]
    load_requirement_set(_dump(doc, tmp_path))


# ----------------------------------------------------------------------------- closed objects: typos fail
def test_unknown_reqset_key_is_rejected(tmp_path):
    doc = _doc(V0)
    doc["reqset"]["derived_form"] = {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": "0" * 64}
    _rejected(doc, tmp_path, "derived_form")


def test_misspelt_max_exclusive_is_rejected(tmp_path):
    doc = _doc()
    doc["requirements"][2]["applicability"]["temperature_c"] = {"min": -100, "max": 25, "max_exlusive": True}
    _rejected(doc, tmp_path, "max_exlusive")


def test_max_exclusive_must_be_a_boolean(tmp_path):
    doc = _doc()
    doc["requirements"][2]["applicability"]["temperature_c"]["max_exclusive"] = "yes"
    _rejected(doc, tmp_path, "max_exclusive")


@pytest.mark.parametrize("dimension", ["temperature_c", "np"])
def test_a_range_with_an_unknown_key_is_rejected_in_every_dimension(tmp_path, dimension):
    doc = _doc()
    doc["requirements"][0]["applicability"][dimension]["step"] = 1
    _rejected(doc, tmp_path, "step")


def test_unknown_approval_key_is_rejected(tmp_path):
    doc = _doc(V0)
    doc["reqset"]["approvals"] = [{"by": "team lead", "role": "requirements owner (team role)", "date": "2026-11-09",
                                   "scope": "REQ-COV-*", "approved": True}]
    _rejected(doc, tmp_path, "approved")


def test_an_unquoted_yaml_date_in_an_approval_is_rejected(tmp_path):
    text = V0.read_text(encoding="utf-8").replace(
        "  approvals: []", "  approvals:\n    - {by: team lead, role: requirements owner, date: 2026-11-09, scope: REQ-COV-*}")
    assert "approvals:\n    - {by" in text
    assert isinstance(yaml.safe_load(text)["reqset"]["approvals"][0]["date"], datetime.date)
    p = tmp_path / "set.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="schema validation failed") as e:
        load_requirement_set(p)
    assert "approvals/0/date" in str(e.value)


@pytest.mark.parametrize("date", ["2026-13-45", "09.11.2026", "2026-11-9"])
def test_an_approval_date_must_be_an_iso_date(tmp_path, date):
    doc = _doc(V0)
    doc["reqset"]["approvals"] = [{"by": "team lead", "role": "requirements owner", "date": date, "scope": "REQ-COV-*"}]
    _rejected(doc, tmp_path, "approvals/0/date")


@pytest.mark.parametrize("key, value", [("content_sha256", "A" * 64), ("content_sha256", "a" * 63),
                                        ("reqset_version", "0.3"), ("decision", "D-3"), ("decision", ["D-03", "x"]),
                                        ("decision", [])])
def test_malformed_version_bound_approval_keys_are_rejected(tmp_path, key, value):
    doc = _doc()
    doc["reqset"]["approvals"] = [{"by": "team lead", "role": "requirements owner", "date": "2026-11-09",
                                   "scope": "REQ-COVS-TRIP-01", key: value}]
    _rejected(doc, tmp_path, f"approvals/0/{key}")


@pytest.mark.parametrize("derived_from", [
    {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0"},                                     # sha256 missing
    {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": "0b3d835f"},              # not a sha256
    {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": "0" * 64, "path": "x"},   # unknown key
    {"id": "M50T-V0", "version": "0.1.0", "sha256": "0" * 64},                             # not a set id
])
def test_derived_from_is_closed_and_complete(tmp_path, derived_from):
    doc = _doc()
    doc["reqset"]["derived_from"] = derived_from
    _rejected(doc, tmp_path, "derived_from")


@pytest.mark.parametrize("safety_concept", [{"id": "SAFETY-1", "version": "0.3.0"}, {"id": "SC-X", "version": "0.3.0", "sha256": "0" * 64},
                                            {"id": "SC-X"}])
def test_safety_concept_reference_is_closed(tmp_path, safety_concept):
    doc = _doc()
    doc["reqset"]["safety_concept"] = safety_concept
    _rejected(doc, tmp_path, "safety_concept")


@pytest.mark.parametrize("budget", [{"ticks": 0, "basis": "assumed"}, {"ticks": 4.5, "basis": "assumed"},
                                    {"ticks": 4, "basis": "guess"}, {"ticks": 4}, {"ticks": 4, "basis": "assumed", "ms": 400}])
def test_reaction_budget_is_closed_with_integer_ticks(tmp_path, budget):
    doc = _doc()
    doc["requirements"][0]["reaction_budget"] = budget
    _rejected(doc, tmp_path, "reaction_budget")


@pytest.mark.parametrize("copied", [{"reqset": "REQSET-M50T-3S4P-V0", "version": "0.1.0"},
                                    {"reqset": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "id": "REQ-FET-LOGIC-01", "sha256": "x"}])
def test_copied_from_is_closed_and_complete(tmp_path, copied):
    doc = _doc()
    doc["requirements"][6]["copied_from"] = copied
    _rejected(doc, tmp_path, "copied_from")


def test_mission_is_closed_at_its_own_level_and_open_below(tmp_path):
    doc = _doc()
    doc["requirements"][7]["mission"]["envelope"]["pack_current_a"] = {"min": -25.9, "max": 12.0}   # nested: open
    doc["requirements"][7]["mission"]["sensor_error"]["temperature_c"] = {"offset": 1.0, "noise": 1.0}
    load_requirement_set(_dump(doc, tmp_path))
    doc["requirements"][7]["mission"]["profile"] = ["MISSION-DRIVE"]                                # misspelt key
    _rejected(doc, tmp_path, "mission")


def test_the_requirement_object_itself_stays_open_as_in_1_0(tmp_path):
    """1.1 does not close the requirement object (no required list changes either): a free key still loads."""
    doc = _doc()
    doc["requirements"][6]["note"] = "free text"
    rs = load_requirement_set(_dump(doc, tmp_path))
    assert rs.by_id("REQ-FET-LOGIC-01").usable
