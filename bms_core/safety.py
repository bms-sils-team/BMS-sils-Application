"""Safety concept: loader, links, bindings and the static rules (design 8.4 steps 1-3).

The safety concept (requirements/safety/SC-M50T-3S4P-V0.yaml) holds the team's goals, ASILs, FTTIs, hazard limits,
detection thresholds, the FSR / TSR / SWSR hierarchy and its links to the REQ rows of the requirement sets. This module
reads it and checks it; the oracle (bms_core/oracle) never imports it, and nothing here changes a verdict or an exit
code: static findings are information for matrix G of the report (design 8.2, 8.4).

* ``load_concept`` loads the file through ``bms_core.requirements.load_concept_document`` (schema-validated, fail
  closed: no jsonschema or no schema file raises).
* ``SafetyConcept`` indexes the items by id and kind and answers the link questions of design 5.1. There are four link
  types: ``parents`` (credited derivation: a row is credited if and only if its parents chain reaches a safety goal;
  only these links carry ASIL inheritance and feed a goal's roll-up), ``related_goals`` (context only),
  ``regulation_refs`` (regulation map ids) and ``supersedes`` (a REQ row of another set that a row of the safety set
  replaces; REQ-FS-AFTER-01 of REQSET-M50T-3S4P-V0 reaches the concept only this way). REQ rows are linked by
  ``realized_by`` / ``non_credited_evidence`` (each with an evidence scope) and ``modelled_by``.
* ``check_bindings`` compares the requirement sets the concept was reviewed against (id, version, sha256 of the LF
  bytes) with the loaded ones (rule BIND). A set that does not match is "needs review": its links are not evidence
  until the concept is reviewed against it again (``binding_state``).
* ``static_rules`` runs SR-01 .. SR-13 and SR-15 (SR-14, the evidence keys, belongs to the evidence reader in
  bms_core.safety_rollup). Ticks and milliseconds are integers; thresholds, margins and errors go through
  ``Decimal(str(value))``, so a value exactly on a bound is on the bound ("a >= b" holds on equality).

Approvals (decision D-12, design 8.5, critique C10). An item with status ``approved`` needs a dated entry that covers it
and is bound to its content (``content_sha256``, the D-12 hash of the item without its own ``status`` and
``approvals``) and to the concept or set version. A stale entry (the content or the version changed since) leaves the
item with the effective status assumed and gives an information finding "approval stale: ..."; an entry without a hash
or version is a legacy entry (information); ``approved`` with no covering entry is a problem. "Approval pending" is
information as well: an entry whose date is still null, or a decided value (one that names its ``decision``) that is
not approved yet and that no entry covers, such as the D-04 hold exception in the no-entry form of the files.

Kinds of a finding: ``problem`` (the data contradict a rule), ``information`` (worth showing, not a defect of the
data, e.g. "not creditable: 51 > 4" for a tier-1 row) and ``known_deviation`` (an inconsistency the concept lists in
``known_deviations``, e.g. DEV-01). ``Finding.deviation`` names the deviation.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from bms_core import safety_vocab as vocab
from bms_core.requirements import (ROOT, RequirementSet, content_sha256, in_range, load_concept_document,
                                   load_requirement_set, oracle_view, resolve_approval)

DEFAULT_CONCEPT = ROOT / "requirements" / "safety" / "SC-M50T-3S4P-V0.yaml"
REQUIREMENTS_DIR = ROOT / "requirements"

PROBLEM, INFORMATION, KNOWN_DEVIATION = "problem", "information", "known_deviation"
KINDS = (PROBLEM, INFORMATION, KNOWN_DEVIATION)
RULES_SR = ("SR-01", "SR-02", "SR-03", "SR-04", "SR-05", "SR-06", "SR-07", "SR-08", "SR-09", "SR-10", "SR-11",
            "SR-12", "SR-13", "SR-15")
#: Every rule static_rules runs: the binding check and the static rules (SR-14 lives in the evidence reader).
ALL_RULES = ("BIND",) + RULES_SR
RULE_TITLES = {
    "BIND": "requirement-set binding (id, version, sha256)",
    "SR-01": "every link and id resolves",
    "SR-02": "hierarchy, credit, ASIL inheritance, one realisation class per leaf",
    "SR-03": "software reaction in integer ticks: N + d <= B_sw for credited trip rows",
    "SR-04": "FTTI sum in integer ms, margin >= minimum, degraded budget only with the approved exception",
    "SR-05": "margin rule: detection threshold inside the hazard limit by sensor error + rise allowance",
    "SR-06": "safe-state consistency of the credited trip rows",
    "SR-07": "planned (v3) rows never appear in an oracle requirement set",
    "SR-08": "approvals bound to the content and the version (D-12)",
    "SR-09": "applicability coverage of the credited rows, half-open intervals",
    "SR-10": "credited REQ thresholds equal the concept's detection thresholds",
    "SR-11": "configuration binding: derived DUT configuration hash equals config_binding",
    "SR-12": "mission envelope plus sensor error strictly inside every threshold",
    "SR-13": "oracle-view hygiene: no classification text in the oracle input",
    "SR-14": "evidence keys: (requirement set id, scenario id, scenario sha256)",
    "SR-15": "vocabulary: fixed status words, lists and quotes",
}

ASIL_ORDER = {"QM": 0, "A": 1, "B": 2, "C": 3, "D": 4}
#: Realisation classes (design 5.1), in the order the design lists them.
CLASS_ORDER = ("today", "v2_profile", "new_check", "v3", "out_of_sil")
SCOPES = ("trip", "recovery_v2_contract", "no_unintended_trip", "full")
ROLE_TIER1 = "tier1_operating_limits"
ROLE_TIER2 = "tier2_safety_calibration_profile"
ROW_LISTS = {"functional_safety_requirements": "FSR", "technical_safety_requirements": "TSR",
             "software_safety_requirements": "SWSR"}
ROW_KINDS = ("FSR", "TSR", "SWSR")
REQ_LINK_KEYS = ("realized_by", "modelled_by", "non_credited_evidence", "supersedes")
#: Blocks without an id that an approval entry may name by their path (file header of the concept).
BLOCK_SCOPES = ("safety_concept", "safety_concept.timing", "safety_concept.status_words",
                "safety_concept.role_holders", "hara", "threshold_setup")
#: The valid input domain of the temperature (design 8.4 SR-09; the REQ-FS-INPUT-01 window of interface v2).
TEMPERATURE_DOMAIN_C = (Decimal("-100"), Decimal("200"))
SOC_DOMAIN = (Decimal("0"), Decimal("1"))
#: Classification text that must not reach the oracle input (design 9.5 test 6, SR-13): goal and row ids, ASIL words,
#: regulation and standard names, "AoU", "FTTI" and the word for the device under test. Case-insensitive.
ORACLE_TOKENS = (
    ("goal id", r"\bSG-[A-Z]"), ("FSR id", r"\bFSR-"), ("TSR id", r"\bTSR-"), ("SWSR id", r"\bSWSR-"),
    ("ASIL", r"\bASIL\b"), ("QM", r"\bQM\b"), ("R100", r"R100"), ("KMVSS", r"KMVSS"), ("GB 38031", r"GB ?38031"),
    ("ISO 6469", r"ISO ?6469"), ("ISO 26262", r"ISO ?26262"), ("AoU", r"AoU"), ("FTTI", r"FTTI"), ("dut", r"dut"),
)
_TOKEN_RES = tuple((name, re.compile(pat, re.IGNORECASE)) for name, pat in ORACLE_TOKENS)
#: Regulation rows that may carry a verbatim quote (public UNECE and Korean texts; design 1.6, SR-15).
QUOTE_PREFIXES = ("R100-", "KMVSS-")
#: Trip channel -> (signal, which side of the mission envelope meets the threshold) for SR-12.
_MISSION_SIDE = {">=": "max", "<=": "min"}
_ERROR_KEY = {"max_group_voltage_v": "group_voltage_v", "min_group_voltage_v": "group_voltage_v",
              "pack_current_a": "pack_current_a", "temperature_c": "temperature_c"}
_PCT_ERROR = re.compile(r"^\s*max\(\s*([0-9.]+)\s*%\s*of reading\s*,\s*([0-9.]+)\s*A\s*\)\s*$")


# ----------------------------------------------------------------------------------------------- findings
@dataclass
class Finding:
    """One result of a static rule (design 8.4); shown in matrix G, never a verdict."""

    rule: str
    kind: str
    ids: list
    message: str
    deviation: Optional[str] = None

    def to_dict(self) -> dict:
        return {"rule": self.rule, "kind": self.kind, "ids": list(self.ids), "message": self.message,
                "deviation": self.deviation}


def _f(rule: str, kind: str, ids, message: str, deviation: Optional[str] = None) -> Finding:
    ids = [ids] if isinstance(ids, str) else list(dict.fromkeys(str(i) for i in ids))
    return Finding(rule, kind, ids, message, deviation)


#: The order of findings by rule: the binding check, then SR-01 .. SR-15 (SR-14, the evidence keys, comes from the
#: evidence reader of bms_core.safety_rollup).
RULE_ORDER = ("BIND",) + tuple(sorted(r for r in RULE_TITLES if r != "BIND"))


def finding_sort_key(f: Finding) -> tuple:
    """Sort key of a finding: rule (RULE_ORDER), kind (KINDS), ids, message. static_rules sorts its findings with it and
    the evidence roll-up sorts the evidence findings with it, so a list of findings never depends on the order of the
    inputs."""
    order = RULE_ORDER.index(f.rule) if f.rule in RULE_ORDER else len(RULE_ORDER)
    return (order, KINDS.index(f.kind) if f.kind in KINDS else len(KINDS), [str(i) for i in f.ids], f.message)


def summarise(findings: Iterable[Finding]) -> dict:
    """{kind: count} and {rule: count} of a findings list (for a header line; counts only, no score)."""
    findings = list(findings)
    by_kind = {k: sum(f.kind == k for f in findings) for k in KINDS}
    by_rule: dict = {}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
    order = {r: i for i, r in enumerate(ALL_RULES)}
    return {"by_kind": by_kind, "by_rule": dict(sorted(by_rule.items(), key=lambda kv: (order.get(kv[0], 99), kv[0])))}


# ----------------------------------------------------------------------------------------------- numbers
def _dec(x: Any) -> Optional[Decimal]:
    """Decimal of a YAML number or a numeric string, through str() (never through a binary float); None otherwise."""
    if x is None or isinstance(x, bool):
        return None
    try:
        return Decimal(str(x).strip())
    except (InvalidOperation, ValueError):
        return None


def _int(x: Any) -> Optional[int]:
    """An integer tick or millisecond count (a float with a fraction, NaN, an infinity, a bool or text gives None)."""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, int):
        return x
    d = _dec(x)
    if d is None or not d.is_finite() or d != d.to_integral_value():
        return None
    return int(d)


def _fmt(d: Decimal) -> str:
    """Plain text of a Decimal without trailing zeros (0.010 -> 0.01, 25.0 -> 25), so that a message does not depend on
    how the YAML spells a number."""
    return format(d.normalize(), "f")


def _q01(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _interval(spec: Optional[dict]) -> tuple:
    """(min, max, max_inclusive) of a range dict in Decimal; a missing bound is None (unbounded)."""
    spec = spec if isinstance(spec, dict) else {}
    return _dec(spec.get("min")), _dec(spec.get("max")), spec.get("max_exclusive") is not True


def _range_text(spec: Optional[dict]) -> str:
    lo, hi, inc = _interval(spec)
    return f"[{'-inf' if lo is None else _fmt(lo)}, {'inf' if hi is None else _fmt(hi)}{']' if inc else ')'}"


# ----------------------------------------------------------------------------------------------- the concept
class SafetyConcept:
    """The loaded safety concept: items by id and kind, the link maps of design 5.1 and the approval state of every
    approvable item (D-12). Built by ``load_concept``; ``doc`` is the document as yaml.safe_load gave it (raw: the
    D-12 hashes are taken on these dicts)."""

    def __init__(self, doc: dict, *, path: Optional[Path] = None, sha256: Optional[str] = None) -> None:
        self.doc = doc
        self.path = Path(path) if path is not None else None
        self.sha256 = sha256
        hdr = doc["safety_concept"]
        self.header = hdr
        self.id = str(hdr["id"])
        self.version = str(hdr["version"])
        self.items: dict[str, dict] = {}
        self._kind: dict[str, str] = {}
        self.duplicates: list[str] = []
        self._children: dict[str, list[str]] = {}
        self._planned_owner: dict[str, str] = {}
        self._credited: dict[str, bool] = {}
        self._approval: dict[str, dict] = {}

        def add(item_id: str, kind: str, item: dict) -> None:
            if item_id in self.items:
                self.duplicates.append(item_id)
                return
            self.items[item_id] = item
            self._kind[item_id] = kind

        for key, kind in (("assumptions_of_use", "AoU"), ("operating_modes", "OM"), ("safety_goals", "SG"),
                          ("known_deviations", "DEV"), ("safety_validation_criteria", "SVC"), ("regulation_map", "REG"),
                          ("regulation_deviations", "REGDEV"), ("unit_profile", "U")):
            for it in doc.get(key) or []:
                add(str(it["id"]), kind, it)
        hara = doc.get("hara") or {}
        for key, kind in (("operational_situations", "OS"), ("malfunctioning_behaviours", "MB"),
                          ("hazardous_events", "HE")):
            for it in hara.get(key) or []:
                add(str(it["id"]), kind, it)
        for key, kind in ROW_LISTS.items():
            for it in doc.get(key) or []:
                add(str(it["id"]), kind, it)
                for p in it.get("parents") or []:
                    self._children.setdefault(str(p), []).append(str(it["id"]))
                pr = it.get("planned_row")
                if isinstance(pr, dict) and pr.get("id"):
                    add(str(pr["id"]), "PLANNED", pr)
                    self._planned_owner[str(pr["id"])] = str(it["id"])
        for scope in BLOCK_SCOPES:
            block = self._block(scope)
            if isinstance(block, dict):
                self.items.setdefault(scope, block)
                self._kind.setdefault(scope, "BLOCK")

    # ---------------------------------------------------------------- basic access
    def _block(self, scope: str) -> Optional[dict]:
        node: Any = self.doc
        for part in scope.split("."):
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return node if isinstance(node, dict) else None

    def kind_of(self, item_id: str) -> Optional[str]:
        """'SG', 'FSR', 'TSR', 'SWSR', 'AoU', 'OM', 'OS', 'MB', 'HE', 'DEV', 'SVC', 'REG', 'REGDEV', 'U', 'PLANNED'
        (a v3 row specification) or 'BLOCK' (an approvable block without an id); None for an unknown id."""
        return self._kind.get(item_id)

    def item(self, item_id: str) -> dict:
        return self.items[item_id]

    def ids(self, kind: Optional[str] = None) -> list[str]:
        """Item ids in file order, of one kind or of all."""
        return [i for i, k in self._kind.items() if kind is None or k == kind]

    @property
    def goals(self) -> list[str]:
        return self.ids("SG")

    @property
    def rows(self) -> list[str]:
        return [i for i, k in self._kind.items() if k in ROW_KINDS]

    @property
    def timing(self) -> dict:
        return self.header.get("timing") or {}

    @property
    def evidence_scopes(self) -> dict:
        return self.doc.get("evidence_scopes") or {}

    def reqset_bindings(self) -> list[dict]:
        """The requirement sets the concept was reviewed against: [{id, version, sha256, role}]."""
        return [dict(r) for r in self.header.get("reqsets") or []]

    def reqset_role(self, reqset_id: str) -> Optional[str]:
        for r in self.header.get("reqsets") or []:
            if r.get("id") == reqset_id:
                return r.get("role")
        return None

    def reqset_of_role(self, role: str) -> Optional[str]:
        for r in self.header.get("reqsets") or []:
            if r.get("role") == role:
                return str(r.get("id"))
        return None

    def config_bindings(self, reqset_id: Optional[str] = None) -> list[dict]:
        return [dict(b) for b in self.header.get("config_binding") or []
                if reqset_id is None or b.get("reqset") == reqset_id]

    # ---------------------------------------------------------------- links (design 5.1)
    def parents(self, item_id: str) -> list[str]:
        it = self.items.get(item_id)
        if self.kind_of(item_id) not in ROW_KINDS or not it:
            return []
        return [str(p) for p in it.get("parents") or []]

    def children(self, item_id: str, credited_only: bool = True) -> list[str]:
        """Rows that name ``item_id`` in ``parents`` (file order); with ``credited_only`` only credited rows (a related
        row's children are not credited, so they never feed the roll-up of its goal)."""
        kids = list(self._children.get(item_id, []))
        return [k for k in kids if self.credited(k)] if credited_only else kids

    def related(self, goal_id: str) -> list[str]:
        """Rows that name the goal in ``related_goals`` (context links: shown, never rolled up)."""
        return [i for i in self.rows if goal_id in (self.items[i].get("related_goals") or [])]

    def regulation(self, item_id: str) -> list[str]:
        """Regulation map ids of an item: its ``regulation_refs`` and the regulation rows that link it."""
        it = self.items.get(item_id) or {}
        refs = [str(r) for r in it.get("regulation_refs") or []]
        refs += [rid for rid in self.ids("REG") if item_id in (self.items[rid].get("links") or [])]
        return list(dict.fromkeys(refs))

    def supersedes(self, item_id: str) -> list[dict]:
        it = self.items.get(item_id) or {}
        return [dict(s) for s in it.get("supersedes") or []] if self.kind_of(item_id) in ROW_KINDS else []

    def req_links(self, item_id: str, keys: Iterable[str] = REQ_LINK_KEYS) -> list[dict]:
        """REQ links of a row as [{key, reqset, req, scope, deviation, note}] (key: realized_by, modelled_by,
        non_credited_evidence or supersedes; scope None for modelled_by without one and for supersedes)."""
        it = self.items.get(item_id) or {}
        out = []
        if self.kind_of(item_id) not in ROW_KINDS:
            return out
        for key in keys:
            for link in it.get(key) or []:
                if isinstance(link, dict):
                    out.append({"key": key, "reqset": link.get("reqset"), "req": link.get("req"),
                                "scope": link.get("scope"), "deviation": link.get("deviation"), "note": link.get("note")})
        return out

    def rows_linking(self, reqset_id: str, req_id: str) -> list[dict]:
        """Every concept row that links the REQ row (set id, row id): [{row, key, scope, deviation, credited}]."""
        out = []
        for rid in self.rows:
            for link in self.req_links(rid):
                if link["reqset"] == reqset_id and link["req"] == req_id:
                    out.append({"row": rid, "key": link["key"], "scope": link["scope"], "deviation": link["deviation"],
                                "credited": self.credited(rid)})
        return out

    def credited(self, item_id: str) -> bool:
        """A goal is the root of credit; a row is credited if and only if its parents chain reaches a goal."""
        if self.kind_of(item_id) == "SG":
            return True
        if self.kind_of(item_id) not in ROW_KINDS:
            return False
        if item_id not in self._credited:
            self._credited[item_id] = bool(self.goals_of(item_id))
        return self._credited[item_id]

    def goals_of(self, item_id: str) -> list[str]:
        """The goals the parents chain of an item reaches (credited derivation only), in goal order."""
        if self.kind_of(item_id) == "SG":
            return [item_id]
        found: set = set()
        seen: set = set()
        stack = [item_id]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for p in self.parents(cur):
                if self.kind_of(p) == "SG":
                    found.add(p)
                elif self.kind_of(p) in ROW_KINDS:
                    stack.append(p)
        return [g for g in self.goals if g in found]

    def descendants(self, item_id: str, credited_only: bool = True) -> list[str]:
        out: list[str] = []
        stack = list(reversed(self.children(item_id, credited_only)))
        while stack:
            cur = stack.pop()
            if cur in out:
                continue
            out.append(cur)
            stack.extend(reversed(self.children(cur, credited_only)))
        return out

    def leaf(self, item_id: str) -> bool:
        """A row with no child row (credited or not)."""
        return self.kind_of(item_id) in ROW_KINDS and not self._children.get(item_id)

    def leaf_class(self, item_id: str) -> Optional[str]:
        """The realisation class of a leaf row (today, v2_profile, new_check, v3, out_of_sil); None otherwise."""
        if not self.leaf(item_id):
            return None
        return self.items[item_id].get("realisation")

    def derived_classes(self, item_id: str) -> list[str]:
        """The classes of the leaves below a row (its own class for a leaf), in CLASS_ORDER; every child counts."""
        if self.leaf(item_id):
            c = self.leaf_class(item_id)
            return [c] if c else []
        found = {self.items[d].get("realisation") for d in self.descendants(item_id, credited_only=False)
                 if self.leaf(d)}
        return [c for c in CLASS_ORDER if c in found] + sorted(c for c in found if c and c not in CLASS_ORDER)

    def asil(self, item_id: str) -> Optional[str]:
        it = self.items.get(item_id) or {}
        a = it.get("asil")
        if isinstance(a, dict):
            a = a.get("value")
        return str(a) if a is not None else None

    def title(self, item_id: str) -> str:
        it = self.items.get(item_id) or {}
        for key in ("title", "text", "item", "criterion", "event"):
            if isinstance(it.get(key), str):
                return " ".join(it[key].split())
        return ""

    def deviations(self) -> list[dict]:
        return [dict(self.items[i]) for i in self.ids("DEV")]

    # ---------------------------------------------------------------- approvals (D-12) and badges
    def approvable_scopes(self) -> list[str]:
        """Scopes an approval entry may name: the ids of AoU, HE, SG, FSR, TSR and SWSR items, of deviations and
        regulation rows, and the block paths (BLOCK_SCOPES)."""
        out = [i for i, k in self._kind.items() if k in ("AoU", "HE", "SG", "FSR", "TSR", "SWSR", "DEV", "REG", "BLOCK")]
        return out

    @property
    def approvals(self) -> list[dict]:
        return [a for a in self.header.get("approvals") or [] if isinstance(a, dict)]

    def approval_state(self, scope: str) -> dict:
        """The approval of an approvable item: {"status": its own status, "effective": "approved" | "assumed" |
        other status, "state": "approved" | "stale" | "uncovered" | "not_approved", "approval", "stale", "note"}
        (bms_core.requirements.resolve_approval with version_key concept_version)."""
        if scope not in self._approval:
            it = self.items.get(scope)
            status = str((it or {}).get("status", "assumed")) if isinstance(it, dict) else "assumed"
            if status != "approved":
                res = {"state": "not_approved", "approval": None, "stale": None, "note": None}
                effective = status
            else:
                res = resolve_approval(scope, it, self.approvals, self.version, version_key="concept_version")
                effective = "approved" if res["state"] == "approved" else "assumed"
            self._approval[scope] = {"status": status, "effective": effective, **res}
        return self._approval[scope]

    def effective_status(self, scope: str) -> str:
        return self.approval_state(scope)["effective"]

    def approval_label(self, item_id: str) -> str:
        """'approved', 'approval stale' (an approved item edited since its entry, critique C10: it counts as assumed)
        or 'DRAFT', for the badge of an item in the report and the UI."""
        if item_id in self.items and self.approval_state(item_id)["state"] == "stale":
            return "approval stale"
        return self.badge(item_id)

    def badge(self, item_id: str, field: Optional[str] = None) -> str:
        """'approved' or 'DRAFT' for an item or one of its values (design 8.3): approved only when the item is
        effectively approved (a matching, hash-bound entry, D-12) and the value's own status, if it has one, is
        approved. ``field`` is a key of the item (asil, ftti, detection_threshold, latch_threshold, hazard_limit,
        timing_budget, detection_thresholds, ...) or a dotted path (latent_sensing_faults.fdti)."""
        if item_id not in self.items:
            return "DRAFT"
        kind = self.kind_of(item_id)
        owner = {"PLANNED": self._planned_owner.get(item_id), "OS": "hara", "MB": "hara"}.get(kind, item_id)
        if owner is None or self.effective_status(owner) != "approved":
            return "DRAFT"
        node: Any = self.items[item_id]
        if kind == "PLANNED" and node.get("status") != "approved":
            return "DRAFT"
        if field:
            for part in field.split("."):
                if not isinstance(node, dict) or part not in node:
                    return "DRAFT"
                node = node[part]
        values = node if isinstance(node, list) else [node]
        for v in values:
            if isinstance(v, dict) and "status" in v and v.get("status") != "approved":
                return "DRAFT"
        return "approved"


def load_concept(path: str | Path = DEFAULT_CONCEPT, schema_path: Optional[str | Path] = None) -> SafetyConcept:
    """Load and validate a safety concept (fail closed, see bms_core.requirements.load_concept_document)."""
    kw = {} if schema_path is None else {"schema_path": schema_path}
    doc, sha = load_concept_document(path, **kw)
    return SafetyConcept(doc, path=Path(path), sha256=sha)


def load_reqsets(concept: SafetyConcept, paths: Optional[Mapping[str, str | Path]] = None,
                 root: Path = REQUIREMENTS_DIR) -> dict[str, RequirementSet]:
    """The requirement sets the concept binds, loaded from ``paths`` {id: path} or from <root>/<id>.yaml. A set whose
    file is missing is left out (check_bindings reports it as not loaded)."""
    out: dict[str, RequirementSet] = {}
    for b in concept.reqset_bindings():
        sid = str(b["id"])
        p = Path(paths[sid]) if paths and sid in paths else Path(root) / f"{sid}.yaml"
        if p.is_file():
            out[sid] = load_requirement_set(p)
    return out


# ----------------------------------------------------------------------------------------------- helpers
def derived_config_sha256(rs: RequirementSet, *, temperature_c: float, np_cells: int) -> str:
    """bms_core.dut_config.canonical_config_sha256 of the DUT configuration derived from ``rs`` at (T, Np): the value
    the concept binds in ``config_binding`` (SR-11). ValueError when no configuration can be derived."""
    from bms_core.dut_config import canonical_config_sha256, derive_dut_config
    return canonical_config_sha256(derive_dut_config(rs, temperature_c=temperature_c, np_cells=np_cells))


def item_content_sha256(concept: SafetyConcept, item_id: str) -> str:
    """The D-12 content hash of a concept item or block (bms_core.requirements.content_sha256 of the raw item)."""
    if item_id not in concept.items:
        raise KeyError(item_id)
    return content_sha256(concept.items[item_id])


def approval_entry(item_id: str, *, by: str, role: str, date: str, version: str, decision=None,
                   concept: Optional[SafetyConcept] = None, reqset: Optional[RequirementSet] = None) -> dict:
    """A D-12 approval entry for a concept item (``concept``) or a requirement row (``reqset``), in the form of the
    machine files: {scope, role, by, date, decision, concept_version | reqset_version, content_sha256}. The hash is
    taken on the item as written; the entry approves nothing until a human adds it to the file (design 8.5)."""
    if (concept is None) == (reqset is None):
        raise ValueError("give exactly one of concept= or reqset=")
    if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise ValueError(f"date must be a quoted 'YYYY-MM-DD' string, not {date!r}")
    if concept is not None:
        sha, key = item_content_sha256(concept, item_id), "concept_version"
    else:
        if item_id not in reqset.raw_items:
            raise KeyError(item_id)
        sha, key = content_sha256(reqset.raw_items[item_id]), "reqset_version"
    entry = {"scope": item_id, "role": role, "by": by, "date": date}
    if decision is not None:
        entry["decision"] = decision
    entry[key] = str(version)
    entry["content_sha256"] = sha
    return entry


def __getattr__(name: str):
    """read_evidence, rollup and write_safety_evidence live in bms_core.safety_rollup (loaded on first use)."""
    if name in ("read_evidence", "rollup", "write_safety_evidence"):
        from bms_core import safety_rollup
        return getattr(safety_rollup, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ----------------------------------------------------------------------------------------------- bindings
def binding_state(concept: SafetyConcept, reqsets: Mapping[str, RequirementSet]) -> dict[str, str]:
    """{set id: 'bound' | 'needs review' | 'not loaded' | 'unbound'} for every set the concept names and every loaded
    set: 'bound' when id, version and sha256 equal the concept's entry; 'unbound' for a loaded set the concept does not
    name (for example a set built from the setup table). Only evidence of bound sets is rolled up."""
    out: dict[str, str] = {}
    for b in concept.reqset_bindings():
        sid = str(b["id"])
        rs = reqsets.get(sid)
        if rs is None:
            out[sid] = "not loaded"
        elif str(rs.version) == str(b.get("version")) and rs.sha256 == str(b.get("sha256")):
            out[sid] = "bound"
        else:
            out[sid] = "needs review"
    for sid in reqsets:
        out.setdefault(sid, "unbound")
    return out


def check_bindings(concept: SafetyConcept, reqsets: Mapping[str, RequirementSet]) -> list[Finding]:
    """Rule BIND (design 8.4 step 2): the concept names each requirement set by id, version and sha256 of its bytes; a
    loaded set that differs makes its links "needs review" (problem). Also checked: the set's own
    ``reqset.safety_concept`` and ``reqset.derived_from`` against the concept and the loaded parent set. A bound set
    that is not loaded, or a loaded set the concept does not name, is information."""
    out: list[Finding] = []
    state = binding_state(concept, reqsets)
    for b in concept.reqset_bindings():
        sid = str(b["id"])
        rs = reqsets.get(sid)
        if rs is None:
            out.append(_f("BIND", INFORMATION, sid, f"{sid} is bound by the concept but not loaded: its links are not "
                                                    "checked and its evidence is not read"))
            continue
        if state[sid] == "needs review":
            diffs = []
            if str(rs.version) != str(b.get("version")):
                diffs.append(f"version {b.get('version')} in the concept, {rs.version} loaded")
            if rs.sha256 != str(b.get("sha256")):
                diffs.append(f"sha256 {str(b.get('sha256'))[:12]}... in the concept, {rs.sha256[:12]}... loaded")
            out.append(_f("BIND", PROBLEM, sid, f"needs review: {sid} differs from the set the concept was reviewed "
                                                f"against ({'; '.join(diffs)}); its links are not evidence until the "
                                                "concept binds it again"))
    for sid, rs in reqsets.items():
        if state.get(sid) == "unbound":
            out.append(_f("BIND", INFORMATION, sid, f"{sid} is not bound by the concept {concept.id}: its evidence is "
                                                    "listed as unbound and never rolled up"))
        sc = rs.meta.get("safety_concept")
        if isinstance(sc, dict) and state.get(sid) != "unbound":
            if sc.get("id") != concept.id or str(sc.get("version")) != concept.version:
                out.append(_f("BIND", PROBLEM, sid, f"{sid} names the safety concept {sc.get('id')} {sc.get('version')}, "
                                                    f"the loaded concept is {concept.id} {concept.version}"))
        der = rs.meta.get("derived_from")
        if isinstance(der, dict) and der.get("id") in reqsets:
            parent = reqsets[der["id"]]
            if str(der.get("version")) != str(parent.version) or str(der.get("sha256")) != parent.sha256:
                out.append(_f("BIND", PROBLEM, [sid, der["id"]], f"{sid} is derived from {der['id']} "
                                                                f"{der.get('version')} sha256 {str(der.get('sha256'))[:12]}..., "
                                                                f"the loaded {der['id']} is {parent.version} sha256 "
                                                                f"{parent.sha256[:12]}..."))
    return out


# ----------------------------------------------------------------------------------------------- rule context
def actuator_delay_ticks(concept: Optional[SafetyConcept], rs: Optional[RequirementSet]) -> int:
    """d of design 4.3 (T1) for a requirement set: the delay_ticks of its first usable actuator row with an integer
    delay (0 included), else the concept's default actuator delay (timing.defaults.actuator_delay_ticks), else 1 tick.
    SR-03 and the timing column of the evidence roll-up read d this way."""
    for r in (rs.requirements if rs is not None else []):
        if r.kind == "actuator" and r.usable and _int(r.data.get("delay_ticks")) is not None:
            return _int(r.data.get("delay_ticks"))
    timing = concept.timing if concept is not None else {}
    d = _int(((timing or {}).get("defaults") or {}).get("actuator_delay_ticks"))
    return 1 if d is None else d


class _Ctx:
    """What the rules share: the concept, the loaded sets and the link indexes."""

    def __init__(self, concept: SafetyConcept, reqsets: Mapping[str, RequirementSet]) -> None:
        self.c = concept
        self.sets = dict(reqsets)
        self.state = binding_state(concept, reqsets)
        self.rows_by_set: dict[str, dict] = {sid: {r.id: r for r in rs.requirements} for sid, rs in self.sets.items()}

    def row(self, sid: str, rid: str):
        return self.rows_by_set.get(sid, {}).get(rid)

    def actuator_delay(self, sid: str) -> int:
        return actuator_delay_ticks(self.c, self.sets.get(sid))

    def credited_links(self, scopes: Iterable[str]) -> list[tuple]:
        """(row id, link) for every realized_by link of a credited row whose scope is in ``scopes``."""
        scopes = set(scopes)
        out = []
        for rid in self.c.rows:
            if not self.c.credited(rid):
                continue
            for link in self.c.req_links(rid, ("realized_by",)):
                if link["scope"] in scopes:
                    out.append((rid, link))
        return out

    def goal_trip_rows(self) -> dict[str, list[tuple]]:
        """goal -> [(SWSR id, set id, row id)] of the credited trip-scope links that resolve to a loaded trip row."""
        out: dict[str, list[tuple]] = {}
        for rid, link in self.credited_links(("trip",)):
            lr = self.row(link["reqset"], link["req"])
            if lr is None or lr.kind != "trip":
                continue
            for g in self.c.goals_of(rid):
                entry = (rid, link["reqset"], link["req"])
                if entry not in out.setdefault(g, []):
                    out[g].append(entry)
        return out


# ----------------------------------------------------------------------------------------------- SR-01
def _sr01(ctx: _Ctx) -> list[Finding]:
    """Every id and link resolves: parents, related goals, regulation refs, REQ links (incl. supersedes and modelled_by),
    deviations, hazardous events, l2 checks, planned-row references, REG scenarios (designed: listed in
    regulation_deviations), change-log ids. Every row of a bound set is linked by some concept row."""
    c, out = ctx.c, []
    for dup in c.duplicates:
        out.append(_f("SR-01", PROBLEM, dup, f"duplicate id {dup}"))

    def need(owner: str, ref, kinds: tuple, what: str) -> None:
        if ref is None or c.kind_of(str(ref)) not in kinds:
            out.append(_f("SR-01", PROBLEM, [owner, str(ref)], f"dangling link: {owner} {what} {ref} (expected "
                                                               f"{' / '.join(kinds)})"))

    designed_reg = {s for d in c.ids("REGDEV") for s in c.items[d].get("applies_to") or []}
    reqset_ids = {str(b["id"]) for b in c.reqset_bindings()}
    linked: dict[str, set] = {sid: set() for sid in ctx.sets}
    for rid in c.rows:
        it = c.items[rid]
        for p in it.get("parents") or []:
            need(rid, p, ("SG",) + ROW_KINDS, "parent")
        for g in it.get("related_goals") or []:
            need(rid, g, ("SG",), "related goal")
        for r in it.get("regulation_refs") or []:
            need(rid, r, ("REG",), "regulation ref")
        for link in c.req_links(rid):
            sid, req = link["reqset"], link["req"]
            if sid not in reqset_ids:
                out.append(_f("SR-01", PROBLEM, [rid, f"{sid}:{req}"], f"dangling link: {rid} {link['key']} names "
                                                                       f"{sid}, which the concept does not bind"))
                continue
            if link["deviation"] is not None:
                need(rid, link["deviation"], ("DEV",), f"{link['key']} deviation")
            if sid not in ctx.sets:
                continue                           # not loaded: BIND says so
            linked[sid].add(req)
            if ctx.row(sid, req) is None:
                out.append(_f("SR-01", PROBLEM, [rid, f"{sid}:{req}"], f"dangling link: {rid} {link['key']} names "
                                                                       f"{req}, which {sid} does not hold"))
        pr = it.get("planned_row")
        if isinstance(pr, dict):
            for ref in _planned_refs(pr):
                if c.kind_of(ref) != "PLANNED" and not any(ref in rows for rows in ctx.rows_by_set.values()):
                    out.append(_f("SR-01", PROBLEM, [rid, ref], f"dangling link: planned row {pr.get('id')} of {rid} "
                                                                f"names {ref}, which is neither a planned row nor a "
                                                                "row of a loaded set"))
    for gid in c.goals:
        g = c.items[gid]
        for he in g.get("hazardous_events") or []:
            need(gid, he, ("HE",), "hazardous event")
        for r in g.get("regulation_refs") or []:
            need(gid, r, ("REG",), "regulation ref")
        for chk in g.get("l2_check") or []:
            sid, req = chk.get("reqset"), chk.get("req")
            if sid not in reqset_ids or (sid in ctx.sets and ctx.row(sid, req) is None):
                out.append(_f("SR-01", PROBLEM, [gid, f"{sid}:{req}"], f"dangling link: {gid} l2_check names {sid} {req}"))
        lsf = g.get("latent_sensing_faults") or {}
        for m in lsf.get("mechanisms") or []:
            need(gid, m, ROW_KINDS, "latent-fault mechanism")
        sl = g.get("second_level") or {}
        if sl.get("requirement") is not None:
            need(gid, sl.get("requirement"), ROW_KINDS, "second-level requirement")
    for he in c.ids("HE"):
        need(he, c.items[he].get("mb"), ("MB",), "malfunctioning behaviour")
        need(he, c.items[he].get("os"), ("OS",), "operational situation")
    for os_id in c.ids("OS"):
        need(os_id, c.items[os_id].get("mode"), ("OM",), "operating mode")
    for nr in (c.doc.get("hara") or {}).get("not_rated") or []:
        need("hara.not_rated", nr.get("mb"), ("MB",), "malfunctioning behaviour")
        need("hara.not_rated", nr.get("os"), ("OS",), "operational situation")
    for dev in c.ids("DEV"):
        d = c.items[dev]
        for g in d["goal"] if isinstance(d.get("goal"), list) else [d.get("goal")]:
            need(dev, g, ("SG",), "goal")
        for r in d["requirement"] if isinstance(d.get("requirement"), list) else [d.get("requirement")]:
            need(dev, r, ("SG", "AoU", "MB", "HE") + ROW_KINDS, "requirement")
    for svc in c.ids("SVC"):
        need(svc, c.items[svc].get("goal"), ("SG",), "goal")
    for reg in c.ids("REG"):
        for x in c.items[reg].get("links") or []:
            need(reg, x, ("SG",) + ROW_KINDS, "link")
        for s in c.items[reg].get("scenarios") or []:
            if s not in designed_reg:
                out.append(_f("SR-01", PROBLEM, [reg, s], f"dangling link: {reg} names the scenario {s}, which is not a "
                                                          "designed REG scenario (regulation_deviations applies_to)"))
    for ch in c.doc.get("changes") or []:
        for i in ch.get("ids") or []:
            if i != "*" and i not in c.items:
                out.append(_f("SR-01", PROBLEM, [str(i)], f"dangling link: change of {ch.get('date')} names {i}"))
    for row in (c.doc.get("setting_envelope") or {}).get("rows") or []:
        rule = row.get("rule") or {}
        src = rule.get("regions_from")
        if src:
            gid, _, key = str(src).partition(".")
            if c.kind_of(gid) != "SG" or not isinstance(c.items[gid].get(key), list):
                out.append(_f("SR-01", PROBLEM, ["setting_envelope", str(src)], f"dangling link: setting_envelope "
                                                                                f"regions_from {src}"))
    # every row of a bound, loaded set is linked (design 9.5 test 2; supersedes counts)
    for sid, rs in ctx.sets.items():
        if ctx.state.get(sid) == "unbound":
            continue
        for r in rs.requirements:
            if r.id not in linked.get(sid, set()):
                out.append(_f("SR-01", PROBLEM, [f"{sid}:{r.id}"], f"{r.id} of {sid} is linked by no row of the "
                                                                   "concept (realized_by, modelled_by, "
                                                                   "non_credited_evidence or supersedes)"))
    return out


def _planned_refs(pr: dict) -> list[str]:
    """REQ ids a planned row names in its own fields (latch.set_by, startup latch checks)."""
    refs = []
    latch = pr.get("latch") or {}
    if isinstance(latch.get("set_by"), str):
        refs.append(latch["set_by"])
    startup = pr.get("startup") or {}
    for r in startup.get("latch_checks_before_first_charge_permission") or []:
        refs.append(str(r))
    return refs


# ----------------------------------------------------------------------------------------------- SR-02
def _sr02(ctx: _Ctx) -> list[Finding]:
    """Hierarchy: every goal has a credited FSR; the ``credited`` flag equals "the parents chain reaches a goal"; on a
    credited link the child's ASIL is at least the parent's; a goal's ASIL is the highest ASIL of its hazardous events;
    exactly one realisation class on every leaf row and none on a row with children."""
    c, out = ctx.c, []
    for gid in c.goals:
        if not [k for k in c.children(gid) if c.kind_of(k) == "FSR"]:
            out.append(_f("SR-02", PROBLEM, gid, f"{gid} has no credited FSR"))
        he_asils = [c.asil(h) for h in c.items[gid].get("hazardous_events") or [] if c.asil(h) in ASIL_ORDER]
        ga = c.asil(gid)
        if he_asils and ga in ASIL_ORDER and ASIL_ORDER[ga] != max(ASIL_ORDER[a] for a in he_asils):
            out.append(_f("SR-02", PROBLEM, gid, f"{gid} has ASIL {ga}; the highest ASIL of its hazardous events is "
                                                 f"{max(he_asils, key=ASIL_ORDER.get)}"))
    for rid in c.rows:
        it = c.items[rid]
        cred = c.credited(rid)
        if "credited" in it and bool(it["credited"]) != cred:
            out.append(_f("SR-02", PROBLEM, rid, f"{rid} says credited: {str(bool(it['credited'])).lower()}, but its "
                                                 f"parents chain {'reaches' if cred else 'does not reach'} a goal"))
        if c.kind_of(rid) in ("FSR", "SWSR") and "credited" not in it:
            out.append(_f("SR-02", PROBLEM, rid, f"{rid} has no credited flag"))
        if cred:
            a = c.asil(rid)
            for p in c.parents(rid):
                if not c.credited(p):
                    continue
                pa = c.asil(p)
                if a in ASIL_ORDER and pa in ASIL_ORDER and ASIL_ORDER[a] < ASIL_ORDER[pa]:
                    out.append(_f("SR-02", PROBLEM, [rid, p], f"ASIL inversion: {rid} ({a}) below its parent {p} ({pa})"))
        has_class = it.get("realisation") is not None
        if c.leaf(rid) and not has_class:
            out.append(_f("SR-02", PROBLEM, rid, f"{rid} is a leaf row without a realisation class"))
        if not c.leaf(rid) and has_class:
            out.append(_f("SR-02", PROBLEM, rid, f"{rid} has children and a realisation class ({it['realisation']}); "
                                                 "classes sit on leaf rows only"))
    return out


# ----------------------------------------------------------------------------------------------- SR-03
def _sr03(ctx: _Ctx) -> list[Finding]:
    """Software reaction in integer ticks (design 4.3): n_sw = N + d. A trip row whose reaction is credited (a credited
    realized_by link with scope trip or full) must keep N + d <= B_sw (problem otherwise, also when its own
    reaction_budget exceeds B_sw or is below N + d); any other trip row above B_sw is information ("not creditable")."""
    c, out = ctx.c, []
    b_sw = _int((c.timing.get("defaults") or {}).get("sw_budget_ticks"))
    if b_sw is None:
        return [_f("SR-03", PROBLEM, "safety_concept.timing", "timing.defaults.sw_budget_ticks is not an integer")]
    credited = {(link["reqset"], link["req"]) for _, link in ctx.credited_links(("trip", "full"))}
    for sid, rs in ctx.sets.items():
        d = ctx.actuator_delay(sid)
        for r in rs.requirements:
            if r.kind != "trip" or not r.usable:
                continue
            n = _int((r.data.get("qualification") or {}).get("ticks"))
            if n is None:
                continue
            n_sw = n + d
            rb = r.data.get("reaction_budget")
            ids = [f"{sid}:{r.id}"]
            if (sid, r.id) in credited:
                if n_sw > b_sw:
                    out.append(_f("SR-03", PROBLEM, ids, f"budget exceeded: {r.id} of {sid}: N + d = {n} + {d} = "
                                                         f"{n_sw} > {b_sw} ticks (B_sw)"))
                if isinstance(rb, dict):
                    rbt = _int(rb.get("ticks"))
                    if rbt is not None and rbt > b_sw:
                        out.append(_f("SR-03", PROBLEM, ids, f"{r.id} of {sid}: reaction_budget {rbt} ticks > "
                                                             f"B_sw {b_sw}"))
                    if rbt is not None and n_sw > rbt:
                        out.append(_f("SR-03", PROBLEM, ids, f"{r.id} of {sid}: N + d = {n_sw} > its reaction_budget "
                                                             f"{rbt} ticks"))
            elif n_sw > b_sw:
                out.append(_f("SR-03", INFORMATION, ids, f"not creditable: {r.id} of {sid}: {n_sw} > {b_sw} "
                                                         f"(N {n} + d {d} ticks; B_sw {b_sw} ticks)"))
    return out


# ----------------------------------------------------------------------------------------------- SR-04
def _hold_k(c: SafetyConcept) -> tuple[int, list[str]]:
    """The degraded-mode hold K (ticks) of the planned hold rows and the goals their rows reach."""
    k, goals = 0, []
    for pid in c.ids("PLANNED"):
        hold = c.items[pid].get("hold")
        if isinstance(hold, dict) and _int(hold.get("max_hold_ticks")):
            k = max(k, _int(hold["max_hold_ticks"]))
            owner = c._planned_owner.get(pid)
            goals += [g for g in c.goals_of(owner) if g not in goals]
    return k, goals


def _sr04(ctx: _Ctx) -> list[Finding]:
    """FTTI sums in integer ms (design 4.3.3): sensing + B_sw x ts + switch + margin <= FTTI (or the design rule of a
    goal without a short FTTI), margin >= margin_min_ms. Degraded mode (hold K ticks, v3): sensing + (B_sw + K) x ts +
    switch must leave the minimum margin, and n_sw + K <= B_sw + K_approved needs the approved exception
    (timing.hold_exception, D-04); a recorded exception that is not approved yet is reported by SR-08 (approval
    pending), not here."""
    c, out = ctx.c, []
    t = c.timing
    ts_ms, m_min = _int(t.get("ts_ms")), _int(t.get("margin_min_ms"))
    if ts_ms is None or m_min is None:
        return [_f("SR-04", PROBLEM, "safety_concept.timing", "timing.ts_ms and timing.margin_min_ms must be integers")]
    trip_goals = set(ctx.goal_trip_rows())
    k, k_goals = _hold_k(c)
    for gid in c.goals:
        g = c.items[gid]
        tb = g.get("timing_budget")
        if not isinstance(tb, dict):
            if gid in trip_goals:
                out.append(_f("SR-04", PROBLEM, gid, f"{gid} has credited trip rows but no timing budget"))
            continue
        vals = {key: _int(tb.get(key)) for key in ("sensing_ms", "sw_budget_ticks", "switch_ms", "margin_ms")}
        bad = [key for key, v in vals.items() if v is None]
        if bad:
            out.append(_f("SR-04", PROBLEM, gid, f"{gid} timing_budget {', '.join(bad)} not an integer"))
            continue
        ftti = (g.get("ftti") or {}).get("value_ms")
        deadline, what = (_int(ftti), "FTTI") if ftti is not None else (_int(tb.get("design_rule_ms")), "design rule")
        if deadline is None:
            out.append(_f("SR-04", PROBLEM, gid, f"{gid} has a timing budget but neither an FTTI nor a design rule in "
                                                 "integer ms"))
            continue
        fhti = vals["sensing_ms"] + vals["sw_budget_ticks"] * ts_ms + vals["switch_ms"]
        total = fhti + vals["margin_ms"]
        if total > deadline:
            out.append(_f("SR-04", PROBLEM, gid, f"budget: {gid}: {vals['sensing_ms']} + {vals['sw_budget_ticks']} x "
                                                 f"{ts_ms} + {vals['switch_ms']} + {vals['margin_ms']} = {total} ms > "
                                                 f"{what} {deadline} ms"))
        if vals["margin_ms"] < m_min:
            out.append(_f("SR-04", PROBLEM, gid, f"margin: {gid}: {vals['margin_ms']} ms < {m_min} ms"))
        if k and gid in k_goals:
            d_fhti = vals["sensing_ms"] + (vals["sw_budget_ticks"] + k) * ts_ms + vals["switch_ms"]
            if deadline - d_fhti < m_min:
                out.append(_f("SR-04", PROBLEM, gid, f"degraded budget: {gid}: {vals['sensing_ms']} + "
                                                     f"({vals['sw_budget_ticks']} + {k}) x {ts_ms} + {vals['switch_ms']} "
                                                     f"= {d_fhti} ms leaves {deadline - d_fhti} ms < {m_min} ms "
                                                     f"before the {what} {deadline} ms"))
    if k:
        b_sw = _int((t.get("defaults") or {}).get("sw_budget_ticks")) or 0
        exc = t.get("hold_exception") if isinstance(t.get("hold_exception"), dict) else None
        k_appr = _int(exc.get("k_ticks")) if exc else None
        if exc is None or k_appr is None or k > k_appr:
            out.append(_f("SR-04", PROBLEM, "safety_concept.timing",
                          f"degraded budget: n_sw + K = {b_sw} + {k} = {b_sw + k} > {b_sw} ticks (B_sw) and no "
                          f"exception covers K = {k} (timing.hold_exception)"))
        elif not (exc.get("status") == "approved" and c.effective_status("safety_concept.timing") == "approved"):
            if not exc.get("decision"):
                out.append(_f("SR-04", PROBLEM, "safety_concept.timing",
                              f"degraded budget: n_sw + K = {b_sw + k} > {b_sw} ticks; the hold exception "
                              f"K_approved = {k_appr} is not approved and names no decision"))
    return out


# ----------------------------------------------------------------------------------------------- SR-05
def _sr05(ctx: _Ctx) -> list[Finding]:
    """Margin rule (design 4.1, D-03 8-2): the detection threshold lies on the safe side of the hazard limit by at
    least sensor error + rise allowance, in Decimal; per region for the current goal, with the sensor error
    max(relative x |reading|, absolute_min)."""
    c, out = ctx.c, []
    for gid in c.goals:
        g = c.items[gid]
        m = g.get("margin")
        if not isinstance(m, dict):
            continue
        rise = _dec(m.get("rise_allowance")) or Decimal(0)
        unit = m.get("unit", "")
        hl, dt = g.get("hazard_limit") or {}, g.get("detection_threshold") or {}
        if dt.get("value") is not None and hl.get("value") is not None:
            err = _dec(m.get("sensor_error")) if not isinstance(m.get("sensor_error"), dict) else None
            if err is None:
                out.append(_f("SR-05", PROBLEM, gid, f"{gid}: the sensor error is not a number"))
                continue
            h, d = _dec(hl["value"]), _dec(dt["value"])
            op = hl.get("must_stay")
            gap = (h - d) if op == "<=" else (d - h) if op == ">=" else abs(h - d)
            if gap < err + rise:
                out.append(_f("SR-05", PROBLEM, gid, f"threshold too close to the hazard limit: {gid}: detection "
                                                     f"{_fmt(d)} {unit}, hazard limit {_fmt(h)} {unit} ({op}): gap "
                                                     f"{_fmt(gap)} < sensor error {_fmt(err)} + rise allowance "
                                                     f"{_fmt(rise)}"))
        for reg in g.get("detection_thresholds") or []:
            se = m.get("sensor_error")
            v, hz = _dec(reg.get("value")), _dec(reg.get("hazard_limit_a"))
            if v is None or hz is None:
                out.append(_f("SR-05", PROBLEM, gid, f"{gid}: region {_range_text(reg)} {reg.get('direction')} has no "
                                                     "value or hazard limit"))
                continue
            if isinstance(se, dict):
                err = max(_dec(se.get("relative")) * abs(v), _dec(se.get("absolute_min")))
            else:
                err = _dec(se) or Decimal(0)
            gap = abs(hz) - abs(v)
            if (v < 0) != (hz < 0) or gap < err + rise:
                out.append(_f("SR-05", PROBLEM, gid, f"threshold too close to the hazard limit: {gid} "
                                                     f"{reg.get('direction')} {_range_text(reg)}: |{_fmt(hz)}| - "
                                                     f"|{_fmt(v)}| = {_fmt(gap)} < sensor error {_fmt(err)} + rise "
                                                     f"allowance {_fmt(rise)} A"))
    return out


# ----------------------------------------------------------------------------------------------- SR-06
_PERMISSIONS = ("charge_enable", "discharge_enable")


def _sr06(ctx: _Ctx) -> list[Finding]:
    """Safe-state consistency (design 8.4): every credited trip row of a goal implies the goal's safe state: a goal
    that is latched (no automatic recovery) is contradicted by a row with a recovery, and a permission the safe state
    sets to 0 must be 0 while the row is tripped. A contradiction the concept lists as a known deviation (the
    deviation named on the row's links, or a deviation of the goal whose requirement names the row) is a
    known_deviation finding; any other is a problem."""
    c, out = ctx.c, []
    devs = {d: c.items[d] for d in c.ids("DEV")}
    for gid, entries in ctx.goal_trip_rows().items():
        ss = c.items[gid].get("safe_state")
        if not isinstance(ss, dict):
            continue
        latched = ss.get("latched") is True or ss.get("held_until") not in (None, "", False)
        for swsr, sid, req in entries:
            lr = ctx.row(sid, req)
            data = lr.data
            reasons = []
            if latched and data.get("recovery"):
                rec = data["recovery"]
                reasons.append(f"the goal is latched ({ss.get('held_until') or 'latched'}), {req} recovers "
                               f"automatically ({rec.get('ticks', '?')} ticks)")
            wt = (data.get("expected_outputs") or {}).get("while_tripped") or {}
            for perm in _PERMISSIONS:
                if ss.get(perm) == 0 and _int(wt.get(perm)) != 0:
                    reasons.append(f"the safe state sets {perm} = 0, {req} leaves it {wt.get(perm, 'unchanged')}")
            if not reasons:
                continue
            dev = _covering_deviation(c, devs, gid, swsr, sid, req)
            text = f"safe state of {gid} not implied by {req} of {sid}: " + "; ".join(reasons)
            if dev:
                out.append(_f("SR-06", KNOWN_DEVIATION, [gid, req], f"{text} (known deviation {dev})", deviation=dev))
            else:
                out.append(_f("SR-06", PROBLEM, [gid, req], text))
    return out


def _covering_deviation(c: SafetyConcept, devs: dict, gid: str, swsr: str, sid: str, req: str) -> Optional[str]:
    def goals(d):
        g = d.get("goal")
        return g if isinstance(g, list) else [g]

    for row in c.rows:
        for link in c.req_links(row, ("realized_by", "non_credited_evidence")):
            dv = link["deviation"]
            if dv and link["reqset"] == sid and link["req"] == req and dv in devs and gid in goals(devs[dv]):
                return dv
    for dv, d in devs.items():                     # a deviation of the goal that names the REQ row itself
        reqs = d.get("requirement") if isinstance(d.get("requirement"), list) else [d.get("requirement")]
        if gid in goals(d) and req in reqs:
            return dv
    return None


# ----------------------------------------------------------------------------------------------- SR-07
def _sr07(ctx: _Ctx) -> list[Finding]:
    """Planned (v3) rows are specifications in the concept only: none may be a row of an oracle requirement set."""
    c, out = ctx.c, []
    for pid in c.ids("PLANNED"):
        for sid, rows in ctx.rows_by_set.items():
            if pid in rows:
                out.append(_f("SR-07", PROBLEM, [pid, f"{sid}:{pid}"], f"planned row active: {pid} (planned in "
                                                                       f"{c._planned_owner.get(pid)}) is a row of {sid}"))
    return out


# ----------------------------------------------------------------------------------------------- SR-08
def _walk(obj: Any, path: tuple = ()):
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, path + (i,))


def _sr08(ctx: _Ctx) -> list[Finding]:
    """Approvals (D-12, design 8.5, critique C10): ``approved`` needs a dated, covering entry bound to the content and
    the version. Stale (information, the item counts as assumed), legacy entry without a hash (information), no
    covering entry (problem), an entry that covers nothing (problem), an approved value inside an item that is not
    approved (problem), and approval pending (information): an entry whose date is null, or a decided value (it names
    its ``decision``) that is not approved and that no entry covers. The same for the rows of every loaded set
    (from the loader's approval result)."""
    c, out = ctx.c, []
    scopes = c.approvable_scopes()
    for a in c.approvals:
        sc = str(a.get("scope", ""))
        # case-sensitive on every platform, as the loader matches scopes (fnmatch.fnmatch ignores case on Windows)
        if not any(fnmatch.fnmatchcase(s, sc) for s in scopes):
            out.append(_f("SR-08", PROBLEM, sc, f"approval entry for {sc} covers no item of the concept"))
        if not a.get("date"):
            out.append(_f("SR-08", INFORMATION, sc, f"approval pending: the entry for {sc} has no date yet"))
    for scope in scopes:
        st = c.approval_state(scope)
        if st["status"] == "approved":
            if st["state"] == "uncovered":
                out.append(_f("SR-08", PROBLEM, scope, f"{scope}: status is 'approved' but no dated approval entry "
                                                       "covers it"))
            elif st["state"] == "stale":
                out.append(_f("SR-08", INFORMATION, scope, f"{scope}: {st['note']}"))
            elif (st.get("approval") or {}).get("binding") == "legacy":
                ap = st["approval"]
                out.append(_f("SR-08", INFORMATION, scope, f"{scope}: legacy approval entry ({ap.get('by')}, "
                                                           f"{ap.get('role')}, {ap.get('date')}) without a content "
                                                           "hash: it is not bound to the content (D-12)"))
        item = c.items.get(scope)
        if not isinstance(item, dict):
            continue
        for path, v in _walk(item):
            if len(path) < 2 or path[-1] != "status" or _own_scope(scope, path):
                continue
            parent = _at(item, path[:-1])
            if not isinstance(parent, dict):
                continue
            where = f"{scope}.{'.'.join(str(p) for p in path[:-1])}"
            if v == "approved" and st["status"] != "approved":
                out.append(_f("SR-08", PROBLEM, scope, f"{where} is approved inside {scope}, which is not approved"))
            elif v != "approved" and parent.get("decision") and st["state"] != "stale":
                why = (f"no approval entry covers {scope}" if st["status"] != "approved"
                       else f"the approval of {scope} does not approve it")
                out.append(_f("SR-08", INFORMATION, scope, f"approval pending: {where} (decision {parent['decision']}) "
                                                           f"is {v}; {why}"))
    for sid, rs in ctx.sets.items():
        for a in rs.meta.get("approvals") or []:
            if isinstance(a, dict) and not a.get("date"):
                out.append(_f("SR-08", INFORMATION, f"{sid}:{a.get('scope')}", f"approval pending: the entry for "
                                                                               f"{a.get('scope')} in {sid} has no date yet"))
            if isinstance(a, dict) and not any(fnmatch.fnmatchcase(r.id, str(a.get("scope", "")))
                                               for r in rs.requirements):
                out.append(_f("SR-08", PROBLEM, f"{sid}:{a.get('scope')}", f"approval entry for {a.get('scope')} in "
                                                                           f"{sid} covers no row"))
        for r in rs.requirements:
            ids = [f"{sid}:{r.id}"]
            if r.approval_stale:
                for note in r.notes:
                    out.append(_f("SR-08", INFORMATION, ids, f"{r.id} of {sid}: {note}"))
            elif r.approval and r.approval.get("binding") == "legacy":
                out.append(_f("SR-08", INFORMATION, ids, f"{r.id} of {sid}: legacy approval entry "
                                                         f"({r.approval.get('by')}, {r.approval.get('role')}, "
                                                         f"{r.approval.get('date')}) without a content hash"))
            for p in r.problems:
                if "approval" in p:
                    out.append(_f("SR-08", PROBLEM, ids, f"{r.id} of {sid}: {p}"))
    return out


def _at(obj: Any, path: tuple) -> Any:
    for p in path:
        obj = obj[p]
    return obj


def _own_scope(scope: str, path: tuple) -> bool:
    """True for a status inside an item that belongs to an approvable item of its own, which is checked under its own
    scope: a block inside the header (safety_concept.timing inside safety_concept) or a hazardous event inside hara."""
    return f"{scope}.{path[0]}" in BLOCK_SCOPES or (scope == "hara" and path[0] == "hazardous_events")


# ----------------------------------------------------------------------------------------------- SR-09
def _coverage(intervals: list[tuple], domain: tuple) -> tuple[list[str], list[str]]:
    """Gaps and overlaps of intervals (lo, hi, hi_inclusive) over the closed domain [a, b]. Every interval includes its
    lower bound (``in_range``: min <= value); the upper bound is included unless the range is half-open."""
    a, b = domain
    gaps, overlaps = [], []
    clipped = []
    for lo, hi, inc in intervals:
        if lo > b or hi < a or (hi == a and not inc) or hi < lo or (hi == lo and not inc):
            continue                               # outside the domain, or empty
        lo = max(lo, a)
        if hi > b:
            hi, inc = b, True
        clipped.append((lo, hi, inc))
    cur, cur_inc = a, False                        # covered so far: [a, cur) or [a, cur]; nothing yet at the start
    for lo, hi, inc in sorted(clipped, key=lambda x: (x[0], x[1], not x[2])):
        if lo > cur:
            gaps.append(f"{'(' if cur_inc else '['}{_fmt(cur)}, {_fmt(lo)})")
        elif lo < cur or cur_inc:                  # lo == cur with cur covered, or lo inside the covered part
            end = min(hi, cur)
            end_inc = inc if hi < cur else cur_inc if hi > cur else (inc and cur_inc)
            if lo == end and end_inc:
                overlaps.append(f"at {_fmt(lo)}")
            elif lo < end:
                overlaps.append(f"[{_fmt(lo)}, {_fmt(end)}{']' if end_inc else ')'}")
        if hi > cur:
            cur, cur_inc = hi, inc
        elif hi == cur:
            cur_inc = cur_inc or inc
    if cur < b:
        gaps.append(f"{'(' if cur_inc else '['}{_fmt(cur)}, {_fmt(b)}]")
    elif not cur_inc:
        gaps.append(f"at {_fmt(b)}")
    return gaps, overlaps


def _sr09(ctx: _Ctx) -> list[Finding]:
    """Applicability coverage (design 8.4): per goal and channel, the credited trip rows that apply to the bound pack
    (ns / np of the set's config_binding) tile the temperature domain [-100, 200] degC without gap or overlap
    (half-open [min, max) where max_exclusive is set), and none restricts SOC or current (every SOC and current must
    be covered)."""
    c, out = ctx.c, []
    for gid, entries in ctx.goal_trip_rows().items():
        by_channel: dict[tuple, list] = {}
        for _, sid, req in entries:
            lr = ctx.row(sid, req)
            by_channel.setdefault((sid, lr.channel), []).append(lr)
        for (sid, ch), rows in by_channel.items():
            binds = c.config_bindings(sid)
            ns = _int(binds[0].get("ns")) if binds else None
            np_ = _int(binds[0].get("np")) if binds else None
            ivs = []
            for lr in rows:
                app = lr.data.get("applicability") or {}
                if ns is not None and "ns" in app and not in_range(app["ns"], ns):
                    continue
                if np_ is not None and "np" in app and not in_range(app["np"], np_):
                    continue
                lo, hi, inc = _interval(app.get("temperature_c"))
                ivs.append((TEMPERATURE_DOMAIN_C[0] if lo is None else lo, TEMPERATURE_DOMAIN_C[1] if hi is None else hi,
                            True if hi is None else inc))
                for dim in ("soc", "current_a"):
                    if isinstance(app.get(dim), dict):
                        lo2, hi2, _ = _interval(app[dim])
                        full = dim == "soc" and (lo2 is None or lo2 <= SOC_DOMAIN[0]) and (hi2 is None or hi2 >= SOC_DOMAIN[1])
                        if not full:
                            out.append(_f("SR-09", PROBLEM, [gid, lr.id], f"coverage gap: {gid} {ch}: {lr.id} restricts "
                                                                          f"{dim} to {_range_text(app[dim])}"))
            gaps, overlaps = _coverage(ivs, TEMPERATURE_DOMAIN_C)
            ids = [gid] + [r.id for r in rows]
            pack = f"Ns {ns} / Np {np_}" if ns is not None else "the bound pack"
            for gap in gaps:
                out.append(_f("SR-09", PROBLEM, ids, f"coverage gap: {gid} {ch} in {sid} at {pack}: no credited row "
                                                     f"applies for temperature {gap} degC"))
            for ov in overlaps:
                out.append(_f("SR-09", PROBLEM, ids, f"coverage overlap: {gid} {ch} in {sid} at {pack}: two credited "
                                                     f"rows apply for temperature {ov} degC"))
    return out


# ----------------------------------------------------------------------------------------------- SR-10
def _region_value(reg: dict, np_cells: int) -> Decimal:
    sign = Decimal(-1) if reg.get("direction") == "discharge" else Decimal(1)
    return sign * _q01(_dec(reg["factor"]) * Decimal(np_cells) * _dec(reg["cell_continuous_a"]))


def _sr10(ctx: _Ctx) -> list[Finding]:
    """Threshold equality (design 5.5, 8.4): every credited trip row's threshold equals the concept's detection
    threshold, in Decimal; for the current goal, the region whose direction and temperature range equal the row's,
    with the value at the row's Np (factor x Np x cell continuous current, half-up to 0.01 A)."""
    c, out = ctx.c, []
    for gid, entries in ctx.goal_trip_rows().items():
        g = c.items[gid]
        for _, sid, req in entries:
            lr = ctx.row(sid, req)
            thr = _dec(((lr.data.get("condition") or {}).get("threshold") or {}).get("value"))
            if isinstance(g.get("detection_threshold"), dict):
                want = _dec(g["detection_threshold"].get("value"))
                if thr != want:
                    out.append(_f("SR-10", PROBLEM, [gid, req], f"wrong-but-plausible calibration: {req} of {sid} trips "
                                                                f"at {_fmt(thr)}, the detection threshold of {gid} is "
                                                                f"{_fmt(want)} {g['detection_threshold'].get('unit', '')}"))
            elif g.get("detection_thresholds"):
                direction = "charge" if lr.channel == "OCC" else "discharge" if lr.channel == "OCD" else None
                app = lr.data.get("applicability") or {}
                t = _interval(app.get("temperature_c"))
                regs = [r for r in g["detection_thresholds"] if r.get("direction") == direction
                        and (_dec(r.get("min")), _dec(r.get("max")), r.get("max_exclusive") is not True) == t]
                np_lo, np_hi, _ = _interval(app.get("np"))
                if len(regs) != 1:
                    out.append(_f("SR-10", PROBLEM, [gid, req], f"{req} of {sid} ({direction}, temperature "
                                                                f"{_range_text(app.get('temperature_c'))}) matches "
                                                                f"{len(regs)} detection regions of {gid}"))
                    continue
                if np_lo is None or np_lo != np_hi:
                    out.append(_f("SR-10", PROBLEM, [gid, req], f"{req} of {sid} applies to Np "
                                                                f"{_range_text(app.get('np'))}, but the detection "
                                                                f"threshold of {gid} depends on Np"))
                    continue
                want = _region_value(regs[0], int(np_lo))
                if thr != want:
                    out.append(_f("SR-10", PROBLEM, [gid, req], f"wrong-but-plausible calibration: {req} of {sid} trips "
                                                                f"at {_fmt(thr)} A, the detection threshold of {gid} "
                                                                f"({direction}, {_range_text(regs[0])}, Np "
                                                                f"{int(np_lo)}) is {_fmt(want)} A"))
    return out


# ----------------------------------------------------------------------------------------------- SR-11
def _sr11(ctx: _Ctx) -> list[Finding]:
    """Configuration binding (design 8.4, contract D): the canonical hash of the DUT configuration derived from each
    bound set at the bound temperature and Np equals config_binding.derived_dut_config_sha256."""
    c, out = ctx.c, []
    for b in c.config_bindings():
        sid = str(b.get("reqset"))
        rs = ctx.sets.get(sid)
        if rs is None:
            continue
        try:
            got = derived_config_sha256(rs, temperature_c=float(b["temperature_c"]), np_cells=int(b["np"]))
        except ValueError as e:
            out.append(_f("SR-11", PROBLEM, sid, f"no DUT configuration can be derived from {sid} at "
                                                 f"{b.get('temperature_c')} degC / Np {b.get('np')}: {e}"))
            continue
        if got != str(b.get("derived_dut_config_sha256")):
            out.append(_f("SR-11", PROBLEM, sid, f"calibration changed without review: the configuration derived from "
                                                 f"{sid} at {b.get('temperature_c')} degC / Np {b.get('np')} hashes to "
                                                 f"{got[:12]}..., the concept binds "
                                                 f"{str(b.get('derived_dut_config_sha256'))[:12]}..."))
    return out


# ----------------------------------------------------------------------------------------------- SR-12
def _mission_error(spec: Any, reading: Decimal) -> Optional[Decimal]:
    """One part (offset or noise) of a bounded sensor error: a number, or the text 'max(<p> % of reading, <a> A)'."""
    if isinstance(spec, str):
        m = _PCT_ERROR.match(spec)
        if not m:
            return None
        return max(Decimal(m.group(1)) / 100 * abs(reading), Decimal(m.group(2)))
    return _dec(spec)


def _sr12(ctx: _Ctx) -> list[Finding]:
    """Mission envelope margin (design 8.4): for every row with a ``mission`` block (REQ-NFT-MISSION-01), the envelope
    plus the bounded sensor error (offset + noise) lies strictly on the non-tripping side of every trip threshold of
    every calibration profile it names (tier1_deployed: the concept's tier-1 set, safety_profile: the tier-2 set), for
    the trip rows that apply at the bound Np and in the envelope's temperature range."""
    c, out = ctx.c, []
    profiles = {"tier1_deployed": c.reqset_of_role(ROLE_TIER1), "safety_profile": c.reqset_of_role(ROLE_TIER2)}
    for msid, rs in ctx.sets.items():
        for mr in rs.requirements:
            mission = mr.data.get("mission")
            if not isinstance(mission, dict):
                continue
            env, err = mission.get("envelope") or {}, mission.get("sensor_error") or {}
            t_lo, t_hi, _ = _interval(env.get("temperature_c"))
            for cal in mission.get("calibrations") or []:
                sid = profiles.get(cal)
                if sid is None or sid not in ctx.sets:
                    out.append(_f("SR-12", INFORMATION, [mr.id, str(cal)], f"{mr.id}: calibration {cal} is not a loaded "
                                                                           "bound set; not checked"))
                    continue
                binds = c.config_bindings(sid)
                np_ = _int(binds[0].get("np")) if binds else None
                for r in ctx.sets[sid].trips():
                    app = r.data.get("applicability") or {}
                    if np_ is not None and "np" in app and not in_range(app["np"], np_):
                        continue
                    r_lo, r_hi, r_inc = _interval(app.get("temperature_c"))
                    if t_lo is not None and r_hi is not None and (r_hi < t_lo or (r_hi == t_lo and not r_inc)):
                        continue
                    if t_hi is not None and r_lo is not None and r_lo > t_hi:
                        continue
                    cond = r.data.get("condition") or {}
                    sig, op = cond.get("signal"), cond.get("operator")
                    thr = _dec((cond.get("threshold") or {}).get("value"))
                    side = _MISSION_SIDE.get(op)
                    bound = _dec((env.get(sig) or {}).get(side)) if side and isinstance(env.get(sig), dict) else None
                    if bound is None:
                        out.append(_f("SR-12", PROBLEM, [mr.id, f"{sid}:{r.id}"], f"{mr.id}: the envelope gives no "
                                                                                  f"{side} of {sig} for {r.id} of {sid}"))
                        continue
                    e = err.get(_ERROR_KEY.get(sig, sig)) or {}
                    parts = [_mission_error(e.get(k), bound) for k in ("offset", "noise")] if isinstance(e, dict) else [None]
                    if any(p is None for p in parts):
                        out.append(_f("SR-12", PROBLEM, [mr.id], f"{mr.id}: the sensor error of {sig} is not "
                                                                 "machine-readable"))
                        continue
                    total = sum(parts, Decimal(0))
                    edge = bound + total if op == ">=" else bound - total
                    inside = edge < thr if op == ">=" else edge > thr
                    if not inside:
                        out.append(_f("SR-12", PROBLEM, [mr.id, f"{sid}:{r.id}"],
                                      f"MISSION would trip by design: {mr.id} envelope {side} {sig} {_fmt(bound)} "
                                      f"{'+' if op == '>=' else '-'} sensor error {_fmt(total)} = {_fmt(edge)} is not "
                                      f"strictly {'below' if op == '>=' else 'above'} {r.id} of {sid} "
                                      f"({op} {_fmt(thr)}, calibration {cal})"))
    return out


# ----------------------------------------------------------------------------------------------- SR-13
def _token_hits(view: Any) -> list[tuple]:
    out = []
    for path, v in _walk(view):
        if isinstance(v, str):
            for name, rx in _TOKEN_RES:
                if rx.search(v):
                    out.append((path, v, name))
    return out


def _sr13(ctx: _Ctx) -> list[Finding]:
    """Oracle-view hygiene (design 8.5, 9.5 test 6): the oracle view of every row of a loaded set carries no goal or
    row id, ASIL word, regulation or standard name, "AoU", "FTTI" or "dut". A hit in the concept's tier-1 set, or a
    text a row inherits unchanged from it (same id and path), is information: decision D-15 keeps that set
    byte-identical until after the demo, so the text is reported, not changed. Any other hit is a problem."""
    c, out = ctx.c, []
    tier1 = c.reqset_of_role(ROLE_TIER1)
    t1_rows = ctx.rows_by_set.get(tier1, {}) if tier1 else {}
    for sid, rs in ctx.sets.items():
        for r in rs.requirements:
            hits = _token_hits(oracle_view(r))
            if not hits:
                continue
            names = sorted({h[2] for h in hits})
            fields = sorted({".".join(str(p) for p in h[0]) for h in hits})
            src = None
            if sid == tier1:
                src = sid
            elif tier1 and r.id in t1_rows:
                t1_view = oracle_view(t1_rows[r.id])
                if all(_safe_at(t1_view, h[0]) == h[1] for h in hits):
                    src = tier1
            text = (f"{r.id} of {sid}: the oracle view names {', '.join(repr(n) for n in names)} in "
                    f"{', '.join(fields)}")
            if src:
                out.append(_f("SR-13", INFORMATION, [f"{sid}:{r.id}"], f"{text}; text of {src}, which stays "
                                                                       "byte-identical until after the demo (D-15), so "
                                                                       "this text is reported, not changed"))
            else:
                out.append(_f("SR-13", PROBLEM, [f"{sid}:{r.id}"], f"classification text in the oracle input: {text}"))
    return out


def _safe_at(obj: Any, path: tuple) -> Any:
    try:
        return _at(obj, path)
    except (KeyError, IndexError, TypeError):
        return None


# ----------------------------------------------------------------------------------------------- SR-15
def _sr15(ctx: _Ctx) -> list[Finding]:
    """Vocabulary (D-17, design 8.3): the concept's status words, Korean status words, verdict words, forbidden-word
    lists and the D-20 UI term equal the fixed lists of bms_core.safety_vocab; quotes only on UNECE and Korean
    regulation rows; no forbidden word outside the exempt places (marked quotes, the status_words block itself, the
    disclaimer sentences and procedure names)."""
    c, out = ctx.c, []
    sw = c.header.get("status_words") or {}
    if list(sw.get("en") or []) != list(vocab.STATUS_EN):
        out.append(_f("SR-15", PROBLEM, "safety_concept.status_words", f"status words {sw.get('en')} differ from "
                                                                       f"{list(vocab.STATUS_EN)}"))
    if list(sw.get("ko") or []) != [vocab.STATUS_KO[w] for w in vocab.STATUS_EN]:
        out.append(_f("SR-15", PROBLEM, "safety_concept.status_words", f"Korean status words {sw.get('ko')} differ "
                                                                       "from the fixed glossary (D-17)"))
    if list((sw.get("verdict_words") or {}).get("en") or []) != list(vocab.VERDICTS):
        out.append(_f("SR-15", PROBLEM, "safety_concept.status_words", "verdict words differ from PASS / FAIL / "
                                                                       "INCONCLUSIVE"))
    lists = vocab.lists_from_status_words(sw)
    for key, want in vocab.DEFAULT_LISTS.items():
        if list(lists.get(key) or []) != list(want):
            out.append(_f("SR-15", PROBLEM, "safety_concept.status_words", f"forbidden-word list {key} differs from "
                                                                           "the D-17 list of bms_core.safety_vocab"))
    term = (((c.doc.get("threshold_setup") or {}).get("abnormal_setting") or {}).get("ui_term") or {})
    if term and (term.get("en") != vocab.ABNORMAL_SETTING_EN or term.get("ko") != vocab.ABNORMAL_SETTING_KO):
        out.append(_f("SR-15", PROBLEM, "threshold_setup", f"abnormal-setting term {term} differs from "
                                                           f"{vocab.ABNORMAL_SETTING_EN} / {vocab.ABNORMAL_SETTING_KO}"))
    for rid in c.ids("REG"):
        row = c.items[rid]
        if row.get("quote") and not rid.startswith(QUOTE_PREFIXES):
            out.append(_f("SR-15", PROBLEM, rid, f"{rid}: a verbatim quote on a row that is neither UN R100 nor Korean "
                                                 "law (paraphrase only)"))
        if row.get("surrogate_note") != vocab.SURROGATE_NOTE:
            out.append(_f("SR-15", PROBLEM, rid, f"{rid}: the surrogate note differs from the D-06 sentence"))
    for hit in vocab.find_forbidden_in(c.doc, skip_keys=("quote", "status_words")):
        # the message never repeats the word or its context: a report or page that shows the finding would carry the
        # word outside every exemption (D-17); the path and the list say where to look
        where = hit["path"] or "the concept"
        out.append(_f("SR-15", PROBLEM, hit["path"] or "concept",
                      f"a word of the D-17 list {hit['list']} in {where}; reword that text (the word is not repeated "
                      "here: bms_core.safety_vocab.find_forbidden shows it)"))
    return out


_RULE_FUNCS = {"SR-01": _sr01, "SR-02": _sr02, "SR-03": _sr03, "SR-04": _sr04, "SR-05": _sr05, "SR-06": _sr06,
               "SR-07": _sr07, "SR-08": _sr08, "SR-09": _sr09, "SR-10": _sr10, "SR-11": _sr11, "SR-12": _sr12,
               "SR-13": _sr13, "SR-15": _sr15}


def static_rules(concept: SafetyConcept, reqsets: Mapping[str, RequirementSet], *,
                 rules: Iterable[str] = ALL_RULES) -> list[Finding]:
    """The findings of the binding check (rule BIND) and the static rules (design 8.4), sorted by rule. ``reqsets``
    maps set id -> loaded RequirementSet (load_reqsets). A finding never changes a verdict or an exit code."""
    rules = tuple(rules)
    unknown = [r for r in rules if r != "BIND" and r not in _RULE_FUNCS]
    if unknown:
        raise ValueError(f"unknown rules {unknown}: use {', '.join(ALL_RULES)}")
    out: list[Finding] = []
    if "BIND" in rules:
        out += check_bindings(concept, reqsets)
    ctx = _Ctx(concept, reqsets)
    for rule in RULES_SR:
        if rule in rules:
            out += _RULE_FUNCS[rule](ctx)
    seen, unique = set(), []
    for f in sorted(out, key=finding_sort_key):
        key = (f.rule, f.kind, tuple(f.ids), f.message)
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


__all__ = [
    "DEFAULT_CONCEPT", "Finding", "SafetyConcept", "load_concept", "load_reqsets", "check_bindings", "binding_state",
    "static_rules", "derived_config_sha256", "item_content_sha256", "approval_entry", "summarise", "ALL_RULES",
    "RULES_SR", "RULE_TITLES", "RULE_ORDER", "finding_sort_key", "actuator_delay_ticks",
    "PROBLEM", "INFORMATION", "KNOWN_DEVIATION", "KINDS", "ASIL_ORDER", "CLASS_ORDER",
    "SCOPES", "ROLE_TIER1", "ROLE_TIER2", "BLOCK_SCOPES", "ORACLE_TOKENS",
    "read_evidence", "rollup", "write_safety_evidence",
]
