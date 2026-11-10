"""bms_core.safety_vocab: the fixed status words (design 9.5 test 10), the fixed sentences, and the quote-aware
forbidden-word scanner (the scanner part of design 9.5 test 8; decision D-17).

The lists and words are pinned in the module; these tests compare them with the decision record (the
``status_words`` block of docs/safety/requirements_draft.yaml, revision 3) and with the design text, so a drift on
either side fails here.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from bms_core.safety_vocab import (
    ABNORMAL_SETTING_EN, ABNORMAL_SETTING_KO, CALIBRATION_SENTENCE, DEFAULT_LISTS, DEV11_LABEL, DISCLAIMER_EN,
    DISCLAIMER_KO, EXEMPT_NAMES, EXEMPT_SENTENCES, FILE_EXEMPTIONS, MAP_KEY_TO_STATUS, REPOSITORY_DISCLAIMERS,
    SETTING_ENVELOPE_REASON, STATUS_CSS, STATUS_EN, STATUS_KO, STATUS_MEANING, SURROGATE_NOTE, VERDICTS,
    abnormal_settings_line, exemptions_for, find_forbidden, find_forbidden_in, html_segments, lists_from_status_words,
    normalise, reference_spans, status_label, verdict_label,
)

ROOT = Path(__file__).resolve().parents[2]
SAFETY_DOCS = ROOT / "docs" / "safety"
MACHINE_CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
EVIDENCE_MAP = ROOT / "docs" / "standards_evidence_map.yaml"


def _concept_doc() -> dict:
    """Document 1 of the decision record (revision 3)."""
    return next(yaml.safe_load_all((SAFETY_DOCS / "requirements_draft.yaml").read_text(encoding="utf-8")))


def _design() -> str:
    return (SAFETY_DOCS / "design_ev_bms_safety.md").read_text(encoding="utf-8")


def _blockquotes(section: str) -> list[str]:
    blocks, cur = [], []
    for line in section.splitlines():
        if line.startswith(">"):
            cur.append(line[1:].strip())
        elif cur:
            blocks.append(" ".join(cur))
            cur = []
    if cur:
        blocks.append(" ".join(cur))
    return blocks


def _words(findings: list[dict]) -> list[str]:
    return [f["word"] for f in findings]


# ----------------------------------------------------------------------------------------------- test 10
def test_korean_status_words_are_exactly_the_d17_words():
    assert STATUS_EN == ("evidence generated", "partial", "missing", "not applicable in SIL")
    assert [STATUS_KO[w] for w in STATUS_EN] == ["증거 생성됨", "증거 일부", "증거 없음", "SIL 적용 불가"]
    assert set(STATUS_KO) == set(STATUS_EN)
    for en, ko in STATUS_KO.items():
        assert status_label(en) == en and status_label(en, "ko") == ko


def test_status_label_maps_every_data_key_and_nothing_else():
    assert set(MAP_KEY_TO_STATUS) == {"generated", "evidence_generated", "partial", "missing", "not_applicable",
                                      "not_applicable_in_sil"}
    assert status_label("generated") == "evidence generated" and status_label("evidence_generated", "ko") == "증거 생성됨"
    assert status_label("not_applicable") == "not applicable in SIL"
    assert status_label("not_applicable_in_sil", lang="ko") == "SIL 적용 불가"
    assert status_label("partial", "ko") == "증거 일부" and status_label("missing", "ko") == "증거 없음"
    for bad in ("compliant", "Partial", "MISSING", "not applicable", "n/a", "", "PASS", "FAIL", "INCONCLUSIVE",
                "evidence_missing", "부분 충족", "부분 적합", "준수", None, 3):
        with pytest.raises(ValueError):
            status_label(bad)
        with pytest.raises(ValueError):
            status_label(bad, "ko")
    with pytest.raises(ValueError):
        status_label("partial", lang="de")


def test_verdict_words_stay_english_on_every_screen():
    assert VERDICTS == ("PASS", "FAIL", "INCONCLUSIVE")
    for v in VERDICTS:
        assert verdict_label(v) == v and verdict_label(v, "ko") == v
    for bad in ("pass", "합격", "OK", "NOT_COVERED", None):
        with pytest.raises(ValueError):
            verdict_label(bad, "ko")


def test_glossary_tables_cover_exactly_the_four_words():
    assert set(STATUS_MEANING) == set(STATUS_EN) == set(STATUS_CSS)
    assert sorted(STATUS_CSS.values()) == ["ev-generated", "ev-missing", "ev-na", "ev-partial"]
    # the glossary itself is clean wording
    for text in STATUS_MEANING.values():
        assert find_forbidden(text) == []


# ----------------------------------------------------------------------------------------------- pinned to D-17
def test_lists_and_words_equal_the_status_words_of_the_decision_record():
    sw = _concept_doc()["safety_concept"]["status_words"]
    assert sw["status"] == "approved"                     # D-17
    assert list(STATUS_EN) == sw["en"]
    assert [STATUS_KO[w] for w in STATUS_EN] == sw["ko"]
    assert list(VERDICTS) == sw["verdict_words"]["en"]
    assert lists_from_status_words(sw) == DEFAULT_LISTS
    assert DEFAULT_LISTS["anywhere_en"] == sw["forbidden_anywhere_en"] and len(DEFAULT_LISTS["anywhere_en"]) == 13
    assert DEFAULT_LISTS["near_reference_en"] == sw["forbidden_near_reference_en"] == [
        "meets", "fulfils", "fulfills", "satisfies", "passes"]
    assert DEFAULT_LISTS["anywhere_ko"] == sw["forbidden_anywhere_ko"] and len(DEFAULT_LISTS["anywhere_ko"]) == 7
    # the exemption D-17 names as a procedure name
    assert "안전성 인증" in sw["exemptions"] and "안전성 인증" in EXEMPT_NAMES


def test_lists_equal_the_machine_concept():
    """The machine copy of the concept (requirements/safety/SC-M50T-3S4P-V0.yaml) carries the same lists. The file is
    part of the tree: a missing or broken file fails here (no silent pass)."""
    assert MACHINE_CONCEPT.is_file(), MACHINE_CONCEPT
    doc = yaml.safe_load(MACHINE_CONCEPT.read_text(encoding="utf-8"))
    sw = doc["safety_concept"]["status_words"]
    assert lists_from_status_words(sw) == DEFAULT_LISTS
    assert list(STATUS_EN) == sw["en"] and [STATUS_KO[w] for w in STATUS_EN] == sw["ko"]


def test_d20_terms_equal_the_decision_record():
    ab = _concept_doc()["threshold_setup"]["abnormal_setting"]
    assert ab["ui_term"] == {"en": ABNORMAL_SETTING_EN, "ko": ABNORMAL_SETTING_KO}
    assert ABNORMAL_SETTING_KO == "비정상 설정" and ABNORMAL_SETTING_EN == "abnormal setting"
    assert ab["check_row"]["reason"] == SETTING_ENVELOPE_REASON
    decisions = normalise((SAFETY_DOCS / "decisions.md").read_text(encoding="utf-8"))
    assert f'reason "{SETTING_ENVELOPE_REASON}"' in decisions                       # D-20 item 4
    assert "(Korean UI term: 비정상 설정)" in decisions
    assert abnormal_settings_line(2) == "abnormal settings: 2"
    assert abnormal_settings_line(1, "ko") == "비정상 설정 1건"
    with pytest.raises(ValueError):
        abnormal_settings_line(1, "jp")


def test_disclaimers_are_design_1_3_verbatim():
    design = _design()
    section = design[design.index("### 1.3 Disclaimer"):design.index("### 1.4 Scope")]
    assert _blockquotes(section) == [DISCLAIMER_EN, DISCLAIMER_KO]


def test_fixed_sentences_are_in_the_decision_record():
    design = normalise(_design())
    assert f'The report says: "{CALIBRATION_SENTENCE}"' in design                  # design 5.5
    assert f'"{DEV11_LABEL}" (DEV-11)' in design                                   # design 4.4
    assert f'the reason "{SETTING_ENVELOPE_REASON}"' in design                     # design 4.4.1
    decisions = normalise((SAFETY_DOCS / "decisions.md").read_text(encoding="utf-8"))
    assert f'"{SURROGATE_NOTE}"' in decisions                                      # D-06 8-6
    assert DEV11_LABEL in decisions
    for text in (CALIBRATION_SENTENCE, DEV11_LABEL, SETTING_ENVELOPE_REASON, SURROGATE_NOTE,
                 ABNORMAL_SETTING_EN, ABNORMAL_SETTING_KO, abnormal_settings_line(3), abnormal_settings_line(3, "ko")):
        assert find_forbidden(text) == [], text


# ----------------------------------------------------------------------------------------------- test 8: scanner
def test_every_english_anywhere_word_is_flagged():
    for w in DEFAULT_LISTS["anywhere_en"]:
        if "..." in w:
            continue
        found = find_forbidden(f"The evidence package is {w} today.")
        assert _words(found) == [w], (w, found)
        assert found[0]["list"] == "anywhere_en" and w.split()[0].lower() in found[0]["context"].lower()
        assert _words(find_forbidden(f"THE PACKAGE IS {w.upper()}.")) == [w]           # case-insensitive
    # a space and a hyphen are interchangeable inside an entry
    assert _words(find_forbidden("the type-approval of the pack")) == ["type approval"]
    assert _words(find_forbidden("the pack is type approved")) == ["type-approved"]
    assert _words(find_forbidden("non-compliant settings")) == ["compliant"]
    # word boundaries: other words that merely contain a listed word are not flagged
    assert find_forbidden("M50T conformance run; certify; compliantly") == []


def test_asil_achieved_is_flagged_within_four_words():
    assert _words(find_forbidden("ASIL D achieved")) == ["ASIL ... achieved"]
    assert _words(find_forbidden("ASIL-D achieved")) == ["ASIL ... achieved"]
    assert _words(find_forbidden("the ASIL D level is achieved")) == ["ASIL ... achieved"]
    assert _words(find_forbidden("the team achieved ASIL D")) == ["ASIL ... achieved"]
    assert find_forbidden("ASIL D was one of the values achieved") == []           # 'achieved' 6 words after
    assert find_forbidden("ASIL D, assumed") == [] and find_forbidden("the budget was achieved") == []


@pytest.mark.parametrize("ref", ["UN R100 6.7", "ISO 26262-6:2018", "ISO 26262-8:2018 9.4.2", "cl. 9.4.4",
                                 "KMVSS 제18조의3", "GB 38031-2025 5.2.14", "ECE/TRANS/WP.29/2020/109", "Annex 9G",
                                 "Table 9", "Part 6", "자동차관리법 제30조의7", "Automotive SPICE 4.0 SWE.4"])
def test_near_reference_words_are_flagged_within_eight_words(ref):
    for w in DEFAULT_LISTS["near_reference_en"]:
        filler7 = " ".join(f"x{i}" for i in range(7))
        filler8 = " ".join(f"x{i}" for i in range(8))
        assert _words(find_forbidden(f"The DUT {w} {filler7} {ref}")) == [w]       # 8 words apart
        assert find_forbidden(f"The DUT {w} {filler8} {ref}") == []                # 9 words apart
        assert _words(find_forbidden(f"{ref} {filler7} {w}")) == [w]
        assert find_forbidden(f"{ref} {filler8} {w}") == []
        assert find_forbidden(f"The DUT {w} the requirement row.") == []           # no reference: not flagged
        found = find_forbidden(f"It {w} {ref}.")
        assert found and found[0]["list"] == "near_reference_en"


def test_reference_pattern_finds_the_reference_kinds():
    refs = reference_spans("ISO 26262-6:2018 cl. 9.4.4, Table 9; UN R100 6.7.2.1; GB 38031-2025 5.2.14; "
                           "ECE/TRANS/WP.29/2020/109; 자동차관리법 제30조의7; KMVSS 시행세칙 별표1 제48호; Annex 9G; "
                           "Annex C; Part 6; clause 7; R100; UN Regulation No. 100")
    for r in ("ISO 26262-6:2018 cl. 9.4.4", "Table 9", "UN R100 6.7.2.1", "GB 38031-2025 5.2.14",
              "ECE/TRANS/WP.29/2020/109", "자동차관리법", "제30조의7", "KMVSS", "시행세칙", "별표1", "제48호",
              "Annex 9G", "Annex C", "Part 6", "clause 7", "R100", "Regulation No. 100"):
        assert r in refs, (r, refs)
    # resistances, tick counts and plain numbers are no references
    assert reference_spans("R0 26.30 mOhm, R1 15.03 mOhm; part of the run; table of 9 rows; cl /W4") == []


def test_every_korean_word_is_flagged_as_a_substring():
    for w in DEFAULT_LISTS["anywhere_ko"]:
        assert _words(find_forbidden(f"이 결과는 {w}입니다")) == [w]
        assert _words(find_forbidden(f"재{w}성 판정")) == [w]                      # inside a longer word
    assert _words(find_forbidden("적합성 확인")) == ["적합"]
    assert _words(find_forbidden("부분 충족 / 부분 적합 / 준수")) == ["충족", "적합", "준수"]


def test_procedure_name_is_exempt_but_the_word_elsewhere_is_not():
    assert find_forbidden("정부의 안전성 인증 절차 (자동차관리법 제30조의7)") == []
    assert find_forbidden("구동축전지 안전성 인증") == []
    assert _words(find_forbidden("안전성 인증 절차와 별도로 이 BMS는 인증을 받았다")) == ["인증"]
    assert _words(find_forbidden("안전성 인증", names=())) == ["인증"]


def test_marked_regulation_quotes_are_exempt_unmarked_text_is_not():
    quote = "제112조의14: 구동축전지는 제18조의3 각 호의 기준에 적합해야 한다"
    assert find_forbidden(f'<p>KMVSS <q class="reg-quote">{quote}</q></p>', html=True) == []
    assert find_forbidden(f'<blockquote class="reg-quote">{quote}</blockquote>', html=True) == []
    assert find_forbidden(f'<blockquote class="quote reg-quote">{quote}</blockquote>', html=True) == []
    # the same words outside a marked quote are flagged
    assert _words(find_forbidden(f"<p>KMVSS {quote}</p>", html=True)) == ["적합"]
    assert _words(find_forbidden(f"<blockquote>{quote}</blockquote>", html=True)) == ["적합"]
    assert _words(find_forbidden(f'<div class="reg-quote">{quote}</div>', html=True)) == ["적합"]
    assert _words(find_forbidden(quote)) == ["적합"]                               # plain text has no markup
    # text after a marked quote is scanned again
    html = f'<p><q class="reg-quote">{quote}</q> and the pack is compliant</p>'
    assert _words(find_forbidden(html, html=True)) == ["compliant"]


def test_disclaimers_are_exempt_only_verbatim():
    assert find_forbidden(DISCLAIMER_EN) == [] and find_forbidden(DISCLAIMER_KO) == []
    assert _words(find_forbidden(DISCLAIMER_EN, exemptions=())) == ["compliance", "certification"]
    assert sorted(_words(find_forbidden(DISCLAIMER_KO, exemptions=()))) == ["인증", "인증", "적합"]
    # the evidence-map disclaimer, as the report renders it
    disclaimer = yaml.safe_load(EVIDENCE_MAP.read_text(encoding="utf-8"))["disclaimer"]
    assert find_forbidden(disclaimer) == []
    assert find_forbidden(disclaimer, exemptions=(DISCLAIMER_EN, DISCLAIMER_KO, disclaimer)) == []
    assert sorted(_words(find_forbidden(disclaimer, exemptions=()))) == ["certification", "conformity"]
    # an edited disclaimer sentence is no longer exempt
    edited = DISCLAIMER_EN.replace("It does not certify", "It does certify")
    assert _words(find_forbidden(edited)) == ["compliance", "certification"]
    # exempt in HTML too, also when the renderer wraps lines or splits the paragraph
    assert find_forbidden(f'<div class="disclaimer">{DISCLAIMER_EN}</div>', html=True) == []
    halves = DISCLAIMER_EN.split(" The platform produces ")
    assert find_forbidden(f"<p>{halves[0]}</p><p>The platform produces {halves[1]}</p>", html=True) == []
    assert find_forbidden(DISCLAIMER_KO.replace(" ", "\n   ")) == []
    # an exempt sentence does not exempt the rest of the text
    assert _words(find_forbidden(DISCLAIMER_EN + " This report is compliant.")) == ["compliant"]


def test_repository_disclaimers_are_registered_verbatim():
    def clean(text: str) -> str:
        return normalise(text)

    for rel, sentence in REPOSITORY_DISCLAIMERS:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert clean(sentence) in clean(text), (
            f"{rel} no longer contains the registered disclaimer {sentence!r}: whoever rewords it must update "
            "REPOSITORY_DISCLAIMERS in bms_core/safety_vocab.py in the same change (a negated sentence stays exempt "
            "only verbatim)")
        assert find_forbidden(sentence) == [], sentence
        assert find_forbidden(sentence, exemptions=()) != [], f"{sentence!r} needs no exemption"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    line = next(l for l in readme.splitlines() if "It issues no certification" in l)
    assert find_forbidden(line) == []


def test_default_exemptions_are_whole_negated_sentences():
    """A default exemption is a whole sentence with its own negation. A fragment such as 'complete ISO 26262
    compliance or Automotive SPICE assessment' (a list item of PROJECT_DIRECTION.md, negated only by its heading)
    would exempt a positive claim that contains it (review of 2026-11-10)."""
    claim = "This release provides complete ISO 26262 compliance or Automotive SPICE assessment."
    assert _words(find_forbidden(claim)) == ["compliance"]
    for _, sentence in REPOSITORY_DISCLAIMERS:
        assert re.search(r"\b(no|not|never)\b|않", sentence, re.IGNORECASE), sentence
        assert sentence[0].isupper() or not sentence[0].isascii(), sentence
    for rel, entries in FILE_EXEMPTIONS.items():
        for _, fragment in entries:
            assert fragment not in EXEMPT_SENTENCES
            assert _words(find_forbidden(f"The platform gives {fragment}.")) != [], fragment


def test_file_exemptions_hold_only_for_their_own_file_and_stand_under_their_heading():
    for rel, entries in FILE_EXEMPTIONS.items():
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert find_forbidden(text, exemptions=exemptions_for(rel)) == [], rel
        assert find_forbidden(text) != [], f"{rel} needs no file exemption any more"
        lines = text.splitlines()
        for heading, fragment in entries:
            at = next(i for i, ln in enumerate(lines) if fragment in normalise(ln))
            above = [ln for ln in lines[:at] if ln.startswith("#")]
            assert above and above[-1].strip() == heading, (rel, fragment, above[-1:])
        assert exemptions_for(rel) == exemptions_for(rel.replace("/", "\\"))
    assert exemptions_for("README.md") == EXEMPT_SENTENCES


def test_verdict_words_are_never_flagged():
    for v in VERDICTS:
        for text in (v, v.lower(), f"{v} per UN R100 6.7", f"판정 {v} (ISO 26262-6:2018 cl. 9)"):
            assert find_forbidden(text) == [], text
    assert find_forbidden("<td><span class='badge PASS'>PASS</span></td><td>UN R100 6.7</td>", html=True) == []
    assert find_forbidden("PASS 166 / FAIL 0 / INCONCLUSIVE 8 against ISO 26262-6:2018 Table 7 entry 1j") == []


def test_recommendation_level_marks_are_flagged():
    assert _words(find_forbidden("Table 7 entry 1j: ++")) == ["++"]
    assert _words(find_forbidden("(++)")) == ["++"]
    assert _words(find_forbidden("this method is Highly\n recommended for ASIL D")) == ["highly recommended"]
    assert find_forbidden("C++ and i++ are code") == []
    assert find_forbidden("Table 7 entry 1j: ++", marks=()) == []
    found = find_forbidden("Table 7 entry 1j: ++")
    assert found[0]["list"] == "recommendation_level"


def test_html_mode_strips_tags_decodes_entities_and_keeps_cells_apart():
    assert _words(find_forbidden("<p>compli&#97;nce</p>", html=True)) == ["compliance"]
    assert _words(find_forbidden("<p>The DUT <b>meets</b> <code>UN R100</code> 6.7</p>", html=True)) == ["meets"]
    table = "<table><tr><td>meets</td><td>UN R100 6.7</td></tr></table>"
    assert find_forbidden(table, html=True) == []                                # separate cells
    assert _words(find_forbidden(table)) == ["meets"]                               # as plain text it is one line
    assert find_forbidden("<style>.compliance{color:red}</style><script>var certified=1;</script>", html=True) == []
    assert html_segments("<p>a <i>b</i> c</p><td>d</td>line<br>break") == ["a b c", "d", "line break"]


def test_plain_text_paragraphs_and_markup_are_handled():
    # a blank line separates paragraphs: no near-reference across them
    assert find_forbidden("It meets the row.\n\nUN R100 6.7 is cited.") == []
    assert find_forbidden("It meets the row.\r\n\r\nUN R100 6.7 is cited.") == []
    assert find_forbidden("# It meets the row.\n#\n# UN R100 6.7 is cited.") == []
    assert _words(find_forbidden("It meets the row\nUN R100 6.7 is cited.")) == ["meets"]
    assert _words(find_forbidden("It meets the row\r\nUN R100 6.7 is cited.")) == ["meets"]
    # markdown and comment markers are not words
    assert normalise("> a **b**\n> `c`\n# d") == "a b c d"
    assert find_forbidden("> It issues no certification or\n> capability-level claims.") == []


def test_find_forbidden_in_walks_data_and_skips_quote_fields():
    data = {"rows": [{"id": "R100-6.7", "note": "the pack is compliant", "quote": "적합해야 한다"},
                     {"id": "x", "text": ["fine", "부합"]}], "disclaimer": DISCLAIMER_EN}
    found = find_forbidden_in(data, skip_keys=("quote",))
    assert [(f["path"], f["word"]) for f in found] == [("rows[0].note", "compliant"), ("rows[1].text[1]", "부합")]
    assert len(find_forbidden_in(data)) == 3


def test_scanner_arguments():
    assert find_forbidden(None) == [] and find_forbidden("") == []
    with pytest.raises(TypeError):
        find_forbidden(b"compliant")
    with pytest.raises(ValueError):
        find_forbidden("x", lists={"forbidden_anywhere_en": ["x"]})
    assert _words(find_forbidden("foo and bar", lists={"anywhere_en": ["bar"]})) == ["bar"]
    assert find_forbidden("the pack is compliant", lists={"anywhere_ko": ["적합"]}) == []


def test_module_imports_nothing_heavy_and_reads_no_file():
    """Importing the vocabulary pulls in no oracle, DUT, report or UI module and opens no data file."""
    code = (
        "import sys\n"
        "opened = []\n"
        "def hook(event, args):\n"
        "    if event == 'open' and args and isinstance(args[0], str):\n"
        "        opened.append(args[0])\n"
        "sys.addaudithook(hook)\n"
        "import bms_core.safety_vocab\n"
        "import json\n"
        "mods = sorted(m for m in sys.modules if m.startswith(('bms_core', 'app', 'streamlit', 'yaml', 'numpy')))\n"
        "data = [p for p in opened if not p.endswith(('.py', '.pyc', '.pth'))]\n"
        "print(json.dumps({'mods': mods, 'data': data}))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    out = subprocess.run([sys.executable, "-P", "-c", code], capture_output=True, text=True, env=env, cwd=str(ROOT),
                         timeout=120)
    assert out.returncode == 0, out.stderr
    res = json.loads(out.stdout.strip().splitlines()[-1])
    assert res["mods"] == ["bms_core", "bms_core.safety_vocab"], res["mods"]
    assert not [p for p in res["data"] if re.search(r"\.(ya?ml|md|json|txt|csv)$", p)], res["data"]
