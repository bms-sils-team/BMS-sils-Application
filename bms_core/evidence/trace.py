"""Per-requirement verdicts for the traceability matrix (suite_result.json and the report).

A scenario verdict aggregates every check of the scenario. The verdict of one requirement
in that scenario aggregates only the checks that name it: ``CheckResult.req_id``, a
comma-separated list (semicolons and whitespace are read as separators too) on checks that
cover several requirements (CHK-ENGINE,
CHK-REQ-USABLE, CHK-TRACE-REFMODEL, CHK-PLANT-VALIDITY). The aggregation is
``bms_core.oracle.aggregate``: any FAIL -> FAIL, else any INCONCLUSIVE -> INCONCLUSIVE,
else PASS. So a trip requirement whose trip checks all pass is PASS even when an outcome
requirement verified by the same scenario is INCONCLUSIVE (plant validity gate).

* A requirement the scenario lists in ``verifies`` that no check names was not assessed
  by that scenario: it counts as INCONCLUSIVE and is also counted as ``not_assessed``.
* Checks that name a requirement the scenario does not list in ``verifies`` (for example
  the REQ-FS-AFTER-01 observations of the fail-safe checks) change no verified
  requirement; they are recorded as observations of the requirement they name
  (``observed``), never as PASS / FAIL / INCONCLUSIVE counts.
* A scenario recorded without checks, or whose checks name no requirement at all (older,
  hand-written or foreign files without ``req_id``), gives each verified requirement the
  scenario verdict, the only evidence there is (``scenario_verdict_used``).
* A FAIL check that names no requirement the scenario verifies (an empty ``req_id``, or only
  ids outside ``verifies``) cannot be attributed to one of them, so it counts as FAIL for every
  verified requirement of the scenario (basis "unattributed FAIL"). Likewise a scenario
  recorded as FAIL whose checks hold no FAIL at all (a damaged or hand-edited file) is a FAIL
  of every verified requirement. So a scenario FAIL always shows as a FAIL of the requirements
  it verifies, never as PASS or "not assessed".
* Verdicts are read case-insensitively ("fail" is FAIL); a check verdict other than PASS /
  FAIL / INCONCLUSIVE (a damaged or foreign file) counts as INCONCLUSIVE: only a recorded
  PASS is evidence for PASS.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Iterable, Optional

from bms_core.oracle import FAIL, INCONCLUSIVE, PASS, aggregate

VERDICTS = (PASS, FAIL, INCONCLUSIVE)
TRACE_BASIS = ("per requirement: the checks whose req_id names the requirement, aggregated with bms_core.oracle.aggregate "
               "(any FAIL -> FAIL, else any INCONCLUSIVE -> INCONCLUSIVE, else PASS); a verified requirement no check names "
               "is INCONCLUSIVE and counted as not assessed; a scenario whose checks name no requirement gives the scenario "
               "verdict; a FAIL check naming no verified requirement, or a scenario FAIL without any FAIL check, is a FAIL of "
               "every verified requirement (unattributed FAIL); checks naming a requirement the scenario does not verify are "
               "observations, not counted")


_REQ_SEPARATORS = re.compile(r"[,;\s]+")


def named_requirements(req_id) -> list[str]:
    """Requirement ids a check names: ``req_id`` is one id or a comma-separated list (a list is accepted too).
    Semicolons and whitespace separate ids as well (no requirement id contains them), so a foreign "A;B" names
    A and B, not one unknown id "A;B"."""
    if req_id is None:
        return []
    items = req_id if isinstance(req_id, (list, tuple)) else [req_id]
    out: list[str] = []
    for item in items:
        for s in _REQ_SEPARATORS.split(str(item)):
            if s and s not in out:
                out.append(s)
    return out


def _field(check, name: str):
    return check.get(name) if isinstance(check, dict) else getattr(check, name, None)


def _verifies(verifies) -> list[str]:
    if verifies is None:
        return []
    items = [verifies] if isinstance(verifies, str) else list(verifies)
    return list(dict.fromkeys(str(v).strip() for v in items if str(v).strip()))


def normalise_verdict(v) -> str:
    """PASS / FAIL / INCONCLUSIVE, case-insensitive and stripped; anything else is INCONCLUSIVE."""
    s = v.strip().upper() if isinstance(v, str) else ""
    return s if s in VERDICTS else INCONCLUSIVE


def _aggregate(verdicts: Iterable) -> str:
    return aggregate([SimpleNamespace(verdict=normalise_verdict(v)) for v in verdicts])


def _check_list(checks) -> list:
    """Checks as a list (a single check dict is accepted too)."""
    if not checks:
        return []
    if isinstance(checks, dict):
        return [checks]
    return list(checks)


def names_a_requirement(checks) -> bool:
    """True when at least one check names a requirement (a non-empty ``req_id``): only then can the verdict be
    attributed per requirement; otherwise the scenario verdict is the only evidence."""
    return any(named_requirements(_field(c, "req_id")) for c in _check_list(checks))


def requirement_verdicts(verifies, checks) -> tuple[dict, dict]:
    """Per-requirement verdicts of one scenario.

    Returns ``(verified, observed)``: ``verified`` maps every id in ``verifies`` (in order) to
    ``{"verdict", "assessed", "n_checks", "unattributed_fail"}``; ``observed`` maps each
    requirement id that a check names but ``verifies`` does not list to the aggregate verdict
    of those checks. A FAIL check naming no verified requirement counts as FAIL for every
    verified requirement (``unattributed_fail``: how many such checks).
    ``checks`` are CheckResult objects or their dicts (suite_result.json, run_record.json)."""
    ids = _verifies(verifies)
    by_req: dict[str, list] = {}
    unattributed = 0
    for c in _check_list(checks):
        v = normalise_verdict(_field(c, "verdict"))
        named = named_requirements(_field(c, "req_id"))
        for rid in named:
            by_req.setdefault(rid, []).append(v)
        if v == FAIL and not any(rid in ids for rid in named):
            unattributed += 1
    verified = {}
    for rid in ids:
        vs = list(by_req.get(rid) or []) + [FAIL] * unattributed
        verified[rid] = ({"verdict": _aggregate(vs), "assessed": True, "n_checks": len(vs)} if vs
                         else {"verdict": INCONCLUSIVE, "assessed": False, "n_checks": 0})
        if unattributed:
            verified[rid]["unattributed_fail"] = unattributed
    observed = {rid: _aggregate(vs) for rid, vs in by_req.items() if rid not in verified}
    return verified, observed


def _entry() -> dict:
    return {PASS: 0, FAIL: 0, INCONCLUSIVE: 0, "scenarios": [], "not_assessed": 0, "not_assessed_scenarios": [],
            "scenario_verdict_used": 0, "by_scenario": [], "observed": {v: 0 for v in VERDICTS}, "observed_scenarios": []}


class TraceMatrix:
    """Requirement -> scenario matrix accumulated scenario by scenario (or merged from a stored
    per-suite traceability dict when a file carries no checks)."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def _row(self, rid: str) -> dict:
        if rid not in self.rows:
            self.rows[rid] = _entry()
        return self.rows[rid]

    def add(self, scenario_id: str, verifies, checks=None, *, verdict: Optional[str] = None) -> None:
        """One judged scenario. ``checks`` None or empty, or no check naming any requirement: there is no
        per-requirement evidence, so every verified requirement gets the scenario ``verdict`` (INCONCLUSIVE
        when that is unknown too)."""
        sid = str(scenario_id or "")
        checks = _check_list(checks)
        if not names_a_requirement(checks):
            why = "no checks recorded" if not checks else "no check names a requirement"
            v = normalise_verdict(verdict)
            basis = f"scenario verdict ({why})"
            if v != FAIL and any(normalise_verdict(_field(c, "verdict")) == FAIL for c in checks):
                v, basis = FAIL, f"unattributed FAIL ({why})"          # a recorded FAIL check is never hidden by the scenario verdict
            for rid in _verifies(verifies):
                row = self._row(rid)
                row[v] += 1
                row["scenarios"].append(sid)
                row["scenario_verdict_used"] += 1
                row["by_scenario"].append({"scenario": sid, "verdict": v, "assessed": True, "basis": basis})
            return
        verified, observed = requirement_verdicts(verifies, checks)
        # a scenario recorded as FAIL whose checks hold no FAIL (a damaged or hand-edited file): the FAIL cannot be
        # attributed to a requirement, so it is a FAIL of every verified one, never hidden behind passing checks
        scenario_fail_only = (normalise_verdict(verdict) == FAIL
                              and not any(normalise_verdict(_field(c, "verdict")) == FAIL for c in checks))
        for rid, r in verified.items():
            if scenario_fail_only:
                r = {**r, "verdict": FAIL, "assessed": True}
            row = self._row(rid)
            row[r["verdict"]] += 1
            row["scenarios"].append(sid)
            if not r["assessed"]:
                row["not_assessed"] += 1
                row["not_assessed_scenarios"].append(sid)
            basis = ("checks + unattributed FAIL (a FAIL check names no verified requirement)" if r.get("unattributed_fail")
                     else "unattributed FAIL (scenario verdict FAIL, no FAIL check)" if scenario_fail_only else "checks")
            row["by_scenario"].append({"scenario": sid, "verdict": r["verdict"], "assessed": r["assessed"], "basis": basis})
        for rid, v in observed.items():
            row = self._row(rid)
            row["observed"][v] += 1
            row["observed_scenarios"].append(sid)

    def merge_stored(self, stored: Optional[dict]) -> None:
        """A stored per-suite traceability dict (suite files without checks): counts and scenario lists only."""
        for rid, t in (stored or {}).items():
            if not isinstance(t, dict):
                continue
            row = self._row(str(rid))
            for v in VERDICTS:
                row[v] += int(t.get(v, 0) or 0)
            scen = t.get("scenarios") or []
            row["scenarios"] += [scen] if isinstance(scen, str) else [str(s) for s in scen]
            row["not_assessed"] += int(t.get("not_assessed", 0) or 0)
            row["not_assessed_scenarios"] += [str(s) for s in t.get("not_assessed_scenarios") or []]
            row["scenario_verdict_used"] += int(t.get("scenario_verdict_used", 0) or 0)
            row["by_scenario"] += [b for b in t.get("by_scenario") or [] if isinstance(b, dict)]
            obs = t.get("observed") if isinstance(t.get("observed"), dict) else {}
            for v in VERDICTS:
                row["observed"][v] += int(obs.get(v, 0) or 0)
            row["observed_scenarios"] += [str(s) for s in t.get("observed_scenarios") or []]

    def to_dict(self) -> dict:
        return dict(sorted(self.rows.items()))


def traceability_matrix(results: Iterable) -> dict:
    """requirement id -> {PASS, FAIL, INCONCLUSIVE, scenarios, not_assessed, not_assessed_scenarios,
    scenario_verdict_used, by_scenario, observed, observed_scenarios} over scenario results
    (objects or dicts with scenario_id, verifies, checks, verdict)."""
    m = TraceMatrix()
    for r in results:
        m.add(_field(r, "scenario_id"), _field(r, "verifies"), _field(r, "checks"), verdict=_field(r, "verdict"))
    return m.to_dict()
