"""Loader 1.1 (bms_core/requirements.py, bms_core/oracle/applicability.py, bms_core/dut_config.py).

* one range rule, ``in_range``: closed [min, max], or half-open [min, max) with ``max_exclusive``, used by
  ``RequirementSet.applicable_trips`` and by the oracle's applicability guard for every range dimension (design 9.5
  test 12, synthetic part: exactly one OCC / OCD row per temperature region);
* fail closed: no jsonschema, no loading (both loaders);
* the D-12 content hash on the raw rows (``canonical_json`` / ``content_sha256`` / ``RequirementSet.raw_items``);
* hash-bound approvals: a matching entry approves; a stale one (content or set version changed) keeps the row usable
  as ``assumed`` with an information note (critique C10, design 8.5) and never changes a verdict; ``approved``
  without a covering entry keeps the rule of 1.0 (unusable);
* ``load_concept_document`` against a fixture schema (the real concept schema is data of its own);
* the canonical DUT-configuration hash (SR-11, config_binding): subset interface / thresholds / delays / ts_s.
"""

from __future__ import annotations

import builtins
import copy
import datetime
import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

from bms_core.dut_config import canonical_config, canonical_config_sha256, derive_dut_config
from bms_core.oracle import FAIL, PASS, SignalLog, evaluate_trip_requirement
from bms_core.oracle.applicability import (NOT_APPLICABLE, assess_requirement, not_applicable_check, tier_a_conditions,
                                           tier_b_conditions)
from bms_core.requirements import (CONCEPT_SCHEMA_PATH, JSONSCHEMA_MISSING, canonical_json, content_sha256, in_range,
                                   load_concept_document, load_requirement_set, oracle_view, resolve_approval)

ROOT = Path(__file__).resolve().parents[2]
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
POC = ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml"
FIX = ROOT / "tests" / "fixtures" / "safety" / "schema"
FEATURES = FIX / "reqset_v11_features.yaml"
CONCEPT_SCHEMA_FIXTURE = FIX / "concept_fixture.schema.json"
CONCEPT_FIXTURE = FIX / "concept_minimal.yaml"
REAL_CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
SPIKE = ROOT / "tests" / "fixtures" / "spike_s6"
# canonical_config_sha256 of the V0 configuration at 25 degC / Np 4 (= dut/dut_params_v2.json)
V0_CONFIG_SHA256_25C_NP4 = "c9b70bbcef7d53ab016361d3d73ff0f7f19ade9bd0df2e8e1428ffa4b3270275"
LEAD = {"by": "team lead", "role": "requirements owner (team role)"}


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _write(doc: dict, tmp_path: Path, name: str = "set.yaml") -> Path:
    p = tmp_path / name
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return p


def _row(doc: dict, rid: str) -> dict:
    return next(r for r in doc["requirements"] if r["id"] == rid)


# ----------------------------------------------------------------------------- the range rule
def test_in_range_closed_half_open_and_open_ended():
    closed = {"min": 0, "max": 45}
    assert in_range(closed, 0) and in_range(closed, 45) and in_range(closed, 45.0)
    assert not in_range(closed, 45.0001) and not in_range(closed, -0.1)
    half = {"min": -100, "max": 25, "max_exclusive": True}
    assert in_range(half, -100) and in_range(half, 24.999999) and not in_range(half, 25) and not in_range(half, 25.0)
    assert in_range({"min": -100, "max": 25, "max_exclusive": False}, 25)
    assert in_range(None, 1e9) and in_range({"max": 5}, -1e9) and in_range({"min": 1}, 1e9)
    assert in_range({"min": 4, "max": 4}, 4) and not in_range({"min": 4, "max": 4, "max_exclusive": True}, 4)
    assert not in_range(closed, float("nan"))


def _half_open_set(tmp_path: Path, *, exclusive: bool = True) -> Path:
    """V0 with its OCC / OCD rows replaced by half-open temperature regions over [-100, 200] (as the safety set)."""
    doc = _yaml(V0)
    occ1, occ2 = _row(doc, "REQ-OCC-TRIP-01"), _row(doc, "REQ-OCC-TRIP-02")
    ocd1, ocd2, ocd3 = _row(doc, "REQ-OCD-TRIP-01"), _row(doc, "REQ-OCD-TRIP-02"), _row(doc, "REQ-OCD-TRIP-03")
    ex = {"max_exclusive": True} if exclusive else {}
    occ1["applicability"]["temperature_c"] = {"min": 25, "max": 200}
    occ2["applicability"]["temperature_c"] = {"min": -100, "max": 25, **ex}
    ocd1["applicability"]["temperature_c"] = {"min": 25, "max": 200}
    ocd2["applicability"]["temperature_c"] = {"min": 10, "max": 25, **ex}
    ocd3["applicability"]["temperature_c"] = {"min": -100, "max": 10, **ex}
    for r in doc["requirements"]:
        if r["kind"] == "trip" and "temperature_c" in r["applicability"] and r["channel"] in ("COV", "CUV"):
            r["applicability"]["temperature_c"] = {"min": -100, "max": 200}
    return _write(doc, tmp_path)


def _ids(rs, channel: str, t: float) -> list[str]:
    return [r.id for r in rs.applicable_trips(temperature_c=t, np_cells=4, tier="A") if r.channel == channel]


def test_half_open_regions_give_exactly_one_occ_and_ocd_row(tmp_path):
    rs = load_requirement_set(_half_open_set(tmp_path))
    assert _ids(rs, "OCC", 25.0) == ["REQ-OCC-TRIP-01"]
    assert _ids(rs, "OCC", 24.999999) == ["REQ-OCC-TRIP-02"]
    assert _ids(rs, "OCD", 25.0) == ["REQ-OCD-TRIP-01"]
    assert _ids(rs, "OCD", 10.0) == ["REQ-OCD-TRIP-02"]
    assert _ids(rs, "OCD", 9.999999) == ["REQ-OCD-TRIP-03"]
    for t in (-30.0, -100.0, 9.9, 10.0, 24.9, 25.0, 60.0, 200.0):
        assert len(_ids(rs, "OCC", t)) == 1 and len(_ids(rs, "OCD", t)) == 1, t
    # so a DUT configuration derives at a region edge (two closed rows there make derive_dut_config raise)
    for t in (25.0, 10.0):
        cfg = derive_dut_config(rs, temperature_c=t, np_cells=4)
        assert cfg["derived_from"]["requirements"]["OCC"] == ("REQ-OCC-TRIP-01" if t == 25.0 else "REQ-OCC-TRIP-02")


def test_without_max_exclusive_two_rows_meet_at_the_edge(tmp_path):
    rs = load_requirement_set(_half_open_set(tmp_path, exclusive=False))
    assert _ids(rs, "OCC", 25.0) == ["REQ-OCC-TRIP-01", "REQ-OCC-TRIP-02"]
    with pytest.raises(ValueError, match="OCC: expected exactly one applicable trip requirement"):
        derive_dut_config(rs, temperature_c=25.0, np_cells=4)


@pytest.mark.parametrize("t, occ, ocd", [(25.0, "REQ-OCC-TRIP-01", "REQ-OCD-TRIP-01"), (20.0, "REQ-OCC-TRIP-02", "REQ-OCD-TRIP-02"),
                                         (10.0, "REQ-OCC-TRIP-02", "REQ-OCD-TRIP-02"), (24.999, "REQ-OCC-TRIP-02", "REQ-OCD-TRIP-02"),
                                         (9.999, "REQ-OCC-TRIP-02", "REQ-OCD-TRIP-03")])
def test_v0_closed_rows_select_as_before(t, occ, ocd):
    rs = load_requirement_set(V0)
    assert _ids(rs, "OCC", t) == [occ] and _ids(rs, "OCD", t) == [ocd]


def test_the_guard_uses_the_same_rule_and_prints_half_open_ranges():
    rs = load_requirement_set(FEATURES)
    low = oracle_view(rs.by_id("REQ-OCCS-TRIP-02"))                   # [-100, 25)
    at_edge = assess_requirement(low, tier_a_conditions({"temperature_c": 25.0, "np": 4}))
    assert not at_edge["applicable"] and at_edge["violations"] == ["temperature 25 degC outside [-100, 25)"]
    check = not_applicable_check(low, at_edge)
    assert check.reason_code == NOT_APPLICABLE and "outside [-100, 25)" in check.reason
    assert assess_requirement(low, tier_a_conditions({"temperature_c": 24.999999, "np": 4}))["applicable"]
    up = oracle_view(rs.by_id("REQ-OCCS-TRIP-01"))                    # [25, 200] closed
    assert assess_requirement(up, tier_a_conditions({"temperature_c": 25.0, "np": 4}))["applicable"]
    a = assess_requirement(up, tier_a_conditions({"temperature_c": 200.5, "np": 4}))
    assert a["violations"] == ["temperature 200.5 degC outside [25, 200]"]


@pytest.mark.parametrize("bound", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("dim, key", [("temperature_c", "min"), ("temperature_c", "max"), ("np", "max"), ("ns", "min")])
def test_a_non_finite_range_bound_makes_the_row_unusable(tmp_path, bound, dim, key):
    """in_range reads a bound that is not a finite number as no bound, so a '.nan' or '.inf' bound would make the row
    apply at every value (in applicable_trips and in the oracle's guard). Schema 1.1 accepts it as a number, so the
    loader refuses it as a semantic rule: the row is unusable (REQ_INVALID), the other rows are untouched."""
    doc = _yaml(V0)
    row = _row(doc, "REQ-OCC-TRIP-01")
    row["applicability"].setdefault(dim, {"min": 1, "max": 8})[key] = bound
    p = tmp_path / "set.yaml"
    p.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    assert (".nan" if bound != bound else ".inf") in p.read_text(encoding="utf-8")
    rs = load_requirement_set(p)
    r = rs.by_id("REQ-OCC-TRIP-01")
    assert r.usable is False and r.problems == [f"applicability.{dim}.{key} is {bound}, not a finite number"]
    base = load_requirement_set(V0)
    for other in rs.requirements:
        if other.id != "REQ-OCC-TRIP-01":
            assert (other.usable, other.problems) == (base.by_id(other.id).usable, base.by_id(other.id).problems)
    # the DUT configuration never derives from it, and the row is never judged
    with pytest.raises(ValueError, match="OCC"):
        derive_dut_config(rs, temperature_c=30.0, np_cells=4)


def test_in_range_is_unchanged_for_finite_bounds():
    """The loader rule above is the fix; in_range keeps its meaning for valid data, and a missing bound (only possible
    outside a schema-checked set) is still no bound."""
    assert in_range({"min": -100, "max": 25, "max_exclusive": True}, 24.999) and not in_range({"min": 0, "max": 1}, 2)
    assert in_range({"min": 0}, 1e12) and in_range({"max": 0}, -1e12)


def test_a_half_open_current_range_cuts_the_judged_part_at_its_max():
    req = {"id": "REQ-X-TRIP-01", "kind": "trip", "channel": "OCC",
           "applicability": {"current_a": {"min": 0, "max": 10, "max_exclusive": True}}}
    cond = tier_b_conditions({"ns": 3, "np": 4}, {"mode": "plant", "stop_time_s": 5.0, "ts_s": 0.1,
                                                  "request": {"t": [0.0, 2.0], "i_a": [5.0, 10.0]}})
    a = assess_requirement(req, cond)
    assert a["applicable"] and a["judged_until_s"] == 2.0
    assert a["partial"] == ["requested current 10 A outside [0, 10) from t = 2 s: judged on t < 2 s only"]
    closed = copy.deepcopy(req)
    del closed["applicability"]["current_a"]["max_exclusive"]
    assert "judged_until_s" not in assess_requirement(closed, cond)


# ----------------------------------------------------------------------------- fail closed
def test_no_jsonschema_no_loading(monkeypatch):
    monkeypatch.setitem(sys.modules, "jsonschema", None)          # 'import jsonschema' now raises ImportError
    with pytest.raises(RuntimeError) as e:
        load_requirement_set(V0)
    assert str(e.value) == JSONSCHEMA_MISSING
    assert str(e.value) == "jsonschema is required to load requirement sets and safety concepts (see requirements.txt)"
    with pytest.raises(RuntimeError, match="jsonschema is required"):
        load_concept_document(CONCEPT_FIXTURE, schema_path=CONCEPT_SCHEMA_FIXTURE)


def test_no_jsonschema_through_the_import_machinery(monkeypatch):
    real = builtins.__import__

    def fake(name, *args, **kwargs):
        if name == "jsonschema" or name.startswith("jsonschema."):
            raise ImportError("No module named 'jsonschema'")
        return real(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "jsonschema", raising=False)
    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(RuntimeError, match="jsonschema is required"):
        load_requirement_set(POC)


# ----------------------------------------------------------------------------- D-12 content hash
def _literal_d12(item: dict) -> str:
    """The recipe of decision D-12 written out, independent of the implementation."""
    body = {k: v for k, v in item.items() if k not in ("status", "approvals")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def test_canonical_json_is_the_d12_text():
    assert canonical_json({"b": 1, "a": "25 °C", "c": [1.5, None, True]}) == '{"a":"25 °C","b":1,"c":[1.5,null,true]}'
    assert "°" in canonical_json({"a": "°"})               # UTF-8 characters are kept, not escaped


def test_content_hash_ignores_top_level_status_and_approvals_only():
    rs = load_requirement_set(V0)
    raw = rs.raw_items["REQ-FS-INPUT-01"]
    h = content_sha256(raw)
    assert h == _literal_d12(raw) and len(h) == 64
    assert content_sha256({**raw, "status": "approved"}) == h
    assert content_sha256({**raw, "approvals": [{"by": "x"}]}) == h
    nested = copy.deepcopy(raw)
    nested["expected_outputs"]["on_invalid_tick"]["status"] = 0      # a nested 'status' is content
    assert content_sha256(nested) != h
    edited = copy.deepcopy(raw)
    edited["rationale"] += " "
    assert content_sha256(edited) != h


def test_content_hash_is_taken_on_the_raw_row_not_on_the_derived_fields():
    rs = load_requirement_set(V0)
    fresh = _row(_yaml(V0), "REQ-COV-TRIP-01")
    raw = rs.raw_items["REQ-COV-TRIP-01"]
    assert raw == fresh and "canonical_float32" not in raw["condition"]["threshold"]
    loaded = rs.by_id("REQ-COV-TRIP-01").data
    assert "canonical_float32" in loaded["condition"]["threshold"]
    assert content_sha256(raw) == _literal_d12(fresh) != content_sha256(loaded)
    loaded["condition"]["threshold"]["value"] = 9.99               # a deep copy: the raw row is not touched
    assert raw["condition"]["threshold"]["value"] == 4.20
    assert set(rs.raw_items) == {r.id for r in rs.requirements}


def test_rows_that_share_a_block_through_a_yaml_alias_keep_their_raw_content(tmp_path):
    """Two rows sharing one condition block through a YAML anchor and alias: the loader writes canonical_float32 into
    that block while it handles the first row; the raw copy of the second row must still be the content the YAML
    gives (D-12), so an approval bound to that content approves it instead of reading as stale."""
    feat = _yaml(FEATURES)
    r1 = copy.deepcopy(_row(feat, "REQ-OCCS-TRIP-01"))
    r2 = copy.deepcopy(_row(feat, "REQ-OCCS-TRIP-02"))
    r2["condition"] = r1["condition"]                                  # one object: yaml.dump writes &id001 / *id001
    r2["status"] = "approved"
    mini = {"reqset": {**feat["reqset"], "approvals": []}, "requirements": [r1, r2]}
    h2 = _literal_d12(yaml.safe_load(yaml.dump(mini, sort_keys=False, Dumper=yaml.SafeDumper))["requirements"][1])
    mini["reqset"]["approvals"] = [{**LEAD, "date": "2026-11-09", "scope": "REQ-OCCS-TRIP-02",
                                    "reqset_version": feat["reqset"]["version"], "content_sha256": h2}]
    text = yaml.dump(mini, sort_keys=False, Dumper=yaml.SafeDumper, allow_unicode=True)
    parsed = yaml.safe_load(text)
    assert "&id001" in text and "*id001" in text
    assert parsed["requirements"][1]["condition"] is parsed["requirements"][0]["condition"]
    p = tmp_path / "alias.yaml"
    p.write_text(text, encoding="utf-8")
    rs = load_requirement_set(p)
    raw2 = rs.raw_items["REQ-OCCS-TRIP-02"]
    assert "canonical_float32" not in raw2["condition"]["threshold"] and _literal_d12(raw2) == h2
    assert raw2 == parsed["requirements"][1]
    r = rs.by_id("REQ-OCCS-TRIP-02")
    assert r.effective_status == "approved" and r.approval["binding"] == "content_sha256" and not r.notes
    assert "canonical_float32" in r.data["condition"]["threshold"]                 # derived fields are still written


@pytest.mark.parametrize("loader", ["set", "concept"])
def test_a_repeated_mapping_key_is_refused_by_both_loaders(tmp_path, loader):
    """PyYAML keeps the last of two equal keys silently; a reviewer reads the first. Both loaders refuse the file
    (ValueError '<name>: not valid YAML: ...'), so an approval can never cover a value nobody saw."""
    if loader == "set":
        text = V0.read_text(encoding="utf-8")
        i = text.index("id: REQ-COV-TRIP-01")
        j = text.index("value: 4.2", i)
        line_start = text.rindex("\n", 0, j) + 1
        line_end = text.index("\n", j)
        line = text[line_start:line_end]
        assert line.strip().startswith("value: 4.2"), line
        dup = text[:line_end] + "\n" + line.replace("value: 4.2", "value: 4.3", 1) + text[line_end:]
        p = tmp_path / "DUP-SET.yaml"
        p.write_text(dup, encoding="utf-8")
        with pytest.raises(ValueError, match=r"(?s)^DUP-SET\.yaml: not valid YAML: .*found the key 'value' a second"):
            load_requirement_set(p)
    else:
        text = CONCEPT_FIXTURE.read_text(encoding="utf-8")
        assert text.count('date: "2026-11-09"') >= 1
        dup = text.replace('date: "2026-11-09"', 'date: "2026-11-09"\n  date: "2026-11-10"', 1)
        p = tmp_path / "SC-DUP.yaml"
        p.write_text(dup, encoding="utf-8")
        with pytest.raises(ValueError, match=r"(?s)^SC-DUP\.yaml: not valid YAML: .*found the key 'date' a second"):
            load_concept_document(p, schema_path=CONCEPT_SCHEMA_FIXTURE)
    assert yaml.safe_load(dup) is not None                                          # PyYAML alone accepts it


def test_merge_keys_may_still_be_overridden():
    """A key merged in with '<<' and set again explicitly is YAML's override, not a repeated key."""
    from bms_core.requirements import DuplicateKeyError, load_yaml

    assert load_yaml("base: &b {a: 1, b: 2}\nrow:\n  <<: *b\n  b: 3\n")["row"] == {"a": 1, "b": 3}
    with pytest.raises(DuplicateKeyError):
        load_yaml("row:\n  a: 1\n  a: 2\n")
    with pytest.raises(DuplicateKeyError):
        load_yaml("rows:\n  - {id: X, id: Y}\n")
    assert load_yaml("a: 1\nb: [1, 1]\n") == {"a": 1, "b": [1, 1]}


def test_the_repository_files_load_with_the_strict_yaml_reader():
    """V0, POC, the safety set and the concept, and both approval fixtures: no repeated key anywhere."""
    for p in (V0, POC, ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml", FEATURES,
              ROOT / "tests" / "fixtures" / "safety" / "approvals_applied" / "REQSET-M50T-3S4P-SAFETY-V0.yaml",
              ROOT / "tests" / "fixtures" / "safety" / "approvals_pending" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"):
        assert load_requirement_set(p).requirements, p
    for p in (REAL_CONCEPT, ROOT / "tests" / "fixtures" / "safety" / "approvals_applied" / REAL_CONCEPT.name,
              ROOT / "tests" / "fixtures" / "safety" / "approvals_pending" / REAL_CONCEPT.name):
        assert load_concept_document(p)[0]["safety_concept"]["id"] == "SC-M50T-3S4P-V0", p


def test_content_hash_of_a_yaml_date_raises_type_error():
    with pytest.raises(TypeError):
        content_sha256({"id": "REQ-X-TRIP-01", "date": datetime.date(2026, 11, 8)})
    with pytest.raises(TypeError):
        canonical_json({"changes": [{"date": datetime.date(2026, 11, 8)}]})


# ----------------------------------------------------------------------------- approvals (D-12, C10)
def _approved_v0(tmp_path: Path, approvals, *, edit=None, rid: str = "REQ-COV-TRIP-01", name: str = "set.yaml"):
    doc = _yaml(V0)
    row = _row(doc, rid)
    if edit:
        edit(row)
    row["status"] = "approved"
    doc["reqset"]["approvals"] = approvals(_literal_d12(_row(_yaml(V0), rid))) if callable(approvals) else approvals
    rs = load_requirement_set(_write(doc, tmp_path, name))
    return rs, rs.by_id(rid)


def _entry(h: str, **kw) -> dict:
    return {**LEAD, "date": "2026-11-09", "scope": "REQ-COV-TRIP-01", "reqset_version": "0.1.0", "content_sha256": h,
            "decision": ["D-03"], **kw}


def test_a_matching_hash_bound_entry_approves(tmp_path):
    rs, r = _approved_v0(tmp_path, lambda h: [_entry(h)])
    assert r.effective_status == "approved" and r.usable and not r.problems and not r.notes
    assert r.approval == {**LEAD, "date": "2026-11-09", "decision": ["D-03"], "binding": "content_sha256"}
    assert oracle_view(r)["status"] == "approved" and r.approval_stale is None


def test_the_status_flip_does_not_change_the_hash(tmp_path):
    """The hash of the row with status 'assumed' (as committed before approval) approves the row once flipped."""
    doc = _yaml(V0)
    h_assumed = content_sha256(_row(doc, "REQ-OCD-TRIP-01"))
    _, r = _approved_v0(tmp_path, [_entry(h_assumed, scope="REQ-OCD-TRIP-01")], rid="REQ-OCD-TRIP-01")
    assert r.effective_status == "approved"


def test_the_hash_covers_the_row_as_written_without_derived_ticks(tmp_path):
    def drop_ticks(row):
        del row["qualification"]["ticks"]
        del row["recovery"]["ticks"]
    doc = _yaml(V0)
    drop_ticks(_row(doc, "REQ-COV-TRIP-01"))
    h = content_sha256(_row(doc, "REQ-COV-TRIP-01"))
    rs, r = _approved_v0(tmp_path, [_entry(h)], edit=drop_ticks)
    assert r.effective_status == "approved" and r.data["qualification"]["ticks"] == 50     # derived after hashing


def test_edited_content_makes_the_approval_stale_but_keeps_the_row_usable(tmp_path):
    rs, r = _approved_v0(tmp_path, lambda h: [_entry(h)], edit=lambda row: row["condition"]["threshold"].update(value=4.21))
    assert r.effective_status == "assumed" and r.usable is True and r.problems == []
    assert r.notes == ["approval stale: content changed since 2026-11-09 (team lead, requirements owner (team role))"]
    assert r.approval is None and r.approval_stale["reason"] == "content" and r.approval_stale["binding"] == "content_sha256"
    assert r.approval_stale["content_sha256"] == content_sha256(rs.raw_items["REQ-COV-TRIP-01"])
    assert r.approval_stale["approved_content_sha256"] == _literal_d12(_row(_yaml(V0), "REQ-COV-TRIP-01"))
    assert oracle_view(r)["status"] == "assumed"
    # the configuration still derives from the stale row (a late fix never blocks a run, C10)
    assert derive_dut_config(rs, temperature_c=25.0, np_cells=4)["thresholds"][0] == 4.21


def test_a_set_version_mismatch_makes_the_approval_stale(tmp_path):
    _, r = _approved_v0(tmp_path, lambda h: [_entry(h, reqset_version="0.3.0")])
    assert r.effective_status == "assumed" and r.usable and r.approval is None
    assert r.notes[0].startswith("approval stale: requirement set version changed since 2026-11-09 (team lead, ")
    assert "approved for 0.3.0, the requirement set is 0.1.0" in r.notes[0]
    assert r.approval_stale["reason"] == "version"
    assert (r.approval_stale["approved_version"], r.approval_stale["version"]) == ("0.3.0", "0.1.0")


def test_the_same_rule_serves_concept_items_with_concept_version():
    item = {"id": "SG-TEST", "title": "Fixture goal", "status": "approved"}
    h = content_sha256(item)
    entry = {**LEAD, "role": "safety-concept owner (team role)", "date": "2026-11-09", "scope": "SG-TEST",
             "concept_version": "0.3.0", "content_sha256": h, "decision": ["D-02"]}
    ok = resolve_approval("SG-TEST", item, [entry], "0.3.0", version_key="concept_version")
    assert ok["state"] == "approved" and ok["approval"]["binding"] == "content_sha256"
    old = resolve_approval("SG-TEST", item, [entry], "0.4.0", version_key="concept_version")
    assert old["state"] == "stale" and "concept version changed" in old["note"] and "the concept is 0.4.0" in old["note"]
    edited = resolve_approval("SG-TEST", {**item, "title": "Edited"}, [entry], "0.3.0", version_key="concept_version")
    assert edited["state"] == "stale" and edited["note"].startswith("approval stale: content changed since 2026-11-09")
    assert resolve_approval("SG-OTHER", item, [entry], "0.3.0", version_key="concept_version")["state"] == "uncovered"
    dated = resolve_approval("SG-TEST", {**item, "date": datetime.date(2026, 11, 8)}, [entry], "0.3.0",
                             version_key="concept_version")
    assert dated["state"] == "stale" and "cannot be hashed" in dated["note"]          # a YAML date is never approved


def _all_approved(doc: dict, *, version: str) -> dict:
    """Every row approved, with one hash-bound entry per row (the form WP2's approval script produces)."""
    entries = []
    for r in doc["requirements"]:
        if r.get("status") == "undefined":
            continue
        r["status"] = "approved"
        entries.append({**LEAD, "date": "2026-11-09", "scope": r["id"], "reqset_version": version,
                        "content_sha256": content_sha256(r), "decision": ["D-03"]})
    doc["reqset"]["approvals"] = entries
    return doc


def test_built_sets_copy_rows_as_assumed_without_approvals(tmp_path):
    """Critique C2 at the loader level: a base whose rows carry hash-bound approvals loads approved and usable, and its
    configuration derives; a set built from it under a new version keeps every row usable only when it writes the
    rows as 'assumed' with no approvals (the settings rule): copied 'approved' rows with copied entries are stale
    (usable as assumed, C10), copied 'approved' rows without entries are unusable."""
    base_doc = _all_approved(_yaml(V0), version="0.1.0")
    base = load_requirement_set(_write(base_doc, tmp_path, "base.yaml"))
    usable = [r for r in base.requirements if r.effective_status != "undefined"]
    assert all(r.usable and r.effective_status == "approved" and r.approval["binding"] == "content_sha256" for r in usable)
    assert derive_dut_config(base, temperature_c=25.0, np_cells=4)["thresholds"][0] == 4.20

    built = copy.deepcopy(base_doc)
    built["reqset"].update(id="REQSET-UI-T1-0A1B2C3D", version="0.0.1")
    _row(built, "REQ-COV-TRIP-01")["condition"]["threshold"]["value"] = 4.15     # a typed value
    copied = load_requirement_set(_write(built, tmp_path, "copied.yaml"))
    rows = [r for r in copied.requirements if r.effective_status != "undefined"]
    assert all(r.usable and r.effective_status == "assumed" and r.notes for r in rows)

    dropped = copy.deepcopy(built)
    dropped["reqset"]["approvals"] = []
    assert not any(r.usable for r in load_requirement_set(_write(dropped, tmp_path, "dropped.yaml")).requirements
                   if r.effective_status != "undefined")

    rule = copy.deepcopy(dropped)
    for r in rule["requirements"]:
        if r["status"] == "approved":
            r["status"] = "assumed"
    rs = load_requirement_set(_write(rule, tmp_path, "rule.yaml"))
    assert all(r.usable and r.effective_status == "assumed" and not r.notes for r in rs.requirements
               if r.effective_status != "undefined")
    assert derive_dut_config(rs, temperature_c=25.0, np_cells=4)["thresholds"][0] == 4.15


def test_scopes_match_ids_case_sensitively_on_every_platform(tmp_path):
    """fnmatch.fnmatch folds case on Windows, so an entry with scope 'req-cov-trip-01' approved REQ-COV-TRIP-01 there
    and not on Linux. Scopes match case-sensitively everywhere (fnmatch.fnmatchcase)."""
    for scope in ("req-cov-trip-01", "Req-Cov-*", "REQ-cov-TRIP-01"):
        _, r = _approved_v0(tmp_path, lambda h, s=scope: [_entry(h, scope=s)])
        assert r.usable is False and r.effective_status == "assumed", scope
        assert r.problems == ["status is 'approved' but no dated approval entry covers this id"]
    for scope in ("REQ-COV-TRIP-01", "REQ-COV-*", "REQ-*-TRIP-0[1-9]", "REQ-COV-TRIP-0?"):
        _, r = _approved_v0(tmp_path, lambda h, s=scope: [_entry(h, scope=s)])
        assert r.effective_status == "approved" and r.approval["binding"] == "content_sha256", scope
    item = {"id": "SG-TEST", "title": "Fixture goal", "status": "approved"}
    entry = {**LEAD, "date": "2026-11-09", "scope": "sg-test", "concept_version": "0.3.0",
             "content_sha256": content_sha256(item)}
    assert resolve_approval("SG-TEST", item, [entry], "0.3.0", version_key="concept_version")["state"] == "uncovered"


def test_a_legacy_glob_entry_approves_as_before(tmp_path):
    _, r = _approved_v0(tmp_path, [{**LEAD, "date": "2026-11-05", "scope": "REQ-COV-*"}])
    assert r.effective_status == "approved" and r.usable
    assert r.approval == {**LEAD, "date": "2026-11-05", "decision": None, "binding": "legacy"}


def test_a_legacy_glob_never_rescues_a_stale_hash_bound_entry(tmp_path):
    _, r = _approved_v0(tmp_path, lambda h: [{**LEAD, "date": "2026-11-05", "scope": "REQ-*"}, _entry("0" * 64)])
    assert r.effective_status == "assumed" and r.usable and r.notes[0].startswith("approval stale: content changed")


def test_a_matching_re_approval_wins_over_the_stale_entry(tmp_path):
    edit = lambda row: row["condition"]["threshold"].update(value=4.21)            # noqa: E731
    doc = _yaml(V0)
    edit(_row(doc, "REQ-COV-TRIP-01"))
    h_new = content_sha256(_row(doc, "REQ-COV-TRIP-01"))
    _, r = _approved_v0(tmp_path, lambda h_old: [_entry(h_old), _entry(h_new, date="2026-11-12")], edit=edit)
    assert r.effective_status == "approved" and r.approval["date"] == "2026-11-12" and not r.notes


def test_approved_without_a_covering_entry_keeps_the_1_0_rule(tmp_path):
    for approvals in ([], [{**LEAD, "date": None, "scope": "REQ-COV-TRIP-01", "content_sha256": "0" * 64}],
                      [{**LEAD, "date": "2026-11-09", "scope": "REQ-CUV-*"}]):
        _, r = _approved_v0(tmp_path, approvals)
        assert r.effective_status == "assumed" and r.usable is False
        assert r.problems == ["status is 'approved' but no dated approval entry covers this id"] and not r.notes


def test_entries_never_upgrade_an_assumed_row(tmp_path):
    doc = _yaml(V0)
    doc["reqset"]["approvals"] = [_entry(content_sha256(_row(doc, "REQ-COV-TRIP-01")))]
    r = load_requirement_set(_write(doc, tmp_path)).by_id("REQ-COV-TRIP-01")
    assert r.effective_status == "assumed" and r.approval is None and not r.notes


def test_an_approval_never_changes_a_verdict(tmp_path):
    """The same log judged against the plain row, a stale-approved row and an approved row: identical verdicts and
    checks; only the basis of an approved row says 'approved'."""
    log = SignalLog.from_csv(SPIKE / "signals_COV.csv", 0.1)
    rid = "REQ-COV-TRIP-01-ILL"
    raw = _row(_yaml(POC), rid)
    h = _literal_d12(raw)
    out = {}
    for name, entry_hash, value in (("plain", None, None), ("stale", h, 4.19), ("approved", h, None)):
        doc = _yaml(POC)
        row = _row(doc, rid)
        if entry_hash:
            row["status"] = "approved"
            doc["reqset"]["approvals"] = [{**LEAD, "date": "2026-11-09", "scope": rid, "reqset_version": doc["reqset"]["version"],
                                           "content_sha256": entry_hash}]
        if value is not None:
            row["recovery"]["condition"]["threshold"]["assumptions"] = ["edited after approval"]   # content, same values
        rs = load_requirement_set(_write(doc, tmp_path, f"{name}.yaml"))
        checks = evaluate_trip_requirement(oracle_view(rs.by_id(rid)), log)
        out[name] = (rs.by_id(rid), [c.to_dict() for c in checks])
    assert out["stale"][0].notes and out["stale"][0].effective_status == "assumed"
    assert out["approved"][0].effective_status == "approved"
    assert out["stale"][1] == out["plain"][1]
    assert [{**c, "basis": "assumed"} for c in out["approved"][1]] == out["plain"][1]
    assert {c["basis"] for c in out["approved"][1]} == {"approved"}
    assert any(c["verdict"] == PASS for c in out["plain"][1]) and not any(c["verdict"] == FAIL for c in out["plain"][1])


# ----------------------------------------------------------------------------- the concept loader
def test_load_concept_document_validates_and_returns_the_file_hash():
    doc, sha = load_concept_document(CONCEPT_FIXTURE, schema_path=CONCEPT_SCHEMA_FIXTURE)
    assert doc["safety_concept"]["id"] == "SC-TEST-FIXTURE"
    assert sha == hashlib.sha256(CONCEPT_FIXTURE.read_bytes()).hexdigest()
    assert load_concept_document.__defaults__ == (CONCEPT_SCHEMA_PATH,)
    assert CONCEPT_SCHEMA_PATH == ROOT / "requirements" / "schema" / "safety_concept.schema.json"


@pytest.mark.parametrize("mutate, fragment", [
    (lambda d: d.update(extra_block={}), "extra_block"),
    (lambda d: d["safety_concept"].update(owner="x"), "owner"),
    (lambda d: d["safety_goals"][0].update(asil="D"), "asil"),
    (lambda d: d["safety_concept"].update(id="CONCEPT-1"), "safety_concept/id"),
    (lambda d: d["safety_concept"].update(date="2026-11-31"), "safety_concept/date"),
    (lambda d: d["approvals"].append({"by": "team lead", "role": "x", "date": "2026-11-09", "scope": "SG-TEST",
                                      "concept_version": "0.0.1", "content_sha256": "0" * 64, "decision": ["D-02"],
                                      "reqset_version": "0.1.0"}), "reqset_version"),
])
def test_load_concept_document_rejects_what_the_schema_rejects(tmp_path, mutate, fragment):
    doc = _yaml(CONCEPT_FIXTURE)
    mutate(doc)
    p = _write(doc, tmp_path, "SC-TEST.yaml")
    with pytest.raises(ValueError, match=r"^SC-TEST\.yaml: schema validation failed") as e:
        load_concept_document(p, schema_path=CONCEPT_SCHEMA_FIXTURE)
    assert fragment in str(e.value)


def test_load_concept_document_rejects_unquoted_dates_and_bad_yaml(tmp_path):
    text = CONCEPT_FIXTURE.read_text(encoding="utf-8").replace('date: "2026-11-09"', "date: 2026-11-09")
    p = tmp_path / "SC-DATE.yaml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="schema validation failed") as e:
        load_concept_document(p, schema_path=CONCEPT_SCHEMA_FIXTURE)
    assert "safety_concept/date" in str(e.value)
    two = tmp_path / "SC-TWO.yaml"                                  # the two-document draft form is not a concept file
    two.write_text(CONCEPT_FIXTURE.read_text(encoding="utf-8") + "---\nreqset: {}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SC-TWO.yaml: not valid YAML"):
        load_concept_document(two, schema_path=CONCEPT_SCHEMA_FIXTURE)


def _first_with(rows: list, key: str) -> dict:
    return next(r for r in rows if key in r)


@pytest.fixture(scope="module")
def real_concept() -> dict:
    """The concept and its schema are part of the tree: a missing or broken file fails here, it is never skipped."""
    assert REAL_CONCEPT.is_file() and CONCEPT_SCHEMA_PATH.is_file()
    doc, sha = load_concept_document(REAL_CONCEPT)                  # the committed concept loads with its schema
    assert sha == hashlib.sha256(REAL_CONCEPT.read_bytes()).hexdigest()
    return doc


@pytest.mark.parametrize("level, mutate, fragment", [
    ("top level", lambda d: d.update(iso26262_items=[]), "iso26262_items"),
    ("header", lambda d: d["safety_concept"].update(reviewer="x"), "safety_concept"),
    ("goal", lambda d: d["safety_goals"][0].update(reviewer="x"), "safety_goals/0"),
    ("FSR", lambda d: d["functional_safety_requirements"][0].update(reviewer="x"), "functional_safety_requirements/0"),
    ("SWSR", lambda d: d["software_safety_requirements"][0].update(reviewer="x"), "software_safety_requirements/0"),
    ("realized_by", lambda d: _first_with(d["software_safety_requirements"], "realized_by")["realized_by"][0].update(reviewer="x"),
     "realized_by/0"),
    ("regulation row", lambda d: d["regulation_map"][0].update(reviewer="x"), "regulation_map/0"),
    ("surrogate_note", lambda d: d["regulation_map"][0].pop("surrogate_note"), "surrogate_note"),
])
def test_the_real_concept_schema_rejects_unknown_keys_at_every_level(tmp_path, real_concept, level, mutate, fragment):
    """The loader with the default schema (requirements/schema/safety_concept.schema.json): the concept loads, and a
    misspelt key at any level, or a regulation row without its surrogate sentence, fails (contract C, D-06)."""
    doc = copy.deepcopy(real_concept)
    mutate(doc)
    with pytest.raises(ValueError, match="schema validation failed") as e:
        load_concept_document(_write(doc, tmp_path, "SC-MUTATED.yaml"))
    assert fragment in str(e.value), level


def test_load_concept_document_without_its_schema_fails_closed(tmp_path):
    with pytest.raises(RuntimeError, match="is missing: a concept is never loaded unvalidated"):
        load_concept_document(CONCEPT_FIXTURE, schema_path=tmp_path / "missing.schema.json")
    with pytest.raises(FileNotFoundError):
        load_concept_document(tmp_path / "missing.yaml", schema_path=CONCEPT_SCHEMA_FIXTURE)


# ----------------------------------------------------------------------------- canonical DUT configuration hash
def test_the_committed_v0_configuration_hash_equals_the_derived_one():
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    rs = load_requirement_set(V0)
    derived = derive_dut_config(rs, temperature_c=25.0, np_cells=4)
    assert canonical_config_sha256(params) == canonical_config_sha256(derived) == V0_CONFIG_SHA256_25C_NP4
    again = derive_dut_config(rs, temperature_c=25.0, np_cells=4)            # another created_utc, same hash
    assert canonical_config_sha256(again) == V0_CONFIG_SHA256_25C_NP4
    assert set(canonical_config(params)) == {"interface", "thresholds", "delays", "ts_s"}


def test_the_canonical_configuration_is_what_the_dut_receives():
    params = json.loads((ROOT / "dut" / "dut_params_v2.json").read_text(encoding="utf-8"))
    base = canonical_config_sha256(params)
    as_ints = {**params, "thresholds": [int(x) if float(x).is_integer() else x for x in params["thresholds"]],
               "delays": [float(x) for x in params["delays"]], "_comment": "other text",
               "derived_from": {"created_utc": "2030-01-01T00:00:00+00:00"}}
    assert canonical_config_sha256(as_ints) == base                         # 55 and 55.0, 50 and 50.0 are the same
    for change in ({"thresholds": [4.21] + params["thresholds"][1:]}, {"delays": [49] + params["delays"][1:]},
                   {"ts_s": 0.01}, {"interface": "bms_protection_caller_step/v1"}):
        assert canonical_config_sha256({**params, **change}) != base, change
    with pytest.raises(ValueError, match="integer tick count"):
        canonical_config({**params, "delays": [2.5] + params["delays"][1:]})
    with pytest.raises(ValueError, match="not a DUT configuration"):
        canonical_config({"thresholds": [], "delays": []})
    expected = hashlib.sha256(json.dumps(canonical_config(params), sort_keys=True, separators=(",", ":"),
                                         ensure_ascii=False).encode("utf-8")).hexdigest()
    assert base == expected
