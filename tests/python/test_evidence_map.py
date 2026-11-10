"""docs/standards_evidence_map.yaml (decision D-10, design 7.2 and 9.4): the clause-number fixes marked
"secondary source, to verify", the one merged list of new items, status keys only, ISO by number only, no
recommendation levels, and no forbidden word of decision D-17 outside the exempt disclaimer.

The map is rendered into report section 7 (bms_core/report/render.py, report.html.j2); the last test renders it to
keep that consumer working.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from markupsafe import escape

from bms_core.safety_vocab import (MAP_KEY_TO_STATUS, REPOSITORY_DISCLAIMERS, find_forbidden, find_forbidden_in,
                                   status_label)

ROOT = Path(__file__).resolve().parents[2]
MAP = ROOT / "docs" / "standards_evidence_map.yaml"
STATUS_KEYS = ("generated", "partial", "missing", "not_applicable")
SOURCE_NOTE = "secondary source, to verify"
FIELDS = ("ref", "principle", "status", "evidence")

# The merged new-item list of D-10 (design 9.4, matrix E of design 8.1, iso26262_items of the draft): the start of
# each item's ref and its status. Each must appear exactly once.
MERGED = [
    ("ISO 26262-3:2018 cl. 5-7 ", "not_applicable"),
    ("ISO 26262-3:2018 cl. 7.4.3 ", "not_applicable"),
    ("Regulation acceptance criteria", "not_applicable"),
    ("ISO 26262-4:2018 cl. 6.4.2 ", "partial"),
    ("ISO 26262-6:2018 cl. 6 ", "partial"),
    ("ISO 26262-6:2018 Annex C ", "partial"),
    ("ISO 26262-8:2018 cl. 8 ", "partial"),
    ("ISO 26262-10:2018 cl. 12 ", "partial"),
    ("Regulation protection tests", "partial"),
    ("ISO 26262-6:2018 cl. 8 / Table 7 entry 1h ", "missing"),
    ("ISO 26262-9:2018 cl. 5-7 ", "missing"),
]


@pytest.fixture(scope="module")
def raw() -> str:
    return MAP.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def emap(raw) -> dict:
    return yaml.safe_load(raw)


def _items(emap, prefix: str) -> list[dict]:
    return [i for i in emap["items"] if i["ref"].startswith(prefix)]


def test_map_loads_with_the_report_fields(emap):
    assert set(emap) == {"disclaimer", "items"}
    assert isinstance(emap["items"], list) and len(emap["items"]) == 24
    for item in emap["items"]:
        assert set(FIELDS) <= set(item) <= set(FIELDS) | {"source_note"}, item.get("ref")
        for k, v in item.items():
            assert isinstance(v, str) and v.strip() == v and v, (item.get("ref"), k)
    refs = [i["ref"] for i in emap["items"]]
    assert len(refs) == len(set(refs)), "an item appears twice"


def test_every_status_is_one_of_the_four_keys(emap):
    for item in emap["items"]:
        assert item["status"] in STATUS_KEYS, item["ref"]
        assert status_label(item["status"]) in ("evidence generated", "partial", "missing", "not applicable in SIL")
        assert item["status"] in MAP_KEY_TO_STATUS


def test_the_four_clause_fixes_are_present_and_marked(emap):
    # (1) structural coverage: cl. 9.4.5 -> cl. 9.4.4, Table 9
    cov = _items(emap, "ISO 26262-6:2018 cl. 9.4.4, Table 9 ")
    assert len(cov) == 1 and "structural coverage" in cov[0]["ref"] and cov[0]["source_note"] == SOURCE_NOTE
    # (2) test environment: cl. 9.4.3 -> cl. 9.4.5
    env = _items(emap, "ISO 26262-6:2018 cl. 9.4.5 ")
    assert len(env) == 1 and "test environment" in env[0]["ref"] and env[0]["source_note"] == SOURCE_NOTE
    assert not any("9.4.3" in i[k] for i in emap["items"] for k in FIELDS)
    assert not any("9.4.5 (structural" in i["ref"] for i in emap["items"])
    # (3) "independence of the verification" -> test cases derived from requirements
    tc = [i for i in emap["items"] if "test cases derived from requirements" in i["ref"]]
    assert len(tc) == 1 and tc[0]["source_note"] == SOURCE_NOTE
    assert "ISO 26262-6:2018 Table 8" in tc[0]["ref"] and "ISO 26262-8:2018 9.4.2" in tc[0]["ref"]
    for item in emap["items"]:
        assert "independence" not in " ".join(item[k] for k in FIELDS).lower(), item["ref"]
    # (4) the combined cl. 10 / cl. 11 item is split: cl. 10 partial, cl. 11 not applicable in SIL
    c10 = _items(emap, "ISO 26262-6:2018 cl. 10 ")
    c11 = _items(emap, "ISO 26262-6:2018 cl. 11 ")
    assert len(c10) == 1 and c10[0]["status"] == "partial" and "one unit with one entry function" in c10[0]["evidence"].lower()
    assert len(c11) == 1 and c11[0]["status"] == "not_applicable"
    assert c10[0]["source_note"] == SOURCE_NOTE and c11[0]["source_note"] == SOURCE_NOTE
    assert not any("cl. 10" in i["ref"] and "cl. 11" in i["ref"] for i in emap["items"])


def test_every_iso_26262_6_number_carries_the_mark(emap):
    """Design 1.6 / D-10: Part 6 clause and table numbers come from secondary sources and carry the mark."""
    for item in emap["items"]:
        if "ISO 26262-6" in item["ref"]:
            assert item.get("source_note") == SOURCE_NOTE, item["ref"]
        if "source_note" in item:
            assert item["source_note"] == SOURCE_NOTE


def test_merged_new_items_appear_exactly_once(emap):
    for prefix, status in MERGED:
        found = _items(emap, prefix)
        assert len(found) == 1, (prefix, [i["ref"] for i in found])
        assert found[0]["status"] == status, (prefix, found[0]["status"])
    # the existing ISO 26262-8:2018 cl. 6 item is updated, not added a second time
    part8_6 = _items(emap, "ISO 26262-8:2018 cl. 6 ")
    assert len(part8_6) == 1 and part8_6[0]["status"] == "partial"
    assert "content sha256" in part8_6[0]["evidence"] and "D-12" in part8_6[0]["evidence"]
    # nothing of the old map is lost: the twelve existing topics are still there
    for prefix in ("ISO 26262-6:2018 cl. 9 (", "ISO 26262-8:2018 cl. 11 ", "Automotive SPICE 4.0 SWE.4 ",
                   "Automotive SPICE 4.0 SWE.5 ", "Automotive SPICE 4.0 SWE.6 ", "Automotive SPICE 4.0 SUP.8 ",
                   "Thermal model / temperature dynamics"):
        assert len(_items(emap, prefix)) == 1, prefix


def test_the_approval_wording_follows_the_machine_files(emap):
    """The map is rendered word for word into every report, so what it says about the approval entries must be the
    state of the machine files (review of 2026-11-10: two items still said that the entries wait for the team lead's
    review after the confirmed entries had been applied)."""
    concept = yaml.safe_load((ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml").read_text(encoding="utf-8"))
    safety = yaml.safe_load((ROOT / "requirements" / "REQSET-M50T-3S4P-SAFETY-V0.yaml").read_text(encoding="utf-8"))
    entries = list(concept["safety_concept"]["approvals"]) + list(safety["reqset"]["approvals"])
    text = " ".join(i[k] for i in emap["items"] for k in FIELDS)
    pending = re.compile(r"wait(?:s|ing)? for (?:the )?team lead|until the team lead has reviewed|no approval entries yet",
                         re.IGNORECASE)
    part8_6 = _items(emap, "ISO 26262-8:2018 cl. 6 ")[0]["evidence"]
    part3 = _items(emap, "ISO 26262-3:2018 cl. 5-7 ")[0]["evidence"]
    if entries and all(e.get("date") for e in entries):
        dates = {e["date"] for e in entries}
        assert len(dates) == 1, dates
        (date,) = dates
        assert not pending.search(text), pending.search(text)
        assert f"The team lead confirmed the approval entries of the safety concept and of " \
               f"REQSET-M50T-3S4P-SAFETY-V0 on {date}" in part8_6
        assert f"approval entries confirmed by the team lead on {date}" in part3
        # the reason for 'partial' is one that holds while the entries are in force
        assert "Partial: one person holds both approval roles (decision D-12)" in part8_6
        assert "approval stale" in part8_6
    else:                                                                    # entries removed or not dated again
        assert "confirmed" not in part8_6 + part3


def test_regulation_items_state_the_surrogate(emap):
    for prefix in ("Regulation acceptance criteria", "Regulation protection tests"):
        item = _items(emap, prefix)[0]
        assert "The 3S4P pack (max 12.6 V) is a low-voltage surrogate, not a high-voltage REESS." in item["evidence"]


def test_no_recommendation_levels_and_no_forbidden_words(emap, raw):
    assert "++" not in raw and "highly recommended" not in raw.lower()
    assert not re.search(r"\b(recommended|highly)\b", " ".join(i[k] for i in emap["items"] for k in FIELDS), re.I)
    # the item texts, field by field as the report renders them
    assert find_forbidden_in(emap["items"]) == []
    # the disclaimer is exempt only as the registered negated sentence
    assert find_forbidden(emap["disclaimer"]) == []
    assert any(rel == "docs/standards_evidence_map.yaml" and s in " ".join(emap["disclaimer"].split())
               for rel, s in REPOSITORY_DISCLAIMERS)
    assert find_forbidden(emap["disclaimer"], exemptions=()) != []
    # and the whole file, comments included
    assert find_forbidden(raw) == []


def test_iso_is_cited_by_number_only(emap):
    """No quoted text from a standard: an item has no quote field and quotes no passage (an opening quote mark
    followed by 40 or more characters up to the closing one)."""
    for item in emap["items"]:
        assert "quote" not in item
        for k in FIELDS:
            assert not re.search(r"(?:^|[\s(:])[\"'“‘][^\"'”’]{40,}[\"'”’]", item[k]), (item["ref"], k)


def test_disclaimer_is_unchanged(emap):
    assert " ".join(emap["disclaimer"].split()) == (
        "Selected ISO 26262 / Automotive SPICE verification principles applied as engineering practice. "
        "No conformity, ASIL, TCL or capability-level claim is made; nothing here is certification evidence.")


def test_report_section_7_renders_every_item_once(tmp_path, emap):
    from bms_core.report import build_report

    out = build_report(out=tmp_path / "report.html")
    page = out.read_text(encoding="utf-8")
    assert "7. Standards evidence map" in page and "No conformity" in page
    section = page[page.index("7. Standards evidence map"):]
    for item in emap["items"]:
        assert section.count(str(escape(item["ref"]))) == 1, item["ref"]           # escaped as Jinja does
    assert "{{" not in page and "{%" not in page
    assert find_forbidden(page, html=True) == []
