"""Mutation kill matrix: evidence that the generated suite detects seeded defects in the DUT.

Framing: ISO 26262-8 cl.11 style confidence in the verification tool chain (oracle +
generator), without any tool-confidence-level claim. A mutant is *killed* when at least
one scenario that PASSes (or is INCONCLUSIVE by design) on the baseline DUT turns FAIL on
the mutant. A surviving mutant is a blind spot of the suite and becomes a new scenario.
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
                    entry: str = "caller") -> dict:
    specs = list(specs)
    base = run_suite(specs, rs, cfg, baseline_dll, entry=entry)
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
        sr = run_suite(specs, rs, cfg, Path(m["dll"]), entry=entry)
        killers = [r for r in sr.results if r.verdict == FAIL and base_v.get(r.scenario_id) != FAIL]
        report["mutants"][name] = {
            "description": m.get("description", ""), "dll": str(m["dll"]), "dll_sha256": sr.dut_dll_sha256,
            "killed": bool(killers), "n_killers": len(killers), "killers": [r.scenario_id for r in killers[:12]],
            "families": dict(collections.Counter(r.family for r in killers)),
            "reason_codes": dict(collections.Counter(code for r in killers for code in r.reason_codes)),
            "counts": sr.counts,
        }
    n = len(mutants)
    killed = [k for k, v in report["mutants"].items() if v["killed"]]
    report["summary"] = {"mutants": n, "killed": len(killed), "survived": [k for k in mutants if k not in killed],
                         "kill_rate": (len(killed) / n) if n else None}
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
    lines = [
        "# Mutation kill matrix",
        "",
        f"- created: {report['created_utc']}",
        f"- requirement set: {report['reqset']['id']} (sha256 {report['reqset']['sha256'][:12]})",
        f"- baseline DUT: {Path(b['dll']).name} (sha256 {b['sha256'][:12]}), entry {b.get('entry', 'caller')}, "
        f"{b['n_scenarios']} scenarios, baseline verdicts {b['counts']}",
        f"- mutants: {s['mutants']}, killed: {s['killed']}, kill rate: {rate}",
        f"- survived: {', '.join(s['survived']) if s['survived'] else 'none'}",
        "",
        "| mutant | seeded defect | killed | killers | by family | reason codes |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in report["mutants"].items():
        fam = ", ".join(f"{k} {v}" for k, v in sorted(m["families"].items()))
        codes = ", ".join(f"{k} {v}" for k, v in sorted(m["reason_codes"].items()))
        lines.append(f"| {name} | {m['description']} | {'yes' if m['killed'] else '**NO**'} | {m['n_killers']} | {fam} | {codes} |")
    return "\n".join(lines) + "\n"
