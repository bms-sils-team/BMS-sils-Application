"""Threshold setup of decision D-20 (bms_core/settings.py; design 4.4.1; critique C1, C2, C5, C6).

What is checked:
- precedence: blank fields take the recommended values (tier 1 recommend.py, tier 2 the D-03 values of the concept),
  a typed value is used verbatim (kept as the typed text in the table, the record and the check row; its number in
  the requirement set and the DUT configuration), only tier-1 entries still give the recommended tier 2;
- with every field blank at 25 degC and Np 4 the committed sets REQSET-M50T-3S4P-V0 and REQSET-M50T-3S4P-SAFETY-V0 are
  used themselves (same path, same sha256), and their DUT configurations are the bound ones;
- recommendations cross-checked against the committed rows (tier 1 at 0..45 degC, tier 2 at -30..60 degC) and the
  D-03 region rule (16.30, 6.98, -34.92, -69.84, -11.64; hazard proxies 16.98, 7.28, -36.38, -72.75, -12.13);
- typed text: plain ASCII decimal text within the magnitude range, else the tier is blocked with the reason (never an
  exception, never another number); Np and Ns whole numbers from 1 to 1000; a setting named twice is refused;
- the envelope: bounds inclusive and compared exactly in Decimal on the typed text (also the magnitude of a discharge
  current); current bounds for Np 3, 4, 5 with ROUND_HALF_UP, one computation with the recommended tier-2 current;
  a current without a bound (outside every region) blocks its tier; one CHK-SETTING-ENVELOPE FAIL row per abnormal
  setting each pass runs with (an abnormal UT in both passes, as the tier-2 pass runs with the tier-1 UT), none
  inside; an abnormal setting never changes a value;
- the effective sets: overlay-shaped on their base (deep diff), narrowed applicability, hazard rows unchanged, every
  row assumed with no approval also on bases with hash-bound approvals (critique C2), no classification text beyond
  what the base rows carry (SR-13), a row on the wrong side of its recovery stays unusable and is never fixed;
- the recovery rule (team lead decision of 2026-11-10, review finding F8b): a typed COVS, CUVS or OTS trip moves its
  recovery with it at the distance of the base row (read from the loaded row, added in Decimal), with a source and
  derivation that name the rule and the decision, so these values stay usable and no longer block the tier-2 pass;
  typing the recommended value gives the row of a blank field; the recovery currents (OCCS, OCDS, and OCC, OCD in
  tier 1) stay fixed and still block at a magnitude of 1.00 A or less; tier 1 is unchanged; abnormal tier-2 settings
  run with the typed value and its moved recovery; end to end, a typed COVS of 4.15 V puts the recovery 4.02 V into
  the DUT configuration and the generated scenarios of the tier-2 pass, which the native DUT then PASSes;
- the review of 2026-11-10: a moved recovery names the base recovery it keeps the distance of in its assumptions; a
  typed zero with any exponent gives a short, exact recovery and no exception; a recovery keeps the places of the typed
  text and every typed digit in both tiers; the usable range of a fixed recovery is compared in binary floating point,
  as the loader compares (usable_when_holds); the temperature display is linear in the digits of a value;
- pre-run problems: no recommendation (D-20 open point 9) and the nominal inputs of the generator and the run
  temperature (critique C1: OT 24 degC, COV 3.6 V) block what they must and nothing else; the start values of the
  closed-loop jobs (closed_loop_problems); the usable range of a trip whose recovery stays fixed (usable_when);
- determinism (same entries, same sha256, same set ids and bytes), the committed files are never written, the record
  and table shapes, the display texts (two decimals for V and A, °C, '|value| <=', design 4.4.1), the tier-2 pass list,
  the pseudo results through the suite, and no D-17 forbidden word in any text this module produces.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import pytest
import yaml

from bms_core import settings as st
from bms_core.dut_config import canonical_config_sha256, derive_dut_config
from bms_core.generator import generate
from bms_core.harness_a.dll_runner import DEFAULT_DLL_V2
from bms_core.recommend import recommend
from bms_core.requirements import content_sha256, load_concept_document, load_requirement_set, oracle_view
from bms_core.safety_vocab import (ABNORMAL_SETTING_EN, DEV11_LABEL, SETTING_ENVELOPE_REASON, find_forbidden,
                                   find_forbidden_in)
from bms_core.scenarios import realise_tier_a

ROOT = Path(__file__).resolve().parents[2]
V0 = ROOT / "requirements" / "REQSET-M50T-3S4P-V0.yaml"
SAFETY = ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml"
CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
DUT_PARAMS_V2 = ROOT / "dut" / "dut_params_v2.json"
APPLIED = ROOT / "tests" / "fixtures" / "safety" / "approvals_applied"
PENDING = ROOT / "tests" / "fixtures" / "safety" / "approvals_pending"
V0_SHA256 = "0b3d835f3df4868c007a605e47b9575ac773be2f8892bd2ae5144aad4c6f2294"
# classification text that must not reach an oracle view (design 9.5 test 6, SR-13; as tests/python/test_safety_data.py)
TOKENS = ("SG-", "FSR-", "TSR-", "SWSR-", "ASIL", " QM ", "R100", "KMVSS", "GB 38031", "GB38031", "ISO 6469",
          "ISO 26262", "AoU", "FTTI", "dut")
NON_TRIP_KINDS = ("outcome", "fet", "fail_safe", "actuator", "no_false_trip")
COND = {"ns": 3, "np": 4, "temperature_c": 25.0, "source": "declared on the command line"}
needs_v2 = pytest.mark.skipif(not DEFAULT_DLL_V2.exists(), reason="v2 DUT DLL not built")
# the tier-2 rows whose recovery moves with a typed trip (team lead decision of 2026-11-10), by setting name
MOVING_T2 = {"COVS": "REQ-COVS-TRIP-01", "CUVS": "REQ-CUVS-TRIP-01", "OTS": "REQ-OTS-TRIP-01"}
# what a moved tier-2 recovery threshold may change beside its value: its provenance (its assumptions only by the
# one the move adds at their end: test_typed_covs_cuvs_ots_move_their_recovery_and_no_longer_block_the_tier2_pass)
RECOVERY_PROVENANCE = (("recovery", "condition", "threshold", "source"),
                       ("recovery", "condition", "threshold", "derivation"),
                       ("recovery", "condition", "threshold", "assumptions"))
# the assumption a moved tier-2 recovery adds after the base recovery's own (review of 2026-11-10): what the moved value
# rests on, for each row of the committed safety set (its recovery, with that recovery's source item and derivation)
MOVED_ASSUMPTION = {
    rid: f"the recovery keeps the distance of {rid} (its recovery {rec}: tier-1 recovery level reused, same as {t1} "
         "recovery); the assumptions before this one are those of that recovery; the moved value is not a reviewed "
         "value"
    for rid, rec, t1 in (("REQ-COVS-TRIP-01", "4.10 V", "REQ-COV-TRIP-01"),
                         ("REQ-CUVS-TRIP-01", "2.70 V", "REQ-CUV-TRIP-01"),
                         ("REQ-OTS-TRIP-01", "50 °C", "REQ-OT-TRIP-01"))}


# ----------------------------------------------------------------------------------------------- helpers
def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _build(table, tmp_path, name="sets"):
    return st.build_requirement_sets(table, out_dir=tmp_path / name)


def _raw(path: Path) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def _rows(doc: dict) -> dict:
    return {r["id"]: r for r in doc["requirements"]}


def _applicable(rs, slot, t, np_cells):
    rows = [r for r in rs.applicable_trips(temperature_c=t, np_cells=np_cells, tier="A") if r.channel == slot and r.usable]
    assert len(rows) == 1, (slot, t, np_cells, [r.id for r in rows])
    return rows[0].data


def _diff(a, b, path=()):
    """The paths at which two nested structures differ (a key on one side only is a difference)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            out += [path + (k,)] if (k not in a or k not in b) else _diff(a[k], b[k], path + (k,))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [p for i, (x, y) in enumerate(zip(a, b)) for p in _diff(x, y, path + (i,))]
    return [] if a == b else [path]


def _tokens(view: dict) -> set:
    flat = str(view).lower()
    return {t for t in TOKENS if t.lower() in flat}


def _approved_copy(src: Path, dst: Path) -> Path:
    """A copy of a requirement set whose assumed rows are approved by hash-bound entries (D-12 recipe)."""
    doc = _raw(src)
    entries = []
    for r in doc["requirements"]:
        if r.get("status") == "assumed":
            r["status"] = "approved"
            entries.append({"scope": r["id"], "role": "requirements owner (team role)", "by": "test", "date": "2026-11-09",
                            "reqset_version": str(doc["reqset"]["version"]), "content_sha256": content_sha256(r)})
    doc["reqset"]["approvals"] = entries
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode("utf-8"))
    return dst


def _base_distance(rid: str, base: Path = SAFETY) -> Decimal:
    """Recovery minus trip of a committed row, in Decimal of its YAML numbers (computed here, independently of
    bms_core/settings.py): COVS -0.13 V, CUVS +0.26 V, OTS -7 degC with the committed safety set."""
    row = _rows(_raw(base))[rid]
    return (Decimal(repr(row["recovery"]["condition"]["threshold"]["value"]))
            - Decimal(repr(row["condition"]["threshold"]["value"])))


@pytest.fixture(scope="module")
def blank():
    return st.resolve({}, temperature_c=25.0, np_cells=4, ns=3)


# ----------------------------------------------------------------------------------------------- precedence and reuse
def test_blank_fields_at_25_degc_and_np4_use_the_committed_sets_themselves(blank, tmp_path):
    assert all(s.source == "recommended" and s.typed is None for s in blank.rows)
    assert blank.problems == [] and blank.reuse == {"tier1": True, "tier2": True}
    assert blank.set_id(1) == "REQSET-M50T-3S4P-V0" and blank.set_id(2) == "REQSET-M50T-3S4P-SAFETY-V0"
    built = _build(blank, tmp_path)
    assert Path(built["tier1"]).resolve() == V0.resolve() and Path(built["tier2"]).resolve() == SAFETY.resolve()
    assert built["reused"] == {"tier1": True, "tier2": True}
    assert built["sets"]["tier1"]["sha256"] == _sha(V0) == V0_SHA256
    assert built["sets"]["tier2"]["sha256"] == _sha(SAFETY)
    assert built["blocked"] == {"tier1": None, "tier2": None}
    assert not (tmp_path / "sets").exists() or not list((tmp_path / "sets").iterdir())     # nothing written
    # the DUT configurations are the ones the concept binds (SR-11) and the shipped v2 data
    cfgs = st.dut_configs(built, temperature_c=25.0, np_cells=4)
    binding = {b["reqset"]: b["derived_dut_config_sha256"]
               for b in load_concept_document(CONCEPT)[0]["safety_concept"]["config_binding"]}
    assert canonical_config_sha256(cfgs["tier1"]) == binding["REQSET-M50T-3S4P-V0"]
    assert canonical_config_sha256(cfgs["tier2"]) == binding["REQSET-M50T-3S4P-SAFETY-V0"]
    assert cfgs["tier1"]["thresholds"] == json.loads(DUT_PARAMS_V2.read_text(encoding="utf-8"))["thresholds"]
    assert cfgs["reasons"] == {"tier1": None, "tier2": None}


@pytest.mark.parametrize("t_c", [0.0, 10.0, 20.0, 24.999, 25.0, 45.0])
def test_tier1_recommendations_equal_the_v0_rows_at_np4(t_c):
    table = st.resolve({}, temperature_c=t_c, np_cells=4)
    v0 = load_requirement_set(V0)
    for slot, s in table.slot_settings(1):
        row = _applicable(v0, slot, t_c, 4)
        assert s.source == "recommended" and s.basis == "assumed"
        assert s.value == Decimal(repr(recommend(slot, temperature_c=t_c, np_cells=4).trip))
        assert s.value == Decimal(repr(row["condition"]["threshold"]["value"])), (slot, t_c)
        assert s.recovery == Decimal(repr(row["recovery"]["condition"]["threshold"]["value"])), (slot, t_c)
        assert s.req_id == row["id"]
    assert table.reuse["tier1"] is True


@pytest.mark.parametrize("t_c", [-30.0, 9.9, 10.0, 24.9, 25.0, 60.0])
def test_tier2_recommendations_equal_the_safety_rows_at_np4(t_c):
    table = st.resolve({}, temperature_c=t_c, np_cells=4)
    safety = load_requirement_set(SAFETY)
    for slot, s in table.slot_settings(2):
        row = _applicable(safety, slot, t_c, 4)
        assert s.value == Decimal(repr(row["condition"]["threshold"]["value"])), (slot, t_c)
        assert s.recovery == Decimal(repr(row["recovery"]["condition"]["threshold"]["value"])), (slot, t_c)
        assert s.req_id == row["id"]
        assert s.basis == ("assumed" if slot == "UT" else "approved")      # UT slot: the tier-1 UT (recommend.py)
    assert table.reuse["tier2"] is True


def test_the_region_rule_reproduces_the_recorded_d03_values():
    def rec(name, t):
        return st.recommended_tier2(name, temperature_c=t, np_cells=4)
    assert (rec("OCCS", 25.0), rec("OCCS", 24.9)) == (Decimal("16.30"), Decimal("6.98"))
    assert (rec("OCDS", 25.0), rec("OCDS", 10.0), rec("OCDS", 9.9)) == \
        (Decimal("-34.92"), Decimal("-69.84"), Decimal("-11.64"))
    assert (rec("COVS", 25.0), rec("CUVS", 25.0), rec("OTS", 25.0), rec("UTC", 25.0)) == \
        (Decimal("4.23"), Decimal("2.44"), Decimal("57.0"), Decimal("2.0"))

    def hz(name, t):
        h = st.hazard_limit(name, temperature_c=t, np_cells=4)
        return (-h["value"] if h["op"] == "abs<=" else h["value"])
    assert (hz("OCC", 25.0), hz("OCC", 24.9)) == (Decimal("16.98"), Decimal("7.28"))
    assert (hz("OCD", 25.0), hz("OCDS", 10.0), hz("OCD", 9.9)) == (Decimal("-36.38"), Decimal("-72.75"), Decimal("-12.13"))
    # ROUND_HALF_UP is the rule that reproduces them: half-even would give 12.12 A for the cold discharge proxy
    assert Decimal("12.125").quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN) == Decimal("12.12")
    assert Decimal("12.125").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) == Decimal("12.13")
    # every region of the concept: the rule at Np 4 gives the recorded value and hazard proxy
    doc, _ = load_concept_document(CONCEPT)
    ocur = next(g for g in doc["safety_goals"] if g["id"] == "SG-OCUR")
    for reg in ocur["detection_thresholds"]:
        t = float(reg["min"]) if reg["min"] > -100 else -50.0
        name = "OCCS" if reg["direction"] == "charge" else "OCDS"
        assert st.recommended_tier2(name, temperature_c=t, np_cells=4) == Decimal(repr(reg["value"])), reg
        assert hz(name, t) == Decimal(repr(reg["hazard_limit_a"])), reg


def test_the_bounds_are_those_of_threshold_setup_envelope_at_np4():
    """settings.py reads the machine form setting_envelope; at the recorded 3S4P values it gives exactly the bounds of
    threshold_setup.envelope (D-20 open point 7), magnitudes for the discharge currents."""
    doc, _ = load_concept_document(CONCEPT)
    for row in doc["threshold_setup"]["envelope"]["bounds"]:
        for name in row["channels"]:
            if "bound" in row:
                temps = [25.0]
                want = [Decimal(repr(row["bound"]))]
            else:
                temps = [float(r["min"]) if r["min"] > -100 else -50.0 for r in row["bounds_3s4p"]]
                want = [Decimal(repr(r["bound"])) for r in row["bounds_3s4p"]]
            for t, w in zip(temps, want):
                b = st.envelope_bound(name, temperature_c=t, np_cells=4)
                assert b["value"] == w, (name, t)
                assert b["op"] == ("abs<=" if row["setting"] == "trip current magnitude" else row["inside_when"]), name
                assert b["unit"] == row["unit"] and b["interface"] == row.get("interface", "v2"), name


def test_bounds_and_recommendations_outside_every_region_are_none_with_a_reason():
    b = st.envelope_bound("OCCS", temperature_c=250.0, np_cells=4)
    assert b["value"] is None and "holds 250 °C" in b["why_none"] and b["text"] is None
    assert st.recommended_tier2("OCDS", temperature_c=-150.0, np_cells=4) is None
    table = st.resolve({}, temperature_c=250.0, np_cells=4)
    s = table.setting("OCCS")
    assert (s.value, s.inside, s.abnormal, s.status) == (None, None, False, "not judged")
    assert table.blocked(2)["tier"].startswith("OCCS: no recommended value at 250 °C; enter a value")
    # the concept may be given as a path, a loaded document or a view: the same values
    doc, _ = load_concept_document(CONCEPT)
    assert st.recommended_tier2("OCCS", temperature_c=25.0, np_cells=4, concept=doc) == \
        st.recommended_tier2("OCCS", temperature_c=25.0, np_cells=4, concept=CONCEPT) == Decimal("16.30")
    with pytest.raises(ValueError, match="not a tier-2 setting"):
        st.recommended_tier2("COV", temperature_c=25.0, np_cells=4)


@pytest.mark.parametrize("np_cells, t_c, name, bound", [
    (3, 25.0, "OCC", "12.22"), (3, 24.9, "OCCS", "5.24"), (3, 25.0, "OCD", "26.19"), (3, 10.0, "OCDS", "52.38"),
    (3, 9.9, "OCD", "8.73"),
    (4, 25.0, "OCC", "16.30"), (4, 24.9, "OCCS", "6.98"), (4, 25.0, "OCD", "34.92"), (4, 10.0, "OCDS", "69.84"),
    (4, 9.9, "OCD", "11.64"),
    (5, 25.0, "OCC", "20.37"), (5, 24.9, "OCCS", "8.73"), (5, 25.0, "OCD", "43.65"), (5, 10.0, "OCDS", "87.30"),
    (5, 9.9, "OCD", "14.55"),
])
def test_current_bounds_for_np_3_4_5_round_half_up(np_cells, t_c, name, bound):
    b = st.envelope_bound(name, temperature_c=t_c, np_cells=np_cells)
    assert b["value"] == Decimal(bound) and b["op"] == ("<=" if name.startswith("OCC") else "abs<=")
    assert b["unit"] == "A" and "round half up" in b["derivation"]
    # the recommended tier-2 current is the bound value itself: on the bound, so inside
    rec = st.recommended_tier2(name if name.endswith("S") else name + "S", temperature_c=t_c, np_cells=np_cells)
    assert abs(rec) == b["value"]
    table = st.resolve({}, temperature_c=t_c, np_cells=np_cells)
    assert table.setting(name).bound["value"] == Decimal(bound) and table.setting(name).inside is True


def test_cov_430_gives_one_envelope_fail_row_and_a_tier1_set_with_430(tmp_path):
    table = st.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=4)
    cov = table.setting("COV")
    assert (cov.typed, cov.value_text, cov.source, cov.abnormal, cov.status) == \
        ("4.30", "4.30", "user", True, ABNORMAL_SETTING_EN)
    rows = st.envelope_checks(table, tier=1)
    assert len(rows) == 1 and st.envelope_checks(table, tier=2) == []
    r = rows[0].to_dict()
    assert (r["check_id"], r["verdict"], r["reason_code"], r["reason"]) == \
        ("CHK-SETTING-ENVELOPE", "FAIL", "SETTING_OUTSIDE_ENVELOPE", SETTING_ENVELOPE_REASON)
    assert r["req_id"] == "REQ-COV-TRIP-01"                 # the row that carries the setting (an observation beside it)
    assert r["measured"] == {"name": "COV", "tier": 1, "setting": "4.30", "unit": "V", "source": "user"}
    assert r["expected"]["bound"] == "<= 4.23 V" and r["expected"]["decision"] == "D-20"
    assert r["expected"]["basis"] == "D-03 COVS" and r["basis"] == "assumed"
    built = _build(table, tmp_path)
    assert built["reused"] == {"tier1": False, "tier2": True}               # tier 2 still runs, from SAFETY itself
    assert built["sets"]["tier1"]["id"] == table.set_id(1) == f"REQSET-UI-T1-{table.sha256[:8].upper()}"
    rs = load_requirement_set(built["tier1"])
    row = rs.by_id("REQ-COV-TRIP-01")
    assert row.usable and row.data["condition"]["threshold"]["value"] == 4.30
    assert row.data["recovery"]["condition"]["threshold"]["value"] == 4.20     # recommend.py hysteresis rule
    cfg = st.dut_configs(built, temperature_c=25.0, np_cells=4)
    assert cfg["tier1"]["thresholds"][:2] == [4.30, 4.20]                      # the run uses the user's value


@pytest.mark.parametrize("name, inside, abnormal", [
    ("COV", "4.23", "4.2301"), ("COVS", "4.23", "4.2301"), ("CUV", "2.44", "2.4399"), ("CUV", "2.44", "2.43"),
    ("CUVS", "2.44", "2.4399"), ("OT", "57", "57.01"), ("OTS", "57.0", "57.01"), ("OCC", "16.30", "16.31"),
    ("OCCS", "16.30", "16.31"), ("OCD", "-34.92", "-34.93"), ("OCDS", "-34.92", "-34.93"), ("UT", "-20", "-20.1"),
])
def test_a_value_on_the_bound_is_inside_and_one_step_beyond_is_abnormal(name, inside, abnormal):
    tier = 1 if name in st.CHANNELS_T1 else 2
    a = st.resolve({name: inside}, temperature_c=25.0, np_cells=4)
    assert a.setting(name).inside is True and a.setting(name).status == "inside"
    assert st.envelope_checks(a, tier=tier) == []
    b = st.resolve({name: abnormal}, temperature_c=25.0, np_cells=4)
    s = b.setting(name)
    assert s.inside is False and s.abnormal and s.status == ABNORMAL_SETTING_EN
    rows = st.envelope_checks(b, tier=tier)
    assert [(r.check_id, r.verdict, r.measured["name"], r.measured["setting"]) for r in rows] == \
        [("CHK-SETTING-ENVELOPE", "FAIL", name, abnormal)]
    # the other pass has no row for it, except UT: the tier-2 pass runs with the tier-1 UT as well
    assert [r.measured["name"] for r in st.envelope_checks(b, tier=3 - tier)] == (["UT"] if name == "UT" else [])
    assert s.value == Decimal(abnormal) and s.value_text == abnormal               # never clamped or replaced


def test_an_abnormal_ut_has_a_row_in_both_passes_because_both_run_with_it(tmp_path):
    """D-20(4): every pass that runs with an abnormal setting carries its FAIL row. The tier-2 pass has no UT value of
    its own (interface v2), so it runs with the tier-1 UT: an abnormal UT gives a row in the tier-1 and the tier-2
    pass; the row of each pass names the UT row of that pass's effective set."""
    table = st.resolve({"UT": "-25", "OCDS": "-36"}, temperature_c=25.0, np_cells=4)
    one, two = st.envelope_checks(table, tier=1), st.envelope_checks(table, tier=2)
    assert [r.measured["name"] for r in one] == ["UT"]
    assert [r.measured["name"] for r in two] == ["OCDS", "UT"]                    # slot order: the UT slot is last
    assert [(slot, s.name) for slot, s in table.slot_settings(2)][-1] == ("UT", "UT")
    c1, c2 = one[0], two[1]
    assert c1.req_id == table.templates["tier1"]["UT"]["id"] and c2.req_id == table.templates["tier2"]["UT"]["id"]
    assert c2.measured == c1.measured == {"name": "UT", "tier": 1, "setting": "-25", "unit": "degC", "source": "user"}
    assert c2.expected == c1.expected and c2.expected["bound"] == ">= -20 °C"
    assert [s.name for s in table.abnormal_settings(2)] == ["OCDS", "UT"]
    assert [s.name for s in table.abnormal_settings()] == ["UT", "OCDS"]             # each field once, table order
    built = _build(table, tmp_path)
    assert st.settings_record(table, tier=2, reqsets=built)["abnormal"] == {"tier1": ["UT"], "tier2": ["OCDS", "UT"]}
    ut2 = load_requirement_set(built["tier2"]).by_id("REQ-UT-TRIP-01").data
    assert ut2["condition"]["threshold"]["value"] == -25.0 and ut2["recovery"]["condition"]["threshold"]["value"] == -20.0
    assert ut2["copied_from"] == {"reqset": table.set_id(1), "version": "0.0.1", "id": "REQ-UT-TRIP-01"}
    assert "reaction_budget" not in ut2 and ut2["status"] == "assumed"
    t1 = load_requirement_set(built["tier1"]).by_id("REQ-UT-TRIP-01").data
    assert t1["condition"]["threshold"] == ut2["condition"]["threshold"]           # the same checkable content
    for key in ("signal", "operator"):
        assert t1["recovery"]["condition"][key] == ut2["recovery"]["condition"][key]
    assert t1["recovery"]["condition"]["threshold"]["value"] == ut2["recovery"]["condition"]["threshold"]["value"]
    assert (t1["recovery"]["time_s"], t1["qualification"], t1["expected_outputs"]) == \
        (ut2["recovery"]["time_s"], ut2["qualification"], ut2["expected_outputs"])


def test_typed_values_are_used_verbatim_and_abnormal_changes_no_value(tmp_path):
    table = st.resolve({"COV": "4.2345", "OCD": " -30.5 "}, temperature_c=25.0, np_cells=4)
    cov = table.setting("COV")
    assert (cov.typed, cov.value, cov.recovery, cov.abnormal) == ("4.2345", Decimal("4.2345"), Decimal("4.1345"), True)
    assert table.setting("OCD").typed == "-30.5" and table.setting("OCD").inside is True
    built = _build(table, tmp_path)
    text = Path(built["tier1"]).read_text(encoding="utf-8")
    assert "value: 4.2345" in text and "value: 4.1345" in text and "entered as '4.2345'" in text
    cfg = st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier1"]
    assert cfg["thresholds"][:2] == [4.2345, 4.1345] and cfg["thresholds"][6] == -30.5
    row = next(r for r in st.table_rows(table) if r["channel"] == "COV")
    assert row["tier1_value"] == "4.2345" and row["tier1_source"] == "user" and row["status"] == ABNORMAL_SETTING_EN
    rec = st.settings_record(table, tier=1, reqsets=built)
    cov_row = next(r for r in rec["rows"] if r["name"] == "COV")
    assert (cov_row["typed"], cov_row["value"], cov_row["recovery"]) == ("4.2345", "4.2345", "4.1345")
    assert st.envelope_checks(table, tier=1)[0].measured["setting"] == "4.2345"


def test_the_typed_text_is_compared_in_decimal():
    # float cannot tell this value from the bound; the typed text can: it lies above 4.23 V, so it is abnormal
    assert float("4.2300000000000001") == 4.23
    assert st.resolve({"COV": "4.2300000000000001"}, temperature_c=25.0, np_cells=4).setting("COV").abnormal
    assert st.resolve({"COV": "4.230"}, temperature_c=25.0, np_cells=4).setting("COV").inside is True
    t = st.resolve({"COV": "4.24", "COVS": "4.25"}, temperature_c=25.0, np_cells=4)
    assert t.setting("COV").abnormal and t.setting("COVS").abnormal       # between bound and hazard limit, and on it
    # the bound lies exactly the D-03 margin (sensor error + rise allowance) below the hazard limit, in Decimal
    cov = t.setting("COV")
    assert cov.hazard_limit["value"] - cov.bound["value"] == Decimal("0.010") + Decimal("0.010")
    assert not (4.25 - 4.23 >= 0.010 + 0.010)                                 # what float would have said


def test_only_tier1_entries_still_apply_the_recommended_tier2(tmp_path):
    table = st.resolve({"COV": "4.15", "OCC": "10", "OT": "50"}, temperature_c=25.0, np_cells=4)
    assert all(table.setting(n).source == "recommended" for n in st.CHANNELS_T2)
    built = _build(table, tmp_path)
    assert built["tier2"] is not None and Path(built["tier2"]).resolve() == SAFETY.resolve()
    cfgs = st.dut_configs(built, temperature_c=25.0, np_cells=4)
    assert cfgs["tier2"] == {**cfgs["tier2"], "thresholds": derive_dut_config(
        load_requirement_set(SAFETY), temperature_c=25.0, np_cells=4)["thresholds"]}
    assert cfgs["tier1"]["thresholds"][:6] == [4.15, 4.05, 2.5, 2.7, 10.0, 1.0]
    assert st.settings_record(table, tier=2, reqsets=built)["label"] == DEV11_LABEL


def test_a_typed_tier2_value_builds_a_tier2_set(tmp_path):
    table = st.resolve({"COVS": "4.20"}, temperature_c=25.0, np_cells=4)
    built = _build(table, tmp_path)
    assert built["reused"] == {"tier1": True, "tier2": False}
    rs = load_requirement_set(built["tier2"])
    assert rs.id == f"REQSET-UI-T2-{table.sha256[:8].upper()}" and rs.version == "0.0.1"
    covs = rs.by_id("REQ-COVS-TRIP-01").data
    assert covs["condition"]["threshold"]["value"] == 4.20 and covs["condition"]["threshold"]["source"]["doc"] == \
        "setup table entry"
    # the recovery moves with the typed trip, 0.13 V below it as in the base row (team lead decision of 2026-11-10;
    # until then it stayed at the base row's 4.10 V)
    rthr = covs["recovery"]["condition"]["threshold"]
    assert rthr["value"] == 4.07 and Decimal("4.20") + _base_distance("REQ-COVS-TRIP-01") == Decimal("4.07")
    assert rthr["source"] == st.RECOVERY_SOURCE and "team lead decision of 2026-11-10" in rthr["derivation"]
    assert covs["reaction_budget"] == {"ticks": 4, "basis": "assumed"}
    assert rs.meta["derived_from"] == {"id": "REQSET-M50T-3S4P-SAFETY-V0", "version": "0.3.0", "sha256": _sha(SAFETY)}
    assert rs.meta["approvals"] == [] and {r.effective_status for r in rs.requirements} == {"assumed"}
    assert all(r.usable for r in rs.requirements)
    assert st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier2"]["thresholds"][:2] == [4.20, 4.07]


# ----------------------------------------------------------------------------------------------- recovery (F8b)
def test_typed_covs_cuvs_ots_move_their_recovery_and_no_longer_block_the_tier2_pass(tmp_path):
    """Team lead decision of 2026-11-10 (review finding F8b, D-20 open point 3): COVS 4.08 V, CUVS 2.75 V and OTS 45 degC
    lie inside the envelope but on the far side of the recovery rows the safety set fixes (4.10 V, 2.70 V, 50 degC),
    which made their rows unusable and stopped the tier-2 pass. Their recovery now moves with the trip at the distance
    of the recommended row (0.13 V below, 0.26 V above, 7 degC below): 3.95 V, 3.01 V and 38 degC. Every row is usable,
    the tier-2 pass is not blocked and adds its scenarios, and each moved recovery threshold names the rule and the
    decision."""
    table = st.resolve({"COVS": "4.08", "CUVS": "2.75", "OTS": "45"}, temperature_c=25.0, np_cells=4, ns=3)
    want = {"COVS": Decimal("3.95"), "CUVS": Decimal("3.01"), "OTS": Decimal("38")}
    assert {n: table.setting(n).recovery for n in want} == want
    for name in want:
        s = table.setting(name)
        assert (s.source, s.inside, s.abnormal, s.row_problem, s.usable_when) == ("user", True, False, None, None), name
        assert s.recovery == s.value + _base_distance(MOVING_T2[name]), name
    assert table.problems == [] and table.blocked(2) == {"tier": None, "generated": None, "tier_b": None}
    rows = {r["channel"]: r for r in st.table_rows(table)}
    assert all(rows[ch]["problem"] is None and rows[ch]["tier2_usable_when"] is None for ch in ("COV", "CUV", "OT"))
    prep = st.prepare(table, out_dir=tmp_path / "sets")
    built = prep["reqsets"]
    assert built["blocked"]["tier2"] is None and built["generated_blocked"]["tier2"] is None
    assert built["problems"]["tier2"] == [] and built["reused"] == {"tier1": True, "tier2": False}
    rs = load_requirement_set(built["tier2"])
    assert all(r.usable for r in rs.requirements)
    safety = _rows(_raw(SAFETY))
    for name, rid in MOVING_T2.items():
        rthr = rs.by_id(rid).data["recovery"]["condition"]["threshold"]
        assert Decimal(repr(rthr["value"])) == want[name], rid
        assert rthr["source"] == st.RECOVERY_SOURCE, rid
        assert f"the recovery keeps the distance of {rid} in REQSET-M50T-3S4P-SAFETY-V0 0.3.0" in rthr["derivation"]
        assert rthr["derivation"].endswith(st.RECOVERY_DECISION), rid
        # the base recovery's assumptions, then the one that says what the moved value rests on (review of
        # 2026-11-10: the bare 'A-OT-2' of the tier-1 hysteresis alone no longer describes a value 7 degC below the
        # trip)
        assert rthr["assumptions"][:-1] == safety[rid]["recovery"]["condition"]["threshold"]["assumptions"], rid
        assert rthr["assumptions"][-1] == MOVED_ASSUMPTION[rid], rid
        assert find_forbidden(rthr["assumptions"][-1]) == [] and not _tokens({"a": rthr["assumptions"]}), rid
    assert rs.by_id("REQ-OTS-TRIP-01").data["recovery"]["condition"]["threshold"]["assumptions"] == [
        "A-OT-2", MOVED_ASSUMPTION["REQ-OTS-TRIP-01"]]
    cfg = prep["dut_configs"]["tier2"]
    assert cfg["thresholds"][:4] == [4.08, 3.95, 2.75, 3.01] and cfg["thresholds"][8:10] == [45.0, 38.0]
    assert prep["dut_configs"]["reasons"]["tier2"] is None
    assert st.tier2_pass(table, built, selected_families=st.GENERATED_FAMILIES)["count"] == 174
    rec_rows = {r["name"]: r for r in prep["records"]["tier2"]["rows"]}       # decimal strings in the record
    assert [rec_rows[n]["recovery"] for n in ("COVS", "CUVS", "OTS")] == ["3.95", "3.01", "38.0"]


def test_typing_the_recommended_tier2_value_gives_the_row_of_a_blank_field(tmp_path):
    """Team lead decision of 2026-11-10: typing the recommended value gives the same row as a blank field. Both tables
    build a tier-2 set (a typed OCDS makes them); the rows of the typed 4.23 V / 2.44 V / 57 degC differ from the
    blank-field rows only in the record of the typed trip itself (D-20 item 2: its threshold names the setup-table entry
    as its source), never in a checkable value: the same trip and recovery, the recovery threshold object of the
    committed row, the same DUT configuration and the same generated scenarios (ids and sha256)."""
    blank = st.resolve({"OCDS": "-30"}, temperature_c=25.0, np_cells=4)
    typed = st.resolve({"OCDS": "-30", "COVS": "4.23", "CUVS": "2.44", "OTS": "57"}, temperature_c=25.0, np_cells=4)
    bb, bt = _build(blank, tmp_path, "blank"), _build(typed, tmp_path, "typed")
    rb, rt = load_requirement_set(bb["tier2"]), load_requirement_set(bt["tier2"])
    safety = _rows(_raw(SAFETY))
    provenance = {("condition", "threshold", k) for k in ("source", "derivation", "assumptions")}
    for name, rid in MOVING_T2.items():
        t, b = typed.setting(name), blank.setting(name)
        assert (t.source, b.source) == ("user", "recommended") and (t.value, t.recovery) == (b.value, b.recovery)
        assert t.usable_when is None and b.usable_when is None
        paths = _diff(rb.raw_items[rid], rt.raw_items[rid])
        assert paths and {p[:3] for p in paths} <= provenance, (rid, paths)
        assert rt.raw_items[rid]["condition"]["threshold"]["source"]["doc"] == "setup table entry"
        assert rb.raw_items[rid]["recovery"] == rt.raw_items[rid]["recovery"] == safety[rid]["recovery"], rid
    cfg_b = st.dut_configs(bb, temperature_c=25.0, np_cells=4)["tier2"]
    cfg_t = st.dut_configs(bt, temperature_c=25.0, np_cells=4)["tier2"]
    assert canonical_config_sha256(cfg_b) == canonical_config_sha256(cfg_t)
    gen_b = st.generated_specs(bb["tier2"], temperature_c=25.0, np_cells=4, families=st.GENERATED_FAMILIES)
    gen_t = st.generated_specs(bt["tier2"], temperature_c=25.0, np_cells=4, families=st.GENERATED_FAMILIES)
    assert len(gen_b) == 174 and [(s.id, s.sha256()) for s in gen_b] == [(s.id, s.sha256()) for s in gen_t]


def test_the_recovery_distance_is_read_from_the_loaded_base_row_and_added_exactly(tmp_path):
    """The distance is the base row's own (its recovery minus its trip), never a number written in the code: on a copy
    of the safety set whose COVS recovery is 4.00 V and OTS recovery 52 degC, a typed COVS 4.20 V recovers at 3.97 V and
    a typed OTS 45 degC at 40 degC, and a blank field keeps the copy's recovery. The addition is exact in Decimal on the
    typed text, also beyond the 28 digits of the default context."""
    doc = _raw(SAFETY)
    doc["reqset"]["approvals"] = []
    for r in doc["requirements"]:
        if r.get("status") == "approved":
            r["status"] = "assumed"
        if r["id"] == "REQ-COVS-TRIP-01":
            r["recovery"]["condition"]["threshold"]["value"] = 4.00
        if r["id"] == "REQ-OTS-TRIP-01":
            r["recovery"]["condition"]["threshold"]["value"] = 52.0
    path = tmp_path / "base" / "REQSET-M50T-3S4P-SAFETY-V0-COPY.yaml"
    path.parent.mkdir(parents=True)
    path.write_bytes(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True).encode("utf-8"))
    table = st.resolve({"COVS": "4.20", "OTS": "45"}, temperature_c=25.0, np_cells=4, base_tier2=path)
    assert (table.setting("COVS").recovery, table.setting("OTS").recovery) == (Decimal("3.97"), Decimal("40"))
    rs = load_requirement_set(_build(table, tmp_path)["tier2"])
    covs = rs.by_id("REQ-COVS-TRIP-01").data["recovery"]["condition"]["threshold"]
    assert covs["value"] == 3.97 and covs["derivation"].startswith("trip 4.20 V - 0.23 V = 3.97 V: ")
    assert "(trip 4.23 V, recovery 4.00 V)" in covs["derivation"]
    assert rs.by_id("REQ-OTS-TRIP-01").data["recovery"]["condition"]["threshold"]["value"] == 40.0
    assert st.resolve({}, temperature_c=25.0, np_cells=4, base_tier2=path).setting("COVS").recovery == Decimal("4.00")
    many = st.resolve({"COVS": "4.2300000000000000000000000000001"}, temperature_c=25.0, np_cells=4).setting("COVS")
    assert str(many.recovery) == "4.1000000000000000000000000000001"          # 31 digits typed, 31 kept


@pytest.mark.parametrize("name, typed, recovery", [
    ("COVS", "0E-999999999999999999", "-0.13"), ("OTS", "0E-999999999999999999", "-7"), ("CUVS", "-0E-1000000", "0.26"),
    ("OTS", "0E-2000000", "-7"), ("OTS", "-0E-2000000", "-7"), ("COV", "0E-999999999999999999", "-0.1"),
    ("UT", "-0E-1000000", "5"),
])
def test_a_typed_zero_with_any_exponent_gives_a_short_exact_recovery_and_no_exception(name, typed, recovery, tmp_path):
    """Review of 2026-11-10: a zero passes the entry check whatever its exponent (magnitude 0), and that exponent
    carries no digit, so it no longer sets the precision of the recovery (_exact_sum): resolve() raises no precision
    error and builds no recovery of a million digits (whose display as a temperature would take hours); the recovery
    is exact and at most 28 digits long, in tier 2 as in tier 1, whose recovery is now added the same way."""
    table = st.resolve({name: typed}, temperature_c=25.0, np_cells=4)
    s = table.setting(name)
    assert (s.value, s.value_text, s.source) == (Decimal(0), typed, "user") and s.recovery == Decimal(recovery)
    assert len(s.recovery.as_tuple().digits) <= 28 and len(st.num_text(s.recovery)) <= 32, st.num_text(s.recovery)[:60]
    assert len(json.dumps(table.to_dict())) < 100_000
    built = _build(table, tmp_path)
    path = built[f"tier{s.tier}"]
    assert path is not None and Path(path).stat().st_size < 100_000
    rthr = load_requirement_set(path).by_id(s.req_id).data["recovery"]["condition"]["threshold"]
    assert rthr["value"] == float(recovery)


def test_a_recovery_keeps_the_places_of_the_typed_text_and_every_typed_digit_in_both_tiers():
    """The recovery is the resolved trip plus the distance of the base row (tier 2) or recommend.py's hysteresis (tier
    1), added exactly in Decimal (review of 2026-11-10): it keeps the places of the typed text, a typed zero included
    ('0.000' gives -0.130 V, as before), and in both tiers every digit of a text longer than the 28 digits of the
    default context, which the tier-1 recovery used to round (4.150...001 V recovered at 4.050000000000000000000000000
    V). The settings record carries the same decimal string."""
    cases = {("COVS", "0.000"): "-0.130", ("OTS", "0.00"): "-7.00", ("COVS", "4.150"): "4.020",
             ("CUVS", "2.5000"): "2.7600", ("UT", "0.00"): "5.00", ("COV", "4.150"): "4.050", ("OT", "45.0"): "40.0",
             ("CUV", "2.50"): "2.70",
             ("COV", "4.150000000000000000000000000000000000001"): "4.050000000000000000000000000000000000001",
             ("OT", "45.0000000000000000000000000000000000000001"): "40.0000000000000000000000000000000000000001",
             ("CUV", "2.5000000000000000000000000000000000000001"): "2.7000000000000000000000000000000000000001",
             ("UT", "-10.000000000000000000000000000000000000001"): "-5.000000000000000000000000000000000000001",
             ("OTS", "45.0000000000000000000000000000000000000001"): "38.0000000000000000000000000000000000000001"}
    for (name, typed), want in cases.items():
        table = st.resolve({name: typed}, temperature_c=25.0, np_cells=4)
        s = table.setting(name)
        assert str(s.recovery) == want, (name, typed, str(s.recovery))
        row = next(r for r in st.settings_record(table, tier=s.tier)["rows"] if r["name"] == name)
        assert row["recovery"] == want, (name, typed, row["recovery"])


def test_the_temperature_display_is_linear_in_the_digits_of_a_value(tmp_path):
    """Review of 2026-11-10: the shortest form of a temperature drops its trailing zeros in one slice, so a value with
    200 000 places displays at once (dropping one zero per pass took about a minute for it); the forms themselves
    are unchanged. End to end, an OTS typed with 100 000 places shows its moved recovery as 38 °C."""
    import time

    long = Decimal("-7." + "0" * 200_000)
    t0 = time.perf_counter()
    assert st._disp(long, "degC") == "-7"
    assert time.perf_counter() - t0 < 5.0
    assert [st._disp(Decimal(x), u) for x, u in (("4.2", "V"), ("16.3000", "A"), ("-20.50", "degC"), ("0.000", "degC"),
                                                 ("100", "degC"), ("57.0", "degC"), ("-0.0", "degC"))] == \
        ["4.20", "16.3000", "-20.5", "0", "100", "57", "0"]
    table = st.resolve({"OTS": "45." + "0" * 100_000}, temperature_c=25.0, np_cells=4)
    assert table.setting("OTS").recovery == Decimal(38) and table.problems == []
    rs = load_requirement_set(_build(table, tmp_path)["tier2"])
    derivation = rs.by_id("REQ-OTS-TRIP-01").data["recovery"]["condition"]["threshold"]["derivation"]
    assert " - 7 °C = 38 °C: the recovery keeps the distance of REQ-OTS-TRIP-01" in derivation


def test_the_tier2_recovery_currents_stay_fixed_whatever_the_typed_trip(tmp_path):
    """OCCS and OCDS keep the recovery rows of the safety set (1.00 A, -1.00 A), as tier 1 keeps OCC and OCD (team lead
    decision of 2026-11-10): a built row carries its base row's recovery threshold unchanged, inside and outside the
    envelope, and a trip of a magnitude of 1.00 A or less still blocks the tier-2 pass before the run."""
    table = st.resolve({"OCCS": "20", "OCDS": "-1.01"}, temperature_c=25.0, np_cells=4)
    assert table.setting("OCCS").abnormal and table.setting("OCDS").inside is True
    rs = load_requirement_set(_build(table, tmp_path)["tier2"])
    safety = _rows(_raw(SAFETY))
    for name, rid in (("OCCS", "REQ-OCCS-TRIP-01"), ("OCDS", "REQ-OCDS-TRIP-01")):
        s = table.setting(name)
        assert s.recovery == Decimal(repr(safety[rid]["recovery"]["condition"]["threshold"]["value"])), name
        assert s.usable_when["value"] == s.recovery and s.row_problem is None, name
        assert rs.raw_items[rid]["recovery"] == safety[rid]["recovery"] and rs.by_id(rid).usable, name
    for name, typed in (("OCCS", "1.00"), ("OCCS", "0.5"), ("OCDS", "-1.00"), ("OCDS", "-0.5")):
        t = st.resolve({name: typed}, temperature_c=25.0, np_cells=4)
        assert "unusable (REQ_INVALID)" in (t.blocked(2)["tier"] or ""), (name, typed)
        assert t.blocked(1)["tier"] is None, (name, typed)


def test_tier1_recoveries_follow_recommend_py_as_before(tmp_path):
    """The tier-2 rule changes nothing in tier 1: the recovery of COV, CUV, OT and UT follows the typed trip by
    recommend.py's hysteresis (only the value of the base row's recovery threshold changes; its source and derivation
    stay V0's) and the recovery currents of OCC and OCD stay fixed, with their usable range."""
    table = st.resolve({"COV": "4.15", "CUV": "2.60", "OT": "50", "UT": "-10", "OCC": "10", "OCD": "-20"},
                       temperature_c=25.0, np_cells=4)
    want = {"COV": "4.05", "CUV": "2.80", "OT": "45", "UT": "-5", "OCC": "1", "OCD": "-1"}
    assert {n: table.setting(n).recovery for n in want} == {n: Decimal(v) for n, v in want.items()}
    assert [n for n in want if table.setting(n).usable_when] == ["OCC", "OCD"] and table.problems == []
    built = _build(table, tmp_path)
    v0 = _rows(_raw(V0))
    rs = load_requirement_set(built["tier1"])
    for slot, s in table.slot_settings(1):
        new = rs.raw_items[s.req_id]["recovery"]["condition"]["threshold"]
        old = v0[s.req_id]["recovery"]["condition"]["threshold"]
        assert {k: v for k, v in new.items() if k != "value"} == {k: v for k, v in old.items() if k != "value"}, slot
        assert Decimal(repr(new["value"])) == s.recovery, slot
    assert st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier1"]["thresholds"] == \
        [4.15, 4.05, 2.6, 2.8, 10.0, 1.0, -20.0, -1.0, 50.0, 45.0, -10.0, -5.0]


def test_an_abnormal_tier2_setting_runs_with_its_value_and_a_recovery_that_follows_it(tmp_path):
    """D-20 item 4 with the moved recovery: COVS 4.30 V, CUVS 2.30 V and OTS 60 degC lie outside the envelope; each gets
    its CHK-SETTING-ENVELOPE FAIL row, and the tier-2 pass still runs with the typed value and the recovery that
    follows it (4.17 V, 2.56 V, 53 degC)."""
    table = st.resolve({"COVS": "4.30", "CUVS": "2.30", "OTS": "60"}, temperature_c=25.0, np_cells=4)
    for name, rec in (("COVS", "4.17"), ("CUVS", "2.56"), ("OTS", "53")):
        s = table.setting(name)
        assert (s.abnormal, s.status, s.recovery, s.row_problem) == (True, ABNORMAL_SETTING_EN, Decimal(rec), None), name
    rows = st.envelope_checks(table, tier=2)
    assert [(r.measured["name"], r.measured["setting"], r.verdict, r.reason_code, r.reason) for r in rows] == \
        [(n, v, "FAIL", "SETTING_OUTSIDE_ENVELOPE", SETTING_ENVELOPE_REASON)
         for n, v in (("COVS", "4.30"), ("CUVS", "2.30"), ("OTS", "60"))]
    assert st.envelope_checks(table, tier=1) == []
    built = _build(table, tmp_path)
    assert built["blocked"]["tier2"] is None and built["generated_blocked"]["tier2"] is None
    rs = load_requirement_set(built["tier2"])
    assert all(rs.by_id(rid).usable for rid in MOVING_T2.values())
    cfg = st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier2"]
    assert cfg["thresholds"][:4] == [4.30, 4.17, 2.30, 2.56] and cfg["thresholds"][8:10] == [60.0, 53.0]


@needs_v2
def test_a_typed_covs_of_4_15_puts_its_recovery_4_02_into_the_tier2_pass_end_to_end(tmp_path):
    """F8b end to end through the Python API path of the gate-2 D-20 cases (resolve, prepare, tier2_pass / tier2_specs,
    run_suite with the native v2 DLL): a typed COVS of 4.15 V builds REQ-COVS-TRIP-01 with the recovery 4.02 V (the
    0.13 V of the recommended row; the old fixed rule gave 4.10 V), which the DUT configuration of the tier-2 pass and
    its generated scenarios carry. The native DUT configured from the built set gives the counts of the committed
    safety set (166 PASS / 8 designed INCONCLUSIVE); a DUT that kept 4.10 V is judged against the set's 4.02 V and FAILs
    the two recovery scenarios in which it recovers early."""
    from bms_core.evidence import suite as su
    from bms_core.harness_a import DutConfig

    table = st.resolve({"COVS": "4.15"}, temperature_c=25.0, np_cells=4, ns=3)
    covs = table.setting("COVS")
    assert (covs.value_text, covs.recovery, covs.source, covs.abnormal) == ("4.15", Decimal("4.02"), "user", False)
    prep = st.prepare(table, out_dir=tmp_path / "sets")
    built = prep["reqsets"]
    assert built["reused"] == {"tier1": True, "tier2": False} and built["blocked"] == {"tier1": None, "tier2": None}
    assert built["generated_blocked"] == {"tier1": None, "tier2": None}
    rs2 = load_requirement_set(built["tier2"])
    row = rs2.by_id("REQ-COVS-TRIP-01")
    assert row.usable and row.data["condition"]["threshold"]["value"] == 4.15
    rthr = row.data["recovery"]["condition"]["threshold"]
    assert rthr["value"] == 4.02 and rthr["source"] == st.RECOVERY_SOURCE
    assert rthr["derivation"] == ("trip 4.15 V - 0.13 V = 4.02 V: the recovery keeps the distance of REQ-COVS-TRIP-01 "
                                  "in REQSET-M50T-3S4P-SAFETY-V0 0.3.0 (trip 4.23 V, recovery 4.10 V), as tier 1 keeps "
                                  "its hysteresis; team lead decision of 2026-11-10 (D-20 open point 3)")
    # the DUT configuration of the tier-2 pass
    cfg = prep["dut_configs"]["tier2"]
    assert cfg["thresholds"][:2] == [4.15, 4.02] and prep["dut_configs"]["reasons"]["tier2"] is None
    # the generated scenarios of the pass: the recovery scenarios resolve their recovery values against 4.02 V, the
    # combined UT + COV scenario holds the value one float32 step inside it, the sensor offsets use the 0.13 V band
    plan = st.tier2_pass(table, built, selected_families=st.GENERATED_FAMILIES)
    assert plan["blocked"] is None and plan["count"] == 174 and plan["reqset"]["id"] == table.set_id(2)
    specs = st.tier2_specs(built["tier2"], temperature_c=25.0, np_cells=4, families=plan["families"])
    assert [s.id for s in specs] == plan["scenarios"]
    views = {r.id: oracle_view(r) for r in rs2.requirements}
    by_id = {s.id: s for s in specs}
    f32 = np.float32
    assert float(f32(4.02)) in realise_tier_a(by_id["SCN-COV-REC-AT-01"], views)[:, 0].tolist()
    assert float(np.nextafter(f32(4.02), f32(np.inf))) in \
        realise_tier_a(by_id["SCN-COV-REC-JUSTBEYOND-01"], views)[:, 0].tolist()
    assert by_id["SCN-COMB-UT-COV-01"].segments[-1].values["max_group_voltage_v"] == \
        float(np.nextafter(f32(4.02), f32(-np.inf)))
    assert by_id["SCN-COV-SENS-OFFSETMINTO-01"].faults[0].value == (4.15 - 4.02) / 2
    # the native DUT configured from the built set
    sr = su.run_suite(specs, rs2, DutConfig.from_flat(cfg["thresholds"], cfg["delays"]), DEFAULT_DLL_V2,
                      out=tmp_path / "suite" / "suite_result.json", conditions=dict(COND),
                      setting_checks=prep["checks"]["tier2"], settings=prep["records"]["tier2"],
                      provenance=st.provenance(table), tier="A")
    assert sr.counts == {"PASS": 166, "INCONCLUSIVE": 8} and sr.reqset_id == table.set_id(2)
    assert sr.profile == {"role": st.ROLE[2], "label": DEV11_LABEL}
    rec = [r for r in sr.results if r.scenario_id.startswith("SCN-COV-REC-")]
    assert len(rec) == 7 and all(r.verdict == "PASS" for r in rec)
    # a DUT that kept the old fixed recovery is judged against the built set's 4.02 V, never against its own data
    old = list(cfg["thresholds"])
    old[1] = 4.10
    stale = su.run_suite(specs, rs2, DutConfig.from_flat(old, cfg["delays"]), DEFAULT_DLL_V2, conditions=dict(COND))
    fails = [r for r in stale.results if r.verdict == "FAIL"]
    assert sorted(r.scenario_id for r in fails) == ["SCN-COV-REC-INTERRUPT-01", "SCN-COV-REC-JUSTBEYOND-01"]
    assert all("EARLY_RECOVERY" in r.reason_codes and r.verifies == ["REQ-COVS-TRIP-01"] for r in fails)


# ----------------------------------------------------------------------------------------------- other Np and temperatures
def test_np3_blanks_take_the_recommended_values_and_build_usable_sets(tmp_path):
    table = st.resolve({}, temperature_c=25.0, np_cells=3)
    assert (table.setting("OCC").value, table.setting("OCD").value) == (Decimal("9.17"), Decimal("-19.64"))
    assert (table.setting("OCCS").value, table.setting("OCDS").value) == (Decimal("12.22"), Decimal("-26.19"))
    assert table.problems == [] and table.reuse == {"tier1": False, "tier2": False}
    built = _build(table, tmp_path)
    assert built["blocked"] == {"tier1": None, "tier2": None}
    for tier, base in ((1, V0), (2, SAFETY)):
        rs = load_requirement_set(built[f"tier{tier}"])
        base_status = {r["id"]: r.get("status") for r in _raw(base)["requirements"]}
        for r in rs.requirements:
            assert r.usable or base_status[r.id] == "undefined", (r.id, r.problems)
            assert r.data["status"] in ("assumed", "undefined")
        for r in rs.trips():
            assert r.data["applicability"]["temperature_c"] == {"min": 25.0, "max": 25.0}
            assert r.data["applicability"]["np"] == {"min": 3, "max": 3}
        assert len(rs.trips()) == 6
    t2 = load_requirement_set(built["tier2"])
    assert t2.by_id("REQ-OCCS-TRIP-01").data["condition"]["threshold"]["derivation"].startswith(
        "1.2 x Np(3) x 3.395 A = 12.222 A, rounded half-up to 12.22 A")
    cfg = st.dut_configs(built, temperature_c=25.0, np_cells=3)
    assert cfg["tier1"]["thresholds"][4:8] == [9.17, 1.0, -19.64, -1.0]
    assert cfg["tier2"]["thresholds"][4:8] == [12.22, 1.0, -26.19, -1.0]


@pytest.mark.parametrize("base_tier2, concept", [
    (SAFETY, CONCEPT),                                                           # the machine files (approved, hash-bound)
    (APPLIED / SAFETY.name, APPLIED / CONCEPT.name),                             # the approvals-applied fixture
    (PENDING / SAFETY.name, PENDING / CONCEPT.name),                             # the approval-pending fixture
])
def test_built_tier2_sets_approve_nothing_and_stay_usable_on_any_base(base_tier2, concept, tmp_path):
    base = load_requirement_set(base_tier2)
    assert all(r.usable for r in base.requirements)
    for entries, np_cells in (({}, 3), ({"COVS": "4.20"}, 4), ({"COVS": "4.20", "OCDS": "-40"}, 3)):
        table = st.resolve(entries, temperature_c=25.0, np_cells=np_cells, concept_path=concept, base_tier2=base_tier2)
        built = _build(table, tmp_path, f"np{np_cells}-{len(entries)}")
        rs = load_requirement_set(built["tier2"])
        assert rs.meta["approvals"] == [] and rs.meta["derived_from"]["sha256"] == base.sha256
        assert all(r.usable and r.effective_status == "assumed" and r.data["status"] == "assumed"
                   for r in rs.requirements), [(r.id, r.problems) for r in rs.requirements if not r.usable]
        assert st.dut_configs(built, temperature_c=25.0, np_cells=np_cells)["tier2"] is not None


def test_built_tier1_sets_approve_nothing_on_a_base_with_hash_bound_approvals(tmp_path):
    base_path = _approved_copy(V0, tmp_path / "base" / "REQSET-M50T-3S4P-V0-APPROVED.yaml")
    base = load_requirement_set(base_path)
    assert {r.effective_status for r in base.requirements if r.usable} == {"approved"}
    assert all(r.approval and r.approval["binding"] == "content_sha256" for r in base.requirements if r.usable)
    for entries, np_cells in (({}, 3), ({"COV": "4.15"}, 4)):
        table = st.resolve(entries, temperature_c=25.0, np_cells=np_cells, base_tier1=base_path)
        built = _build(table, tmp_path, f"t1-{np_cells}")
        rs = load_requirement_set(built["tier1"])
        assert rs.meta["approvals"] == []
        for r in rs.requirements:
            if r.id == "REQ-FS-AFTER-01":                                       # undefined in V0, and stays so
                assert r.data["status"] == "undefined" and not r.usable
            else:
                assert r.usable and r.data["status"] == "assumed", (r.id, r.problems)
        assert st.dut_configs(built, temperature_c=25.0, np_cells=np_cells)["tier1"] is not None


def test_no_recommendation_blocks_only_that_tier(tmp_path):
    table = st.resolve({}, temperature_c=-5.0, np_cells=4)
    occ = table.setting("OCC")
    assert (occ.value, occ.source, occ.recommended) == (None, "none", None)
    assert occ.why_none == "no recommended value at -5 °C; enter a value"
    assert table.blocked(1)["tier"] == "OCC: no recommended value at -5 °C; enter a value"
    assert table.blocked(2) == {"tier": None, "generated": None, "tier_b": None}
    built = _build(table, tmp_path)
    assert built["tier1"] is None and built["blocked"]["tier1"] and built["tier2"] is not None
    cfgs = st.dut_configs(built, temperature_c=-5.0, np_cells=4)
    assert cfgs["tier1"] is None and "no recommended value" in cfgs["reasons"]["tier1"] and cfgs["tier2"] is not None
    # typing the value unblocks the tier: the base has no OCC row for -5 degC, so the nearest region gives the row's form
    typed = st.resolve({"OCC": "5"}, temperature_c=-5.0, np_cells=4)
    assert typed.blocked(1)["tier"] is None and typed.setting("OCC").template_how == "nearest"
    b2 = _build(typed, tmp_path, "typed")
    rs = load_requirement_set(b2["tier1"])
    occ_row = rs.by_id(typed.setting("OCC").req_id).data
    assert occ_row["title"] == "Charge over-current trip (setup table, -5 °C)"
    assert "nearest region" in occ_row["rationale"] and "at -5 °C and Np 4" in occ_row["rationale"]
    assert st.dut_configs(b2, temperature_c=-5.0, np_cells=4)["tier1"]["thresholds"][4] == 5.0


# ----------------------------------------------------------------------------------------------- critique C1
def test_ot_24_blocks_the_generated_families_and_the_closed_loop_of_tier1(tmp_path):
    table = st.resolve({"OT": "24"}, temperature_c=25.0, np_cells=4)
    ot = table.setting("OT")
    assert ot.value == Decimal("24") and not ot.abnormal and ot.status == "inside"   # inside the envelope, kept
    b = table.blocked(1)
    assert b["tier"] is None
    assert b["generated"] == ("OT 24 °C: the generated scenarios hold temperature_c at 25 °C; with this value every "
                              "scenario trips OT")
    assert b["tier_b"] == "OT 24 °C: the closed-loop runs hold the pack at 25 °C; with this value every closed-loop run trips OT"
    assert table.blocked(2) == {"tier": None, "generated": None, "tier_b": None}
    built = _build(table, tmp_path)
    assert built["blocked"]["tier1"] is None and built["generated_blocked"]["tier1"] == b["generated"]
    assert built["tier_b_blocked"]["tier1"] == b["tier_b"]
    assert st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier1"]["thresholds"][8:10] == [24.0, 19.0]


def test_cov_36_blocks_the_generated_families_of_tier1_only(tmp_path):
    table = st.resolve({"COV": "3.6"}, temperature_c=25.0, np_cells=4)
    assert table.setting("COV").value == Decimal("3.6") and not table.setting("COV").abnormal
    assert table.blocked(1) == {"tier": None, "tier_b": None, "generated": (
        "COV 3.6 V: the generated scenarios hold max_group_voltage_v at 3.70 V; with this value every scenario trips COV")}
    assert table.blocked(2)["generated"] is None
    assert _build(table, tmp_path)["generated_blocked"] == {"tier1": table.blocked(1)["generated"], "tier2": None}


def test_nominal_between_trip_and_recovery_and_the_ut_slot_block_their_tiers():
    between = st.resolve({"COV": "3.75", "OT": "28"}, temperature_c=25.0, np_cells=4)
    kinds = {(p["name"], p["kind"]) for p in between.problems}
    assert kinds == {("COV", "nominal_between"), ("OT", "nominal_between")}
    assert "a tripped COV never recovers there" in between.blocked(1)["generated"]
    assert between.blocked(1)["tier_b"] is None                       # 28 degC does not trip at a 25 degC pack
    # tier 2 as well, now that its COVS / OTS recovery follows the trip (team lead decision of 2026-11-10): the values
    # that used to make the row unusable leave the nominal input between trip and recovery, which blocks the generated
    # families of the tier-2 pass and nothing else
    between2 = st.resolve({"COVS": "3.75", "OTS": "28"}, temperature_c=25.0, np_cells=4)
    assert {(p["name"], p["kind"]) for p in between2.problems} == {("COVS", "nominal_between"), ("OTS", "nominal_between")}
    assert between2.blocked(2)["tier"] is None and between2.blocked(2)["tier_b"] is None
    assert "COVS 3.75 V: the generated scenarios hold max_group_voltage_v at 3.70 V, between the trip value and the " \
           "recovery value 3.62 V; with this value a tripped COV never recovers there" in between2.blocked(2)["generated"]
    assert between2.blocked(1) == {"tier": None, "generated": None, "tier_b": None}
    ut = st.resolve({"UT": "30"}, temperature_c=25.0, np_cells=4)   # the UT slot of tier 2 carries the tier-1 UT
    for tier in (1, 2):
        assert "every scenario trips UT" in ut.blocked(tier)["generated"]
        assert "every closed-loop run trips UT" in ut.blocked(tier)["tier_b"]
    # the pack itself above OT 55 / OTS 57 (recommend.py has no current value at 60 degC: typed here)
    hot = st.resolve({"OCC": "10", "OCD": "-20"}, temperature_c=60.0, np_cells=4)
    assert hot.blocked(1)["generated"] is None and hot.blocked(1)["tier"] is None
    assert hot.blocked(1)["tier_b"] == ("OT 55 °C: the closed-loop runs hold the pack at 60 °C; with this value every "
                                        "closed-loop run trips OT")
    assert hot.blocked(2)["tier_b"].startswith("OTS 57 °C: the closed-loop runs hold the pack at 60 °C")
    assert st.resolve({}, temperature_c=60.0, np_cells=4).blocked(1)["tier"] == (
        "OCC: no recommended value at 60 °C; enter a value; OCD: no recommended value at 60 °C; enter a value")


# ----------------------------------------------------------------------------------------------- effective sets
ALLOWED_TRIP = (("condition", "threshold", "value"), ("condition", "threshold", "source"),
                ("condition", "threshold", "derivation"), ("condition", "threshold", "assumptions"),
                ("recovery", "condition", "threshold", "value"), ("applicability", "temperature_c"),
                ("applicability", "np"), ("status",))


def _allowed(path, prefixes) -> bool:
    return any(path[:len(p)] == p for p in prefixes)


@pytest.mark.parametrize("entries, np_cells, base, tier", [
    ({"COV": "4.30", "OT": "50"}, 3, V0, 1),
    ({"UT": "-25", "OCDS": "-30", "CUVS": "2.5"}, 4, SAFETY, 2),
    ({"COVS": "4.08", "OTS": "45", "OCCS": "14"}, 3, SAFETY, 2),
    ({}, 5, SAFETY, 2),
])
def test_a_built_set_differs_from_its_base_only_where_the_overlay_rules_say(entries, np_cells, base, tier, tmp_path):
    table = st.resolve(entries, temperature_c=25.0, np_cells=np_cells)
    built = _build(table, tmp_path)
    new, old = _raw(built[f"tier{tier}"]), _raw(base)
    assert {p[0] for p in _diff(new["reqset"], old["reqset"])} <= {"id", "version", "note", "derived_from", "approvals"}
    new_rows, old_rows = _rows(new), _rows(old)
    kept = {(tpl or {}).get("id") for tpl in table.templates[f"tier{tier}"].values()}
    dropped = set(old_rows) - set(new_rows)
    assert dropped == {rid for rid, r in old_rows.items() if r["kind"] == "trip" and rid not in kept}
    assert [rid for rid in old_rows if rid in new_rows] == list(new_rows)          # same ids, same order
    for rid, row in new_rows.items():
        paths = _diff(row, old_rows[rid])
        if row["kind"] == "trip":
            prefixes = ALLOWED_TRIP + ((("copied_from",),) if rid == "REQ-UT-TRIP-01" and tier == 2 else ())
            # a tier-2 COVS / CUVS / OTS recovery that moves with its trip names the rule and the decision (team lead
            # decision of 2026-11-10); every other recovery keeps the provenance of its base row (tier 1 unchanged)
            moving = tier == 2 and rid in MOVING_T2.values()
            if moving:
                prefixes += RECOVERY_PROVENANCE
            assert all(_allowed(p, prefixes) for p in paths), (rid, paths)
            moved = ("recovery", "condition", "threshold", "value") in paths
            assert any(_allowed(p, RECOVERY_PROVENANCE) for p in paths) == (moving and moved), (rid, paths)
        else:
            assert all(p == ("status",) for p in paths), (rid, paths)
            assert content_sha256(row) == content_sha256(old_rows[rid]), rid      # outcome, FET, fail-safe, actuator
            assert row["kind"] in NON_TRIP_KINDS


@pytest.mark.parametrize("entries", [{"COV": "4.40", "CUV": "1.9", "COVS": "4.30", "CUVS": "2.0"}, {"COV": "3.9"}])
def test_built_sets_keep_the_hazard_rows_whatever_the_thresholds(entries, tmp_path):
    table = st.resolve(entries, temperature_c=25.0, np_cells=4)
    built = _build(table, tmp_path)
    for tier, base in ((1, V0), (2, SAFETY)):
        rs = load_requirement_set(built[f"tier{tier}"])
        for rid, value in (("REQ-COV-SAFE-01", 4.25), ("REQ-CUV-SAFE-01", 2.00)):
            row = rs.by_id(rid).data
            assert row["bound"]["value"] == value and row["applicability"] == {"tiers": ["B"]}
            assert content_sha256(rs.raw_items[rid]) == content_sha256(_rows(_raw(base))[rid])
    assert table.setting("COV").hazard_limit["check"] == "REQ-COV-SAFE-01 (Tier B, plant-gated)"
    assert table.setting("CUVS").hazard_limit["check"] == "REQ-CUV-SAFE-01 (Tier B, plant-gated)"
    assert st.settings_record(table, tier=1, reqsets=built)["hazard_checks"] == ["REQ-COV-SAFE-01", "REQ-CUV-SAFE-01"]
    for name in ("OT", "OTS", "UT", "UTC", "OCC", "OCCS", "OCD", "OCDS"):
        h = table.setting(name).hazard_limit
        assert h["check"] == "no SIL check" and h["note"].startswith("no SIL check: "), name


def test_built_sets_carry_no_classification_text_beyond_their_base_rows(tmp_path):
    for entries, np_cells, t in (({"COV": "4.30", "UT": "-25"}, 3, 25.0), ({"OCC": "5"}, 4, -5.0), ({}, 3, 25.0),
                                 ({"COVS": "4.08", "CUVS": "2.75", "OTS": "45"}, 4, 25.0)):    # moved recoveries
        table = st.resolve(entries, temperature_c=t, np_cells=np_cells)
        built = _build(table, tmp_path, f"{np_cells}-{t}-{len(entries)}")
        for tier, base_path in ((1, V0), (2, SAFETY)):
            if built[f"tier{tier}"] is None or built["reused"][f"tier{tier}"]:
                continue
            base = load_requirement_set(base_path)
            for r in load_requirement_set(built[f"tier{tier}"]).requirements:
                found = _tokens(oracle_view(r))
                assert found <= _tokens(oracle_view(base.by_id(r.id))), (tier, r.id, found)
                if tier == 2:
                    assert not found, (r.id, found)
    # the only inherited ones: the rationale texts of four V0 rows (frozen by D-15)
    v0 = load_requirement_set(V0)
    assert {r.id for r in v0.requirements if _tokens(oracle_view(r))} == \
        {"REQ-OT-TRIP-01", "REQ-UT-TRIP-01", "REQ-FS-INPUT-01", "REQ-FS-AFTER-01"}


@pytest.mark.parametrize("entries, name, rid, loader_text", [
    # the recovery currents stay fixed in both tiers, so a current trip can lie on the wrong side of its recovery (a
    # typed COVS 4.05 V or CUVS 2.80 V no longer can: their recovery moves with the trip, team lead decision of
    # 2026-11-10; test_a_typed_tier2_trip_on_the_far_side_of_the_old_recovery_is_usable_now)
    ({"OCCS": "0.5"}, "OCCS", "REQ-OCCS-TRIP-01", "recovery threshold must be below the trip threshold"),
    ({"OCDS": "-0.5"}, "OCDS", "REQ-OCDS-TRIP-01", "recovery threshold must be above the trip threshold"),
    ({"OCDS": "0.5"}, "OCDS", "REQ-OCDS-TRIP-01", "OCD trip threshold must be negative"),
    ({"OCC": "0.5"}, "OCC", "REQ-OCC-TRIP-01", "recovery threshold must be below the trip threshold"),
    ({"OCD": "5"}, "OCD", "REQ-OCD-TRIP-01", "OCD trip threshold must be negative"),
])
def test_a_trip_on_the_wrong_side_gives_an_unusable_row_that_is_never_fixed(entries, name, rid, loader_text, tmp_path):
    table = st.resolve(entries, temperature_c=25.0, np_cells=4)
    tier = table.setting(name).tier
    s = table.setting(name)
    assert s.row_problem and "unusable (REQ_INVALID)" in s.row_problem and "kept as entered" in s.row_problem
    channel_row = next(r for r in st.table_rows(table) if r["channel"] == st.SLOT_OF.get(name, name))
    assert channel_row["problem"] == s.row_problem                         # shown before the run
    blocked = table.blocked(tier)["tier"]
    assert blocked and "unusable (REQ_INVALID)" in blocked and s.row_problem.startswith(blocked)
    built = _build(table, tmp_path)
    rs = load_requirement_set(built[f"tier{tier}"])                       # the set is written with the value as typed
    row = rs.by_id(rid)
    assert not row.usable and any(loader_text in p for p in row.problems)
    assert row.data["condition"]["threshold"]["value"] == float(entries[name])
    assert built["blocked"][f"tier{tier}"] and rid in built["blocked"][f"tier{tier}"]
    cfgs = st.dut_configs(built, temperature_c=25.0, np_cells=4)
    assert cfgs[f"tier{tier}"] is None and cfgs["reasons"][f"tier{tier}"]
    assert cfgs[f"tier{3 - tier}"] is not None                           # the other tier still runs


@pytest.mark.parametrize("name, typed, recovery", [
    ("COVS", "4.05", "3.92"), ("CUVS", "2.80", "3.06"), ("OTS", "45", "38"), ("OTS", "50", "43"),
    ("COVS", "4.10", "3.97"), ("CUVS", "2.70", "2.96"),
])
def test_a_typed_tier2_trip_on_the_far_side_of_the_old_recovery_is_usable_now(name, typed, recovery, tmp_path):
    """Until the team lead decision of 2026-11-10 the tier-2 recovery rows stayed fixed (COVS 4.10 V, CUVS 2.70 V, OTS
    50 degC), so these values, all inside the envelope, made their row unusable and blocked the tier-2 pass. Now the
    recovery moves with the trip at the distance of the base row: the row is usable, nothing blocks, the DUT
    configuration carries both values."""
    table = st.resolve({name: typed}, temperature_c=25.0, np_cells=4)
    s, rid = table.setting(name), MOVING_T2[name]
    assert (s.value, s.recovery) == (Decimal(typed), Decimal(recovery))
    assert s.recovery == Decimal(typed) + _base_distance(rid)
    assert (s.inside, s.abnormal, s.row_problem, s.usable_when) == (True, False, None, None)
    assert table.blocked(2) == {"tier": None, "generated": None, "tier_b": None} and table.problems == []
    built = _build(table, tmp_path)
    assert built["blocked"]["tier2"] is None and built["generated_blocked"]["tier2"] is None
    row = load_requirement_set(built["tier2"]).by_id(rid)
    assert row.usable and row.problems == []
    assert Decimal(repr(row.data["recovery"]["condition"]["threshold"]["value"])) == Decimal(recovery)
    slot = st.SLOTS.index(st.SLOT_OF[name])
    cfg = st.dut_configs(built, temperature_c=25.0, np_cells=4)["tier2"]
    assert cfg["thresholds"][2 * slot:2 * slot + 2] == [float(typed), float(recovery)]


# Values beyond the recovery current of 1.00 A in Decimal that lie on it as binary64 numbers, the loader's comparison
# (review of 2026-11-10): 1 + 1e-19; the midpoint 1 + 2**-53 between 1.0 and the next binary64 number, which rounds
# half to even onto 1.0; and a value just above that midpoint, which rounds to the next number and is usable.
ON_IN_BINARY64 = "1.0000000000000000001"
MIDPOINT_ABOVE_1 = "1.00000000000000011102230246251565404236316680908203125"
ABOVE_THE_MIDPOINT = "1.0000000000000001110223024625156540423631668090820313"


@pytest.mark.parametrize("name, values", [
    ("OCC", ["0", "0.99", "1.0", "1.01", "-1", ON_IN_BINARY64, MIDPOINT_ABOVE_1, ABOVE_THE_MIDPOINT]),
    ("OCD", ["0", "-0.99", "-1.0", "-1.01", "2", "-" + ON_IN_BINARY64, "-" + MIDPOINT_ABOVE_1,
             "-" + ABOVE_THE_MIDPOINT]),
    ("OCCS", ["0", "0.5", "0.99", "1.0", "1.00", "1.01", "1.1", ON_IN_BINARY64, MIDPOINT_ABOVE_1, ABOVE_THE_MIDPOINT]),
    ("OCDS", ["0", "-0.5", "-0.99", "-1.0", "-1.01", "-1.1", "-" + ON_IN_BINARY64, "-" + MIDPOINT_ABOVE_1,
              "-" + ABOVE_THE_MIDPOINT]),
])
def test_the_pre_run_row_check_predicts_what_the_loader_marks_unusable(name, values, tmp_path):
    """The recovery currents stay fixed in both tiers (OCC / OCCS 1.00 A, OCD / OCDS -1.00 A), so a current trip at a
    magnitude of 1.00 A or less makes its row unusable: the setup screen states the usable range before the run
    (usable_when), and the pre-run check predicts exactly what the loader marks unusable. The loader compares the trip
    with its recovery as binary64 numbers, so the range is stated and checked that way (``compare`` 'binary64',
    usable_when_holds): a value beyond 1.00 A in Decimal that rounds onto 1.0 lies outside it (review of 2026-11-10)."""
    assert Decimal(ON_IN_BINARY64) > 1 and float(Decimal(ON_IN_BINARY64)) == 1.0         # Decimal and binary64 differ
    assert Decimal(MIDPOINT_ABOVE_1) > 1 and float(Decimal(MIDPOINT_ABOVE_1)) == 1.0
    assert float(Decimal(ABOVE_THE_MIDPOINT)) == float(np.nextafter(1.0, 2.0))
    for i, v in enumerate(values):
        table = st.resolve({name: v}, temperature_c=25.0, np_cells=4)
        s = table.setting(name)
        predicted = any(p["kind"] == "row_invalid" for p in table.problems if p["name"] == name)
        built = _build(table, tmp_path, f"{name}-{i}")
        row = load_requirement_set(built[f"tier{s.tier}"]).by_id(s.req_id)
        assert predicted == (not row.usable), (name, v, row.problems)
        assert s.recovery == (Decimal("1") if st.SLOT_OF.get(name, name) == "OCC" else Decimal("-1")), (name, v)
        # the recovery of these rows stays fixed: the setup screen states the usable range before the run
        uw = s.usable_when
        assert uw is not None and uw["text"].startswith(f"{uw['op']} ") and uw["value"] == s.recovery, name
        assert uw["compare"] == st.USABLE_COMPARE == "binary64" and "binary floating-point" in uw["text"], name
        # expected here in binary64 itself, independently of bms_core/settings.py
        x, r = float(Decimal(v)), float(uw["value"])
        inside = x > r if uw["op"] == ">" else x < r
        assert inside == row.usable, (name, v, uw["text"])
        assert st.usable_when_holds(uw, v) is inside and st.usable_when_holds(s.to_dict()["usable_when"], v) is inside
        if s.tier == 2:                                   # the blocking reaches the whole tier-2 pass
            assert (table.blocked(2)["tier"] is None) == row.usable, (name, v)
    uw = st.resolve({}, temperature_c=25.0, np_cells=4).setting(name).usable_when
    inside_text = "1.5" if st.SLOT_OF.get(name, name) == "OCC" else "-1.5"
    assert st.usable_when_holds(uw, f" {inside_text} ") is True and st.usable_when_holds(uw, Decimal(inside_text))
    assert st.usable_when_holds(uw, "x") is None and st.usable_when_holds(uw, "") is None
    assert st.usable_when_holds(None, inside_text) is None


@pytest.mark.parametrize("name, values", [
    ("COVS", ["4.09", "4.10", "4.11", "3.80"]), ("CUVS", ["2.69", "2.70", "2.71", "3.60"]),
    ("OTS", ["49.9", "50", "50.1", "30"]),
])
def test_a_tier2_recovery_that_follows_its_trip_has_no_usable_range_and_never_blocks_the_row(name, values, tmp_path):
    """The values around the recovery the tier-2 rows had before the team lead decision of 2026-11-10 (and far below
    or above it): the recovery follows each of them at the distance of the base row, so every row is usable, the
    pre-run check predicts no unusable row and there is no usable range to state (usable_when None, as for tier-1 COV,
    CUV, OT and UT)."""
    for v in values:
        table = st.resolve({name: v}, temperature_c=25.0, np_cells=4)
        s = table.setting(name)
        assert s.recovery == Decimal(v) + _base_distance(MOVING_T2[name]) and s.usable_when is None, (name, v)
        assert not [p for p in table.problems if p["kind"] == "row_invalid"], (name, v, table.problems)
        built = _build(table, tmp_path, f"{name}{v}")
        row = load_requirement_set(built["tier2"]).by_id(s.req_id)
        assert row.usable, (name, v, row.problems)
        assert table.blocked(2)["tier"] is None and built["blocked"]["tier2"] is None, (name, v)


# ----------------------------------------------------------------------------------------------- determinism, files
def test_the_same_entries_give_the_same_sha256_set_ids_and_bytes(tmp_path):
    a = st.resolve({"COV": "4.30", "OCDS": "-30"}, temperature_c=25, np_cells=4, ns=3)
    b = st.resolve({"ocds": " -30 ", "COV": "4.30", "OT": "", "UT": None}, temperature_c=25.0, np_cells=4, ns=3)
    assert a.sha256 == b.sha256 and a.set_id(1) == b.set_id(1) and a.set_id(2) == b.set_id(2)
    ba, bb = _build(a, tmp_path, "a"), _build(b, tmp_path, "b")
    for k in ("tier1", "tier2"):
        assert Path(ba[k]).read_bytes() == Path(bb[k]).read_bytes()
        assert b"\r" not in Path(ba[k]).read_bytes()                     # LF line endings
    assert st.resolve({"COV": "4.3"}, temperature_c=25.0, np_cells=4, ns=3).sha256 != a.sha256   # another text
    assert st.resolve({"COV": "4.30", "OCDS": "-30"}, temperature_c=25.0, np_cells=4).sha256 != a.sha256   # no Ns
    assert st.table_from_dict(json.loads(json.dumps(a.to_dict()))).sha256 == a.sha256
    tampered = {**a.to_dict(), "sha256": "0" * 64}
    with pytest.raises(ValueError, match="resolves to"):
        st.table_from_dict(tampered)


def test_the_committed_files_are_never_written(tmp_path):
    folder = ROOT / "requirements"
    names = {p.relative_to(folder) for p in folder.rglob("*") if p.is_file()}
    before = {p: _sha(p) for p in (V0, SAFETY, CONCEPT)}
    for entries in ({}, {"COV": "4.30"}, {"COVS": "4.20", "UT": "-25"}):
        for np_cells in (3, 4):
            st.prepare(st.resolve(entries, temperature_c=25.0, np_cells=np_cells), out_dir=tmp_path / "out")
    assert {p: _sha(p) for p in (V0, SAFETY, CONCEPT)} == before and before[V0] == V0_SHA256
    assert {p.relative_to(folder) for p in folder.rglob("*") if p.is_file()} == names      # no file added
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) and \
        all(p.name.startswith("REQSET-UI-T") for p in (tmp_path / "out").iterdir())
    table = st.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=4)
    for bad in (folder, folder / "built", folder / "safety"):
        with pytest.raises(ValueError, match="never written"):
            st.build_requirement_sets(table, out_dir=bad)
    assert not (folder / "built").exists()


def test_entries_are_checked_before_anything_is_resolved(tmp_path):
    with pytest.raises(ValueError, match="unknown setting"):
        st.resolve({"XYZ": "1"}, temperature_c=25.0, np_cells=4)
    with pytest.raises(ValueError, match="interface v3"):
        st.resolve({"UTC": "1.5"}, temperature_c=25.0, np_cells=4)
    with pytest.raises(ValueError):
        st.resolve({"COV": True}, temperature_c=25.0, np_cells=4)
    with pytest.raises(ValueError):
        st.resolve({}, temperature_c=float("nan"), np_cells=4)
    with pytest.raises(ValueError):
        st.resolve({}, temperature_c=25.0, np_cells=0)
    assert st.resolve({"UTC": ""}, temperature_c=25.0, np_cells=4).setting("UTC").source == "recommended"
    bad = st.resolve({"CUV": "2,5"}, temperature_c=25.0, np_cells=4)
    s = bad.setting("CUV")
    assert (s.typed, s.value, s.source, s.inside, s.abnormal) == ("2,5", None, "user", None, False)
    assert bad.blocked(1)["tier"] == "CUV: '2,5' is not a number; enter a decimal number (for example 4.20)"
    built = _build(bad, tmp_path)
    assert built["tier1"] is None and built["tier2"] is not None and st.envelope_checks(bad, tier=1) == []


# ----------------------------------------------------------------------------------------------- typed text and conditions
@pytest.mark.parametrize("text", ["4_23", "４.２３", "٤.٢٣", "4.2.3", "nan", "NaN", "inf",
                                  "-Infinity", "sNaN", "4.20 V", "4,20", "e5", "4.2e", "+-4.2", "0x10", "1/2", "--4"])
def test_a_typed_text_that_is_not_plain_ascii_decimal_blocks_its_tier(text, tmp_path):
    """Only ASCII decimal text counts as a number: no digit separators, no other scripts' digits (Decimal would read
    '4_23' as 423 and full-width digits as 4.23), no NaN or infinity. Such a text blocks its tier with the reason; it is
    kept as typed and never read as some other number."""
    table = st.resolve({"COV": text}, temperature_c=25.0, np_cells=4)
    s = table.setting("COV")
    assert (s.typed, s.value, s.source, s.inside, s.abnormal) == (text, None, "user", None, False)
    assert [(p["tier"], p["kind"]) for p in table.problems] == [(1, "not_a_number")]
    assert table.blocked(1)["tier"] == f"COV: '{text}' is not a number; enter a decimal number (for example 4.20)"
    assert table.blocked(2)["tier"] is None and st.envelope_checks(table, tier=1) == []
    built = _build(table, tmp_path)
    assert built["tier1"] is None and built["tier2"] is not None


@pytest.mark.parametrize("name, text", [("COV", "1e1000000"), ("UT", "-1e1000000"), ("COV", "1e400"), ("OCD", "-1e7"),
                                        ("COV", "1000000.01"), ("COV", "1e-10"), ("OT", "-0.0000000001"),
                                        ("COVS", "1e99999999999999999999"), ("CUV", "9" * 400)])
def test_a_typed_number_outside_the_magnitude_range_blocks_its_tier_without_an_exception(name, text, tmp_path):
    """A text whose magnitude no setting can have (MIN_MAGNITUDE .. MAX_MAGNITUDE, or 0) blocks its tier before any
    arithmetic: no decimal overflow, no 400-digit number in a message (the text is shortened)."""
    table = st.resolve({name: text}, temperature_c=25.0, np_cells=4)
    s = table.setting(name)
    assert (s.typed, s.value, s.source, s.inside, s.abnormal) == (text, None, "user", None, False)
    probs = [p for p in table.problems if p["name"] == name]
    tiers = {1, 2} if name == "UT" else {s.tier}                       # the tier-2 pass runs with the tier-1 UT
    assert {p["tier"] for p in probs} == tiers and {p["kind"] for p in probs} == {"out_of_range"}
    assert all("lies outside the range a setting can take" in p["text"] and len(p["text"]) < 300 for p in probs)
    built = _build(table, tmp_path)
    for tier in (1, 2):
        assert (built[f"tier{tier}"] is None) == (tier in tiers)
        assert st.envelope_checks(table, tier=tier) == []
    assert [r["problem"] for r in st.table_rows(table) if r["problem"]]


@pytest.mark.parametrize("name, text", [("COV", "4.2E0"), ("COV", "+4.20"), ("COV", ".42e1"), ("OCD", "-1e6"),
                                        ("OCC", "1e6"), ("OT", "0"), ("OT", "-0"), ("COVS", "4.11"), ("OT", "1e-9")])
def test_plain_decimal_text_at_the_edges_of_the_range_is_used_verbatim(name, text):
    table = st.resolve({name: text}, temperature_c=25.0, np_cells=4)
    s = table.setting(name)
    assert s.value == Decimal(text) and s.value_text == text and s.shown == text
    assert not [p for p in table.problems if p["kind"] in ("not_a_number", "out_of_range")]


@pytest.mark.parametrize("bad", [0, -1, 1001, 10 ** 26, float("inf"), float("nan"), 3.5, "4", True, Decimal("NaN"),
                                 Decimal("1e30"), Decimal("4.5")])
def test_np_and_ns_must_be_whole_numbers_from_1_to_1000(bad):
    with pytest.raises(ValueError, match="np_cells must be a whole number from 1 to 1000"):
        st.resolve({}, temperature_c=25.0, np_cells=bad)
    with pytest.raises(ValueError, match="ns must be a whole number from 1 to 1000"):
        st.resolve({}, temperature_c=25.0, np_cells=4, ns=bad)


def test_np_ns_and_temperature_in_other_numeric_types_give_the_same_table():
    import numpy as np
    ref = st.resolve({}, temperature_c=25.0, np_cells=4, ns=3).sha256
    for np_cells, ns, t_c in ((4.0, 3.0, 25), (Decimal("4"), Decimal("3"), Decimal("25")), (np.int64(4), np.int32(3),
                                                                                             np.float64(25.0))):
        assert st.resolve({}, temperature_c=t_c, np_cells=np_cells, ns=ns).sha256 == ref
    assert st.resolve({}, temperature_c=25.0, np_cells=4, ns=None).ns is None
    for t_c in ("abc", None, float("inf"), float("-inf"), [25.0], True):
        with pytest.raises(ValueError, match="temperature_c must be"):
            st.resolve({}, temperature_c=t_c, np_cells=4)


def test_two_entries_that_name_one_setting_are_refused():
    """'COV' and 'cov' name one setting: which value counts would be a guess, so the entries are refused."""
    for entries in ({"COV": "4.2", "cov": "4.3"}, {"COV": "4.2", " COV ": "4.2"}, {"ocds": "-30", "OCDS": None}):
        with pytest.raises(ValueError, match="is given twice"):
            st.normalise_entries(entries)
        with pytest.raises(ValueError, match="is given twice"):
            st.resolve(entries, temperature_c=25.0, np_cells=4)


def test_the_magnitude_of_a_discharge_current_is_compared_exactly():
    """'abs<=' compares the typed text's magnitude exactly (D-20 item 3): abs() would round to the 28 digits of the
    Decimal context and take a value 1e-28 A beyond the bound for one on it."""
    beyond = "-34.9200000000000000000000000001"
    assert abs(Decimal(beyond)) == Decimal("34.92")                       # what abs() would compare
    for name in ("OCD", "OCDS"):
        s = st.resolve({name: beyond}, temperature_c=25.0, np_cells=4).setting(name)
        assert (s.inside, s.abnormal, s.value_text) == (False, True, beyond)
        on = st.resolve({name: "-34.920000000000000000000000000000"}, temperature_c=25.0, np_cells=4).setting(name)
        assert (on.inside, on.abnormal) == (True, False)
    covs = st.resolve({"COVS": "4.2300000000000000000000000001"}, temperature_c=25.0, np_cells=4).setting("COVS")
    assert covs.abnormal


@pytest.mark.parametrize("t_c", [200.000001, -100.000001, 250.0])
def test_a_typed_current_without_an_envelope_bound_blocks_its_tier(t_c, tmp_path):
    """Outside every temperature region of the concept a current setting has no envelope bound, so it cannot be judged
    (D-20 item 4): its tier does not run, with the reason, instead of running without a check row."""
    table = st.resolve({"OCC": "100", "OCD": "-20", "OCCS": "100", "OCDS": "-100"}, temperature_c=t_c, np_cells=4)
    for name in ("OCC", "OCD", "OCCS", "OCDS"):
        s = table.setting(name)
        assert s.bound["value"] is None and (s.inside, s.abnormal, s.status) == (None, False, "not judged")
        assert "no envelope bound" in s.row_problem and "cannot be judged against the safety envelope" in s.row_problem
        assert s.value == Decimal(s.typed)                                   # kept as typed
    for tier in (1, 2):
        assert "no envelope bound" in table.blocked(tier)["tier"]
        assert st.envelope_checks(table, tier=tier) == []
    built = _build(table, tmp_path)
    assert (built["tier1"], built["tier2"]) == (None, None)
    # the regions of the concept reach 200 degC inclusive: there the bound exists and the setting is judged
    edge = st.resolve({"OCC": "100", "OCD": "-20"}, temperature_c=200.0, np_cells=4)
    assert edge.setting("OCC").bound["value"] == Decimal("16.30") and edge.setting("OCC").abnormal
    assert edge.setting("OCD").inside is True and edge.blocked(1)["tier"] is None


def test_closed_loop_problems_compare_a_trip_with_the_start_of_the_jobs():
    """Critique C1 for the closed loop: the jobs start each group at a voltage of their own, so a trip on the tripping
    side of that start trips every closed-loop run at once; the problem names it, the value stays as typed."""
    table = st.resolve({"COV": "3.9", "CUVS": "2.6"}, temperature_c=25.0, np_cells=4)
    assert table.problems == []                                      # 3.9 V lies above the generator's nominal 3.70 V
    start = {"max_group_voltage_v": 4.05, "min_group_voltage_v": 2.55, "pack_current_a": 0.0, "temperature_c": 25.0}
    one = st.closed_loop_problems(table, tier=1, start=start)
    assert [(p["tier"], p["name"], p["scope"], p["kind"]) for p in one] == [(1, "COV", "tier_b", "start_trips")]
    assert one[0]["text"] == ("COV 3.9 V: the closed-loop jobs start with max_group_voltage_v at 4.05 V; with this "
                              "value every closed-loop run trips COV at its start")
    two = st.closed_loop_problems(table, tier=2, start=start)
    assert [(p["tier"], p["name"], p["kind"]) for p in two] == [(2, "CUVS", "start_trips")]
    assert st.closed_loop_problems(table, tier=1, start={"max_group_voltage_v": 3.8, "min_group_voltage_v": None}) == []
    assert st.closed_loop_problems(table, tier=1, start={}) == []
    ut = st.resolve({"UT": "-10"}, temperature_c=25.0, np_cells=4)  # the tier-2 pass runs with the tier-1 UT
    assert [p["name"] for p in st.closed_loop_problems(ut, tier=2, start={"temperature_c": -15.0})] == ["UT"]
    with pytest.raises(ValueError, match="finite"):
        st.closed_loop_problems(table, tier=1, start={"max_group_voltage_v": float("nan")})
    assert table.setting("COV").value == Decimal("3.9") and table.problems == []        # nothing changed


def test_the_recommended_tier2_current_and_its_bound_are_one_computation():
    """The recommended tier-2 current (D-03) and its envelope bound (D-20 item 3) come from one rule; the rounding of
    the setting_envelope row applies to both, and a concept that writes the rule with two factors is refused."""
    doc, _ = load_concept_document(CONCEPT)
    coarse = copy.deepcopy(doc)
    for row in coarse["setting_envelope"]["rows"]:
        if row.get("rule"):
            row["rule"]["rounding"]["quantum"] = 0.1
    for name, t_c, np_cells in (("OCCS", 25.0, 4), ("OCDS", 9.9, 3), ("OCCS", 24.9, 5), ("OCDS", 25.0, 4)):
        rec = st.recommended_tier2(name, temperature_c=t_c, np_cells=np_cells, concept=coarse)
        bound = st.envelope_bound(name, temperature_c=t_c, np_cells=np_cells, concept=coarse)["value"]
        assert abs(rec) == bound == bound.quantize(Decimal("0.1")), (name, t_c, np_cells, rec, bound)
    split = copy.deepcopy(doc)
    for row in split["setting_envelope"]["rows"]:
        if row.get("rule"):
            row["rule"]["factor"] = 1.1
    with pytest.raises(ValueError, match="would not lie on its own bound"):
        st.recommended_tier2("OCCS", temperature_c=25.0, np_cells=4, concept=split)
    with pytest.raises(ValueError, match="would not lie on its own bound"):
        st.resolve({}, temperature_c=25.0, np_cells=4, concept_path=split)


def test_a_blocked_tier1_leaves_the_tier2_ut_row_naming_the_base_row_it_comes_from(tmp_path):
    """-5 degC with UT -30 typed: tier 1 is blocked (OCC has no recommendation there), the tier-2 pass still runs with
    the abnormal UT, so it carries the UT row, and its UT row's copied_from names the base row (no tier-1 set exists)."""
    table = st.resolve({"UT": "-30"}, temperature_c=-5.0, np_cells=4)
    assert table.blocked(1)["tier"].startswith("OCC: no recommended value at -5 °C") and table.blocked(2)["tier"] is None
    assert [c.measured["name"] for c in st.envelope_checks(table, tier=1)] == ["UT"]
    assert [c.measured["name"] for c in st.envelope_checks(table, tier=2)] == ["UT"]
    built = _build(table, tmp_path)
    assert built["tier1"] is None and built["tier2"] is not None and built["blocked"]["tier2"] is None
    assert not (tmp_path / "sets" / f"{table.set_id(1)}.yaml").exists()
    ut2 = load_requirement_set(built["tier2"]).by_id("REQ-UT-TRIP-01").data
    assert ut2["condition"]["threshold"]["value"] == -30.0
    assert ut2["copied_from"] == {"reqset": "REQSET-M50T-3S4P-V0", "version": "0.1.0", "id": "REQ-UT-TRIP-01"}
    assert st.settings_record(table, tier=2, reqsets=built)["abnormal"] == {"tier1": ["UT"], "tier2": ["UT"]}
    # with tier 1 written, the same row names the tier-1 set (test_an_abnormal_ut_has_a_row_in_both_passes...)
    warm = st.resolve({"UT": "-30"}, temperature_c=25.0, np_cells=4)
    wb = _build(warm, tmp_path, "warm")
    assert load_requirement_set(wb["tier2"]).by_id("REQ-UT-TRIP-01").data["copied_from"] == \
        {"reqset": warm.set_id(1), "version": "0.0.1", "id": "REQ-UT-TRIP-01"}
    assert (tmp_path / "warm" / f"{warm.set_id(1)}.yaml").is_file()


def test_display_texts_show_two_decimals_and_degrees_celsius(tmp_path):
    """Design 4.4.1 writes 4.20 V, 16.30 A, 57 °C and |value| <= 34.92 A; records keep the data units and operators."""
    cases = {("OCDS", "-35"): "|value| <= 34.92 A", ("OT", "60"): "<= 57 °C", ("UT", "-25"): ">= -20 °C",
             ("CUV", "2.4"): ">= 2.44 V", ("COV", "4.3"): "<= 4.23 V", ("OCC", "20"): "<= 16.30 A"}
    for (name, text), bound in cases.items():
        table = st.resolve({name: text}, temperature_c=25.0, np_cells=4)
        row = st.envelope_checks(table, tier=1 if name in st.CHANNELS_T1 else 2)[0]
        assert row.expected["bound"] == bound, name
        s = table.setting(name)
        assert row.expected["inside_when"] == s.bound["op"] and row.expected["bound_value"] == st.num_text(s.bound["value"])
        assert row.measured["unit"] == s.unit                                  # data unit (V, A, degC)
    hot = st.resolve({"OT": "24", "OCC": "5"}, temperature_c=-5.0, np_cells=4)
    texts = [p["text"] for p in hot.problems] + [s.why_none for s in hot.rows if s.why_none]
    texts += [r[k] for r in st.table_rows(hot) for k in ("hazard_limit", "envelope_bound", "problem", "note",
                                                          "tier1_usable_when", "tier2_usable_when") if r[k]]
    assert texts and not [t for t in texts if "degC" in t or "abs<=" in t], texts
    # a built set: degC only as the data unit
    built = _build(hot, tmp_path)
    for key in ("tier1", "tier2"):
        if built[key] is not None and not built["reused"][key]:
            lines = Path(built[key]).read_text(encoding="utf-8").splitlines()
            assert all(re.fullmatch(r"\s*unit: degC", line) for line in lines if "degC" in line), key
            assert any("°C" in line for line in lines), key
    # the derivation of a moved tier-2 recovery shows its numbers as design 4.4.1 writes them (°C, two decimals for V)
    moved = st.resolve({"OTS": "45", "COVS": "4.2"}, temperature_c=25.0, np_cells=4)
    mb = _build(moved, tmp_path, "moved")
    rs = load_requirement_set(mb["tier2"])
    ots = rs.by_id("REQ-OTS-TRIP-01").data["recovery"]["condition"]["threshold"]["derivation"]
    covs = rs.by_id("REQ-COVS-TRIP-01").data["recovery"]["condition"]["threshold"]["derivation"]
    assert ots.startswith("trip 45 °C - 7 °C = 38 °C: ") and "(trip 57 °C, recovery 50 °C)" in ots
    assert covs.startswith("trip 4.2 V - 0.13 V = 4.07 V: ") and "(trip 4.23 V, recovery 4.10 V)" in covs   # typed as typed
    lines = Path(mb["tier2"]).read_text(encoding="utf-8").splitlines()
    assert all(re.fullmatch(r"\s*unit: degC", line) for line in lines if "degC" in line)


# ----------------------------------------------------------------------------------------------- records and display
def test_settings_record_shape_and_numbers_as_decimal_strings(tmp_path):
    table = st.resolve({"COV": "4.30", "OCDS": "-34.93"}, temperature_c=25.0, np_cells=4, ns=3)
    built = _build(table, tmp_path)
    for tier in (1, 2):
        rec = st.settings_record(table, tier=tier, reqsets=built)
        assert json.loads(json.dumps(rec)) == rec
        assert rec["schema"] == "bms-sils/settings/1" and rec["sha256"] == table.sha256 and rec["tier"] == tier
        assert (rec["temperature_c"], rec["np"], rec["ns"]) == ("25", "4", "3")
        assert rec["concept"] == {"id": "SC-M50T-3S4P-V0", "version": "0.3.0", "sha256": _sha(CONCEPT)}
        assert rec["label"] == (DEV11_LABEL if tier == 2 else None)
        assert rec["profile"] == {"role": st.ROLE[tier], "label": rec["label"]}
        assert rec["abnormal"] == {"tier1": ["COV"], "tier2": ["OCDS"]}
        assert rec["entries"]["COV"] == "4.30" and rec["entries"]["CUV"] is None
        assert [r["name"] for r in rec["rows"]] == list(st.ALL_NAMES)
        assert rec["reqsets"]["tier1"]["id"] == table.set_id(1) and rec["reqsets"]["tier1"]["reused"] is False
        assert rec["reqsets"]["tier2"]["sha256"] == _sha(built["tier2"])
        for row in rec["rows"]:
            for key in ("value", "recommended", "recovery"):
                assert row[key] is None or (isinstance(row[key], str) and Decimal(row[key]).is_finite()), (row["name"], key)
            assert isinstance(row["bound"]["value"], str) and isinstance(row["hazard_limit"]["value"], (str, type(None)))
    ocds = next(r for r in st.settings_record(table, tier=2, reqsets=built)["rows"] if r["name"] == "OCDS")
    assert (ocds["value"], ocds["bound"]["op"], ocds["bound"]["value"], ocds["status"]) == \
        ("-34.93", "abs<=", "34.92", ABNORMAL_SETTING_EN)
    assert st.provenance(table) == {"safety_concept": rec["concept"], "settings": {"sha256": table.sha256}}


def test_table_rows_give_one_row_per_channel_with_hazard_limit_and_bound(blank):
    rows = st.table_rows(blank)
    assert [r["channel"] for r in rows] == ["COV", "CUV", "OCC", "OCD", "OT", "UT", "UTC"]
    by = {r["channel"]: r for r in rows}
    # the values as design 4.4.1 writes them: volts and amperes with two decimals, temperatures in their short form
    assert [(r["tier1_value"], r["tier2_value"]) for r in rows] == [
        ("4.20", "4.23"), ("2.50", "2.44"), ("12.22", "16.30"), ("-26.19", "-34.92"), ("55", "57"), ("-20", None),
        (None, "2")]
    assert [(r["tier1_recommended"], r["tier2_recommended"]) for r in rows] == \
        [(r["tier1_value"], r["tier2_value"]) for r in rows]                       # all blank: the recommended values
    assert by["COV"]["tier2_name"] == "COVS"
    assert by["COV"]["hazard_limit"] == "<= 4.25 V; REQ-COV-SAFE-01 (Tier B, plant-gated)"
    assert by["CUV"]["hazard_limit"] == ">= 2.00 V; REQ-CUV-SAFE-01 (Tier B, plant-gated)"
    assert by["COV"]["envelope_bound"] == "<= 4.23 V (D-03 COVS)"
    assert by["OT"]["envelope_bound"].startswith("<= 57 °C") and by["UT"]["envelope_bound"].startswith(">= -20 °C")
    assert by["OCD"]["envelope_bound"] == "|value| <= 34.92 A (D-03 OCDS)"
    assert by["OCD"]["hazard_limit"].startswith("|value| <= 36.38 A, sustained; no SIL check")
    assert by["OT"]["hazard_limit"] == "<= 60 °C; no SIL check"
    # UT of interface v2 shows no hazard limit (design 4.4.1): the 0 degC charge limit is on the UTC row
    assert by["UT"]["hazard_limit"] == "– (the 0 °C charge limit needs channel UTC, interface v3); no SIL check"
    assert by["UTC"]["hazard_limit"] == ">= 0 °C, while charging (incl. regen); no SIL check"
    ut = blank.setting("UT").hazard_limit
    assert (ut["op"], ut["value"], ut["check"], ut["goal"]) == (None, None, "no SIL check", "SG-LTCH")
    assert by["UT"]["tier2_name"] is None and "tier-2 pass runs with this UT value" in by["UT"]["note"]
    assert by["UTC"]["tier1_name"] is None and by["UTC"]["interface"] == "v3"
    # a temperature in its shortest form (2 °C; the record keeps the decimal string of the data)
    assert (by["UTC"]["tier2_name"], by["UTC"]["tier2_value"], by["UTC"]["unit"]) == ("UTC", "2", "degC")
    assert by["UTC"]["envelope_bound"] == ">= 2 °C (D-03 UTC)"
    assert all(r["status"] == "inside" and r["problem"] is None for r in rows)
    assert {r["tier1_source"] for r in rows if r["tier1_name"]} == {"recommended"}
    # no data unit and no machine operator in a display text
    texts = [r[k] for r in rows for k in ("hazard_limit", "envelope_bound", "note") if r[k]]
    assert not [t for t in texts if "degC" in t or "abs<=" in t], texts
    # where a recovery stays fixed (the recovery currents, in both tiers), the screen states which trip values keep the
    # row usable; the recovery of a voltage or temperature trip moves with the trip in both tiers (tier 2: team lead
    # decision of 2026-11-10), so those rows have no such range
    assert [(r["tier1_usable_when"] or "")[:9] for r in rows] == ["", "", "> 1.00 A:", "< -1.00 A", "", "", ""]
    assert [(r["tier2_usable_when"] or "")[:9] for r in rows] == ["", "", "> 1.00 A:", "< -1.00 A", "", "", ""]
    # the loader compares in binary floating point, and the text says so (review of 2026-11-10)
    assert by["OCC"]["tier2_usable_when"] == (
        "> 1.00 A: the recovery threshold of REQ-OCCS-TRIP-01 (safety set) stays at 1.00 A; a trip value at or below "
        "it makes the row unusable (REQ_INVALID), and so does a value that rounds to 1.00 A as a binary floating-point "
        "number (the loader compares the two that way)")
    assert by["OCD"]["tier1_usable_when"] == (
        "< -1.00 A: the recovery current of recommend.py stays at -1.00 A; a trip value at or above it makes the row "
        "unusable (REQ_INVALID), and so does a value that rounds to -1.00 A as a binary floating-point number (the "
        "loader compares the two that way)")
    assert all(r[f"tier{t}_usable_when"] is None for r in rows for t in (1, 2) if r["channel"] in ("COV", "CUV", "OT"))


def test_check_rows_and_record_become_pseudo_results_through_the_suite(tmp_path):
    from bms_core.evidence import suite                  # part of the tree: imported, never skipped
    table = st.resolve({"COV": "4.30", "OCDS": "-34.93", "UT": "-21"}, temperature_c=25.0, np_cells=4)
    built = _build(table, tmp_path)
    keys = ("name", "tier", "value", "bound", "unit", "inside_when", "source")
    ut = ("UT", 1, "-21", "-20.0", "degC", ">=", "user")       # the tier-1 UT fills the UT slot of both passes
    for tier, wants in ((1, [("COV", 1, "4.30", "4.23", "V", "<=", "user"), ut]),
                        (2, [("OCDS", 2, "-34.93", "34.92", "A", "abs<=", "user"), ut])):
        rows = st.envelope_checks(table, tier=tier)
        out = suite.setting_pseudo_results(rows, st.settings_record(table, tier=tier, reqsets=built))
        assert [p.scenario_id for p in out] == [f"SETTING-{w[0]}-ENVELOPE" for w in wants]
        for p, want in zip(out, wants):
            assert (p.family, p.variant, p.verifies, p.verdict, p.ticks, p.scenario_sha256) == \
                (st.SETTINGS_FAMILY, want[0], [], "FAIL", 0, table.sha256)
            assert [c["check_id"] for c in p.checks] == ["CHK-SETTING-ENVELOPE"]
            assert p.reason_codes == ["SETTING_OUTSIDE_ENVELOPE"]
            assert tuple(p.setting[k] for k in keys) == want
        # each row names the row of its own pass's effective set that carries the setting (an observation beside it)
        rs = load_requirement_set(built[f"tier{tier}"])
        assert [r.req_id for r in rows] == [table.pass_row_id(tier, table.setting(w[0])) for w in wants]
        assert all(rs.by_id(r.req_id) is not None for r in rows)
        # without the settings record, the bound comes from the row itself (inside_when, bound_value), not its text
        bare = suite.setting_pseudo_results(rows, None)
        assert [tuple(p.setting[k] for k in keys if k != "tier") for p in bare] == [w[:1] + w[2:] for w in wants]
    counts = st.split_counts([{"family": "THR", "verdict": "PASS"}, {"family": st.SETTINGS_FAMILY, "verdict": "FAIL"}])
    assert counts == {"dut": {"PASS": 1}, "settings": {"FAIL": 1}, "abnormal_settings": 1}


def test_the_tier2_pass_states_which_scenarios_a_tier_a_run_adds(blank, tmp_path):
    built = _build(blank, tmp_path)
    thr = st.tier2_pass(blank, built, selected_families=["THR"])
    assert thr["families"] == ["THR"] and thr["count"] == 30 and thr["label"] == DEV11_LABEL
    assert thr["rule"] == st.TIER2_PASS_RULE and thr["blocked"] is None
    assert thr["reqset"] == {"id": "REQSET-M50T-3S4P-SAFETY-V0", "path": "requirements/REQSET-M50T-3S4P-SAFETY-V0.yaml"}
    ex = st.tier2_pass(blank, built, examples_selected=True)
    assert ex["families"] == ["THR", "TIM", "FS"] and set(ex["by_family"]) == {"THR", "TIM", "FS"}
    every = st.tier2_pass(blank, built, selected_families=st.GENERATED_FAMILIES)
    assert every["count"] == 174 and len(set(every["scenarios"])) == 174
    rs = load_requirement_set(SAFETY)
    reqs = [oracle_view(r) for r in rs.applicable_trips(temperature_c=25.0, np_cells=4, tier="A")]
    reqs += [oracle_view(r) for r in rs.requirements if r.usable and r.kind == "fail_safe"]
    assert every["scenarios"] == [s.id for s in generate(reqs)]                  # as python -m bms_core generate does
    assert st.tier2_pass(blank, built)["count"] == 0                             # nothing selected, nothing added
    # the tier-1 pass is generated again from its own effective set the same way (critique C13)
    np3 = st.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=3)
    b3 = _build(np3, tmp_path, "np3")
    t1 = st.generated_specs(b3["tier1"], temperature_c=25.0, np_cells=3, families=st.GENERATED_FAMILIES)
    assert len(t1) == 174 and {s.verifies[0] for s in t1 if s.generator["family"] == "THR"} == \
        {"REQ-COV-TRIP-01", "REQ-CUV-TRIP-01", "REQ-OCC-TRIP-01", "REQ-OCD-TRIP-01", "REQ-OT-TRIP-01", "REQ-UT-TRIP-01"}
    # UT 30 degC (the UT slot of the tier-2 pass): the nominal 25 degC trips UT, so the generated families are blocked
    stopped = st.resolve({"UT": "30"}, temperature_c=25.0, np_cells=4)
    sb = _build(stopped, tmp_path, "stopped")
    assert sb["blocked"]["tier2"] is None and sb["tier2"] is not None
    sp = st.tier2_pass(stopped, sb, selected_families=["THR"])
    assert sp["count"] == 0 and sp["scenarios"] == [] and "every scenario trips UT" in sp["blocked"]
    # COVS 3.6 V: its recovery moves with it (3.47 V; team lead decision of 2026-11-10), so the row stays usable, but
    # the nominal 3.70 V trips it: the generated families of the tier-2 pass are blocked (critique C1), not the tier
    low = st.resolve({"COVS": "3.6"}, temperature_c=25.0, np_cells=4)
    assert low.setting("COVS").recovery == Decimal("3.47") and low.blocked(2)["tier"] is None
    lb = _build(low, tmp_path, "low")
    lp = st.tier2_pass(low, lb, selected_families=["THR"])
    assert lp["count"] == 0 and lp["blocked"] == ("COVS 3.6 V: the generated scenarios hold max_group_voltage_v at "
                                                  "3.70 V; with this value every scenario trips COV")
    assert lb["blocked"]["tier2"] is None and load_requirement_set(lb["tier2"]).by_id("REQ-COVS-TRIP-01").usable
    # a row on the wrong side of a fixed recovery current still blocks the whole pass
    unusable = st.resolve({"OCCS": "0.5"}, temperature_c=25.0, np_cells=4)     # recovery 1.00 A above the trip
    up = st.tier2_pass(unusable, _build(unusable, tmp_path, "unusable"), selected_families=["THR"])
    assert up["count"] == 0 and "unusable (REQ_INVALID)" in up["blocked"]


def test_prepare_gives_both_passes_from_one_call(tmp_path):
    table = st.resolve({"COV": "4.30"}, temperature_c=25.0, np_cells=4, ns=3)
    p = st.prepare(table, out_dir=tmp_path)
    assert p["table"] is table and p["dut_configs"]["tier1"] and p["dut_configs"]["tier2"]
    assert [c.measured["name"] for c in p["checks"]["tier1"]] == ["COV"] and p["checks"]["tier2"] == []
    assert p["records"]["tier1"]["reqsets"] == p["records"]["tier2"]["reqsets"]
    assert st.profile(2) == {"role": "tier2_safety_calibration_profile", "label": DEV11_LABEL}


def test_the_module_imports_no_ui_no_report_and_the_harness_only_through_dut_config():
    import ast

    tree = ast.parse(Path(st.__file__).read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    internal = {m for m in mods if m == "bms_core" or m.startswith("bms_core.")}
    assert internal == {"bms_core", "bms_core.dut_config", "bms_core.oracle.checks", "bms_core.requirements",
                        "bms_core.safety_vocab", "bms_core.scenarios", "bms_core.generator"}, internal
    assert not {m for m in mods if m.split(".")[0] in ("streamlit", "app", "matlab", "ctypes")}


def test_no_forbidden_word_in_any_text_this_module_produces(tmp_path):
    cases = (({}, 25.0, 4), ({"COV": "4.30", "OCDS": "-40", "UT": "-25"}, 25.0, 3), ({"OT": "24", "COV": "3.6"}, 25.0, 4),
             ({"COVS": "4.05", "CUV": "x"}, 25.0, 4), ({}, -5.0, 4), ({}, 60.0, 5),
             ({"COV": "4_23", "OCD": "1e400", "UT": "-30"}, -5.0, 4), ({"OCC": "10"}, 250.0, 4),
             ({"COVS": "4.30", "CUVS": "2.75", "OTS": "45"}, 25.0, 4), ({"OCCS": "0.5", "COVS": "3.6"}, 25.0, 4))
    for i, (entries, t, np_cells) in enumerate(cases):
        table = st.resolve(entries, temperature_c=t, np_cells=np_cells, ns=3)
        p = st.prepare(table, out_dir=tmp_path / str(i))
        texts = {"table": table.to_dict(), "rows": st.table_rows(table),
                 "records": p["records"], "checks": {k: [c.to_dict() for c in v] for k, v in p["checks"].items()},
                 "blocked": p["reqsets"]["blocked"], "pass": st.tier2_pass(table, p["reqsets"], examples_selected=True)}
        assert find_forbidden_in(texts) == [], i
        for k in ("tier1", "tier2"):
            if p["reqsets"][k] is not None and not p["reqsets"]["reused"][k]:
                assert find_forbidden(Path(p["reqsets"][k]).read_text(encoding="utf-8")) == [], (i, k)
    assert find_forbidden(Path(st.__file__).read_text(encoding="utf-8")) == []
