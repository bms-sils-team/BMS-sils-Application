"""Machine files of the safety concept (design 9.6 Phase 1 item 2; design 9.5 tests 1, 3, 6 and 12).

* requirements/safety/SC-M50T-3S4P-V0.yaml          Document 1 of docs/safety/requirements_draft.yaml (revision 3)
* requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml      Document 2 (the tier-2 safety calibration profile, oracle input)
* requirements/schema/safety_concept.schema.json    the closed schema of the concept
* tests/fixtures/safety/approvals_pending/          both files in the no-entry form (no approval entry, nothing
                                                    approved), as transcribed before the entries were applied
                                                    (tests/fixtures/safety/approvals_pending/README.md)
* tests/fixtures/safety/approvals_applied/          the no-entry form with the entries applied by the approvals tool,
                                                    marked as a test fixture (tests/fixtures/safety/approvals_applied/
                                                    README.md); its data equal the machine files
* tools/safety/apply_approvals.py                   the approvals tool (D-12) and its data file approvals_pending.yaml,
                                                    which both fixture READMEs document as the regeneration

What is checked:
- the concept validates against its schema (jsonschema directly and through load_concept_document); unknown keys
  fail at every level, a regulation row needs its surrogate note, a YAML date fails;
- the safety set loads with the schema-1.1 loader, every row usable; half-open regions select one OCC and one OCD
  row (test 12); the derived DUT configuration equals the concept's config_binding;
- the 7 copied rows equal their V0 rows in checkable content (test 3); the oracle view of every row is free of
  classification text (test 6);
- revision 3 is transcribed completely: revision 3 after the documented normalisations (file headers) equals the
  machine files, every approved item that is not normalised keeps the content hash revision 3 recorded, and the
  additions from the design (6.5, 7.7a) are its text; the docs files are read pinned to revision 3 (the parsed
  content of docs/safety/requirements_draft.yaml and the two design sections by sha256), so a later revision fails
  with a message instead of changing what is compared;
- the change log records the transcription and the approvals step, and the comments record the confirmation of the
  D-20 wording;
- the machine files carry the approval entries the team lead reviewed and confirmed on 2026-11-09 (decisions.md,
  "Team lead confirmation of 2026-11-09"; D-12): every item revision 3 approves has status `approved` and exactly one
  entry dated 2026-11-09 with revision 3's decision ids, the file version and the D-12 hash of the machine-file item;
  nothing else is approved; the loader approves every row through its hash, and an edit makes an approval stale
  (critique C10). The no-entry fixture keeps the approval-pending path tested and is the machine files without the
  entries; the approvals-applied fixture equals the machine files but for its header note;
- the documented regeneration works from a clone (review finding F16): the commands of both fixture READMEs run
  tools/safety/apply_approvals.py and name only files that exist and that git does not ignore; run into a temporary
  folder, they write the machine files byte for byte and the approvals-applied fixture apart from its note (same data,
  same content_sha256 of every entry); the tool's prepared entries match both forms of the files; a run that fails
  leaves its --out folder as it was (review of 2026-11-10), and the tests the fixture READMEs name exist;
- the D-03 / D-20 numbers (detection thresholds, N = 3 ticks, hazard limits, the region rule and the envelope);
- REQSET-M50T-3S4P-V0 stays byte-identical; the D-17 forbidden words appear only in the exempt places.

Tests that use the platform code: test_concept_loads_through_load_concept_document,
test_safety_set_loads_with_schema_1_1_and_every_row_is_usable, test_pending_fixture_loads_with_every_row_usable_and_assumed,
test_half_open_regions_select_one_current_row_per_channel, test_derived_dut_configuration_matches_config_binding,
test_oracle_view_is_free_of_classification_text, test_machine_files_load_with_hash_bound_approvals and
test_an_edited_row_or_item_makes_its_approval_stale_but_keeps_it_usable need bms_core.requirements and
bms_core.dut_config of schema 1.1 (half-open ranges, hash-bound approvals, canonical configuration hash);
test_status_words_equal_the_vocabulary_module needs bms_core.safety_vocab. The other tests read the files with PyYAML
and jsonschema only; the regeneration tests run tools/safety/apply_approvals.py in a separate Python process (it needs
PyYAML only), and the ignore check needs git (it is skipped where git or a git work tree is missing).
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SCHEMA = ROOT / "requirements" / "schema" / "safety_concept.schema.json"
REV3 = ROOT / "docs" / "safety" / "requirements_draft.yaml"
DUT_PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
FIXTURE = ROOT / "tests" / "fixtures" / "safety" / "approvals_applied"
FIX_CONCEPT = FIXTURE / CONCEPT.name
FIX_SAFETY = FIXTURE / SAFETY.name
PENDING = ROOT / "tests" / "fixtures" / "safety" / "approvals_pending"
PEN_CONCEPT = PENDING / CONCEPT.name
PEN_SAFETY = PENDING / SAFETY.name
# the approvals tool and its data file (review finding F16: committed, not in the git-ignored run folder)
TOOL = ROOT / "tools" / "safety" / "apply_approvals.py"
TOOL_DATA = TOOL.parent / "approvals_pending.yaml"
TOOL_REL = "tools/safety/apply_approvals.py"
FIXTURE_NOTE = f"# TEST FIXTURE (tests/fixtures/safety/approvals_applied/): produced by {TOOL_REL}\n"

V0_SHA256 = "0b3d835f3df4868c007a605e47b9575ac773be2f8892bd2ae5144aad4c6f2294"
SURROGATE = "The 3S4P pack (max 12.6 V) is a low-voltage surrogate, not a high-voltage REESS."
CONTENT_DATE = "2026-11-09"     # the machine content was written on this day; no approval may be dated earlier
APPROVAL_DATE = "2026-11-09"    # the team lead's confirmation of the entries (decisions.md); the date of every entry
APPROVALS_STEP_DATE = "2026-11-10"   # the approvals step applied the entries to the files (its change-log entry)
TRANSCRIPTION_BY = "Claude (safety implementation run, transcription into requirements/)"
APPROVALS_STEP_BY = "Claude (safety implementation run, approvals step)"
# Revision 3 as these tests read it: sha256 over the canonical JSON (D-12 text) of both documents of
# docs/safety/requirements_draft.yaml as yaml.safe_load_all parses them, YAML dates as ISO strings. Equal at commit
# 1b89c1e (revision 3) and at f43646a (a comment changed). The machine files were transcribed from revision 3, so the
# transcription tests compare against exactly this content and say so when the docs file moves on.
REV3_PARSED_SHA256 = "9c832d65524ddc0a0d4db826ded31d131238c303727a5f8520b5c79c7b5d5504"
# The two sections of docs/safety/design_ev_bms_safety.md (revision 3) the additions are taken from, by sha256 of
# their text (from the start marker up to the end marker, universal newlines).
DESIGN_SECTION_SHA256 = {
    "### 6.5 Deviations every REG report row must list": "71720dc0bc3b20085a8662c3688cc098f0eb07c2b635e9e698df0e27d4720a13",
    "**7.7a Unit-level profile": "90b157c04b1b952323448286b7a21cdf77da17de9785300bb29944df981a7154",
}
MOVED_ON = ("{name} is no longer the revision-3 text the machine files were transcribed from (commit 1b89c1e; pinned "
            "sha256 {pinned}, now {now}). These transcription tests compare against revision 3 only: keep a frozen "
            "copy of the revision-3 file under tests/fixtures/safety/ (git show 1b89c1e:{path}) and point the test "
            "there, or reconcile the machine files with the new revision first (the documented normalisations are "
            "listed in the headers of the machine files; for the concept: 'Differences to revision 3' in "
            "requirements/safety/SC-M50T-3S4P-V0.yaml).")
CONCEPT_ROLE = "safety-concept owner (team role)"
SET_ROLE = "requirements owner (team role)"
SAFETY_IDS = ["REQ-COVS-TRIP-01", "REQ-CUVS-TRIP-01", "REQ-OCCS-TRIP-01", "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-01",
              "REQ-OCDS-TRIP-02", "REQ-OCDS-TRIP-03", "REQ-OTS-TRIP-01", "REQ-UT-TRIP-01", "REQ-FET-LOGIC-01",
              "REQ-FET-LOGIC-02", "REQ-FS-INPUT-01", "REQ-FS-AFTER-02", "REQ-ACT-DELAY-01", "REQ-COV-SAFE-01",
              "REQ-CUV-SAFE-01", "REQ-NFT-MISSION-01"]
TIER2_TRIPS = SAFETY_IDS[:8]
COPIES = ["REQ-UT-TRIP-01", "REQ-FET-LOGIC-01", "REQ-FET-LOGIC-02", "REQ-FS-INPUT-01", "REQ-ACT-DELAY-01",
          "REQ-COV-SAFE-01", "REQ-CUV-SAFE-01"]
BLOCK_SCOPES = ("safety_concept.timing", "safety_concept.status_words", "safety_concept.role_holders", "hara",
                "threshold_setup")
ID_LISTS = ("assumptions_of_use", "safety_goals", "functional_safety_requirements", "technical_safety_requirements",
            "software_safety_requirements")
GOAL_VALUE_KEYS = ("asil", "detection_threshold", "latch_threshold", "ftti")
BATTERY_GOALS = ["SG-OVCH", "SG-OVDCH", "SG-OTEMP", "SG-LTCH", "SG-OCUR"]
DEV11_ROWS = ["SWSR-OVCH-01", "SWSR-OVCH-04", "SWSR-OVDCH-01", "SWSR-OVDCH-04", "SWSR-OTEMP-01", "SWSR-OCUR-01",
              "SWSR-OCUR-02", "SWSR-PROP-04b"]
# the approved items whose content differs from revision 3 by a documented normalisation (file header of the concept)
NORMALISED_ITEMS = {"safety_concept.timing", "SG-OVCH", "SG-OVDCH", "SG-OTEMP", "SG-LTCH", "SG-OCUR", "threshold_setup"}


# ----------------------------------------------------------------------------------------- helpers
def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=None)
def _parsed(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _yaml(path: Path):
    """A fresh copy of the parsed file (tests mutate what they get)."""
    return copy.deepcopy(_parsed(path))


def _rev3_sha256(docs) -> str:
    return hashlib.sha256(json.dumps([_dates_to_str(d) for d in docs], sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


@lru_cache(maxsize=None)
def _parsed_rev3() -> tuple:
    """Both documents of revision 3, checked against the pinned parsed content (REV3_PARSED_SHA256)."""
    docs = tuple(yaml.safe_load_all(REV3.read_text(encoding="utf-8")))
    now = _rev3_sha256(docs)
    assert now == REV3_PARSED_SHA256, MOVED_ON.format(name=REV3.name, pinned=REV3_PARSED_SHA256, now=now,
                                                      path="docs/safety/requirements_draft.yaml")
    return docs


def _rev3() -> tuple[dict, dict]:
    d1, d2 = copy.deepcopy(_parsed_rev3())
    return d1, d2


def _concept() -> dict:
    return _yaml(CONCEPT)


def _safety() -> dict:
    return _yaml(SAFETY)


def content_sha256(item: dict) -> str:
    """D-12 recipe (bms_core.requirements.content_sha256): top-level status and approvals removed."""
    body = {k: v for k, v in item.items() if k not in ("status", "approvals")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


def _walk(obj, path=()):
    """(path, value) of every leaf and container, depth first."""
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, path + (i,))


def _dates_to_str(obj):
    if isinstance(obj, dict):
        return {k: _dates_to_str(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_dates_to_str(v) for v in obj]
    if isinstance(obj, (dt.date, dt.datetime)):
        return obj.isoformat()
    return obj


def _approved_to_assumed(obj):
    for path, v in list(_walk(obj)):
        if isinstance(v, dict) and v.get("status") == "approved":
            v["status"] = "assumed"


def _by_id(items: list[dict]) -> dict:
    return {it["id"]: it for it in items}


def concept_item_path(doc: dict, scope: str) -> tuple:
    if scope in BLOCK_SCOPES:
        return tuple(scope.split("."))
    for key in ID_LISTS:
        for i, it in enumerate(doc[key]):
            if it["id"] == scope:
                return (key, i)
    for i, it in enumerate(doc["hara"]["hazardous_events"]):
        if it["id"] == scope:
            return ("hara", "hazardous_events", i)
    raise KeyError(scope)


def _get(doc, path: tuple):
    for p in path:
        doc = doc[p]
    return doc


def _region(text: str) -> dict:
    m = re.fullmatch(r"\[(-?\d+), (-?\d+)([)\]])", text)
    assert m, text
    return {"min": int(m.group(1)), "max": int(m.group(2)), "max_exclusive": m.group(3) == ")"}


def _q(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _setting_bound(row: dict, regions: list[dict], *, np_cells: int, temperature_c: float) -> Decimal:
    """Envelope bound of a setting_envelope row at (T, Np), from the data alone (D-20 item 3)."""
    if "value" in row:
        return Decimal(str(row["value"]))
    rule = row["rule"]
    assert rule["rounding"] == {"mode": "ROUND_HALF_UP", "quantum": 0.01}
    reg = [r for r in regions if r["direction"] == rule["direction"] and Decimal(str(r["min"])) <= Decimal(str(temperature_c))
           and (Decimal(str(temperature_c)) < Decimal(str(r["max"])) if r["max_exclusive"]
                else Decimal(str(temperature_c)) <= Decimal(str(r["max"])))]
    assert len(reg) == 1, (rule, temperature_c, reg)
    return _q(Decimal(str(rule["factor"])) * np_cells * Decimal(str(reg[0]["cell_continuous_a"])))


# ----------------------------------------------------------------------------------------- files, V0, schema
def test_files_are_lf_utf8_with_quoted_dates():
    for p in (CONCEPT, SAFETY, SCHEMA, FIX_CONCEPT, FIX_SAFETY, PEN_CONCEPT, PEN_SAFETY, TOOL, TOOL_DATA):
        raw = p.read_bytes()
        assert b"\r" not in raw, f"{p.name}: CR bytes (its sha256 would differ from a fresh checkout)"
        raw.decode("utf-8")
    for p in (CONCEPT, SAFETY, FIX_CONCEPT, FIX_SAFETY, PEN_CONCEPT, PEN_SAFETY, TOOL_DATA):
        for path, v in _walk(_yaml(p)):
            assert not isinstance(v, (dt.date, dt.datetime)), f"{p.name}: unquoted YAML date at {path}"


def test_v0_is_untouched_and_named_by_the_safety_set():
    assert _sha(V0) == V0_SHA256
    meta = _safety()["reqset"]
    assert meta["derived_from"] == {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": V0_SHA256}
    head = _concept()["safety_concept"]
    assert meta["safety_concept"] == {"id": head["id"], "version": head["version"]} == {"id": "SC-M50T-3S4P-V0",
                                                                                        "version": "0.3.0"}
    assert meta["id"] == "REQSET-M50T-3S4P-SAFETY-V0" and meta["version"] == "0.3.0"


@lru_cache(maxsize=None)
def _validator():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


def _errors(doc) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in _validator().iter_errors(doc)]


def test_concept_validates_against_its_schema():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$id"] == "bms-sils/safety_concept/0.3"
    assert "iso26262_items" not in schema["properties"]                 # D-10: the evidence map is the only list
    assert _errors(_concept()) == []
    assert _errors(_yaml(FIX_CONCEPT)) == []
    assert _errors(_yaml(PEN_CONCEPT)) == []


def _every_object_closed(schema: dict) -> list[str]:
    open_objects = []
    for path, node in _walk(schema):
        if isinstance(node, dict) and (node.get("type") == "object" or "properties" in node) and "allOf" not in node:
            if node.get("additionalProperties") is not False and path[-1:] != ("planned_row",) and \
                    path[-1:] not in (("fsr",), ("tsr",), ("swsr",)):
                open_objects.append("/".join(map(str, path)))
    return open_objects


def test_every_schema_object_is_closed_except_planned_row():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert _every_object_closed(schema) == []
    assert "additionalProperties" not in schema["$defs"]["planned_row"]


@pytest.mark.parametrize("where", ["header", "timing", "goal", "goal_margin", "region_row", "hazardous_event", "fsr",
                                   "tsr", "swsr", "realized_by", "modelled_by", "evidence", "regulation_row",
                                   "setting_envelope_row", "threshold_setup", "known_deviation", "unit_item"])
def test_schema_rejects_an_unknown_key_at_every_level(where):
    doc = _concept()
    goals = _by_id(doc["safety_goals"])
    swsr = _by_id(doc["software_safety_requirements"])
    target = {
        "header": doc["safety_concept"],
        "timing": doc["safety_concept"]["timing"],
        "goal": goals["SG-OVCH"],
        "goal_margin": goals["SG-OCUR"]["margin"],
        "region_row": goals["SG-OCUR"]["detection_thresholds"][0],
        "hazardous_event": doc["hara"]["hazardous_events"][0],
        "fsr": doc["functional_safety_requirements"][0],
        "tsr": doc["technical_safety_requirements"][0],
        "swsr": swsr["SWSR-OVCH-01"],
        "realized_by": swsr["SWSR-OVCH-01"]["realized_by"][0],
        "modelled_by": _by_id(doc["technical_safety_requirements"])["TSR-OVCH-03a"]["modelled_by"][0],
        "evidence": swsr["SWSR-OVCH-01"]["evidence"],
        "regulation_row": doc["regulation_map"][3],
        "setting_envelope_row": doc["setting_envelope"]["rows"][0],
        "threshold_setup": doc["threshold_setup"]["envelope"]["bounds"][0],
        "known_deviation": doc["known_deviations"][0],
        "unit_item": doc["unit_profile"][0],
    }[where]
    target["statuss"] = "approved"                                           # a typo must fail
    assert any("statuss" in e for e in _errors(doc)), where


@pytest.mark.parametrize("mutation", ["no_surrogate_note", "other_surrogate_text", "yaml_date", "free_text_id",
                                      "credited_missing_fsr", "credited_missing_swsr", "region_string",
                                      "unknown_scope", "approved_value_typo", "unknown_top_level", "iso26262_items"])
def test_schema_rejects_known_bad_concepts(mutation):
    doc = _concept()
    if mutation == "no_surrogate_note":
        del doc["regulation_map"][5]["surrogate_note"]
    elif mutation == "other_surrogate_text":
        doc["regulation_map"][0]["surrogate_note"] = "a low-voltage pack"
    elif mutation == "yaml_date":
        doc["changes"][0]["date"] = dt.date(2026, 11, 3)
    elif mutation == "free_text_id":
        _by_id(doc["known_deviations"])["DEV-08"]["requirement"] = "MB-08 (re-enable while the hazard persists)"
    elif mutation == "credited_missing_fsr":
        del doc["functional_safety_requirements"][0]["credited"]
    elif mutation == "credited_missing_swsr":
        del doc["software_safety_requirements"][0]["credited"]
    elif mutation == "region_string":
        _by_id(doc["safety_goals"])["SG-OCUR"]["detection_thresholds"][0]["max"] = "25)"
    elif mutation == "unknown_scope":
        doc["software_safety_requirements"][0]["realized_by"][0]["scope"] = "trip_only"
    elif mutation == "approved_value_typo":
        _by_id(doc["safety_goals"])["SG-OVCH"]["asil"]["status"] = "aproved"
    elif mutation == "unknown_top_level":
        doc["safety_goal"] = []
    elif mutation == "iso26262_items":
        doc["iso26262_items"] = [{"ref": "ISO 26262-3:2018 cl. 5-7", "status": "not_applicable_in_sil"}]
    assert _errors(doc), mutation


@pytest.mark.parametrize("mutation", ["unknown_key", "bad_hash", "yaml_date", "bad_decision", "version_typo"])
def test_schema_checks_the_approval_entries(mutation):
    doc = _concept()                                         # the machine concept carries the confirmed entries
    entry = doc["safety_concept"]["approvals"][0]
    assert _errors(doc) == []
    if mutation == "unknown_key":
        entry["reqset_version"] = "0.3.0"                    # the concept's entries carry concept_version
    elif mutation == "bad_hash":
        entry["content_sha256"] = entry["content_sha256"].upper()
    elif mutation == "yaml_date":
        entry["date"] = dt.date(2026, 11, 9)
    elif mutation == "bad_decision":
        entry["decision"] = ["D-4"]
    elif mutation == "version_typo":
        entry["concept_version"] = "0.3"
    assert _errors(doc), mutation


def test_tsr_rows_need_no_credited_flag_and_modelled_by_needs_no_scope():
    doc = _concept()
    assert not any("credited" in r for r in doc["technical_safety_requirements"])    # C8: none of the 46 TSR has it
    assert all("credited" in r for r in doc["functional_safety_requirements"] + doc["software_safety_requirements"])
    tsr = _by_id(doc["technical_safety_requirements"])["TSR-OVCH-03a"]
    assert all("scope" not in link for link in tsr["modelled_by"])
    verif = [r["id"] for key in ("functional_safety_requirements", "technical_safety_requirements",
                                 "software_safety_requirements") for r in doc[key] if "verifiable" in r]
    assert verif == ["FSR-SENS-03", "TSR-SENS-03", "SWSR-SENS-05"]
    assert _errors(doc) == []


def test_concept_loads_through_load_concept_document():
    from bms_core.requirements import CONCEPT_SCHEMA_PATH, load_concept_document

    assert Path(CONCEPT_SCHEMA_PATH).resolve() == SCHEMA.resolve()
    doc, sha = load_concept_document(CONCEPT)
    assert sha == _sha(CONCEPT) and doc["safety_concept"]["id"] == "SC-M50T-3S4P-V0"
    assert len(doc["safety_concept"]["approvals"]) == 172
    fdoc, fsha = load_concept_document(FIX_CONCEPT)
    assert fsha == _sha(FIX_CONCEPT) and len(fdoc["safety_concept"]["approvals"]) == 172
    pdoc, psha = load_concept_document(PEN_CONCEPT)
    assert psha == _sha(PEN_CONCEPT) and pdoc["safety_concept"]["approvals"] == []


# ----------------------------------------------------------------------------------------- the safety set under 1.1
def test_safety_set_loads_with_schema_1_1_and_every_row_is_usable():
    from bms_core.requirements import SCHEMA_VERSION, load_requirement_set

    assert SCHEMA_VERSION == "1.1"
    rs = load_requirement_set(SAFETY)
    assert rs.sha256 == _sha(SAFETY)
    assert [r.id for r in rs.requirements] == SAFETY_IDS                       # 17 rows, 8 tier-2 trips first
    bad = [(r.id, r.problems, r.notes) for r in rs.requirements if not r.usable or r.problems or r.notes]
    assert not bad, bad
    assert {r.effective_status for r in rs.requirements} == {"approved"}      # the confirmed entries (D-12)
    assert {(r.approval["binding"], r.approval["date"]) for r in rs.requirements} == {("content_sha256", APPROVAL_DATE)}


def test_pending_fixture_loads_with_every_row_usable_and_assumed():
    """The approval-pending path: the no-entry form loads with every row usable as assumed, no note, no approval."""
    from bms_core.requirements import load_requirement_set

    rs = load_requirement_set(PEN_SAFETY)
    assert [r.id for r in rs.requirements] == SAFETY_IDS
    bad = [(r.id, r.problems, r.notes) for r in rs.requirements
           if not r.usable or r.problems or r.notes or r.approval is not None or r.approval_stale is not None]
    assert not bad, bad
    assert {r.effective_status for r in rs.requirements} == {"assumed"}


def test_tier2_trip_rows_carry_the_reaction_budget_and_n_3():
    rows = _by_id(_safety()["requirements"])
    for rid in SAFETY_IDS:
        r = rows[rid]
        if rid in TIER2_TRIPS:
            assert r["kind"] == "trip"
            assert r["reaction_budget"] == {"ticks": 4, "basis": "assumed"}
            assert r["qualification"] == {"time_s": 0.3, "ticks": 3, "basis": "assumed"}      # N = 3 ticks (D-03 Q2)
        else:
            assert "reaction_budget" not in r, rid
    timing = _concept()["safety_concept"]["timing"]
    d = timing["defaults"]
    assert (d["sw_budget_ticks"], d["actuator_delay_ticks"]) == (4, 1)                       # B_sw = N 3 + d 1 (D-04)
    assert rows["REQ-ACT-DELAY-01"]["delay_ticks"] == d["actuator_delay_ticks"]
    assert timing["ts_ms"] == 100 and timing["margin_min_ms"] == 150
    assert timing["hold_exception"] == {"k_ticks": 1, "status": "approved", "decision": "D-04"}   # approved K = 1 (D-04)
    pending = _yaml(PEN_CONCEPT)["safety_concept"]["timing"]
    assert pending["hold_exception"] == {"k_ticks": 1, "status": "assumed", "decision": "D-04"}   # no-entry form


@pytest.mark.parametrize("temperature_c, occ, ocd", [
    (-30.0, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-03"), (9.9, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-03"),
    (10.0, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-02"), (24.9, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-02"),
    (25.0, "REQ-OCCS-TRIP-01", "REQ-OCDS-TRIP-01"), (60.0, "REQ-OCCS-TRIP-01", "REQ-OCDS-TRIP-01")])
def test_half_open_regions_select_one_current_row_per_channel(temperature_c, occ, ocd):
    from bms_core.requirements import load_requirement_set

    rs = load_requirement_set(SAFETY)
    ids = [r.id for r in rs.applicable_trips(temperature_c=temperature_c, np_cells=4, tier="A")]
    assert [i for i in ids if i.startswith("REQ-OCCS")] == [occ]
    assert [i for i in ids if i.startswith("REQ-OCDS")] == [ocd]
    for ch in ("COV", "CUV", "OCC", "OCD", "OT", "UT"):
        assert len([r for r in rs.applicable_trips(temperature_c=temperature_c, np_cells=4, tier="A")
                    if r.channel == ch]) == 1, (ch, temperature_c)


def test_derived_dut_configuration_matches_config_binding():
    from bms_core.dut_config import canonical_config_sha256, derive_dut_config
    from bms_core.requirements import load_requirement_set

    head = _concept()["safety_concept"]
    binding = {b["reqset"]: b for b in head["config_binding"]}
    cfg = derive_dut_config(load_requirement_set(SAFETY), temperature_c=25.0, np_cells=4)
    assert cfg["thresholds"] == [4.23, 4.1, 2.44, 2.7, 16.3, 1.0, -34.92, -1.0, 57.0, 50.0, -20.0, -15.0]
    assert cfg["delays"] == [3, 20, 3, 20, 3, 10, 3, 10, 3, 50, 50, 50]
    b = binding["REQSET-M50T-3S4P-SAFETY-V0"]
    assert (b["temperature_c"], b["np"], b["ns"]) == (25.0, 4, 3)
    assert canonical_config_sha256(cfg) == b["derived_dut_config_sha256"]
    v0 = binding["REQSET-M50T-3S4P-V0"]
    params = json.loads(DUT_PARAMS_V2.read_text(encoding="utf-8"))
    assert canonical_config_sha256(params) == v0["derived_dut_config_sha256"]
    assert canonical_config_sha256(derive_dut_config(load_requirement_set(V0), temperature_c=25.0, np_cells=4)) \
        == v0["derived_dut_config_sha256"]


def test_concept_binds_the_requirement_sets_on_disk():
    reqsets = {r["id"]: r for r in _concept()["safety_concept"]["reqsets"]}
    assert reqsets["REQSET-M50T-3S4P-V0"] == {"id": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "sha256": _sha(V0),
                                              "role": "tier1_operating_limits"}
    assert reqsets["REQSET-M50T-3S4P-SAFETY-V0"] == {"id": "REQSET-M50T-3S4P-SAFETY-V0", "version": "0.3.0",
                                                     "sha256": _sha(SAFETY), "role": "tier2_safety_calibration_profile"}
    # each fixture's concept binds the set file next to it
    for folder in (FIXTURE, PENDING):
        freqsets = {r["id"]: r for r in _yaml(folder / CONCEPT.name)["safety_concept"]["reqsets"]}
        assert freqsets["REQSET-M50T-3S4P-SAFETY-V0"]["sha256"] == _sha(folder / SAFETY.name), folder.name
        assert freqsets["REQSET-M50T-3S4P-V0"]["sha256"] == V0_SHA256


def _checkable(obj):
    """Test 3: drop the texts that may differ in a copy (nested source / derivation / assumptions)."""
    if isinstance(obj, dict):
        return {k: _checkable(v) for k, v in obj.items() if k not in ("source", "derivation", "assumptions")}
    if isinstance(obj, list):
        return [_checkable(v) for v in obj]
    return obj


@pytest.mark.parametrize("rid", COPIES)
def test_copied_rows_equal_their_v0_rows_in_checkable_content(rid):
    v0 = _by_id(_yaml(V0)["requirements"])[rid]
    row = _by_id(_safety()["requirements"])[rid]
    assert row["copied_from"] == {"reqset": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "id": rid}
    skip = ("title", "rationale", "status", "copied_from", "verification_methods")
    assert _checkable({k: v for k, v in row.items() if k not in skip}) == \
        _checkable({k: v for k, v in v0.items() if k not in skip})


TOKENS = ("SG-", "FSR-", "TSR-", "SWSR-", "ASIL", " QM ", "R100", "KMVSS", "GB 38031", "GB38031", "ISO 6469",
          "ISO 26262", "AoU", "FTTI", "dut")


def test_oracle_view_is_free_of_classification_text():
    from bms_core.requirements import load_requirement_set, oracle_view

    for r in load_requirement_set(SAFETY).requirements:
        flat = str(oracle_view(r)).lower()
        found = [t for t in TOKENS if t.lower() in flat]
        assert not found, (r.id, found)


# ----------------------------------------------------------------------------------------- the confirmed approval entries
def _allowed_approved_paths(doc: dict, scopes: list[str]) -> set:
    """The status paths an approval of ``scopes`` sets: each item's own status, the value statuses revision 3 marks
    approved inside an approved goal, and timing.hold_exception (the structured form of the approved K = 1 exception)."""
    allowed = set()
    for scope in scopes:
        base = concept_item_path(doc, scope)
        allowed.add(base + ("status",))
        item = _get(doc, base)
        if scope.startswith("SG-"):
            allowed |= {base + (k, "status") for k in GOAL_VALUE_KEYS if isinstance(item.get(k), dict)
                        and "status" in item[k]}
            allowed |= {base + ("detection_thresholds", i, "status") for i in range(len(item.get("detection_thresholds", [])))}
        if scope == "safety_concept.timing":
            allowed.add(base + ("hold_exception", "status"))
    return allowed


def _binding_index(concept: dict) -> int:
    return next(i for i, r in enumerate(concept["safety_concept"]["reqsets"]) if r["id"] == "REQSET-M50T-3S4P-SAFETY-V0")


def test_machine_files_carry_exactly_the_confirmed_approval_entries():
    """The team lead reviewed and confirmed the 189 entries Claude transcribed from revision 3 on 2026-11-09
    (decisions.md, "Team lead confirmation of 2026-11-09"; D-12). Every item revision 3 approves has status approved and
    exactly one entry: scope, role, by and decision as in revision 3, dated 2026-11-09, bound to the file version and to
    the D-12 hash of the machine-file item. Nothing else is approved; what revision 3 keeps assumed stays assumed."""
    d1, d2 = _rev3()
    concept, safety = _concept(), _safety()
    assert "approvals" not in concept                                          # revision 3's top-level list is gone
    assert (len(concept["safety_concept"]["approvals"]), len(safety["reqset"]["approvals"])) == (172, 17)
    for entries, rev, version_key, version, role in (
            (concept["safety_concept"]["approvals"], d1["approvals"], "concept_version",
             concept["safety_concept"]["version"], CONCEPT_ROLE),
            (safety["reqset"]["approvals"], d2["reqset"]["approvals"], "reqset_version", safety["reqset"]["version"],
             SET_ROLE)):
        assert [e["scope"] for e in entries] == [a["scope"] for a in rev]            # 172 + 17, each scope once
        assert len({e["scope"] for e in entries}) == len(entries)
        for e, a in zip(entries, rev):
            assert set(e) == {"scope", "role", "by", "date", "decision", version_key, "content_sha256"}
            assert (e["role"], e["by"], e["decision"], e[version_key]) == (role, "team lead", a["decision"], version)
            assert (a["role"], a["by"], a[version_key]) == (role, "team lead", version)
            assert isinstance(e["date"], str) and e["date"] == APPROVAL_DATE
            assert dt.date.fromisoformat(e["date"]) >= dt.date.fromisoformat(CONTENT_DATE)   # critique C7
    # each entry's hash is the D-12 hash of its item in the machine file, and that item is approved
    for e in concept["safety_concept"]["approvals"]:
        item = _get(concept, concept_item_path(concept, e["scope"]))
        assert item["status"] == "approved" and content_sha256(item) == e["content_sha256"], e["scope"]
    rows = _by_id(safety["requirements"])
    for e in safety["reqset"]["approvals"]:
        assert rows[e["scope"]]["status"] == "approved" and content_sha256(rows[e["scope"]]) == e["content_sha256"]
    # nothing is approved without an entry: the approved statuses are exactly the covered items and their values
    scopes = [e["scope"] for e in concept["safety_concept"]["approvals"]]
    found = {p for p, v in _walk(concept) if p and p[-1] == "status" and v == "approved"}
    assert found == _allowed_approved_paths(concept, scopes)
    # the same set read from revision 3 itself: its 200 approved statuses plus the structured hold exception
    rev_found = {p for p, v in _walk(d1) if p and p[-1] == "status" and v == "approved"}
    assert len(rev_found) == 200 and found == rev_found | {("safety_concept", "timing", "hold_exception", "status")}
    assert {p for p, v in _walk(safety) if p and p[-1] == "status" and v == "approved"} == \
        {("requirements", i, "status") for i in range(len(SAFETY_IDS))}
    for name, doc in (("concept", concept), ("safety set", safety)):
        assert not [p for p, v in _walk(doc) if p and p[-1] == "basis" and v == "approved"], name
    # what revision 3 keeps assumed stays assumed
    for rid in ("FSR-SENS-03", "TSR-SENS-03", "SWSR-SENS-05"):
        assert _get(concept, concept_item_path(concept, rid))["status"] == "assumed"
    assert concept["safety_concept"]["status"] == "assumed"
    assert _by_id(concept["safety_goals"])["SG-OVCH"]["latent_sensing_faults"]["fdti"]["status"] == "assumed"
    planned = [r["planned_row"] for r in concept["software_safety_requirements"] if "planned_row" in r]
    assert len(planned) == 15 and all(p["status"] == "assumed" for p in planned)


def test_pending_fixture_carries_no_approval_entry_and_no_approved_status():
    """The no-entry form (tests/fixtures/safety/approvals_pending/): the machine files as transcribed before the team
    lead's review, kept so that the approval-pending path stays tested."""
    concept, safety = _yaml(PEN_CONCEPT), _yaml(PEN_SAFETY)
    assert concept["safety_concept"]["approvals"] == [] and safety["reqset"]["approvals"] == []
    assert "approvals" not in concept
    for name, doc in (("concept", concept), ("safety set", safety)):
        approved = [p for p, v in _walk(doc) if p and p[-1] in ("status", "basis") and v == "approved"]
        assert not approved, (name, approved[:5])


def test_pending_fixture_is_the_machine_files_without_the_entries():
    """The machine files without the entries, with the approved statuses set back to assumed and the binding naming the
    fixture set, are the no-entry fixture: applying the entries changed nothing else. When the machine files change,
    the fixture is written again from them (tests/fixtures/safety/approvals_pending/README.md)."""
    concept, safety = _concept(), _safety()
    scopes = [e["scope"] for e in concept["safety_concept"]["approvals"]]
    for p in _allowed_approved_paths(concept, scopes):
        _get(concept, p[:-1])["status"] = "assumed"
    concept["safety_concept"]["approvals"] = []
    concept["safety_concept"]["reqsets"][_binding_index(concept)]["sha256"] = _sha(PEN_SAFETY)
    assert _without_the_approvals_step(concept) == _yaml(PEN_CONCEPT)
    for r in safety["requirements"]:
        r["status"] = "assumed"
    safety["reqset"]["approvals"] = []
    assert safety == _yaml(PEN_SAFETY)


# ----------------------------------------------------------------------------------------- revision 3, normalised
def _normalised_rev3_concept(machine: dict) -> dict:
    """Revision 3 Document 1 with exactly the normalisations listed in the concept's file header."""
    d1, _ = _rev3()
    d = _dates_to_str(copy.deepcopy(d1))
    rev_entries = d.pop("approvals")
    del d["iso26262_items"]
    head = d["safety_concept"]
    head["schema"] = "bms-sils/safety_concept/0.3"
    sha = {"REQSET-M50T-3S4P-V0": V0_SHA256, "REQSET-M50T-3S4P-SAFETY-V0": _sha(SAFETY)}
    for r in head["reqsets"]:
        assert r["sha256"] == "<fill in at review>"
        r["sha256"] = sha[r["id"]]
    mb = {b["reqset"]: b for b in machine["safety_concept"]["config_binding"]}
    for b in head["config_binding"]:
        assert b["derived_dut_config_sha256"].startswith("<fill in at review")
        b["ns"] = 3
        b["derived_dut_config_sha256"] = mb[b["reqset"]]["derived_dut_config_sha256"]   # checked in its own test
    head["timing"]["margin_min_ms"] = 150
    head["timing"]["hold_exception"] = {"k_ticks": 1, "status": "approved", "decision": "D-04"}
    # the entries move into the header, dated with the team lead's confirmation (2026-11-09); the hash of a normalised
    # item is the one of its machine-file item (checked in test_machine_files_carry_exactly_the_confirmed_approval_entries)
    machine_hash = {e["scope"]: e["content_sha256"] for e in machine["safety_concept"]["approvals"]}
    head["approvals"] = [dict(a, date=APPROVAL_DATE, content_sha256=machine_hash[a["scope"]])
                         if a["scope"] in NORMALISED_ITEMS else dict(a, date=APPROVAL_DATE) for a in rev_entries]

    goals = _by_id(d["safety_goals"])
    for gid, unit in (("SG-OVCH", "V"), ("SG-OVDCH", "V"), ("SG-OTEMP", "degC"), ("SG-LTCH", "degC")):
        goals[gid]["margin"]["unit"] = unit
    goals["SG-OVDCH"]["timing_budget"]["design_rule_ms"] = 1000
    ocur = goals["SG-OCUR"]
    assert ocur["margin"] == {"sensor_error": "max(1 % of reading, 0.1 A)", "rise_allowance": "not used: the hazard "
                              "is thermal and time-dependent; an I2t limit (v3) would be more faithful [A]"}
    ocur["margin"] = {"sensor_error": {"relative": 0.01, "absolute_min": 0.1}, "rise_allowance": 0.0, "unit": "A",
                      "rise_basis": "sensor error max(1 % of reading, 0.1 A); rise allowance " + ocur["margin"]["rise_allowance"]}
    rows = []
    for r in ocur["detection_thresholds"]:
        r = dict(r)
        r.update(_region(r.pop("region_c")))
        cell = re.match(r"1\.2 x 4 x ([0-9.]+) A", r["derivation"])
        r.update(cell_continuous_a=float(cell.group(1)), factor=1.2, hazard_factor=1.25)
        rows.append(r)
    ocur["detection_thresholds"] = rows
    for b in d["threshold_setup"]["envelope"]["bounds"]:
        if "bounds_3s4p" in b:
            b["bounds_3s4p"] = [dict(_region(x["region_c"]), bound=x["bound"]) for x in b["bounds_3s4p"]]

    devs = _by_id(d["known_deviations"])
    assert devs["DEV-08"]["requirement"] == "MB-08 (re-enable while the hazard persists)"
    devs["DEV-08"].update(requirement="MB-08", note="re-enable while the hazard persists")
    assert (devs["DEV-11"]["goal"], devs["DEV-11"]["requirement"]) == ("all battery goals", "tier concept (design 4.4)")
    devs["DEV-11"].update(goal=BATTERY_GOALS, requirement=DEV11_ROWS,
                          note="goal: all battery goals; requirement: the tier concept (design 4.4), realised in v2 by "
                               "the tier-2 rows of the safety calibration profile (D-09 8-1)")

    for row in d["regulation_map"]:
        row["surrogate_note"] = SURROGATE
        row.setdefault("scenarios", [])
        if row["id"].startswith("KMVSS-48"):
            assert "edition" not in row
            row["edition"] = "국토교통부고시 제2026-359호"

    # additions without a revision-3 counterpart are taken from the machine file and checked by their own tests
    for key in ("setting_envelope", "regulation_deviations", "unit_profile"):
        d[key] = machine[key]
    # the change log: revision 3's entries, then the transcription and the approvals step
    # (test_the_change_log_records_the_transcription_and_the_applied_approvals checks these two)
    extra = machine["changes"][len(d["changes"]):]
    assert [c["by"] for c in extra] == [TRANSCRIPTION_BY, APPROVALS_STEP_BY], [c["by"] for c in extra]
    d["changes"] += extra
    return d


def _without_the_approvals_step(concept: dict) -> dict:
    """The concept's change log without the last entry, which records the approvals step: the no-entry form was
    written before that step."""
    assert concept["changes"][-1]["by"] == APPROVALS_STEP_BY
    concept["changes"] = concept["changes"][:-1]
    return concept


def test_revision3_concept_is_transcribed_with_the_documented_normalisations_only():
    machine = _concept()
    expected = _normalised_rev3_concept(machine)
    assert list(machine) == list(expected) or set(machine) == set(expected)
    for key in expected:
        assert machine[key] == expected[key], f"{key} differs from revision 3 beyond the documented normalisations"
    assert machine == expected


def test_revision3_safety_set_is_transcribed_with_the_documented_normalisations_only():
    """Document 2 is content-identical: its 17 entries keep their revision-3 hashes and only take the date of the team
    lead's confirmation (2026-11-09) instead of the decision date (2026-11-08)."""
    _, d2 = _rev3()
    d = _dates_to_str(copy.deepcopy(d2))
    assert len(d["reqset"]["approvals"]) == 17 and {a["date"] for a in d["reqset"]["approvals"]} == {"2026-11-08"}
    d["reqset"]["approvals"] = [dict(a, date=APPROVAL_DATE) for a in d["reqset"]["approvals"]]
    assert d["reqset"]["derived_from"]["sha256"] == "<fill in at review>"
    d["reqset"]["derived_from"]["sha256"] = V0_SHA256
    assert _safety() == d


def test_revision3_is_transcribed_into_the_no_entry_form_as_well():
    """The no-entry fixture is revision 3 with the same normalisations, every approved status set to assumed and no
    entries (the form the machine files had before the team lead's confirmation was applied)."""
    expected = _without_the_approvals_step(_normalised_rev3_concept(_concept()))
    _approved_to_assumed(expected)
    expected["safety_concept"]["approvals"] = []
    expected["safety_concept"]["reqsets"][_binding_index(expected)]["sha256"] = _sha(PEN_SAFETY)
    assert _yaml(PEN_CONCEPT) == expected
    _, d2 = _rev3()
    d = _dates_to_str(copy.deepcopy(d2))
    d["reqset"]["approvals"] = []
    d["reqset"]["derived_from"]["sha256"] = V0_SHA256
    _approved_to_assumed(d)
    assert _yaml(PEN_SAFETY) == d


def test_every_unnormalised_approved_item_keeps_the_revision3_content_hash():
    """182 of the 189 approved items are byte-for-byte the content revision 3 hashed (compared on the machine files,
    whose statuses are approved as in revision 3); the other 7 are the normalised items."""
    d1, d2 = _rev3()
    concept, safety = _concept(), _safety()
    differing = set()
    for a in d1["approvals"]:
        if content_sha256(_get(concept, concept_item_path(concept, a["scope"]))) != a["content_sha256"]:
            differing.add(a["scope"])
    rows = _by_id(safety["requirements"])
    for a in d2["reqset"]["approvals"]:
        assert content_sha256(rows[a["scope"]]) == a["content_sha256"], a["scope"]
    assert differing == NORMALISED_ITEMS


def test_counts_of_the_concept_items():
    doc = _concept()
    counts = {k: len(v) for k, v in doc.items() if isinstance(v, list)}
    assert counts == {"assumptions_of_use": 15, "operating_modes": 8, "safety_goals": 9,
                      "functional_safety_requirements": 44, "technical_safety_requirements": 46,
                      "software_safety_requirements": 38, "known_deviations": 12, "safety_validation_criteria": 9,
                      "regulation_map": 32, "regulation_deviations": 10, "unit_profile": 7, "changes": 6}
    hara = doc["hara"]
    assert (len(hara["operational_situations"]), len(hara["malfunctioning_behaviours"]),
            len(hara["hazardous_events"])) == (13, 11, 18)
    assert sum("planned_row" in r for r in doc["software_safety_requirements"]) == 15
    assert [u["id"] for u in doc["unit_profile"]] == [f"U{i}" for i in range(1, 8)]
    assert {u["id"]: u["phase1_status"] for u in doc["unit_profile"]} == {
        "U1": "partial", "U2": "missing", "U3": "missing", "U4": "missing", "U5": "partial", "U6": "partial",
        "U7": "missing"}
    assert [r["id"] for r in doc["regulation_deviations"]] == [f"REGDEV-{i:02d}" for i in range(1, 11)]
    reg_ids = {s for row in doc["regulation_map"] for s in row["scenarios"]}
    for dev in doc["regulation_deviations"]:
        assert set(dev["applies_to"]) == reg_ids                        # design 6.5: every REG report row lists them
    assert [c["date"] for c in doc["changes"][-2:]] == [CONTENT_DATE, APPROVALS_STEP_DATE]
    assert len(_yaml(PEN_CONCEPT)["changes"]) == 5                       # the no-entry form predates the approvals step


def test_the_change_log_records_the_transcription_and_the_applied_approvals():
    """The change log must say what the file carries (review of 2026-11-10: its last entry still said that no
    approval entries existed after the confirmed entries had been applied). The transcription entry is history and
    stays; the entry after it records the approvals step with the counts, the date and the version of the entries in
    the files. `changes` lies in no approval scope, so adding an entry changes no content hash."""
    concept, safety = _concept(), _safety()
    centries, sentries = concept["safety_concept"]["approvals"], safety["reqset"]["approvals"]
    transcription, step = concept["changes"][-2:]
    assert transcription["by"] == TRANSCRIPTION_BY and transcription["date"] == CONTENT_DATE
    assert "no approval entries yet" in transcription["impact"]          # true when it was written
    assert step == {
        "date": APPROVALS_STEP_DATE, "by": APPROVALS_STEP_BY, "ids": ["*"],
        "reason": f"the team lead reviewed and confirmed the {len(centries) + len(sentries)} approval entries "
                  f"transcribed from revision 3 on {APPROVAL_DATE} (decisions.md, Team lead confirmation of 2026-11-09)",
        "impact": f"{len(centries)} entries in safety_concept.approvals and {len(sentries)} in reqset.approvals of "
                  f"REQSET-M50T-3S4P-SAFETY-V0, dated {APPROVAL_DATE}, bound to content_sha256 and version "
                  f"{concept['safety_concept']['version']}; every status that revision 3 approves is approved, and so is "
                  "timing.hold_exception; the binding of the safety set (reqsets) names the new set file; no value "
                  "changed"}
    assert (len(centries), len(sentries)) == (172, 17)
    assert {e["date"] for e in centries + sentries} == {APPROVAL_DATE}
    assert dt.date.fromisoformat(step["date"]) >= dt.date.fromisoformat(APPROVAL_DATE)        # critique C7
    # whenever a file carries entries, an entry that said there were none is followed by one that records them
    for doc, entries in ((concept, centries), (_yaml(FIX_CONCEPT), _yaml(FIX_CONCEPT)["safety_concept"]["approvals"])):
        said_none = [i for i, c in enumerate(doc["changes"]) if "no approval entries yet" in c["impact"]]
        if entries:
            assert said_none and all(any(c["by"] == APPROVALS_STEP_BY for c in doc["changes"][i + 1:])
                                     for i in said_none)
    # no approval scope covers the change log
    assert not [e for e in centries if e["scope"] == "changes" or e["scope"].startswith("changes.")]


def test_the_comments_record_the_confirmation_of_the_d20_wording():
    """The comment above threshold_setup said that the confirmation of the D-20 English wording was open; the team
    lead confirmed it on 2026-11-09 (decisions.md, D-20 open point 11). The no-entry form keeps the text it had."""
    decisions = (ROOT / "docs" / "safety" / "decisions.md").read_text(encoding="utf-8")
    assert "D-20 open point 11: the English text of D-20 is confirmed." in decisions
    for path in (CONCEPT, FIX_CONCEPT):
        text = path.read_text(encoding="utf-8")
        assert "its confirmation is open" not in text, path
        block = text[text.index("# Text of record: decisions.md (D-20;"):text.index("\nthreshold_setup:")]
        assert ('the team lead confirmed it on 2026-11-09:\n# decisions.md, "Team lead confirmation of 2026-11-09")'
                in block), path
        assert "and two change-log entries (the transcription and the\n#     approvals step);" in text, path
    assert "its confirmation is open" in PEN_CONCEPT.read_text(encoding="utf-8")


DESIGN = ROOT / "docs" / "safety" / "design_ev_bms_safety.md"


def _design_section(start_marker: str, end_marker: str) -> list[str]:
    """The lines of one design section of revision 3, checked against its pinned sha256 (DESIGN_SECTION_SHA256)."""
    text = DESIGN.read_text(encoding="utf-8")
    start = text.index(start_marker)
    section = text[start:text.index(end_marker, start)]
    now = hashlib.sha256(section.encode("utf-8")).hexdigest()
    pinned = DESIGN_SECTION_SHA256[start_marker]
    assert now == pinned, MOVED_ON.format(name=f"{DESIGN.name} section {start_marker!r}", pinned=pinned, now=now,
                                          path="docs/safety/design_ev_bms_safety.md")
    return section.splitlines()


def test_the_decision_record_read_here_is_still_revision_3():
    """Pinned sources (review of 2026-11-10): the transcription tests read docs/safety in the working tree, so a later
    revision of the record (or the planned pointer of Q8 written as data) would silently change what they compare
    against. A comment-only edit keeps the parsed content and passes."""
    assert _rev3_sha256(yaml.safe_load_all(REV3.read_text(encoding="utf-8"))) == REV3_PARSED_SHA256
    assert len(_parsed_rev3()) == 2
    assert _design_section("### 6.5 Deviations every REG report row must list", "### 6.6")
    assert _design_section("**7.7a Unit-level profile", "**7.7b")
    changed = copy.deepcopy(_rev3())
    changed[1]["reqset"]["version"] = "0.4.0"
    assert _rev3_sha256(changed) != REV3_PARSED_SHA256


def test_regulation_deviations_are_the_text_of_design_6_5():
    items, cur = [], None
    for line in _design_section("### 6.5 Deviations every REG report row must list", "### 6.6")[1:]:
        m = re.match(r"^(\d+)\. (.*)$", line)
        if m:
            cur = [m.group(2)]
            items.append(cur)
        elif cur is not None and line.startswith("   ") and line.strip():
            cur.append(line.strip())
    expected = [" ".join(" ".join(parts).split()) for parts in items]
    assert len(expected) == 10
    assert [d["text"] for d in _concept()["regulation_deviations"]] == expected


def test_unit_profile_is_the_table_of_design_7_7a():
    rows = [ln for ln in _design_section("**7.7a Unit-level profile", "**7.7b") if ln.startswith("| U")]
    expected = []
    for ln in rows:
        first, evidence, today = [c.strip() for c in ln.strip().strip("|").split("|")]
        uid, item = first.split(" ", 1)
        expected.append({"id": uid, "item": item, "evidence": evidence, "phase1_status": today.split()[0]})
    got = [{k: u[k] for k in ("id", "item", "evidence", "phase1_status")} for u in _concept()["unit_profile"]]
    assert got == expected and len(got) == 7


# ----------------------------------------------------------------------------------------- links (independent of SR-01)
def test_every_link_resolves_and_every_requirement_row_is_linked():
    doc = _concept()
    ids = {it["id"] for key in ID_LISTS for it in doc[key]} | {it["id"] for it in doc["hara"]["hazardous_events"]}
    ids |= {it["id"] for it in doc["hara"]["malfunctioning_behaviours"]} | {it["id"] for it in doc["hara"]["operational_situations"]}
    ids |= {it["id"] for it in doc["operating_modes"]}
    reg_ids = {r["id"] for r in doc["regulation_map"]}
    sets = {"REQSET-M50T-3S4P-V0": {r["id"] for r in _yaml(V0)["requirements"]},
            "REQSET-M50T-3S4P-SAFETY-V0": set(SAFETY_IDS)}
    planned = {r["planned_row"]["id"] for r in doc["software_safety_requirements"] if "planned_row" in r}
    assert not planned & (sets["REQSET-M50T-3S4P-V0"] | sets["REQSET-M50T-3S4P-SAFETY-V0"])     # SR-07
    linked = {k: set() for k in sets}
    for key in ("functional_safety_requirements", "technical_safety_requirements", "software_safety_requirements"):
        for r in doc[key]:
            for ref in r.get("parents", []) + r.get("related_goals", []):
                assert ref in ids, (r["id"], ref)
            for ref in r.get("regulation_refs", []):
                assert ref in reg_ids, (r["id"], ref)
            for link_key in ("realized_by", "modelled_by", "non_credited_evidence", "supersedes"):
                for link in r.get(link_key, []):
                    assert link["req"] in sets[link["reqset"]], (r["id"], link)
                    linked[link["reqset"]].add(link["req"])
                    if "deviation" in link:
                        assert link["deviation"] in {x["id"] for x in doc["known_deviations"]}
    assert linked["REQSET-M50T-3S4P-V0"] == sets["REQSET-M50T-3S4P-V0"]                    # all 16 V0 rows
    assert linked["REQSET-M50T-3S4P-SAFETY-V0"] == sets["REQSET-M50T-3S4P-SAFETY-V0"]      # all 17 safety rows
    for g in doc["safety_goals"]:
        assert all(h in ids for h in g["hazardous_events"]), g["id"]
        assert all(ref in reg_ids for ref in g.get("regulation_refs", [])), g["id"]
    for dev in doc["known_deviations"]:
        for field in ("goal", "requirement"):
            vals = dev[field] if isinstance(dev[field], list) else [dev[field]]
            assert all(v in ids for v in vals), (dev["id"], field, vals)
    for row in doc["regulation_map"]:
        assert all(x in ids for x in row["links"]), row["id"]
    for svc in doc["safety_validation_criteria"]:
        assert svc["goal"] in ids
    for he in doc["hara"]["hazardous_events"]:
        assert he["mb"] in ids and he["os"] in ids


# ----------------------------------------------------------------------------------------- D-03 / D-20 numbers
def test_d03_detection_thresholds_and_hazard_limits():
    doc, rows = _concept(), _by_id(_safety()["requirements"])
    goals = _by_id(doc["safety_goals"])
    for gid, rid, value, unit, hazard in (("SG-OVCH", "REQ-COVS-TRIP-01", 4.23, "V", 4.25),
                                          ("SG-OVDCH", "REQ-CUVS-TRIP-01", 2.44, "V", 2.00),
                                          ("SG-OTEMP", "REQ-OTS-TRIP-01", 57.0, "degC", 60.0)):
        g = goals[gid]
        assert (g["detection_threshold"]["value"], g["detection_threshold"]["unit"]) == (value, unit)
        assert rows[rid]["condition"]["threshold"]["value"] == value
        assert g["hazard_limit"]["value"] == hazard
    assert goals["SG-LTCH"]["detection_threshold"]["value"] == 2.0 and goals["SG-LTCH"]["hazard_limit"]["value"] == 0.0
    assert goals["SG-OVDCH"]["latch_threshold"]["value"] == 2.01                           # v3 latch stays 2.01 V
    assert goals["SG-OVCH"]["second_level"]["value"] == 4.24
    # CUVS 2.44 V (D-03, Q1): recovery 2.70 V / 20 ticks, qualification 3 ticks; no 2.10 V detection value is left
    cuvs = rows["REQ-CUVS-TRIP-01"]
    assert cuvs["recovery"]["condition"]["threshold"]["value"] == 2.70 and cuvs["recovery"]["ticks"] == 20
    for name, d in (("concept", doc), ("safety set", _safety())):
        assert not [p for p, v in _walk(d) if isinstance(v, float) and v == 2.10], name
    # hazard limits 4.25 V / 2.00 V on the true signal (REQ-COV-SAFE-01 / REQ-CUV-SAFE-01) and in threshold_setup
    assert rows["REQ-COV-SAFE-01"]["bound"]["value"] == 4.25 and rows["REQ-CUV-SAFE-01"]["bound"]["value"] == 2.00
    limits = {x["signal"]: x for x in doc["threshold_setup"]["hazard_limits"]["limits"]}
    assert (limits["max_group_voltage_v"]["value"], limits["min_group_voltage_v"]["value"],
            limits["max_cell_temperature"]["value"], limits["min_cell_temperature"]["value"]) == (4.25, 2.00, 60.0, 0.0)
    # FTTI and budgets (D-04): 100 + 4 x 100 + 50 + margin = FTTI or the 1.0 s design rule of the SG-OVDCH cut
    ts_ms = doc["safety_concept"]["timing"]["ts_ms"]
    for g in doc["safety_goals"]:
        tb = g.get("timing_budget")
        if tb:
            deadline = g["ftti"]["value_ms"] if g["ftti"]["value_ms"] is not None else tb["design_rule_ms"]
            assert tb["sensing_ms"] + tb["sw_budget_ticks"] * ts_ms + tb["switch_ms"] + tb["margin_ms"] == deadline, g["id"]
            assert tb["margin_ms"] >= doc["safety_concept"]["timing"]["margin_min_ms"]
    assert goals["SG-OVCH"]["ftti"]["value_ms"] == 800 and goals["SG-OVDCH"]["timing_budget"]["design_rule_ms"] == 1000


def test_current_region_rule_reproduces_the_recorded_values():
    """D-03: 1.2 x Np x the cell's continuous current per region (hazard proxy 1.25 x), half-up to 0.01 A."""
    doc, rows = _concept(), _by_id(_safety()["requirements"])
    regions = _by_id(doc["safety_goals"])["SG-OCUR"]["detection_thresholds"]
    got = {}
    for r in regions:
        sign = Decimal(-1) if r["direction"] == "discharge" else Decimal(1)
        value = sign * _q(Decimal(str(r["factor"])) * 4 * Decimal(str(r["cell_continuous_a"])))
        hazard = sign * _q(Decimal(str(r["hazard_factor"])) * 4 * Decimal(str(r["cell_continuous_a"])))
        assert value == Decimal(str(r["value"])) and hazard == Decimal(str(r["hazard_limit_a"])), r
        got[(r["direction"], r["min"], r["max"], r["max_exclusive"])] = (str(value), str(hazard))
    assert got == {("charge", -100, 25, True): ("6.98", "7.28"), ("charge", 25, 200, False): ("16.30", "16.98"),
                   ("discharge", -100, 10, True): ("-11.64", "-12.13"), ("discharge", 10, 25, True): ("-69.84", "-72.75"),
                   ("discharge", 25, 200, False): ("-34.92", "-36.38")}
    # the regions are the applicability of the tier-2 current rows of the safety set
    by_value = {r["value"]: r for r in regions}
    for rid in ("REQ-OCCS-TRIP-01", "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-01", "REQ-OCDS-TRIP-02", "REQ-OCDS-TRIP-03"):
        row = rows[rid]
        reg = by_value[row["condition"]["threshold"]["value"]]
        app = row["applicability"]["temperature_c"]
        assert (app["min"], app["max"], app.get("max_exclusive", False)) == (reg["min"], reg["max"], reg["max_exclusive"])
        assert row["applicability"]["np"] == {"min": 4, "max": 4}
    # the regions cover [-100, 200] C without gap or overlap per direction (SR-09 shape)
    for direction in ("charge", "discharge"):
        rs = sorted((r for r in regions if r["direction"] == direction), key=lambda r: r["min"])
        assert rs[0]["min"] == -100 and rs[-1]["max"] == 200 and not rs[-1]["max_exclusive"]
        assert all(a["max"] == b["min"] and a["max_exclusive"] for a, b in zip(rs, rs[1:]))
    # sensor error max(1 % of reading, 0.1 A) leaves the SR-05 margin per region
    m = _by_id(doc["safety_goals"])["SG-OCUR"]["margin"]
    for r in regions:
        err = max(Decimal(str(m["sensor_error"]["relative"])) * abs(Decimal(str(r["value"]))),
                  Decimal(str(m["sensor_error"]["absolute_min"])))
        assert abs(Decimal(str(r["hazard_limit_a"])) - Decimal(str(r["value"]))) >= err + Decimal(str(m["rise_allowance"]))


def test_sr05_margins_hold_exactly_in_decimal():
    goals = _by_id(_concept()["safety_goals"])
    for gid in ("SG-OVCH", "SG-OVDCH", "SG-OTEMP", "SG-LTCH"):
        g = goals[gid]
        gap = abs(Decimal(str(g["hazard_limit"]["value"])) - Decimal(str(g["detection_threshold"]["value"])))
        need = Decimal(str(g["margin"]["sensor_error"])) + Decimal(str(g["margin"]["rise_allowance"]))
        assert gap >= need, gid
    assert (Decimal("4.25") - Decimal("4.23")) == Decimal("0.010") + Decimal("0.010")        # exactly on the bound


def test_setting_envelope_is_the_machine_form_of_threshold_setup():
    doc, rows = _concept(), _by_id(_safety()["requirements"])
    env = doc["setting_envelope"]
    assert (env["decision"], env["on_bound"]) == ("D-20", "inside")
    regions = _by_id(doc["safety_goals"])["SG-OCUR"]["detection_thresholds"]
    by_channels = {tuple(r["channels"]): r for r in env["rows"]}
    assert list(by_channels) == [("COV", "COVS"), ("CUV", "CUVS"), ("OT", "OTS"), ("UT",), ("UTC",), ("OCC", "OCCS"),
                                 ("OCD", "OCDS")]
    assert {k: (r["operator"], r.get("value"), r["unit"], r["interface"]) for k, r in by_channels.items()} == {
        ("COV", "COVS"): ("<=", 4.23, "V", "v2"), ("CUV", "CUVS"): (">=", 2.44, "V", "v2"),
        ("OT", "OTS"): ("<=", 57.0, "degC", "v2"), ("UT",): (">=", -20.0, "degC", "v2"),
        ("UTC",): (">=", 2.0, "degC", "v3"), ("OCC", "OCCS"): ("<=", None, "A", "v2"),
        ("OCD", "OCDS"): ("abs<=", None, "A", "v2")}
    # the same bounds as threshold_setup.envelope (the decided D-20 block)
    ts = {tuple(b["channels"]): b for b in doc["threshold_setup"]["envelope"]["bounds"]}
    assert set(ts) == set(by_channels)
    for key, row in by_channels.items():
        b = ts[key]
        assert b["unit"] == row["unit"]
        assert b["inside_when"] == {"abs<=": "<="}.get(row["operator"], row["operator"])
        if "value" in row:
            assert b["bound"] == row["value"]
        else:
            for reg in b["bounds_3s4p"]:
                t = reg["min"] if reg["min"] > -100 else -30.0
                assert _setting_bound(row, regions, np_cells=4, temperature_c=t) == Decimal(str(reg["bound"])), (key, reg)
    # at Np 4 the bounds are the thresholds of the safety set (the recommended tier-2 values lie on their bound)
    for t, occ, ocd in ((25.0, "REQ-OCCS-TRIP-01", "REQ-OCDS-TRIP-01"), (10.0, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-02"),
                        (-5.0, "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-03")):
        assert _setting_bound(by_channels[("OCC", "OCCS")], regions, np_cells=4, temperature_c=t) == \
            Decimal(str(rows[occ]["condition"]["threshold"]["value"]))
        assert -_setting_bound(by_channels[("OCD", "OCDS")], regions, np_cells=4, temperature_c=t) == \
            Decimal(str(rows[ocd]["condition"]["threshold"]["value"]))
    for key, rid in ((("COV", "COVS"), "REQ-COVS-TRIP-01"), (("CUV", "CUVS"), "REQ-CUVS-TRIP-01"),
                     (("OT", "OTS"), "REQ-OTS-TRIP-01"), (("UT",), "REQ-UT-TRIP-01")):
        assert by_channels[key]["value"] == rows[rid]["condition"]["threshold"]["value"]
    # other Np by the same rule (D-20 open point 10, half-up to 0.01 A): Np 3 at 25 C -> 12.22 A / 26.19 A
    assert _setting_bound(by_channels[("OCC", "OCCS")], regions, np_cells=3, temperature_c=25.0) == Decimal("12.22")
    assert _setting_bound(by_channels[("OCD", "OCDS")], regions, np_cells=3, temperature_c=25.0) == Decimal("26.19")
    assert doc["threshold_setup"]["abnormal_setting"]["ui_term"] == {"en": "abnormal setting", "ko": "비정상 설정"}
    assert doc["threshold_setup"]["abnormal_setting"]["check_row"]["reason"] == \
        "setting outside the cell-specification safety envelope"


def test_status_words_equal_the_vocabulary_module():
    from bms_core import safety_vocab

    sw = _concept()["safety_concept"]["status_words"]
    assert tuple(sw["en"]) == safety_vocab.STATUS_EN
    assert [safety_vocab.STATUS_KO[w] for w in sw["en"]] == sw["ko"]
    lists = safety_vocab.DEFAULT_LISTS
    assert list(lists["anywhere_en"]) == sw["forbidden_anywhere_en"]
    assert list(lists["near_reference_en"]) == sw["forbidden_near_reference_en"]
    assert list(lists["anywhere_ko"]) == sw["forbidden_anywhere_ko"]


def test_regulation_rows_carry_the_surrogate_note_and_an_edition():
    doc = _concept()
    for row in doc["regulation_map"]:
        assert row["surrogate_note"] == SURROGATE, row["id"]                     # D-06
        assert row["edition"] and isinstance(row["scenarios"], list), row["id"]
    r614 = _by_id(doc["regulation_map"])["R100-6.14"]
    assert r614["reachable"] == "missing" and "D-08" in r614["note"]              # D-08: OT bit is not the signal


EN_ANYWHERE = ["compliant", "compliance", "complies", "comply", "conforms", "conformity", "certified", "certification",
               "homologated", "homologation", "type-approved", "type approval"]
EN_NEAR = ["meets", "fulfils", "fulfills", "satisfies", "passes"]
KO_ANYWHERE = ["적합", "인증", "준수", "충족", "합격", "만족", "부합"]


def _forbidden(text: str) -> list[str]:
    hits = [w for w in EN_ANYWHERE + EN_NEAR if re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text, re.I)]
    hits += [w for w in KO_ANYWHERE if w in text]
    if re.search(r"\bASIL\b(?:\W+\w+){0,4}?\W+achieved\b", text, re.I):
        hits.append("ASIL ... achieved")
    return hits


def test_forbidden_words_appear_only_in_the_exempt_places():
    """D-17: only the concept's disclaimer and the status_words block (the lists themselves and their exemption
    text) contain words of the forbidden lists; regulation quotes would be exempt too but contain none. The approvals
    tool, its data file and the fixture READMEs contain none at all."""
    for path in (CONCEPT, SAFETY, FIX_CONCEPT, FIX_SAFETY, PEN_CONCEPT, PEN_SAFETY):
        raw = path.read_text(encoding="utf-8")
        comments = [ln[ln.index("#"):] for ln in raw.splitlines() if "#" in ln]
        assert not [c for c in comments if _forbidden(c)], path.name
        for p, v in _walk(yaml.safe_load(raw)):
            if isinstance(v, str) and _forbidden(v):
                assert p[:2] in (("safety_concept", "disclaimer"), ("safety_concept", "status_words")) or \
                    (p[0] == "regulation_map" and p[-1] == "quote"), (path.name, p, _forbidden(v))
    for path in (TOOL, TOOL_DATA, PENDING / "README.md", FIXTURE / "README.md"):
        assert not _forbidden(path.read_text(encoding="utf-8")), path.relative_to(ROOT).as_posix()


# ----------------------------------------------------------------------------------------- loader, fixtures, staleness
def test_approvals_fixture_equals_the_machine_files_but_for_its_note():
    """The approvals-applied fixture (the no-entry form with the entries applied by tools/safety/apply_approvals.py,
    marked as a test fixture) carries the same data as the machine files; only its header note differs, and so does the
    sha256 of its set file, which its concept binds. The note names the committed tool (review finding F16), not a
    copy in the git-ignored run folder."""
    fconcept, fsafety = _yaml(FIX_CONCEPT), _yaml(FIX_SAFETY)
    assert fsafety == _safety()
    i = _binding_index(fconcept)
    assert fconcept["safety_concept"]["reqsets"][i]["sha256"] == _sha(FIX_SAFETY) != _sha(SAFETY)
    fconcept["safety_concept"]["reqsets"][i]["sha256"] = _sha(SAFETY)
    assert fconcept == _concept()
    for path in (FIX_CONCEPT, FIX_SAFETY):
        text = path.read_text(encoding="utf-8")
        assert "\n" + FIXTURE_NOTE in text, path
        assert len(re.findall(r"^# TEST FIXTURE", text, re.M)) == 1 and "_safety_impl" not in text, path
    for path in (CONCEPT, SAFETY):
        assert "TEST FIXTURE" not in path.read_text(encoding="utf-8"), path


def test_machine_files_load_with_hash_bound_approvals():
    """The loader approves every row of the machine set through its hash-bound entry, and every concept entry resolves
    to approved by the same rule (resolve_approval with the concept version, as SR-08 uses it)."""
    from bms_core.dut_config import canonical_config_sha256, derive_dut_config
    from bms_core.requirements import content_sha256 as loader_hash
    from bms_core.requirements import load_requirement_set, resolve_approval

    rs = load_requirement_set(SAFETY)
    bad = [(r.id, r.problems, r.notes) for r in rs.requirements
           if not r.usable or r.problems or r.notes or r.effective_status != "approved"]
    assert not bad, bad
    assert {(r.approval["binding"], r.approval["by"], r.approval["role"]) for r in rs.requirements} == \
        {("content_sha256", "team lead", SET_ROLE)}
    for r in rs.requirements:
        assert loader_hash(rs.raw_items[r.id]) == content_sha256(_by_id(_safety()["requirements"])[r.id])
    binding = {b["reqset"]: b for b in _concept()["safety_concept"]["config_binding"]}
    assert canonical_config_sha256(derive_dut_config(rs, temperature_c=25.0, np_cells=4)) == \
        binding["REQSET-M50T-3S4P-SAFETY-V0"]["derived_dut_config_sha256"]
    concept = _concept()
    entries, version = concept["safety_concept"]["approvals"], concept["safety_concept"]["version"]
    states = set()
    for e in entries:
        item = _get(concept, concept_item_path(concept, e["scope"]))
        assert loader_hash(item) == e["content_sha256"], e["scope"]
        res = resolve_approval(e["scope"], item, entries, version, version_key="concept_version")
        states.add((res["state"], res["approval"]["binding"], res["approval"]["date"]))
    assert states == {("approved", "content_sha256", APPROVAL_DATE)}


def test_an_edited_row_or_item_makes_its_approval_stale_but_keeps_it_usable(tmp_path):
    """AMENDMENTS C10 (design 8.5) on the machine files: a row edited after its approval stays usable with effective
    status assumed and the information note naming the entry; the other rows stay approved and the DUT configuration
    still derives. A concept item edited after its approval resolves to stale by the same rule."""
    from bms_core.dut_config import canonical_config_sha256, derive_dut_config
    from bms_core.requirements import load_requirement_set, resolve_approval

    text = SAFETY.read_text(encoding="utf-8")
    title = "    title: Cell over-voltage trip at the safety detection threshold (tier 2)\n"
    assert text.count(title) == 1
    edited = tmp_path / SAFETY.name
    edited.write_text(text.replace(title, title[:-1] + ", edited after the approval\n"), encoding="utf-8",
                      newline="\n")
    rs = load_requirement_set(edited)
    row = rs.by_id("REQ-COVS-TRIP-01")
    assert row.usable and not row.problems and row.effective_status == "assumed" and row.approval is None
    assert row.notes == ["approval stale: content changed since 2026-11-09 (team lead, requirements owner (team role))"]
    assert row.approval_stale["reason"] == "content" and row.approval_stale["binding"] == "content_sha256"
    assert all(r.usable and r.effective_status == "approved" and not r.notes
               for r in rs.requirements if r.id != "REQ-COVS-TRIP-01")
    binding = {b["reqset"]: b for b in _concept()["safety_concept"]["config_binding"]}
    assert canonical_config_sha256(derive_dut_config(rs, temperature_c=25.0, np_cells=4)) == \
        binding["REQSET-M50T-3S4P-SAFETY-V0"]["derived_dut_config_sha256"]
    # a new set version makes every approval stale (version-bound) and every row stays usable as assumed
    bumped = tmp_path / "bumped" / SAFETY.name
    bumped.parent.mkdir()
    assert text.count("\n  version: 0.3.0\n") == 1
    bumped.write_text(text.replace("\n  version: 0.3.0\n", "\n  version: 0.3.1\n"), encoding="utf-8", newline="\n")
    rows = load_requirement_set(bumped).requirements
    assert all(r.usable and r.effective_status == "assumed" and r.approval_stale["reason"] == "version" for r in rows)

    concept = _concept()
    entries = concept["safety_concept"]["approvals"]
    version = concept["safety_concept"]["version"]
    goal = _get(concept, concept_item_path(concept, "SG-OVCH"))
    assert resolve_approval("SG-OVCH", goal, entries, version, version_key="concept_version")["state"] == "approved"
    goal["title"] += " (edited after the approval)"
    res = resolve_approval("SG-OVCH", goal, entries, version, version_key="concept_version")
    assert res["state"] == "stale" and res["approval"] is None
    assert res["note"] == "approval stale: content changed since 2026-11-09 (team lead, safety-concept owner (team role))"


# ----------------------------------------------------------------------------------------- the documented regeneration
# Review finding F16: the fixture READMEs and the TEST FIXTURE notes named a copy of the approvals tool in the
# implementation run's work folder, which .gitignore hides, so the documented regeneration could not be repeated from a
# clone. The tool and its data file now live in tools/safety/; these tests run the documented commands as written.
READMES = {"machine": PENDING / "README.md", "fixture": FIXTURE / "README.md"}
DOCUMENTED_OUT = {"machine": "<folder>", "fixture": "tests/fixtures/safety/approvals_applied"}


@lru_cache(maxsize=None)
def _tool():
    """tools/safety/apply_approvals.py as a module, for its constants (importing it runs no command)."""
    spec = importlib.util.spec_from_file_location("bms_sils_apply_approvals", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _documented_command(readme: Path) -> list[str]:
    """The one command a fixture README documents (its indented line that runs the approvals tool), split as a POSIX
    shell splits it."""
    lines = [ln.strip() for ln in readme.read_text(encoding="utf-8").splitlines()
             if ln.startswith("    ") and "apply_approvals.py" in ln]
    assert len(lines) == 1, (readme, lines)
    return shlex.split(lines[0])


def _options(args: list[str]) -> dict:
    """The options of a command line after its subcommand: {'--name': value} and {'--flag': True}."""
    opts, i = {}, 0
    while i < len(args):
        assert args[i].startswith("--"), args
        if i + 1 < len(args) and not args[i + 1].startswith("--"):
            opts[args[i]], i = args[i + 1], i + 2
        else:
            opts[args[i]], i = True, i + 1
    return opts


def _regeneration_files() -> list[Path]:
    """Every file of the documented regeneration: the tool and its data file, the files the commands name (the script
    and the no-entry form in --source), revision 3 (scopes, roles and decisions of the entries), the fixture the
    second command writes and both READMEs."""
    files = [TOOL, TOOL_DATA, REV3, FIX_CONCEPT, FIX_SAFETY, *READMES.values()]
    for readme in READMES.values():
        argv = _documented_command(readme)
        source = ROOT / _options(argv[4:])["--source"]
        files += [ROOT / argv[2], source / CONCEPT.name, source / SAFETY.name]
    return list(dict.fromkeys(files))


def _run_tool(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    """The approvals tool in its own Python process (the project Python, -P as documented)."""
    res = subprocess.run([sys.executable, "-P", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=600)
    assert res.returncode == 0, (args, str(cwd), res.returncode, res.stdout[-2000:], res.stderr[-2000:])
    return res


def test_the_documented_regeneration_runs_the_committed_tool_on_files_of_the_repository():
    """Both fixture READMEs document one command: tools/safety/apply_approvals.py applies the entries of 2026-11-09 to
    the no-entry form, into a folder of the reader's choice (machine form) or into the fixture folder (--fixture).
    The tool resolves its paths from the repository root and reads its data file next to itself; every file of the
    regeneration exists."""
    for name, readme in READMES.items():
        argv = _documented_command(readme)
        assert argv[:4] == ["python", "-P", TOOL_REL, "apply"], (readme.name, argv)
        expected = {"--source": "tests/fixtures/safety/approvals_pending", "--date": APPROVAL_DATE,
                    "--out": DOCUMENTED_OUT[name]}
        if name == "fixture":
            expected["--fixture"] = True
        assert _options(argv[4:]) == expected, (readme, argv)
        text = readme.read_text(encoding="utf-8")
        assert "_safety_impl" not in text and "runs/" not in text, readme
    tool = _tool()
    assert tool.TOOL == TOOL_REL and (ROOT / TOOL_REL).resolve() == TOOL.resolve()
    assert Path(tool.ROOT).resolve() == ROOT.resolve() and Path(tool.PENDING).resolve() == TOOL_DATA.resolve()
    assert Path(tool.REV3).resolve() == REV3.resolve()
    missing = [p.relative_to(ROOT).as_posix() for p in _regeneration_files() if not p.is_file()]
    assert not missing, f"the documented regeneration needs files that are not in the repository: {missing}"


def _git() -> str:
    git = shutil.which("git")
    if not git:
        pytest.skip("git is not on PATH; the ignore check needs it")
    probe = subprocess.run([git, "-C", str(ROOT), "rev-parse", "--is-inside-work-tree"], capture_output=True,
                           text=True, timeout=120)
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        pytest.skip("the repository folder is not a git work tree; the ignore check needs one")
    return git


def _ignored(git: str, rel: str) -> bool:
    """True when the ignore rules of the repository (.gitignore and the like; not the index) hide the path."""
    res = subprocess.run([git, "-C", str(ROOT), "check-ignore", "--no-index", "-q", rel], capture_output=True,
                         text=True, timeout=120)
    assert res.returncode in (0, 1), (rel, res.returncode, res.stderr)
    return res.returncode == 0


def test_no_file_of_the_documented_regeneration_is_ignored_by_git():
    """A file that the ignore rules hide does not reach a clone. The tool's former home is hidden (so the check sees
    the rules); no file of the documented regeneration is."""
    git = _git()
    assert _ignored(git, "runs/_safety_impl/WP2/apply_approvals.py")
    ignored = [rel for rel in (p.relative_to(ROOT).as_posix() for p in _regeneration_files()) if _ignored(git, rel)]
    assert not ignored, f"git ignores files the documented regeneration needs: {ignored}"


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory) -> dict:
    """Both documented commands run as the READMEs give them (from the repository root), each with its --out folder
    replaced by a temporary folder, so neither the machine files nor the fixture are written."""
    base = tmp_path_factory.mktemp("regenerated")
    out = {}
    for name, readme in READMES.items():
        argv = _documented_command(readme)
        argv[argv.index("--out") + 1] = str(base / name)
        _run_tool(argv[2:], ROOT)
        out[name] = base / name
    return out


def test_the_documented_regeneration_writes_the_machine_files_byte_for_byte(regenerated):
    """tests/fixtures/safety/approvals_pending/README.md: the entries of 2026-11-09 applied to the no-entry form give
    the machine files byte for byte, so their approval entries are exactly what the tool writes."""
    out = regenerated["machine"]
    assert sorted(p.name for p in out.iterdir()) == sorted([CONCEPT.name, SAFETY.name])   # no temporary file left
    concept, safety = _yaml(out / CONCEPT.name), _yaml(out / SAFETY.name)
    assert concept["safety_concept"]["approvals"] == _concept()["safety_concept"]["approvals"]
    assert safety["reqset"]["approvals"] == _safety()["reqset"]["approvals"]
    for path in (SAFETY, CONCEPT):
        assert (out / path.name).read_bytes() == path.read_bytes(), (
            f"{path.relative_to(ROOT).as_posix()} is no longer what the documented regeneration writes from the "
            "no-entry form: write tests/fixtures/safety/approvals_pending/ and tools/safety/approvals_pending.yaml "
            "again from the machine files, or correct the README")


def _as_fixture_note(raw: bytes) -> bytes:
    """A file that the tool wrote with --fixture into another folder, with its TEST FIXTURE note naming the fixture
    folder instead (the note names the --out folder)."""
    note = re.compile(rb"^# TEST FIXTURE \((.+)\): produced by " + re.escape(TOOL_REL.encode()) + rb"\n", re.M)
    assert len(note.findall(raw)) == 1
    return note.sub(lambda m: FIXTURE_NOTE.encode(), raw, count=1)


def test_the_documented_regeneration_writes_the_approvals_fixture_apart_from_its_note(regenerated):
    """tests/fixtures/safety/approvals_applied/README.md, run into another folder: the same data and the same
    content_sha256 of every entry; the bytes differ only in the folder that the TEST FIXTURE note names and, through
    the sha256 of the set file, in the concept's binding of that set."""
    out = regenerated["fixture"]
    got_concept, got_safety = _yaml(out / CONCEPT.name), _yaml(out / SAFETY.name)
    fix_concept, fix_safety = _yaml(FIX_CONCEPT), _yaml(FIX_SAFETY)
    assert got_safety == fix_safety
    i = _binding_index(got_concept)
    assert got_concept["safety_concept"]["reqsets"][i]["sha256"] == _sha(out / SAFETY.name)   # binds its own set file
    got_concept["safety_concept"]["reqsets"][i]["sha256"] = _sha(FIX_SAFETY)
    assert got_concept == fix_concept
    for got, fix, meta, n in ((got_concept, fix_concept, "safety_concept", 172),
                              (got_safety, fix_safety, "reqset", 17)):
        pairs = [(e["scope"], e["content_sha256"]) for e in got[meta]["approvals"]]
        assert len(pairs) == n and pairs == [(e["scope"], e["content_sha256"]) for e in fix[meta]["approvals"]]
    rows = _by_id(got_safety["requirements"])
    assert all(content_sha256(rows[e["scope"]]) == e["content_sha256"] for e in got_safety["reqset"]["approvals"])
    assert all(content_sha256(_get(got_concept, concept_item_path(got_concept, e["scope"]))) == e["content_sha256"]
               for e in got_concept["safety_concept"]["approvals"])
    assert _as_fixture_note((out / SAFETY.name).read_bytes()) == FIX_SAFETY.read_bytes()
    raw = _as_fixture_note((out / CONCEPT.name).read_bytes())
    binding = f'sha256: "{_sha(out / SAFETY.name)}", role: tier2_safety_calibration_profile'.encode()
    assert raw.count(binding) == 1
    assert raw.replace(binding, f'sha256: "{_sha(FIX_SAFETY)}", role: tier2_safety_calibration_profile'.encode()) \
        == FIX_CONCEPT.read_bytes()


def test_the_tool_s_prepared_entries_are_the_confirmed_entries_and_match_both_forms():
    """tools/safety/approvals_pending.yaml holds the entries as prepared for the team lead's review (no date): with the
    date of the confirmation they are the entries of the machine files. The tool's own check, run from tools/safety,
    finds them current for the machine files and for the no-entry form (the hashes leave out the top-level statuses)."""
    pend = _yaml(TOOL_DATA)
    assert pend["counts"] == {"concept": 172, "reqset": 17}
    for key, entries in (("concept_approvals", _concept()["safety_concept"]["approvals"]),
                         ("reqset_approvals", _safety()["reqset"]["approvals"])):
        assert all(e["date"] is None for e in pend[key]), key
        assert [dict(e, date=APPROVAL_DATE) for e in pend[key]] == entries, key
    # written from the no-entry form (2026-11-09) or, after a new `pending`, from the machine files
    assert pend["sources"]["concept"]["sha256"] in (_sha(PEN_CONCEPT), _sha(CONCEPT))
    assert pend["sources"]["reqset"]["sha256"] in (_sha(PEN_SAFETY), _sha(SAFETY))
    res = _run_tool([TOOL.name, "check"], TOOL.parent)
    assert res.stdout.strip() == "approvals_pending.yaml matches the machine files", res.stdout
    res = _run_tool([TOOL.name, "check", "--source", "tests/fixtures/safety/approvals_pending"], TOOL.parent)
    head, _, where = res.stdout.strip().partition("approvals_pending.yaml matches the files in ")
    assert head == "" and Path(where).resolve() == PENDING.resolve(), res.stdout


# Review of 2026-11-10: `apply` wrote the set file into --out before it made and checked the concept, so a concept text
# edit that failed left a new set file next to the old concept, whose binding no longer named it (with the documented
# fixture command: in the committed fixture folder). It now makes and checks both files first and writes them together.
# A comment line of the no-entry concept that `apply` edits, and a change of it that keeps the data (and so the entries)
# current: the set part succeeds, the concept part stops with "text edit: ...".
CONCEPT_EDITS = {
    "differences list": ("approvals in the header, empty for now;", "approvals in the header, empty until the review;"),
    "change-log count": ("D-14) and one change-log entry;", "D-14) and a change-log entry;"),
    "D-20 comment": ("and its confirmation is open). The platform never",
                     "and its confirmation is pending). The platform never"),
}


@pytest.mark.parametrize("edit", sorted(CONCEPT_EDITS))
def test_a_failed_apply_leaves_the_out_folder_as_it_was(edit, tmp_path):
    """tests/fixtures/safety/approvals_applied/README.md: a run of the documented fixture command that fails leaves the
    --out folder byte for byte as it was (no new set file next to an old concept, no temporary file), and a folder that
    did not exist is not made."""
    old, new = CONCEPT_EDITS[edit]
    source = tmp_path / "source"
    source.mkdir()
    # one more comment line in the set (its data stay the same), so that a set file written before the concept failed
    # would differ from the one in the folder, not repeat its bytes
    set_text = PEN_SAFETY.read_text(encoding="utf-8")
    assert set_text.count("\nreqset:\n") == 1
    (source / SAFETY.name).write_bytes(set_text.replace("\nreqset:\n", "\n# one more comment line\nreqset:\n")
                                       .encode("utf-8"))
    assert _yaml(source / SAFETY.name) == _yaml(PEN_SAFETY)
    text = PEN_CONCEPT.read_text(encoding="utf-8")
    assert text.count(old) == 1, edit
    (source / CONCEPT.name).write_bytes(text.replace(old, new, 1).encode("utf-8"))
    assert _yaml(source / CONCEPT.name) == _yaml(PEN_CONCEPT), edit       # a comment: the data stay the same
    out = tmp_path / "out"                                                # like the committed fixture folder
    out.mkdir()
    for path in (FIX_CONCEPT, FIX_SAFETY):
        shutil.copy2(path, out / path.name)
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    missing = tmp_path / "missing"
    for target in (out, missing):
        res = subprocess.run([sys.executable, "-P", str(TOOL), "apply", "--source", str(source), "--date",
                              APPROVAL_DATE, "--out", str(target), "--fixture"], cwd=ROOT, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=600)
        assert res.returncode == 1 and "text edit: " in res.stderr, (edit, res.returncode, res.stderr[-800:])
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before, edit
    assert not missing.exists(), edit


def test_the_tool_writes_its_two_files_only_once_both_are_written(tmp_path):
    """write_together (the last step of `apply`): the files go through temporary files that are renamed over their
    targets only once all of them are written, so a write that fails leaves every target as it was, and no temporary
    file stays behind either way."""
    tool = _tool()
    a = tmp_path / "a.yaml"
    a.write_bytes(b"old")
    with pytest.raises(OSError):
        tool.write_together([(a, b"new"), (tmp_path / "no such folder" / "b.yaml", b"new")])
    assert a.read_bytes() == b"old" and sorted(p.name for p in tmp_path.iterdir()) == ["a.yaml"]
    tool.write_together([(a, b"new"), (tmp_path / "b.yaml", b"b")])
    assert (a.read_bytes(), (tmp_path / "b.yaml").read_bytes()) == (b"new", b"b")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.yaml", "b.yaml"]


def test_the_tests_the_fixture_readmes_name_exist():
    """The fixture READMEs name the tests that pin what they say; each is a test of this module."""
    named = set()
    for readme in READMES.values():
        named |= set(re.findall(r"`(test_[a-z0-9_]+)`", readme.read_text(encoding="utf-8")))
    assert {"test_pending_fixture_is_the_machine_files_without_the_entries",
            "test_approvals_fixture_equals_the_machine_files_but_for_its_note",
            "test_a_failed_apply_leaves_the_out_folder_as_it_was"} <= named
    assert not [n for n in named if not callable(globals().get(n))], named
