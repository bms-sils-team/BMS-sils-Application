"""Run Tier A scenarios against one DUT DLL and collect per-scenario evidence.

Used by the CLI (``run``, ``suite``), the regression-gate test, the mutation kill matrix
and the traceability matrix of the report.
"""

from __future__ import annotations

import collections
import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from bms_core.harness_a import DutConfig, DutDll, run_sequence
from bms_core.harness_a.dll_runner import to_signal_log
from bms_core.oracle import INCONCLUSIVE, PASS, aggregate, evaluate_trip_requirement
from bms_core.oracle.checks import CheckResult, evaluate_fail_safe_requirement
from bms_core.oracle.reference_model import compare_trace, reference_trace, rules_from_requirements
from bms_core.requirements import RequirementSet, oracle_view
from bms_core.scenarios import ScenarioSpec, realise_tier_a

from .trace import TRACE_BASIS, traceability_matrix

# INCONCLUSIVE results that are the *designed* outcome of a scenario class, keyed by the
# check they may appear on. They are reported as PASS with reason NOT_REACHED_BY_DESIGN so
# that "condition never reached" on a no-trip scenario is not confused with a genuine
# evidence gap. Every other INCONCLUSIVE (undefined requirement, ambiguous onset, tick-grid
# error, ...) is left untouched.
DESIGNED_INCONCLUSIVE = {
    "no_trip": {"CHK-COND-REACHED": {"CONDITION_NEVER_MET"}, "CHK-PHYS-CUTOFF": {"CONDITION_NEVER_MET"}},
    "no_fail_safe": {"CHK-FS-ON-INVALID": {"CONDITION_NEVER_MET"}},
    "fail_safe": {"CHK-COND-REACHED": {"FAILSAFE_BEFORE_CONDITION"}},
    # quantised sensor: if the quantised sample never reaches the threshold, the DUT correctly
    # does not trip; that is an observability gap of the sensor, not a DUT defect
    "trip_if_observable": {"CHK-COND-REACHED": {"CONDITION_NEVER_MET"}},
    # trip that stays latched by design (stimulus never satisfies the recovery condition)
    "trip_latched": {"CHK-RECOVERY-COND": {"CONDITION_NEVER_MET"}, "CHK-PHYS-RESUME": {"NOT_REQUESTED"}},
}


# INCONCLUSIVE results that are the designed outcome AND must stay INCONCLUSIVE: a scenario
# built to show that the oracle refuses to judge (the plant validity demo drives the cell
# model outside its validated envelope on purpose). They are annotated as designed, never
# turned into PASS; the plant validity gate (bms_core/oracle/plant_validity.py) is what
# produces them, on the plant-dependent outcome checks only.
DESIGNED_INCONCLUSIVE_KEPT = {
    "out_of_validity": {"CHK-PLANT-VALIDITY": {"PLANT_OUT_OF_VALIDITY"}, "CHK-OUTCOME-BOUND": {"PLANT_OUT_OF_VALIDITY"}},
}


def reconcile(checks: list[CheckResult], expect: str) -> list[CheckResult]:
    designed = DESIGNED_INCONCLUSIVE.get(expect, {})
    kept = DESIGNED_INCONCLUSIVE_KEPT.get(expect, {})
    out = []
    for c in checks:
        if c.verdict == INCONCLUSIVE and c.reason_code in designed.get(c.check_id, set()):
            c = replace(c, verdict=PASS, reason_code="NOT_REACHED_BY_DESIGN",
                        reason=f"designed outcome of a '{expect}' scenario: {c.reason}")
        elif c.verdict == INCONCLUSIVE and c.reason_code in kept.get(c.check_id, set()):
            c = replace(c, reason=f"designed outcome of a '{expect}' scenario (stays INCONCLUSIVE): {c.reason}")
        out.append(c)
    return out


def designed_outcome_met(expect: str, checks: list[CheckResult]) -> Optional[bool]:
    """For scenarios whose designed outcome is a kept INCONCLUSIVE (``out_of_validity``):
    True when the run produced it, False when it did not (e.g. the run stayed inside a
    widened envelope, so the demonstration did not happen); None for every other class."""
    kept = DESIGNED_INCONCLUSIVE_KEPT.get(expect)
    if kept is None:
        return None
    return any(c.verdict == INCONCLUSIVE and c.reason_code in kept.get(c.check_id, set()) for c in checks)


@dataclass
class ScenarioResult:
    scenario_id: str
    family: str
    variant: str
    verifies: list[str]
    expect: str
    verdict: str
    ticks: int
    reason_codes: list[str]
    checks: list[dict]
    scenario_sha256: str
    # the RUN-* folder of this execution (Tier B suites, written from 2026-11-03 on); "" when the suite writes no run
    # folders (Tier A) or for older files. The report uses it to tell the suite's own executions from later runs.
    run_id: str = ""


@dataclass
class SuiteResult:
    created_utc: str
    dut_dll: str
    dut_dll_sha256: str
    reqset_id: str
    reqset_sha256: str
    dut_entry: str = "caller"
    results: list[ScenarioResult] = field(default_factory=list)

    @property
    def counts(self) -> dict:
        return dict(collections.Counter(r.verdict for r in self.results))

    def by_family(self) -> dict:
        out: dict = collections.defaultdict(collections.Counter)
        for r in self.results:
            out[r.family][r.verdict] += 1
        return {k: dict(v) for k, v in sorted(out.items())}

    def traceability(self) -> dict:
        """requirement id -> {PASS, FAIL, INCONCLUSIVE counts, scenarios, not_assessed, ...}: per requirement,
        from the checks that name it (bms_core/evidence/trace.py), not the scenario verdict."""
        return traceability_matrix(self.results)

    def to_dict(self) -> dict:
        return {"created_utc": self.created_utc, "dut_dll": self.dut_dll, "dut_dll_sha256": self.dut_dll_sha256,
                "dut_entry": self.dut_entry,
                "reqset_id": self.reqset_id, "reqset_sha256": self.reqset_sha256, "counts": self.counts,
                "by_family": self.by_family(), "traceability": self.traceability(), "traceability_basis": TRACE_BASIS,
                "results": [asdict(r) for r in self.results]}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, default=str), encoding="utf-8")


def latest_suite_file(runs_root: Path) -> Optional[Path]:
    """The suite_result.json under <runs_root>/SUITE-*/ written last, by its created_utc (every suite file records one;
    the file's modification time when it cannot be read). Folder names are not compared: "SUITE-B-<stamp>" sorts after
    every Tier A "SUITE-<stamp>" whatever the times. None when there is no suite."""
    best: Optional[tuple[float, str, Path]] = None
    for f in Path(runs_root).glob("SUITE-*/suite_result.json"):
        try:
            created = json.loads(f.read_text(encoding="utf-8-sig")).get("created_utc")
            t = datetime.fromisoformat(str(created).replace("Z", "+00:00")).timestamp()
        except (OSError, ValueError, TypeError, AttributeError):
            t = f.stat().st_mtime
        if best is None or (t, f.parent.name) > best[:2]:
            best = (t, f.parent.name, f)
    return best[2] if best else None


def evaluate_scenario(dll: DutDll, cfg: DutConfig, spec: ScenarioSpec, req_by_id: dict, rs: RequirementSet,
                      *, ts_s: float) -> tuple[str, list[CheckResult], dict]:
    """Run one Tier A scenario and judge it. Returns (verdict, checks, raw log dict)."""
    stim = realise_tier_a(spec, req_by_id)
    log = run_sequence(dll, cfg, stim, ts_s=ts_s)
    slog = to_signal_log(log)
    checks: list[CheckResult] = []
    trip_reqs = []
    for rid in spec.verifies:
        lr = rs.by_id(rid)
        r = req_by_id[rid]
        if not lr.usable:
            checks.append(CheckResult("CHK-REQ-USABLE", rid, INCONCLUSIVE, reason_code="REQ_INVALID",
                                      reason="; ".join(lr.problems), basis=lr.effective_status))
            continue
        if r["kind"] == "trip":
            trip_reqs.append(r)
            checks += evaluate_trip_requirement(r, slog, tier="A")
        elif r["kind"] == "fail_safe":
            checks += evaluate_fail_safe_requirement(r, slog)
        else:
            checks.append(CheckResult("CHK-KIND", rid, INCONCLUSIVE, reason_code="KIND_NOT_EVALUATED",
                                      reason=f"kind '{r['kind']}' has no Tier A check yet", basis=lr.effective_status))
    if trip_reqs:
        try:
            checks += compare_trace(reference_trace(rules_from_requirements(trip_reqs), slog), slog,
                                    req_ids=[r["id"] for r in trip_reqs])
        except ValueError as e:
            checks.append(CheckResult("CHK-TRACE-REFMODEL", ",".join(r["id"] for r in trip_reqs), INCONCLUSIVE,
                                      reason_code="REQ_AMBIGUOUS", reason=str(e)))
    checks = reconcile(checks, spec.expect)
    return aggregate(checks), checks, log


def run_suite(specs: Iterable[ScenarioSpec], rs: RequirementSet, cfg: DutConfig, dll_path: Path,
              *, out: Optional[Path] = None, entry: str = "caller",
              progress: Optional[Callable[[int, int, ScenarioResult], None]] = None) -> SuiteResult:
    dll = DutDll(dll_path, entry=entry)
    specs = list(specs)
    req_by_id = {r.id: oracle_view(r) for r in rs.requirements}
    sr = SuiteResult(created_utc=datetime.now(timezone.utc).isoformat(), dut_dll=str(dll_path),
                     dut_dll_sha256=hashlib.sha256(Path(dll_path).read_bytes()).hexdigest(),
                     reqset_id=rs.id, reqset_sha256=rs.sha256, dut_entry=entry)
    for i, spec in enumerate(specs):
        missing = [v for v in spec.verifies if v not in req_by_id]
        if missing:
            checks = [CheckResult("CHK-REQ-USABLE", ",".join(missing), INCONCLUSIVE, reason_code="REQ_UNKNOWN",
                                  reason=f"scenario verifies unknown requirement ids {missing}")]
            verdict, ticks = INCONCLUSIVE, 0
        else:
            verdict, checks, log = evaluate_scenario(dll, cfg, spec, req_by_id, rs, ts_s=rs.ts_s)
            ticks = int(len(log["t"]))
        res = ScenarioResult(
            scenario_id=spec.id, family=spec.generator.get("family", "?"), variant=spec.generator.get("variant", "?"),
            verifies=list(spec.verifies), expect=spec.expect, verdict=verdict, ticks=ticks,
            reason_codes=sorted({c.reason_code for c in checks if c.reason_code != "OK"}),
            checks=[c.to_dict() for c in checks], scenario_sha256=spec.sha256())
        sr.results.append(res)
        if progress:
            progress(i + 1, len(specs), res)
    if out:
        sr.save(out)
    return sr
