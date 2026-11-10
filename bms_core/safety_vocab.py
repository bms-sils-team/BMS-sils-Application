"""Fixed wording of the safety-concept evidence (decision D-17) and a quote-aware forbidden-word scanner.

Everything a report, a UI page, a static rule or a test needs to word a statement about a standard or a
regulation lives here, so that there is one list:

* the four status words in English and Korean (design section 0, D-17) and the three verdict words, which stay
  English on every screen, Korean ones included (D-17);
* the fixed sentences: the disclaimer of design 1.3 in both languages, the calibration sentence of design 5.5 and
  8.3, the DEV-11 label of design 4.4, the D-20 terms (abnormal setting / 비정상 설정 and the reason text of the
  envelope check row) and the D-06 surrogate sentence;
* the D-17 forbidden-word lists, pinned to the ``status_words`` block of the safety concept (revision 3 of
  docs/safety/requirements_draft.yaml; tests/python/test_safety_vocab.py compares them), with the exemptions D-17
  names: the disclaimer sentences, text inside a marked regulation quote, and regulation, clause and procedure
  names. The repository's existing negated disclaimer sentences (README.md and others, ``REPOSITORY_DISCLAIMERS``)
  are registered as exact exemptions as well (critique C16): rewording a negation away is not the remedy. Text
  negated only by the heading above it is exempt only while its own file is scanned (``FILE_EXEMPTIONS``,
  ``exemptions_for``);
* ``find_forbidden``, the scanner of design 9.5 test 8 (also used for the SR-15 vocabulary rule).

Pure Python: importing this module reads no file and imports nothing from the oracle, the DUT code, the report or
the UI.

Scanner rules (``find_forbidden``):

* Text is scanned per segment: in plain text a segment is a paragraph (blank lines separate them); with
  ``html=True`` the tags are stripped, character references decoded, and a segment is the text of one block-level
  element (a paragraph, a table cell, a list item, ...). Inline markup (``<b>``, ``<code>``, ``<span>``, ...) does not
  split a segment, so ``<b>meets</b> UN R100`` is one phrase. ``<script>`` and ``<style>`` are skipped, and so is the
  content of a marked regulation quote, ``<blockquote class="reg-quote">`` or ``<q class="reg-quote">``. An unmarked
  quote is scanned like any other text.
* Before matching, markup that is not wording is removed: line-leading comment and quote markers (``#``, ``>``),
  ``**``, ``__`` and backticks; runs of whitespace become one space. Words are the whitespace-separated tokens of
  the result.
* English words of ``anywhere_en`` match case-insensitively on word boundaries; a space and a hyphen are
  interchangeable inside an entry ("type approval" also matches "type-approval"). The entry "ASIL ... achieved"
  matches "ASIL" and "achieved" at most 4 words apart, in either order ("ASIL D achieved", "achieved ASIL D").
* Words of ``near_reference_en`` match the same way, but only when they are at most 8 words away from a match of
  ``REFERENCE_RE`` (a standard, regulation or clause reference): "meets" followed by 7 other words and then
  "UN R100" is flagged, with 8 other words in between it is not.
* Korean words of ``anywhere_ko`` match as substrings (so 적합성 and 부적합 are flagged too).
* The recommendation-level marks of ISO tables, a stand-alone "++" (not "C++") and "highly recommended", are
  flagged anywhere (design 1.6: recommendation levels are never restated).
* A match that lies inside an exemption is not reported: an exemption sentence (or one whole sentence of it) that
  occurs verbatim, apart from whitespace and the markup above, or a name of ``EXEMPT_NAMES``.
* The verdict words PASS / FAIL / INCONCLUSIVE are on no list and are never flagged.
"""

from __future__ import annotations

import bisect
import re
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping, Sequence

# ----------------------------------------------------------------------------------------------- status words
#: The four status words (design section 0, decision D-17). A status says how complete the evidence is.
STATUS_EN = ("evidence generated", "partial", "missing", "not applicable in SIL")

#: The fixed Korean status words (D-17). No other translation may be used.
STATUS_KO = {
    "evidence generated": "증거 생성됨",
    "partial": "증거 일부",
    "missing": "증거 없음",
    "not applicable in SIL": "SIL 적용 불가",
}

#: Status keys used in data files (the standards evidence map, the regulation map ``reachable``) -> English word.
MAP_KEY_TO_STATUS = {
    "generated": "evidence generated",
    "evidence_generated": "evidence generated",
    "partial": "partial",
    "missing": "missing",
    "not_applicable": "not applicable in SIL",
    "not_applicable_in_sil": "not applicable in SIL",
}

#: What each status word means (design section 0); for a glossary next to the statuses.
STATUS_MEANING = {
    "evidence generated": "every evidence item the profile asks for exists (verdicts shown next to it)",
    "partial": "some evidence exists, some is missing or INCONCLUSIVE",
    "missing": "no evidence yet",
    "not applicable in SIL": "cannot be evidenced on the host platform",
}

#: Neutral CSS classes of the status badges (design 8.3: a status is never drawn with a verdict colour).
STATUS_CSS = {
    "evidence generated": "ev-generated",
    "partial": "ev-partial",
    "missing": "ev-missing",
    "not applicable in SIL": "ev-na",
}

#: Verdict words. They stay English on every screen, also on Korean ones, without a translation (D-17).
VERDICTS = ("PASS", "FAIL", "INCONCLUSIVE")

LANGS = ("en", "ko")


def _check_lang(lang: str) -> None:
    if lang not in LANGS:
        raise ValueError(f"unknown language {lang!r}: use one of {', '.join(LANGS)}")


def status_label(status: str, lang: str = "en") -> str:
    """The fixed word for a status: ``status`` is a key of MAP_KEY_TO_STATUS or one of STATUS_EN.

    ``lang='en'`` gives the English word, ``lang='ko'`` the fixed Korean word. Anything else raises ValueError, so a
    status can never be shown with an invented word (D-17).
    """
    _check_lang(lang)
    if isinstance(status, str) and status in STATUS_EN:
        word = status
    elif isinstance(status, str) and status in MAP_KEY_TO_STATUS:
        word = MAP_KEY_TO_STATUS[status]
    else:
        raise ValueError(f"not a status word or status key: {status!r} (allowed: {', '.join(STATUS_EN)}; "
                         f"keys {', '.join(MAP_KEY_TO_STATUS)})")
    return word if lang == "en" else STATUS_KO[word]


def verdict_label(verdict: str, lang: str = "en") -> str:
    """A verdict as shown on screen: always the English word, in every language (D-17). Anything else raises."""
    _check_lang(lang)
    if verdict not in VERDICTS:
        raise ValueError(f"not a verdict: {verdict!r} (allowed: {', '.join(VERDICTS)})")
    return verdict


# ----------------------------------------------------------------------------------------------- fixed texts
#: Disclaimer of design 1.3, verbatim (one paragraph).
DISCLAIMER_EN = (
    "This is a university capstone verification platform. The safety goals, ASIL values, fault tolerant time "
    "intervals, hazard limits, detection thresholds and time budgets in this safety concept are team-authored "
    "assumptions, each marked as approved by the team or as DRAFT; the platform does not determine or judge them. "
    "The platform produces software verification evidence and maps it to clauses of ISO 26262:2018 and of vehicle "
    "regulations. It does not certify, type-approve or homologate anything, it makes no compliance, ASIL, TCL or "
    "capability-level claim, and nothing it produces is certification evidence. Statements about standards and "
    "regulations use only: evidence generated / partial / missing / not applicable in SIL."
)

#: Korean UI version of the disclaimer, design 1.3 verbatim.
DISCLAIMER_KO = (
    "이 플랫폼은 대학 캡스톤 검증 플랫폼입니다. 이 안전 개념의 안전 목표, ASIL, FTTI, 위험 한계, 검출 임계값과 "
    "시간 예산은 팀이 작성한 가정이며(값마다 팀 승인 또는 초안으로 표시), 플랫폼은 이를 결정하거나 판단하지 "
    "않습니다. 플랫폼은 소프트웨어 검증 증거를 만들고 ISO 26262:2018 및 차량 규정의 조항에 대응시킬 뿐, 어떠한 "
    "인증·형식승인·적합 판정도 하지 않으며 그 결과물은 인증 증거가 아닙니다. 표준과 규정에 대한 상태는 증거 "
    "생성됨 / 증거 일부 / 증거 없음 / SIL 적용 불가로만 표시합니다."
)

#: Sentence shown above the requirement hierarchy (design 5.5 and 8.3).
CALIBRATION_SENTENCE = ("PASS shows the DUT logic with this calibration; the calibration values are verified by "
                        "review only (ISO 26262-6:2018 Annex C)")

#: Label of every tier-2 result (design 4.4, DEV-11).
DEV11_LABEL = "verified with the v2 safety calibration profile; concurrent operation with tier 1 not verified"

#: D-20 term for a setting on the unsafe side of its envelope bound (English, and the Korean UI term).
ABNORMAL_SETTING_EN = "abnormal setting"
ABNORMAL_SETTING_KO = "비정상 설정"

#: Reason text of every CHK-SETTING-ENVELOPE row (D-20 item 4).
SETTING_ENVELOPE_REASON = "setting outside the cell-specification safety envelope"

#: D-06 surrogate sentence, stated on every regulation row.
SURROGATE_NOTE = "The 3S4P pack (max 12.6 V) is a low-voltage surrogate, not a high-voltage REESS."


def abnormal_settings_line(n: int, lang: str = "en") -> str:
    """The separate count line of abnormal settings that is shown beside the DUT counts (critique C6):
    'abnormal settings: 2' or '비정상 설정 2건'."""
    _check_lang(lang)
    n = int(n)
    return f"abnormal settings: {n}" if lang == "en" else f"{ABNORMAL_SETTING_KO} {n}건"


# ----------------------------------------------------------------------------------------------- forbidden words
#: The D-17 lists, pinned to ``safety_concept.status_words`` of the safety concept (revision 3):
#: 13 English words forbidden anywhere, 5 forbidden near a standard, regulation or clause reference, 7 Korean words.
#: Treat as read-only.
DEFAULT_LISTS = {
    "anywhere_en": ["compliant", "compliance", "complies", "comply", "conforms", "conformity", "certified",
                    "certification", "homologated", "homologation", "type-approved", "type approval",
                    "ASIL ... achieved"],
    "near_reference_en": ["meets", "fulfils", "fulfills", "satisfies", "passes"],
    "anywhere_ko": ["적합", "인증", "준수", "충족", "합격", "만족", "부합"],
}

#: Keys of ``safety_concept.status_words`` that hold the lists, by DEFAULT_LISTS key.
STATUS_WORDS_KEYS = {
    "anywhere_en": "forbidden_anywhere_en",
    "near_reference_en": "forbidden_near_reference_en",
    "anywhere_ko": "forbidden_anywhere_ko",
}

#: Recommendation-level marks of ISO tables (design 1.6: never restated). Flagged anywhere.
RECOMMENDATION_MARKS = ("++", "highly recommended")

#: Regulation, clause and procedure names that contain a forbidden word (D-17 exemption).
EXEMPT_NAMES = ("안전성 인증",)

#: The repository's existing negated disclaimer sentences, registered as exact exemptions (critique C16), with
#: the file each comes from (tests/python/test_safety_vocab.py checks that each is still there, verbatim apart
#: from whitespace and markup).
REPOSITORY_DISCLAIMERS = (
    ("README.md", "It issues no certification or capability-level claims."),
    ("docs/standards_evidence_map.yaml",
     "No conformity, ASIL, TCL or capability-level claim is made; nothing here is certification evidence."),
    ("docs/standards_evidence_map.yaml",
     "It does not claim conformity, an ASIL, a tool confidence level, or any capability level, and it produces no "
     "certification evidence."),
    ("docs/references.md", "Standards and guidance (applied as engineering practice, no conformity claim)"),
    ("docs/safety/requirements_draft.yaml", "No certification, homologation, compliance, ASIL or TCL claim is made."),
    ("docs/safety/requirements_draft.yaml", "No certification, homologation or compliance is claimed or implied."),
    ("docs/safety/README.md", "이 플랫폼은 인증·형식승인·적합 판정을 하지 않습니다."),
    ("PROJECT_DIRECTION.md",
     "The project does not attempt to certify a product as ISO 26262 compliant or to determine an Automotive SPICE "
     "capability level."),
    ("PROJECT_DIRECTION.md",
     "This is a C-code verification platform that applies selected verification principles from ISO 26262 and "
     "Automotive SPICE; it is not a standards certification or process-assessment tool."),
    ("PROJECT_DIRECTION.md",
     "The application must not output claims such as ISO 26262 certified, ISO 26262 compliant, or ASIL-D achieved."),
    ("PROJECT_DIRECTION.md",
     "It must not convert this mapping into a certification verdict or a misleading compliance score."),
)

#: Default exemptions of find_forbidden: the two disclaimers of design 1.3 and the repository's disclaimers. Each is
#: a whole sentence that carries its own negation, so it can never exempt a positive claim that quotes part of it.
EXEMPT_SENTENCES = (DISCLAIMER_EN, DISCLAIMER_KO) + tuple(text for _, text in REPOSITORY_DISCLAIMERS)

#: Text of a repository file whose negation is not in the text itself but in the heading above it, with that
#: heading: exempt only while that one file is scanned (``exemptions_for``), never by default, because the words
#: alone read as a positive claim when another text quotes them. tests/python/test_safety_vocab.py checks that each
#: fragment still stands under its heading.
FILE_EXEMPTIONS = {
    "PROJECT_DIRECTION.md": (
        ("### Not claimed by the initial project", "complete ISO 26262 compliance or Automotive SPICE assessment"),
    ),
}


def exemptions_for(rel_path: str) -> tuple:
    """The exemptions of find_forbidden for scanning one repository file (``rel_path`` relative to the repository,
    with '/'): the default ones plus the file's own negated fragments (FILE_EXEMPTIONS)."""
    key = str(rel_path).replace("\\", "/")
    return EXEMPT_SENTENCES + tuple(text for _, text in FILE_EXEMPTIONS.get(key, ()))

#: A standard, regulation or clause reference (the anchor of the near-reference rule). Clause numbers that follow
#: a standard or regulation number ("UN R100 6.7", "GB 38031 5.2.14") belong to the reference.
_CLAUSE_TAIL = r"(?:\s(?:cl\.\s?|para\.?\s?)?\d+(?:\.\d+)+[a-z]?)?"
REFERENCE_RE = re.compile(
    "|".join((
        r"\bISO(?:/(?:IEC|SAE|DIS|PAS|TR|TS))?\s?\d{4,5}(?:-\d{1,2})?(?::\d{4})?" + _CLAUSE_TAIL,
        r"\bIEC\s?\d{4,5}(?:-\d{1,2})?(?::\d{4})?" + _CLAUSE_TAIL,
        r"\b(?:UN|UNECE|ECE)(?:\s?/?\s?ECE)?\s?R\s?\d{1,3}\b" + _CLAUSE_TAIL,
        r"\bR100\b" + _CLAUSE_TAIL,
        r"\bRegulation\sNo\.\s?\d+\b",
        r"\bECE/TRANS/WP\.29(?:/[\w.-]+)*",
        r"\bKMVSS\b",
        r"\bGB(?:/T)?\s?\d{4,5}(?:-\d{4})?\b" + _CLAUSE_TAIL,
        r"\bAutomotive\sSPICE\b",
        r"\bA-?SPICE\b",
        r"\b(?:SWE|SYS|SUP|MAN|HWE|VAL)\.\d+\b",
        r"\bcl\.\s?\d+(?:\.\d+)*",
        r"\b[Cc]lause\s\d+(?:\.\d+)*",
        r"\bAnnex\s(?:\d+[A-Z]?|[A-Z])\b",
        r"\bTable\s\d+\b",
        r"\bPart\s\d+\b",
        r"제\s?\d+\s?조(?:의\s?\d+)?",
        r"제\s?\d+\s?호",
        r"별표\s?\d+",
        r"자동차관리법",
        r"시행세칙",
    ))
)

#: How far (in words) a near-reference word may be from a reference, and the two halves of a gap entry.
NEAR_REFERENCE_WORDS = 8
GAP_WORDS = 4


def lists_from_status_words(status_words: Mapping[str, Any]) -> dict:
    """DEFAULT_LISTS-shaped lists from a ``safety_concept.status_words`` mapping (missing lists become empty)."""
    return {k: list(status_words.get(v) or []) for k, v in STATUS_WORDS_KEYS.items()}


# ----------------------------------------------------------------------------------------------- normalisation
_LINE_MARKERS = re.compile(r"(?m)^[ \t]*(?:[#>][ \t]?)+")
_INLINE_MARKUP = re.compile(r"\*\*|__|`")
_WS = re.compile(r"\s+")
_PARAGRAPH = re.compile(r"\r?\n(?:[ \t\r]*[#>]*[ \t\r]*\n)+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_TOKEN = re.compile(r"\S+")
_WORD_EDGE_L = r"(?<![A-Za-z0-9_])"
_WORD_EDGE_R = r"(?![A-Za-z0-9_])"


def normalise(text: str) -> str:
    """The text the scanner matches on: line-leading ``#`` / ``>`` markers, ``**``, ``__`` and backticks removed,
    whitespace runs collapsed to one space."""
    text = _LINE_MARKERS.sub("", text)
    text = _INLINE_MARKUP.sub("", text)
    return _WS.sub(" ", text).strip()


@lru_cache(maxsize=64)
def _exemption_units(exemptions: tuple, names: tuple) -> tuple:
    units: list[str] = []
    for e in exemptions:
        n = normalise(e)
        if not n:
            continue
        units.append(n)
        parts = [p for p in _SENTENCE_END.split(n) if p]
        if len(parts) > 1:
            units.extend(parts)
    units.extend(normalise(n) for n in names if normalise(n))
    return tuple(dict.fromkeys(units))


def _entry_pattern(entry: str) -> str:
    parts = [p for p in re.split(r"[\s-]+", entry.strip()) if p]
    return _WORD_EDGE_L + r"[\s-]+".join(re.escape(p) for p in parts) + _WORD_EDGE_R


@lru_cache(maxsize=64)
def _compiled(lists_key: tuple, marks: tuple) -> dict:
    lists = dict(lists_key)
    out: dict[str, list] = {"anywhere_en": [], "gap_en": [], "near_reference_en": [], "anywhere_ko": [], "marks": []}
    for entry in lists.get("anywhere_en", ()):
        halves = [h.strip() for h in re.split(r"\.\.\.|…", entry)]
        if len(halves) == 2 and all(halves):
            out["gap_en"].append((entry, re.compile(_entry_pattern(halves[0]), re.IGNORECASE),
                                  re.compile(_entry_pattern(halves[1]), re.IGNORECASE)))
        else:
            out["anywhere_en"].append((entry, re.compile(_entry_pattern(entry), re.IGNORECASE)))
    for entry in lists.get("near_reference_en", ()):
        out["near_reference_en"].append((entry, re.compile(_entry_pattern(entry), re.IGNORECASE)))
    for entry in lists.get("anywhere_ko", ()):
        out["anywhere_ko"].append((entry, re.compile(re.escape(entry))))
    for mark in marks:
        if mark.strip() == "++":
            out["marks"].append((mark, re.compile(r"(?<![\w+])\+\+(?![\w+])")))
        else:
            out["marks"].append((mark, re.compile(_entry_pattern(mark), re.IGNORECASE)))
    return out


def _lists_key(lists: Mapping[str, Iterable[str]]) -> tuple:
    unknown = set(lists) - set(STATUS_WORDS_KEYS)
    if unknown:
        raise ValueError(f"unknown forbidden-word list(s): {', '.join(sorted(unknown))} "
                         f"(allowed: {', '.join(STATUS_WORDS_KEYS)})")
    return tuple(sorted((k, tuple(v or ())) for k, v in lists.items()))


# ----------------------------------------------------------------------------------------------- HTML segments
_BLOCK_TAGS = frozenset("""
address article aside blockquote body caption dd details dialog div dl dt fieldset figcaption figure footer form
h1 h2 h3 h4 h5 h6 head header hgroup html legend li main nav ol p pre section summary table tbody td tfoot th thead
title tr ul option optgroup select button label textarea iframe svg
""".split())
_VOID_TAGS = frozenset("area base br col embed hr img input link meta param source track wbr".split())
_SKIPPED_TAGS = frozenset(("script", "style", "template", "noscript"))
REG_QUOTE_CLASS = "reg-quote"
REG_QUOTE_TAGS = ("blockquote", "q")


class _Segments(HTMLParser):
    """Text segments of an HTML document: one per block-level element, marked regulation quotes left out."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.segments: list[str] = []
        self._buf: list[str] = []
        self._stack: list[tuple[str, bool]] = []
        self._skipping = 0

    def _flush(self) -> None:
        if self._buf:
            self.segments.append("".join(self._buf))
            self._buf = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _VOID_TAGS:
            if tag == "br" and not self._skipping:
                self._buf.append(" ")
            elif tag == "hr":
                self._flush()
            return
        classes = (dict(attrs).get("class") or "").split()
        skip = tag in _SKIPPED_TAGS or (tag in REG_QUOTE_TAGS and REG_QUOTE_CLASS in classes)
        if skip or tag in _BLOCK_TAGS:
            self._flush()
        self._stack.append((tag, skip))
        if skip:
            self._skipping += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _VOID_TAGS:
            return
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                closed = self._stack[i:]
                del self._stack[i:]
                break
        else:
            return                                  # a stray end tag closes nothing
        skipped = sum(1 for _, s in closed if s)
        if skipped:
            self._skipping -= skipped
        if skipped or any(t in _BLOCK_TAGS for t, _ in closed):
            self._flush()

    def handle_data(self, data):
        if not self._skipping:
            self._buf.append(data)

    def close(self):
        super().close()
        self._flush()


def html_segments(document: str) -> list[str]:
    """The text segments that find_forbidden(html=True) scans (one per block-level element, marked regulation
    quotes, scripts and styles left out), not yet normalised."""
    p = _Segments()
    p.feed(document)
    p.close()
    return p.segments


# ----------------------------------------------------------------------------------------------- scanner
def _spans(pattern: re.Pattern, s: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in pattern.finditer(s)]


def _inside(span: tuple[int, int], exempt: list[tuple[int, int]]) -> bool:
    a, b = span
    return any(x <= a and b <= y for x, y in exempt)


def _context(s: str, a: int, b: int, width: int = 40) -> str:
    lo, hi = max(0, a - width), min(len(s), b + width)
    return ("..." if lo else "") + s[lo:hi] + ("..." if hi < len(s) else "")


def _scan_segment(s: str, comp: dict, units: tuple) -> list[tuple[int, dict]]:
    exempt: list[tuple[int, int]] = []
    for u in units:
        start = s.find(u)
        while start >= 0:
            exempt.append((start, start + len(u)))
            start = s.find(u, start + 1)
    starts = [m.start() for m in _TOKEN.finditer(s)]

    def tok(pos: int) -> int:
        return bisect.bisect_right(starts, pos) - 1

    found: list[tuple[int, dict]] = []

    def add(word: str, lst: str, a: int, b: int) -> None:
        if not _inside((a, b), exempt):
            found.append((a, {"word": word, "list": lst, "context": _context(s, a, b)}))

    for word, pat in comp["anywhere_en"]:
        for a, b in _spans(pat, s):
            add(word, "anywhere_en", a, b)
    for word, left, right in comp["gap_en"]:
        lefts = [(tok(a), a, b) for a, b in _spans(left, s)]
        if not lefts:
            continue
        for a, b in _spans(right, s):
            ir = tok(a)
            near = [(abs(ir - il), la, lb) for il, la, lb in lefts if 0 < abs(ir - il) <= GAP_WORDS]
            if near:
                _, la, lb = min(near)
                add(word, "anywhere_en", min(a, la), max(b, lb))
    if comp["near_reference_en"]:
        refs = [(tok(m.start()), tok(m.end() - 1)) for m in REFERENCE_RE.finditer(s)]
        if refs:
            for word, pat in comp["near_reference_en"]:
                for a, b in _spans(pat, s):
                    iw = tok(a)
                    dist = min((r0 - iw) if iw < r0 else (iw - r1) if iw > r1 else 0 for r0, r1 in refs)
                    if dist <= NEAR_REFERENCE_WORDS:
                        add(word, "near_reference_en", a, b)
    for word, pat in comp["anywhere_ko"]:
        for a, b in _spans(pat, s):
            add(word, "anywhere_ko", a, b)
    for mark, pat in comp["marks"]:
        for a, b in _spans(pat, s):
            add(mark, "recommendation_level", a, b)
    return found


def find_forbidden(text: str, *, lists: Mapping[str, Iterable[str]] = DEFAULT_LISTS,
                   exemptions: Iterable[str] = EXEMPT_SENTENCES, html: bool = False,
                   marks: Iterable[str] = RECOMMENDATION_MARKS, names: Iterable[str] = EXEMPT_NAMES) -> list[dict]:
    """Forbidden words in ``text`` (D-17), as [{'word', 'list', 'context'}] in order of appearance.

    ``word`` is the list entry that matched ("compliance", "ASIL ... achieved", "meets", "적합", "++"), ``list`` the
    list it is on ("anywhere_en", "near_reference_en", "anywhere_ko", or "recommendation_level" for ``marks``) and
    ``context`` the normalised text around the match. ``lists`` defaults to the D-17 lists, ``exemptions`` to the
    two disclaimers and the repository's disclaimer sentences, ``names`` to the exempt procedure names; pass
    ``exemptions=()`` to scan a disclaimer itself. ``html=True`` scans an HTML document (tags stripped, marked
    regulation quotes, scripts and styles skipped). The rules are in the module docstring.
    """
    if text is None:
        return []
    if not isinstance(text, str):
        raise TypeError(f"find_forbidden scans text, not {type(text).__name__}")
    comp = _compiled(_lists_key(lists), tuple(marks))
    units = _exemption_units(tuple(exemptions), tuple(names))
    raw = html_segments(text) if html else _PARAGRAPH.split(text)
    out: list[dict] = []
    for seg in raw:
        s = normalise(seg)
        if s:
            out.extend(f for _, f in sorted(_scan_segment(s, comp, units), key=lambda x: x[0]))
    return out


def find_forbidden_in(obj: Any, *, skip_keys: Sequence[str] = (), path: str = "", **kw) -> list[dict]:
    """find_forbidden over every string of a nested mapping / list (for example a loaded YAML file). Each record
    gets a ``path`` ('items[3].evidence'). Mapping keys are not scanned; values under ``skip_keys`` (for example a
    regulation row's ``quote``, which is a marked quote by construction) are left out."""
    out: list[dict] = []
    if isinstance(obj, str):
        for f in find_forbidden(obj, **kw):
            out.append({**f, "path": path})
    elif isinstance(obj, Mapping):
        for k, v in obj.items():
            if k in skip_keys:
                continue
            out.extend(find_forbidden_in(v, skip_keys=skip_keys, path=f"{path}.{k}" if path else str(k), **kw))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.extend(find_forbidden_in(v, skip_keys=skip_keys, path=f"{path}[{i}]", **kw))
    return out


def reference_spans(text: str) -> list[str]:
    """The standard, regulation and clause references REFERENCE_RE finds in ``text`` (normalised); for tests and
    for explaining a near-reference finding."""
    return [m.group(0) for m in REFERENCE_RE.finditer(normalise(text))]


__all__ = [
    "STATUS_EN", "STATUS_KO", "MAP_KEY_TO_STATUS", "STATUS_MEANING", "STATUS_CSS", "VERDICTS", "LANGS",
    "status_label", "verdict_label",
    "DISCLAIMER_EN", "DISCLAIMER_KO", "CALIBRATION_SENTENCE", "DEV11_LABEL", "ABNORMAL_SETTING_EN",
    "ABNORMAL_SETTING_KO", "SETTING_ENVELOPE_REASON", "SURROGATE_NOTE", "abnormal_settings_line",
    "DEFAULT_LISTS", "STATUS_WORDS_KEYS", "RECOMMENDATION_MARKS", "EXEMPT_NAMES", "REPOSITORY_DISCLAIMERS",
    "EXEMPT_SENTENCES", "FILE_EXEMPTIONS", "exemptions_for", "REFERENCE_RE", "NEAR_REFERENCE_WORDS", "GAP_WORDS",
    "REG_QUOTE_CLASS", "REG_QUOTE_TAGS",
    "lists_from_status_words", "normalise", "html_segments", "find_forbidden", "find_forbidden_in",
    "reference_spans",
]
