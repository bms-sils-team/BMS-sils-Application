"""Mutation kill matrix: evidence that the generated suite detects seeded defects in the DUT.

Framing: ISO 26262-8 cl.11 style confidence in the verification tool chain (oracle +
generator), without any tool-confidence-level claim. A mutant is *killed* when at least
one scenario that PASSes (or is INCONCLUSIVE by design) on the baseline DUT turns FAIL on
the mutant. A surviving mutant is a blind spot of the suite and becomes a new scenario.

A mutant whose DLL cannot be judged at all (the suite's DUT check found a DUT_* problem: no
DLL, not loadable, wrong interface, ...) is *not run*: it is neither killed nor survived, it
is left out of the kill rate, and the summary and the Markdown list it with its reason code
(`python -m bms_core mutants` then ends with exit code 3, or 1 when a judged mutant survived).
The baseline itself must be judgeable (ValueError otherwise).
"""

from __future__ import annotations

import collections
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from bms_core.evidence.suite import run_suite
from bms_core.harness_a import DutConfig
from bms_core.oracle import FAIL
from bms_core.requirements import RequirementSet
from bms_core.scenarios import ScenarioSpec


def discover_mutants(mutants_dir: Path) -> dict[str, dict]:
    """build/mutants/<name>/{bms_protection__<name>.dll, MUTANT.txt} -> {name: {dll, description}}"""
    out: dict[str, dict] = {}
    root = Path(mutants_dir)
    if not root.exists():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        dlls = sorted(d.glob("*.dll"))
        if not dlls:
            continue
        desc = ""
        if (d / "MUTANT.txt").exists():
            lines = (d / "MUTANT.txt").read_text(encoding="utf-8").splitlines()
            desc = lines[1] if len(lines) > 1 else ""
        out[d.name] = {"dll": dlls[0], "description": desc}
    return out


def run_kill_matrix(specs: Iterable[ScenarioSpec], rs: RequirementSet, cfg: DutConfig, baseline_dll: Path,
                    mutants: dict[str, dict], *, out_json: Optional[Path] = None, out_md: Optional[Path] = None,
                    entry: str = "caller", allow_unverified: bool = False) -> dict:
    specs = list(specs)
    base = run_suite(specs, rs, cfg, baseline_dll, entry=entry, allow_unverified=allow_unverified)
    if base.dut_problem:
        raise ValueError(f"the baseline DUT {baseline_dll} cannot be judged ({base.dut_problem.get('reason_code')}: "
                         f"{base.dut_problem.get('reason')}): no kill matrix against it")
    base_v = {r.scenario_id: r.verdict for r in base.results}
    usable = [sid for sid, v in base_v.items() if v != FAIL]   # a scenario failing on the baseline cannot be a killer
    report: dict = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "reqset": {"id": rs.id, "sha256": rs.sha256},
        "baseline": {"dll": str(baseline_dll), "sha256": base.dut_dll_sha256, "entry": entry, "counts": base.counts,
                     "n_scenarios": len(specs), "n_usable_killers": len(usable)},
        "mutants": {},
    }
    for name, m in mutants.items():
        sr = run_suite(specs, rs, cfg, Path(m["dll"]), entry=entry, allow_unverified=allow_unverified)
        if sr.dut_problem:                  # the mutant's DLL cannot be judged: not run, neither killed nor survived
            report["mutants"][name] = {
                "description": m.get("description", ""), "dll": str(m["dll"]), "dll_sha256": sr.dut_dll_sha256,
                "not_run": True, "killed": False, "n_killers": 0, "killers": [], "families": {},
                "reason_codes": {sr.dut_problem.get("reason_code"): len(sr.results)},
                "reason_code": sr.dut_problem.get("reason_code"), "reason": sr.dut_problem.get("reason"), "counts": sr.counts,
            }
            continue
        killers = [r for r in sr.results if r.verdict == FAIL and base_v.get(r.scenario_id) != FAIL]
        report["mutants"][name] = {
            "description": m.get("description", ""), "dll": str(m["dll"]), "dll_sha256": sr.dut_dll_sha256,
            "not_run": False, "killed": bool(killers), "n_killers": len(killers), "killers": [r.scenario_id for r in killers[:12]],
            "families": dict(collections.Counter(r.family for r in killers)),
            "reason_codes": dict(collections.Counter(code for r in killers for code in r.reason_codes)),
            "counts": sr.counts,
            # scenarios the mutant could not complete (DUT_* on a single scenario: a crash, an exit, no return): no killers
            "dut_problem_scenarios": sum(1 for r in sr.results if any(str(c).startswith("DUT_") for c in r.reason_codes)),
        }
    n = len(mutants)
    not_run = [k for k, v in report["mutants"].items() if v.get("not_run")]
    judged = n - len(not_run)
    killed = [k for k, v in report["mutants"].items() if v["killed"]]
    report["summary"] = {"mutants": n, "judged": judged, "killed": len(killed),
                         "survived": [k for k in mutants if k not in killed and k not in not_run], "not_run": not_run,
                         "kill_rate": (len(killed) / judged) if judged else None}
    if out_json:
        out_json = Path(out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    if out_md:
        Path(out_md).write_text(to_markdown(report), encoding="utf-8")
    return report


def to_markdown(report: dict) -> str:
    s = report["summary"]
    b = report["baseline"]
    rate = f"{s['kill_rate']:.0%}" if s["kill_rate"] is not None else "n/a"
    not_run = s.get("not_run") or []
    lines = [
        "# Mutation kill matrix",
        "",
        f"- created: {report['created_utc']}",
        f"- requirement set: {report['reqset']['id']} (sha256 {report['reqset']['sha256'][:12]})",
        f"- baseline DUT: {Path(b['dll']).name} (sha256 {b['sha256'][:12]}), entry {b.get('entry', 'caller')}, "
        f"{b['n_scenarios']} scenarios, baseline verdicts {b['counts']}",
        f"- mutants: {s['mutants']}" + (f" ({s.get('judged', s['mutants'])} judged)" if not_run else "")
        + f", killed: {s['killed']}, kill rate: {rate}",
        f"- survived: {', '.join(s['survived']) if s['survived'] else 'none'}",
    ]
    if not_run:
        lines.append("- not run (the DUT check refused the mutant's DLL; left out of the kill rate): "
                     + ", ".join(f"{k} ({report['mutants'][k].get('reason_code')})" for k in not_run))
    lines += [
        "",
        "| mutant | seeded defect | killed | killers | by family | reason codes |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in report["mutants"].items():
        fam = ", ".join(f"{k} {v}" for k, v in sorted(m["families"].items()))
        codes = ", ".join(f"{k} {v}" for k, v in sorted(m["reason_codes"].items()))
        killed = "not run" if m.get("not_run") else ("yes" if m["killed"] else "**NO**")
        lines.append(f"| {name} | {m['description']} | {killed} | {m['n_killers']} | {fam} | {codes} |")
    return "\n".join(lines) + "\n"
