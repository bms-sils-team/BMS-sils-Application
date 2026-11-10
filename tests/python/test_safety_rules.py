"""Static rules of the safety concept: bms_core/safety.py (design 8.4; design 9.5 tests 2, 4 and 11; critique C14).

* Test 2 (links) on the real concept: every link resolves (SR-01, supersedes included), credit equals "the parents chain
  reaches a goal", no ASIL inversion on credited links, exactly one realisation class per leaf and none on a row with
  children, no planned row in an oracle set; all 16 rows of REQSET-M50T-3S4P-V0 (REQ-FS-AFTER-01 through
  SWSR-SENS-04.supersedes) and all 17 rows of the safety set are linked.
* Test 4 (budgets, integers): the tier-2 rows give 3 + 1 = 4 <= 4 ticks, a 4-tick tier-2 row is flagged 5 > 4, tier-1
  rows appear only as information ("not creditable"), the FTTI sums of design 4.3.3 hold, the degraded budget is
  flagged without, reported as approval pending with the recorded but unapproved, and accepted with the approved
  exception (D-04).
* Test 11 (known-bad data, tests/fixtures/safety/rules/known_bad.yaml): each mutation adds the findings of its own rule
  only; SR-05 equality cases pass in Decimal.
* Critique C14: two pinned expected-findings lists (tests/fixtures/safety/rules/expected_findings_*.json): the machine
  files, which carry the team lead's confirmed approval entries (no approval finding), and the no-entry form of
  tests/fixtures/safety/approvals_pending/ (the hold exception as "approval pending", information). On the real files
  there is no problem finding, the information findings are exactly SR-03 (tier-1 rows not creditable) and SR-13 (the
  'DUT' texts of the frozen V0 rows), the known deviations exactly DEV-01 and DEV-02, and the bindings hold.
* Static findings never change a verdict: bms_core.safety imports nothing of the oracle (the oracle side of the ban is
  tests/python/test_oracle_poc_replay.py).
* Review follow-ups: an SR-15 message names the list and the place, never the word; approval scopes match
  case-sensitively (known-bad case); tick counts are finite integers; one sort order of findings whatever the input
  order; the actuator delay d keeps 0 and falls back to the concept default; the 2 s design target of the static rules
  is strict only with BMS_TIMING_TESTS=1 (10 s otherwise, so a loaded machine does not fail it).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from bms_core import safety as S
from bms_core import safety_vocab as vocab
from bms_core.requirements import content_sha256, load_requirement_set

ROOT = Path(__file__).resolve().parents[2]
CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
FIX = ROOT / "tests" / "fixtures" / "safety"
RULES = FIX / "rules"
BASES = {"pending": FIX / "approvals_pending", "applied": FIX / "approvals_applied"}
SAFETY_ID, V0_ID = "REQSET-M50T-3S4P-SAFETY-V0", "REQSET-M50T-3S4P-V0"
TIER2_TRIPS = ["REQ-COVS-TRIP-01", "REQ-CUVS-TRIP-01", "REQ-OCCS-TRIP-01", "REQ-OCCS-TRIP-02", "REQ-OCDS-TRIP-01",
               "REQ-OCDS-TRIP-02", "REQ-OCDS-TRIP-03", "REQ-OTS-TRIP-01"]
V0_TRIPS = ["REQ-COV-TRIP-01", "REQ-CUV-TRIP-01", "REQ-OCC-TRIP-01", "REQ-OCC-TRIP-02", "REQ-OCD-TRIP-01",
            "REQ-OCD-TRIP-02", "REQ-OCD-TRIP-03", "REQ-OT-TRIP-01", "REQ-UT-TRIP-01"]
V0_DUT_TEXTS = ["REQ-FS-AFTER-01", "REQ-FS-INPUT-01", "REQ-OT-TRIP-01", "REQ-UT-TRIP-01"]


# ----------------------------------------------------------------------------------------------- fixtures and helpers
@pytest.fixture(scope="module")
def real():
    c = S.load_concept()
    return c, S.load_reqsets(c)


@pytest.fixture(scope="module")
def real_findings(real):
    return S.static_rules(*real)


def _load_form(folder: Path):
    c = S.load_concept(folder / CONCEPT.name)
    return c, S.load_reqsets(c, paths={SAFETY_ID: folder / SAFETY.name})


def _pinned(name: str) -> list:
    return json.loads((RULES / name).read_text(encoding="utf-8"))


def _dicts(findings) -> list:
    return [f.to_dict() for f in findings]


def _key(f: dict) -> tuple:
    return f["rule"], f["kind"], tuple(f["ids"]), f["message"]


def _select(node, sel):
    """A list element by {id: X} / {scope: X}, or a key / index."""
    if isinstance(sel, dict):
        (k, v), = sel.items()
        for i, el in enumerate(node):
            if isinstance(el, dict) and el.get(k) == v:
                return i
        raise KeyError(f"no element with {k} {v}")
    return sel


def _subst(value):
    word = vocab.DEFAULT_LISTS["anywhere_en"][0]
    if isinstance(value, str):
        return value.replace("{forbidden_en}", word)
    if isinstance(value, dict):
        return {k: _subst(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v) for v in value]
    return value


def _apply(doc: dict, edit: dict) -> None:
    node = doc
    path = list(edit["path"])
    for sel in path[:-1]:
        node = node[_select(node, sel)]
    last = _select(node, path[-1])
    if edit.get("delete"):
        del node[last]
    else:
        node[last] = _subst(copy.deepcopy(edit["value"]))


def _dump(doc: dict, path: Path) -> None:
    path.write_bytes(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000).encode("utf-8"))


def _build_case(case: dict, tmp: Path) -> tuple:
    """Copy the case's base form into ``tmp``, apply the edits, rebind and load (schema-validated)."""
    base = BASES[case["base"]]
    concept = yaml.safe_load((base / CONCEPT.name).read_text(encoding="utf-8"))
    safety = yaml.safe_load((base / SAFETY.name).read_text(encoding="utf-8"))
    for e in case.get("edits") or []:
        _apply(concept if e["file"] == "concept" else safety, e)
    tmp.mkdir(parents=True, exist_ok=True)
    s_path, c_path = tmp / SAFETY.name, tmp / CONCEPT.name
    if any(e["file"] == "safety" for e in case.get("edits") or []):
        _dump(safety, s_path)
    else:                                          # unedited: the same bytes, so the concept's binding still holds
        s_path.write_bytes((base / SAFETY.name).read_bytes())
    rebind = case.get("rebind") or []
    if rebind:
        entry = next(r for r in concept["safety_concept"]["reqsets"] if r["id"] == SAFETY_ID)
        entry["sha256"] = hashlib.sha256(s_path.read_bytes()).hexdigest()
        if "config" in rebind:
            rs = load_requirement_set(s_path)
            for b in concept["safety_concept"]["config_binding"]:
                if b["reqset"] == SAFETY_ID:
                    b["derived_dut_config_sha256"] = S.derived_config_sha256(rs, temperature_c=b["temperature_c"],
                                                                              np_cells=b["np"])
    _dump(concept, c_path)
    return _load_form(tmp)


@pytest.fixture(scope="module")
def base_findings():
    return {name: _dicts(S.static_rules(*_load_form(folder))) for name, folder in BASES.items()}


KNOWN_BAD = yaml.safe_load((RULES / "known_bad.yaml").read_text(encoding="utf-8"))["cases"]


# ----------------------------------------------------------------------------------------------- loader and index
def test_load_concept_validates_and_records_the_file_hash(real):
    c, sets = real
    assert c.id == "SC-M50T-3S4P-V0" and c.version == "0.3.0"
    assert c.sha256 == hashlib.sha256(CONCEPT.read_bytes()).hexdigest()
    assert set(sets) == {V0_ID, SAFETY_ID}
    assert S.binding_state(c, sets) == {V0_ID: "bound", SAFETY_ID: "bound"}


def test_load_concept_fails_closed(tmp_path):
    with pytest.raises(RuntimeError):
        S.load_concept(CONCEPT, schema_path=tmp_path / "missing.schema.json")
    bad = yaml.safe_load(CONCEPT.read_text(encoding="utf-8"))
    bad["safety_goals"][0]["unknown_key"] = 1
    p = tmp_path / CONCEPT.name
    _dump(bad, p)
    with pytest.raises(ValueError, match="schema validation failed"):
        S.load_concept(p)


def test_index_counts_follow_design_5_7(real):
    c, _ = real
    assert (len(c.ids("SG")), len(c.ids("FSR")), len(c.ids("TSR")), len(c.ids("SWSR"))) == (9, 44, 46, 38)
    assert len(c.ids("PLANNED")) == 15 and len(c.ids("DEV")) == 12 and len(c.ids("REG")) == 32
    assert not c.duplicates
    leaf_tsr = [c.leaf_class(i) for i in c.ids("TSR") if c.leaf(i)]
    assert (leaf_tsr.count("out_of_sil"), leaf_tsr.count("today"), leaf_tsr.count("new_check")) == (19, 1, 1)
    swsr = [(c.leaf_class(i), c.credited(i)) for i in c.ids("SWSR")]
    assert {k: swsr.count(k) for k in set(swsr)} == {("today", True): 4, ("today", False): 7, ("v2_profile", True): 8,
                                                      ("new_check", True): 3, ("new_check", False): 1,
                                                      ("v3", True): 11, ("v3", False): 4}


# ----------------------------------------------------------------------------------------------- design 9.5 test 2
def test_every_link_resolves(real_findings):
    assert not [f for f in real_findings if f.rule == "SR-01"]


def test_every_row_of_both_sets_is_linked_supersedes_included(real):
    c, sets = real
    for sid, n in ((V0_ID, 16), (SAFETY_ID, 17)):
        rows = sets[sid].requirements
        assert len(rows) == n
        assert all(c.rows_linking(sid, r.id) for r in rows), sid
    after01 = c.rows_linking(V0_ID, "REQ-FS-AFTER-01")
    assert [(x["row"], x["key"]) for x in after01] == [("SWSR-SENS-04", "supersedes")]
    assert c.supersedes("SWSR-SENS-04")[0]["req"] == "REQ-FS-AFTER-01"


def test_credit_is_the_parents_chain_reaching_a_goal(real):
    c, _ = real
    for rid in c.rows:
        reaches = bool(c.goals_of(rid))
        assert c.credited(rid) == reaches, rid
        if "credited" in c.item(rid):
            assert c.item(rid)["credited"] == reaches, rid
    assert not c.credited("FSR-OVCH-03") and not c.credited("SWSR-OVCH-03")           # related, tier 1
    assert c.related("SG-OVCH")[:2] == ["FSR-OVCH-03", "FSR-DIAG-01"]
    assert "FSR-OVCH-03" not in c.children("SG-OVCH")
    assert c.children("FSR-OVCH-03") == [] and c.children("FSR-OVCH-03", credited_only=False) == ["SWSR-OVCH-03",
                                                                                                    "SWSR-OVCH-06"]
    assert c.goals_of("SWSR-OVCH-01") == ["SG-OVCH"]


def test_no_asil_inversion_on_credited_links(real):
    c, _ = real
    for rid in c.rows:
        if not c.credited(rid):
            continue
        for p in c.parents(rid):
            if c.credited(p):
                assert S.ASIL_ORDER[c.asil(rid)] >= S.ASIL_ORDER[c.asil(p)], (rid, p)


@pytest.mark.parametrize("rid, classes", [
    ("FSR-OVCH-01", ["today", "v2_profile", "out_of_sil"]),
    ("FSR-OVCH-02", ["v3", "out_of_sil"]),
    ("FSR-OCUR-01", ["today", "v2_profile", "new_check", "out_of_sil"]),
    ("FSR-PROP-01", ["today", "new_check"]),
    ("TSR-OVCH-02", ["today", "v2_profile"]),
    ("TSR-OVCH-03a", ["today"]),
    ("SWSR-SENS-04", ["new_check"]),
])
def test_one_class_per_leaf_and_derived_classes_above(real, rid, classes):
    c, _ = real
    for r in c.rows:
        assert (c.item(r).get("realisation") is not None) == c.leaf(r), r
    assert c.derived_classes(rid) == classes


def test_no_planned_row_in_an_oracle_set(real, real_findings):
    c, sets = real
    planned = set(c.ids("PLANNED"))
    assert len(planned) == 15
    assert not planned & {r.id for rs in sets.values() for r in rs.requirements}
    assert not [f for f in real_findings if f.rule == "SR-07"]


# ----------------------------------------------------------------------------------------------- C14: pinned lists
def test_real_files_give_exactly_the_pinned_findings(real_findings):
    got = _dicts(real_findings)
    assert got == _pinned("expected_findings_real.json")
    assert not [f for f in got if f["kind"] == "problem"]
    assert {f["rule"] for f in got if f["kind"] == "information"} == {"SR-03", "SR-13"}
    assert [f["deviation"] for f in got if f["kind"] == "known_deviation"] == ["DEV-01", "DEV-02"]
    assert not [f for f in got if f["rule"] in ("BIND", "SR-08")]
    sr13 = sorted(f["ids"][0].split(":")[1] for f in got if f["rule"] == "SR-13")
    assert sr13 == V0_DUT_TEXTS and all(f["ids"][0].startswith(V0_ID) for f in got if f["rule"] == "SR-13")


def test_no_entry_form_gives_the_pinned_findings_with_approval_pending():
    got = _dicts(S.static_rules(*_load_form(BASES["pending"])))
    assert got == _pinned("expected_findings_pending.json")
    pending = [f for f in got if f["rule"] == "SR-08"]
    assert [(f["kind"], f["ids"]) for f in pending] == [("information", ["safety_concept.timing"])]
    assert pending[0]["message"].startswith("approval pending: safety_concept.timing.hold_exception (decision D-04)")
    assert not [f for f in got if f["kind"] == "problem"]
    # the rest is the list of the real files
    real = [f for f in _pinned("expected_findings_real.json")]
    assert [f for f in got if f["rule"] != "SR-08"] == real


def test_approvals_applied_fixture_gives_the_findings_of_the_real_files():
    assert _dicts(S.static_rules(*_load_form(BASES["applied"]))) == _pinned("expected_findings_real.json")


def test_static_rules_on_the_real_files_run_in_under_2_seconds():
    """Design target: loading the three files with their schemas and running every rule takes under 2 s (gate 2
    measured about 1.1 s). A loaded machine (a full suite beside other jobs, a laptop on battery) can be slower without
    any defect, so the strict 2 s bound is checked only with BMS_TIMING_TESTS=1; by default the bound is 10 s, which
    still catches a rule that has become pathologically slow."""
    t = time.perf_counter()
    c = S.load_concept()
    S.static_rules(c, S.load_reqsets(c))              # loading the three files with their schemas included
    elapsed = time.perf_counter() - t
    bound = 2.0 if os.environ.get("BMS_TIMING_TESTS") == "1" else 10.0
    assert elapsed < bound, f"static rules took {elapsed:.2f} s (bound {bound} s)"


# ----------------------------------------------------------------------------------------------- design 9.5 test 4
def test_tier2_rows_fit_the_budget_and_tier1_rows_are_information(real, real_findings):
    c, sets = real
    d = int(sets[SAFETY_ID].by_id("REQ-ACT-DELAY-01").data["delay_ticks"])
    b_sw = c.timing["defaults"]["sw_budget_ticks"]
    for rid in TIER2_TRIPS:
        n = sets[SAFETY_ID].by_id(rid).data["qualification"]["ticks"]
        assert (n, d, n + d, b_sw) == (3, 1, 4, 4) and n + d <= b_sw
        assert sets[SAFETY_ID].by_id(rid).data["reaction_budget"]["ticks"] == 4
    sr03 = [f for f in real_findings if f.rule == "SR-03"]
    assert all(f.kind == "information" and f.message.startswith("not creditable: ") for f in sr03)
    assert sorted(f.ids[0] for f in sr03) == sorted([f"{SAFETY_ID}:REQ-UT-TRIP-01"] + [f"{V0_ID}:{r}" for r in V0_TRIPS])
    msgs = {f.ids[0].split(":")[1] + "@" + f.ids[0].split(":")[0]: f.message for f in sr03}
    assert "51 > 4" in msgs[f"REQ-COV-TRIP-01@{V0_ID}"] and "21 > 4" in msgs[f"REQ-OCC-TRIP-01@{V0_ID}"]


def test_ftti_sums_hold_in_integers(real, real_findings):
    c, _ = real
    ts = c.timing["ts_ms"]
    sums = {}
    for gid in c.goals:
        tb = c.item(gid).get("timing_budget")
        if tb:
            deadline = c.item(gid)["ftti"]["value_ms"] or tb["design_rule_ms"]
            sums[gid] = (tb["sensing_ms"] + tb["sw_budget_ticks"] * ts + tb["switch_ms"] + tb["margin_ms"], deadline)
    assert sums == {"SG-OVCH": (800, 800), "SG-OVDCH": (1000, 1000), "SG-OTEMP": (1000, 1000),
                    "SG-LTCH": (1000, 1000), "SG-OCUR": (1000, 1000)}
    assert all(isinstance(v, int) for pair in sums.values() for v in pair)
    # degraded mode (hold K = 1, D-04): 100 + 5 x 100 + 50 = 650 ms leaves exactly the 150 ms minimum before 800 ms
    assert 100 + (4 + 1) * ts + 50 == 650 and 800 - 650 == c.timing["margin_min_ms"] == 150
    assert not [f for f in real_findings if f.rule == "SR-04"]
    assert c.timing["hold_exception"] == {"k_ticks": 1, "status": "approved", "decision": "D-04"}
    assert c.effective_status("safety_concept.timing") == "approved"


# ----------------------------------------------------------------------------------------------- design 9.5 test 11
@pytest.mark.parametrize("case", KNOWN_BAD, ids=[c["id"] for c in KNOWN_BAD])
def test_known_bad_data_raise_their_rule(case, tmp_path, base_findings):
    concept, sets = _build_case(case, tmp_path / case["id"])
    got = _dicts(S.static_rules(concept, sets))
    base = {_key(f) for f in base_findings[case["base"]]}
    added = [f for f in got if _key(f) not in base]
    expected = case["expect"]
    rules = {e["rule"] for e in expected}
    assert added, case["id"]
    assert {f["rule"] for f in added} <= rules, [f for f in added if f["rule"] not in rules]
    for e in expected:
        hits = [f for f in added if f["rule"] == e["rule"] and f["kind"] == e["kind"]
                and set(e.get("ids") or []) <= set(f["ids"]) and _subst(e.get("text", "")) in f["message"]]
        assert hits, (e, added)


def test_sr05_equality_cases_pass_in_decimal(real, real_findings):
    assert Decimal("4.25") - Decimal("4.23") == Decimal("0.010") + Decimal("0.010")
    assert Decimal("60.0") - Decimal("57.0") == Decimal("2.0") + Decimal("1.0")
    assert Decimal("2.0") - Decimal("0.0") == Decimal("2.0") + Decimal("0.0")
    assert 4.25 - 4.23 < 0.010 + 0.010                     # the float comparison would report a false finding
    assert not [f for f in real_findings if f.rule == "SR-05"]


@pytest.mark.parametrize("intervals, gaps, overlaps", [
    ([("-100", "25", False), ("25", "200", True)], [], []),
    ([("-100", "24.999", True), ("25", "200", True)], ["(24.999, 25)"], []),
    ([("-100", "25", True), ("25", "200", True)], [], ["at 25"]),
    ([("-100", "10", False), ("10", "25", False), ("25", "200", True)], [], []),
    ([("-100", "200", False)], ["at 200"], []),
    ([("-90", "200", True)], ["[-100, -90)"], []),
    ([("-100", "30", True), ("25", "200", True)], [], ["[25, 30]"]),
    ([("-300", "300", True)], [], []),
    ([], ["[-100, 200]"], []),
])
def test_coverage_of_half_open_intervals(intervals, gaps, overlaps):
    ivs = [(Decimal(a), Decimal(b), inc) for a, b, inc in intervals]
    assert S._coverage(ivs, S.TEMPERATURE_DOMAIN_C) == (gaps, overlaps)


# ----------------------------------------------------------------------------------------------- approvals, badges, helpers
def test_badges_follow_the_hash_bound_approvals(real):
    c, _ = real
    assert c.badge("SG-OVCH", "asil") == "approved" and c.badge("SG-OVCH", "ftti") == "approved"
    assert c.badge("SG-OVCH", "latent_sensing_faults.fdti") == "DRAFT"                  # its own status: assumed
    assert c.badge("SG-OCUR", "detection_thresholds") == "approved"
    assert c.badge("FSR-SENS-03") == "DRAFT" and c.badge("SWSR-SENS-05") == "DRAFT"     # stay assumed (rev. 3)
    assert c.badge("REQ-COVS-LATCH-01") == "DRAFT"                                     # planned rows stay assumed
    assert c.badge("safety_concept.timing", "hold_exception") == "approved"
    assert c.badge("OS-01") == "approved"                                              # inside the approved HARA
    assert c.badge("NO-SUCH-ID") == "DRAFT"
    assert (c.approval_label("SG-OVCH"), c.approval_label("FSR-SENS-03"), c.approval_label("NO-SUCH-ID")) ==         ("approved", "DRAFT", "DRAFT")
    pending, _ = _load_form(BASES["pending"])
    assert pending.badge("SG-OVCH", "asil") == "DRAFT" and pending.effective_status("SG-OVCH") == "assumed"


def test_a_stale_item_counts_as_assumed_and_shows_draft(tmp_path):
    case = next(c for c in KNOWN_BAD if c["id"] == "sr08-hash-mismatch-is-stale")
    concept, _ = _build_case(case, tmp_path)
    st = concept.approval_state("SG-OTEMP")
    assert (st["status"], st["state"], st["effective"]) == ("approved", "stale", "assumed")
    assert concept.badge("SG-OTEMP", "asil") == "DRAFT" and concept.badge("SG-OVCH", "asil") == "approved"
    assert concept.approval_label("SG-OTEMP") == "approval stale" and concept.approval_label("SG-OVCH") == "approved"


def test_item_hash_and_approval_entry_reproduce_the_confirmed_entries(real):
    c, sets = real
    entries = {a["scope"]: a for a in c.approvals}
    for scope in ("SG-OVCH", "safety_concept.timing", "hara", "HE-04", "SWSR-OVCH-01"):
        a = entries[scope]
        assert S.item_content_sha256(c, scope) == a["content_sha256"]
        built = S.approval_entry(scope, by=a["by"], role=a["role"], date=a["date"], version=a["concept_version"],
                                 decision=a["decision"], concept=c)
        assert built == a
    row = next(a for a in sets[SAFETY_ID].meta["approvals"] if a["scope"] == "REQ-COVS-TRIP-01")
    built = S.approval_entry("REQ-COVS-TRIP-01", by=row["by"], role=row["role"], date=row["date"],
                             version=row["reqset_version"], decision=row["decision"], reqset=sets[SAFETY_ID])
    assert built == row
    assert S.item_content_sha256(c, "SG-OVCH") == content_sha256(c.item("SG-OVCH"))
    with pytest.raises(ValueError):
        S.approval_entry("SG-OVCH", by="x", role="y", date="9 Nov", version="0.3.0", concept=c)
    with pytest.raises(ValueError):
        S.approval_entry("SG-OVCH", by="x", role="y", date="2026-11-09", version="0.3.0")


def test_derived_config_sha256_equals_the_binding(real):
    c, sets = real
    for b in c.config_bindings():
        assert S.derived_config_sha256(sets[b["reqset"]], temperature_c=b["temperature_c"],
                                       np_cells=b["np"]) == b["derived_dut_config_sha256"]


def test_bindings_report_missing_and_unbound_sets(real, tmp_path):
    c, sets = real
    only_v0 = {V0_ID: sets[V0_ID]}
    f = S.check_bindings(c, only_v0)
    assert [(x.rule, x.kind, x.ids) for x in f] == [("BIND", "information", [SAFETY_ID])]
    assert S.binding_state(c, only_v0)[SAFETY_ID] == "not loaded"
    poc = load_requirement_set(ROOT / "requirements" / "REQSET-POC-ILLUSTRATIVE.yaml")
    extra = {**sets, poc.id: poc}
    assert S.binding_state(c, extra)[poc.id] == "unbound"
    assert [(x.kind, x.ids) for x in S.check_bindings(c, extra)] == [("information", [poc.id])]


def test_findings_are_data_and_rules_can_be_selected(real):
    c, sets = real
    only = S.static_rules(c, sets, rules=("SR-06",))
    assert [f.deviation for f in only] == ["DEV-01", "DEV-02"]
    assert all(set(f.to_dict()) == {"rule", "kind", "ids", "message", "deviation"} for f in only)
    with pytest.raises(ValueError):
        S.static_rules(c, sets, rules=("SR-99",))
    assert S.summarise(S.static_rules(c, sets))["by_kind"] == {"problem": 0, "information": 14, "known_deviation": 2}


def test_safety_module_imports_no_oracle_and_no_dut_code():
    """The concept modules stand apart from the oracle and the DUT code: importing them (and loading the concept)
    loads no oracle, harness, DUT, evidence or report module (only SR-11 derives a DUT configuration, on demand)."""
    code = ("import sys; import bms_core.safety as S; import bms_core.safety_rollup; c = S.load_concept(); "
            "print(sorted(m for m in sys.modules if m.startswith(('bms_core.oracle', 'bms_core.harness', "
            "'bms_core.dut', 'bms_core.evidence', 'bms_core.report'))))")
    out = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True, cwd=ROOT,
                         env={**__import__("os").environ, "PYTHONPATH": str(ROOT)}, check=True)
    assert out.stdout.strip() == "[]"


def test_wording_of_the_module_and_its_fixtures_has_no_forbidden_word():
    for p in (ROOT / "bms_core" / "safety.py", RULES / "known_bad.yaml", RULES / "expected_findings_real.json",
              RULES / "expected_findings_pending.json", RULES / "README.md"):
        assert vocab.find_forbidden(p.read_text(encoding="utf-8")) == [], p.name


# ----------------------------------------------------------------------------------------------- review follow-ups
def test_sr15_names_the_list_and_the_place_never_the_word(tmp_path):
    """Matrix G of the report and the UI page show the findings: an SR-15 message never repeats the forbidden word or
    its context (D-17), so the page that shows it stays clean; the list name and the path say where to look. One word
    of each D-17 list (taken from bms_core.safety_vocab, so this file holds none) in one note of the concept."""
    lists = vocab.DEFAULT_LISTS
    words = [lists["anywhere_en"][0], lists["near_reference_en"][0], lists["anywhere_ko"][0]]
    case = {"base": "pending", "edits": [{"file": "concept", "path": ["software_safety_requirements",
                                                                      {"id": "SWSR-OVCH-01"}, "note"],
                                          "value": f"this row makes the pack {words[0]}; it {words[1]} ISO 26262-6; "
                                                   f"{words[2]}"}]}
    concept, sets = _build_case(case, tmp_path)
    found = S.static_rules(concept, sets, rules=("SR-15",))
    assert sorted(f.message.split(" in ")[0] for f in found) == [
        "a word of the D-17 list anywhere_en", "a word of the D-17 list anywhere_ko",
        "a word of the D-17 list near_reference_en"]
    for f in found:
        path = f.ids[0]
        assert f.kind == "problem" and path.startswith("software_safety_requirements[") and path.endswith("].note")
        index = int(path.split("[")[1].split("]")[0])
        assert concept.doc["software_safety_requirements"][index]["id"] == "SWSR-OVCH-01"
        assert path in f.message
        assert not [w for w in words if w.lower() in f.message.lower()], f.message
        assert vocab.find_forbidden(f.message) == [] and vocab.find_forbidden_in(f.to_dict()) == []


@pytest.mark.parametrize("x, want", [
    (4, 4), (0, 0), (4.0, 4), ("4", 4), (Decimal("3"), 3), (-1, -1),
    (4.5, None), (True, None), (False, None), (None, None), ("four", None), ([4], None),
    (float("nan"), None), (float("inf"), None), (float("-inf"), None), ("NaN", None), ("sNaN", None), ("Infinity", None),
])
def test_tick_counts_are_finite_integers(x, want):
    """Ticks and milliseconds are integers (contract E). NaN, an infinity or a signalling NaN gives None instead of an
    OverflowError or decimal.InvalidOperation."""
    assert S._int(x) == want


def test_findings_sort_by_rule_kind_ids_and_message_whatever_the_input_order(real_findings):
    """One order for every list of findings (static_rules and the evidence roll-up): BIND, SR-01 .. SR-15 (SR-14 of the
    evidence reader between SR-13 and SR-15), then kind, ids and message."""
    assert S.RULE_ORDER == ("BIND",) + tuple(f"SR-{i:02d}" for i in range(1, 16))
    for seed in (1, 7, 42):
        shuffled = list(real_findings)
        random.Random(seed).shuffle(shuffled)
        assert sorted(shuffled, key=S.finding_sort_key) == list(real_findings)
    evidence = S.Finding("SR-14", S.INFORMATION, ["runs/x"], "no run_record.json at runs/x")
    odd = S.Finding("SR-99", S.PROBLEM, ["x"], "an unknown rule sorts last")
    mixed = sorted([odd, evidence] + list(real_findings), key=S.finding_sort_key)
    assert mixed[-1] is odd and mixed[-2] is evidence                      # SR-15 has no finding on the real files
    assert [f.rule for f in mixed[:-2]] == [f.rule for f in real_findings]


def test_actuator_delay_reads_zero_and_falls_back_to_the_concept_default(real):
    """d of design 4.3 for SR-03 and for the timing column of the roll-up: the first usable actuator row with an integer
    delay (0 stays 0), else timing.defaults.actuator_delay_ticks of the concept, else 1 tick."""
    c, sets = real
    rs = sets[SAFETY_ID]
    assert S.actuator_delay_ticks(c, rs) == rs.by_id("REQ-ACT-DELAY-01").data["delay_ticks"] == 1

    def with_rows(rows):
        other = copy.copy(rs)
        other.requirements = rows
        return other

    act = next(r for r in rs.requirements if r.kind == "actuator")
    zero = copy.copy(act)
    zero.data = {**act.data, "delay_ticks": 0}
    assert S.actuator_delay_ticks(c, with_rows([zero if r is act else r for r in rs.requirements])) == 0
    nan = copy.copy(act)
    nan.data = {**act.data, "delay_ticks": float("nan")}
    no_actuator = with_rows([r for r in rs.requirements if r.kind != "actuator"])
    assert S.actuator_delay_ticks(c, with_rows([nan if r is act else r for r in rs.requirements])) == \
        S.actuator_delay_ticks(c, no_actuator) == c.timing["defaults"]["actuator_delay_ticks"] == 1
    assert S.actuator_delay_ticks(None, None) == 1
