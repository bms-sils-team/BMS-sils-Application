"""Evidence roll-up of the safety concept (design 8.2 and 8.4 steps 4-6; static rule SR-14).

Reads the evidence the platform already writes (suite_result.json of Tier A and Tier B suites, run_record.json of
closed-loop runs), maps every check to the REQ rows it names, keeps only the checks of each link's evidence scope, and
goes up the credited hierarchy of the safety concept (bms_core/safety.py) to the safety goals. The result is the data
of report section 7a and of the UI page (matrices A, B, D, F, G) and ``safety_evidence.json`` (``write_safety_evidence``).
Nothing here judges a DUT: verdicts are taken from the evidence as recorded, and a status never changes a verdict.

Evidence keys (SR-14). Generated scenario ids repeat across requirement sets (REQSET-M50T-3S4P-V0 and the safety set
share 174 ids), so every record is keyed by (requirement set id, scenario id, scenario sha256). Records of different
sets never merge. A record counts only for the set the concept binds (id, version and sha256 equal, rule BIND); the
evidence of another set (a set built from the setup table, an edited set) is listed as unbound and never rolled up.
Pseudo results of family SETTINGS (CHK-SETTING-ENVELOPE rows) are never evidence. The DUT identity of every record is
kept (the source sha256 where the record names it, else the DLL sha256); a selection of several DUT builds is
reported, not resolved.

Evidence scopes (design 5.1; ``evidence_scopes`` of the concept). For each link only the checks of its scope count:
the trip scope of a tier-2 row (trip timing, no false trip, outputs while tripped, cut-off, reaction budget, the
reference trace up to the first expected recovery tick; REC scenarios excluded), the recovery scope that follows the
v2 contract (shown under its known deviation, never rolled up), the no-unintended-trip scope (CHK-FALSE-TRIP,
CHK-FS-NO-FALSE and CHK-TRIP-LATENCY on its early side: an EARLY_TRIP FAIL counts, LATE_TRIP and MISSED_TRIP are outside
this scope and stay visible under the full scope of the row, critique C12) and the full scope. The generic checks
(GENERIC_CHECKS: a DUT that could not be judged, an unusable requirement, an undefined tick grid, ...) count in every
scope, so an INCONCLUSIVE of that kind is never filtered away. The split of CHK-TRACE-REFMODEL before and after the
first expected recovery tick is a heuristic until the reference model tags phases (LIMITATIONS).

Statuses (design 8.2): the four status words of bms_core.safety_vocab only. A leaf (an SWSR row, or a TSR row without
children) is "not applicable in SIL" for realisation out_of_sil, "missing" for realisation v3, an unbuilt new check, or
when no linked REQ row is assessed; "partial" when it is assessed but something is short (a profile item of design
7.7b, a declared tier, a REQ row assessed only INCONCLUSIVE or not at all, a plant-gated INCONCLUSIVE, realisation
v2_profile, timing evidence of a credited trip row); else "evidence generated". A parent (TSR, FSR, goal, regulation
row) follows the parent rule over its credited children only (plus the unit item U-DUT for a goal): children "not
applicable in SIL" are ignored, none left gives "not applicable in SIL", all "evidence generated" gives "evidence
generated", all "missing" gives "missing", anything else "partial". Related rows (context links) are shown in their own
block per goal and never rolled up. Verdict counts (PASS / FAIL / INCONCLUSIVE / not assessed) are shown next to every
status and summed over the distinct pieces of evidence below a row, so a FAIL is never hidden behind a status. A FAIL
that the credited scopes of a row leave out (a REC scenario or a recovery check outside the trip scope, a late trip
outside the no-unintended-trip scope, non-credited evidence) is not in those counts and never changes a status:
``fail_outside_scope`` counts such pieces of evidence below the row, so a FAIL is not hidden behind a scope either.

Output of ``rollup`` (``safety_evidence.json``), one entry per row in ``rows``, by ``type``:

* every row: id, type, title, link (credited | related | regulation | non_credited), parents, status (one of the four
  words), status_ko, reasons, verdicts {PASS, FAIL, INCONCLUSIVE, not_assessed}, tiers {A, B} (verdict counts per
  tier), fail_outside_scope (FAILs below the row outside its credited scopes; 0 for the unit items), deviations;
* SG, FSR, TSR, SWSR: goals, related_goals, regulation_refs, asil {value, badge}, badge (approved | DRAFT, design
  8.3), approval (approved | approval stale | DRAFT, critique C10), realisation (leaves), derived_classes, driver, allocation, timing {budget_ticks, worst_ticks}; parents and goals
  add children and child_status_counts, goals add related (the grey block); leaves add scopes, links (their REQ rows
  with verdicts), non_credited (recovery-scope evidence with its deviation), outside_scope (the FAILs that
  fail_outside_scope counts: set, row, scenario id and sha256, family, variant, tier, run id, source, failing
  checks), supersedes,
  declared_tiers and profile
  {required, evidenced, missing} (design 7.7b), and timing.basis (CHK-REACTION-BUDGET, or CHK-TRIP-LATENCY for rows
  without a measured budget);
* REQ (one per REQ row and scope the concept links; id "<set id>:<row id>"): reqset, req, scope, kind, channel,
  approval, declared_tiers, methods, timing;
* U (U1 .. U7 of design 7.7a and the unit item U-DUT) and REG (regulation rows, also matrix D: regulation, edition,
  clause, aspect, summary, quote, sil_role, links, scenarios, reachable and status_now as status words, deviations =
  the regulation deviations of its scenarios, surrogate_note).
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from bms_core import safety_vocab as vocab
from bms_core.requirements import ROOT, RequirementSet
from bms_core.safety import (INFORMATION, PROBLEM, RULES_SR, Finding, SafetyConcept, actuator_delay_ticks,
                             binding_state, finding_sort_key, static_rules)

SCHEMA = "bms-sils/safety-evidence/1"
PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"
NOT_ASSESSED = "not_assessed"
VERDICT_KEYS = (PASS, FAIL, INCONCLUSIVE, NOT_ASSESSED)
EG, PARTIAL, MISSING, NA = vocab.STATUS_EN
SETTINGS_FAMILY = "SETTINGS"

#: Checks that count in every evidence scope: they say whether the row could be judged at all.
GENERIC_CHECKS = frozenset({"CHK-REQ-USABLE", "CHK-APPLICABILITY", "CHK-DUT", "CHK-ENGINE", "CHK-KIND", "CHK-COND-REACHED",
                            "CHK-ONSET", "CHK-SIGNAL", "CHK-TICKGRID", "CHK-SCENARIO", "CHK-FS-SPEC"})
#: INCONCLUSIVE reason codes that mean "this row was not evaluated here" (no check for its kind, an undefined
#: expectation, a run outside the row's applicability): such a piece of evidence counts as not assessed.
NOT_ASSESSED_CODES = frozenset({"KIND_NOT_EVALUATED", "REQ_UNDEFINED", "NOT_APPLICABLE"})
#: INCONCLUSIVE reason codes of the plant validity gate (design 4.6).
PLANT_CODES = frozenset({"PLANT_OUT_OF_VALIDITY", "PLANT_UNVALIDATED"})
#: Evidence scopes as the concept defines them (design 5.1); used when a concept carries none.
DEFAULT_SCOPES = {
    "trip": {"checks": ["CHK-TRIP-LATENCY", "CHK-FALSE-TRIP", "CHK-FET-*-DURING", "CHK-FAULTMASK", "CHK-PHYS-CUTOFF",
                        "CHK-REACTION-BUDGET", "CHK-TRACE-REFMODEL (up to the first expected recovery tick)"],
             "excluded_families": ["REC"],
             "excluded_checks": ["CHK-RECOVERY-LATENCY", "CHK-RECOVERY-COND", "CHK-PHYS-RESUME",
                                 "CHK-TRACE-REFMODEL (after the first expected recovery tick)"]},
    "recovery_v2_contract": {"checks": ["CHK-RECOVERY-LATENCY", "CHK-RECOVERY-COND", "CHK-PHYS-RESUME",
                                        "CHK-TRACE-REFMODEL (after the first expected recovery tick)"],
                             "families": ["REC"]},
    "no_unintended_trip": {"checks": ["CHK-FALSE-TRIP", "CHK-TRIP-LATENCY (early side only)", "CHK-FS-NO-FALSE"]},
    "full": {"checks": ["*"]},
}
#: Verification methods of the requirement-level profile (design 7.7b), in profile order.
METHODS = ("requirements_based", "boundary_value", "equivalence_class", "fault_injection", "back_to_back",
           "corrupted_calibration_state", "validity_edge_boundaries", "timing")
#: Design 7.7b: what a row of each ASIL needs (cumulative); a credited trip row also needs "timing".
PROFILE_BY_ASIL = {
    "QM": ("requirements_based", "boundary_value"),
    "A": ("requirements_based", "boundary_value", "equivalence_class"),
    "B": ("requirements_based", "boundary_value", "equivalence_class", "fault_injection"),
    "C": ("requirements_based", "boundary_value", "equivalence_class", "fault_injection", "back_to_back"),
    "D": ("requirements_based", "boundary_value", "equivalence_class", "fault_injection", "back_to_back",
          "corrupted_calibration_state", "validity_edge_boundaries"),
}
_BV_VARIANTS = {"THR": {"AT", "JUSTBELOW", "JUSTABOVE"}, "TIM": {"N-1", "N", "N+1"}}
_BV_FS_VARIANTS = {"ZERO-V", "MAX-EQ-MIN"}
_EC_VARIANTS = {"THR": {"NORMAL", "FAR"}}
UNIT_ITEM = "U-DUT"
LIMITATIONS = (
    "The reference trace (CHK-TRACE-REFMODEL) is split at the first expected recovery tick of a row: a mismatch before "
    "it counts in the trip scope, a mismatch after it in the recovery scope. This is a heuristic until the reference "
    "model tags the trip and recovery phases (Phase 2).",
    "Statuses say how complete the evidence is; verdicts say what it shows. Classification metadata never changes a "
    "verdict, and the static findings never change a verdict or an exit code.",
    "Tier-2 rows are verified with the v2 safety calibration profile in isolation; concurrent operation with tier 1 is "
    "not verified (DEV-11).",
)
#: Reasons in plain words (the data keys out_of_sil and not_assessable_in_sil are not shown to a reader).
OUT_OF_SIL_LEAF = "realisation: outside SIL (a hardware, vehicle or target topic)"
OUT_OF_SIL_GOAL = "realisation: outside SIL (allocated outside the software)"
NOT_ASSESSABLE_REG = "SIL role: not assessable in SIL (a physical or documentation criterion)"
#: The profile items of design 7.7b as a reason names them (the keys of METHODS stay in profile.required / missing).
METHOD_TEXT = {"requirements_based": "requirements-based tests", "boundary_value": "boundary values",
               "equivalence_class": "equivalence classes", "fault_injection": "fault injection",
               "back_to_back": "back-to-back comparison", "corrupted_calibration_state": "corrupted calibration or state",
               "validity_edge_boundaries": "validity-edge boundaries", "timing": "timing"}
_SEP = re.compile(r"[,;\s]+")
_QUALIFIED = re.compile(r"^(\S+)\s*\((.+)\)\s*$")


# ----------------------------------------------------------------------------------------------- small helpers
def _named(req_id) -> list[str]:
    """Requirement ids a check names (one id or a comma list; as bms_core.evidence.trace.named_requirements)."""
    if req_id is None:
        return []
    items = req_id if isinstance(req_id, (list, tuple)) else [req_id]
    out: list[str] = []
    for item in items:
        for s in _SEP.split(str(item)):
            if s and s not in out:
                out.append(s)
    return out


def _verdict(v) -> str:
    """PASS / FAIL / INCONCLUSIVE, case-insensitive; anything else is INCONCLUSIVE (as bms_core.evidence.trace)."""
    s = v.strip().upper() if isinstance(v, str) else ""
    return s if s in (PASS, FAIL, INCONCLUSIVE) else INCONCLUSIVE


def _aggregate(verdicts: Iterable[str]) -> str:
    vs = set(verdicts)
    return FAIL if FAIL in vs else INCONCLUSIVE if INCONCLUSIVE in vs else PASS


def _counts(verdicts: Iterable[str]) -> dict:
    out = {k: 0 for k in VERDICT_KEYS}
    for v in verdicts:
        out[v] += 1
    return out


def _rel(p: Path, root: Optional[Path]) -> str:
    p = Path(p)
    try:
        return p.resolve().relative_to(Path(root or ROOT).resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _int(x) -> Optional[int]:
    if isinstance(x, bool) or x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else None


# ----------------------------------------------------------------------------------------------- evidence records
@dataclass
class EvidenceRecord:
    """One judged scenario: a result of a suite or a closed-loop run record."""

    key: tuple                    # (requirement set id, scenario id, scenario sha256)
    reqset_sha256: str
    tier: str                     # 'A' | 'B'
    family: str
    variant: str
    verifies: list
    verdict: str
    checks: list
    run_id: str = ""
    dut_sha256: str = ""          # DUT identity: the source sha256 where known, else the DLL sha256
    source: str = ""
    expect: str = ""
    profile: Optional[dict] = None
    dut: dict = field(default_factory=dict)

    @property
    def reqset_id(self) -> str:
        return self.key[0]

    @property
    def scenario_id(self) -> str:
        return self.key[1]

    @property
    def scenario_sha256(self) -> str:
        return self.key[2]

    def to_dict(self) -> dict:
        return {"key": list(self.key), "reqset_sha256": self.reqset_sha256, "tier": self.tier, "family": self.family,
                "variant": self.variant, "verifies": list(self.verifies), "verdict": self.verdict,
                "run_id": self.run_id, "dut_sha256": self.dut_sha256, "source": self.source, "expect": self.expect,
                "n_checks": len(self.checks)}


def _suite_file(p: Path) -> Optional[Path]:
    p = Path(p)
    if p.is_dir():
        p = p / "suite_result.json"
    return p if p.is_file() else None


def _run_file(p: Path) -> Optional[Path]:
    p = Path(p)
    if p.is_dir():
        p = p / "run_record.json"
    return p if p.is_file() else None


def _suite_dut(doc: dict, tier: str) -> dict:
    """{dll_sha256, sources_sha256, identity} of a suite: a Tier A suite names its DLL and, through the build record,
    its source files (one source: that file's sha256); a Tier B suite (suite-b) records the sha256 of its sources."""
    dll = str(doc.get("dut_dll_sha256") or "")
    if tier == "B":
        return {"dll_sha256": None, "sources_sha256": dll or None, "identity": dll}
    srcs = (((doc.get("dut_check") or {}).get("build_record") or {}).get("sources")) or []
    shas = [s.get("sha256") for s in srcs if isinstance(s, dict) and s.get("sha256")]
    src = shas[0] if len(shas) == 1 and len(srcs) == 1 else None
    return {"dll_sha256": dll or None, "sources_sha256": src, "identity": src or dll}


def read_evidence(suites: Iterable[Path] = (), runs: Iterable[Path] = (), *,
                  root: Optional[Path] = None) -> tuple[list[EvidenceRecord], list[Finding]]:
    """Evidence records of suite results (suite_result.json, or the folder that holds it) and closed-loop run records
    (run_record.json, or its run folder), with the SR-14 findings of the selection (sorted by
    bms_core.safety.finding_sort_key, paths relative to ``root``, so they do not depend on the order of the inputs or
    on where the repository is checked out).

    The tier is the suite's ``tier`` key, else inferred (results with a run_id or of family CL are Tier B). A run that
    a loaded suite already counts (same run_id, scenario sha256 and verdict) is read once; a suite file given twice is
    read once. Results of family SETTINGS are never evidence. SR-14: a record without a requirement-set id is dropped
    (problem); one key with different verdicts is a problem (both records are kept, so no FAIL is hidden); one
    (set, scenario id) with different scenario sha256 and a selection of several DUT builds are information."""
    records: list[EvidenceRecord] = []
    findings: list[Finding] = []
    seen_files: set = set()
    suite_runs: set = set()
    for p in suites or ():
        f = _suite_file(p)
        if f is None:
            where = _rel(Path(p), root)               # never the absolute path: the output stays the same on any checkout
            findings.append(Finding("SR-14", INFORMATION, [where], f"no suite_result.json at {where}"))
            continue
        if f.resolve() in seen_files:
            continue
        seen_files.add(f.resolve())
        try:
            doc = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            findings.append(Finding("SR-14", PROBLEM, [_rel(f, root)], f"{_rel(f, root)} cannot be read: {e}"))
            continue
        results = [r for r in doc.get("results") or [] if isinstance(r, dict)]
        tier = str(doc.get("tier") or ("B" if any(r.get("run_id") or r.get("family") == "CL" for r in results) else "A"))
        dut = _suite_dut(doc, tier)
        for r in results:
            if r.get("family") == SETTINGS_FAMILY:
                continue
            rec = EvidenceRecord(
                key=(str(doc.get("reqset_id") or ""), str(r.get("scenario_id") or ""), str(r.get("scenario_sha256") or "")),
                reqset_sha256=str(doc.get("reqset_sha256") or ""), tier=tier, family=str(r.get("family") or "?"),
                variant=str(r.get("variant") or "?"), verifies=[str(v) for v in r.get("verifies") or []],
                verdict=_verdict(r.get("verdict")), checks=[c for c in r.get("checks") or [] if isinstance(c, dict)],
                run_id=str(r.get("run_id") or ""), dut_sha256=dut["identity"], source=_rel(f, root),
                expect=str(r.get("expect") or ""), profile=doc.get("profile"), dut=dut)
            if rec.run_id:
                suite_runs.add((rec.run_id, rec.scenario_sha256, rec.verdict))
            records.append(rec)
    for p in runs or ():
        f = _run_file(p)
        if f is None:
            where = _rel(Path(p), root)
            findings.append(Finding("SR-14", INFORMATION, [where], f"no run_record.json at {where}"))
            continue
        if f.resolve() in seen_files:
            continue
        seen_files.add(f.resolve())
        try:
            doc = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            findings.append(Finding("SR-14", PROBLEM, [_rel(f, root)], f"{_rel(f, root)} cannot be read: {e}"))
            continue
        sc, rs, res = doc.get("scenario") or {}, doc.get("reqset") or {}, doc.get("results") or {}
        gen = sc.get("generator") or {}
        src_sha = (doc.get("dut") or {}).get("sources_sha256")
        rec = EvidenceRecord(
            key=(str(rs.get("id") or ""), str(sc.get("id") or ""), str(sc.get("sha256") or "")),
            reqset_sha256=str(rs.get("sha256") or ""), tier=str(doc.get("tier") or "B"),
            family=str(gen.get("family") or "CL"), variant=str(gen.get("variant") or "?"),
            verifies=[str(v) for v in sc.get("verifies") or []], verdict=_verdict(res.get("verdict")),
            checks=[c for c in res.get("checks") or [] if isinstance(c, dict)], run_id=str(doc.get("run_id") or f.parent.name),
            dut_sha256=str(src_sha or ""), source=_rel(f, root), expect=str(sc.get("expect") or ""),
            profile=doc.get("profile"), dut={"dll_sha256": None, "sources_sha256": src_sha, "identity": str(src_sha or "")})
        if rec.family == SETTINGS_FAMILY:
            continue
        if (rec.run_id, rec.scenario_sha256, rec.verdict) in suite_runs:
            continue                              # the suite already counts this run
        records.append(rec)
    # SR-14 on the selection
    kept = []
    for rec in records:
        if not rec.reqset_id:
            findings.append(Finding("SR-14", PROBLEM, [rec.source, rec.scenario_id],
                                    f"evidence without a requirement-set id: {rec.scenario_id} in {rec.source} is not read"))
        else:
            kept.append(rec)
    by_key: dict = {}
    by_id: dict = {}
    for rec in kept:
        by_key.setdefault(rec.key, []).append(rec)
        by_id.setdefault((rec.reqset_id, rec.scenario_id), set()).add(rec.scenario_sha256)
    for key, recs in sorted(by_key.items()):
        verdicts = sorted({r.verdict for r in recs})
        if len(verdicts) > 1:
            findings.append(Finding("SR-14", PROBLEM, [key[0], key[1]],
                                    f"ambiguous evidence: {key[1]} of {key[0]} (sha256 {key[2][:12]}...) has the verdicts "
                                    f"{', '.join(verdicts)} in {', '.join(sorted({r.source for r in recs}))}; every "
                                    "record is kept"))
    for (sid, scen), shas in sorted(by_id.items()):
        if len(shas) > 1:
            findings.append(Finding("SR-14", INFORMATION, [sid, scen],
                                    f"{scen} of {sid} appears with {len(shas)} different scenario contents (sha256 "
                                    f"{', '.join(sorted(s[:12] + '...' for s in shas))}); each is its own evidence key"))
    duts = sorted({r.dut_sha256 for r in kept if r.dut_sha256})
    if len(duts) > 1:
        findings.append(Finding("SR-14", INFORMATION, duts,
                                f"the selection holds evidence of {len(duts)} DUT builds "
                                f"({', '.join(d[:12] + '...' for d in duts)}); they are reported, not merged"))
    return kept, sorted(findings, key=finding_sort_key)


# ----------------------------------------------------------------------------------------------- scopes
def _scope_spec(scope: str, scopes: Optional[Mapping]) -> dict:
    table = scopes if scopes else DEFAULT_SCOPES
    spec = table.get(scope)
    if spec is None:
        raise ValueError(f"unknown evidence scope {scope!r}")
    return spec


def _entries(names: Iterable[str]) -> list[tuple[str, Optional[str]]]:
    out = []
    for n in names or []:
        m = _QUALIFIED.match(str(n))
        out.append((m.group(1), m.group(2).strip()) if m else (str(n).strip(), None))
    return out


def _recovery_lo(record: EvidenceRecord, req_id: str) -> Optional[int]:
    """Lower bound of the expected recovery tick of the row's CHK-RECOVERY-LATENCY in this scenario, if any."""
    for c in record.checks:
        if c.get("check_id") == "CHK-RECOVERY-LATENCY" and req_id in _named(c.get("req_id")):
            exp = c.get("expected")
            if isinstance(exp, dict) and isinstance(exp.get("recovery_tick"), list) and exp["recovery_tick"]:
                lo = _int(exp["recovery_tick"][0])
                if lo is not None:
                    return lo
    return None


def trace_part(check: dict, record: EvidenceRecord, req_id: str, channel: Optional[str] = None) -> str:
    """Which part of a CHK-TRACE-REFMODEL counts for a row: 'before' (up to the first expected recovery tick),
    'after' or 'both'. No recovery expected: the whole trace is 'before'. A PASS covers both parts; a FAIL belongs to the
    part of its first mismatch on the row's channel (the earliest mismatch of any channel when the channel is not given;
    'before' when no tick is recorded, so the trip side keeps it)."""
    lo = _recovery_lo(record, req_id)
    if lo is None:
        return "before"
    if _verdict(check.get("verdict")) == PASS:
        return "both"
    measured = check.get("measured") if isinstance(check.get("measured"), dict) else {}
    ticks = []
    for k, v in measured.items():
        if k.startswith("first_mismatch_") and isinstance(v, dict) and _int(v.get("tick")) is not None:
            if channel is None or k == f"first_mismatch_{channel}":
                ticks.append(_int(v["tick"]))
    if not ticks:
        return "before"
    return "before" if min(ticks) < lo else "after"


def scope_checks(record: EvidenceRecord, req_id: str, scope: str, *, scopes: Optional[Mapping] = None,
                 channel: Optional[str] = None) -> list[dict]:
    """The checks of a record that name ``req_id`` and count in ``scope`` (contract F, critique C12). Generic checks
    count in every scope; a record of an excluded family counts for nothing; in a scope with ``families`` every check
    of a record of those families counts; ``CHK-FET-*-DURING`` is a glob; the qualified trace and trip-latency entries
    follow ``trace_part`` and the early-side rule (LATE_TRIP and MISSED_TRIP are outside the no-unintended-trip
    scope)."""
    spec = _scope_spec(scope, scopes)
    if record.family == SETTINGS_FAMILY or record.family in (spec.get("excluded_families") or []):
        return []
    named = [c for c in record.checks if req_id in _named(c.get("req_id"))]
    entries = _entries(spec.get("checks"))
    if any(p == "*" for p, _ in entries):
        return named
    in_family = record.family in (spec.get("families") or [])
    out = []
    for c in named:
        cid = str(c.get("check_id") or "")
        if cid in GENERIC_CHECKS or in_family:
            out.append(c)
            continue
        for pattern, qual in entries:
            if not fnmatch.fnmatchcase(cid, pattern):
                continue
            if qual is None:
                out.append(c)
            elif qual.startswith("up to"):
                if trace_part(c, record, req_id, channel) in ("before", "both"):
                    out.append(c)
            elif qual.startswith("after"):
                if trace_part(c, record, req_id, channel) in ("after", "both"):
                    out.append(c)
            elif qual.startswith("early side"):
                if str(c.get("reason_code") or "") not in ("LATE_TRIP", "MISSED_TRIP"):
                    out.append(c)
            break
    return out


# ----------------------------------------------------------------------------------------------- pieces of evidence
def _unit(record: EvidenceRecord, req_id: str, scope: str, *, scopes, channel, kind: str, d_ticks: int) -> Optional[dict]:
    """The evidence one record gives one row in one scope, or None when the record says nothing in that scope."""
    spec = _scope_spec(scope, scopes)
    if record.family in (spec.get("excluded_families") or []):
        return None
    base = {"key": list(record.key), "tier": record.tier, "family": record.family, "variant": record.variant,
            "run_id": record.run_id, "source": record.source, "plant_gated": False, "reaction_ticks": None,
            "reaction_ok": False, "latency_n": None, "trace": False}
    if not record.checks:                          # an older file without checks: the scenario verdict
        return {**base, "verdict": record.verdict, "basis": "scenario verdict"}
    named_any = any(req_id in _named(c.get("req_id")) for c in record.checks)
    unattributed = [c for c in record.checks if _verdict(c.get("verdict")) == FAIL
                    and not any(x in record.verifies for x in _named(c.get("req_id")))]
    damaged = record.verdict == FAIL and not any(_verdict(c.get("verdict")) == FAIL for c in record.checks)
    if not named_any and not unattributed and not damaged:
        return {**base, "verdict": NOT_ASSESSED, "basis": "no check names the row"}
    in_scope = scope_checks(record, req_id, scope, scopes=scopes, channel=channel)
    if not in_scope and not unattributed and not damaged:
        return None
    assessed = [c for c in in_scope if not (_verdict(c.get("verdict")) == INCONCLUSIVE
                                            and str(c.get("reason_code")) in NOT_ASSESSED_CODES)]
    verdicts = [_verdict(c.get("verdict")) for c in assessed] + [FAIL] * len(unattributed) + ([FAIL] if damaged else [])
    if not verdicts:
        return {**base, "verdict": NOT_ASSESSED, "basis": "; ".join(sorted({str(c.get("reason_code")) for c in in_scope}))}
    u = {**base, "verdict": _aggregate(verdicts),
         "basis": "checks" + (" + unattributed FAIL" if unattributed or damaged else "")}
    for c in assessed:
        cid, code, m = c.get("check_id"), str(c.get("reason_code") or ""), c.get("measured")
        if _verdict(c.get("verdict")) == INCONCLUSIVE and code in PLANT_CODES:
            u["plant_gated"] = True
        if cid == "CHK-REACTION-BUDGET" and isinstance(m, dict) and code == "OK":
            n = _int(m.get("n_ticks"))
            if n is not None:
                u["reaction_ticks"] = max(u["reaction_ticks"] or 0, n)
                u["reaction_ok"] = u["reaction_ok"] or _verdict(c.get("verdict")) == PASS
        if cid == "CHK-TRIP-LATENCY" and isinstance(m, dict) and _int(m.get("latency_ticks")) is not None:
            n = _int(m["latency_ticks"]) + 1 + d_ticks
            u["latency_n"] = max(u["latency_n"] or 0, n)
        if cid == "CHK-TRACE-REFMODEL":
            u["trace"] = True
    u["methods"] = sorted(_methods(u, kind))
    return u


def _methods(u: dict, kind: str) -> set:
    """Methods of design 7.7b a piece of evidence shows (contract F mapping on generator variants); only PASS or FAIL
    show a method."""
    if u["verdict"] not in (PASS, FAIL):
        return set()
    fam, var = u["family"], u["variant"]
    out = {"requirements_based"}
    if var in _BV_VARIANTS.get(fam, set()) or (kind == "fail_safe" and fam == "FS" and var in _BV_FS_VARIANTS):
        out.add("boundary_value")
    if var in _EC_VARIANTS.get(fam, set()):
        out.add("equivalence_class")
    if fam in ("SENS", "FS"):
        out.add("fault_injection")
    if u.get("trace"):
        out.add("back_to_back")
    if fam in ("FS-CFG", "FS-STATE"):
        out.add("corrupted_calibration_state")
    if fam == "FS" and var.startswith("T-EDGE"):
        out.add("validity_edge_boundaries")
    if u.get("reaction_ok"):
        out.add("timing")
    return out


# ----------------------------------------------------------------------------------------------- the roll-up
class _Rollup:
    def __init__(self, concept: SafetyConcept, reqsets: Mapping[str, RequirementSet], records: list[EvidenceRecord], *,
                 dut_sha256: Optional[str], static: list[Finding], coverage_union) -> None:
        self.c = concept
        self.sets = dict(reqsets)
        self.state = binding_state(concept, reqsets)
        self.scopes = concept.evidence_scopes or DEFAULT_SCOPES
        self.static = static
        self.coverage_union = coverage_union
        self.findings: list[Finding] = []
        self.counted: list[EvidenceRecord] = []
        self.unbound: dict = {}
        other_dut = 0
        for rec in records:
            sid = rec.reqset_id
            rs = self.sets.get(sid)
            if self.state.get(sid) != "bound" or rs is None or rec.reqset_sha256 != rs.sha256:
                k = (sid, rec.reqset_sha256)
                self.unbound[k] = self.unbound.get(k, 0) + 1
                continue
            if dut_sha256 and dut_sha256 not in (rec.dut_sha256, rec.dut.get("dll_sha256"), rec.dut.get("sources_sha256")):
                other_dut += 1
                continue
            self.counted.append(rec)
        for (sid, sha), n in sorted(self.unbound.items()):
            why = self.state.get(sid, "unbound")
            detail = (f"the records were judged against other bytes (sha256 {sha[:12]}...) than the bound set"
                      if why == "bound" else f"the set is {why} (sha256 {sha[:12]}...)")
            self.findings.append(Finding("SR-14", INFORMATION, [sid], f"evidence of {sid} is not rolled up ({n} of the "
                                                                     f"loaded records): {detail}"))
        if other_dut:
            self.findings.append(Finding("SR-14", INFORMATION, [dut_sha256], f"evidence of other DUT builds is not rolled "
                                                                            f"up ({other_dut} of the loaded records): the "
                                                                            f"roll-up is limited to {dut_sha256[:12]}..."))
        self.by_set_req: dict = {}
        for i, rec in enumerate(self.counted):
            for rid in rec.verifies:
                self.by_set_req.setdefault((rec.reqset_id, rid), []).append(i)
        self.families = {r.family for r in self.counted}
        self.check_ids = {str(c.get("check_id")) for r in self.counted for c in r.checks}
        self.sr03 = {i for f in static if f.rule == "SR-03" and f.kind == PROBLEM for i in f.ids}
        self._link: dict = {}
        self._row: dict = {}

    # ---------------------------------------------------------------- one REQ row in one scope
    def link(self, sid: str, req: str, scope: Optional[str]) -> dict:
        scope = scope or "full"
        k = (sid, req, scope)
        if k in self._link:
            return self._link[k]
        rs = self.sets.get(sid)
        lr = None
        if rs is not None:
            lr = next((r for r in rs.requirements if r.id == req), None)
        kind = lr.kind if lr else ""
        channel = lr.data.get("channel") if lr else None
        # d of design 4.3 as SR-03 reads it (an actuator delay of 0 ticks stays 0)
        d = actuator_delay_ticks(self.c, rs)
        units = []
        if self.state.get(sid) == "bound":
            for i in self.by_set_req.get((sid, req), []):
                u = _unit(self.counted[i], req, scope, scopes=self.scopes, channel=channel, kind=kind, d_ticks=d)
                if u is not None:
                    units.append({**u, "id": (i, sid, req, scope)})
        verdicts = _counts(u["verdict"] for u in units)
        by_tier = {t: _counts(u["verdict"] for u in units if u["tier"] == t) for t in ("A", "B")}
        assessed = [u for u in units if u["verdict"] != NOT_ASSESSED]
        app = (lr.data.get("applicability") if lr else None) or {}
        rb = (lr.data.get("reaction_budget") if lr else None) or {}
        reaction = [u["reaction_ticks"] for u in units if u["reaction_ticks"] is not None]
        latency = [u["latency_n"] for u in units if u["latency_n"] is not None]
        worst = max(reaction) if reaction else (max(latency) if latency else None)
        out = {
            "reqset": sid, "req": req, "scope": scope, "kind": kind, "channel": channel, "found": lr is not None,
            "bound": self.state.get(sid) == "bound", "units": units, "verdicts": verdicts, "tiers": by_tier,
            "assessed": bool(assessed),
            "assessed_tiers": sorted({u["tier"] for u in assessed}),
            "declared_tiers": list(app.get("tiers") or []),
            "inconclusive_only": bool(assessed) and all(u["verdict"] == INCONCLUSIVE for u in assessed),
            "plant_gated": any(u["plant_gated"] for u in assessed),
            "methods": sorted({m for u in assessed for m in u.get("methods", [])}),
            "timing": {"budget_ticks": _int(rb.get("ticks")), "worst_ticks": worst,
                       "basis": "CHK-REACTION-BUDGET" if reaction else "CHK-TRIP-LATENCY" if latency else None},
            "reaction_ok": any(u["reaction_ok"] for u in assessed),
            "sr03_problem": f"{sid}:{req}" in self.sr03,
        }
        self._link[k] = out
        return out

    # ---------------------------------------------------------------- FAILs outside the credited scope
    def _fail_pieces(self, sid: str, req: str) -> dict:
        """{(record, set, row): piece} of every piece of evidence whose full scope of the row is FAIL."""
        out = {}
        for u in self.link(sid, req, "full")["units"]:
            if u["verdict"] != FAIL:
                continue
            i = u["id"][0]
            rec = self.counted[i]
            failing = sorted({str(c.get("check_id")) for c in rec.checks
                              if _verdict(c.get("verdict")) == FAIL and req in _named(c.get("req_id"))})
            out[(i, sid, req)] = {"reqset": sid, "req": req, "scenario_id": rec.scenario_id,
                                  "scenario_sha256": rec.scenario_sha256, "family": rec.family, "variant": rec.variant,
                                  "tier": rec.tier, "run_id": rec.run_id, "source": rec.source, "checks": failing}
        return out

    def _outside(self, rows: Iterable[tuple], units: Mapping) -> dict:
        """The FAIL pieces of the REQ rows ``rows`` ((set id, row id) pairs) that ``units`` (the evidence a row counts,
        keyed (record, set, row, scope)) does not count as FAIL: a REC scenario or a recovery check outside the trip
        scope, a late trip outside the no-unintended-trip scope, non-credited evidence. They never change a status or
        the verdict counts; ``fail_outside_scope`` shows how many there are, so that no FAIL is hidden by a scope."""
        shown = {uid[:3] for uid, (v, _) in units.items() if v == FAIL}
        out: dict = {}
        for sid, req in rows:
            for pid, piece in self._fail_pieces(sid, req).items():
                if pid not in shown:
                    out[pid] = piece
        return out

    @staticmethod
    def _merge_outside(rows: Iterable[dict], units: Mapping) -> dict:
        """The union of the children's FAILs outside their credited scope that the parent's own counts do not show."""
        shown = {uid[:3] for uid, (v, _) in units.items() if v == FAIL}
        out: dict = {}
        for r in rows:
            for pid, piece in (r.get("_outside") or {}).items():
                if pid not in shown:
                    out[pid] = piece
        return out

    # ---------------------------------------------------------------- rows of the concept
    def _built(self, it: dict) -> list[str]:
        """The new checks and generator families a new_check row names that the loaded evidence does not show yet
        (static rules SR-nn are built when bms_core.safety has the rule)."""
        ev = it.get("evidence") or {}
        unbuilt = []
        for chk in ev.get("checks_new") or []:
            chk = str(chk)
            if chk.startswith("SR-"):
                if chk[:5] not in RULES_SR:
                    unbuilt.append(chk)
            elif chk not in self.check_ids:
                unbuilt.append(chk)
        fams = list(ev.get("generator_families_new") or [])
        if ev.get("generator_family_new"):
            fams.append(ev["generator_family_new"])
        unbuilt += [str(f) for f in fams if str(f) not in self.families]
        return unbuilt

    def row(self, rid: str) -> dict:
        if rid in self._row:
            return self._row[rid]
        c = self.c
        kind = c.kind_of(rid)
        if kind == "SG":
            r = self._goal(rid)
        elif c.leaf(rid):
            r = self._leaf(rid)
        else:
            r = self._parent(rid)
        self._row[rid] = r
        return r

    def _base(self, rid: str, typ: str) -> dict:
        c = self.c
        it = c.item(rid)
        asil = c.asil(rid)
        return {"id": rid, "type": typ, "title": c.title(rid),
                "link": "credited" if c.credited(rid) else "related", "parents": c.parents(rid),
                "related_goals": list(it.get("related_goals") or []), "goals": c.goals_of(rid),
                "regulation_refs": c.regulation(rid),
                "asil": {"value": asil, "badge": c.badge(rid, "asil" if typ == "SG" else None)} if asil else None,
                "realisation": c.leaf_class(rid), "derived_classes": c.derived_classes(rid) if typ != "SG" else [],
                "driver": it.get("driver"), "allocation": list(it.get("allocation") or []),
                "badge": c.badge(rid), "approval": c.approval_label(rid), "deviations": self._deviations(rid)}

    def _deviations(self, rid: str) -> list[str]:
        c, out = self.c, []
        for d in c.ids("DEV"):
            dv = c.item(d)
            goals = dv["goal"] if isinstance(dv.get("goal"), list) else [dv.get("goal")]
            reqs = dv["requirement"] if isinstance(dv.get("requirement"), list) else [dv.get("requirement")]
            if rid in reqs or (c.kind_of(rid) == "SG" and rid in goals):
                out.append(d)
        for link in c.req_links(rid, ("realized_by", "non_credited_evidence")):
            if link["deviation"] and link["deviation"] not in out:
                out.append(link["deviation"])
        return sorted(out)

    def _finish(self, r: dict, status: str, reasons: list[str], units: dict, outside: Optional[dict] = None) -> dict:
        """Set the status and the verdict counts; ``units`` maps a piece of evidence (record, set, row, scope) to its
        (verdict, tier), so a piece below several children is counted once. ``outside`` holds the FAILs outside the
        credited scope (_outside): counted in ``fail_outside_scope``, never in the verdicts or the status."""
        r["status"] = status
        r["status_ko"] = vocab.STATUS_KO[status]
        r["reasons"] = reasons
        r["verdicts"] = _counts(v for v, _ in units.values())
        r["tiers"] = {t: _counts(v for v, tier in units.values() if tier == t) for t in ("A", "B")}
        r["_units"] = units
        r["_outside"] = dict(outside or {})
        r["fail_outside_scope"] = len(r["_outside"])
        return r

    def _leaf(self, rid: str) -> dict:
        c = self.c
        it = c.item(rid)
        typ = c.kind_of(rid)
        r = self._base(rid, typ)
        cls = c.leaf_class(rid)
        links = c.req_links(rid, ("realized_by", "modelled_by"))
        evs = [self.link(l["reqset"], l["req"], l["scope"]) for l in links]
        r["scopes"] = sorted({l["scope"] or "full" for l in links})
        r["links"] = [{"reqset": e["reqset"], "req": e["req"], "scope": e["scope"], "verdicts": e["verdicts"],
                       "assessed": e["assessed"]} for e in evs]
        r["non_credited"] = []
        for l in c.req_links(rid, ("non_credited_evidence",)):
            e = self.link(l["reqset"], l["req"], l["scope"])
            r["non_credited"].append({"reqset": e["reqset"], "req": e["req"], "scope": e["scope"],
                                      "deviation": l["deviation"], "verdicts": e["verdicts"]})
        r["supersedes"] = c.supersedes(rid)
        units = {u["id"]: (u["verdict"], u["tier"]) for e in evs for u in e["units"]}
        # FAILs of the linked REQ rows (credited links and non-credited evidence) that the credited scopes leave out
        outside = self._outside([(l["reqset"], l["req"]) for l in
                                 c.req_links(rid, ("realized_by", "modelled_by", "non_credited_evidence"))], units)
        r["outside_scope"] = sorted(outside.values(), key=lambda p: (p["reqset"], p["req"], p["scenario_id"],
                                                                     p["scenario_sha256"], p["tier"], p["source"],
                                                                     p["run_id"]))
        declared = list((it.get("evidence") or {}).get("tiers") or [])
        if not declared:
            declared = sorted({t for e in evs for t in e["declared_tiers"]})
        r["declared_tiers"] = declared
        credited = c.credited(rid)
        trip_links = [e for e in evs if e["kind"] == "trip" and e["scope"] in ("trip", "full")]
        required = list(PROFILE_BY_ASIL.get(c.asil(rid) or "QM", PROFILE_BY_ASIL["QM"]))
        if credited and trip_links:
            required.append("timing")
        evidenced = {m for e in evs if e["assessed"] for m in e["methods"] if m != "timing"}
        # timing (design 4.5 T1 + T2): no SR-03 problem and a measured CHK-REACTION-BUDGET PASS on every assessed trip
        # link (a trip link that is not assessed at all is a reason of its own)
        assessed_trips = [e for e in trip_links if e["assessed"]]
        if assessed_trips and all(e["reaction_ok"] and not e["sr03_problem"] for e in assessed_trips):
            evidenced.add("timing")
        r["profile"] = {"required": required, "evidenced": [m for m in METHODS if m in evidenced and m in required],
                        "missing": [m for m in required if m not in evidenced]}
        reaction = [e["timing"]["worst_ticks"] for e in trip_links if e["timing"]["worst_ticks"] is not None]
        budgets = [e["timing"]["budget_ticks"] for e in trip_links if e["timing"]["budget_ticks"] is not None]
        bases = sorted({e["timing"]["basis"] for e in trip_links if e["timing"]["basis"]})
        r["timing"] = {"budget_ticks": max(budgets) if budgets else None, "worst_ticks": max(reaction) if reaction else None,
                       "basis": bases[0] if len(bases) == 1 else (bases or None)}
        reasons: list[str] = []
        if cls == "out_of_sil":
            return self._finish(r, NA, [OUT_OF_SIL_LEAF], units, outside)
        if cls == "v3":
            pr = (it.get("planned_row") or {}).get("id")
            return self._finish(r, MISSING, [f"needs DUT interface v3" + (f" (planned row {pr})" if pr else "")], units,
                                outside)
        if cls == "new_check":
            unbuilt = self._built(it)
            if unbuilt:
                return self._finish(r, MISSING, [f"new check or generator family not built yet: {', '.join(unbuilt)}"],
                                    units, outside)
        if not evs or not any(e["assessed"] for e in evs):
            why = []
            for e in evs:
                where = f"{e['req']} ({e['reqset']})"
                if not e["bound"]:
                    why.append(f"{where}: evidence of the set is not bound ({self.state.get(e['reqset'])})")
                elif not e["units"]:
                    why.append(f"{where}: not covered by the loaded evidence")
                else:
                    why.append(f"{where}: not evaluated (no check for it in the loaded evidence)")
            return self._finish(r, MISSING, ["no linked REQ row is assessed in the loaded evidence"] + why, units,
                                outside)
        for e in evs:
            if not e["assessed"]:
                reasons.append(f"{e['req']} ({e['reqset']}, scope {e['scope']}) is not assessed in the loaded evidence")
            elif e["inconclusive_only"]:
                reasons.append(f"{e['req']} ({e['reqset']}) is assessed only INCONCLUSIVE")
            if e["plant_gated"]:
                reasons.append(f"a plant-dependent claim on {e['req']} is INCONCLUSIVE (plant validity gate)")
        assessed_tiers = {t for e in evs for t in e["assessed_tiers"]}
        for t in declared:
            if t not in assessed_tiers:
                reasons.append(f"declared tier {t} has no assessed scenario")
        if cls == "v2_profile":
            reasons.append("tier verified in isolation with the v2 safety calibration profile (DEV-11)")
        if r["profile"]["missing"]:
            reasons.append(f"profile items without evidence (design 7.7b, ASIL {c.asil(rid) or 'QM'}): "
                           f"{', '.join(METHOD_TEXT.get(m, m) for m in r['profile']['missing'])}")
        return self._finish(r, PARTIAL if reasons else EG, reasons, units, outside)

    def _children_status(self, kids: list[str]) -> tuple[str, dict, dict]:
        statuses = [self.row(k)["status"] for k in kids]
        units: dict = {}
        for k in kids:
            units.update(self.row(k)["_units"])
        return _parent_rule(statuses), units, self._merge_outside((self.row(k) for k in kids), units)

    def _timing_of(self, kids: list[str]) -> dict:
        worst = [self.row(k)["timing"]["worst_ticks"] for k in kids if (self.row(k).get("timing") or {}).get("worst_ticks") is not None]
        budget = [self.row(k)["timing"]["budget_ticks"] for k in kids if (self.row(k).get("timing") or {}).get("budget_ticks") is not None]
        return {"budget_ticks": max(budget) if budget else None, "worst_ticks": max(worst) if worst else None}

    def _parent(self, rid: str) -> dict:
        c = self.c
        r = self._base(rid, c.kind_of(rid))
        kids = c.children(rid, credited_only=c.credited(rid))
        status, units, outside = self._children_status(kids)
        r["children"] = kids
        r["child_status_counts"] = {s: sum(self.row(k)["status"] == s for k in kids) for s in vocab.STATUS_EN}
        r["timing"] = self._timing_of(kids)
        reasons = [] if status == EG else [f"children: " + ", ".join(f"{s} {n}" for s, n in r["child_status_counts"].items() if n)]
        if not kids:
            status, reasons = MISSING, ["no child row"]
        return self._finish(r, status, reasons, units, outside)

    def _goal(self, gid: str) -> dict:
        c = self.c
        g = c.item(gid)
        r = self._base(gid, "SG")
        r["link"] = "credited"
        kids = c.children(gid, credited_only=True)
        r["children"] = kids + [UNIT_ITEM]
        r["related"] = c.related(gid)
        tb = g.get("timing_budget") or {}
        if g.get("realisation") == "out_of_sil":
            r["child_status_counts"] = {s: 0 for s in vocab.STATUS_EN}
            r["timing"] = {"budget_ticks": None, "worst_ticks": None}
            return self._finish(r, NA, [OUT_OF_SIL_GOAL], {})
        statuses = [self.row(k)["status"] for k in kids] + [self.unit_dut()["status"]]
        units: dict = {}
        for k in kids:
            units.update(self.row(k)["_units"])
        status = _parent_rule(statuses)
        r["child_status_counts"] = {s: statuses.count(s) for s in vocab.STATUS_EN}
        t = self._timing_of(kids)
        r["timing"] = {"budget_ticks": _int(tb.get("sw_budget_ticks")) if tb else t["budget_ticks"],
                       "worst_ticks": t["worst_ticks"]}
        reasons = [] if status == EG else ["children: " + ", ".join(f"{s} {n}" for s, n in r["child_status_counts"].items() if n)]
        return self._finish(r, status, reasons, units, self._merge_outside((self.row(k) for k in kids), units))

    # ---------------------------------------------------------------- unit profile (design 7.7a)
    def unit_items(self) -> list[dict]:
        out = []
        for uid in self.c.ids("U"):
            it = self.c.item(uid)
            if uid == "U1":
                status = PARTIAL if self.coverage_union else MISSING
                why = ("a coverage union of the DUT source is loaded" if self.coverage_union
                       else "no coverage union of the DUT source is loaded")
            else:
                status = vocab.status_label(it.get("phase1_status") or "missing")
                why = str(it.get("rule") or "")
            out.append({"id": uid, "type": "U", "title": str(it.get("item") or ""), "link": "credited",
                        "parents": [UNIT_ITEM],
                        "status": status, "status_ko": vocab.STATUS_KO[status], "reasons": [why],
                        "verdicts": _counts([]), "tiers": {"A": _counts([]), "B": _counts([])}, "deviations": [],
                        "fail_outside_scope": 0, "evidence": str(it.get("evidence") or "")})
        return out

    def unit_dut(self) -> dict:
        if "U-DUT" not in self._row:
            items = self.unit_items()
            status = _parent_rule([u["status"] for u in items]) if items else MISSING
            goals = [g for g in self.c.goals if self.c.item(g).get("realisation") != "out_of_sil"]
            self._row["U-DUT"] = {"id": UNIT_ITEM, "type": "U", "title": "unit-level profile of the DUT unit (ASIL D, "
                                                                         "design 7.7a)", "link": "credited", "parents": goals,
                                  "children": [u["id"] for u in items], "status": status,
                                  "status_ko": vocab.STATUS_KO[status],
                                  "reasons": [] if status == EG else ["unit items: " + ", ".join(
                                      f"{u['id']} {u['status']}" for u in items)],
                                  "verdicts": _counts([]), "tiers": {"A": _counts([]), "B": _counts([])},
                                  "deviations": [], "_units": {}, "_outside": {}, "fail_outside_scope": 0,
                                  "timing": {"budget_ticks": None, "worst_ticks": None}}
        return self._row["U-DUT"]

    # ---------------------------------------------------------------- regulation rows (matrix D)
    def regulation_row(self, reg_id: str) -> dict:
        c = self.c
        it = c.item(reg_id)
        links = [x for x in it.get("links") or [] if c.kind_of(x) in ("SG", "FSR", "TSR", "SWSR")]
        scen = list(it.get("scenarios") or [])
        units: dict = {}
        outside: dict = {}
        if it.get("sil_role") == "not_assessable_in_sil":
            status, reasons = NA, [NOT_ASSESSABLE_REG]
        elif not links:
            status, reasons = MISSING, ["no linked requirement"]
        else:
            statuses = [self.row(x)["status"] for x in links]
            for x in links:
                units.update(self.row(x)["_units"])
            outside = self._merge_outside((self.row(x) for x in links), units)
            status = _parent_rule(statuses)
            reasons = [] if status == EG else ["linked rows: " + ", ".join(f"{x} {self.row(x)['status']}" for x in links)]
            designed = [s for s in scen if s not in self.families and s not in {r.scenario_id for r in self.counted}]
            if status == EG and designed:
                status = PARTIAL
                reasons.append(f"REG scenarios designed only: {', '.join(designed)}")
        regdevs = [d for d in c.ids("REGDEV") if set(scen) & set(c.item(d).get("applies_to") or [])]
        row = {"id": reg_id, "type": "REG", "title": f"{it.get('regulation')} {it.get('clause')}", "link": "regulation",
               "parents": [], "links": links, "regulation": str(it.get("regulation") or ""),
               "edition": it.get("edition"), "clause": it.get("clause"), "aspect": it.get("aspect"),
               "summary": it.get("summary"), "quote": it.get("quote"), "sil_role": it.get("sil_role"),
               "scenarios": scen, "reachable": vocab.status_label(it.get("reachable")),
               "status_now": vocab.status_label(it.get("status_now")), "deviations": regdevs,
               "surrogate_note": it.get("surrogate_note"), "note": it.get("note")}
        return self._finish(row, status, reasons, units, outside)


def _parent_rule(statuses: list[str]) -> str:
    """Design 8.2: children 'not applicable in SIL' are ignored; none left -> not applicable in SIL; all evidence
    generated -> evidence generated; all missing -> missing; else partial."""
    rest = [s for s in statuses if s != NA]
    if not rest:
        return NA
    if all(s == EG for s in rest):
        return EG
    if all(s == MISSING for s in rest):
        return MISSING
    return PARTIAL


def _public(row: dict) -> dict:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def rollup(concept: SafetyConcept, reqsets: Mapping[str, RequirementSet], records: Iterable[EvidenceRecord], *,
           dut_sha256: Optional[str] = None, root: Optional[Path] = None, findings: Iterable[Finding] = (),
           static: Optional[Iterable[Finding]] = None, coverage_union=None,
           created_utc: Optional[str] = None) -> dict:
    """The deterministic roll-up of design 8.2 over the evidence records (read_evidence) of the sets the concept
    binds: {schema, created_utc, concept, reqsets, dut, evidence, rows, matrices {A, B, D, F, G}, findings, summary,
    glossary, disclaimer, ...}. ``findings`` are the SR-14 findings of read_evidence; ``static`` the static findings
    (computed with bms_core.safety.static_rules when not given); ``dut_sha256`` limits the roll-up to one DUT identity;
    ``coverage_union`` (any non-empty value) makes the unit item U1 partial. Only the four status words and the three
    verdict words appear as statuses and verdicts; counts, never percentages."""
    records = list(records)
    static = list(static) if static is not None else static_rules(concept, reqsets)
    ru = _Rollup(concept, reqsets, records, dut_sha256=dut_sha256, static=static, coverage_union=coverage_union)
    c = concept
    rows: list[dict] = []
    for gid in c.goals:
        rows.append(ru.row(gid))
    for kind in ("FSR", "TSR", "SWSR"):
        rows += [ru.row(i) for i in c.ids(kind)]
    req_rows = _req_rows(ru)
    unit_rows = ru.unit_items() + [ru.unit_dut()]
    reg_rows = [ru.regulation_row(i) for i in c.ids("REG")]
    all_rows = [_public(r) for r in rows] + req_rows + [_public(r) for r in unit_rows] + [_public(r) for r in reg_rows]
    # one order for every list of findings (rule, kind, ids, message): the output never depends on the order of the
    # suites and runs given
    ordered = sorted(list(static) + list(findings) + list(ru.findings), key=finding_sort_key)
    all_findings = [f.to_dict() for f in ordered]
    duts = sorted({r.dut_sha256 for r in ru.counted if r.dut_sha256})
    out = {
        "schema": SCHEMA,
        "created_utc": created_utc or datetime.now(timezone.utc).isoformat(),
        "concept": {"id": c.id, "version": c.version, "sha256": c.sha256,
                    "path": _rel(c.path, root) if c.path else None},
        "reqsets": [{"id": b["id"], "version": b.get("version"), "sha256": b.get("sha256"), "role": b.get("role"),
                     "bound": ru.state.get(b["id"]) == "bound", "state": ru.state.get(b["id"])}
                    for b in c.reqset_bindings()],
        "dut": duts,
        "evidence": {"records": len(records), "counted": len(ru.counted),
                     "by_set": {sid: sum(r.reqset_id == sid for r in ru.counted) for sid in sorted({r.reqset_id for r in ru.counted})},
                     "by_tier": {t: sum(r.tier == t for r in ru.counted) for t in ("A", "B")},
                     "sources": sorted({r.source for r in ru.counted}),
                     "labels": {sid: sorted({str((r.profile or {}).get("label")) for r in ru.counted
                                             if r.reqset_id == sid and (r.profile or {}).get("label")})
                                for sid in sorted({r.reqset_id for r in ru.counted})},
                     "unbound": [{"reqset": k[0], "sha256": k[1], "records": n} for k, n in sorted(ru.unbound.items())]},
        "rows": all_rows,
        "matrices": {"A": _matrix_a(ru), "B": _matrix_b(ru), "D": [_public(r) for r in reg_rows], "F": _matrix_f(ru),
                     "G": _matrix_g(ru, ordered)},
        "findings": all_findings,
        "summary": _summary(all_rows, all_findings),
        "glossary": {w: {"ko": vocab.STATUS_KO[w], "meaning": vocab.STATUS_MEANING[w]} for w in vocab.STATUS_EN},
        "status_words": list(vocab.STATUS_EN),
        "verdict_words": list(vocab.VERDICTS),
        "disclaimer": {"en": vocab.DISCLAIMER_EN, "ko": vocab.DISCLAIMER_KO},
        "calibration_sentence": vocab.CALIBRATION_SENTENCE,
        "dev11_label": vocab.DEV11_LABEL,
        "limitations": list(LIMITATIONS),
    }
    return out


def _req_rows(ru: _Rollup) -> list[dict]:
    """One row per REQ row and evidence scope the concept links (realized_by, modelled_by, non_credited_evidence)."""
    c, seen, out = ru.c, set(), []
    for rid in c.rows:
        for l in c.req_links(rid, ("realized_by", "modelled_by", "non_credited_evidence")):
            k = (l["reqset"], l["req"], l["scope"] or "full")
            if k in seen:
                continue
            seen.add(k)
            e = ru.link(*k)
            linkers = [x for x in c.rows_linking(l["reqset"], l["req"]) if (x["scope"] or "full") == k[2]]
            credited = any(x["credited"] and x["key"] in ("realized_by", "modelled_by") for x in linkers)
            reasons = []
            if not e["bound"]:
                status = MISSING
                reasons.append(f"evidence of {e['reqset']} is not bound ({ru.state.get(e['reqset'])})")
            elif not e["assessed"]:
                status = MISSING
                reasons.append("not covered by the loaded evidence" if not e["units"] else
                               "not evaluated (no check for it in the loaded evidence)")
            else:
                if e["inconclusive_only"]:
                    reasons.append("assessed only INCONCLUSIVE")
                if e["plant_gated"]:
                    reasons.append("plant-dependent claim INCONCLUSIVE (plant validity gate)")
                for t in e["declared_tiers"]:
                    if t not in e["assessed_tiers"]:
                        reasons.append(f"declared tier {t} has no assessed scenario")
                status = PARTIAL if reasons else EG
            out.append({"id": f"{k[0]}:{k[1]}", "type": "REQ", "title": "", "reqset": k[0], "req": k[1], "scope": k[2],
                        "kind": e["kind"], "channel": e["channel"], "approval": _row_approval(ru, k[0], k[1]),
                        "link": "credited" if credited else "related" if l["key"] != "non_credited_evidence" else "non_credited",
                        "parents": sorted({x["row"] for x in linkers}),
                        "deviations": sorted({x["deviation"] for x in linkers if x["deviation"]}),
                        "verdicts": e["verdicts"], "tiers": e["tiers"], "declared_tiers": e["declared_tiers"],
                        "methods": e["methods"], "timing": e["timing"], "status": status,
                        "status_ko": vocab.STATUS_KO[status], "reasons": reasons,
                        # FAILs of this REQ row that this scope leaves out (0 in the full scope)
                        "fail_outside_scope": len(ru._outside([(k[0], k[1])], {u["id"]: (u["verdict"], u["tier"])
                                                                              for u in e["units"]}))})
    title = {}
    for sid, rs in ru.sets.items():
        for r in rs.requirements:
            title[f"{sid}:{r.id}"] = str(r.data.get("title") or "")
    for r in out:
        r["title"] = title.get(r["id"], "")
    return sorted(out, key=lambda r: (r["reqset"], r["req"], r["scope"]))


def _row_approval(ru: _Rollup, sid: str, req: str) -> str:
    """'approved', 'approval stale' or 'DRAFT' of a requirement row, from the loader's approval result (D-12)."""
    rs = ru.sets.get(sid)
    lr = next((r for r in rs.requirements if r.id == req), None) if rs is not None else None
    if lr is None:
        return "DRAFT"
    if lr.approval_stale:
        return "approval stale"
    return "approved" if lr.effective_status == "approved" else "DRAFT"


# ----------------------------------------------------------------------------------------------- matrices
def _value_badge(c: SafetyConcept, gid: str, key: str) -> Optional[dict]:
    """A value of a goal with its badge ('approved' or 'DRAFT', design 8.3) in place of its own approval status (the key
    ``status`` is kept for the four status words of the evidence)."""
    it = c.item(gid).get(key)
    if it is None:
        return None
    body = {k: v for k, v in it.items() if k != "status"} if isinstance(it, dict) else {"value": it}
    return {**body, "badge": c.badge(gid, key)}


def _matrix_a(ru: _Rollup) -> list[dict]:
    """Matrix A (design 8.1): one entry per safety goal with its numbers and badges, its credited children (the
    FSR paths), the unit item, the related block and the rolled-up status."""
    c, out = ru.c, []
    for gid in c.goals:
        g, r = c.item(gid), ru.row(gid)
        dts = g.get("detection_thresholds")
        out.append({
            "id": gid, "title": c.title(gid), "asil": r["asil"],
            "hazard_limit": _value_badge(c, gid, "hazard_limit"),
            "detection_threshold": _value_badge(c, gid, "detection_threshold") if not dts else
            {"regions": [{"direction": x.get("direction"), "min": x.get("min"), "max": x.get("max"),
                          "max_exclusive": x.get("max_exclusive"), "value": x.get("value"), "unit": x.get("unit"),
                          "hazard_limit_a": x.get("hazard_limit_a")} for x in dts],
             "badge": c.badge(gid, "detection_thresholds")},
            "latch_threshold": _value_badge(c, gid, "latch_threshold"),
            "ftti": _value_badge(c, gid, "ftti"),
            "timing_budget": _value_badge(c, gid, "timing_budget"),
            "safe_state": g.get("safe_state"), "plant_validity": g.get("plant_validity"),
            "paths": [{"id": k, "title": c.title(k), "status": ru.row(k)["status"], "verdicts": ru.row(k)["verdicts"]}
                      for k in c.children(gid, credited_only=True)],
            "unit": {"id": UNIT_ITEM, "status": ru.unit_dut()["status"]},
            "related": [{"id": k, "title": c.title(k), "status": ru.row(k)["status"], "verdicts": ru.row(k)["verdicts"]}
                        for k in c.related(gid)],
            "child_status_counts": r.get("child_status_counts"), "status": r["status"], "status_ko": r["status_ko"],
            "verdicts": r["verdicts"], "fail_outside_scope": r["fail_outside_scope"], "timing": r.get("timing"),
            "deviations": r["deviations"], "basis": c.badge(gid),
        })
    return out


def _tree(ru: _Rollup, root_id: str, credited: bool, depth: int, out: list, seen: set) -> None:
    for k in ru.c.children(root_id, credited_only=credited):
        out.append({"id": k, "depth": depth, "type": ru.c.kind_of(k)})
        if k not in seen:
            seen.add(k)
            _tree(ru, k, credited, depth + 1, out, seen | {k})


def _matrix_b(ru: _Rollup) -> list[dict]:
    """Matrix B (design 8.1): per goal the credited tree (FSR > TSR > SWSR, by depth) and the related rows in their
    own block (with their subtrees); the row data are in ``rows``."""
    c, out = ru.c, []
    for gid in c.goals:
        tree: list = []
        _tree(ru, gid, True, 1, tree, set())
        related: list = []
        top = [k for k in c.related(gid) if not set(c.parents(k)) & set(c.related(gid))]
        for k in top:
            related.append({"id": k, "depth": 1, "type": c.kind_of(k)})
            _tree(ru, k, False, 2, related, {k})
        out.append({"goal": gid, "credited": tree, "related": related})
    return out


def _matrix_f(ru: _Rollup) -> dict:
    """Matrix F (design 8.1, 5.6): what interface v2 cannot carry: the v3 rows with their planned row (kind,
    channel) and the goals they serve, and the v2 gaps the goals name."""
    c = ru.c
    rows = []
    for rid in c.ids("SWSR"):
        if c.leaf_class(rid) != "v3":
            continue
        pr = c.item(rid).get("planned_row") or {}
        rows.append({"id": rid, "text": c.title(rid), "planned_row": pr.get("id"), "kind": pr.get("kind"),
                     "channel": pr.get("channel"), "goals": c.goals_of(rid) or list(c.item(rid).get("related_goals") or []),
                     "credited": c.credited(rid), "status": ru.row(rid)["status"]})
    gaps = [{"goal": g, "text": c.item(g)["v2_gap"]} for g in c.goals if c.item(g).get("v2_gap")]
    return {"rows": rows, "goal_gaps": gaps}


def _matrix_g(ru: _Rollup, findings: list[Finding]) -> list[dict]:
    """Matrix G (design 8.1): the known deviations DEV-01..12 (with the recovery-scope evidence that belongs to them,
    which never enters a goal) and the rule findings (static rules, bindings, evidence keys), in the order of
    ``findings`` (sorted by bms_core.safety.finding_sort_key in rollup)."""
    c, out = ru.c, []
    for d in c.ids("DEV"):
        dv = c.item(d)
        goals = dv["goal"] if isinstance(dv.get("goal"), list) else [dv.get("goal")]
        reqs = dv["requirement"] if isinstance(dv.get("requirement"), list) else [dv.get("requirement")]
        recovery = []
        for rid in c.rows:
            for l in c.req_links(rid, ("non_credited_evidence", "realized_by")):
                if l["deviation"] == d:
                    e = ru.link(l["reqset"], l["req"], l["scope"])
                    recovery.append({"row": rid, "reqset": l["reqset"], "req": l["req"], "scope": e["scope"],
                                     "verdicts": e["verdicts"]})
        out.append({"id": d, "type": "realisation gap" if dv.get("kind") == "realisation_gap" else "concept problem",
                    "goal": goals, "ids": reqs, "message": " ".join(str(dv.get("text") or "").split()),
                    "resolution": dv.get("resolution"), "note": dv.get("note"), "evidence": recovery})
    for f in findings:
        goals = [i for i in f.ids if c.kind_of(i) == "SG"]
        out.append({"id": f.rule, "type": "rule finding", "kind": f.kind, "goal": goals, "ids": list(f.ids),
                    "message": f.message, "resolution": None, "deviation": f.deviation})
    return out


def _summary(rows: list[dict], findings: list[dict]) -> dict:
    """Counts only (design 8.3): rows per type and status word, findings per kind."""
    by_type: dict = {}
    for r in rows:
        t = by_type.setdefault(r["type"], {s: 0 for s in vocab.STATUS_EN})
        t[r["status"]] += 1
    kinds = {k: sum(f["kind"] == k for f in findings) for k in ("problem", "information", "known_deviation")}
    return {"rows": by_type, "findings": kinds}


def write_safety_evidence(result: dict, path: str | Path) -> Path:
    """Write the roll-up as JSON: sorted keys, UTF-8, LF line ends; the same inputs give the same bytes apart from
    ``created_utc``."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, sort_keys=True, ensure_ascii=False, indent=1, default=str) + "\n"
    path.write_bytes(text.encode("utf-8"))
    return path


__all__ = ["SCHEMA", "EvidenceRecord", "GENERIC_CHECKS", "NOT_ASSESSED_CODES", "PLANT_CODES", "DEFAULT_SCOPES",
           "METHODS", "METHOD_TEXT", "PROFILE_BY_ASIL", "LIMITATIONS", "OUT_OF_SIL_LEAF", "OUT_OF_SIL_GOAL",
           "NOT_ASSESSABLE_REG", "read_evidence", "scope_checks", "trace_part", "rollup", "write_safety_evidence"]
